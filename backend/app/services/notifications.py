"""Notifications: persisted inbox plus best-effort FCM push.

Delivery is only marked `delivered` when FCM accepts the message. Without
FCM_SERVER_KEY configured, notifications are stored and delivered on the next
app sync — we never claim a push succeeded when it did not.
"""
from __future__ import annotations

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import utcnow
from app.models.calls import Notification
from app.models.identity import Device

logger = logging.getLogger(__name__)

FCM_URL = "https://fcm.googleapis.com/fcm/send"


async def create_notification(
    session: AsyncSession,
    *,
    user_id: str,
    title: str,
    body: str,
    kind: str = "call_summary",
    call_id: str | None = None,
    push: bool = True,
) -> Notification:
    notification = Notification(user_id=user_id, title=title, body=body, kind=kind, call_id=call_id)
    session.add(notification)
    await session.flush()

    if push and settings.fcm_server_key:
        tokens = (
            await session.execute(
                select(Device.fcm_token).where(
                    Device.user_id == user_id, Device.fcm_token.is_not(None)
                )
            )
        ).scalars().all()
        delivered = False
        for token in [t for t in tokens if t]:
            delivered = await send_push(token=token, title=title, body=body, data={"call_id": call_id or ""})
            if delivered:
                notification.delivered = True
                break
        if not delivered:
            logger.info("push not delivered; notification kept for in-app sync")
    return notification


async def send_push(*, token: str, title: str, body: str, data: dict | None = None) -> bool:
    if not settings.fcm_server_key:
        return False
    payload = {
        "to": token,
        "notification": {"title": title, "body": body},
        "data": data or {},
        "priority": "high",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                FCM_URL,
                json=payload,
                headers={"Authorization": f"key={settings.fcm_server_key}"},
            )
        ok = resp.status_code == 200 and resp.json().get("success", 0) >= 1
        if not ok:
            logger.warning("FCM push rejected: %s %s", resp.status_code, resp.text[:200])
        return ok
    except httpx.HTTPError as exc:
        logger.warning("FCM push failed: %s", exc)
        return False


async def list_notifications(
    session: AsyncSession, user_id: str, *, unread_only: bool = False, limit: int = 50
) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    stmt = stmt.order_by(Notification.created_at.desc()).limit(limit)
    return list((await session.execute(stmt)).scalars().all())


async def mark_read(session: AsyncSession, notification: Notification) -> Notification:
    notification.read_at = utcnow()
    await session.flush()
    return notification


async def call_summary_notification(
    session: AsyncSession,
    *,
    user_id: str,
    call_id: str,
    caller: str,
    summary: str,
    urgency: str,
) -> Notification:
    prefix = "Urgent call" if urgency == "high" else "Call handled"
    return await create_notification(
        session,
        user_id=user_id,
        kind="call_summary",
        title=f"{prefix} — {caller}",
        body=summary,
        call_id=call_id,
    )
