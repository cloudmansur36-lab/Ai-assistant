"""Provider framing/codec adapters."""
from __future__ import annotations

import base64
import json

import pytest

from app.audio.codec import pcm16_to_ulaw
from app.providers.base import get_adapter


def test_sandbox_adapter_parses_pcm_media():
    adapter = get_adapter("sandbox")
    pcm = b"\x00\x01" * 160
    frame = json.dumps({"event": "media", "payload": base64.b64encode(pcm).decode()})
    event = adapter.parse(frame)
    assert event.kind == "media"
    assert event.payload == pcm

    # 8 kHz PCM in -> 16 kHz out doubles the sample count.
    converted = adapter.to_gemini_input(pcm, target_rate=16000)
    assert len(converted) == len(pcm) * 2

    out = adapter.from_gemini_output(pcm * 3, source_rate=24000)
    assert len(out) == len(pcm)


def test_exotel_adapter_decodes_mulaw():
    adapter = get_adapter("exotel")
    assert adapter.codec == "mulaw"
    mulaw = pcm16_to_ulaw(b"\x10\x00" * 160)
    frame = json.dumps({"event": "media", "media": {"payload": base64.b64encode(mulaw).decode()}})
    event = adapter.parse(frame)
    assert event.kind == "media"
    assert event.payload == mulaw

    pcm16k = adapter.to_gemini_input(mulaw, target_rate=16000)
    assert len(pcm16k) == 320 * 2

    wire = adapter.from_gemini_output(b"\x00\x00" * 480, source_rate=24000)
    assert len(wire) == 160  # 20 ms mu-law at 8 kHz


def test_control_events():
    adapter = get_adapter("sandbox")
    assert adapter.parse(json.dumps({"event": "start", "streamSid": "s1"})).kind == "start"
    assert adapter.parse(json.dumps({"event": "stop"})).kind == "stop"
    assert adapter.parse(json.dumps({"event": "dtmf", "digit": "0"})).payload == b"0"
    assert adapter.parse("not json") is None
    assert adapter.parse(json.dumps({"event": "media"})) is None
    assert adapter.parse(json.dumps({"event": "weird"})).kind == "unknown"


def test_outbound_frames_are_provider_json():
    adapter = get_adapter("exotel")
    frame = adapter.encode_outbound(b"\x00" * 160)
    parsed = json.loads(frame)
    assert parsed["event"] == "media"
    assert base64.b64decode(parsed["media"]["payload"]) == b"\x00" * 160


def test_unknown_adapter_is_rejected():
    with pytest.raises(ValueError):
        get_adapter("carrier-pigeon")
