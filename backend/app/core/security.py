"""Password hashing, JWT issuance and webhook signing helpers."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Any

import jwt

from app.core.config import settings
from app.core.db import utcnow

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


class TokenError(Exception):
    pass


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algo, n, r, p, salt_hex, hash_hex = encoded.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(hash_hex)),
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def create_access_token(*, user_id: str, role: str, plan: str) -> str:
    now = utcnow()
    payload = {
        "sub": user_id,
        "role": role,
        "plan": plan,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_ttl_minutes)).timestamp()),
        "iss": "robinx-ai",
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=["HS256"], issuer="robinx-ai"
        )
    except jwt.PyJWTError as exc:  # pragma: no cover - thin wrapper
        raise TokenError(str(exc)) from exc
    if payload.get("type") != "access":
        raise TokenError("wrong token type")
    return payload


def new_refresh_token() -> tuple[str, str, "object"]:
    """Returns (raw token, sha256 hash, expiry). Only the hash is persisted."""
    from datetime import datetime

    raw = secrets.token_urlsafe(48)
    return (
        raw,
        hashlib.sha256(raw.encode()).hexdigest(),
        utcnow() + timedelta(days=settings.refresh_token_ttl_days),
    )


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def sign_webhook(secret: str, body: bytes, timestamp: str) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return mac.hexdigest()


def verify_webhook_signature(
    secret: str, body: bytes, timestamp: str, signature: str, tolerance: int
) -> bool:
    """HMAC-SHA256 over `timestamp.body` with replay-window enforcement."""
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs(int(utcnow().timestamp()) - ts) > tolerance:
        return False
    expected = sign_webhook(secret, body, timestamp)
    return hmac.compare_digest(expected, signature or "")
