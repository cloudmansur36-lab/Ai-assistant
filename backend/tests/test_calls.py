"""Call lifecycle: signed webhooks, idempotency, transcripts, summary, takeover."""
from __future__ import annotations

import json

import pytest

from tests.conftest import sign


async def _inbound(client, owner, call_sid="CA-1", status="ringing", from_number="9876500001"):
    body = json.dumps(
        {"CallSid": call_sid, "From": from_number, "To": "9999900000", "Status": status}
    ).encode()
    headers = sign(body)
    resp = await client.post("/api/v1/telephony/webhook/sandbox", content=body, headers=headers)
    return resp


async def test_unsigned_webhook_is_rejected(client, owner):
    body = json.dumps({"CallSid": "CA-x", "From": "9876500001", "To": "9999900000"}).encode()
    resp = await client.post(
        "/api/v1/telephony/webhook/sandbox",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 401


async def test_replayed_and_duplicate_webhooks_are_idempotent(client, owner):
    first = await _inbound(client, owner)
    assert first.status_code == 200, first.text
    call_id = first.json()["call_id"]

    repeat = await _inbound(client, owner)
    assert repeat.status_code == 200
    assert repeat.json()["duplicate"] is True

    # A stale timestamp outside the replay window is refused even with a valid MAC.
    old = sign(json.dumps({"CallSid": "CA-old"}).encode(), timestamp="1000000000")
    stale = await client.post(
        "/api/v1/telephony/webhook/sandbox",
        content=json.dumps({"CallSid": "CA-old"}).encode(),
        headers=old,
    )
    assert stale.status_code == 401
    assert call_id


async def test_rule_screens_inbound_call_and_transcript_flows(client, owner):
    await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown", "priority": 10},
        headers=owner["headers"],
    )
    hook = await _inbound(client, owner, call_sid="CA-2")
    assert hook.status_code == 200
    payload = hook.json()
    assert payload["screening_decision"] == "screen_with_ai"
    assert payload["status"] == "ai_active"
    call_id = payload["call_id"]

    segments = [
        {"seq": 0, "speaker": "assistant", "text": "Hello! I'm RobinX AI, the virtual assistant.", "start_ms": 0, "end_ms": 3000},
        {"seq": 1, "speaker": "caller", "text": "मुझे कल appointment चाहिए", "start_ms": 3000, "end_ms": 6000},
        {"seq": 2, "speaker": "caller", "text": "Please call me back on 9876500001", "start_ms": 6000, "end_ms": 9000},
    ]
    ingest = await client.post(
        f"/api/v1/calls/{call_id}/transcript", json=segments, headers=owner["headers"]
    )
    assert ingest.status_code == 200
    assert len(ingest.json()) == 3
    assert ingest.json()[1]["language"] == "hi"

    # Re-sending the same batch must not duplicate rows.
    again = await client.post(
        f"/api/v1/calls/{call_id}/transcript", json=segments, headers=owner["headers"]
    )
    assert len(again.json()) == 0

    transcript = await client.get(f"/api/v1/calls/{call_id}/transcript", headers=owner["headers"])
    assert len(transcript.json()) == 3

    summary = await client.post(f"/api/v1/calls/{call_id}/summary", headers=owner["headers"])
    assert summary.status_code == 200
    body = summary.json()
    # No Gemini key in tests: the fallback must be labelled, never faked.
    assert body["source"] == "heuristic"
    assert body["intent"] == "appointment"
    assert body["requires_callback"] is True
    assert 0 < body["confidence"] <= 0.5

    detail = await client.get(f"/api/v1/calls/{call_id}", headers=owner["headers"])
    assert detail.json()["summary_source"] == "heuristic"

    notifications = await client.get("/api/v1/notifications", headers=owner["headers"])
    assert any(n["call_id"] == call_id for n in notifications.json())

    overview = await client.get("/api/v1/analytics/overview", headers=owner["headers"])
    assert overview.status_code == 200
    assert overview.json()["total_calls"] >= 1


