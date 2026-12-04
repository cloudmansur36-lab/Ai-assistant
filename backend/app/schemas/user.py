from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import ORMModel

LANGUAGES = {
    "en": "English",
    "hi": "Hindi",
    "bn": "Bengali",
    "ta": "Tamil",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "mr": "Marathi",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "ur": "Urdu",
}


class UserOut(ORMModel):
    id: str
    email: EmailStr
    phone_e164: str | None = None
    display_name: str
    role: str
    plan: str
    locale: str
    preferred_languages: list[str]
    timezone: str
    agent_name: str
    agent_voice: str
    recording_enabled: bool
    retention_days: int
    onboarded: bool
    is_active: bool


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    phone_e164: str | None = Field(default=None, max_length=20)
    locale: str | None = Field(default=None, max_length=10)
    preferred_languages: list[str] | None = None
    timezone: str | None = None
    agent_name: str | None = Field(default=None, max_length=60)
    agent_voice: str | None = Field(default=None, max_length=40)
    recording_enabled: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    onboarded: bool | None = None


class DeviceIn(BaseModel):
    name: str = Field(default="Android device", max_length=120)
    platform: Literal["android"] = "android"
    manufacturer: str | None = None
    model: str | None = None
    android_version: int | None = Field(default=None, ge=21, le=40)
    app_version: str | None = None
    fcm_token: str | None = Field(default=None, max_length=255)


class DeviceOut(ORMModel):
    id: str
    name: str
    platform: str
    manufacturer: str | None
    model: str | None
    android_version: int | None
    app_version: str | None
    screening_role: bool
    dialer_role: bool
    call_log_access: bool
    sip_capable: bool
    last_seen_at: object | None


class DevicePatch(BaseModel):
    name: str | None = None
    fcm_token: str | None = None
    screening_role: bool | None = None
    dialer_role: bool | None = None
    call_log_access: bool | None = None
    sip_capable: bool | None = None
    app_version: str | None = None
