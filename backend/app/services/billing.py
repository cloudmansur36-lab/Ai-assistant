"""Plans, AI/telecom metering, quota enforcement and invoices.

Cost model notes (must be re-validated before commercial launch):
  * AI_MINUTE_COST_PAISE is our *estimated* Gemini Live audio cost per minute.
  * TELECOM_MINUTE_COST_PAISE is an estimated Indian provider inbound rate.
  * Margin is therefore never computed from AI minutes alone; the usage summary
    reports both buckets plus infrastructure overhead.
This is a single-owner deployment, so the Free plan is generous by default and
the paid plans exist for the commercial build-out.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import utcnow
from app.core.errors import QuotaExceeded
from app.models.billing import Invoice, Subscription, UsageEvent
from app.models.identity import User

# Estimated cost per minute, in paise. Re-validate against provider pricing.
AI_MINUTE_COST_PAISE = 140
TELECOM_MINUTE_COST_PAISE = 90
INFRA_MONTHLY_PAISE = 250000  # Cloud Run + SQL + Redis + storage, indicative

PLANS: dict[str, dict] = {
    "free": {
        "id": "free",
        "name": "Free",
        "price_paise": 0,
        "ai_minutes": 60,
        "max_rules": 5,
        "features": [
            "AI call screening",
            "Unknown caller answer",
            "Call summaries and transcripts",
            "English + Hindi",
        ],
    },
    "personal": {
        "id": "personal",
        "name": "Personal",
        "price_paise": 19900,
        "ai_minutes": 400,
        "max_rules": 25,
        "features": [
            "Everything in Free",
            "All 11 languages",
            "Call recording with consent",
            "VIP bypass and schedules",
            "90-day history",
        ],
    },
    "premium": {
        "id": "premium",
        "name": "Premium",
        "price_paise": 49900,
        "ai_minutes": 1200,
        "max_rules": 100,
        "features": [
            "Everything in Personal",
            "Live take-over transfers",
            "Calendar and follow-ups",
            "Priority AI capacity",
            "1-year history",
        ],
    },
    "business": {
        "id": "business",
        "name": "Business",
        "price_paise": 149900,
        "ai_minutes": 4000,
        "max_rules": 500,
        "features": [
            "Everything in Premium",
            "Business knowledge base",
            "Multi-device",
            "Dedicated Indian number",
            "Audit export",
        ],
    },
}

QUOTA_GRACE_FRACTION = 1.1  # 10% grace, then calls fall back to voicemail


def plan_limits(plan: str) -> dict:
    return PLANS.get(plan, PLANS["free"])


async def get_or_create_subscription(session: AsyncSession, user: User) -> Subscription:
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.user_id == user.id).order_by(Subscription.created_at.desc())
        )
    ).scalars().first()
    if sub:
        return sub
    limits = plan_limits(user.plan)
    sub = Subscription(
        user_id=user.id,
        plan=user.plan,
        ai_minutes_included=limits["ai_minutes"],
        period_start=utcnow(),
        period_end=utcnow() + timedelta(days=30),
    )
    session.add(sub)
    await session.flush()
    return sub


def _period_start(sub: Subscription | None) -> datetime:
    if sub and sub.period_start:
        return sub.period_start
    return utcnow() - timedelta(days=30)


async def used_minutes(session: AsyncSession, user_id: str, kind: str, since: datetime) -> float:
    total = (
        await session.execute(
            select(func.coalesce(func.sum(UsageEvent.quantity), 0.0)).where(
                UsageEvent.user_id == user_id,
                UsageEvent.kind == kind,
                UsageEvent.occurred_at >= since,
            )
        )
    ).scalar_one()
    return round(float(total), 2)


async def usage_summary(session: AsyncSession, user: User) -> dict:
    sub = await get_or_create_subscription(session, user)
    since = _period_start(sub)
    ai_used = await used_minutes(session, user.id, "ai_minute", since)
    tel_used = await used_minutes(session, user.id, "telecom_minute", since)
    included = sub.ai_minutes_included or plan_limits(user.plan)["ai_minutes"]
    remaining = max(0.0, round(included - ai_used, 2))

    if ai_used >= included * QUOTA_GRACE_FRACTION:
        state = "exhausted"
    elif ai_used >= included:
        state = "grace"
    elif ai_used >= included * 0.8:
        state = "warning"
    else:
        state = "ok"

    cost = int(ai_used * AI_MINUTE_COST_PAISE + tel_used * TELECOM_MINUTE_COST_PAISE)
    return {
        "plan": user.plan,
        "period_start": since,
        "ai_minutes_used": ai_used,
        "ai_minutes_included": included,
        "telecom_minutes_used": tel_used,
        "remaining_minutes": remaining,
        "estimated_cost_paise": cost,
        "quota_state": state,
    }


async def ensure_ai_quota(session: AsyncSession, user: User) -> None:
    summary = await usage_summary(session, user)
    if summary["quota_state"] == "exhausted":
        raise QuotaExceeded(
            "AI minutes for this billing period are exhausted; calls will ring or take a voicemail instead.",
            details={"plan": user.plan, "included_minutes": summary["ai_minutes_included"]},
        )


async def record_usage(
    session: AsyncSession,
    *,
    user_id: str,
    kind: str,
    seconds: float,
    call_id: str | None = None,
    unit_cost_paise: int | None = None,
    meta: dict | None = None,
) -> UsageEvent:
    minutes = round(max(0.0, seconds) / 60.0, 3)
    if unit_cost_paise is None:
        unit_cost_paise = AI_MINUTE_COST_PAISE if kind == "ai_minute" else TELECOM_MINUTE_COST_PAISE
    event = UsageEvent(
        user_id=user_id,
        call_id=call_id,
        kind=kind,
        quantity=minutes,
        unit="minute",
        unit_cost_paise=unit_cost_paise,
        meta=meta or {},
        occurred_at=utcnow(),
    )
    session.add(event)
    await session.flush()
    return event


async def set_plan(session: AsyncSession, user: User, plan: str) -> Subscription:
    if plan not in PLANS:
        raise QuotaExceeded(f"Unknown plan '{plan}'")
    sub = await get_or_create_subscription(session, user)
    limits = plan_limits(plan)
    sub.plan = plan
    sub.ai_minutes_included = limits["ai_minutes"]
    sub.status = "active"
    sub.updated_at = utcnow()
    user.plan = plan
    await session.flush()
    return sub


async def create_invoice(
    session: AsyncSession, *, user_id: str, amount_paise: int, description: str, provider_ref: str | None = None
) -> Invoice:
    invoice = Invoice(
        user_id=user_id,
        amount_paise=amount_paise,
        currency=settings.currency,
        status="paid",
        description=description,
        provider_ref=provider_ref,
        period_start=utcnow(),
        period_end=utcnow() + timedelta(days=30),
    )
    session.add(invoice)
    await session.flush()
    return invoice


async def list_invoices(session: AsyncSession, user_id: str) -> list[Invoice]:
    rows = await session.execute(
        select(Invoice).where(Invoice.user_id == user_id).order_by(Invoice.created_at.desc())
    )
    return list(rows.scalars().all())


def unit_economics() -> dict:
    """Transparent cost breakdown; never present AI minutes as the only cost."""
    return {
        "ai_minute_cost_paise": AI_MINUTE_COST_PAISE,
        "telecom_minute_cost_paise": TELECOM_MINUTE_COST_PAISE,
        "infra_monthly_paise": INFRA_MONTHLY_PAISE,
        "currency": settings.currency,
        "note": "Estimates only. Re-validate Gemini and provider pricing before launch.",
    }


def period_expired(sub: Subscription) -> bool:
    end = sub.period_end
    if end is None:
        return False
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    return end < utcnow()