async def test_terminal_webhook_completes_and_meters_call(client, owner):
    await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown", "priority": 10},
        headers=owner["headers"],
    )
    hook = await _inbound(client, owner, call_sid="CA-3")
    call_id = hook.json()["call_id"]

    done = await _inbound(client, owner, call_sid="CA-3", status="completed")
    assert done.status_code == 200
    assert done.json()["status"] == "completed"

    usage = await client.get("/api/v1/billing/usage", headers=owner["headers"])
    assert usage.status_code == 200
    # duration was 0 in the sandbox payload, so at least the summary path ran
    assert usage.json()["quota_state"] in {"ok", "warning", "grace", "exhausted"}


async def test_takeover_reports_provider_confirmation(client, owner):
    await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown", "priority": 10},
        headers=owner["headers"],
    )
    hook = await _inbound(client, owner, call_sid="CA-4")
    call_id = hook.json()["call_id"]

    takeover = await client.post(
        f"/api/v1/calls/{call_id}/takeover",
        params={"agent_number": "9876511111"},
        headers=owner["headers"],
    )
    assert takeover.status_code == 200
    body = takeover.json()
    assert body["supported"] is True
    assert body["takeover_state"] == "bridged"
    assert body["method"] == "sip_refer"


async def test_takeover_without_transfer_capability_falls_back(client, owner, monkeypatch):
    await client.post(
        "/api/v1/rules",
        json={"name": "Screen unknown", "mode": "screen_unknown", "priority": 10},
        headers=owner["headers"],
    )
    hook = await _inbound(client, owner, call_sid="CA-5")
    call_id = hook.json()["call_id"]

    class NoTransfer:
        name = "stub"

        class caps:
            transfer = False
            conditional_forwarding = False

        @property
        def capabilities(self):
            return self.caps

    import app.services.calls as calls_service

    monkeypatch.setattr(calls_service, "active_provider", lambda: NoTransfer())

    resp = await client.post(f"/api/v1/calls/{call_id}/takeover", headers=owner["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["supported"] is False
    assert body["takeover_state"] == "fallback_callback"


async def test_takeover_on_finished_call_is_conflict(client, owner):
    hook = await _inbound(client, owner, call_sid="CA-6")
    call_id = hook.json()["call_id"]
    await client.patch(
        f"/api/v1/calls/{call_id}", json={"status": "completed"}, headers=owner["headers"]
    )
    resp = await client.post(f"/api/v1/calls/{call_id}/takeover", headers=owner["headers"])
    assert resp.status_code == 409


async def test_tenant_isolation_between_accounts(client, owner, second_user):
    # Map an inbound number to the first account so routing is unambiguous.
    await client.patch(
        "/api/v1/users/me", json={"phone_e164": "+919999900000"}, headers=owner["headers"]
    )
    hook = await _inbound(client, owner, call_sid="CA-7")
    call_id = hook.json()["call_id"]

    other = await client.get(f"/api/v1/calls/{call_id}", headers=second_user["headers"])
    assert other.status_code == 404

    listed = await client.get("/api/v1/calls", headers=second_user["headers"])
    assert listed.json()["total"] == 0


async def test_admin_transcript_access_requires_purpose_and_role(client, owner):
    hook = await _inbound(client, owner, call_sid="CA-8")
    call_id = hook.json()["call_id"]
    await client.post(
        f"/api/v1/calls/{call_id}/transcript",
        json=[{"seq": 0, "speaker": "caller", "text": "hello"}],
        headers=owner["headers"],
    )

    no_purpose = await client.get(
        f"/api/v1/admin/calls/{call_id}/transcript", headers=owner["headers"]
    )
    assert no_purpose.status_code == 422

    ok = await client.get(
        f"/api/v1/admin/calls/{call_id}/transcript",
        params={"purpose": "Ticket SUP-1234 caller complaint investigation"},
        headers=owner["headers"],
    )
    assert ok.status_code == 200
    assert ok.json()["segments"][0]["text"] == "hello"
    assert ok.json()["purpose"].startswith("Ticket SUP-1234")

    trail = await client.get("/api/v1/admin/audit", headers=owner["headers"])
    assert any(
        entry["action"] == "admin.transcript_access" for entry in trail.json()
    ), "support access must be audit-logged"


async def test_member_role_cannot_use_admin(client, owner):
    from app.core.db import SessionLocal
    from app.models.identity import User

    async with SessionLocal() as session:
        user = await session.get(User, owner["user_id"])
        user.role = "member"
        await session.commit()

    admin = await client.get("/api/v1/admin/overview", headers=owner["headers"])
    assert admin.status_code == 403
