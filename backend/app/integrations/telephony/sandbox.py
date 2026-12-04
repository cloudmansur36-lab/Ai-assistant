"""Local sandbox provider.

Implements the full contract without any vendor account so the end-to-end flow
(webhook -> voice session -> transcript -> summary) can be exercised in
development and in CI. It is clearly labelled as non-PSTN.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.core.security import verify_webhook_signature
from app.integrations.telephony.base import (
    CallStatus,
    Capabilities,
    InboundCall,
    TelephonyError,
    TelephonyProvider,
    TransferResult,
)


class SandboxProvider(TelephonyProvider):
    name = "sandbox"

    def __init__(self, *, webhook_secret: str, media_base_url: str, tolerance: int = 300):
        self._secret = webhook_secret
        self._media_base = media_base_url.rstrip("/")
        self._tolerance = tolerance
        self._calls: dict[str, dict] = {}

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(
            inbound_pstn=False,
            outbound_pstn=False,
            bidirectional_media_stream=True,
            media_codec="pcm16",
            transfer=True,
            bridge=True,
            conditional_forwarding=False,
            indian_numbers=False,
            recording=False,
            dtmf=True,
            notes=[
                "Test-only provider: no PSTN reachability.",
                "Media codec is 16-bit PCM at 8 kHz to mimic a G.711 bridge.",
            ],
        )

    async def provision_number(self, *, country: str = "IN", area: str | None = None) -> dict:
        return {
            "number": f"+1000{uuid.uuid4().int % 10_000_000:07d}",
            "status": "active",
            "provider": self.name,
        }

    async def configure_inbound_route(self, *, number: str, webhook_url: str) -> dict:
        return {"number": number, "webhook_url": webhook_url, "configured": True}

    def receive_inbound_call(self, payload: dict) -> InboundCall:
        call_id = payload.get("CallSid") or payload.get("call_id") or uuid.uuid4().hex
        self._calls[str(call_id)] = {"status": "ringing"}
        return InboundCall(
            provider_call_id=str(call_id),
            from_number=payload.get("From", "+10000000000"),
            to_number=payload.get("To", "+10000000001"),
            status=str(payload.get("Status", "ringing")).lower(),
            media_ws_url=f"{self._media_base}/{call_id}/media",
            raw=payload,
        )

    async def start_media_stream(self, *, provider_call_id: str, stream_url: str) -> dict:
        return {"provider_call_id": provider_call_id, "stream_url": stream_url, "started": True}

    async def stop_media_stream(self, *, provider_call_id: str) -> dict:
        return {"provider_call_id": provider_call_id, "stopped": True}

    async def transfer_call(self, *, provider_call_id: str, to_number: str) -> TransferResult:
        self._calls.setdefault(provider_call_id, {})["status"] = "transferred"
        return TransferResult(True, "transferred", "sip_refer", f"Sandbox transfer to {to_number}")

    async def bridge_call(self, *, provider_call_id: str, agent_number: str) -> TransferResult:
        self._calls.setdefault(provider_call_id, {})["status"] = "bridged"
        return TransferResult(True, "bridged", "bridge", f"Sandbox bridge to {agent_number}")

    async def get_call_status(self, provider_call_id: str) -> CallStatus:
        record = self._calls.get(provider_call_id)
        if record is None:
            raise TelephonyError("unknown call", provider=self.name)
        return CallStatus(provider_call_id, record.get("status", "unknown"))

    async def end_call(self, provider_call_id: str) -> dict:
        self._calls.setdefault(provider_call_id, {})["status"] = "completed"
        return {"ended": True, "at": datetime.now(timezone.utc).isoformat()}

    async def get_usage(self, *, since_iso: str, until_iso: str) -> dict:
        return {"provider": self.name, "minutes": 0, "since": since_iso, "until": until_iso}

    def validate_webhook(self, *, body: bytes, headers: dict, signature: str | None) -> bool:
        timestamp = str(headers.get("x-robinx-timestamp", ""))
        return verify_webhook_signature(
            self._secret, body, timestamp, signature or "", self._tolerance
        )
