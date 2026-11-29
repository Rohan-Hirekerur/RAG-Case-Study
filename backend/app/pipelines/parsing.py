"""Parse a document and apply transforms, caching every step by content key.

Used by the ingestion graph and by the Load & Parse lab, so a lab run warms the cache for ingest
and the other way round.
"""

from __future__ import annotations

import time
from pathlib import PurePath

from pydantic import BaseModel

from app.components.base import ParseContext, Parser, Transform
from app.core.config import InvalidConfigError, Slot
from app.core.documents import ParsedDocument
from app.core.events import EventType
from app.pipelines.bridge import emit
from app.pipelines.deps import PipelineDeps, parse_keys


class UnsupportedFormatError(InvalidConfigError):
    pass


class ParseOutcome(BaseModel):
    document: ParsedDocument
    key: str = ""
    cached: bool = False
    steps: list[dict[str, object]] = []


def check_format(parser: Parser, filename: str, data: bytes) -> None:
    fmt = "pdf" if data.startswith(b"%PDF") else PurePath(filename).suffix.lower().lstrip(".")
    fmt = "html" if fmt == "htm" else fmt
    if fmt not in parser.formats:
        raise UnsupportedFormatError(
            f"{parser.meta.name} cannot read .{fmt} files; it reads "
            + ", ".join(f".{f}" for f in sorted(parser.formats))
        )


def stage_context(deps: PipelineDeps, stage_slug: str) -> ParseContext:
    """Gateway access plus progress events on ``stage_slug``, for parsers, chunkers, enrichers."""

    async def progress(current: int, total: int, message: str) -> None:
        emit(
            EventType.STAGE_PROGRESS,
            stage_slug,
            {"current": current, "total": total, "message": message},
        )

    return ParseContext(gateway=deps.gateway, progress=progress)


async def parse_document(
    deps: PipelineDeps,
    *,
    document_id: str,
    filename: str,
    sha256: str,
    parser_slot: Slot,
    transforms: list[Slot],
    stage_slug: str = "load-parse",
) -> ParseOutcome:
    """The final document (after all transforms), with per-step timing and cache flags.

    ``duration_s`` in each document's meta is the time it took when it was first computed, so
    seconds per page stays meaningful when a result comes from the cache.
    """
    keys = parse_keys(deps, sha256, parser_slot, transforms)
    slots = [parser_slot, *transforms]
    data: bytes | None = None
    document: ParsedDocument | None = None
    steps: list[dict[str, object]] = []
    for index, (slot, key) in enumerate(zip(slots, keys, strict=True)):
        if await deps.artifacts.exists(key):
            document = ParsedDocument.model_validate(await deps.artifacts.get_json(key))
            steps.append({"component": slot.id, "key": key, "cached": True})
            continue
        if data is None:
            data = await deps.documents.read_bytes(document_id)
        started = time.perf_counter()
        context = stage_context(deps, stage_slug)
        if index == 0:
            parser = deps.create(slot, Parser)
            check_format(parser, filename, data)
            document = await parser.aparse(data, filename, context)
        else:
            assert document is not None
            transform = deps.create(slot, Transform)
            document = await transform.atransform(document, data, context)
        wall = round(time.perf_counter() - started, 3)
        seconds = float(document.meta.pop("compute_s", wall))
        document.meta["duration_s"] = seconds
        document.meta["steps"] = [*document.meta.get("steps", []), {"id": slot.id, "s": seconds}]
        await deps.artifacts.put_json(
            key=key,
            kind="parsed",
            payload=document,
            component_id=slot.id,
            upstream_key=keys[index - 1] if index else sha256,
            params=slot.params,
            meta={"pages": len(document.pages), "chars": len(document.canonical_text)},
        )
        steps.append({"component": slot.id, "key": key, "cached": False, "seconds": seconds})
    assert document is not None
    return ParseOutcome(
        document=document,
        key=keys[-1],
        cached=all(bool(s["cached"]) for s in steps),
        steps=steps,
    )
