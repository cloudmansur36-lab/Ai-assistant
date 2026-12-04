"""Test fixtures.

Environment is configured *before* importing the app so Settings picks up the
isolated database and test secrets.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="robinx-tests-")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP}/test.db"
os.environ["ENV"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["AUTO_MIGRATE"] = "false"
os.environ["TELEPHONY_PROVIDER"] = "sandbox"
os.environ["TELEPHONY_WEBHOOK_SECRET"] = "test-webhook-secret"
os.environ["ALLOW_REGISTRATION"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["FCM_SERVER_KEY"] = ""
os.environ["RATE_LIMIT_PER_MINUTE"] = "10000"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app import models as _models  # noqa: F401,E402  (registers ORM tables)
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    async def create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(create())
    yield
    asyncio.run(engine.dispose())


@pytest.fixture(autouse=True)
async def _clean_tables():
    yield
    async with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(text(f"DELETE FROM {table.name}"))


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def session():
    async with SessionLocal() as s:
        yield s
        await s.commit()


async def _register(client: AsyncClient, email: str, password: str = "Str0ngPass!23") -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Owner"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    me = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {data['access_token']}"}
    )
    data["user_id"] = me.json()["id"]
    return data


@pytest.fixture
async def owner(client):
    data = await _register(client, "owner@robinx.example.com")
    data["headers"] = {"Authorization": f"Bearer {data['access_token']}"}
    return data


@pytest.fixture
async def second_user(client):
    data = await _register(client, "second@robinx.example.com")
    data["headers"] = {"Authorization": f"Bearer {data['access_token']}"}
    return data


def sign(body: bytes, timestamp: str | None = None, secret: str | None = None) -> dict:
    """Build signed webhook headers exactly as a provider integration would."""
    ts = timestamp or str(int(time.time()))
    mac = hmac.new(
        (secret or settings.telephony_webhook_secret).encode(), ts.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    return {
        "X-RobinX-Timestamp": ts,
        "X-RobinX-Signature": mac,
        "Content-Type": "application/json",
    }
