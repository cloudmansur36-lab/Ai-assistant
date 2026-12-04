"""Health, readiness and AI/telephony status.

Status values are derived from configuration and live probes, never hardcoded
"ok". A dependency that is not configured reports `unconfigured`, so the admin
dashboard cannot show a feature as working when it is not.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session
from app.integrations.telephony.registry import active_provider
from app.schemas.call import AiStatus
from app.services.ai.reasoner import reasoner
from app.services.ai.language import SUPPORTED_LANGUAGES

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    return {"status": "ok", "service": settings.app_name, "env": settings.env}


@router.get("/health/ready")
async def ready(session: AsyncSession = Depends(get_session)):
    checks: dict[str, str] = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # pragma: no cover - depends on infra
        checks["database"] = f"error: {exc}"

    provider = active_provider()
    caps = provider.capabilities
    checks["telephony"] = (
        "configured" if caps.inbound_pstn else "unconfigured (sandbox or missing credentials)"
    )
    checks["ai_text"] = (
        f"configured ({reasoner.provider})" if reasoner.enabled
        else "unconfigured (no FREEBUFF_API_KEY / GEMINI_API_KEY)"
    )
    checks["live_voice"] = "configured" if settings.gemini_enabled else "unconfigured (needs a realtime API key)"
    checks["firebase"] = "configured" if settings.firebase_project_id else "unconfigured"
    checks["fcm"] = "configured" if settings.fcm_server_key else "unconfigured"
    checks["billing"] = settings.billing_provider if settings.razorpay_key_id else "manual"

    ready_state = checks["database"] == "ok"
    return {"ready": ready_state, "checks": checks}


@router.get("/ai/status", response_model=AiStatus)
async def ai_status():
    return AiStatus(
        enabled=reasoner.enabled,
        mode=reasoner.mode,
        provider=reasoner.provider,
        live_model=settings.gemini_live_model,
        reasoning_model=reasoner.model,
        languages=list(SUPPORTED_LANGUAGES.keys()),
    )


@router.get("/config/public")
async def public_config():
    """Safe, non-secret values the app needs to render feature availability."""
    provider = active_provider()
    return {
        "app_name": settings.app_name,
        "tagline": settings.brand_tagline,
        "env": settings.env,
        "agent_name": settings.agent_name,
        "greeting": settings.agent_greeting,
        "default_voice": settings.gemini_voice,
        "telephony_provider": provider.name,
        "telephony_capabilities": provider.capabilities.as_dict(),
        "ai_enabled": reasoner.enabled,
        "ai_provider": reasoner.provider,
        "live_voice_enabled": settings.gemini_enabled,
        "languages": SUPPORTED_LANGUAGES,
        "billing_provider": settings.billing_provider,
        "currency": settings.currency,
        "screening_latency_budget_ms": 4500,
    }
