"""Generic SIP provider adapter.

Media always arrives at the voice gateway as 16-bit PCM over WebSocket, which is
what Asterisk/FreeSWITCH deliver after transcoding to `AudioSocket` or
`chan_websocket`. Vendor-neutral REST control actions (transfer, bridge, hangup)
go to a small SIP gateway control API configured with SIP_WS_URL.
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


class SipProvider(TelephonyProvider):
    name = "sip"

    def __init__(
        self,
        *,
        control_url: str | None,
        webhook_secret: str,
        media_base_url: str,
        tolerance: int = 300,
        http: httpx.AsyncClient | None = None,
    ):
        self.control_url = (control_url or "").rstrip("/")
        self.webhook_secret = webhook_secret
        self.media_base_url = media_base_url.rstrip("/")
        self.tolerance = tolerance
        self._http = http

    @property
    def configured(self) -> bool:
        return bool(self.control_url)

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
            indian_numbers=self.configured,
            recording=True,
            dtmf=True,
            notes=[
                "Requires your own SIP trunk/ARI gateway with an Indian DID.",
                "Transfer is a SIP REFER issued through the gateway control API.",
            ],
        )

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(base_url=self.control_url, timeout=10.0)
        return self._http

    async def provision_number(self, *, country: str = "IN", area: str | None = None) -> dict:
        raise TelephonyError(
            "SIP DIDs come from your trunk provider; add the DID there and map it to the gateway.",
            provider=self.name,
        )

    async def configure_inbound_route(self, *, number: str, webhook_url: str) -> dict:
        return {"number": number, "webhook_url": webhook_url, "configured": self.configured}

    def receive_inbound_call(self, payload: dict) -> InboundCall:
        call_id = payload.get("call_id") or payload.get("channel_id")
        if not call_id:
            raise TelephonyError("missing channel id in SIP event", provider=self.name)
        return InboundCall(
            provider_call_id=str(call_id),
            from_number=str(payload.get("from") or payload.get("caller") or ""),
            to_number=str(payload.get("to") or ""),
            status=str(payload.get("status") or "ringing").lower(),
            media_ws_url=f"{self.media_base_url}/{call_id}/media",
            raw=payload,
        )

    async def start_media_stream(self, *, provider_call_id: str, stream_url: str) -> dict:
        if not self.configured:
            raise TelephonyError("SIP control URL missing", provider=self.name)
        resp = await self._client().post(
            f"/channels/{provider_call_id}/media", json={"url": stream_url, "format": "pcm16"}
        )
        return {"started": resp.status_code < 400, "status_code": resp.status_code}

    async def stop_media_stream(self, *, provider_call_id: str) -> dict:
        if not self.configured:
            return {"stopped": False}
        resp = await self._client().delete(f"/channels/{provider_call_id}/media")
        return {"stopped": resp.status_code < 400}

    async def transfer_call(self, *, provider_call_id: str, to_number: str) -> TransferResult:
        if not self.configured:
            return TransferResult(False, "unsupported", "none", "SIP control URL missing")
        resp = await self._client().post(
            f"/channels/{provider_call_id}/transfer", json={"to": to_number, "method": "refer"}
        )
        ok = resp.status_code < 400
        return TransferResult(ok, "transferred" if ok else "failed", "sip_refer", resp.text[:200])

    async def bridge_call(self, *, provider_call_id: str, agent_number: str) -> TransferResult:
        if not self.configured:
            return TransferResult(False, "unsupported", "none", "SIP control URL missing")
        resp = await self._client().post(
            f"/channels/{provider_call_id}/bridge", json={"to": agent_number}
        )
        ok = resp.status_code < 400
        return TransferResult(ok, "bridged" if ok else "failed", "bridge", resp.text[:200])

    async def get_call_status(self, provider_call_id: str) -> CallStatus:
        if not self.configured:
            raise TelephonyError("SIP control URL missing", provider=self.name)
        resp = await self._client().get(f"/channels/{provider_call_id}")
        data = resp.json() if resp.status_code < 400 else {}
        return CallStatus(provider_call_id, str(data.get("state", "unknown")).lower(), raw=data)

    async def end_call(self, provider_call_id: str) -> dict:
        if not self.configured:
            return {"ended": False}
        resp = await self._client().delete(f"/channels/{provider_call_id}")
        return {"ended": resp.status_code < 400}

    async def get_usage(self, *, since_iso: str, until_iso: str) -> dict:
        if not self.configured:
            return {"provider": self.name, "minutes": 0}
        resp = await self._client().get("/cdr", params={"from": since_iso, "to": until_iso})
        rows = resp.json().get("items", []) if resp.status_code < 400 else []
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
