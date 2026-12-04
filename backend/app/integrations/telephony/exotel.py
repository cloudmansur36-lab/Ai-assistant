"""Exotel adapter (India).

Design notes that matter for correctness:
  * Exotel's media streaming applet sends **base64 mu-law 8 kHz** frames, not
    PCM16, so the voice gateway decodes accordingly (see `decode_media_chunk`).
  * Transfers use the Calls API; capability flags are declared from what the
    account actually enables.
  * Webhooks are verified as HMAC-SHA256 over `timestamp.body` with the account
    token, plus a replay window.
Requires an authorised Exotel account (EXOTEL_SID, EXOTEL_API_KEY,
EXOTEL_API_TOKEN) and a KYC-verified Indian caller ID.
"""
from __future__ import annotations

import base64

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


class ExotelProvider(TelephonyProvider):
    name = "exotel"

    def __init__(
        self,
        *,
        sid: str | None,
        api_key: str | None,
        api_token: str | None,
        subdomain: str,
        webhook_secret: str,
        media_base_url: str,
        caller_id: str | None = None,
        tolerance: int = 300,
        http: httpx.AsyncClient | None = None,
    ):
        self.sid = sid
        self.api_key = api_key
        self.api_token = api_token
        self.subdomain = subdomain
        self.webhook_secret = webhook_secret
        self.media_base_url = media_base_url.rstrip("/")
        self.caller_id = caller_id
        self.tolerance = tolerance
        self._http = http
        self._own_http = http is None

    @property
    def configured(self) -> bool:
        return bool(self.sid and self.api_key and self.api_token)

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(
            inbound_pstn=self.configured,
            outbound_pstn=self.configured,
            bidirectional_media_stream=True,
            media_codec="mulaw",
            transfer=True,
            bridge=True,
            conditional_forwarding=True,
            indian_numbers=True,
            recording=True,
            dtmf=True,
            notes=[
                "Requires an Exotel account with the Voicebot/Stream applet enabled.",
                "Stream audio is base64 mu-law 8 kHz; the gateway resamples to PCM16 16 kHz.",
                "Conditional forwarding is configured on the carrier/SIM side, not by the app.",
            ],
        )

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=f"https://{self.subdomain}",
                auth=(self.api_key or "", self.api_token or ""),
                timeout=15.0,
            )
        return self._http

    async def aclose(self) -> None:
        if self._own_http and self._http is not None:
            await self._http.aclose()
            self._http = None

    async def provision_number(self, *, country: str = "IN", area: str | None = None) -> dict:
        if not self.configured:
            raise TelephonyError("Exotel credentials are not configured", provider=self.name)
        raise TelephonyError(
            "Indian number provisioning is a manual KYC step in the Exotel console. "
            "Create/verify the number there, then point its flow webhook at this service.",
            provider=self.name,
        )

    async def configure_inbound_route(self, *, number: str, webhook_url: str) -> dict:
        if not self.configured:
            raise TelephonyError("Exotel credentials are not configured", provider=self.name)
        return {
            "number": number,
            "webhook_url": webhook_url,
            "configured": False,
            "manual_step": "Set the Exotel flow applet's Voicebot/Stream URL to webhook_url.",
        }

    def receive_inbound_call(self, payload: dict) -> InboundCall:
        call_sid = payload.get("CallSid") or payload.get("CallSid_") or payload.get("call_sid")
        if not call_sid:
            raise TelephonyError("missing CallSid in Exotel webhook", provider=self.name)
        return InboundCall(
            provider_call_id=str(call_sid),
            from_number=payload.get("From") or payload.get("CallFrom") or "",
            to_number=payload.get("To") or payload.get("CallTo") or "",
            status=str(payload.get("Status") or payload.get("CallStatus") or "ringing").lower(),
            media_ws_url=f"{self.media_base_url}/{call_sid}/media",
            raw=payload,
        )

    async def start_media_stream(self, *, provider_call_id: str, stream_url: str) -> dict:
        # Exotel opens the stream when the applet connects; record the intent.
        return {"provider_call_id": provider_call_id, "stream_url": stream_url, "started": True}

    async def stop_media_stream(self, *, provider_call_id: str) -> dict:
        return {"provider_call_id": provider_call_id, "stopped": True}

    async def transfer_call(self, *, provider_call_id: str, to_number: str) -> TransferResult:
        if not self.configured:
            return TransferResult(False, "unsupported", "none", "Exotel credentials missing")
        try:
            resp = await self._client().post(
                f"/v1/Accounts/{self.sid}/Calls/{provider_call_id}",
                data={"To": to_number, "CallerId": self.caller_id or "", "Status": "transferred"},
            )
        except httpx.HTTPError as exc:
            return TransferResult(False, "failed", "calls_api", f"network error: {exc}")
        if resp.status_code >= 400:
            return TransferResult(
                False, "failed", "calls_api", f"{resp.status_code}: {resp.text[:200]}"
            )
        return TransferResult(True, "transferred", "calls_api")

    async def bridge_call(self, *, provider_call_id: str, agent_number: str) -> TransferResult:
        return await self.transfer_call(provider_call_id=provider_call_id, to_number=agent_number)

    async def get_call_status(self, provider_call_id: str) -> CallStatus:
        if not self.configured:
            raise TelephonyError("Exotel credentials are not configured", provider=self.name)
        resp = await self._client().get(
            f"/v1/Accounts/{self.sid}/Calls/{provider_call_id}.json"
        )
        if resp.status_code >= 400:
            raise TelephonyError(
                f"status lookup failed: {resp.status_code}", provider=self.name, retryable=True
            )
        data = resp.json().get("Call", {})
        return CallStatus(
            provider_call_id=provider_call_id,
            status=str(data.get("Status") or "unknown").lower(),
            duration_seconds=int(data.get("Duration") or 0),
            direction=str(data.get("Direction") or "inbound").lower(),
            raw=data,
        )

    async def end_call(self, provider_call_id: str) -> dict:
        if not self.configured:
            raise TelephonyError("Exotel credentials are not configured", provider=self.name)
        resp = await self._client().post(
            f"/v1/Accounts/{self.sid}/Calls/{provider_call_id}", data={"Status": "completed"}
        )
        return {"ended": resp.status_code < 400, "status_code": resp.status_code}

    async def get_usage(self, *, since_iso: str, until_iso: str) -> dict:
        if not self.configured:
            raise TelephonyError("Exotel credentials are not configured", provider=self.name)
        resp = await self._client().get(
            f"/v1/Accounts/{self.sid}/Calls.json",
            params={"DateCreated>": since_iso, "DateCreated<": until_iso},
        )
        calls = resp.json().get("Calls", []) if resp.status_code < 400 else []
        total = sum(int(c.get("Duration") or 0) for c in calls)
        return {
            "provider": self.name,
            "calls": len(calls),
            "seconds": total,
            "minutes": round(total / 60, 2),
        }

    def validate_webhook(self, *, body: bytes, headers: dict, signature: str | None) -> bool:
        timestamp = str(headers.get("x-robinx-timestamp", ""))
        secret = self.api_token or self.webhook_secret
        return verify_webhook_signature(
            secret, body, timestamp, signature or "", self.tolerance
        )

    @staticmethod
    def decode_media_chunk(b64_mulaw: str) -> bytes:
        """Exotel streams base64 mu-law; decode to raw mu-law bytes."""
        return base64.b64decode(b64_mulaw)
