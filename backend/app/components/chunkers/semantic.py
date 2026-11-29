"""Semantic chunking: cut where the meaning shifts, measured by embedding distance.

Our own implementation of the method popularised by Greg Kamradt and LangChain's
``SemanticChunker``, written out so every intermediate value can be shown:

1. split the text into sentences;
2. embed each sentence together with ``buffer_size`` neighbours on each side (a single
   sentence is too short to embed reliably);
3. compute the cosine distance between each consecutive pair: the *distance curve*;
4. pick a threshold from the curve's own statistics (percentile, standard deviation,
   interquartile range, or the percentile of its gradient) and cut at every gap above it;
5. enforce size bounds: split segments that are too long at their largest internal gap and
   merge ones that are too short into the neighbour they are closest to.

The curve, threshold and breakpoints are returned in ``last_trace`` for the UI.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Chunker
from app.components.chunkers.common import Span, make_chunk, sentence_spans
from app.core.documents import Chunk, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

ThresholdType = Literal["percentile", "std_dev", "iqr", "gradient"]

#: The usual default amount for each method (LangChain uses the same values).
DEFAULT_AMOUNTS: dict[str, float] = {
    "percentile": 95.0,
    "std_dev": 3.0,
    "iqr": 1.5,
    "gradient": 95.0,
}


class SemanticParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: Literal["BAAI/bge-small-en-v1.5"] = Field(
        "BAAI/bge-small-en-v1.5", description="Local embedding model used to compare sentences"
    )
    buffer_size: int = Field(
        1, ge=0, le=3, description="Neighbouring sentences on each side embedded with a sentence"
    )
    threshold_type: ThresholdType = Field(
        "percentile",
        description="How the cut-off is derived from the distance curve",
        json_schema_extra={
            "x-enum-labels": {
                "percentile": "Percentile of distances",
                "std_dev": "Mean + k standard deviations",
                "iqr": "Mean + k × interquartile range",  # noqa: RUF001
                "gradient": "Percentile of the curve's gradient",
            }
        },
    )
    threshold_amount: float = Field(
        0,
        ge=0,
        le=100,
        description="Percentile or k. 0 uses the method's default (95th, 3σ, 1.5 × IQR, 95th)",  # noqa: RUF001
    )
    min_chunk_chars: int = Field(
        150, ge=0, le=2000, description="Merge segments shorter than this into a neighbour"
    )
    max_chunk_chars: int = Field(
        1500, ge=200, le=8000, description="Split segments longer than this at their widest gap"
    )


def threshold_for(distances: np.ndarray, method: str, amount: float) -> tuple[float, np.ndarray]:
    """The cut-off and the values it is compared with (the curve, or its gradient)."""
    amount = amount or DEFAULT_AMOUNTS[method]
    if method == "gradient":
        values = np.gradient(distances) if len(distances) > 1 else distances
        return float(np.percentile(values, amount)), values
    if method == "std_dev":
        return float(np.mean(distances) + amount * np.std(distances)), distances
    if method == "iqr":
        q1, q3 = np.percentile(distances, [25, 75])
        return float(np.mean(distances) + amount * (q3 - q1)), distances
    return float(np.percentile(distances, amount)), distances


def segment(
    units: list[Span],
    distances: np.ndarray,
    breaks: set[int],
    min_chars: int,
    max_chars: int,
) -> tuple[list[list[int]], list[int], list[int]]:
    """Turn breakpoints into unit groups, enforcing size bounds.

    Gap ``i`` lies between unit ``i`` and ``i + 1``. Returns the groups plus the gaps added to
    split long segments and the gaps removed to merge short ones.
    """
    cuts = set(breaks)
    forced: list[int] = []

    def size(first: int, last: int) -> int:
        return units[last][1] - units[first][0]

    def bounds() -> list[tuple[int, int]]:
        edges = [-1, *sorted(cuts), len(units) - 1]
        return [(edges[i] + 1, edges[i + 1]) for i in range(len(edges) - 1)]

    changed = True
    while changed:  # split long segments at their widest internal gap
        changed = False
        for first, last in bounds():
            if last > first and size(first, last) > max_chars:
                gap = max(range(first, last), key=lambda g: distances[g])
                cuts.add(gap)
                forced.append(gap)
                changed = True
                break
    merged: list[int] = []
    changed = True
    while changed:  # merge short segments across the smaller neighbouring gap
        changed = False
        spans = bounds()
        if len(spans) < 2:
            break
        for n, (first, last) in enumerate(spans):
            if size(first, last) >= min_chars:
                continue
            left = first - 1 if n > 0 else None
            right = last if n < len(spans) - 1 else None
            options = [g for g in (left, right) if g is not None]
            gap = min(options, key=lambda g: distances[g])
            cuts.discard(gap)
            merged.append(gap)
            changed = True
            break
    return [list(range(a, b + 1)) for a, b in bounds()], sorted(forced), sorted(merged)


@register_component
class SemanticChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.semantic",
        stage=Stage.CHUNKER,
        name="Semantic (embedding distance)",
        summary=(
            "Embeds each sentence with its neighbours and cuts wherever the distance between "
            "consecutive sentences jumps above a threshold taken from the document's own curve."
        ),
        pros=[
            "Chunks follow topic shifts rather than a fixed length",
            "Works on text without headings or reliable structure",
            "The distance curve makes the decision visible and tunable",
        ],
        cons=[
            "Embeds every sentence: much slower than rule-based chunkers",
            "Thresholds are relative, so every document gets some cuts, even a uniform one",
            "Tables and lists look like topic shifts row by row; sizes are unpredictable",
            "Published benchmarks show little or no gain over good recursive splitting",
        ],
        best_for=["Long unstructured narratives", "Transcripts and mixed-topic notes"],
        latency=LatencyClass.MODERATE,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Own code (MIT)",
        phase=3,
        requires={"python_packages": ["fastembed"]},
    )
    Params = SemanticParams

    #: Tests replace this to avoid loading a model: texts → (n, dims) array.
    embed_fn: Callable[[list[str]], np.ndarray] | None = None

    def _embed(self, model: str, texts: list[str]) -> np.ndarray:
        if self.embed_fn is not None:
            vectors = self.embed_fn(texts)
        else:
            from app.components.embedders.fastembed_local import _load

            cache_dir = str(self.settings.model_cache_dir / "fastembed")
            vectors = np.asarray(list(_load(model, cache_dir).embed(texts)), dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return np.asarray(vectors / np.where(norms == 0, 1, norms), dtype=np.float32)

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        params = SemanticParams.model_validate(self.params.model_dump())
        text = document.canonical_text
        units = sentence_spans(text)
        if len(units) < 2:
            self.last_trace = None
            return [make_chunk(document, 0, *u) for u in units]
        b = params.buffer_size
        windows = [
            " ".join(text[s:e] for s, e in units[max(0, i - b) : i + b + 1])
            for i in range(len(units))
        ]
        vectors = self._embed(params.model, windows)
        distances = 1.0 - np.sum(vectors[:-1] * vectors[1:], axis=1)
        amount = params.threshold_amount or DEFAULT_AMOUNTS[params.threshold_type]
        threshold, compared = threshold_for(distances, params.threshold_type, amount)
        breaks = {int(i) for i in np.nonzero(compared > threshold)[0]}
        groups, forced, merged = segment(
            units, distances, breaks, params.min_chunk_chars, params.max_chunk_chars
        )
        self.last_trace = {
            "kind": "semantic",
            "method": params.threshold_type,
            "amount": amount,
            "threshold": round(threshold, 5),
            "compared": "gradient" if params.threshold_type == "gradient" else "distance",
            "distances": [round(float(d), 5) for d in distances],
            "gradient": (
                [round(float(g), 5) for g in compared]
                if params.threshold_type == "gradient"
                else []
            ),
            "sentences": [[s, e] for s, e in units],
            "breakpoints": sorted(breaks),
            "forced": forced,
            "merged": merged,
        }
        chunks: list[Chunk] = []
        for group in groups:
            start, end = units[group[0]][0], units[group[-1]][1]
            after = group[-1] if group[-1] < len(distances) else None
            chunks.append(
                make_chunk(
                    document,
                    len(chunks),
                    start,
                    end,
                    meta={
                        "sentences": len(group),
                        "distance_after": (
                            round(float(distances[after]), 4) if after is not None else None
                        ),
                    },
                )
            )
        return chunks
