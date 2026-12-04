"""Audio codecs and resampling for the telephony bridge.

Telephony media is G.711 mu-law (8 kHz); Gemini Live wants 16-bit PCM at 16 kHz
in and returns 24 kHz PCM out. Everything here is pure Python and dependency
free so it is unit-testable off-device.

Pure Python is fast enough for 20 ms frames (160 samples at 8 kHz) on a single
call per process; if one gateway instance must handle many concurrent calls,
move these functions to `numpy` or `audioop-lts` without changing callers.
"""
from __future__ import annotations

import struct

BIAS = 0x84
CLIP = 32635

# Precomputed mu-law -> linear16 table (G.711 standard).
_ULAW_DECODE: list[int] = []
for _i in range(256):
    _u = (~_i) & 0xFF
    _t = ((_u & 0x0F) << 3) + BIAS
    _t <<= (_u & 0x70) >> 4
    _ULAW_DECODE.append(BIAS - _t if (_u & 0x80) else _t - BIAS)


def ulaw_to_pcm16(data: bytes) -> bytes:
    """Decode mu-law bytes to little-endian signed 16-bit PCM."""
    out = bytearray(len(data) * 2)
    for i, byte in enumerate(data):
        sample = _ULAW_DECODE[byte]
        struct.pack_into("<h", out, i * 2, sample)
    return bytes(out)


def _linear_to_ulaw(sample: int) -> int:
    sign = 0x80 if sample < 0 else 0x00
    if sample < 0:
        sample = -sample
    if sample > CLIP:
        sample = CLIP
    sample += BIAS
    exponent = 7
    mask = 0x4000
    while exponent > 0 and not (sample & mask):
        exponent -= 1
        mask >>= 1
    mantissa = (sample >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa)) & 0xFF


def pcm16_to_ulaw(data: bytes) -> bytes:
    count = len(data) // 2
    out = bytearray(count)
    for i in range(count):
        (sample,) = struct.unpack_from("<h", data, i * 2)
        out[i] = _linear_to_ulaw(sample)
    return bytes(out)


def resample_pcm16(data: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linear-interpolation resampler for mono 16-bit PCM."""
    if src_rate == dst_rate or not data:
        return data
    samples = struct.unpack(f"<{len(data) // 2}h", data)
    if not samples:
        return b""
    ratio = dst_rate / src_rate
    out_count = max(1, int(len(samples) * ratio))
    out = []
    for i in range(out_count):
        pos = i / ratio
        left = int(pos)
        frac = pos - left
        right = min(left + 1, len(samples) - 1)
        value = samples[left] * (1 - frac) + samples[right] * frac
        out.append(max(-32768, min(32767, int(value))))
    return struct.pack(f"<{len(out)}h", *out)


def pcm16_rms(data: bytes) -> float:
    """Root-mean-square amplitude in 0..1, used for barge-in detection."""
    if len(data) < 2:
        return 0.0
    samples = struct.unpack(f"<{len(data) // 2}h", data)
    if not samples:
        return 0.0
    total = sum(s * s for s in samples) / len(samples)
    return (total**0.5) / 32768.0


def frame_bytes(sample_rate: int, frame_ms: int = 20) -> int:
    """Bytes per 20 ms mono 16-bit frame at a given sample rate."""
    return int(sample_rate * frame_ms / 1000) * 2


def chunk(data: bytes, size: int) -> list[bytes]:
    return [data[i : i + size] for i in range(0, len(data), size)]
