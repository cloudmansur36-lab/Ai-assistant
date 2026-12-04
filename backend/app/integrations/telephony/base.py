"""Provider-independent telephony contract.

Nothing outside an adapter may assume a specific vendor's semantics. Every
capability is explicit, and anything unsupported must be reported as
unsupported so the product never shows a non-working feature as operational.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


class TelephonyError(Exception):
    def __init__(self, message: str, *, provider: str = "unknown", retryable: bool = False):
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


@dataclass
class Capabilities:
    inbound_pstn: bool = False
    outbound_pstn: bool = False
    bidirectional_media_stream: bool = False
    media_codec: str = "pcm16"  # codec the provider pushes over the websocket
    transfer: bool = False
    bridge: bool = False
    conditional_forwarding: bool = False  # carrier-side, configured per line
    indian_numbers: bool = False
    recording: bool = False
    dtmf: bool = False
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "inbound_pstn": self.inbound_pstn,
            "outbound_pstn": self.outbound_pstn,
            "bidirectional_media_stream": self.bidirectional_media_stream,
            "media_codec": self.media_codec,
            "transfer": self.transfer,
            "bridge": self.bridge,
            "conditional_forwarding": self.conditional_forwarding,
            "indian_numbers": self.indian_numbers,
            "recording": self.recording,
            "dtmf": self.dtmf,
            "notes": self.notes,
        }


@dataclass
class InboundCall:
    provider_call_id: str
    from_number: str
    to_number: str
    status: str = "ringing"
    media_ws_url: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class CallStatus:
    provider_call_id: str
    status: str
    duration_seconds: int = 0
    direction: str = "inbound"
    raw: dict = field(default_factory=dict)


@dataclass
class TransferResult:
    ok: bool
    status: str
    method: str
    detail: str = ""


class TelephonyProvider(abc.ABC):
    name: str = "base"

    @property
    @abc.abstractmethod
    def capabilities(self) -> Capabilities:
        ...

    @abc.abstractmethod
    async def provision_number(self, *, country: str = "IN", area: str | None = None) -> dict:
        ...

    @abc.abstractmethod
    async def configure_inbound_route(self, *, number: str, webhook_url: str) -> dict:
        ...

    @abc.abstractmethod
    def receive_inbound_call(self, payload: dict) -> InboundCall:
        ...

    @abc.abstractmethod
    async def start_media_stream(self, *, provider_call_id: str, stream_url: str) -> dict:
        ...

    @abc.abstractmethod
    async def stop_media_stream(self, *, provider_call_id: str) -> dict:
        ...

    @abc.abstractmethod
    async def transfer_call(self, *, provider_call_id: str, to_number: str) -> TransferResult:
        ...

    @abc.abstractmethod
    async def bridge_call(self, *, provider_call_id: str, agent_number: str) -> TransferResult:
        ...

    @abc.abstractmethod
    async def get_call_status(self, provider_call_id: str) -> CallStatus:
        ...

    @abc.abstractmethod
    async def end_call(self, provider_call_id: str) -> dict:
        ...

    @abc.abstractmethod
    async def get_usage(self, *, since_iso: str, until_iso: str) -> dict:
        ...

    @abc.abstractmethod
    def validate_webhook(self, *, body: bytes, headers: dict, signature: str | None) -> bool:
        ...
