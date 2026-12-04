"""Application configuration.

Every secret and provider identifier is read from the environment so that no
credential is ever committed. Defaults are safe for local development only.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # --- platform -----------------------------------------------------------
    env: Literal["development", "staging", "production", "test"] = "development"
    app_name: str = "RobinX AI"
    api_base_url: str = "http://localhost:8000"
    brand_tagline: str = "Your intelligent AI receptionist and calling assistant"
    log_level: str = "INFO"
    auto_migrate: bool = True

    # --- database -----------------------------------------------------------
    # Free, zero-dependency local default. Point at PostgreSQL in production:
    # postgresql+asyncpg://user:pass@host/db
    database_url: str = "sqlite+aiosqlite:///./robinx.db"

    # --- auth ---------------------------------------------------------------
    secret_key: str = "dev-only-insecure-secret-change-in-production"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 30
    allow_registration: bool = True
    # Personal deployment: every account is an owner. Set false for multi-user.
    single_owner: bool = True
    # When set, this address is always promoted to the platform owner role.
    owner_email: str | None = None
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://localhost:8081"

    # --- rate limiting ------------------------------------------------------
    rate_limit_per_minute: int = 240
    # Shared secret for voice-gateway -> backend internal calls.
    internal_service_token: str = "dev-internal-token"
    screening_cache_ttl_seconds: int = 300

    # --- Gemini -------------------------------------------------------------
    gemini_api_key: str | None = None
    gemini_api_base: str = "https://generativelanguage.googleapis.com"
    gemini_ws_url: str = (
        "wss://generativelanguage.googleapis.com/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
    )
    # Overridable because model availability/pricing changes; validate before release.
    gemini_live_model: str = "gemini-3.8-live"
    gemini_reasoning_model: str = "gemini-2.5-flash"
    gemini_voice: str = "Aoede"
    gemini_input_sample_rate: int = 16000
    # --- text/reasoning provider ------------------------------------
    # freebuff (default) | gemini | none. Voice conversations still need a
    # realtime audio API (Gemini Live); Freebuff serves chat completions.
    ai_text_provider: Literal["freebuff", "gemini", "none"] = "freebuff"
    freebuff_api_key: str | None = None
    freebuff_api_base: str = "https://freebuff.com/api/v1/paid"
    freebuff_model: str = "google/gemini-2.5-flash"
    freebuff_timeout_seconds: float = 30.0
    gemini_output_sample_rate: int = 24000
    agent_name: str = "RobinX AI"
    agent_greeting: str = (
        "Hello! I'm RobinX AI, the virtual assistant. The person you're calling is "
        "currently unavailable. How may I help you?"
    )

    # --- telephony ----------------------------------------------------------
    telephony_provider: Literal["sandbox", "exotel", "knowlarity", "sip"] = "sandbox"
    telephony_webhook_secret: str = "dev-webhook-secret"
    telephony_webhook_tolerance_seconds: int = 300
    exotel_sid: str | None = None
    exotel_api_key: str | None = None
    exotel_api_token: str | None = None
    exotel_subdomain: str = "api.exotel.com"
    exotel_caller_id: str | None = None
    knowlarity_api_key: str | None = None
    knowlarity_sr_number: str | None = None
    sip_ws_url: str | None = None
    sip_username: str | None = None
    sip_password: str | None = None
    media_stream_public_url: str = "wss://localhost:8081/v1/sessions"
    voice_gateway_url: str = "http://localhost:8081"

    # --- billing ------------------------------------------------------------
    billing_provider: Literal["razorpay", "manual"] = "manual"
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    razorpay_webhook_secret: str | None = None
    currency: str = "INR"

    # --- firebase -----------------------------------------------------------
    firebase_project_id: str | None = None
    fcm_server_key: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def gemini_enabled(self) -> bool:
        return bool(self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
