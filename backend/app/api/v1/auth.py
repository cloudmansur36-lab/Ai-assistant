"""Authentication: password, refresh rotation, Firebase, phone verification."""
from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session, utcnow
from app.core.deps import client_ip, get_current_user
from app.core.errors import Conflict, DependencyUnavailable, Forbidden, NotFound, Unauthorized
from app.core.phone import normalize
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    verify_password,
)
from app.models.billing import Subscription
from app.models.identity import Device, User
from app.schemas.auth import (
    FirebaseLoginRequest,
    LoginRequest,
    PhoneVerifyRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
)
from app.schemas.common import Message
from app.services import audit, billing

router = APIRouter(prefix="/auth", tags=["auth"])

# Development-only OTP store. A single owner instance needs no external SMS
# provider; production OTP delivery must be wired to an authorised provider.
_OTP_STORE: dict[str, tuple[str, object]] = {}
OTP_TTL_MINUTES = 5


async def _issue_tokens(
    session: AsyncSession, user: User, *, device_id: str | None = None
) -> TokenPair:
    raw, token_hash, expires_at = new_refresh_token()
    from app.models.identity import RefreshToken

    session.add(
        RefreshToken(
            user_id=user.id, token_hash=token_hash, expires_at=expires_at, device_id=device_id
        )
    )
    user.last_login_at = utcnow()
    await session.flush()
    return TokenPair(
        access_token=create_access_token(user_id=user.id, role=user.role, plan=user.plan),
        refresh_token=raw,
        expires_in=settings.access_token_ttl_minutes * 60,
    )


@router.post("/register", response_model=TokenPair, status_code=201)
async def register(
    payload: RegisterRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    if not settings.allow_registration:
        raise Forbidden("Registration is disabled on this deployment")

    existing = (
        await session.execute(select(User).where(User.email == payload.email.lower()))
    ).scalars().first()
    if existing:
        raise Conflict("An account with this email already exists")

    is_first = (await session.execute(select(User.id).limit(1))).scalars().first() is None
    # Single-owner deployments (the default) make every account an owner;
    # multi-user deployments only promote the first account and the configured
    # OWNER_EMAIL to owner, everyone else becomes a member.
    is_configured_owner = bool(
        settings.owner_email and payload.email.lower() == settings.owner_email.lower()
    )
    role = "owner" if (settings.single_owner or is_first or is_configured_owner) else "member"

    user = User(
        email=payload.email.lower(),
        phone_e164=normalize(payload.phone) if payload.phone else None,
        display_name=payload.display_name or payload.email.split("@")[0],
        password_hash=hash_password(payload.password),
        role=role,
    )
    session.add(user)
    await session.flush()

    # Personal/free plan by default: no card required to start.
    session.add(
        Subscription(
            user_id=user.id,
            plan="free",
            ai_minutes_included=billing.plan_limits("free")["ai_minutes"],
            period_start=utcnow(),
            period_end=utcnow() + timedelta(days=30),
        )
    )
    await session.flush()
    await audit.log(
        session,
        action="user.register",
        user_id=user.id,
        actor=user.email,
        target=user.id,
        ip=client_ip(request),
    )
    return await _issue_tokens(session, user)


@router.post("/login", response_model=TokenPair)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    user = (
        await session.execute(select(User).where(User.email == payload.email.lower()))
    ).scalars().first()
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise Unauthorized("Invalid email or password")
    if not user.is_active or user.is_deleted:
        raise Unauthorized("Account is not active")

    device_id = None
    if payload.device_name:
        device = Device(user_id=user.id, name=payload.device_name)
        session.add(device)
        await session.flush()
        device_id = device.id

    await audit.log(
        session, action="auth.login", user_id=user.id, actor=user.email, ip=client_ip(request)
    )
    return await _issue_tokens(session, user, device_id=device_id)


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    payload: RefreshRequest, session: AsyncSession = Depends(get_session)
):
    from app.models.identity import RefreshToken

    token_hash = hash_token(payload.refresh_token)
    record = (
        await session.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    ).scalars().first()
    if not record or record.revoked_at is not None or record.expires_at < utcnow():
        raise Unauthorized("Refresh token is invalid or expired")

    user = await session.get(User, record.user_id)
    if not user or not user.is_active or user.is_deleted:
        raise Unauthorized("Account is not active")

    # Rotation: the presented token is single-use.
    record.revoked_at = utcnow()
    return await _issue_tokens(session, user, device_id=record.device_id)


