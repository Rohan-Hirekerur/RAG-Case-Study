"""Shared helpers for enrichers."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from app.core.documents import Chunk

ApplyTo = Literal["embed_text", "both"]

APPLY_TO_FIELD: Any = Field(
    "embed_text",
    description="Add it only to what is embedded, or also to the text the LLM sees",
    json_schema_extra={
        "x-enum-labels": {"embed_text": "Embedded text only", "both": "Embedded and LLM text"}
    },
)


def with_enrichment(
    chunk: Chunk,
    enricher_id: str,
    record: dict[str, Any],
    *,
    prefix: str = "",
    suffix: str = "",
    apply_to: ApplyTo = "embed_text",
    replace_embed_text: str | None = None,
) -> Chunk:
    """A copy of ``chunk`` with text added and what was added recorded in its meta."""
    embed = replace_embed_text if replace_embed_text is not None else chunk.embed_text
    embed = f"{prefix}{embed}{suffix}"
    text = f"{prefix}{chunk.text}{suffix}" if apply_to == "both" else chunk.text
    enrichment = {**chunk.meta.get("enrichment", {}), enricher_id: record}
    return chunk.model_copy(
        update={"text": text, "embed_text": embed, "meta": {**chunk.meta, "enrichment": enrichment}}
    )


def skipped(chunk: Chunk, enricher_id: str, reason: str) -> Chunk:
    enrichment = {**chunk.meta.get("enrichment", {}), enricher_id: {"skipped": reason}}
    return chunk.model_copy(update={"meta": {**chunk.meta, "enrichment": enrichment}})


def document_title(filename: str, first_title: str | None) -> str:
    if first_title:
        return first_title
    stem = filename.rsplit(".", 1)[0]
    return stem.replace("-", " ").replace("_", " ").strip()


ONLY_CHUNKS_FIELD: Any = Field(
    "",
    max_length=200,
    description="Chunk numbers to enrich, e.g. '0,3,5-7' (empty: the first max_chunks)",
)


def select_chunks(count: int, only: str, max_chunks: int) -> list[int]:
    """Indexes of the chunks to enrich: an explicit list, else the first ``max_chunks``."""
    if not only.strip():
        return list(range(min(count, max_chunks)))
    chosen: set[int] = set()
    for part in only.replace(" ", "").split(","):
        if not part:
            continue
        first, _, last = part.partition("-")
        try:
            low, high = int(first), int(last or first)
        except ValueError as exc:
            raise ValueError(f"Can't read chunk numbers from '{part}'") from exc
        chosen.update(range(low, high + 1))
    return sorted(i for i in chosen if 0 <= i < count)[:max_chunks]
