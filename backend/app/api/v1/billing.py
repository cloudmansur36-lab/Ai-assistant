"""Subscription, usage metering and payments.

Razorpay is the India-appropriate provider for direct payments; Google Play
Billing must be used for in-app purchases on Play-distributed builds. Both paths
are represented, and nothing claims a payment succeeded without a verified
webhook/order.
"""
from __future__ import annotations

import hashlib
import hmac

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session
from app.core.deps import get_current_user
from app.core.errors import AppError, DependencyUnavailable, Unauthorized
from app.models.identity import User
from app.schemas.billing import (
    CheckoutRequest,
    CheckoutResponse,
    InvoiceOut,
    PlanOut,
    SubscriptionOut,
    UsageOut,
)
from app.services import audit, billing

router = APIRouter(prefix="/billing", tags=["billing"])


@router.get("/plans", response_model=list[PlanOut])
async def list_plans():
    return [
        PlanOut(
            id=plan["id"],
            name=plan["name"],
            price_paise=plan["price_paise"],
            currency=settings.currency,
            ai_minutes=plan["ai_minutes"],
            max_rules=plan["max_rules"],
            features=plan["features"],
        )
        for plan in billing.PLANS.values()
    ]


@router.get("/subscription", response_model=SubscriptionOut)
async def get_subscription(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    return await billing.get_or_create_subscription(session, user)


@router.get("/usage", response_model=UsageOut)
async def get_usage(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    return UsageOut(**await billing.usage_summary(session, user))


@router.get("/costs")
async def get_cost_breakdown():
    return billing.unit_economics()


@router.get("/invoices", response_model=list[InvoiceOut])
async def get_invoices(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    return await billing.list_invoices(session, user.id)


@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout(
    payload: CheckoutRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if payload.plan not in billing.PLANS:
        raise AppError(f"Unknown plan '{payload.plan}'")
    limits = billing.plan_limits(payload.plan)

    if settings.billing_provider == "manual" or not settings.razorpay_key_id:
        # Single-owner deployment: plan changes are applied directly and
        # recorded as an invoice, without pretending a payment gateway ran.
        await billing.set_plan(session, user, payload.plan)
        if limits["price_paise"]:
            await billing.create_invoice(
                session,
                user_id=user.id,
                amount_paise=limits["price_paise"],
                description=f"{limits['name']} plan (manual billing)",
            )
        return CheckoutResponse(
            plan=payload.plan,
            provider="manual",
            status="active",
            checkout_url=None,
            message=(
                "Plan switched immediately. Manual billing mode: no card was charged. "
                "Configure RAZORPAY_KEY_ID/SECRET for real payments."
            ),
        )

    if not settings.razorpay_key_secret:
        raise DependencyUnavailable("RAZORPAY_KEY_SECRET is required to create orders")

    payload_body = {
        "amount": limits["price_paise"],
        "currency": settings.currency,
        "receipt": f"robinx_{user.id[:12]}_{payload.plan}",
        "notes": {"user_id": user.id, "plan": payload.plan},
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://api.razorpay.com/v1/orders",
                json=payload_body,
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            )
    except httpx.HTTPError as exc:
        raise DependencyUnavailable(f"Payment provider unreachable: {exc}") from exc

    if resp.status_code >= 400:
        raise DependencyUnavailable(f"Razorpay order failed: {resp.text[:200]}")

    order = resp.json()
    await audit.log(
        session,
        action="billing.checkout_created",
        user_id=user.id,
        actor=user.email,
        meta={"order_id": order.get("id"), "plan": payload.plan},
    )
    return CheckoutResponse(
        plan=payload.plan,
        provider="razorpay",
        status="pending",
        checkout_url=order.get("short_url"),
        message="Complete payment in the Razorpay checkout; the plan activates on verified webhook.",
    )


@router.post("/webhook/razorpay")
async def razorpay_webhook(request: Request, session: AsyncSession = Depends(get_session)):
    if not settings.razorpay_webhook_secret:
        raise DependencyUnavailable("Razorpay webhook secret is not configured")
    body = await request.body()
    signature = request.headers.get("x-razorpay-signature", "")
    expected = hmac.new(
        settings.razorpay_webhook_secret.encode(), body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise Unauthorized("Invalid Razorpay signature")

    import json

    event = json.loads(body or b"{}")
    event_type = event.get("event")
    if event_type not in {"payment.captured", "subscription.activated"}:
        return {"ok": True, "ignored": event_type}

    entity = (
        event.get("payload", {}).get("payment", {}).get("entity", {})
        or event.get("payload", {}).get("subscription", {}).get("entity", {})
    )
    notes = entity.get("notes") or {}
    user_id = notes.get("user_id")
    plan = notes.get("plan")
    if not user_id or not plan:
        return {"ok": False, "reason": "missing notes.user_id/plan"}

    user = await session.get(User, user_id)
    if not user:
        return {"ok": False, "reason": "unknown user"}

    await billing.set_plan(session, user, plan)
    await billing.create_invoice(
        session,
        user_id=user.id,
        amount_paise=int(entity.get("amount") or 0),
        description=f"{plan} plan",
        provider_ref=entity.get("id"),
    )
    await audit.log(
        session,
        action="billing.payment_captured",
        user_id=user.id,
        actor="razorpay",
        meta={"plan": plan, "payment_id": entity.get("id")},
    )
    return {"ok": True, "plan": plan}


@router.post("/cancel", response_model=SubscriptionOut)
async def cancel_subscription(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    sub = await billing.get_or_create_subscription(session, user)
    sub.cancel_at_period_end = True
    await session.flush()
    await audit.log(session, action="billing.cancel", user_id=user.id, actor=user.email)
    return sub
