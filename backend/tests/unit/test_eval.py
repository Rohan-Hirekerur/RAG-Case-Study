"""Evidence matcher and metrics, checked against hand-computed values."""

from __future__ import annotations

import pytest

from app.eval.funnel import evaluate_item
from app.eval.goldsets import GoldItem
from app.eval.matcher import contains_evidence, fact_in_text, is_relevant, match_score, normalize
from app.eval.metrics import hit_at_k, key_fact_recall, mean, reciprocal_rank


def test_normalize_drops_punctuation_but_keeps_numbers() -> None:
    assert normalize("Cloud Services | $412.6 | 371.9¹ | 18.4%.") == (
        "cloud services 412.6 371.9 18.4%"
    )
    assert normalize("Okonkwo-Lind, CEO.") == "okonkwo lind ceo"


def test_row_matches_when_kept_together_but_not_when_scrambled() -> None:
    evidence = "Cloud Services 412.6 371.9 18.4% 15.1%"
    markdown = "| Cloud Services | 412.6 | 371.9¹ | 18.4% | 15.1% |"
    column_major = (
        "Segment\nIndustrial Automation\nCloud Services\nEnergy Systems\nRevenue ($M)\nFY2025\n"
        "498.3\n412.6\n236.9\nFY2024\n471.0\n371.9\n214.5\nOperating margin\n15.2%\n18.4%\n9.7%"
    )
    assert match_score(evidence, markdown) == 100.0
    assert contains_evidence(markdown, evidence)
    assert not contains_evidence(column_major, evidence)
    assert is_relevant(markdown, ["nope nothing", evidence])
    assert not is_relevant("", [evidence])


def test_fuzzy_match_tolerates_small_differences() -> None:
    text = "Maximum inlet water pressure is 8.6 bar (125psi). Fit a regulator."
    assert contains_evidence(text, "Maximum inlet water pressure is 8.6 bar (125 psi)")


def test_fact_in_text_needs_whole_tokens() -> None:
    assert fact_in_text("18.4%", "The margin was 18.4% in FY2025.")
    assert not fact_in_text("18.4%", "The margin was 118.4% in FY2025.")
    assert not fact_in_text("18.4", "It was 18.45.")
    assert fact_in_text("XF-RO-75", "Order part xf ro 75 now")
    assert not fact_in_text("", "anything")


def test_hit_at_k_and_reciprocal_rank_by_hand() -> None:
    ranks = [False, False, True, False, True]
    assert hit_at_k(ranks, 2) == 0.0
    assert hit_at_k(ranks, 3) == 1.0
    assert reciprocal_rank(ranks) == pytest.approx(1 / 3)
    assert reciprocal_rank([False] * 4) == 0.0
    # MRR over three queries with first hits at ranks 1, 3 and none: (1 + 1/3 + 0) / 3
    mrr = mean([reciprocal_rank([True]), reciprocal_rank(ranks), reciprocal_rank([False])])
    assert mrr == pytest.approx(4 / 9)
    assert mean([]) == 0.0


def test_key_fact_recall() -> None:
    assert key_fact_recall("It was 18.4% for Cloud Services.", ["18.4%", "Cloud Services"]) == 1.0
    assert key_fact_recall("It was 14.2%.", ["18.4%", "14.2%"]) == 0.5
    assert key_fact_recall("anything", []) == 0.0


def _item(**overrides: object) -> GoldItem:
    data: dict[str, object] = {
        "id": "x",
        "question": "q",
        "type": "table",
        "reference_answer": "18.4%",
        "evidence": ["Cloud Services 412.6 18.4%", "restated to exclude Edge Hosting"],
        "key_facts": ["18.4%"],
    }
    return GoldItem.model_validate({**data, **overrides})


def test_funnel_finds_where_evidence_was_lost() -> None:
    row = "Cloud Services 412.6 18.4%"
    note = "FY2024 was restated to exclude Edge Hosting revenue."
    result = evaluate_item(
        _item(),
        canonical_text=f"{row}\n{note}",
        chunk_texts=[row, note],
        retrieved_texts=["unrelated", row],
        context_texts=["unrelated", row],
        cited_texts=["unrelated"],
        answer="The margin was 14.2% [1].",
    )
    assert result.relevant == [False, True]
    assert (result.hit_at_k, result.mrr, result.evidence_recall) == (1.0, 0.5, 0.5)
    assert [(s.stage, s.found, s.total) for s in result.funnel] == [
        ("load-parse", 2, 2),
        ("chunk", 2, 2),
        ("retrieve", 1, 2),
        ("context", 1, 2),
        ("cite", 0, 2),
        ("generate", 0, 1),
    ]
    assert result.lost_at == "retrieve"
    assert result.key_fact_recall == 0.0


def test_unanswerable_items_have_no_retrieval_metrics() -> None:
    item = _item(type="unanswerable", evidence=[], key_facts=[])
    result = evaluate_item(
        item, canonical_text="t", chunk_texts=["t"], retrieved_texts=["t"], abstained=True
    )
    assert result.hit_at_k is None and result.mrr is None and result.funnel == []
    assert result.expected_abstain and result.abstained
