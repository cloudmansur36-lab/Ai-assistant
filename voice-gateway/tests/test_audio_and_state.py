"""Codec correctness and session state-machine invariants."""
from __future__ import annotations

import struct

import pytest

from app.audio.codec import (
    chunk,
    frame_bytes,
    pcm16_rms,
    pcm16_to_ulaw,
    resample_pcm16,
    ulaw_to_pcm16,
)
from app.sessions.state import CallSession, InvalidTransition, SessionState


def _pcm(samples: list[int]) -> bytes:
    return struct.pack(f"<{len(samples)}h", *samples)


def test_ulaw_roundtrip_is_close_to_original():
    samples = [0, 1000, -1000, 8000, -8000, 30000, -30000]
    pcm = _pcm(samples)
    decoded = ulaw_to_pcm16(pcm16_to_ulaw(pcm))
    original = struct.unpack(f"<{len(samples)}h", pcm)
    result = struct.unpack(f"<{len(samples)}h", decoded)
    for before, after in zip(original, result):
        assert abs(before - after) <= max(0.1 * abs(before), 132), (before, after)


def test_ulaw_clipping_is_bounded():
    encoded = pcm16_to_ulaw(_pcm([32767, -32768]))
    assert len(encoded) == 2
    decoded = struct.unpack("<2h", ulaw_to_pcm16(encoded))
    assert all(-32768 <= s <= 32767 for s in decoded)


def test_resample_up_and_down():
    pcm_8k = _pcm([100] * 160)  # 20 ms at 8 kHz
    up = resample_pcm16(pcm_8k, 8000, 16000)
    assert len(up) == len(pcm_8k) * 2
    down = resample_pcm16(pcm_8k, 8000, 24000)
    assert len(down) == len(pcm_8k) * 3
    back = resample_pcm16(up, 16000, 8000)
    assert len(back) == len(pcm_8k)


def test_rms_detects_silence_and_speech():
    assert pcm16_rms(b"") == 0.0
    assert pcm16_rms(_pcm([0] * 160)) == 0.0
    loud = pcm16_rms(_pcm([12000] * 160))
    quiet = pcm16_rms(_pcm([300] * 160))
    assert loud > 0.3 and quiet < 0.05


def test_frame_helpers():
    assert frame_bytes(8000, 20) == 320
    frames = chunk(b"abcdef", 2)
    assert frames == [b"ab", b"cd", b"ef"]


def test_state_machine_happy_path_and_guards():
    session = CallSession(call_id="c1", provider="sandbox")
    session.transition(SessionState.CONNECTING)
    session.transition(SessionState.ACTIVE)
    assert session.accepts_audio

    session.transition(SessionState.AI_STOPPED)
    assert session.accepts_audio  # still forwarding caller audio while transferring

    session.transition(SessionState.TRANSFERRING)
    session.transition(SessionState.TRANSFERRED)
    session.transition(SessionState.ENDED)
    assert session.ended_at is not None
    assert not session.accepts_audio
    assert session.history[0] == "created->connecting"


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ((SessionState.CREATED,), SessionState.ACTIVE),
        ((SessionState.CONNECTING,), SessionState.TRANSFERRED),
        ((SessionState.CONNECTING, SessionState.ACTIVE, SessionState.AI_STOPPED), SessionState.TRANSFERRED),
        ((SessionState.CONNECTING, SessionState.ACTIVE, SessionState.ENDED), SessionState.ACTIVE),
    ],
)
def test_illegal_transitions_raise(path, target):
    session = CallSession(call_id="c", provider="sandbox")
    for state in path:
        session.transition(state)
    with pytest.raises(InvalidTransition):
        session.transition(target)


def test_transferred_requires_provider_confirmation():
    """You cannot reach TRANSFERRED without going through TRANSFERRING."""
    session = CallSession(call_id="c", provider="exotel")
    session.transition(SessionState.CONNECTING)
    session.transition(SessionState.ACTIVE)
    with pytest.raises(InvalidTransition):
        session.transition(SessionState.TRANSFERRED)
