"""Notification inbox and the daily AI call digest."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import get_current_user
from app.core.errors import NotFound
from app.models.calls import Call, Notification
from app.models.identity import User
from app.schemas.common import Message
from app.services import notifications as notif_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
async def list_notifications(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=200),
):
    rows = await notif_service.list_notifications(
        session, user.id, unread_only=unread_only, limit=limit
    )
    return [
        {
            "id": n.id,
            "kind": n.kind,
            "title": n.title,
            "body": n.body,
            "call_id": n.call_id,
            "delivered": n.delivered,
            "read": n.read_at is not None,
            "created_at": n.created_at,
        }
        for n in rows
    ]


@router.post("/{notification_id}/read", response_model=Message)
async def mark_read(
    notification_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    notification = await session.get(Notification, notification_id)
    if not notification or notification.user_id != user.id:
        raise NotFound("Notification not found")
    await notif_service.mark_read(session, notification)
    return Message(message="Marked read")


@router.post("/read-all", response_model=Message)
async def mark_all_read(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    rows = await notif_service.list_notifications(session, user.id, unread_only=True, limit=200)
    for row in rows:
        await notif_service.mark_read(session, row)
    return Message(message=f"Marked {len(rows)} notifications read")


@router.get("/digest")
async def daily_digest(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    hours: int = Query(24, ge=1, le=168),
):
    """Daily AI call digest — the same data the scheduled push summarises."""
    since = utcnow() - timedelta(hours=hours)
    rows = list(
        (
            await session.execute(
                select(Call)
                .where(Call.user_id == user.id, Call.created_at >= since)
                .order_by(Call.created_at.desc())
            )
        ).scalars().all()
    )
    urgent = [c for c in rows if c.urgency == "high"]
    callbacks = [c for c in rows if c.requires_callback]

    lines = []
    if not rows:
        lines.append("No calls in this period.")
    else:
        lines.append(f"{len(rows)} call(s) handled, {len(urgent)} urgent, {len(callbacks)} need a callback.")
        for call in rows[:10]:
            who = call.caller_name or call.from_e164
            lines.append(f"• {who}: {call.summary or 'no summary'}")

    return {
        "window_hours": hours,
        "call_count": len(rows),
        "urgent_count": len(urgent),
        "callback_count": len(callbacks),
        "digest": "\n".join(lines),
    }


@router.post("/digest/push", response_model=Message)
async def push_digest(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    since = utcnow() - timedelta(hours=24)
    count = (
        await session.execute(
            select(func.count()).select_from(Call).where(
                Call.user_id == user.id, Call.created_at >= since
            )
        )
    ).scalar_one()
    await notif_service.create_notification(
        session,
        user_id=user.id,
        kind="digest",
        title="Your daily RobinX AI digest",
        body=f"{count} call(s) handled in the last 24 hours. Open the app for details.",
        push=True,
    )
    return Message(message="Digest queued")
