"""End-to-end media pipeline with fake Gemini and fake backend."""
from __future__ import annotations

import base64
import json
import struct

import pytest

from app.providers.base import get_adapter
from app.sessions.runner import SessionRunner
from app.sessions.state import CallSession, SessionState


class FakeGemini:
    def __init__(self, ready: bool = True):
        self.ready_flag = ready
        self.connected = False
        self.closed = False
        self.texts: list[str] = []
        self.audio: list[bytes] = []
        self.tool_responses: list[list[dict]] = []
        self.interrupts = 0

    async def connect(self):
        self.connected = True

    async def wait_ready(self, timeout: float = 10.0):
        return self.ready_flag

    async def send_text(self, text: str, *, turn_complete: bool = True):
        self.texts.append(text)

    async def send_audio(self, pcm: bytes):
        self.audio.append(pcm)

    async def send_tool_response(self, responses):
        self.tool_responses.append(responses)

    async def interrupt(self):
        self.interrupts += 1

    async def close(self):
        self.closed = True


class FakeBackend:
    def __init__(self):
        self.transcripts: list[list[dict]] = []
        self.finalised: list[str] = []
        self.ai_seconds: list[float] = []
        self.fail = False

    async def push_transcript(self, call_id, segments):
        if self.fail:
            from app.backend_client import BackendError

            raise BackendError("down")
        self.transcripts.append(segments)
        return {"accepted": len(segments)}

    async def push_ai_seconds(self, call_id, seconds):
        self.ai_seconds.append(seconds)
        return {}

    async def finalize(self, call_id):
        self.finalised.append(call_id)
        return {"message": "ok"}


def make_runner(*, gemini=None, backend=None, sent=None, greeting="Hello from RobinX AI"):
    gemini = gemini or FakeGemini()
    backend = backend or FakeBackend()
    sent = sent if sent is not None else []
    adapter = get_adapter("sandbox")
    runner = SessionRunner(
        session=CallSession(call_id="call-1", provider="sandbox"),
        adapter=adapter,
        gemini=gemini,
        backend=backend,
        send_frame=lambda frame: _collect(sent, frame),
        greeting=greeting,
        flush_seconds=30,
    )
    return runner, gemini, backend, sent


async def _collect(sent: list, frame: str) -> None:
    sent.append(frame)


async def test_start_activates_and_sends_greeting():
    runner, gemini, _backend, _sent = make_runner()
    await runner.start()
    assert runner.session.state == SessionState.ACTIVE
    assert gemini.connected is True
    assert gemini.texts and "RobinX AI" in gemini.texts[0]
    await runner.stop()


async def test_start_fails_when_gemini_setup_times_out():
    runner, gemini, _backend, _sent = make_runner(gemini=FakeGemini(ready=False))
    with pytest.raises(RuntimeError):
        await runner.start()
    assert runner.session.state == SessionState.FAILED
    assert gemini.closed is True


async def test_caller_audio_is_upsampled_and_forwarded():
    runner, gemini, _backend, _sent = make_runner()
    await runner.start()
    pcm8k = struct.pack("<160h", *([500] * 160))
    frame = json.dumps({"event": "media", "payload": base64.b64encode(pcm8k).decode()})
    await runner.handle_provider_frame(frame)
    assert len(gemini.audio) == 1
    assert len(gemini.audio[0]) == len(pcm8k) * 2
    assert runner.session.audio_in_frames == 1
    await runner.stop()


async def test_ai_audio_is_downsampled_into_provider_frames():
    runner, gemini, _backend, sent = make_runner()
    await runner.start()
    sent.clear()
    pcm24k = struct.pack("<480h", *([4000] * 480))  # 20 ms at 24 kHz
    await runner.handle_gemini_audio(pcm24k)
    assert len(sent) == 1
    parsed = json.loads(sent[0])
    payload = base64.b64decode(parsed["media"]["payload"])
    assert len(payload) == 320  # 20 ms at 8 kHz, PCM16
    assert runner.session.audio_out_frames == 1
    await runner.stop()


async def test_loud_caller_speech_interrupts_playback():
    runner, gemini, _backend, _sent = make_runner()
    await runner.start()
    await runner.handle_gemini_audio(struct.pack("<480h", *([9000] * 480)))
    loud = struct.pack("<160h", *([20000] * 160))
    await runner.handle_provider_frame(
        json.dumps({"event": "media", "payload": base64.b64encode(loud).decode()})
    )
    assert gemini.interrupts >= 1
    await runner.stop()


async def test_transcript_is_flushed_and_finalised():
    runner, _gemini, backend, _sent = make_runner()
    await runner.start()
    await runner.handle_transcript("caller", "मुझे कल appointment चाहिए")
    await runner.handle_transcript("assistant", "Sure, what time works for you?")
    assert runner._segments  # buffered, not yet pushed

    await runner.flush_transcript()
    assert backend.transcripts and len(backend.transcripts[0]) == 2
    assert backend.transcripts[0][0]["speaker"] == "caller"

    await runner.stop()
    assert backend.finalised == ["call-1"]
    assert runner.session.segments_written == 2
    assert backend.ai_seconds and backend.ai_seconds[0] >= 0


async def test_transcript_survives_backend_failure():
    runner, _gemini, backend, _sent = make_runner()
    await runner.start()
    await runner.handle_transcript("caller", "Important message")
    backend.fail = True
    await runner.flush_transcript()
    assert runner._segments, "failed flush must retain segments for retry"
    backend.fail = False
    await runner.flush_transcript()
    assert backend.transcripts
    await runner.stop()


async def test_pause_ai_stops_sending_audio_but_keeps_caller_audio():
    runner, gemini, _backend, sent = make_runner()
    await runner.start()
    await runner.pause_ai()
    assert runner.session.state == SessionState.AI_STOPPED
    sent.clear()
    await runner.handle_gemini_audio(struct.pack("<480h", *([1000] * 480)))
    assert sent == []

    before = len(gemini.audio)
    caller = struct.pack("<160h", *([300] * 160))
    await runner.handle_provider_frame(
        json.dumps({"event": "media", "payload": base64.b64encode(caller).decode()})
    )
    assert len(gemini.audio) == before + 1
    await runner.stop()


async def test_tool_calls_are_answered_honestly():
    runner, _gemini, _backend, _sent = make_runner()
    await runner.start()
    result = await runner.handle_tool_call(
        {"name": "record_message", "args": {"reason": "call back"}}
    )
    assert result["status"] == "recorded"

    unknown = await runner.handle_tool_call({"name": "launch_missiles"})
    assert unknown["status"] == "unsupported"

    knowledge = await runner.handle_tool_call({"name": "answer_from_knowledge"})
    assert knowledge["status"] == "unavailable"
    assert any(e["type"] == "tool_call" for e in runner.events)
    await runner.stop()


async def test_provider_stop_frame_ends_session():
    runner, _gemini, backend, _sent = make_runner()
    await runner.start()
    await runner.handle_provider_frame(json.dumps({"event": "stop"}))
    assert runner.session.state == SessionState.ENDED
    assert backend.finalised == ["call-1"]


async def test_snapshot_exposes_observability_fields():
    runner, _gemini, _backend, _sent = make_runner()
    await runner.start()
    snap = runner.snapshot()
    assert snap["call_id"] == "call-1"
    assert snap["state"] == "active"
    assert snap["audio_in_frames"] == 0
    await runner.stop()
