from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import ORMModel


class PlanOut(BaseModel):
    id: str
    name: str
    price_paise: int
    currency: str = "INR"
    ai_minutes: int
    max_rules: int
    features: list[str]


class SubscriptionOut(ORMModel):
    plan: str
    status: str
    provider: str
    ai_minutes_included: int
    period_start: datetime
    period_end: datetime | None
    cancel_at_period_end: bool


class UsageOut(BaseModel):
    plan: str
    period_start: datetime | None
    ai_minutes_used: float
    ai_minutes_included: int
    telecom_minutes_used: float
    remaining_minutes: float
    estimated_cost_paise: int
    quota_state: str


class CheckoutRequest(BaseModel):
    plan: str
    success_url: str | None = None


class CheckoutResponse(BaseModel):
    plan: str
    provider: str
    status: str
    checkout_url: str | None = None
    message: str


class InvoiceOut(ORMModel):
    id: str
    amount_paise: int
    currency: str
    status: str
    description: str
    created_at: datetime
