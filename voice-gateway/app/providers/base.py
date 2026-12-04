"""Provider media-stream adapters.

Every telephony vendor frames audio differently. Isolating that here means the
session pipeline only ever deals with PCM16 and never learns vendor quirks.
"""
from __future__ import annotations

import abc
import base64
import json
from dataclasses import dataclass

from app.audio.codec import pcm16_to_ulaw, resample_pcm16, ulaw_to_pcm16


@dataclass
class MediaEvent:
    kind: str  # start | media | stop | dtmf | mark | unknown
    payload: bytes | None = None
    stream_id: str | None = None
    raw: dict | None = None


class MediaAdapter(abc.ABC):
    name: str = "base"
    codec: str = "pcm16"  # codec used on the wire: pcm16 | mulaw
    sample_rate: int = 8000

    @abc.abstractmethod
    def parse(self, raw: str) -> MediaEvent | None:
        ...

    @abc.abstractmethod
    def encode_outbound(self, audio: bytes) -> str:
        """Encode already-telephony-ready bytes into a provider frame."""

    def to_gemini_input(self, audio: bytes, *, target_rate: int) -> bytes:
        """Convert wire audio to 16-bit PCM at Gemini's input rate."""
        pcm = ulaw_to_pcm16(audio) if self.codec == "mulaw" else audio
        return resample_pcm16(pcm, self.sample_rate, target_rate)

    def from_gemini_output(self, pcm: bytes, *, source_rate: int) -> bytes:
        """Convert Gemini's PCM output to the provider's wire format."""
        telephony = resample_pcm16(pcm, source_rate, self.sample_rate)
        return pcm16_to_ulaw(telephony) if self.codec == "mulaw" else telephony


class JsonFieldAdapter(MediaAdapter):
    """Adapter for vendors that wrap media in `{"event": "...", "payload": b64}`."""

    event_key = "event"
    payload_path: tuple[str, ...] = ("payload",)

    def _extract(self, message: dict) -> str | None:
        # Try the configured path, then the common nested `media.payload` shape.
        for path in (self.payload_path, ("media", "payload")):
            node: object = message
            for key in path:
                if not isinstance(node, dict):
                    node = None
                    break
                node = node.get(key)
            if isinstance(node, str):
                return node
        return None

    def parse(self, raw: str) -> MediaEvent | None:
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            return None
        event = str(message.get(self.event_key, "")).lower()
        if event == "media":
            encoded = self._extract(message)
            if not encoded:
                return None
            try:
                payload = base64.b64decode(encoded)
            except (ValueError, TypeError):
                return None
            return MediaEvent("media", payload=payload, stream_id=message.get("streamSid"), raw=message)
        if event in {"start", "connected"}:
            return MediaEvent("start", stream_id=message.get("streamSid"), raw=message)
        if event in {"stop", "disconnected"}:
            return MediaEvent("stop", stream_id=message.get("streamSid"), raw=message)
        if event == "dtmf":
            return MediaEvent("dtmf", payload=str(message.get("digit", "")).encode(), raw=message)
        if event == "mark":
            return MediaEvent("mark", payload=str(message.get("mark", {}).get("name", "")).encode(), raw=message)
        return MediaEvent("unknown", raw=message)

    def encode_outbound(self, audio: bytes) -> str:
        return json.dumps(
            {
                self.event_key: "media",
                "media": {"payload": base64.b64encode(audio).decode("ascii")},
            }
        )


class SandboxAdapter(JsonFieldAdapter):
    """16-bit PCM over JSON; matches the backend sandbox provider."""

    name = "sandbox"
    codec = "pcm16"
    sample_rate = 8000


class ExotelMediaAdapter(JsonFieldAdapter):
    """Exotel Voicebot stream: base64 mu-law 8 kHz frames."""

    name = "exotel"
    codec = "mulaw"
    sample_rate = 8000


class MulawJsonAdapter(JsonFieldAdapter):
    """Generic G.711 mu-law JSON stream (Twilio-compatible framing)."""

    name = "mulaw-json"
    codec = "mulaw"
    sample_rate = 8000


class Pcm16JsonAdapter(JsonFieldAdapter):
    """Generic 16-bit PCM JSON stream (SIP gateway / AudioSocket bridge)."""

    name = "pcm16-json"
    codec = "pcm16"
    sample_rate = 8000


class SipAudioSocketAdapter(SandboxAdapter):
    """Asterisk AudioSocket sends raw frames, not JSON.

    `parse` is therefore handled by the transport layer; this class exists so
    the registry can express the codec and framing expectations explicitly.
    """

    name = "sip"


ADAPTERS: dict[str, type[MediaAdapter]] = {
    "sandbox": SandboxAdapter,
    "exotel": ExotelMediaAdapter,
    "knowlarity": MulawJsonAdapter,
    "sip": Pcm16JsonAdapter,
    "mulaw-json": MulawJsonAdapter,
    "pcm16-json": Pcm16JsonAdapter,
}


def get_adapter(name: str) -> MediaAdapter:
    try:
        return ADAPTERS[name]()
    except KeyError as exc:
        raise ValueError(
            f"Unknown media adapter '{name}'. Known: {', '.join(sorted(ADAPTERS))}"
        ) from exc
