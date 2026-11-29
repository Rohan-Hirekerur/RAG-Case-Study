"""Load & Parse metrics: speed, what was found, and how many gold facts survived parsing."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from pydantic import BaseModel, Field

from app.core.documents import ElementType, ParsedDocument, approx_tokens
from app.eval.goldsets import GoldSet
from app.eval.hidden_text import HiddenTextFlag
from app.eval.matcher import DEFAULT_THRESHOLD, match_score, normalize


class EvidenceSurvival(BaseModel):
    item_id: str
    question: str
    item_type: str
    evidence: str
    page: int | None = None
    found: bool
    score: float


class FactSurvival(BaseModel):
    goldset_id: str
    found: int
    total: int
    rate: float
    items: list[EvidenceSurvival]


class HiddenTextResult(BaseModel):
    flag: HiddenTextFlag
    in_output: bool = Field(description="The parser passed this hidden text on to later stages")


class ParseMetrics(BaseModel):
    pages: int
    seconds: float = Field(description="Total time to parse and transform, when first computed")
    seconds_per_page: float
    characters: int
    tokens: int
    element_counts: dict[str, int]
    source_counts: dict[str, int]
    tables: int
    tables_with_grid: int
    figures: int
    pages_without_text_layer: list[int]
    empty_pages: list[int]
    fact_survival: FactSurvival | None = None
    hidden_text: list[HiddenTextResult] = Field(default_factory=list)


def fact_survival(
    doc: ParsedDocument, goldset: GoldSet, threshold: float = DEFAULT_THRESHOLD
) -> FactSurvival:
    """Share of gold evidence quotes that can still be found in the parsed text.

    Each distinct quote counts once, even when several questions rely on it.
    """
    items: list[EvidenceSurvival] = []
    seen: set[str] = set()
    for item in goldset.items:
        for quote in item.evidence:
            if quote in seen:
                continue
            seen.add(quote)
            score = match_score(quote, doc.canonical_text)
            items.append(
                EvidenceSurvival(
                    item_id=item.id,
                    question=item.question,
                    item_type=item.type,
                    evidence=quote,
                    page=item.page,
                    found=score >= threshold,
                    score=round(score, 1),
                )
            )
    found = sum(i.found for i in items)
    return FactSurvival(
        goldset_id=goldset.id,
        found=found,
        total=len(items),
        rate=round(found / len(items), 4) if items else 0.0,
        items=items,
    )


def hidden_text_results(
    doc: ParsedDocument, flags: Sequence[HiddenTextFlag]
) -> list[HiddenTextResult]:
    text = normalize(doc.canonical_text)
    results = []
    for flag in flags:
        needle = normalize(flag.text)[:80]
        results.append(HiddenTextResult(flag=flag, in_output=bool(needle) and needle in text))
    return results


def parse_metrics(
    doc: ParsedDocument,
    *,
    goldset: GoldSet | None = None,
    hidden: Sequence[HiddenTextFlag] = (),
) -> ParseMetrics:
    steps = doc.meta.get("steps") or []
    seconds = (
        sum(float(s.get("s", 0)) for s in steps) if steps else float(doc.meta.get("duration_s", 0))
    )
    pages = len(doc.pages)
    types = Counter(e.type.value for e in doc.elements)
    tables = [e for e in doc.elements if e.type is ElementType.TABLE]
    return ParseMetrics(
        pages=pages,
        seconds=round(seconds, 3),
        seconds_per_page=round(seconds / pages, 3) if pages else 0.0,
        characters=len(doc.canonical_text),
        tokens=approx_tokens(doc.canonical_text),
        element_counts=dict(sorted(types.items())),
        source_counts=dict(Counter(e.source.value for e in doc.elements)),
        tables=len(tables),
        tables_with_grid=sum(1 for t in tables if t.table is not None),
        figures=types.get(ElementType.FIGURE.value, 0),
        pages_without_text_layer=[p.number for p in doc.pages if not p.has_text_layer],
        empty_pages=[p.number for p in doc.pages if p.char_count == 0],
        fact_survival=fact_survival(doc, goldset) if goldset else None,
        hidden_text=hidden_text_results(doc, hidden),
    )
