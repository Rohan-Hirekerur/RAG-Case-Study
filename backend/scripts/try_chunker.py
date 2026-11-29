"""Parse a sample, chunk it, and print the chunks and evidence containment (a dev helper).

docker compose exec api python -m scripts.try_chunker chunker.structure finance \
    ['{"max_tokens": 200}'] [--parser parser.pdfplumber] [--enrich enricher.breadcrumb]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from typing import Any

from app.components.base import Chunker, Enricher, ParseContext, Parser
from app.eval.goldsets import load_goldsets
from app.eval.matcher import contains_evidence
from app.registry import registry
from app.settings import get_settings


async def _run(parser: Parser, chunker: Chunker, enrichers: list[Enricher], data: bytes,
               filename: str) -> tuple[Any, list[Any]]:  # fmt: skip
    from asgi_lifespan import LifespanManager

    from app.main import create_app

    async def progress(current: int, total: int, message: str) -> None:
        print(f"[{current}/{total}] {message}")

    app = create_app()
    async with LifespanManager(app):
        context = ParseContext(gateway=app.state.services.gateway, progress=progress)
        doc = await parser.aparse(data, filename, context)
        chunks = await chunker.achunk(doc, context)
        for enricher in enrichers:
            chunks = await enricher.enrich(chunks, doc, context)
        return doc, chunks


def main() -> None:
    cli = argparse.ArgumentParser()
    cli.add_argument("chunker")
    cli.add_argument("sample")
    cli.add_argument("params", nargs="?", default="{}")
    cli.add_argument("--parser", default="parser.pdfplumber")
    cli.add_argument("--enrich", action="append", default=[])
    cli.add_argument("--full", action="store_true", help="print whole chunks")
    args = cli.parse_args()

    settings = get_settings()
    goldset = load_goldsets(settings.samples_dir)[args.sample]
    data = (settings.samples_dir / "documents" / goldset.document).read_bytes()
    registry.discover()
    parser = registry.create(args.parser, {}, settings)
    chunker = registry.create(args.chunker, json.loads(args.params), settings)
    enrichers = [registry.create(e, {}, settings) for e in args.enrich]
    assert isinstance(parser, Parser) and isinstance(chunker, Chunker)
    started = time.perf_counter()
    doc, chunks = asyncio.run(
        _run(parser, chunker, [e for e in enrichers if isinstance(e, Enricher)], data,
             goldset.document)
    )  # fmt: skip
    seconds = time.perf_counter() - started
    for c in chunks:
        body = c.embed_text if args.full else c.embed_text[:140]
        print(f"#{c.index:<3} p{c.pages} {len(c.text):>5}ch {c.section_path[-1:]} {body!r}")
    quotes = sorted({q for item in goldset.items for q in item.evidence})
    print(f"{seconds:.1f}s, {len(chunks)} chunks")
    for q in quotes:
        where = [c.index for c in chunks if contains_evidence(c.text, q)]
        in_doc = contains_evidence(doc.canonical_text, q)
        print("  ", "✓" if where else ("✗" if in_doc else "-"), where, q[:70])
    if chunker.last_trace:
        trace = {k: v for k, v in chunker.last_trace.items() if not isinstance(v, list)}
        print("trace:", trace)


if __name__ == "__main__":
    main()