@router.post("/logout", response_model=Message)
async def logout(
    payload: RefreshRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    from app.models.identity import RefreshToken

    record = (
        await session.execute(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_token(payload.refresh_token),
                RefreshToken.user_id == user.id,
            )
        )
    ).scalars().first()
    if record and record.revoked_at is None:
        record.revoked_at = utcnow()
    return Message(message="Session revoked")


@router.post("/firebase", response_model=TokenPair)
async def firebase_login(
    payload: FirebaseLoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    from app.integrations.firebase import verify_id_token

    claims = verify_id_token(payload.id_token)
    uid = claims.get("uid") or claims.get("sub")
    email = (claims.get("email") or f"{uid}@firebase.local").lower()

    user = (
        await session.execute(select(User).where(User.firebase_uid == uid))
    ).scalars().first()
    if not user:
        user = (
            await session.execute(select(User).where(User.email == email))
        ).scalars().first()
    if not user:
        if not settings.allow_registration:
            raise Forbidden("Registration is disabled on this deployment")
        user = User(
            email=email,
            firebase_uid=uid,
            display_name=claims.get("name") or email.split("@")[0],
            phone_e164=normalize(claims["phone_number"]) if claims.get("phone_number") else None,
            role="owner",
        )
        session.add(user)
        await session.flush()
        session.add(
            Subscription(
                user_id=user.id,
                plan="free",
                ai_minutes_included=billing.plan_limits("free")["ai_minutes"],
                period_end=utcnow() + timedelta(days=30),
            )
        )
    else:
        user.firebase_uid = uid

    await audit.log(
        session, action="auth.firebase", user_id=user.id, actor=user.email, ip=client_ip(request)
    )
    return await _issue_tokens(session, user)


@router.post("/phone/request", response_model=Message)
async def request_phone_code(
    payload: PhoneVerifyRequest,
    user: User = Depends(get_current_user),
):
    """Request an OTP for the signed-in owner's phone.

    Production SMS delivery requires an authorised Indian SMS provider. Without
    one we refuse rather than pretend a message was sent; in development the
    code is returned in the response so the flow can be tested.
    """
    code = f"{secrets.randbelow(1_000_000):06d}"
    phone = normalize(payload.phone)
    _OTP_STORE[phone] = (code, utcnow() + timedelta(minutes=OTP_TTL_MINUTES))
    if settings.env in {"development", "test"}:
        return Message(message=f"Development mode: your verification code is {code}")
    raise DependencyUnavailable(
        "SMS delivery is not configured. Set up an authorised SMS provider before enabling "
        "phone verification in production."
    )


@router.post("/phone/verify", response_model=Message)
async def verify_phone_code(
    payload: PhoneVerifyRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    phone = normalize(payload.phone)
    record = _OTP_STORE.get(phone)
    if not record:
        raise NotFound("No verification code was requested for this number")
    code, expires_at = record
    if expires_at < utcnow():
        _OTP_STORE.pop(phone, None)
        raise Unauthorized("Verification code expired; request a new one")
    if not secrets.compare_digest(code, payload.code):
        raise Unauthorized("Incorrect verification code")

    user.phone_e164 = phone
    _OTP_STORE.pop(phone, None)
    await audit.log(session, action="user.phone_verified", user_id=user.id, actor=user.email)
    return Message(message="Phone number verified")
