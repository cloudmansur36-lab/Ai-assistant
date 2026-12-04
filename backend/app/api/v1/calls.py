"""Call history, transcripts, summaries, take-over and analytics."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import client_ip, get_current_user
from app.core.errors import Conflict, NotFound
from app.models.calls import Call, Notification, TranscriptSegment
from app.models.identity import User
from app.schemas.call import (
    CallOut,
    CallUpdate,
    SummaryOut,
    TakeoverResponse,
    TranscriptSegmentIn,
    TranscriptSegmentOut,
)
from app.schemas.common import Message, Page
from app.services import audit, calls as calls_service
from app.services.ai.reasoner import reasoner

router = APIRouter(tags=["calls"])


@router.get("/calls", response_model=Page[CallOut])
async def list_calls(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = None,
    status: str | None = None,
    intent: str | None = None,
    language: str | None = None,
    requires_callback: bool | None = None,
    since_days: int | None = Query(default=None, ge=1, le=3650),
):
    stmt = select(Call).where(Call.user_id == user.id)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(Call.from_e164.ilike(like), Call.caller_name.ilike(like), Call.summary.ilike(like))
        )
    if status:
        stmt = stmt.where(Call.status == status)
    if intent:
        stmt = stmt.where(Call.intent == intent)
    if language:
        stmt = stmt.where(Call.language == language)
    if requires_callback is not None:
        stmt = stmt.where(Call.requires_callback.is_(requires_callback))
    if since_days:
        stmt = stmt.where(Call.created_at >= utcnow() - timedelta(days=since_days))

    total = (
        await session.execute(select(func.count()).select_from(stmt.subquery()))
    ).scalar_one()
    rows = await session.execute(
        stmt.order_by(Call.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return Page[CallOut](
        items=[CallOut.model_validate(c) for c in rows.scalars().all()],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/calls/{call_id}", response_model=CallOut)
async def get_call(
    call_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await calls_service.get_call(session, user_id=user.id, call_id=call_id)


@router.patch("/calls/{call_id}", response_model=CallOut)
async def update_call(
    call_id: str,
    payload: CallUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    call = await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    if payload.status and payload.status != call.status:
        await calls_service.transition(session, call, payload.status)
    for field in ("ended_at", "duration_seconds", "ai_seconds", "recording_url"):
        value = getattr(payload, field)
        if value is not None:
            setattr(call, field, value)
    await session.flush()
    return call


@router.get("/calls/{call_id}/transcript", response_model=list[TranscriptSegmentOut])
async def get_transcript(
    call_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    return await calls_service.segments_for(session, call_id)


@router.post("/calls/{call_id}/transcript", response_model=list[TranscriptSegmentOut])
async def append_transcript(
    call_id: str,
    segments: list[TranscriptSegmentIn],
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    call = await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    created = await calls_service.add_segments(
        session, call, [s.model_dump() for s in segments]
    )
    return [TranscriptSegmentOut.model_validate(s) for s in created]


@router.post("/calls/{call_id}/summary", response_model=SummaryOut)
async def generate_summary(
    call_id: str,
    force: bool = False,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    call = await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    if call.summary and not force:
        return SummaryOut(
            call_id=call.id,
            summary=call.summary,
            intent=call.intent or "other",
            urgency=call.urgency or "normal",
            requires_callback=call.requires_callback,
            important_points=call.important_points or [],
            extracted=call.extracted or {},
            confidence=call.confidence,
            source=call.summary_source or "cached",
            language=call.language,
        )
    await calls_service.finalize_call(session, call, user)
    return SummaryOut(
        call_id=call.id,
        summary=call.summary or "",
        intent=call.intent or "other",
        urgency=call.urgency or "normal",
        requires_callback=call.requires_callback,
        important_points=call.important_points or [],
        extracted=call.extracted or {},
        confidence=call.confidence,
        source=call.summary_source or "heuristic",
        language=call.language,
    )


@router.post("/calls/{call_id}/takeover", response_model=TakeoverResponse)
async def takeover(
    call_id: str,
    request: Request,
    agent_number: str | None = None,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    call = await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    result = await calls_service.request_takeover(
        session, call=call, agent_number=agent_number, owner=user
    )
    await audit.log(
        session,
        action="call.takeover",
        user_id=user.id,
        actor=user.email,
        target=call.id,
        meta={"state": call.takeover_state, "supported": result["supported"]},
        ip=client_ip(request),
    )
    return TakeoverResponse(
        call_id=call.id,
        takeover_state=call.takeover_state,
        supported=result["supported"],
        method=result["method"],
        message=result["message"],
    )


@router.post("/calls/{call_id}/end", response_model=Message)
async def end_call(
    call_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    call = await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    if call.status in {"completed", "failed", "blocked", "missed"}:
        raise Conflict("Call already finished")
    if call.provider_call_id:
        from app.integrations.telephony.registry import active_provider

        try:
            await active_provider().end_call(call.provider_call_id)
        except Exception:  # provider may not hold the call; state still closes
            pass
    await calls_service.transition(session, call, "completed")
    await calls_service.finalize_call(session, call, user)
    return Message(message="Call ended")


@router.delete("/calls/{call_id}", response_model=Message)
async def delete_call(
    call_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    call = await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    await session.delete(call)
    await audit.log(
        session,
        action="call.delete",
        user_id=user.id,
        actor=user.email,
        target=call_id,
        ip=client_ip(request),
    )
    return Message(message="Call and transcript deleted")


@router.get("/analytics/overview")
async def analytics_overview(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    days: int = Query(30, ge=1, le=365),
):
    since = utcnow() - timedelta(days=days)
    base = select(Call).where(Call.user_id == user.id, Call.created_at >= since)
    rows = list((await session.execute(base)).scalars().all())

    total = len(rows)
    handled = sum(1 for c in rows if c.status == "completed")
    screened = sum(1 for c in rows if c.screening_decision == "screen_with_ai")
    urgent = sum(1 for c in rows if c.urgency == "high")
    callbacks = sum(1 for c in rows if c.requires_callback)
    minutes = round(sum(c.duration_seconds for c in rows) / 60, 1)
    ai_minutes = round(sum(c.ai_seconds for c in rows) / 60, 1)

    by_intent: dict[str, int] = {}
    by_language: dict[str, int] = {}
    by_day: dict[str, int] = {}
    for call in rows:
        by_intent[call.intent or "unknown"] = by_intent.get(call.intent or "unknown", 0) + 1
        by_language[call.language or "unknown"] = by_language.get(call.language or "unknown", 0) + 1
        day = call.created_at.date().isoformat() if call.created_at else "unknown"
        by_day[day] = by_day.get(day, 0) + 1

    unread = (
        await session.execute(
            select(func.count()).select_from(Notification).where(
                Notification.user_id == user.id, Notification.read_at.is_(None)
            )
        )
    ).scalar_one()

    return {
        "window_days": days,
        "total_calls": total,
        "handled_by_ai": screened,
        "completed": handled,
        "urgent": urgent,
        "callbacks_required": callbacks,
        "talk_minutes": minutes,
        "ai_minutes": ai_minutes,
        "unread_notifications": unread,
        "by_intent": by_intent,
        "by_language": by_language,
        "by_day": by_day,
    }
