"""Screening rules: engine semantics and the device-facing endpoint."""
from __future__ import annotations

import pytest

from app.services.screening import (
    DECISION_BLOCK,
    DECISION_CARRIER_ACTION,
    DECISION_RING,
    DECISION_SCREEN_AI,
    RuleContext,
    evaluate,
)

RULES = [
    {
        "id": "r1",
        "name": "Screen unknown",
        "mode": "screen_unknown",
        "enabled": True,
        "priority": 10,
        "applies_to": "unknown",
        "vip_bypass": True,
    }
]


def test_unknown_caller_is_screened_with_ai():
    decision = evaluate(RULES, RuleContext(number="+919876543210"))
    assert decision.decision == DECISION_SCREEN_AI
    assert decision.answer_with_ai is True
    assert decision.rule_id == "r1"


def test_saved_contact_rings_unless_rule_targets_all():
    assert evaluate(RULES, RuleContext(number="+919876543210", is_contact=True)).decision == DECISION_RING
    all_rule = [{**RULES[0], "applies_to": "all"}]
    assert evaluate(all_rule, RuleContext(number="+9198", is_contact=True)).decision == DECISION_SCREEN_AI


def test_vip_bypass_and_blocklist_precedence():
    vip = evaluate(RULES, RuleContext(number="+9198", is_vip=True, is_contact=True))
    assert vip.decision == DECISION_RING

    blocked = evaluate(RULES, RuleContext(number="+9198", is_blocked=True))
    assert blocked.decision == DECISION_BLOCK
    assert blocked.block is True

    bypass = evaluate(
        [{**RULES[0], "blocklist_bypass": True}], RuleContext(number="+9198", is_blocked=True)
    )
    assert bypass.decision == DECISION_SCREEN_AI


def test_disabled_rules_never_match():
    disabled = [{**RULES[0], "enabled": False}]
    assert evaluate(disabled, RuleContext(number="+9198")).decision == DECISION_RING


def test_schedule_window_inside_and_outside():
    scheduled = [
        {
            "id": "s1",
            "name": "Night answering",
            "mode": "screen_unknown",
            "enabled": True,
            "priority": 5,
            "applies_to": "unknown",
            "schedule": {"days": ["mon"], "start": "21:00", "end": "08:00"},
        }
    ]
    inside = evaluate(scheduled, RuleContext(number="+9198", local_hour=23, weekday="mon"))
    assert inside.decision == DECISION_SCREEN_AI
    outside = evaluate(scheduled, RuleContext(number="+9198", local_hour=12, weekday="mon"))
    assert outside.decision == DECISION_RING
    wrong_day = evaluate(scheduled, RuleContext(number="+9198", local_hour=23, weekday="tue"))
    assert wrong_day.decision == DECISION_RING


def test_priority_order_wins():
    rules = [
        {"id": "low", "name": "Ring business", "mode": "ring", "priority": 50, "applies_to": "all"},
        {"id": "high", "name": "Screen", "mode": "screen_all", "priority": 10, "applies_to": "all"},
    ]
    assert evaluate(rules, RuleContext(number="+9198")).rule_id == "high"


def test_carrier_forwarding_modes_are_never_faked():
    rule = [
        {
            "id": "f1",
            "name": "AI on busy",
            "mode": "ai_on_busy",
            "priority": 10,
            "applies_to": "all",
        }
    ]
    supported = evaluate(rule, RuleContext(number="+9198", carrier_forwarding_supported=True))
    assert supported.decision == DECISION_CARRIER_ACTION
    assert supported.requires_carrier_action is True

    unsupported = evaluate(rule, RuleContext(number="+9198", carrier_forwarding_supported=False))
    assert unsupported.requires_carrier_action is True
    assert unsupported.answer_with_ai is False


async def test_rules_crud_and_decision_endpoint(client, owner):
    created = await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown", "priority": 10},
        headers=owner["headers"],
    )
    assert created.status_code == 201, created.text
    rule_id = created.json()["id"]

    decision = await client.post(
        "/api/v1/screening/decision",
        json={"number": "9876543210"},
        headers=owner["headers"],
    )
    assert decision.status_code == 200
    body = decision.json()
    assert body["decision"] == "screen_with_ai"
    assert body["rule_id"] == rule_id
    assert body["cache_ttl_seconds"] > 0

    bad_mode = await client.post(
        "/api/v1/rules",
        json={"name": "Nope", "mode": "teleport"},
        headers=owner["headers"],
    )
    assert bad_mode.status_code == 400

    patched = await client.patch(
        f"/api/v1/rules/{rule_id}",
        json={"name": "Renamed", "mode": "screen_all", "priority": 3},
        headers=owner["headers"],
    )
    assert patched.status_code == 200
    assert patched.json()["mode"] == "screen_all"

    cache = await client.get("/api/v1/screening/cache", headers=owner["headers"])
    assert cache.status_code == 200
    assert len(cache.json()["rules"]) == 1

    deleted = await client.delete(f"/api/v1/rules/{rule_id}", headers=owner["headers"])
    assert deleted.status_code == 200

    modes = await client.get("/api/v1/rules/modes")
    assert {m["mode"] for m in modes.json()} >= {
        "screen_unknown",
        "ai_on_busy",
        "ai_on_no_answer",
        "ai_on_unreachable",
        "answer_unknown_cloud",
        "scheduled_ai",
        "block",
    }


async def test_vip_contact_bypasses_screening_via_api(client, owner):
    await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown", "priority": 10},
        headers=owner["headers"],
    )
    await client.post(
        "/api/v1/contacts",
        json={"name": "Family", "phone_e164": "+919812345678", "is_vip": True},
        headers=owner["headers"],
    )
    decision = await client.post(
        "/api/v1/screening/decision",
        json={"number": "+919812345678"},
        headers=owner["headers"],
    )
    assert decision.json()["decision"] == "ring"


async def test_rule_limit_follows_plan(client, owner):
    from app.core.db import SessionLocal
    from app.models.identity import User
    from app.services.billing import plan_limits

    async with SessionLocal() as session:
        user = await session.get(User, owner["user_id"])
        user.plan = "free"
        await session.commit()

    limit = plan_limits("free")["max_rules"]
    for i in range(limit):
        resp = await client.post(
            "/api/v1/rules",
            json={"name": f"r{i}", "mode": "screen_unknown", "priority": i + 1},
            headers=owner["headers"],
        )
        assert resp.status_code == 201

    over = await client.post(
        "/api/v1/rules",
        json={"name": "overflow", "mode": "screen_unknown"},
        headers=owner["headers"],
    )
    assert over.status_code == 409


@pytest.mark.parametrize(
    ("number", "expected"),
    [("+919876543210", "+919876543210"), ("09876543210", "+919876543210")],
)
async def test_numbers_are_normalised(client, owner, number, expected):
    resp = await client.post(
        "/api/v1/contacts",
        json={"name": "Test", "phone_e164": number},
        headers=owner["headers"],
    )
    assert resp.status_code == 201
    assert resp.json()["phone_e164"] == expected
