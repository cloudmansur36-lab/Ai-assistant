"""Internal service-to-service API used by the voice gateway.

Separated from the public API so the gateway never needs a user token, and so
these routes can be network-restricted (Cloud Run ingress + service token).
"""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session
from app.core.errors import NotFound, Unauthorized
from app.models.calls import Call
from app.models.identity import KnowledgeEntry, User
from app.schemas.call import TranscriptSegmentIn
from app.schemas.common import Message
from app.services import calls as calls_service
from app.services.ai.agent import build_system_instruction

router = APIRouter(prefix="/internal", tags=["internal"])


async def require_service_token(x_service_token: str = Header(default="")) -> None:
    expected = settings.internal_service_token
    if not expected or not hmac.compare_digest(x_service_token, expected):
        raise Unauthorized("Invalid service token")


@router.get("/sessions/{call_id}/bootstrap", dependencies=[Depends(require_service_token)])
async def session_bootstrap(call_id: str, session: AsyncSession = Depends(get_session)):
    call = await session.get(Call, call_id)
    if not call:
        raise NotFound("Call not found")
    owner = await session.get(User, call.user_id)
    if not owner:
        raise NotFound("Owner not found")

    knowledge = (
        await session.execute(
            select(KnowledgeEntry).where(
                KnowledgeEntry.user_id == owner.id, KnowledgeEntry.approved_for_ai.is_(True)
            )
        )
    ).scalars().all()

    common_language_codes = {
        "en": "en-IN",
        "hi": "hi-IN",
        "bn": "bn-IN",
        "ta": "ta-IN",
        "te": "te-IN",
        "kn": "kn-IN",
        "ml": "ml-IN",
        "mr": "mr-IN",
        "gu": "gu-IN",
        "pa": "pa-IN",
        "ur": "ur-IN",
    }
    primary = (owner.preferred_languages or ["en"])[0]
    instruction = build_system_instruction(
        owner_name=owner.display_name or "the owner",
        agent_name=owner.agent_name or settings.agent_name,
        preferred_languages=owner.preferred_languages or ["en", "hi"],
        knowledge=[{"title": k.title, "content": k.content} for k in knowledge],
        business_mode=owner.plan == "business",
    )
    return {
        "call_id": call.id,
        "user_id": owner.id,
        "caller_number": call.from_e164,
        "system_instruction": instruction,
        "voice": owner.agent_voice or settings.gemini_voice,
        "language_code": common_language_codes.get(primary, "en-IN"),
        "greeting": settings.agent_greeting,
        "ai_seconds_used": call.ai_seconds,
        "recording_consented": bool(owner.recording_enabled and owner.recording_consent_at),
    }


@router.post("/calls/{call_id}/transcript", dependencies=[Depends(require_service_token)])
async def internal_transcript(
    call_id: str,
    segments: list[TranscriptSegmentIn],
    session: AsyncSession = Depends(get_session),
):
    call = await session.get(Call, call_id)
    if not call:
        raise NotFound("Call not found")
    created = await calls_service.add_segments(session, call, [s.model_dump() for s in segments])
    return {"accepted": len(created)}


@router.post("/calls/{call_id}/ai-seconds", dependencies=[Depends(require_service_token)])
async def internal_ai_seconds(
    call_id: str,
    seconds: float,
    session: AsyncSession = Depends(get_session),
):
    call = await session.get(Call, call_id)
    if not call:
        raise NotFound("Call not found")
    call.ai_seconds = max(call.ai_seconds, int(seconds))
    await session.flush()
    return {"ai_seconds": call.ai_seconds}


@router.post("/calls/{call_id}/finalize", dependencies=[Depends(require_service_token)])
async def internal_finalize(
    call_id: str,
    session: AsyncSession = Depends(get_session),
):
    call = await session.get(Call, call_id)
    if not call:
        raise NotFound("Call not found")
    owner = await session.get(User, call.user_id)
    if not owner:
        raise NotFound("Owner not found")
    if call.status not in {"completed", "failed", "blocked", "missed"}:
        call.status = "completed"
    await calls_service.finalize_call(session, call, owner)
    return Message(message="Call finalised")
