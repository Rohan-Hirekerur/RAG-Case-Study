"""Retrieval and answer metrics. Each takes plain lists so it can be checked by hand."""

from __future__ import annotations

from collections.abc import Sequence

from app.eval.matcher import fact_in_text


def hit_at_k(relevant: Sequence[bool], k: int) -> float:
    """1.0 if any of the first k results is relevant, else 0.0."""
    return 1.0 if any(relevant[:k]) else 0.0


def reciprocal_rank(relevant: Sequence[bool]) -> float:
    """1 / rank of the first relevant result (ranks start at 1); 0.0 if none is relevant."""
    for index, flag in enumerate(relevant):
        if flag:
            return 1.0 / (index + 1)
    return 0.0


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def key_fact_recall(answer: str, key_facts: Sequence[str]) -> float:
    """Share of key facts that appear in the answer (a cheap, judge-free correctness check)."""
    if not key_facts:
        return 0.0
    return sum(1 for fact in key_facts if fact_in_text(fact, answer)) / len(key_facts)
