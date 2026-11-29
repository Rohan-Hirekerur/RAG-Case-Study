"""Daily request and token counters per provider (persisted, so quotas survive restarts)."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.storage.db import Database
from app.storage.models import ProviderUsage


def utc_day(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).date().isoformat()


class UsageToday(BaseModel):
    day: str
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    rate_limited: int = 0


class UsageStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def today(self, provider: str) -> UsageToday:
        day = utc_day()
        async with self.db.session() as session:
            row = await session.get(ProviderUsage, (provider, day))
        if row is None:
            return UsageToday(day=day)
        return UsageToday(
            day=day,
            requests=row.requests,
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            rate_limited=row.rate_limited,
        )

    async def record(
        self,
        provider: str,
        *,
        requests: int = 1,
        input_tokens: int = 0,
        output_tokens: int = 0,
        rate_limited: bool = False,
    ) -> None:
        values = {
            "provider": provider,
            "day": utc_day(),
            "requests": requests,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "rate_limited": int(rate_limited),
        }
        statement = sqlite_insert(ProviderUsage).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=["provider", "day"],
            set_={
                "requests": ProviderUsage.requests + statement.excluded.requests,
                "input_tokens": ProviderUsage.input_tokens + statement.excluded.input_tokens,
                "output_tokens": ProviderUsage.output_tokens + statement.excluded.output_tokens,
                "rate_limited": ProviderUsage.rate_limited + statement.excluded.rate_limited,
            },
        )
        async with self.db.session() as session:
            await session.execute(statement)
            await session.commit()
