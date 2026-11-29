import pytest

from app.llm.catalog import ProviderCatalog
from app.llm.rate_limit import DailyQuotaExceededError, ProviderRateLimiter, SlidingWindowLimiter
from app.llm.usage import UsageStore
from app.storage.db import Database


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


async def test_sliding_window_waits_for_the_oldest_slot() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(2, 60.0, clock=clock, sleep=clock.sleep)
    assert await limiter.acquire() == 0.0
    clock.now = 10.0
    assert await limiter.acquire() == 0.0
    assert limiter.next_available_in() == pytest.approx(50.0)
    waited = await limiter.acquire()  # must wait until t=60 when the first slot expires
    assert waited == pytest.approx(50.0)
    assert clock.now == pytest.approx(60.0)


def test_limit_must_be_positive() -> None:
    with pytest.raises(ValueError):
        SlidingWindowLimiter(0)


async def test_daily_quota_is_enforced_from_persisted_usage(
    db: Database, catalog: ProviderCatalog
) -> None:
    usage = UsageStore(db)
    limiter = ProviderRateLimiter(catalog, usage)
    rpd = catalog.get("openrouter").limits.rpd
    assert rpd
    await usage.record("openrouter", requests=rpd)
    with pytest.raises(DailyQuotaExceededError):
        await limiter.acquire("openrouter")


async def test_usage_counters_accumulate(db: Database) -> None:
    usage = UsageStore(db)
    await usage.record("groq", input_tokens=10, output_tokens=2)
    await usage.record("groq", input_tokens=5, output_tokens=1, rate_limited=True)
    today = await usage.today("groq")
    assert (today.requests, today.input_tokens, today.output_tokens, today.rate_limited) == (
        2,
        15,
        3,
        1,
    )
    assert (await usage.today("gemini")).requests == 0
