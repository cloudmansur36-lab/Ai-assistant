"""Gemini Live protocol handling with a fake WebSocket."""
from __future__ import annotations

import base64
import json

import pytest

from app.gemini.live import GeminiLiveSession, LiveConfig


class FakeWS:
    def __init__(self):
        self.sent: list[str] = []
        self.closed = False
        self._incoming: list[str] = []

    async def send(self, message: str):
        self.sent.append(message)

    async def close(self):
        self.closed = True

    def push(self, payload: dict):
        self._incoming.append(json.dumps(payload))

    def __aiter__(self):
        async def generator():
            while self._incoming:
                yield self._incoming.pop(0)

        return generator()


@pytest.fixture
def session_factory():
    events: dict = {"audio": [], "transcripts": [], "tools": [], "interrupts": 0, "states": []}

    async def on_audio(pcm: bytes):
        events["audio"].append(pcm)

    async def on_transcript(speaker: str, text: str):
        events["transcripts"].append((speaker, text))

    async def on_tool_call(call: dict):
        events["tools"].append(call)
        return {"status": "recorded"}

    async def on_interrupt():
        events["interrupts"] += 1

    async def on_state(state: str, payload: dict):
        events["states"].append(state)

    def build(ws: FakeWS) -> GeminiLiveSession:
        return GeminiLiveSession(
            config=LiveConfig(
                api_key="key",
                url="wss://example.test/live",
                model="gemini-3.8-live",
                voice="Aoede",
                language_code="hi-IN",
            ),
            system_instruction="You are RobinX AI.",
            on_audio=on_audio,
            on_transcript=on_transcript,
            on_tool_call=on_tool_call,
            on_interrupt=on_interrupt,
            on_state=on_state,
            connect=lambda url: _return(ws),
        )

    return build, events


async def _return(value):
    return value


async def test_setup_message_shape(session_factory):
    build, _events = session_factory
    session = build(FakeWS())
    setup = session.setup_message()["setup"]
    assert setup["model"] == "models/gemini-3.8-live"
    assert setup["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert setup["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Aoede"
    assert setup["systemInstruction"]["parts"][0]["text"] == "You are RobinX AI."
    assert "inputAudioTranscription" in setup
    assert setup["contextWindowCompression"]["slidingWindow"]["targetTokens"] == 24000


async def test_audio_is_base64_pcm_with_rate(session_factory):
    build, _events = session_factory
    ws = FakeWS()
    session = build(ws)
    await session.connect()
    await session.send_audio(b"\x00\x01" * 100)
    message = json.loads(ws.sent[-1])
    assert message["realtimeInput"]["audio"]["mimeType"] == "audio/pcm;rate=16000"
    assert base64.b64decode(message["realtimeInput"]["audio"]["data"]) == b"\x00\x01" * 100


async def test_server_messages_are_dispatched(session_factory):
    build, events = session_factory
    session = build(FakeWS())

    await session._handle(json.dumps({"setupComplete": {}}))
    assert session.ready.is_set()
    assert "gemini_ready" in events["states"]

    await session._handle(
        json.dumps({"serverContent": {"inputTranscription": {"text": "मुझे appointment चाहिए"}}})
    )
    await session._handle(
        json.dumps({"serverContent": {"outputTranscription": {"text": "Sure, what time?"}}})
    )
    assert events["transcripts"][0] == ("caller", "मुझे appointment चाहिए")
    assert events["transcripts"][1] == ("assistant", "Sure, what time?")

    pcm = b"\x02\x00" * 240
    await session._handle(
        json.dumps(
            {
                "serverContent": {
                    "modelTurn": {
                        "parts": [{"inlineData": {"data": base64.b64encode(pcm).decode(), "mimeType": "audio/pcm;rate=24000"}}]
                    },
                    "turnComplete": True,
                }
            }
        )
    )
    assert events["audio"] and events["audio"][0] == pcm
    assert session.turn_count == 1

    await session._handle(json.dumps({"serverContent": {"interrupted": True}}))
    assert events["interrupts"] == 1


async def test_tool_call_gets_a_tool_response(session_factory):
    build, events = session_factory
    ws = FakeWS()
    session = build(ws)

    async def handler(call):
        return {"status": "recorded"}

    session.on_tool_call = handler
    await session.connect()
    await session._handle(
        json.dumps({"toolCall": {"functionCalls": [{"id": "t1", "name": "record_message", "args": {}}]}})
    )
    response = json.loads(ws.sent[-1])
    assert response["toolResponse"]["functionResponses"][0]["id"] == "t1"
    assert response["toolResponse"]["functionResponses"][0]["response"]["status"] == "recorded"


async def test_go_away_is_surfaced(session_factory):
    build, events = session_factory
    session = build(FakeWS())
    await session._handle(json.dumps({"goAway": {"timeLeft": "10s"}}))
    assert "gemini_go_away" in events["states"]


async def test_empty_audio_is_not_sent(session_factory):
    build, _events = session_factory
    ws = FakeWS()
    session = build(ws)
    await session.connect()
    sent_before = len(ws.sent)
    await session.send_audio(b"")
    assert len(ws.sent) == sent_before
