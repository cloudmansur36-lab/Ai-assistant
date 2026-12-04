from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel

SPEAKERS = ("caller", "assistant", "system")


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone_e164: str = Field(min_length=6, max_length=20)
    company: str | None = None
    tags: list[str] = Field(default_factory=list)
    is_vip: bool = False
    is_blocked: bool = False
    notes: str | None = None


class ContactOut(ORMModel):
    id: str
    name: str
    phone_e164: str
    company: str | None
    tags: list[str]
    is_vip: bool
    is_blocked: bool
    notes: str | None


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    mode: str = Field(default="screen_unknown")
    enabled: bool = True
    priority: int = Field(default=100, ge=1, le=1000)
    applies_to: str = "unknown"
    phone_e164: str | None = None
    vip_bypass: bool = True
    blocklist_bypass: bool = False
    schedule: dict = Field(default_factory=dict)
    languages: list[str] = Field(default_factory=lambda: ["en", "hi"])


class RuleOut(ORMModel):
    id: str
    name: str
    mode: str
    enabled: bool
    priority: int
    applies_to: str
    phone_e164: str | None
    vip_bypass: bool
    blocklist_bypass: bool
    schedule: dict
    languages: list[str]


class ScreeningRequest(BaseModel):
    """Called by the Android CallScreeningService inside its response window."""

    number: str = Field(min_length=3, max_length=20)
    direction: str = "inbound"
    is_contact: bool = False
    is_vip: bool = False
    is_blocked: bool = False
    local_hour: int | None = Field(default=None, ge=0, le=23)
    weekday: str | None = None
    carrier_forwarding_supported: bool = True


class ScreeningResponse(BaseModel):
    decision: str
    reason: str
    rule_id: str | None = None
    rule_name: str | None = None
    answer_with_ai: bool = False
    route_to_cloud: bool = False
    block: bool = False
    requires_carrier_action: bool = False
    latency_budget_ms: int = 4500
    cache_ttl_seconds: int = 300


class TranscriptSegmentIn(BaseModel):
    seq: int = Field(ge=0)
    speaker: str = "caller"
    text: str = ""
    language: str | None = None
    start_ms: int = 0
    end_ms: int = 0
    confidence: float = 0.0
    is_final: bool = True


class TranscriptSegmentOut(ORMModel):
    seq: int
    speaker: str
    text: str
    language: str | None
    start_ms: int
    end_ms: int
    confidence: float
    is_final: bool


class CallOut(ORMModel):
    id: str
    direction: str
    from_e164: str
    to_e164: str
    caller_name: str | None
    status: str
    screening_decision: str | None
    provider: str
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int
    ai_seconds: int
    language: str | None
    intent: str | None
    summary: str | None
    important_points: list
    urgency: str | None
    requires_callback: bool
    extracted: dict
    confidence: float
    summary_source: str | None
    takeover_state: str
    spam_score: float
    recording_url: str | None


class CallCreate(BaseModel):
    direction: str = "inbound"
    from_e164: str
    to_e164: str = ""
    provider: str = "sandbox"
    provider_call_id: str | None = None
    status: str = "ringing"


class CallUpdate(BaseModel):
    status: str | None = None
    ended_at: datetime | None = None
    duration_seconds: int | None = None
    ai_seconds: int | None = None
    recording_url: str | None = None


class TakeoverResponse(BaseModel):
    call_id: str
    takeover_state: str
    supported: bool
    method: str | None = None
    message: str


class AiStatus(BaseModel):
    enabled: bool
    mode: str
    provider: str = ""
    live_model: str
    reasoning_model: str
    languages: list[str]


class SummaryOut(BaseModel):
    call_id: str
    summary: str
    intent: str
    urgency: str
    requires_callback: bool
    important_points: list[str]
    extracted: dict
    confidence: float
    source: str
    language: str | None
