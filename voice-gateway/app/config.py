"""Voice gateway configuration (environment driven)."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    env: str = "development"
    log_level: str = "INFO"
    host: str = "0.0.0.0"
    port: int = 8081

    backend_base_url: str = "http://localhost:8000"
    internal_service_token: str = "dev-internal-token"

    gemini_api_key: str | None = None
    gemini_ws_url: str = (
        "wss://generativelanguage.googleapis.com/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
    )
    gemini_live_model: str = "gemini-3.8-live"
    gemini_voice: str = "Aoede"
    gemini_input_sample_rate: int = 16000
    gemini_output_sample_rate: int = 24000

    # Barge-in: caller speech above this RMS stops playback of queued audio.
    vad_threshold: float = 0.06
    transcript_flush_seconds: float = 4.0
    max_session_seconds: int = 1800
    reconnect_attempts: int = 2

    telephony_provider: str = "sandbox"
    agent_greeting: str = (
        "Hello! I'm RobinX AI, the virtual assistant. The person you're calling is "
        "currently unavailable. How may I help you?"
    )

    @property
    def gemini_enabled(self) -> bool:
        return bool(self.gemini_api_key)


@lru_cache
def get_settings() -> GatewaySettings:
    return GatewaySettings()


settings = get_settings()
