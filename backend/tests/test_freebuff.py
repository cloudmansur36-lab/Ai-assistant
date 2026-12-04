"""Freebuff (OpenAI-compatible) provider behaviour.

These tests never call the network: a fake httpx client returns canned
OpenAI-shaped responses, and we assert the honesty rules — a missing key or a
failed request must produce a heuristic summary labelled as such.
"""
from __future__ import annotations

import json

import httpx
import pytest

from app.services.ai import freebuff as freebuff_module
from app.services.ai.freebuff import FreebuffReasoner

SEGMENTS = [
    {"speaker": "assistant", "text": "Hello, this is RobinX AI. How may I help you?"},
    {"speaker": "caller", "text": "I need an appointment tomorrow at 5 pm for a checkup."},
]


def _completion(content: dict, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": json.dumps(content)}}
            ],
        },
        request=httpx.Request("POST", "https://freebuff.com/api/v1/paid/chat/completions"),
    )


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def post(self, url, headers=None, json=None, timeout=None):  # noqa: A002
        self.requests.append({"url": url, "headers": headers, "json": json})
        return self.responses.pop(0)

    async def aclose(self):
        return None


@pytest.mark.asyncio
async def test_summary_uses_freebuff_when_configured():
    payload = {
        "summary": "Caller booked a checkup appointment for tomorrow at 5 pm.",
        "intent": "appointment",
        "urgency": "normal",
        "requires_callback": False,
        "important_points": ["checkup", "tomorrow 5 pm"],
        "confidence": 0.9,
        "language": "en",
    }
    fake = FakeClient([_completion(payload)])
    reasoner = FreebuffReasoner(api_key="fb_test_key", http=fake)

    result = await reasoner.summarize_call(segments=SEGMENTS, caller_number="+919876543210")

    assert result.source == "freebuff"
    assert result.intent == "appointment"
    assert result.confidence == pytest.approx(0.9)
    sent = fake.requests[0]
    assert sent["url"] == "https://freebuff.com/api/v1/paid/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer fb_test_key"
    assert sent["json"]["model"]
    assert sent["json"]["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_without_key_the_result_is_labelled_heuristic():
    reasoner = FreebuffReasoner(api_key="", http=FakeClient([]))
    assert reasoner.enabled is False

    result = await reasoner.summarize_call(segments=SEGMENTS, caller_number="+91987")

    assert result.source == "heuristic"
    assert result.degraded_reason == "gemini_unavailable" or result.degraded_reason
    assert result.confidence <= 0.5


@pytest.mark.asyncio
async def test_api_failure_falls_back_to_heuristic():
    fake = FakeClient([httpx.Response(500, text="boom", request=httpx.Request("POST", "https://x"))])
    reasoner = FreebuffReasoner(api_key="fb_test_key", http=fake)

    result = await reasoner.summarize_call(segments=SEGMENTS, caller_number="+91987")

    assert result.source == "heuristic"
    assert result.summary


@pytest.mark.asyncio
async def test_404_retries_with_v1_prefix():
    payload = {
        "summary": "Delivery enquiry.",
        "intent": "delivery",
        "urgency": "normal",
        "requires_callback": True,
        "confidence": 0.7,
    }
    not_found = httpx.Response(404, text="not found", request=httpx.Request("POST", "https://x"))
    fake = FakeClient([not_found, _completion(payload)])
    reasoner = FreebuffReasoner(api_key="fb_test_key", http=fake)

    result = await reasoner.summarize_call(segments=SEGMENTS)

    assert result.source == "freebuff"
    assert [r["url"].rsplit("/paid", 1)[1] for r in fake.requests] == [
        "/chat/completions",
        "/v1/chat/completions",
    ]


@pytest.mark.asyncio
async def test_markdown_fenced_json_is_parsed():
    class FencedClient(FakeClient):
        async def post(self, url, headers=None, json=None, timeout=None):  # noqa: A002
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "```json\n{\"answer\": \"We open at 9 am.\"}\n```"}}]},
                request=httpx.Request("POST", url),
            )

    reasoner = FreebuffReasoner(api_key="fb_test_key", http=FencedClient([]))
    answer = await reasoner.answer_from_knowledge(
        question="What time do you open?",
        entries=[{"title": "Hours", "content": "Open 9 am to 6 pm, Monday to Saturday."}],
    )
    assert answer == "We open at 9 am."


@pytest.mark.asyncio
async def test_unknown_answer_is_not_invented():
    reasoner = FreebuffReasoner(
        api_key="fb_test_key",
        http=FakeClient([_completion({"answer": "NOT_IN_KNOWLEDGE"})]),
    )
    answer = await reasoner.answer_from_knowledge(
        question="Do you ship to Mars?",
        entries=[{"title": "Hours", "content": "Open 9 am to 6 pm."}],
    )
    assert answer is None


def test_reasoner_facade_selects_provider(monkeypatch):
    from app.services.ai.reasoner import Reasoner

    monkeypatch.setattr(freebuff_module.settings, "ai_text_provider", "freebuff")
    monkeypatch.setattr(freebuff_module.settings, "freebuff_api_key", "fb_key")
    assert Reasoner().provider == "freebuff"

    monkeypatch.setattr(freebuff_module.settings, "freebuff_api_key", None)
    assert Reasoner().provider == "none"
    assert Reasoner().mode == "heuristic_fallback"

    monkeypatch.setattr(freebuff_module.settings, "ai_text_provider", "none")
    assert Reasoner().enabled is False
