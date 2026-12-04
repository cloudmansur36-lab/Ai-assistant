"""Deterministic call-screening rule engine.

This module is pure (no I/O) so that the exact same logic can run:
  * on-device inside CallScreeningService for an instant local answer, and
  * on the backend for consistency, audits and cloud-routed rules.

Android's CallScreeningService must respond in a few seconds and cannot wait on
the network, so the device evaluates cached rules locally and uses the backend
only as a fallback/second opinion.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time

DECISION_RING = "ring"
DECISION_SCREEN_AI = "screen_with_ai"
DECISION_FORWARD_CLOUD = "forward_to_cloud"
DECISION_BLOCK = "block"
DECISION_CARRIER_ACTION = "carrier_forwarding_required"

# rule.mode -> capabilities
MODE_INFO: dict[str, dict] = {
    "ring": {
        "label": "Ring normally",
        "decision": DECISION_RING,
        "answer_with_ai": False,
        "route_to_cloud": False,
        "carrier": False,
    },
    "allow_contacts": {
        "label": "Let saved contacts ring, screen everyone else",
        "decision": DECISION_SCREEN_AI,
        "answer_with_ai": True,
        "route_to_cloud": False,
        "carrier": False,
    },
    "screen_unknown": {
        "label": "Screen unknown callers with AI",
        "decision": DECISION_SCREEN_AI,
        "answer_with_ai": True,
        "route_to_cloud": False,
        "carrier": False,
    },
    "screen_all": {
        "label": "Screen every eligible caller",
        "decision": DECISION_SCREEN_AI,
        "answer_with_ai": True,
        "route_to_cloud": False,
        "carrier": False,
    },
    "answer_unknown_cloud": {
        "label": "Answer unknown callers through cloud routing",
        "decision": DECISION_FORWARD_CLOUD,
        "answer_with_ai": True,
        "route_to_cloud": True,
        "carrier": True,
    },
    "ai_on_no_answer": {
        "label": "AI answers after forwarding on no answer",
        "decision": DECISION_CARRIER_ACTION,
        "answer_with_ai": True,
        "route_to_cloud": True,
        "carrier": True,
    },
    "ai_on_busy": {
        "label": "AI answers after forwarding when busy",
        "decision": DECISION_CARRIER_ACTION,
        "answer_with_ai": True,
        "route_to_cloud": True,
        "carrier": True,
    },
    "ai_on_unreachable": {
        "label": "AI answers after forwarding when unreachable",
        "decision": DECISION_CARRIER_ACTION,
        "answer_with_ai": True,
        "route_to_cloud": True,
        "carrier": True,
    },
    "scheduled_ai": {
        "label": "Scheduled AI answering",
        "decision": DECISION_SCREEN_AI,
        "answer_with_ai": True,
        "route_to_cloud": False,
        "carrier": False,
    },
    "block": {
        "label": "Block caller",
        "decision": DECISION_BLOCK,
        "answer_with_ai": False,
        "route_to_cloud": False,
        "carrier": False,
    },
}

DAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass
class RuleContext:
    number: str
    is_contact: bool = False
    is_vip: bool = False
    is_blocked: bool = False
    local_hour: int | None = None
    weekday: str | None = None
    carrier_forwarding_supported: bool = True


@dataclass
class Decision:
    decision: str
    reason: str
    rule_id: str | None = None
    rule_name: str | None = None
    answer_with_ai: bool = False
    route_to_cloud: bool = False
    block: bool = False
    requires_carrier_action: bool = False
    meta: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "answer_with_ai": self.answer_with_ai,
            "route_to_cloud": self.route_to_cloud,
            "block": self.block,
            "requires_carrier_action": self.requires_carrier_action,
        }


def _rule_value(rule, key: str, default=None):  # noqa: ANN001
    if isinstance(rule, dict):
        return rule.get(key, default)
    return getattr(rule, key, default)


def _in_window(schedule: dict, ctx: RuleContext) -> bool:
    if not schedule:
        return True
    days = [d.lower()[:3] for d in schedule.get("days") or []]
    if days and ctx.weekday and ctx.weekday.lower()[:3] not in days:
        return False
    start, end = schedule.get("start"), schedule.get("end")
    if not start or not end or ctx.local_hour is None:
        return True
    try:
        s = time.fromisoformat(start)
        e = time.fromisoformat(end)
    except ValueError:
        return True
    now = time(hour=ctx.local_hour)
    if s <= e:
        return s <= now <= e
    return now >= s or now <= e  # window crosses midnight


def _applies(rule, ctx: RuleContext) -> bool:  # noqa: ANN001
    applies_to = _rule_value(rule, "applies_to", "unknown")
    if applies_to == "all":
        return True
    if applies_to == "contact":
        return ctx.is_contact
    if applies_to == "number":
        target = _rule_value(rule, "phone_e164")
        return bool(target) and target == ctx.number
    return not ctx.is_contact


def evaluate(rules: list, ctx: RuleContext) -> Decision:
    """Evaluate rules in priority order (lowest number wins).

    Ordering guarantees, independent of rule priority:
      1. An explicitly blocked number is always blocked.
      2. A VIP contact bypasses AI screening when the rule allows it.
      3. Carrier-side forwarding is never reported as active unless the provider
         actually supports it — we return `requires_carrier_action` instead.
    """
    active = [r for r in rules if _rule_value(r, "enabled", True)]
    active.sort(key=lambda r: _rule_value(r, "priority", 100))

    if ctx.is_blocked:
        for rule in active:
            if ctx.is_vip and _rule_value(rule, "vip_bypass", True):
                break
            if not _rule_value(rule, "blocklist_bypass", False):
                return Decision(
                    DECISION_BLOCK, "Number is on the blocklist", _rule_value(rule, "id"), _rule_value(rule, "name"), block=True
                )

    if ctx.is_vip:
        for rule in active:
            if _rule_value(rule, "vip_bypass", True):
                return Decision(
                    DECISION_RING,
                    "VIP contact bypasses AI screening",
                    _rule_value(rule, "id"),
                    _rule_value(rule, "name"),
                )

    for rule in active:
        if not _applies(rule, ctx):
            continue
        if not _in_window(_rule_value(rule, "schedule", {}) or {}, ctx):
            continue
        mode = _rule_value(rule, "mode", "screen_unknown")
        info = MODE_INFO.get(mode)
        if not info:
            continue
        decision = info["decision"]
        reason = f"Matched rule '{_rule_value(rule, 'name', 'rule')}' ({info['label']})"
        carrier_needed = info["carrier"]

        if decision == DECISION_RING:
            return Decision(DECISION_RING, reason, _rule_value(rule, "id"), _rule_value(rule, "name"))

        if carrier_needed and not ctx.carrier_forwarding_supported:
            return Decision(
                DECISION_CARRIER_ACTION,
                reason + " — requires carrier call-forwarding, which this line/provider does not support",
                _rule_value(rule, "id"),
                _rule_value(rule, "name"),
                requires_carrier_action=True,
            )

        if decision == DECISION_CARRIER_ACTION:
            # Forwarding happens at the carrier; the app cannot enforce it per
            # contact, so we surface which forwarding is required.
            return Decision(
                decision,
                reason,
                _rule_value(rule, "id"),
                _rule_value(rule, "name"),
                answer_with_ai=True,
                route_to_cloud=True,
                requires_carrier_action=True,
                meta={"forward_when": mode.replace("ai_on_", "")},
            )

        return Decision(
            decision,
            reason,
            _rule_value(rule, "id"),
            _rule_value(rule, "name"),
            answer_with_ai=info["answer_with_ai"],
            route_to_cloud=info["route_to_cloud"],
        )

    # No rule matched: safe default is to let the call ring.
    return Decision(DECISION_RING, "No enabled rule matched; default is to ring")
