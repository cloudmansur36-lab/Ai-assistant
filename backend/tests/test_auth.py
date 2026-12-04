"""Authentication, session rotation and access control."""
from __future__ import annotations

import pytest


async def test_register_login_and_me(client):
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "a@robinx.example.com", "password": "Str0ngPass!23", "display_name": "A"},
    )
    assert reg.status_code == 201
    tokens = reg.json()
    assert tokens["access_token"] and tokens["refresh_token"]

    me = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "a@robinx.example.com"
    assert body["plan"] == "free"
    assert body["role"] == "owner"


async def test_duplicate_email_is_conflict(client):
    payload = {"email": "dup@robinx.example.com", "password": "Str0ngPass!23"}
    assert (await client.post("/api/v1/auth/register", json=payload)).status_code == 201
    second = await client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"


async def test_wrong_password_and_protected_route(client, owner):
    bad = await client.post(
        "/api/v1/auth/login", json={"email": "owner@robinx.example.com", "password": "wrong-pass"}
    )
    assert bad.status_code == 401
    assert (await client.get("/api/v1/calls")).status_code == 401
    assert (
        await client.get("/api/v1/calls", headers={"Authorization": "Bearer not-a-token"})
    ).status_code == 401


async def test_refresh_token_rotates_and_rejects_reuse(client, owner):
    first = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": owner["refresh_token"]}
    )
    assert first.status_code == 200
    rotated = first.json()

    reused = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": owner["refresh_token"]}
    )
    assert reused.status_code == 401

    again = await client.post("/api/v1/auth/refresh", json={"refresh_token": rotated["refresh_token"]})
    assert again.status_code == 200


async def test_logout_revokes_refresh_token(client, owner):
    logout = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": owner["refresh_token"]},
        headers=owner["headers"],
    )
    assert logout.status_code == 200
    reuse = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": owner["refresh_token"]}
    )
    assert reuse.status_code == 401


async def test_device_registration_and_profile_update(client, owner):
    device = await client.post(
        "/api/v1/devices",
        json={
            "name": "Pixel 8",
            "manufacturer": "Google",
            "model": "Pixel 8",
            "android_version": 34,
            "fcm_token": "fcm-token",
        },
        headers=owner["headers"],
    )
    assert device.status_code == 201
    assert device.json()["screening_role"] is False

    patched = await client.patch(
        f"/api/v1/devices/{device.json()['id']}",
        json={"screening_role": True},
        headers=owner["headers"],
    )
    assert patched.status_code == 200
    assert patched.json()["screening_role"] is True

    updated = await client.patch(
        "/api/v1/users/me",
        json={"preferred_languages": ["en", "hi", "bn"], "agent_name": "Robin"},
        headers=owner["headers"],
    )
    assert updated.status_code == 200
    assert updated.json()["preferred_languages"] == ["en", "hi", "bn"]

    invalid = await client.patch(
        "/api/v1/users/me", json={"preferred_languages": ["xx"]}, headers=owner["headers"]
    )
    assert invalid.status_code == 400


async def test_recording_consent_is_timestamped(client, owner):
    on = await client.patch(
        "/api/v1/users/me", json={"recording_enabled": True}, headers=owner["headers"]
    )
    assert on.status_code == 200
    assert on.json()["recording_enabled"] is True

    from app.core.db import SessionLocal
    from app.models.identity import User

    async with SessionLocal() as session:
        user = await session.get(User, owner["user_id"])
        assert user.recording_consent_at is not None


async def test_phone_verification_flow_in_dev(client, owner):
    request = await client.post(
        "/api/v1/auth/phone/request",
        json={"phone": "9876543210", "code": "000000"},
        headers=owner["headers"],
    )
    assert request.status_code == 200
    message = request.json()["message"]
    assert "verification code is" in message
    code = message.split("code is ")[-1].strip()

    verify = await client.post(
        "/api/v1/auth/phone/verify",
        json={"phone": "9876543210", "code": code},
        headers=owner["headers"],
    )
    assert verify.status_code == 200

    wrong = await client.post(
        "/api/v1/auth/phone/verify",
        json={"phone": "9876543210", "code": "111111"},
        headers=owner["headers"],
    )
    assert wrong.status_code == 404


@pytest.mark.parametrize("path", ["/api/v1/health", "/api/v1/config/public", "/"])
async def test_public_endpoints(client, path):
    assert (await client.get(path)).status_code == 200
