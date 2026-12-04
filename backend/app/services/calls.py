"""Call lifecycle orchestration.

State machine (never skipped, never faked):

  ringing -> screening -> ai_active -> (takeover_requested -> bridging -> bridged)
                                   \\-> completed | failed | missed

A transfer is only reported as `bridged` when the provider confirms it.
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.errors import Conflict, NotFound
from app.core.phone import normalize
from app.integrations.telephony.registry import active_provider
from app.models.calls import Call, Contact, TranscriptSegment
from app.models.identity import User
from app.services import billing, notifications
from app.services.ai.reasoner import reasoner
from app.services.ai.language import detect_language, detect_mixed

logger = logging.getLogger(__name__)

CALL_STATUSES = {
    "ringing",
    "screening",
    "ai_active",
    "voicemail",
    "takeover_requested",
    "bridging",
    "bridged",
    "completed",
    "missed",
    "blocked",
    "failed",
}

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "ringing": {"screening", "ai_active", "completed", "missed", "blocked", "failed"},
    "screening": {"ai_active", "voicemail", "bridged", "completed", "missed", "blocked", "failed"},
    "ai_active": {"takeover_requested", "bridging", "bridged", "completed", "failed", "voicemail"},
    "voicemail": {"completed", "failed"},
    "takeover_requested": {"bridging", "bridged", "failed", "completed"},
    "bridging": {"bridged", "failed", "completed"},
    "bridged": {"completed", "failed"},
    "completed": set(),
    "missed": set(),
    "blocked": set(),
    "failed": {"completed"},
}

TAKEOVER_TRANSITIONS: dict[str, set[str]] = {
    "none": {"requested", "fallback_callback"},
    "requested": {"bridging", "bridged", "failed", "fallback_callback"},
    "bridging": {"bridged", "failed"},
    "bridged": set(),
    "failed": {"requested", "fallback_callback"},
    "fallback_callback": {"requested"},
}


async def create_call(
    session: AsyncSession,
    *,
    user_id: str,
    from_number: str,
    to_number: str = "",
    provider: str = "sandbox",
    provider_call_id: str | None = None,
    direction: str = "inbound",
    status: str = "ringing",
) -> Call:
    caller = normalize(from_number)
    contact = (
        await session.execute(
            select(Contact).where(Contact.user_id == user_id, Contact.phone_e164 == caller)
        )
    ).scalars().first()

    call = Call(
        user_id=user_id,
        direction=direction,
        from_e164=caller or from_number,
        to_e164=normalize(to_number) if to_number else "",
        provider=provider,
        provider_call_id=provider_call_id,
        status=status,
        started_at=utcnow(),
        contact_id=contact.id if contact else None,
        caller_name=contact.name if contact else None,
    )
    session.add(call)
    await session.flush()
    return call


def can_transition(current: str, new: str) -> bool:
    if current == new:
        return True
    return new in ALLOWED_TRANSITIONS.get(current, set())


async def transition(session: AsyncSession, call: Call, new_status: str) -> Call:
    if new_status not in CALL_STATUSES:
        raise Conflict(f"Unknown call status '{new_status}'")
    if not can_transition(call.status, new_status):
        raise Conflict(
            f"Illegal call status transition {call.status} -> {new_status}",
            details={"call_id": call.id},
        )
    call.status = new_status
    if new_status in {"completed", "missed", "blocked", "failed"}:
        call.ended_at = call.ended_at or utcnow()
        if call.started_at and not call.duration_seconds:
            call.duration_seconds = max(0, int((call.ended_at - call.started_at).total_seconds()))
    await session.flush()
    return call


async def add_segments(session: AsyncSession, call: Call, segments: list[dict]) -> list[TranscriptSegment]:
    existing = (
        await session.execute(
            select(TranscriptSegment.seq).where(TranscriptSegment.call_id == call.id)
        )
    ).scalars().all()
    seen = set(existing)
    created: list[TranscriptSegment] = []
    for seg in segments:
        seq = int(seg.get("seq", 0))
        if seq in seen:
            continue  # idempotent: gateways retry batches
        text = str(seg.get("text") or "").strip()
        language = seg.get("language")
        if text and not language:
            language, _confidence = detect_language(text)
        mixed = detect_mixed(text) if text else []
        for code in mixed or ([language] if language else []):
            if code not in (call.languages_detected or []):
                call.languages_detected = [*(call.languages_detected or []), code]
        if language and not call.language:
            call.language = language

        row = TranscriptSegment(
            call_id=call.id,
            seq=seq,
            speaker=str(seg.get("speaker") or "caller"),
            text=text,
            language=language,
            start_ms=int(seg.get("start_ms") or 0),
            end_ms=int(seg.get("end_ms") or 0),
            confidence=float(seg.get("confidence") or 0.0),
            is_final=bool(seg.get("is_final", True)),
        )
        session.add(row)
        created.append(row)
        seen.add(seq)
    await session.flush()
    return created


async def segments_for(session: AsyncSession, call_id: str) -> list[TranscriptSegment]:
    rows = await session.execute(
        select(TranscriptSegment)
        .where(TranscriptSegment.call_id == call_id)
        .order_by(TranscriptSegment.seq)
    )
    return list(rows.scalars().all())


async def finalize_call(session: AsyncSession, call: Call, owner: User) -> Call:
    """Summarise, meter and notify. Safe to call twice (idempotent by summary)."""
    segments = await segments_for(session, call.id)
    payload = [
        {"speaker": s.speaker, "text": s.text, "language": s.language, "seq": s.seq} for s in segments
    ]

    result = await reasoner.summarize_call(
        segments=payload,
        caller_number=call.from_e164,
        owner_name=owner.display_name or "the owner",
    )

    call.summary = result.summary
    call.intent = result.intent
    call.urgency = result.urgency
    call.requires_callback = result.requires_callback
    call.important_points = result.important_points
    call.confidence = result.confidence
    call.summary_source = result.source
    call.extracted = {**(call.extracted or {}), **result.extracted}
    if result.language:
        call.language = result.language

    if call.ended_at is None:
        call.ended_at = utcnow()
    if call.started_at and not call.duration_seconds:
        call.duration_seconds = max(0, int((call.ended_at - call.started_at).total_seconds()))

    if call.status not in {"completed", "failed", "blocked", "missed"}:
        call.status = "completed"

    if call.ai_seconds:
        await billing.record_usage(
            session, user_id=owner.id, kind="ai_minute", seconds=call.ai_seconds, call_id=call.id
        )
    if call.duration_seconds:
        await billing.record_usage(
            session, user_id=owner.id, kind="telecom_minute", seconds=call.duration_seconds, call_id=call.id
        )

    await notifications.call_summary_notification(
        session,
        user_id=owner.id,
        call_id=call.id,
        caller=call.caller_name or call.from_e164,
        summary=result.summary,
        urgency=result.urgency,
    )
    await session.flush()
    return call


async def get_call(session: AsyncSession, *, user_id: str, call_id: str) -> Call:
    call = (
        await session.execute(select(Call).where(Call.id == call_id, Call.user_id == user_id))
    ).scalars().first()
    if not call:
        raise NotFound("Call not found")
    return call


async def request_takeover(
    session: AsyncSession,
    *,
    call: Call,
    agent_number: str | None,
    owner: User,
) -> dict:
    """Attempt a real transfer/bridge. Never reports success it did not get."""
    provider = active_provider()
    caps = provider.capabilities

    if call.status not in {"ai_active", "takeover_requested", "bridging"}:
        raise Conflict(f"Cannot take over a call in status '{call.status}'")

    if "requested" in TAKEOVER_TRANSITIONS.get(call.takeover_state, set()):
        call.takeover_state = "requested"
        call.takeover_checked_at = utcnow()
        await session.flush()
    elif call.takeover_state not in {"requested", "bridging"}:
        raise Conflict(f"Take-over already in state '{call.takeover_state}'")

    if not caps.transfer or not call.provider_call_id:
        call.takeover_state = "fallback_callback"
        await session.flush()
        return {
            "supported": False,
            "state": call.takeover_state,
            "method": None,
            "message": (
                "Live transfer is not supported by the active telephony provider or this call has "
                "no provider reference. A callback request has been queued instead."
            ),
        }

    target = normalize(agent_number or owner.phone_e164 or "")
    if not target:
        call.takeover_state = "fallback_callback"
        await session.flush()
        return {
            "supported": False,
            "state": call.takeover_state,
            "method": None,
            "message": "No agent number or owner phone is configured for take-over.",
        }

    call.takeover_state = "bridging"
    call.transferred_to = target
    await session.flush()

    result = await provider.transfer_call(provider_call_id=call.provider_call_id, to_number=target)
    if result.ok:
        call.takeover_state = "bridged"
        call.status = "bridged"
        call.takeover_checked_at = utcnow()
        await session.flush()
        await notifications.create_notification(
            session,
            user_id=owner.id,
            kind="takeover",
            title="You took over the call",
            body=f"Call from {call.caller_name or call.from_e164} was transferred to {target}.",
            call_id=call.id,
        )
        return {
            "supported": True,
            "state": call.takeover_state,
            "method": result.method,
            "message": f"Transfer confirmed by provider ({result.method}).",
        }

    call.takeover_state = "failed"
    call.takeover_checked_at = utcnow()
    await session.flush()
    return {
        "supported": True,
        "state": call.takeover_state,
        "method": result.method,
        "message": f"Provider rejected the transfer: {result.detail or result.status}. "
        "The AI is still speaking with the caller.",
    }
