"""In-memory sliding-window rate limiter.

Single-instance deployments need no Redis. For multi-instance deployments swap
`RateLimiter` for a Redis-backed implementation with the same interface (see
docs/SECURITY.md, "Abuse protection").
"""
from __future__ import annotations

import time
from collections import deque


class RateLimiter:
    def __init__(self, *, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        bucket = self._hits.setdefault(key, deque())
        cutoff = now - self.window
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.limit:
            retry_after = int(self.window - (now - bucket[0])) + 1
            return False, max(1, retry_after)
        bucket.append(now)
        if len(self._hits) > 10_000:  # crude bound on memory
            for stale in [k for k, v in self._hits.items() if not v]:
                self._hits.pop(stale, None)
        return True, 0
