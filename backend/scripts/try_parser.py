"""Run one parser on a sample and print its elements and fact survival (a dev helper).

docker compose exec api python -m scripts.try_parser parser.pdfplumber finance [json params]
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

from app.eval.goldsets import load_goldsets
from app.eval.matcher import contains_evidence
from app.registry import registry
from app.settings import get_settings


async def _parse(parser: Any, data: bytes, filename: str) -> Any:
    """Run the parser inside the app's lifespan so it gets the real LLM gateway."""
    from asgi_lifespan import LifespanManager

    from app.components.base import ParseContext
    from app.main import create_app

    async def progress(current: int, total: int, message: str) -> None:
        print(f"[{current}/{total}] {message}")

    app = create_app()
    async with LifespanManager(app):
        gateway = app.state.services.gateway
        return await parser.aparse(data, filename, ParseContext(gateway=gateway, progress=progress))


def main() -> None:
    parser_id, sample = sys.argv[1], sys.argv[2]
    params = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
    settings = get_settings()
    goldset = load_goldsets(settings.samples_dir)[sample]
    data = (settings.samples_dir / "documents" / goldset.document).read_bytes()
    registry.discover()
    parser = registry.create(parser_id, params, settings)
    started = time.perf_counter()
    doc = asyncio.run(_parse(parser, data, goldset.document))
    seconds = time.perf_counter() - started
    for el in doc.elements:
        flag = f" {el.source}" if el.source != "text_layer" else ""
        print(f"p{el.page} {el.type:<14}{flag} {el.text[:110]!r}")
    print("warnings:", doc.warnings)
    quotes = [q for item in goldset.items for q in item.evidence]
    found = [q for q in quotes if contains_evidence(doc.canonical_text, q)]
    print(f"{seconds:.1f}s, {len(doc.pages)} pages, survival {len(found)}/{len(quotes)}")
    for q in quotes:
        print("  ", "✓" if q in found else "✗", q[:80])
    Path("/tmp/last_parse.txt").write_text(doc.canonical_text)


if __name__ == "__main__":
    main()
