"""Knowlarity (India) adapter.

Knowlarity's inbound callback is form-encoded, so `receive_inbound_call` accepts
an already-parsed payload. Media-streaming availability depends on the Virtual
Number product and must be confirmed on the account before the capability is
treated as operational.
"""
from __future__ import annotations

import httpx

from app.core.security import verify_webhook_signature
from app.integrations.telephony.base import (
    CallStatus,
    Capabilities,
    InboundCall,
    TelephonyError,
    TelephonyProvider,
    TransferResult,
)


class KnowlarityProvider(TelephonyProvider):
    name = "knowlarity"

    def __init__(
        self,
        *,
        api_key: str | None,
        sr_number: str | None,
        webhook_secret: str,
        media_base_url: str,
        base_url: str = "https://kpi.knowlarity.com",
        tolerance: int = 300,
        http: httpx.AsyncClient | None = None,
    ):
        self.api_key = api_key
        self.sr_number = sr_number
        self.webhook_secret = webhook_secret
        self.media_base_url = media_base_url.rstrip("/")
        self.base_url = base_url
        self.tolerance = tolerance
        self._http = http

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.sr_number)

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(
            inbound_pstn=self.configured,
            outbound_pstn=self.configured,
            bidirectional_media_stream=self.configured,
            media_codec="pcm16",
            transfer=True,
            bridge=True,
            conditional_forwarding=False,
            indian_numbers=True,
            recording=True,
            dtmf=False,
            notes=[
                "Media streaming must be enabled per Virtual Number by Knowlarity support.",
                "Conditional forwarding is not exposed through their API.",
            ],
        )

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": f"Bearer {self.api_key or ''}"},
                timeout=15.0,
            )
        return self._http

    async def provision_number(self, *, country: str = "IN", area: str | None = None) -> dict:
        if not self.configured:
            raise TelephonyError("Knowlarity credentials are not configured", provider=self.name)
        raise TelephonyError(
            "Number provisioning requires Knowlarity KYC. Add the number in their console "
            "and register this service's webhook as the inbound callback.",
            provider=self.name,
        )

    async def configure_inbound_route(self, *, number: str, webhook_url: str) -> dict:
        return {
            "number": number,
            "webhook_url": webhook_url,
            "configured": False,
            "manual_step": "Register webhook_url as the inbound callback for this SR number.",
        }

    def receive_inbound_call(self, payload: dict) -> InboundCall:
        call_id = payload.get("call_id") or payload.get("uuid") or payload.get("id")
        if not call_id:
            raise TelephonyError("missing call id in Knowlarity callback", provider=self.name)
        return InboundCall(
            provider_call_id=str(call_id),
            from_number=str(payload.get("customer_number") or payload.get("caller") or ""),
            to_number=str(payload.get("virtual_number") or self.sr_number or ""),
            status=str(payload.get("status") or "ringing").lower(),
            media_ws_url=f"{self.media_base_url}/{call_id}/media",
            raw=payload,
        )

    async def start_media_stream(self, *, provider_call_id: str, stream_url: str) -> dict:
        return {"provider_call_id": provider_call_id, "stream_url": stream_url, "started": True}

    async def stop_media_stream(self, *, provider_call_id: str) -> dict:
        return {"provider_call_id": provider_call_id, "stopped": True}

    async def transfer_call(self, *, provider_call_id: str, to_number: str) -> TransferResult:
        if not self.configured:
            return TransferResult(False, "unsupported", "none", "Knowlarity credentials missing")
        try:
            resp = await self._client().post(
                "/kpi/v1/call/transfer", json={"call_id": provider_call_id, "to": to_number}
            )
        except httpx.HTTPError as exc:
            return TransferResult(False, "failed", "transfer_api", str(exc))
        if resp.status_code >= 400:
            return TransferResult(False, "failed", "transfer_api", resp.text[:200])
        return TransferResult(True, "transferred", "transfer_api")

    async def bridge_call(self, *, provider_call_id: str, agent_number: str) -> TransferResult:
        return await self.transfer_call(provider_call_id=provider_call_id, to_number=agent_number)

    async def get_call_status(self, provider_call_id: str) -> CallStatus:
        if not self.configured:
            raise TelephonyError("Knowlarity credentials are not configured", provider=self.name)
        resp = await self._client().get(f"/kpi/v1/call/{provider_call_id}")
        data = resp.json() if resp.status_code < 400 else {}
        return CallStatus(provider_call_id, str(data.get("status", "unknown")).lower(), raw=data)

    async def end_call(self, provider_call_id: str) -> dict:
        if not self.configured:
            raise TelephonyError("Knowlarity credentials are not configured", provider=self.name)
        resp = await self._client().post(f"/kpi/v1/call/{provider_call_id}/hangup")
        return {"ended": resp.status_code < 400}

    async def get_usage(self, *, since_iso: str, until_iso: str) -> dict:
        if not self.configured:
            raise TelephonyError("Knowlarity credentials are not configured", provider=self.name)
        resp = await self._client().get(
            "/kpi/v1/reports/calls", params={"start": since_iso, "end": until_iso}
        )
        rows = resp.json().get("data", []) if resp.status_code < 400 else []
        seconds = sum(int(r.get("duration") or 0) for r in rows)
        return {
            "provider": self.name,
            "calls": len(rows),
            "seconds": seconds,
            "minutes": round(seconds / 60, 2),
        }

    def validate_webhook(self, *, body: bytes, headers: dict, signature: str | None) -> bool:
        timestamp = str(headers.get("x-robinx-timestamp", ""))
        return verify_webhook_signature(
            self.webhook_secret, body, timestamp, signature or "", self.tolerance
        )
