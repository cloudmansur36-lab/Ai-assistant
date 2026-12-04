"""Gemini (text/structured) client plus call summarisation.

The Live API is used for the actual voice conversation in the voice gateway.
This module uses the same Gemini API for background reasoning: intent
classification, structured extraction and summarisation over a finished
transcript.

If no API key is configured, or the API fails, we fall back to a deterministic
heuristic summariser. The fallback is always labelled (`source="heuristic"`) and
carries a low confidence score — it is never presented as model output.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

INTENTS = [
    "appointment",
    "delivery",
    "business_enquiry",
    "personal_message",
    "complaint",
    "payment",
    "government",
    "recruiter",
    "spam",
    "other",
]

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "intent": {"type": "string", "enum": INTENTS},
        "urgency": {"type": "string", "enum": ["low", "normal", "high"]},
        "requires_callback": {"type": "boolean"},
        "important_points": {"type": "array", "items": {"type": "string"}},
        "caller_name": {"type": "string"},
        "callback_number": {"type": "string"},
        "requested_actions": {"type": "array", "items": {"type": "string"}},
        "language": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": ["summary", "intent", "urgency", "requires_callback", "confidence"],
}

SUMMARY_PROMPT = """You are analysing a finished telephone call handled by an AI receptionist.
Return JSON only, matching the given schema.

Rules:
- Summarise in 1-2 sentences, factual, no speculation. Write the summary in English
  even when the call was in another language.
