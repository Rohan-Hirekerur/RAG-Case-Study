"""Chunking diagnostics: sizes in the embedder's tokens, silent truncation, split tables,
orphan headings and evidence containment.

Every check works from chunk spans and texts, so it applies equally to every chunker:

- **Tokens** are counted on ``embed_text`` (what is vectorised) with the chosen embedding
  model's tokenizer. Text beyond the model's limit is silently dropped, so the check reports
  how much of each over-long chunk is never embedded.
- **Split tables**: a table element that no single chunk span contains. It is a defect when a
  boundary falls inside a row, or when a piece has rows but not the header row; a table split
  between rows with its header repeated on every piece is reported but not flagged.
- **Orphan headings**: a chunk whose text ends with a heading, so the heading is separated
  from the text it introduces (and embedded with the wrong content).
- **Evidence containment**: the share of gold evidence quotes that sit whole inside at least
  one chunk's ``text``. Quotes already lost by the parser are counted separately, so the
  metric isolates what chunking lost.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from app.components.chunkers.common import HEADINGS
from app.core.documents import Chunk, ElementType, ParsedDocument
from app.core.tokenizers import TokenCounter
from app.eval.goldsets import GoldSet
from app.eval.matcher import DEFAULT_THRESHOLD, match_score


class SizeStats(BaseModel):
    min: int = 0
    max: int = 0
    mean: float = 0
    median: float = 0
    p95: float = 0


class Truncation(BaseModel):
    chunk_id: str
    index: int
    tokens: int
    limit: int
    lost_chars: int
    lost_fraction: float
    lost_preview: str = Field(description="The start of the text the embedder never sees")


class TokenDiagnostics(BaseModel):
    tokenizer: str
    label: str
    model: str
    max_tokens: int
    approximate: bool
    note: str = ""
    error: str = ""
    counts: list[int] = Field(description="Tokens in each chunk's embed_text, chunk order")
    text_counts: list[int] = Field(description="Tokens in each chunk's text (LLM side)")
    stats: SizeStats
    truncated: list[Truncation]


class SplitTable(BaseModel):
    element_index: int
    page: int
    preview: str
    chunk_ids: list[str]
    cut_mid_row: bool
    rows_without_header: list[str] = Field(description="Chunks holding rows but not the header")

    @property
    def defective(self) -> bool:
        return self.cut_mid_row or bool(self.rows_without_header)


class OrphanHeading(BaseModel):
    chunk_id: str
    index: int
    heading: str
    page: int


class ContainmentItem(BaseModel):
    item_id: str
    question: str
    item_type: str
    evidence: str
    page: int | None = None
    in_parse: bool
    contained: bool
    chunk_ids: list[str] = Field(description="Chunks whose text contains the quote")
    best_chunk: str | None = None
    best_score: float = 0


class ItemCoverage(BaseModel):
    """Questions with several evidence quotes: are they all in one chunk?"""

    item_id: str
    question: str
    quotes: int
    together: bool
    chunk_id: str | None = None


class Containment(BaseModel):
    goldset_id: str
    found: int
    total: int
    rate: float
    in_parse: int = Field(description="Quotes that survived parsing")
    rate_of_parsed: float = Field(description="Of the quotes that survived parsing")
    items: list[ContainmentItem]
    multi_evidence: list[ItemCoverage] = Field(default_factory=list)


class Flag(BaseModel):
    severity: Literal["error", "warning", "info"]
    kind: Literal["truncation", "split_table", "orphan_heading", "evidence", "tokenizer"]
    message: str
    chunk_ids: list[str] = Field(default_factory=list)


class ChunkMetrics(BaseModel):
    count: int
    chars: SizeStats
    seconds: float = Field(description="Chunking and enrichment time, when first computed")
    coverage: float = Field(description="Share of the document's text inside some chunk span")
    overlap_chars: int = Field(description="Characters covered by more than one chunk span")
    unique_texts: int = Field(description="Distinct chunk texts (small-to-big repeats parents)")
    enriched: dict[str, int] = Field(default_factory=dict, description="Chunks per enricher")
    tokens: TokenDiagnostics
    split_tables: list[SplitTable]
    tables: int
    orphan_headings: list[OrphanHeading]
    containment: Containment | None = None
    flags: list[Flag] = Field(default_factory=list)


def size_stats(values: Sequence[int]) -> SizeStats:
    if not values:
        return SizeStats()
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
    return SizeStats(
        min=ordered[0],
        max=ordered[-1],
        mean=round(statistics.fmean(ordered), 1),
        median=float(statistics.median(ordered)),
        p95=float(p95),
    )


def token_diagnostics(chunks: Sequence[Chunk], counter: TokenCounter) -> TokenDiagnostics:
    spec = counter.spec
    embedded = counter.count_many([c.embed_text for c in chunks])
    texts = counter.count_many([c.text for c in chunks])
    truncated = []
    for chunk, result in zip(chunks, embedded, strict=True):
        if result.cut_at is None:
            continue
        lost = len(chunk.embed_text) - result.cut_at
        truncated.append(
            Truncation(
                chunk_id=chunk.id,
                index=chunk.index,
                tokens=result.tokens,
                limit=spec.max_tokens,
                lost_chars=lost,
                lost_fraction=round(lost / max(1, len(chunk.embed_text)), 3),
                lost_preview=chunk.embed_text[result.cut_at : result.cut_at + 160],
            )
        )
    counts = [r.tokens for r in embedded]
    return TokenDiagnostics(
        tokenizer=spec.id,
        label=spec.label,
        model=spec.model,
        max_tokens=spec.max_tokens,
        approximate=counter.approximate,
        note=spec.note,
        error=counter.error,
        counts=counts,
        text_counts=[r.tokens for r in texts],
        stats=size_stats(counts),
        truncated=truncated,
    )


def split_tables(doc: ParsedDocument, chunks: Sequence[Chunk]) -> tuple[int, list[SplitTable]]:
    text = doc.canonical_text
    tables = [(i, e) for i, e in enumerate(doc.elements) if e.type is ElementType.TABLE]
    result = []
    for index, table in tables:
        if any(c.start <= table.start and c.end >= table.end for c in chunks):
            continue
        pieces = [c for c in chunks if c.start < table.end and c.end > table.start]
        if not pieces:
            continue
        header = table.text.split("\n", 1)[0].strip()
        cut = any(
            _mid_row(text, table.start, table.end, p) for c in pieces for p in (c.start, c.end)
        )
        # What is matched is embed_text: a small-to-big child lacks the header even though its
        # parent (the text) has it.
        headless = [
            c.id
            for c in pieces
            if not c.meta.get("derived") and header and header not in c.embed_text
        ]
        result.append(
            SplitTable(
                element_index=index,
                page=table.page,
                preview=header[:120],
                chunk_ids=[c.id for c in pieces],
                cut_mid_row=cut,
                rows_without_header=headless,
            )
        )
    return len(tables), result


def _mid_row(text: str, start: int, end: int, position: int) -> bool:
    """A chunk boundary strictly inside the table and not at a line break."""
    inside = start < position < end
    return inside and text[position - 1] != "\n" and text[position] != "\n"


def orphan_headings(doc: ParsedDocument, chunks: Sequence[Chunk]) -> list[OrphanHeading]:
    headings = [e for e in doc.elements if e.type in HEADINGS]
    last_content = max((e.start for e in doc.elements if e.type not in HEADINGS), default=-1)
    orphans = []
    for chunk in chunks:
        window = chunk.meta.get("window") or [chunk.start, chunk.end]
        ending = chunk.text.rstrip()
        for heading in headings:
            if heading.start > last_content:  # nothing follows it anywhere: not an orphan
                continue
            if not (window[0] <= heading.start and heading.end <= window[1]):
                continue
            title = heading.text.strip()
            if title and ending.endswith(title):
                orphans.append(
                    OrphanHeading(
                        chunk_id=chunk.id, index=chunk.index, heading=title, page=heading.page
                    )
                )
                break
    return orphans


def containment(
    doc: ParsedDocument,
    chunks: Sequence[Chunk],
    goldset: GoldSet,
    threshold: float = DEFAULT_THRESHOLD,
) -> Containment:
    """Share of distinct gold quotes found whole inside at least one chunk's text."""
    items: list[ContainmentItem] = []
    seen: dict[str, ContainmentItem] = {}
    for item in goldset.items:
        for quote in item.evidence:
            if quote in seen:
                continue
            scores = [match_score(quote, c.text) for c in chunks]
            best = max(range(len(chunks)), key=lambda i: scores[i]) if chunks else None
            entry = ContainmentItem(
                item_id=item.id,
                question=item.question,
                item_type=item.type,
                evidence=quote,
                page=item.page,
                in_parse=match_score(quote, doc.canonical_text) >= threshold,
                contained=any(s >= threshold for s in scores),
                chunk_ids=[c.id for c, s in zip(chunks, scores, strict=True) if s >= threshold],
                best_chunk=chunks[best].id if best is not None else None,
                best_score=round(scores[best], 1) if best is not None else 0,
            )
            seen[quote] = entry
            items.append(entry)
    multi = []
    for item in goldset.items:
        if len(item.evidence) < 2:
            continue
        sets = [set(seen[q].chunk_ids) for q in item.evidence]
        shared = sorted(set.intersection(*sets)) if sets else []
        multi.append(
            ItemCoverage(
                item_id=item.id,
                question=item.question,
                quotes=len(item.evidence),
                together=bool(shared),
                chunk_id=shared[0] if shared else None,
            )
        )
    found = sum(i.contained for i in items)
    parsed = sum(i.in_parse for i in items)
    return Containment(
        goldset_id=goldset.id,
        found=found,
        total=len(items),
        rate=round(found / len(items), 4) if items else 0.0,
        in_parse=parsed,
        rate_of_parsed=(
            round(sum(i.contained and i.in_parse for i in items) / parsed, 4) if parsed else 0.0
        ),
        items=items,
        multi_evidence=multi,
    )


