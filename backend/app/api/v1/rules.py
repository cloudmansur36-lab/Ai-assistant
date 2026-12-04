"""Call rules, contacts and the screening decision endpoint.

The Android CallScreeningService calls `/screening/decision` only when it has no
usable local cache; the same pure rules engine runs on-device. This endpoint
therefore stays tiny and must answer in a few milliseconds.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session
from app.core.deps import get_current_user
from app.core.errors import AppError, Conflict, NotFound
from app.core.phone import normalize
from app.models.calls import CallRule, Contact
from app.models.identity import User
from app.schemas.call import ContactIn, ContactOut, RuleIn, RuleOut, ScreeningRequest, ScreeningResponse
from app.schemas.common import Message
from app.services import audit
from app.services.screening import MODE_INFO, RuleContext, evaluate

router = APIRouter(tags=["rules"])


# --- rules -----------------------------------------------------------------
@router.get("/rules/modes")
async def list_modes():
    return [
        {
            "mode": mode,
            "label": info["label"],
            "answer_with_ai": info["answer_with_ai"],
            "route_to_cloud": info["route_to_cloud"],
            "requires_carrier_forwarding": info["carrier"],
        }
        for mode, info in MODE_INFO.items()
    ]


@router.get("/rules", response_model=list[RuleOut])
async def list_rules(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    rows = await session.execute(
        select(CallRule).where(CallRule.user_id == user.id).order_by(CallRule.priority)
    )
    return list(rows.scalars().all())


@router.post("/rules", response_model=RuleOut, status_code=201)
async def create_rule(
    payload: RuleIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if payload.mode not in MODE_INFO:
        raise AppError(f"Unknown rule mode '{payload.mode}'")
    from app.services.billing import plan_limits

    existing = (
        await session.execute(select(CallRule).where(CallRule.user_id == user.id))
    ).scalars().all()
    limit = plan_limits(user.plan)["max_rules"]
    if len(existing) >= limit:
        raise Conflict(f"Your plan allows {limit} rules; upgrade to add more")

    if payload.applies_to == "number" and not payload.phone_e164:
        raise AppError("phone_e164 is required when applies_to is 'number'")

    data = payload.model_dump()
    if data.get("phone_e164"):
        data["phone_e164"] = normalize(data["phone_e164"])
    rule = CallRule(user_id=user.id, **data)
    session.add(rule)
    await session.flush()
    return rule


@router.patch("/rules/{rule_id}", response_model=RuleOut)
async def update_rule(
    rule_id: str,
    payload: RuleIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    rule = await session.get(CallRule, rule_id)
    if not rule or rule.user_id != user.id:
        raise NotFound("Rule not found")
    if payload.mode not in MODE_INFO:
        raise AppError(f"Unknown rule mode '{payload.mode}'")
    for key, value in payload.model_dump().items():
        setattr(rule, key, normalize(value) if key == "phone_e164" and value else value)
    await session.flush()
    return rule


@router.delete("/rules/{rule_id}", response_model=Message)
async def delete_rule(
    rule_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    rule = await session.get(CallRule, rule_id)
    if not rule or rule.user_id != user.id:
        raise NotFound("Rule not found")
    await session.delete(rule)
    return Message(message="Rule deleted")


# --- contacts --------------------------------------------------------------
@router.get("/contacts", response_model=list[ContactOut])
async def list_contacts(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    rows = await session.execute(
        select(Contact).where(Contact.user_id == user.id).order_by(Contact.name)
    )
    return list(rows.scalars().all())


@router.post("/contacts", response_model=ContactOut, status_code=201)
async def create_contact(
    payload: ContactIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    data = payload.model_dump()
    data["phone_e164"] = normalize(data["phone_e164"])
    contact = Contact(user_id=user.id, **data)
    session.add(contact)
    await session.flush()
    return contact


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
async def update_contact(
    contact_id: str,
    payload: ContactIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    contact = await session.get(Contact, contact_id)
    if not contact or contact.user_id != user.id:
        raise NotFound("Contact not found")
    for key, value in payload.model_dump().items():
        setattr(contact, key, normalize(value) if key == "phone_e164" else value)
    await session.flush()
    return contact


@router.delete("/contacts/{contact_id}", response_model=Message)
async def delete_contact(
    contact_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    contact = await session.get(Contact, contact_id)
    if not contact or contact.user_id != user.id:
        raise NotFound("Contact not found")
    await session.delete(contact)
    return Message(message="Contact deleted")


# --- screening -------------------------------------------------------------
@router.post("/screening/decision", response_model=ScreeningResponse)
async def screening_decision(
    payload: ScreeningRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    number = normalize(payload.number)
    contact = (
        await session.execute(
            select(Contact).where(Contact.user_id == user.id, Contact.phone_e164 == number)
        )
    ).scalars().first()
    rules = (
        await session.execute(
            select(CallRule).where(CallRule.user_id == user.id).order_by(CallRule.priority)
        )
    ).scalars().all()

    ctx = RuleContext(
        number=number,
        is_contact=bool(contact) or payload.is_contact,
        is_vip=bool(contact and contact.is_vip) or payload.is_vip,
        is_blocked=bool(contact and contact.is_blocked) or payload.is_blocked,
        local_hour=payload.local_hour,
        weekday=payload.weekday,
        carrier_forwarding_supported=payload.carrier_forwarding_supported,
    )
    decision = evaluate(list(rules), ctx)
    return ScreeningResponse(
        **decision.as_dict(),
        latency_budget_ms=4500,
        cache_ttl_seconds=settings.screening_cache_ttl_seconds,
    )


@router.get("/screening/cache")
async def screening_cache(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    """Rules + contacts the device caches to decide locally inside the deadline."""
    rules = (
        await session.execute(
            select(CallRule).where(CallRule.user_id == user.id, CallRule.enabled.is_(True))
        )
    ).scalars().all()
    contacts = (
        await session.execute(
            select(Contact).where(
                Contact.user_id == user.id,
                (Contact.is_vip.is_(True)) | (Contact.is_blocked.is_(True)),
            )
        )
    ).scalars().all()
    await audit.log(session, action="screening.cache_read", user_id=user.id, actor="device")
    return {
        "rules": [
            {
                "id": r.id,
                "name": r.name,
                "mode": r.mode,
                "priority": r.priority,
                "applies_to": r.applies_to,
                "phone_e164": r.phone_e164,
                "vip_bypass": r.vip_bypass,
                "blocklist_bypass": r.blocklist_bypass,
                "schedule": r.schedule,
            }
            for r in rules
        ],
        "vip_numbers": [c.phone_e164 for c in contacts if c.is_vip],
        "blocked_numbers": [c.phone_e164 for c in contacts if c.is_blocked],
        "ttl_seconds": settings.screening_cache_ttl_seconds,
        "evaluated_at": None,
    }
