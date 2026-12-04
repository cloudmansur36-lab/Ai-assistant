"""Billing, metering, graceful quota handling, privacy export and deletion."""
from __future__ import annotations

import json

from app.core.db import SessionLocal
from app.models.billing import UsageEvent
from app.models.calls import Call
from tests.conftest import sign


async def test_plans_and_costs_are_public(client):
    plans = await client.get("/api/v1/billing/plans")
    assert plans.status_code == 200
    ids = {p["id"] for p in plans.json()}
    assert ids == {"free", "personal", "premium", "business"}

    costs = await client.get("/api/v1/billing/costs")
    body = costs.json()
    assert body["ai_minute_cost_paise"] > 0
    assert body["telecom_minute_cost_paise"] > 0
    assert body["infra_monthly_paise"] > 0


async def test_usage_metering_and_plan_switch(client, owner):
    usage = await client.get("/api/v1/billing/usage", headers=owner["headers"])
    assert usage.status_code == 200
    assert usage.json()["plan"] == "free"
    assert usage.json()["ai_minutes_included"] > 0

    checkout = await client.post(
        "/api/v1/billing/checkout", json={"plan": "personal"}, headers=owner["headers"]
    )
    assert checkout.status_code == 200
    assert checkout.json()["status"] == "active"
    assert "no card was charged" in checkout.json()["message"].lower()

    sub = await client.get("/api/v1/billing/subscription", headers=owner["headers"])
    assert sub.json()["plan"] == "personal"

    invoices = await client.get("/api/v1/billing/invoices", headers=owner["headers"])
    assert len(invoices.json()) == 1

    cancel = await client.post("/api/v1/billing/cancel", headers=owner["headers"])
    assert cancel.json()["cancel_at_period_end"] is True


async def test_quota_exhaustion_falls_back_to_voicemail(client, owner):
    await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown", "priority": 10},
        headers=owner["headers"],
    )
    async with SessionLocal() as session:
        session.add(
            UsageEvent(
                user_id=owner["user_id"],
                kind="ai_minute",
                quantity=500,  # far beyond the free allowance
                unit="minute",
                unit_cost_paise=140,
            )
        )
        await session.commit()

    usage = await client.get("/api/v1/billing/usage", headers=owner["headers"])
    assert usage.json()["quota_state"] == "exhausted"

    body = json.dumps(
        {"CallSid": "CA-quota", "From": "9876500002", "To": "9999900000", "Status": "ringing"}
    ).encode()
    hook = await client.post(
        "/api/v1/telephony/webhook/sandbox", content=body, headers=sign(body)
    )
    assert hook.status_code == 200
    assert hook.json()["screening_decision"] == "voicemail_quota_exceeded"
    assert hook.json()["status"] == "voicemail"


async def test_privacy_export_and_deletion(client, owner):
    await client.post(
        "/api/v1/contacts",
        json={"name": "Alice", "phone_e164": "9876500003", "is_vip": True},
        headers=owner["headers"],
    )
    await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown"},
        headers=owner["headers"],
    )
    body = json.dumps(
        {"CallSid": "CA-del", "From": "9876500003", "To": "9999900000", "Status": "ringing"}
    ).encode()
    hook = await client.post("/api/v1/telephony/webhook/sandbox", content=body, headers=sign(body))
    call_id = hook.json()["call_id"]

    export = await client.get("/api/v1/privacy/export", headers=owner["headers"])
    assert export.status_code == 200
    assert export.json()["user"]["email"] == "owner@robinx.example.com"
    assert len(export.json()["calls"]) == 1

    unconfirmed = await client.post("/api/v1/privacy/delete", headers=owner["headers"])
    assert unconfirmed.status_code == 403

    deleted = await client.post(
        "/api/v1/privacy/delete", params={"confirm": "true"}, headers=owner["headers"]
    )
    assert deleted.status_code == 200

    async with SessionLocal() as session:
        remaining = await session.get(Call, call_id)
        assert remaining is None, "call data must be gone after deletion"

    after = await client.get("/api/v1/calls", headers=owner["headers"])
    assert after.status_code == 401  # account deactivated