def _coverage(doc: ParsedDocument, chunks: Sequence[Chunk]) -> tuple[float, int]:
    text = doc.canonical_text
    depth = [0] * (len(text) + 1)
    for c in chunks:
        depth[c.start] += 1
        depth[min(c.end, len(text))] -= 1
    covered = overlap = total = 0
    running = 0
    for position, char in enumerate(text):
        running += depth[position]
        if char.isspace():
            continue
        total += 1
        covered += running > 0
        overlap += running > 1
    return (round(covered / total, 4) if total else 0.0), overlap


def _flags(
    tokens: TokenDiagnostics,
    tables: list[SplitTable],
    orphans: list[OrphanHeading],
    contained: Containment | None,
) -> list[Flag]:
    flags: list[Flag] = []
    if tokens.error:
        flags.append(Flag(severity="info", kind="tokenizer", message=tokens.error))
    if tokens.truncated:
        lost_chars = sum(t.lost_chars for t in tokens.truncated)
        flags.append(
            Flag(
                severity="error",
                kind="truncation",
                message=(
                    f"{len(tokens.truncated)} chunk(s) exceed {tokens.model}'s "
                    f"{tokens.max_tokens}-token limit: {lost_chars:,} characters are silently "
                    "never embedded"
                ),
                chunk_ids=[t.chunk_id for t in tokens.truncated],
            )
        )
    for table in tables:
        if table.cut_mid_row:
            message = f"The table on page {table.page} is cut mid-row across chunks"
        elif table.rows_without_header:
            message = (
                f"The table on page {table.page} is split; {len(table.rows_without_header)} "
                "piece(s) have rows without the header row"
            )
        else:
            flags.append(
                Flag(
                    severity="info",
                    kind="split_table",
                    message=(
                        f"The table on page {table.page} is split between rows, with its "
                        "header repeated"
                    ),
                    chunk_ids=table.chunk_ids,
                )
            )
            continue
        flags.append(
            Flag(severity="error", kind="split_table", message=message, chunk_ids=table.chunk_ids)
        )
    if orphans:
        flags.append(
            Flag(
                severity="warning",
                kind="orphan_heading",
                message=(
                    f"{len(orphans)} chunk(s) end with a heading, separated from its text: "
                    + ", ".join(f"“{o.heading}”" for o in orphans[:3])
                    + ("…" if len(orphans) > 3 else "")
                ),
                chunk_ids=[o.chunk_id for o in orphans],
            )
        )
    if contained:
        lost = [i for i in contained.items if i.in_parse and not i.contained]
        if lost:
            flags.append(
                Flag(
                    severity="error",
                    kind="evidence",
                    message=(
                        f"{len(lost)} gold quote(s) survived parsing but no single chunk "
                        "contains them whole"
                    ),
                    chunk_ids=[i.best_chunk for i in lost if i.best_chunk],
                )
            )
        apart = [m for m in contained.multi_evidence if not m.together]
        if apart:
            flags.append(
                Flag(
                    severity="warning",
                    kind="evidence",
                    message=(
                        f"{len(apart)} multi-part question(s) have their evidence in "
                        "different chunks, so one retrieved chunk can't answer them"
                    ),
                )
            )
    return flags


def chunk_metrics(
    doc: ParsedDocument,
    chunks: Sequence[Chunk],
    counter: TokenCounter,
    *,
    goldset: GoldSet | None = None,
    seconds: float = 0.0,
) -> ChunkMetrics:
    tokens = token_diagnostics(chunks, counter)
    table_count, tables = split_tables(doc, chunks)
    orphans = orphan_headings(doc, chunks)
    contained = containment(doc, chunks, goldset) if goldset else None
    coverage, overlap = _coverage(doc, chunks)
    enriched: dict[str, int] = {}
    for chunk in chunks:
        for enricher, record in (chunk.meta.get("enrichment") or {}).items():
            if "skipped" not in record:
                enriched[enricher] = enriched.get(enricher, 0) + 1
    return ChunkMetrics(
        count=len(chunks),
        chars=size_stats([len(c.text) for c in chunks]),
        seconds=round(seconds, 3),
        coverage=coverage,
        overlap_chars=overlap,
        unique_texts=len({c.text for c in chunks}),
        enriched=enriched,
        tokens=tokens,
        split_tables=tables,
        tables=table_count,
        orphan_headings=orphans,
        containment=contained,
        flags=_flags(tokens, tables, orphans, contained),
    )
