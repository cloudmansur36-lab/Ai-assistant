"""Administrator API.

Privacy rule: call transcripts and recordings are NOT included in admin list
responses. Reading a specific transcript requires a `purpose` string, is
audit-logged, and is refused for any other role.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session, utcnow
from app.core.deps import client_ip, require_admin
from app.core.errors import Forbidden, NotFound
from app.integrations.telephony.registry import CAPABILITY_MATRIX, active_provider
from app.models.billing import UsageEvent
from app.models.calls import Call, CallRule, Notification, TranscriptSegment
from app.models.identity import AuditLog, Device, User
from app.schemas.common import Message
from app.services import audit
from app.services.ai.reasoner import reasoner

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/overview")
async def overview(
    admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)
):
    since = utcnow() - timedelta(days=1)
    users = (await session.execute(select(func.count()).select_from(User))).scalar_one()
    calls_24h = (
        await session.execute(
            select(func.count()).select_from(Call).where(Call.created_at >= since)
        )
    ).scalar_one()
    active_sessions = (
        await session.execute(
            select(func.count())
            .select_from(Call)
            .where(Call.status.in_(["ai_active", "bridging", "takeover_requested"]))
        )
    ).scalar_one()
    failed = (
        await session.execute(
            select(func.count()).select_from(Call).where(Call.status == "failed", Call.created_at >= since)
        )
    ).scalar_one()
    provider = active_provider()
    return {
        "users": users,
        "calls_24h": calls_24h,
        "active_sessions": active_sessions,
        "failed_calls_24h": failed,
        "telephony": {
            "active": provider.name,
            "capabilities": provider.capabilities.as_dict(),
            "matrix": CAPABILITY_MATRIX,
        },
        "ai": {
            "enabled": reasoner.enabled,
            "provider": reasoner.provider,
            "live_model": settings.gemini_live_model,
            "reasoning_model": reasoner.model,
        },
        "env": settings.env,
    }


@router.get("/users")
async def list_users(
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(50, ge=1, le=200),
):
    rows = (
        await session.execute(select(User).order_by(User.created_at.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "display_name": u.display_name,
            "plan": u.plan,
            "role": u.role,
            "is_active": u.is_active,
            "is_deleted": u.is_deleted,
            "created_at": u.created_at,
            "last_login_at": u.last_login_at,
        }
        for u in rows
    ]


@router.post("/users/{user_id}/suspend", response_model=Message)
async def suspend_user(
    user_id: str,
    request: Request,
    suspend: bool = True,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    user = await session.get(User, user_id)
    if not user:
        raise NotFound("User not found")
    if user.id == admin.id and suspend:
        raise Forbidden("You cannot suspend your own account")
    user.is_active = not suspend
    await audit.log(
        session,
        action="admin.suspend_user" if suspend else "admin.unsuspend_user",
        user_id=admin.id,
        actor=admin.email,
        target=user_id,
        ip=client_ip(request),
    )
    return Message(message="User suspended" if suspend else "User reactivated")


@router.get("/devices")
async def list_devices(
    admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)
):
    rows = (await session.execute(select(Device).order_by(Device.created_at.desc()).limit(200))).scalars().all()
    return [
        {
            "id": d.id,
            "user_id": d.user_id,
            "name": d.name,
            "manufacturer": d.manufacturer,
            "model": d.model,
            "android_version": d.android_version,
            "screening_role": d.screening_role,
            "last_seen_at": d.last_seen_at,
        }
        for d in rows
    ]


@router.get("/calls")
async def list_calls(
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    status: str | None = None,
    limit: int = Query(50, ge=1, le=200),
):
    stmt = select(Call).order_by(Call.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(Call.status == status)
    rows = (await session.execute(stmt)).scalars().all()
    # Deliberately no transcript, recording URL or extracted PII here.
    return [
        {
            "id": c.id,
            "user_id": c.user_id,
            "from_masked": c.from_e164[-4:].rjust(4, "*"),
            "status": c.status,
            "provider": c.provider,
            "language": c.language,
            "intent": c.intent,
            "urgency": c.urgency,
            "duration_seconds": c.duration_seconds,
            "created_at": c.created_at,
            "takeover_state": c.takeover_state,
        }
        for c in rows
    ]


@router.get("/calls/{call_id}/transcript")
async def read_transcript_for_support(
    call_id: str,
    request: Request,
    purpose: str = Query(
        ..., min_length=10, description="Support ticket reference and justification"
    ),
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    call = await session.get(Call, call_id)
    if not call:
        raise NotFound("Call not found")
    rows = (
        await session.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.call_id == call_id)
            .order_by(TranscriptSegment.seq)
        )
    ).scalars().all()
    await audit.log(
        session,
        action="admin.transcript_access",
        user_id=admin.id,
        actor=admin.email,
        target=call_id,
        meta={"purpose": purpose, "segments": len(rows)},
        ip=client_ip(request),
        commit=True,
    )
    return {
        "call_id": call_id,
        "purpose": purpose,
        "segments": [
            {"seq": s.seq, "speaker": s.speaker, "text": s.text, "language": s.language}
            for s in rows
        ],
    }


@router.get("/audit")
async def audit_trail(
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(100, ge=1, le=500),
):
    rows = await audit.recent(session, limit=limit)
    return [
        {
            "id": a.id,
            "action": a.action,
            "actor": a.actor,
            "user_id": a.user_id,
            "target": a.target,
            "meta": a.meta,
            "ip": a.ip,
            "created_at": a.created_at,
        }
        for a in rows
    ]


@router.get("/abuse")
async def abuse_report(
    admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)
):
    spam = (
        await session.execute(
            select(Call).where(Call.spam_score >= 0.7).order_by(Call.created_at.desc()).limit(100)
        )
    ).scalars().all()
    realtime = (
        await session.execute(
            select(UsageEvent)
            .where(UsageEvent.kind == "ai_minute", UsageEvent.occurred_at >= utcnow() - timedelta(hours=24))
        )
    ).scalars().all()
    return {
        "flagged_calls": [
            {"id": c.id, "from_masked": c.from_e164[-4:].rjust(4, "*"), "score": c.spam_score}
            for c in spam
        ],
        "ai_minutes_24h": round(sum(e.quantity for e in realtime), 2),
    }


@router.get("/usage")
async def platform_usage(
    admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)
):
    rows = (
        await session.execute(
            select(UsageEvent.kind, func.sum(UsageEvent.quantity), func.sum(UsageEvent.quantity * UsageEvent.unit_cost_paise))
            .group_by(UsageEvent.kind)
        )
    ).all()
    return {
        "by_kind": [
            {"kind": kind, "minutes": round(float(minutes or 0), 2), "cost_paise": int(cost or 0)}
            for kind, minutes, cost in rows
        ]
    }


@router.post("/retention/run", response_model=Message)
async def run_retention(
    request: Request,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    """Delete call data older than each owner's retention window."""
    users = (await session.execute(select(User))).scalars().all()
    deleted = 0
    for user in users:
        cutoff = utcnow() - timedelta(days=user.retention_days or 180)
        stale = (
            await session.execute(
                select(Call).where(Call.user_id == user.id, Call.created_at < cutoff)
            )
        ).scalars().all()
        for call in stale:
            await session.delete(call)
            deleted += 1
    await audit.log(
        session,
        action="admin.retention_run",
        user_id=admin.id,
        actor=admin.email,
        meta={"calls_deleted": deleted},
        ip=client_ip(request),
    )
    return Message(message=f"Retention pass removed {deleted} call(s)")


@router.get("/rules")
async def list_all_rules(
    admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)
):
    rows = (await session.execute(select(CallRule))).scalars().all()
    return [{"id": r.id, "user_id": r.user_id, "name": r.name, "mode": r.mode, "enabled": r.enabled} for r in rows]


@router.get("/notifications")
async def notification_stats(
    admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)
):
    total = (await session.execute(select(func.count()).select_from(Notification))).scalar_one()
    unread = (
        await session.execute(
            select(func.count()).select_from(Notification).where(Notification.read_at.is_(None))
        )
    ).scalar_one()
    return {"total": total, "unread": unread}