- `intent` must be one of the allowed enum values.
- `urgency` is high only for emergencies, deadlines today, or money/legal/medical matters.
- `requires_callback` is true if the caller asked for a call back or the owner must respond.
- `important_points` holds up to 5 short factual bullets (names, numbers, dates, amounts).
- `confidence` is 0..1 for your extraction quality.
- Never invent details that are not in the transcript."""


@dataclass
class SummaryResult:
    summary: str
    intent: str = "other"
    urgency: str = "normal"
    requires_callback: bool = False
    important_points: list[str] = field(default_factory=list)
    extracted: dict = field(default_factory=dict)
    confidence: float = 0.0
    source: str = "heuristic"
    language: str | None = None
    degraded_reason: str | None = None


def _clip(text: str, limit: int = 6000) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + " …"


def heuristic_summary(segments: list[dict], caller_number: str = "") -> SummaryResult:
    """Deterministic offline extraction. Low confidence by design."""
    caller_lines = [s.get("text", "") for s in segments if s.get("speaker") == "caller"]
    joined = " ".join(caller_lines).strip()
    lower = joined.lower()

    intent = "other"
    intent_rules = [
        ("appointment", ("appointment", "meeting", "schedule", "slot", "book")),
        ("delivery", ("delivery", "parcel", "courier", "shipment", "order")),
        ("complaint", ("complaint", "issue", "problem", "not working", "wrong")),
        ("payment", ("payment", "invoice", "bill", "refund", "emi")),
        ("business_enquiry", ("enquiry", "inquiry", "quotation", "price", "service")),
        ("government", ("aadhaar", "pan", "tax", "municipal", "government")),
        ("recruiter", ("job", "interview", "resume", "hiring", "recruit")),
        ("spam", ("loan", "insurance", "offer", "credit card", "policy")),
    ]
    for name, keywords in intent_rules:
        if any(k in lower for k in keywords):
            intent = name
            break

    urgency = "normal"
    if any(k in lower for k in ("urgent", "emergency", "immediately", "today", "asap", "hospital")):
        urgency = "high"
    elif not joined:
        urgency = "low"

    requires_callback = any(k in lower for k in ("call back", "callback", "call me", "phone me"))

    points: list[str] = []
    if caller_lines:
        first = caller_lines[0].strip()
        if first:
            points.append(_clip(first, 160))
    for keyword in ("date", "time", "address", "amount", "order"):
        for line in caller_lines:
            if keyword in line.lower() and len(points) < 5:
                candidate = _clip(line, 160)
                if candidate not in points:
                    points.append(candidate)

    if joined:
        summary = f"Caller said: {_clip(joined, 220)}"
    else:
        summary = "No intelligible caller speech was captured on this call."

    return SummaryResult(
        summary=summary,
        intent=intent,
        urgency=urgency,
        requires_callback=requires_callback,
        important_points=points,
        extracted={"caller_number": caller_number} if caller_number else {},
        confidence=0.35 if joined else 0.15,
        source="heuristic",
        degraded_reason="gemini_unavailable",
    )


class GeminiReasoner:
    """Thin REST client for Gemini's generateContent with JSON output."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 25.0,
        http: httpx.AsyncClient | None = None,
    ):
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_reasoning_model
        self.base_url = (base_url or settings.gemini_api_base).rstrip("/")
        self.timeout = timeout
        self._http = http

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    async def generate_json(
        self, *, prompt: str, schema: dict, system: str | None = None, temperature: float = 0.2
    ) -> dict | None:
        if not self.enabled:
            return None
        url = f"{self.base_url}/v1beta/models/{self.model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        client = self._http or httpx.AsyncClient(timeout=self.timeout)
        try:
            resp = await client.post(
                url, params={"key": self.api_key}, json=payload, timeout=self.timeout
            )
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                logger.warning("gemini returned no candidates")
                return None
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).strip()
            if not text:
                return None
            return json.loads(text)
        except (httpx.HTTPError, json.JSONDecodeError, KeyError) as exc:
            logger.warning("gemini generate_json failed: %s", exc)
            return None
        finally:
            if self._http is None:
                await client.aclose()

    async def summarize_call(
        self,
        *,
        segments: list[dict],
        caller_number: str = "",
        owner_name: str = "the owner",
    ) -> SummaryResult:
        if not segments:
            result = heuristic_summary(segments, caller_number)
            result.summary = "This call ended before any conversation was captured."
            return result

        transcript = "\n".join(
            f"{s.get('speaker', 'caller')}: {s.get('text', '')}" for s in segments
        )
        prompt = (
            f"Owner: {owner_name}\nCaller number: {caller_number or 'unknown'}\n"
            f"Transcript:\n{_clip(transcript)}\n\nReturn the JSON summary."
        )
        data = await self.generate_json(prompt=prompt, schema=SUMMARY_SCHEMA, system=SUMMARY_PROMPT)
        if not data:
            return heuristic_summary(segments, caller_number)

        intent = data.get("intent") if data.get("intent") in INTENTS else "other"
        urgency = data.get("urgency") if data.get("urgency") in {"low", "normal", "high"} else "normal"
        extracted = {
            k: v
            for k, v in {
                "caller_name": data.get("caller_name"),
                "callback_number": data.get("callback_number"),
                "requested_actions": data.get("requested_actions") or [],
            }.items()
            if v
        }
        try:
            confidence = float(data.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0

        return SummaryResult(
            summary=str(data.get("summary") or "").strip() or "No summary generated.",
            intent=intent,
            urgency=urgency,
            requires_callback=bool(data.get("requires_callback")),
            important_points=[str(p) for p in (data.get("important_points") or [])][:5],
            extracted=extracted,
            confidence=max(0.0, min(1.0, confidence)),
            source="gemini",
            language=data.get("language"),
        )

    async def extract_followups(self, *, segments: list[dict], owner_timezone: str = "Asia/Kolkata") -> dict | None:
        """Extract calendar-worthy follow-ups (used by the personal assistant)."""
        schema = {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "kind": {"type": "string", "enum": ["callback", "appointment", "follow_up"]},
                            "title": {"type": "string"},
                            "when": {"type": "string", "description": "ISO 8601 or empty"},
                            "notes": {"type": "string"},
                        },
                        "required": ["kind", "title"],
                    },
                }
            },
            "required": ["items"],
        }
        transcript = "\n".join(f"{s.get('speaker', 'caller')}: {s.get('text', '')}" for s in segments)
        prompt = (
            f"Timezone: {owner_timezone}\nTranscript:\n{_clip(transcript)}\n\n"
            "Extract concrete follow-up actions the owner must take. Return at most 5. "
            "If the caller gave no date, leave `when` empty."
        )
        return await self.generate_json(prompt=prompt, schema=schema)


gemini_reasoner = GeminiReasoner()
