"""HTTP client for the internal backend API."""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class BackendError(Exception):
    pass


class BackendClient:
    def __init__(self, *, base_url: str, service_token: str, timeout: float = 10.0,
                 http: httpx.AsyncClient | None = None):
        self.base_url = base_url.rstrip("/")
        self.service_token = service_token
        self.timeout = timeout
        self._http = http

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"X-Service-Token": self.service_token},
                timeout=self.timeout,
            )
        return self._http

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _request(self, method: str, path: str, **kwargs) -> Any:
        client = self._client()
        try:
            resp = await client.request(method, f"/api/v1{path}", **kwargs)
        except httpx.HTTPError as exc:
            raise BackendError(f"{method} {path} failed: {exc}") from exc
        if resp.status_code >= 400:
            raise BackendError(f"{method} {path} -> {resp.status_code}: {resp.text[:200]}")
        return resp.json() if resp.content else {}

    async def bootstrap(self, call_id: str) -> dict:
        return await self._request("GET", f"/internal/sessions/{call_id}/bootstrap")

    async def push_transcript(self, call_id: str, segments: list[dict]) -> dict:
        return await self._request("POST", f"/internal/calls/{call_id}/transcript", json=segments)

    async def push_ai_seconds(self, call_id: str, seconds: float) -> dict:
        return await self._request(
            "POST", f"/internal/calls/{call_id}/ai-seconds", params={"seconds": seconds}
        )

    async def finalize(self, call_id: str) -> dict:
        return await self._request("POST", f"/internal/calls/{call_id}/finalize")
