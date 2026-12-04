"""Append-only audit logging for privileged and privacy-relevant actions."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import AuditLog

logger = logging.getLogger("robinx.audit")


async def log(
    session: AsyncSession,
    *,
    action: str,
    user_id: str | None = None,
    actor: str = "system",
    target: str | None = None,
    meta: dict | None = None,
    ip: str | None = None,
    commit: bool = False,
) -> AuditLog:
    entry = AuditLog(
        user_id=user_id,
        actor=actor,
        action=action,
        target=target,
        meta=meta or {},
        ip=ip,
    )
    session.add(entry)
    try:
        await session.flush()
        if commit:
            await session.commit()
    except Exception:  # pragma: no cover - audit must never break the request
        logger.exception("failed to write audit log")
    logger.info("audit %s actor=%s user=%s target=%s", action, actor, user_id, target)
    return entry


async def recent(session: AsyncSession, *, limit: int = 100, user_id: str | None = None) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    return list((await session.execute(stmt)).scalars().all())
