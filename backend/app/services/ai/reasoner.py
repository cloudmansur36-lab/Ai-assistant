"""Provider facade for text/reasoning work.

`AI_TEXT_PROVIDER` selects the backend used for summarisation, intent
extraction and knowledge answers:

- `freebuff` (default) — Freebuff's OpenAI-compatible API.
- `gemini` — Gemini `generateContent` with a response schema.
- `none` — never call a model; heuristic summaries only.

Whichever provider is active, a missing key or an API failure degrades to the
deterministic heuristic summary labelled `source="heuristic"`.
"""
from __future__ import annotations

import logging

from app.core.config import settings
from app.services.ai.freebuff import FreebuffReasoner, freebuff_reasoner
from app.services.ai.gemini import GeminiReasoner, SummaryResult, gemini_reasoner, heuristic_summary

logger = logging.getLogger(__name__)


class Reasoner:
    """Stable interface used by API routes and services."""

    @property
    def provider(self) -> str:
        configured = settings.ai_text_provider
        if configured == "freebuff":
            return "freebuff" if settings.freebuff_api_key else "none"
        if configured == "gemini":
            return "gemini" if settings.gemini_api_key else "none"
        return "none"

    @property
    def active(self):
        # Built from current settings so a key added at runtime (env change,
        # test monkeypatch) is picked up without restarting the process.
        provider = self.provider
        if provider == "freebuff":
            if freebuff_reasoner.api_key == settings.freebuff_api_key:
                return freebuff_reasoner
            return FreebuffReasoner(
                api_key=settings.freebuff_api_key,
                model=settings.freebuff_model,
                base_url=settings.freebuff_api_base,
            )
        if provider == "gemini":
            if gemini_reasoner.api_key == settings.gemini_api_key:
                return gemini_reasoner
            return GeminiReasoner(api_key=settings.gemini_api_key)
        return None

    @property
    def enabled(self) -> bool:
        return self.provider != "none"

    @property
    def mode(self) -> str:
        return self.provider if self.enabled else "heuristic_fallback"

    @property
    def model(self) -> str:
        provider = self.provider
        if provider == "freebuff":
            return freebuff_reasoner.model
        if provider == "gemini":
            return gemini_reasoner.model
        return "none"

    async def summarize_call(self, **kwargs) -> SummaryResult:
        active = self.active
        if active is None:
            segments = kwargs.get("segments") or []
            return heuristic_summary(segments, kwargs.get("caller_number", ""))
        result = await active.summarize_call(**kwargs)
        if result.source == "heuristic" and result.degraded_reason is None:
            result.degraded_reason = f"{self.provider}_unavailable"
        return result

    async def extract_followups(self, **kwargs) -> dict | None:
        active = self.active
        return await active.extract_followups(**kwargs) if active else None

    async def answer_from_knowledge(self, **kwargs) -> str | None:
        """Only the Freebuff provider implements knowledge answering."""
        if self.provider == "freebuff":
            return await freebuff_reasoner.answer_from_knowledge(**kwargs)
        return None


reasoner = Reasoner()
