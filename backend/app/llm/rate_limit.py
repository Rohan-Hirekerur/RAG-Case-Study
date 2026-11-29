"""Client-side rate limiting so free-tier quotas are respected instead of hitting HTTP 429."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable

from app.llm.catalog import ProviderCatalog
from app.llm.usage import UsageStore

Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]


class DailyQuotaExceededError(Exception):
    def __init__(self, provider: str, limit: int) -> None:
        super().__init__(f"Daily request quota for '{provider}' is used up ({limit} requests)")
        self.provider = provider
        self.limit = limit


class SlidingWindowLimiter:
    """Allow at most ``limit`` acquisitions in any ``window`` seconds; extra callers wait."""

    def __init__(
        self,
        limit: int,
        window: float = 60.0,
        *,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self.limit = limit
        self.window = window
        self._clock = clock
        self._sleep = sleep
        self._stamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    def _prune(self, now: float) -> None:
        while self._stamps and now - self._stamps[0] >= self.window:
            self._stamps.popleft()

    def next_available_in(self) -> float:
        now = self._clock()
        self._prune(now)
        if len(self._stamps) < self.limit:
            return 0.0
        return max(0.0, self._stamps[0] + self.window - now)

    async def acquire(self) -> float:
        """Wait for a free slot and take it. Returns the seconds spent waiting."""
        waited = 0.0
        while True:
            async with self._lock:
                now = self._clock()
                self._prune(now)
                if len(self._stamps) < self.limit:
                    self._stamps.append(now)
                    return waited
                delay = self._stamps[0] + self.window - now
            await self._sleep(delay)
            waited += delay


class ProviderRateLimiter:
    """Per-provider requests-per-minute pacing plus a persisted requests-per-day budget."""

    def __init__(self, catalog: ProviderCatalog, usage: UsageStore) -> None:
        self.catalog = catalog
        self.usage = usage
        self._per_minute: dict[str, SlidingWindowLimiter] = {}

    def _minute_limiter(self, provider_id: str) -> SlidingWindowLimiter | None:
        rpm = self.catalog.get(provider_id).limits.rpm
        if not rpm:
            return None
        limiter = self._per_minute.get(provider_id)
        if limiter is None:
            limiter = self._per_minute[provider_id] = SlidingWindowLimiter(rpm, 60.0)
        return limiter

    async def acquire(self, provider_id: str) -> float:
        rpd = self.catalog.get(provider_id).limits.rpd
        if rpd:
            used = (await self.usage.today(provider_id)).requests
            if used >= rpd:
                raise DailyQuotaExceededError(provider_id, rpd)
        limiter = self._minute_limiter(provider_id)
        return await limiter.acquire() if limiter else 0.0
