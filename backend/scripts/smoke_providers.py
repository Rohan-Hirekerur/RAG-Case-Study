"""Check every configured provider: is it reachable, and are the curated models still offered?

Usage (inside the api container):
    python -m scripts.smoke_providers          # discovery only, no quota used
    python -m scripts.smoke_providers --ping   # also send one tiny prompt per chat provider
"""

from __future__ import annotations

import argparse
import asyncio
import sys

import anyio
import httpx

from app.llm.catalog import ProviderCatalog
from app.llm.rate_limit import ProviderRateLimiter
from app.llm.service import ProviderService, ProviderTestRequest
from app.llm.usage import UsageStore
from app.settings import get_settings
from app.storage.db import Database, run_migrations

STATE_ICONS = {
    "ready": "OK ",
    "not_configured": "-- ",
    "unreachable": "ERR",
    "blocked_by_privacy": "PRV",
}


async def main(ping: bool) -> int:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    await anyio.to_thread.run_sync(run_migrations, settings.sync_database_url)
    db = Database(settings.resolved_database_url)
    catalog = ProviderCatalog.load(settings.provider_catalog_path)
    usage = UsageStore(db)
    problems = 0
    async with httpx.AsyncClient(timeout=settings.provider_timeout_s) as http:
        service = ProviderService(
            settings, catalog, http, usage, ProviderRateLimiter(catalog, usage)
        )
        for status in await service.statuses(refresh=True):
            print(f"[{STATE_ICONS[status.state]}] {status.name} — {status.message or 'ready'}")
            if status.state == "unreachable":
                problems += 1
            missing = [m.id for m in status.models if m.curated and m.available is False]
            if missing and status.egress == "local":
                # Expected until pulled; not a failure.
                print(f"      not installed yet (ollama pull <name>): {', '.join(missing)}")
            elif missing:
                problems += 1
                print(f"      curated models the provider no longer lists: {', '.join(missing)}")
            live = [m.id for m in status.models if m.available and not m.curated]
            if live:
                preview = ", ".join(live[:8]) + (" …" if len(live) > 8 else "")
                print(f"      other live models ({len(live)}): {preview}")
            if ping and status.state == "ready" and "chat" in status.services:
                result = await service.test(status.id, ProviderTestRequest())
                verdict = (
                    f"{result.latency_ms} ms → {result.reply!r}" if result.ok else result.error
                )
                print(f"      ping {result.model}: {verdict}")
                problems += 0 if result.ok else 1
    await db.dispose()
    return 1 if problems else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--ping", action="store_true", help="send one tiny prompt per chat provider"
    )
    sys.exit(asyncio.run(main(parser.parse_args().ping)))
