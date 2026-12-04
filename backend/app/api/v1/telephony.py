"""Telephony: capabilities, provider status and signed inbound webhooks."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session
from app.core.deps import get_current_user
from app.core.errors import AppError, DependencyUnavailable, NotFound, Unauthorized
from app.core.phone import normalize
from app.integrations.telephony.base import TelephonyError
from app.integrations.telephony.registry import (
    CAPABILITY_MATRIX,
    active_provider,
    build_provider,
    provider_for_webhook,
)
from app.models.calls import Call, CallRule, Contact
from app.models.identity import User, WebhookEvent
from app.schemas.common import Message
from app.services import audit, calls as calls_service
from app.services.screening import RuleContext, evaluate

router = APIRouter(prefix="/telephony", tags=["telephony"])


@router.get("/providers")
async def list_providers():
    matrix = {}
    for name, info in CAPABILITY_MATRIX.items():
        try:
            provider = build_provider(name)
            caps = provider.capabilities.as_dict()
        except Exception:  # pragma: no cover - defensive
            caps = {}
        matrix[name] = {**info, "capabilities": caps, "active": name == settings.telephony_provider}
    return {"active": settings.telephony_provider, "providers": matrix}


@router.get("/capabilities")
async def capabilities():
    provider = active_provider()
    return {"provider": provider.name, "capabilities": provider.capabilities.as_dict()}


@router.post("/provision", response_model=Message)
async def provision_number(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    provider = active_provider()
    try:
        result = await provider.provision_number(country="IN")
    except TelephonyError as exc:
        raise DependencyUnavailable(str(exc)) from exc
    await audit.log(
        session, action="telephony.provision", user_id=user.id, actor=user.email, meta=result
    )
    return Message(message=f"Provisioned {result.get('number')} via {provider.name}")


@router.post("/configure-route", response_model=Message)
async def configure_route(
    number: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    provider = active_provider()
    webhook = f"{settings.api_base_url}/api/v1/telephony/webhook/{provider.name}"
    result = await provider.configure_inbound_route(number=normalize(number), webhook_url=webhook)
    await audit.log(
        session, action="telephony.configure_route", user_id=user.id, actor=user.email, meta=result
    )
    detail = result.get("manual_step") or "Route configured"
    return Message(message=f"{detail} (webhook: {webhook})")


async def _owner_for_number(session: AsyncSession, to_number: str) -> User:
    """Resolve which account owns an inbound call on a provisioned number.

    Personal deployment: a single active owner receives every call. Multi-user
    deployments must map numbers explicitly (users.phone_e164) to stay isolated.
    """
    if to_number:
        owner = (
            await session.execute(
                select(User).where(User.phone_e164 == normalize(to_number), User.is_active.is_(True))
            )
        ).scalars().first()
        if owner:
            return owner

    users = (
        await session.execute(
            select(User).where(User.is_active.is_(True), User.is_deleted.is_(False))
        )
    ).scalars().all()
    if len(users) == 1:
        return users[0]
    raise NotFound("No account is mapped to this inbound number")


@router.post("/webhook/{provider_name}")
async def inbound_webhook(
    provider_name: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    signature = headers.get("x-robinx-signature")

    try:
        provider = provider_for_webhook(provider_name)
    except DependencyUnavailable as exc:
        raise NotFound(str(exc)) from exc

    if not provider.validate_webhook(body=body, headers=headers, signature=signature):
        await audit.log(
            session,
            action="telephony.webhook_rejected",
            actor="provider",
            target=provider_name,
            meta={"reason": "signature", "ip": headers.get("x-forwarded-for", "")},
        )
        raise Unauthorized("Invalid webhook signature")

    content_type = headers.get("content-type", "")
    if "json" in content_type:
        import json

        payload = json.loads(body or b"{}")
    else:
        from urllib.parse import parse_qs

        payload = {k: v[0] for k, v in parse_qs(body.decode()).items()}

    try:
        inbound = provider.receive_inbound_call(payload)
    except TelephonyError as exc:
        raise AppError(f"Unparseable {provider_name} callback: {exc}") from exc

    body_hash = hashlib.sha256(body).hexdigest()
    event_key = f"{inbound.provider_call_id}:{inbound.status}:{body_hash[:16]}"
    session.add(
        WebhookEvent(provider=provider.name, event_key=event_key, body_sha256=body_hash)
    )
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        return {"ok": True, "duplicate": True, "provider_call_id": inbound.provider_call_id}

    owner = await _owner_for_number(session, inbound.to_number)

    call = (
        await session.execute(
            select(Call).where(
                Call.provider == provider.name,
                Call.provider_call_id == inbound.provider_call_id,
            )
        )
    ).scalars().first()

    if call is None:
        call = await calls_service.create_call(
            session,
            user_id=owner.id,
            from_number=inbound.from_number,
            to_number=inbound.to_number,
            provider=provider.name,
            provider_call_id=inbound.provider_call_id,
            status="screening",
        )
        contact = (
            await session.execute(
                select(Contact).where(
                    Contact.user_id == owner.id, Contact.phone_e164 == call.from_e164
                )
            )
        ).scalars().first()
        rules = (
            await session.execute(select(CallRule).where(CallRule.user_id == owner.id))
        ).scalars().all()
        decision = evaluate(
            list(rules),
            RuleContext(
                number=call.from_e164,
                is_contact=bool(contact),
                is_vip=bool(contact and contact.is_vip),
                is_blocked=bool(contact and contact.is_blocked),
                carrier_forwarding_supported=provider.capabilities.conditional_forwarding,
            ),
        )
        call.screening_decision = decision.decision
        call.matched_rule_id = decision.rule_id

        if decision.block:
            await calls_service.transition(session, call, "blocked")
            await provider.end_call(inbound.provider_call_id)
        elif decision.answer_with_ai:
            # Quota is checked before the AI answers so an exhausted plan never
            # silently spends money; the call falls back to voicemail instead.
            from app.core.errors import QuotaExceeded
            from app.services.billing import ensure_ai_quota

            try:
                await ensure_ai_quota(session, owner)
            except QuotaExceeded:
                call.screening_decision = "voicemail_quota_exceeded"
                await calls_service.transition(session, call, "voicemail")
            else:
                await calls_service.transition(session, call, "ai_active")
                await provider.start_media_stream(
                    provider_call_id=inbound.provider_call_id,
                    stream_url=inbound.media_ws_url or "",
                )
        else:
            await calls_service.transition(session, call, "completed")
        await session.flush()

    # Terminal status callbacks close the session and produce the summary.
    if inbound.status in {"completed", "failed", "no-answer", "busy", "canceled", "cancelled"}:
        if call.status not in {"completed", "failed", "blocked", "missed"}:
            target = "failed" if inbound.status == "failed" else "completed"
            await calls_service.transition(session, call, target)
        duration = int(payload.get("CallDuration") or payload.get("Duration") or 0)
        if duration and not call.duration_seconds:
            call.duration_seconds = duration
        if not call.summary:
            await calls_service.finalize_call(session, call, owner)

    await audit.log(
        session,
        action="telephony.webhook",
        user_id=owner.id,
        actor=provider.name,
        target=call.id,
        meta={"status": inbound.status, "decision": call.screening_decision},
    )
    return {
        "ok": True,
        "call_id": call.id,
        "status": call.status,
        "screening_decision": call.screening_decision,
        "duplicate": False,
    }


@router.get("/calls/{call_id}/status")
async def call_status(
    call_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    call = await calls_service.get_call(session, user_id=user.id, call_id=call_id)
    if not call.provider_call_id:
        return {"call_id": call.id, "status": call.status, "provider": call.provider}
    try:
        remote = await active_provider().get_call_status(call.provider_call_id)
        return {
            "call_id": call.id,
            "status": call.status,
            "provider": call.provider,
            "provider_status": remote.status,
            "provider_duration_seconds": remote.duration_seconds,
        }
    except TelephonyError as exc:
        return {"call_id": call.id, "status": call.status, "provider_error": str(exc)}


@router.get("/usage")
async def provider_usage(
    user: User = Depends(get_current_user),
    days: int = 30,
):
    since = (calls_service.utcnow() - timedelta(days=days)).isoformat()
    until = calls_service.utcnow().isoformat()
    try:
        return await active_provider().get_usage(since_iso=since, until_iso=until)
    except TelephonyError as exc:
        raise DependencyUnavailable(str(exc)) from exc
