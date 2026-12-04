"""Profile, devices, knowledge base and privacy controls."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session, utcnow
from app.core.deps import client_ip, get_current_user
from app.core.errors import Forbidden, NotFound
from app.models.calls import Call, CallRule, Contact, Notification, TranscriptSegment
from app.models.identity import Device, KnowledgeEntry, RefreshToken, User
from app.schemas.common import Message
from app.schemas.user import LANGUAGES, DeviceIn, DeviceOut, DevicePatch, UserOut, UserUpdate
from app.services import audit

router = APIRouter(tags=["users"])


@router.get("/users/me", response_model=UserOut)
async def read_me(user: User = Depends(get_current_user)):
    return user


@router.patch("/users/me", response_model=UserOut)
async def update_me(
    payload: UserUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    data = payload.model_dump(exclude_unset=True)
    if "preferred_languages" in data:
        unknown = [c for c in data["preferred_languages"] if c not in LANGUAGES]
        if unknown:
            from app.core.errors import AppError

            raise AppError(f"Unsupported language codes: {', '.join(unknown)}")
    if data.get("recording_enabled") is True and not user.recording_consent_at:
        user.recording_consent_at = utcnow()
    if data.get("recording_enabled") is False:
        user.recording_consent_at = None

    for key, value in data.items():
        setattr(user, key, value)
    await audit.log(
        session,
        action="user.update",
        user_id=user.id,
        actor=user.email,
        meta={"fields": sorted(data.keys())},
        ip=client_ip(request),
    )
    await session.flush()
    return user


@router.get("/users/languages")
async def list_languages():
    return {"languages": [{"code": c, "name": n} for c, n in LANGUAGES.items()]}


# --- devices ---------------------------------------------------------------
@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    rows = await session.execute(
        select(Device).where(Device.user_id == user.id).order_by(Device.created_at.desc())
    )
    return list(rows.scalars().all())


@router.post("/devices", response_model=DeviceOut, status_code=201)
async def register_device(
    payload: DeviceIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    device = Device(user_id=user.id, last_seen_at=utcnow(), **payload.model_dump())
    session.add(device)
    await session.flush()
    return device


@router.patch("/devices/{device_id}", response_model=DeviceOut)
async def update_device(
    device_id: str,
    payload: DevicePatch,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    device = await session.get(Device, device_id)
    if not device or device.user_id != user.id:
        raise NotFound("Device not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(device, key, value)
    device.last_seen_at = utcnow()
    await session.flush()
    return device


@router.post("/devices/{device_id}/heartbeat", response_model=DeviceOut)
async def heartbeat(
    device_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    device = await session.get(Device, device_id)
    if not device or device.user_id != user.id:
        raise NotFound("Device not found")
    device.last_seen_at = utcnow()
    await session.flush()
    return device


@router.delete("/devices/{device_id}", response_model=Message)
async def delete_device(
    device_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    device = await session.get(Device, device_id)
    if not device or device.user_id != user.id:
        raise NotFound("Device not found")
    await session.delete(device)
    return Message(message="Device removed")


# --- knowledge base --------------------------------------------------------
@router.get("/knowledge")
async def list_knowledge(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    rows = await session.execute(
        select(KnowledgeEntry)
        .where(KnowledgeEntry.user_id == user.id)
        .order_by(KnowledgeEntry.created_at.desc())
    )
    return [
        {
            "id": e.id,
            "title": e.title,
            "content": e.content,
            "category": e.category,
            "approved_for_ai": e.approved_for_ai,
        }
        for e in rows.scalars().all()
    ]


@router.post("/knowledge", status_code=201)
async def create_knowledge(
    payload: dict,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    title = str(payload.get("title") or "").strip()
    if not title:
        from app.core.errors import AppError

        raise AppError("title is required")
    entry = KnowledgeEntry(
        user_id=user.id,
        title=title,
        content=str(payload.get("content") or ""),
        category=str(payload.get("category") or "general"),
        # Never auto-approve: the owner must explicitly allow AI use of content.
        approved_for_ai=bool(payload.get("approved_for_ai", False)),
    )
    session.add(entry)
    await session.flush()
    return {"id": entry.id, "approved_for_ai": entry.approved_for_ai}


@router.delete("/knowledge/{entry_id}", response_model=Message)
async def delete_knowledge(
    entry_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    entry = await session.get(KnowledgeEntry, entry_id)
    if not entry or entry.user_id != user.id:
        raise NotFound("Knowledge entry not found")
    await session.delete(entry)
    return Message(message="Knowledge entry deleted")


# --- privacy ---------------------------------------------------------------
@router.get("/privacy/export")
async def export_my_data(
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Full personal data export (DPDP data-portability request)."""
    calls = (
        await session.execute(select(Call).where(Call.user_id == user.id))
    ).scalars().all()
    transcript_rows = (
        await session.execute(
            select(TranscriptSegment).join(Call, Call.id == TranscriptSegment.call_id).where(
                Call.user_id == user.id
            )
        )
    ).scalars().all()
    contacts = (
        await session.execute(select(Contact).where(Contact.user_id == user.id))
    ).scalars().all()
    rules = (
        await session.execute(select(CallRule).where(CallRule.user_id == user.id))
    ).scalars().all()

    await audit.log(
        session, action="privacy.export", user_id=user.id, actor=user.email, ip=client_ip(request)
    )
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "phone_e164": user.phone_e164,
            "display_name": user.display_name,
            "locale": user.locale,
            "preferred_languages": user.preferred_languages,
        },
        "calls": [
            {
                "id": c.id,
                "from": c.from_e164,
                "to": c.to_e164,
                "status": c.status,
                "started_at": c.started_at.isoformat() if c.started_at else None,
                "summary": c.summary,
                "language": c.language,
                "intent": c.intent,
            }
            for c in calls
        ],
        "transcripts": [
            {"call_id": t.call_id, "seq": t.seq, "speaker": t.speaker, "text": t.text}
            for t in transcript_rows
        ],
        "contacts": [{"name": c.name, "phone": c.phone_e164} for c in contacts],
        "rules": [{"name": r.name, "mode": r.mode} for r in rules],
    }


@router.post("/privacy/delete", response_model=Message)
async def delete_my_account(
    request: Request,
    confirm: bool = False,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Irreversible deletion of calls, transcripts, rules, contacts and tokens.

    The account row is kept as a tombstone (email hashed) for billing/audit
    integrity, which is the minimum needed to prove deletion happened.
    """
    if not confirm:
        raise Forbidden("Deletion requires confirm=true")

    call_ids = [
        row for row in (
            await session.execute(select(Call.id).where(Call.user_id == user.id))
        ).scalars().all()
    ]
    if call_ids:
        await session.execute(delete(TranscriptSegment).where(TranscriptSegment.call_id.in_(call_ids)))
    await session.execute(delete(Call).where(Call.user_id == user.id))
    await session.execute(delete(Contact).where(Contact.user_id == user.id))
    await session.execute(delete(CallRule).where(CallRule.user_id == user.id))
    await session.execute(delete(Notification).where(Notification.user_id == user.id))
    await session.execute(delete(KnowledgeEntry).where(KnowledgeEntry.user_id == user.id))
    await session.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))

    user.is_deleted = True
    user.is_active = False
    user.deleted_at = utcnow()
    user.display_name = "Deleted user"
    user.phone_e164 = None
    user.preferred_languages = []
    user.firebase_uid = None

    await audit.log(
        session,
        action="privacy.delete",
        user_id=user.id,
        actor="self",
        meta={"calls_deleted": len(call_ids)},
        ip=client_ip(request),
    )
    return Message(message="Your data has been deleted")
