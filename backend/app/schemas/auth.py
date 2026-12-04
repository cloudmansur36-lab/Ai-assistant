from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    firebase_id_token: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    device_name: str | None = None


class FirebaseLoginRequest(BaseModel):
    id_token: str
    device_name: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class PhoneVerifyRequest(BaseModel):
    phone: str = Field(min_length=8, max_length=20)
    code: str = Field(min_length=4, max_length=8)

    @field_validator("phone")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()
