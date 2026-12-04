"""Provider registry, capability matrix and webhook verification."""
from __future__ import annotations

from functools import lru_cache

from app.core.config import settings
from app.core.errors import DependencyUnavailable
from app.integrations.telephony.base import TelephonyProvider
from app.integrations.telephony.exotel import ExotelProvider
from app.integrations.telephony.knowlarity import KnowlarityProvider
from app.integrations.telephony.sandbox import SandboxProvider
from app.integrations.telephony.sip import SipProvider


def build_provider(name: str | None = None) -> TelephonyProvider:
    key = (name or settings.telephony_provider).lower()
    common = {
        "webhook_secret": settings.telephony_webhook_secret,
        "media_base_url": settings.media_stream_public_url,
        "tolerance": settings.telephony_webhook_tolerance_seconds,
    }
    if key == "sandbox":
        return SandboxProvider(**common)
    if key == "exotel":
        return ExotelProvider(
            sid=settings.exotel_sid,
            api_key=settings.exotel_api_key,
            api_token=settings.exotel_api_token,
            subdomain=settings.exotel_subdomain,
            caller_id=settings.exotel_caller_id,
            **common,
        )
    if key == "knowlarity":
        return KnowlarityProvider(
            api_key=settings.knowlarity_api_key,
            sr_number=settings.knowlarity_sr_number,
            **common,
        )
    if key == "sip":
        return SipProvider(control_url=settings.sip_ws_url, **common)
    raise DependencyUnavailable(f"Unknown telephony provider '{key}'")


def provider_for_webhook(name: str) -> TelephonyProvider:
    """Webhook routes are provider-specific so a signature is always checked
    against the correct secret, independent of the active outbound provider."""
    return build_provider(name)


@lru_cache
def active_provider() -> TelephonyProvider:
    return build_provider()


CAPABILITY_MATRIX = {
    "sandbox": {
        "pstn": False,
        "media_stream": True,
        "transfer": True,
        "conditional_forwarding": False,
        "india": False,
        "status": "test-only",
    },
    "exotel": {
        "pstn": True,
        "media_stream": True,
        "transfer": True,
        "conditional_forwarding": True,
        "india": True,
        "status": "requires account + KYC",
    },
    "knowlarity": {
        "pstn": True,
        "media_stream": "per-number",
        "transfer": True,
        "conditional_forwarding": False,
        "india": True,
        "status": "requires account + media add-on",
    },
    "sip": {
        "pstn": True,
        "media_stream": True,
        "transfer": True,
        "conditional_forwarding": False,
        "india": "depends on trunk DID",
        "status": "self-hosted gateway required",
    },
}
