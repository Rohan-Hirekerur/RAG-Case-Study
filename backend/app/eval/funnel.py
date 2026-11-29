"""Score one query against a gold item and trace where its evidence survived or was lost."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field

from app.eval.goldsets import GoldItem
from app.eval.matcher import DEFAULT_THRESHOLD, contains_evidence, fact_in_text
from app.eval.metrics import hit_at_k, key_fact_recall, reciprocal_rank


class FunnelStage(BaseModel):
    stage: str = Field(description="Lab stage slug")
    label: str
    found: int
    total: int
    detail: list[bool] = Field(default_factory=list, description="Per evidence quote or fact")


class ItemEvaluation(BaseModel):
    item_id: str
    type: str
    k: int
    relevant: list[bool] = Field(description="Relevance of each retrieved result, by rank")
    hit_at_k: float | None = None
    mrr: float | None = None
    evidence_recall: float | None = Field(
        None, description="Share of evidence quotes found somewhere in the top k"
    )
    key_fact_recall: float | None = None
    expected_abstain: bool = False
    abstained: bool = False
    funnel: list[FunnelStage] = Field(default_factory=list)
    lost_at: str | None = Field(None, description="First stage where some evidence was missing")


def _stage(
    stage: str, label: str, evidence: Sequence[str], texts: Sequence[str], threshold: float
) -> FunnelStage:
    detail = [any(contains_evidence(t, quote, threshold) for t in texts) for quote in evidence]
    return FunnelStage(
        stage=stage, label=label, found=sum(detail), total=len(detail), detail=detail
    )


def evaluate_item(
    item: GoldItem,
    *,
    canonical_text: str | None,
    chunk_texts: Sequence[str] | None,
    retrieved_texts: Sequence[str],
    context_texts: Sequence[str] | None = None,
    cited_texts: Sequence[str] | None = None,
    answer: str | None = None,
    abstained: bool = False,
    threshold: float = DEFAULT_THRESHOLD,
) -> ItemEvaluation:
    relevant = [
        any(contains_evidence(text, quote, threshold) for quote in item.evidence)
        for text in retrieved_texts
    ]
    result = ItemEvaluation(
        item_id=item.id,
        type=item.type,
        k=len(retrieved_texts),
        relevant=relevant,
        expected_abstain=item.type == "unanswerable",
        abstained=abstained,
    )
    if item.has_evidence:
        result.hit_at_k = hit_at_k(relevant, len(relevant))
        result.mrr = reciprocal_rank(relevant)
        funnel: list[FunnelStage] = []
        if canonical_text is not None:
            funnel.append(
                _stage("load-parse", "In parsed text", item.evidence, [canonical_text], threshold)
            )
        if chunk_texts is not None:
            funnel.append(
                _stage("chunk", "Inside one chunk", item.evidence, chunk_texts, threshold)
            )
        retrieved = _stage(
            "retrieve", "Retrieved (top k)", item.evidence, retrieved_texts, threshold
        )
        funnel.append(retrieved)
        result.evidence_recall = retrieved.found / retrieved.total
        if context_texts is not None:
            funnel.append(
                _stage("context", "In the prompt", item.evidence, context_texts, threshold)
            )
        if cited_texts is not None:
            funnel.append(
                _stage("cite", "Cited by the answer", item.evidence, cited_texts, threshold)
            )
        result.funnel = funnel
        result.lost_at = next((s.stage for s in funnel if s.found < s.total), None)
    if answer is not None and item.key_facts:
        result.key_fact_recall = key_fact_recall(answer, item.key_facts)
        result.funnel.append(
            FunnelStage(
                stage="generate",
                label="Key facts in the answer",
                found=sum(fact_in_text(f, answer) for f in item.key_facts),
                total=len(item.key_facts),
                detail=[fact_in_text(f, answer) for f in item.key_facts],
            )
        )
    return result
