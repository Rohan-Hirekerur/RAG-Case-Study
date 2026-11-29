"""Chunkers, enrichers and tokenizers: invariants on small built documents, no network."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from app.components.base import ParseContext
from app.components.chunkers.common import pack, sentence_spans
from app.components.chunkers.fixed import FixedChunker
from app.components.chunkers.proposition import PropositionChunker
from app.components.chunkers.semantic import SemanticChunker, segment, threshold_for
from app.components.chunkers.sentence import SentenceChunker
from app.components.chunkers.small_to_big import ParentChildChunker, SentenceWindowChunker
from app.components.chunkers.structure import StructureChunker
from app.components.enrichers.breadcrumb import BreadcrumbEnricher
from app.components.enrichers.common import select_chunks
from app.components.enrichers.contextual import ContextualEnricher
from app.components.enrichers.questions import QuestionsEnricher
from app.core.builder import DocumentBuilder
from app.core.documents import Chunk, ElementType, ParsedDocument
from app.core.tables import TableData
from app.core.tokenizers import TOKENIZERS, get_counter, length_function
from app.eval.matcher import contains_evidence
from app.llm.gateway import ChatOutcome, ResolvedModel
from app.settings import Settings

TABLE = (
    "| Segment | Revenue | Margin |\n| --- | --- | --- |\n"
    "| Industrial Automation | 498.3 | 15.2% |\n| Cloud Services | 412.6 | 18.4% |\n"
    "| Energy Systems | 236.9 | 9.7% |\n| Consumer Devices | 136.8 | 6.1% |"
)


def report() -> ParsedDocument:
    b = DocumentBuilder("parser.test", "acme-annual-report.pdf")
    b.page(1)
    b.add(ElementType.HEADER, "Acme plc - Annual Report")
    b.add(ElementType.TITLE, "Acme plc")
    b.add(ElementType.SECTION_HEADER, "Highlights", level=1)
    b.add(ElementType.PARAGRAPH, "Revenue was $1,284.6 million, up 9.2%. Margin improved to 14.2%.")
    b.add(ElementType.PARAGRAPH, "We employ 6,420 people in 14 countries.")
    b.page(2)
    b.add(ElementType.SECTION_HEADER, "Segment performance", level=1)
    b.add(ElementType.PARAGRAPH, "The table shows revenue and margin by segment.")
    b.add(
        ElementType.TABLE,
        TABLE,
        table=TableData(rows=[r.strip("|").split("|") for r in TABLE.split("\n")], header_rows=1),
    )
    b.add(ElementType.FOOTER, "Page 2")
    return b.build()


def chunker(cls: Any, settings: Settings, **params: Any) -> Any:
    return cls(cls.parse_params(params), settings)


def assert_spans_valid(doc: ParsedDocument, chunks: list[Chunk]) -> None:
    for i, c in enumerate(chunks):
        assert c.index == i and c.id == f"chunk-{i:05d}"
        assert 0 <= c.start < c.end <= len(doc.canonical_text)
        assert c.pages and c.text.strip() and c.embed_text.strip()


# --- sentence splitting and packing -------------------------------------------------------


def test_sentence_spans_respect_abbreviations_decimals_and_rows() -> None:
    text = (
        "Revenue rose 18.4% in FY2025. Costs, e.g. freight, fell. Mr. Smith left.\n\n"
        "Heading without stop\n\n| a | b |\n| 1 | 2 |\n\n- first item\n- second item"
    )
    units = [text[s:e] for s, e in sentence_spans(text)]
    assert units == [
        "Revenue rose 18.4% in FY2025.",
        "Costs, e.g. freight, fell.",
        "Mr. Smith left.",
        "Heading without stop",
        "| a | b |",
        "| 1 | 2 |",
        "- first item",
        "- second item",
    ]


def test_pack_groups_within_size_with_overlap_and_oversize_units() -> None:
    units = [(0, 10), (10, 20), (20, 50), (50, 55), (55, 60)]
    groups = pack(units, 20, lambda s: s[1] - s[0], overlap_units=1)
    # [0,1] fills 20; the next group repeats unit 1 but 30 won't fit beside it; 30 is oversize.
    assert groups == [[0, 1], [1], [2], [3, 4]]
    assert pack(units, 100, lambda s: s[1] - s[0]) == [[0, 1, 2, 3, 4]]


# --- fixed, sentence ----------------------------------------------------------------------


def test_fixed_character_windows_are_exact_and_overlap(settings: Settings) -> None:
    doc = report()
    chunks = chunker(FixedChunker, settings, size=60, overlap=20).chunk(doc)
    assert_spans_valid(doc, chunks)
    assert all(len(c.text) <= 60 and c.text == doc.canonical_text[c.start : c.end] for c in chunks)
    assert chunks[1].start < chunks[0].end  # overlapping windows
    assert chunks[-1].end == len(doc.canonical_text.rstrip())


def test_fixed_token_windows_use_the_tokenizer(settings: Settings) -> None:
    doc = report()
    chunks = chunker(FixedChunker, settings, unit="tokens", size=20, tokenizer="gemini").chunk(doc)
    assert_spans_valid(doc, chunks)
    assert all(len(c.text) <= 80 for c in chunks)  # approx tokenizer: 4 characters per token


def test_fixed_rejects_overlap_not_smaller_than_size() -> None:
    with pytest.raises(ValueError):
        FixedChunker.parse_params({"size": 100, "overlap": 100})


def test_sentence_chunks_end_on_sentence_boundaries(settings: Settings) -> None:
    doc = report()
    chunks = chunker(SentenceChunker, settings, max_chars=120, overlap_sentences=1).chunk(doc)
    assert_spans_valid(doc, chunks)
    ends = {e for _, e in sentence_spans(doc.canonical_text)}
    assert all(c.end in ends for c in chunks)
    assert chunks[1].start < chunks[0].end  # one sentence of overlap


# --- structure-aware ----------------------------------------------------------------------


def test_structure_keeps_tables_whole_and_headings_with_their_text(settings: Settings) -> None:
    doc = report()
    chunks = chunker(StructureChunker, settings, tokenizer="gemini", max_tokens=400).chunk(doc)
    assert_spans_valid(doc, chunks)
    table_chunks = [c for c in chunks if "Cloud Services | 412.6" in c.text]
    assert len(table_chunks) == 1 and TABLE in table_chunks[0].text
    assert table_chunks[0].text.startswith("Segment performance")
    assert all("Page 2" not in c.text and "Annual Report" not in c.text for c in chunks)
    assert chunks[0].section_path == ["Highlights"]  # a level-1 header replaces the title


def test_structure_hierarchical_makes_one_chunk_per_element(settings: Settings) -> None:
    doc = report()
    chunks = chunker(StructureChunker, settings, mode="hierarchical", tokenizer="gemini").chunk(doc)
    assert len(chunks) == 4  # two paragraphs, one paragraph, one table
    assert chunks[0].text.startswith("Acme plc\n\nHighlights\n\nRevenue")


def test_structure_splits_oversize_tables_between_rows_repeating_header(
    settings: Settings,
) -> None:
    doc = report()
    chunks = chunker(StructureChunker, settings, tokenizer="gemini", max_tokens=40).chunk(doc)
    parts = [c for c in chunks if "|" in c.text]
    assert len(parts) >= 2
    for part in parts:
        assert "| Segment | Revenue | Margin |" in part.text
        rows = [line for line in part.text.split("\n") if line.startswith("|")]
        assert all(row.count("|") == 4 for row in rows)  # no row is cut
    assert parts[1].meta["header_repeated"] is True


# --- semantic -----------------------------------------------------------------------------


def test_threshold_methods_match_hand_computed_values() -> None:
    d = np.array([0.1, 0.2, 0.3, 0.4, 1.0])
    assert threshold_for(d, "percentile", 50)[0] == pytest.approx(0.3)
    assert threshold_for(d, "std_dev", 1)[0] == pytest.approx(d.mean() + d.std())
    assert threshold_for(d, "iqr", 1.5)[0] == pytest.approx(d.mean() + 1.5 * (0.4 - 0.2))
    value, compared = threshold_for(d, "gradient", 50)
    assert list(compared) == pytest.approx([0.1, 0.1, 0.1, 0.35, 0.6])
    assert value == pytest.approx(0.1)


def test_segment_splits_long_and_merges_short_segments() -> None:
    units = [(i * 10, i * 10 + 9) for i in range(6)]
    distances = np.array([0.1, 0.9, 0.2, 0.3, 0.8])
    groups, forced, merged = segment(units, distances, {1}, min_chars=0, max_chars=100)
    assert groups == [[0, 1], [2, 3, 4, 5]] and not forced and not merged
    groups, forced, _ = segment(units, distances, set(), min_chars=0, max_chars=30)
    assert forced[0] == 1 and all(units[g[-1]][1] - units[g[0]][0] <= 30 for g in groups)
    groups, _, merged = segment(units, distances, {0, 1}, min_chars=15, max_chars=100)
    assert merged == [0] and groups[0] == [0, 1]


def test_semantic_cuts_where_the_topic_changes(settings: Settings) -> None:
    b = DocumentBuilder("parser.test", "t.pdf")
    finance = "Revenue grew strongly this year. Margins improved as well. Profit rose too."
    safety = "Helmets are required on site. Gloves must be worn. Goggles protect the eyes."
    b.add(ElementType.PARAGRAPH, finance + " " + safety)
    doc = b.build()

    def fake_embed(texts: list[str]) -> np.ndarray:
        words = ("Revenue", "Margins", "Profit")
        return np.array([[1.0, 0.0] if any(w in t for w in words) else [0.0, 1.0] for t in texts])

    semantic = chunker(
        SemanticChunker, settings, buffer_size=0, threshold_amount=80, min_chunk_chars=0
    )
    semantic.embed_fn = fake_embed
    chunks = semantic.chunk(doc)
    assert [c.text for c in chunks] == [finance, safety]
    trace = semantic.last_trace
    assert trace and len(trace["distances"]) == 5 and trace["breakpoints"] == [2]


# --- small-to-big -------------------------------------------------------------------------


def test_sentence_window_embeds_the_sentence_and_shows_neighbours(settings: Settings) -> None:
    doc = report()
    chunks = chunker(SentenceWindowChunker, settings, window=1).chunk(doc)
    assert_spans_valid(doc, chunks)
    middle = chunks[3]
    assert middle.embed_text == doc.canonical_text[middle.start : middle.end]
    first, last = middle.meta["window"]
    assert middle.text == doc.canonical_text[first:last]
    assert chunks[2].embed_text in middle.text and chunks[4].embed_text in middle.text


def test_parent_child_children_sit_inside_their_parent(settings: Settings) -> None:
    doc = report()
    chunks = chunker(ParentChildChunker, settings, parent_chars=200, child_chars=60).chunk(doc)
    assert_spans_valid(doc, chunks)
    assert len({c.meta["parent_id"] for c in chunks}) < len(chunks)
    for c in chunks:
        first, last = c.meta["window"]
        assert first <= c.start and c.end <= last and c.embed_text in c.text


# --- LLM components with a fake gateway ---------------------------------------------------


class FakeGateway:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls: list[list[dict[str, str]]] = []

    def resolve(self, provider: str = "auto", model: str = "") -> ResolvedModel:
        return ResolvedModel(provider="fake", provider_name="Fake", model="m", egress="local")

    async def stream(self, resolved: ResolvedModel, messages: Any, **_: Any) -> ChatOutcome:
        self.calls.append(messages)
        return ChatOutcome(text=self.reply, provider="fake", model="m", latency_ms=1)


async def test_proposition_chunker_rewrites_only_capped_passages(settings: Settings) -> None:
    doc = report()
    gateway = FakeGateway(
        '["Section: Highlights", "Acme revenue was $1,284.6 million.", "Acme margin was 14.2%."]'
    )
    props = chunker(PropositionChunker, settings, max_passages=1, passage_tokens=64)
    chunks = await props.achunk(doc, ParseContext(gateway=gateway))
    assert len(gateway.calls) == 1
    assert [c.text for c in chunks[:2]] == [
        "Acme revenue was $1,284.6 million.",
        "Acme margin was 14.2%.",
    ]
    assert chunks[0].meta["derived"] and chunks[0].start == chunks[1].start
    assert all(c.meta["decomposed"] is False for c in chunks[2:]) and len(chunks) > 2
    assert [c.index for c in chunks] == list(range(len(chunks)))


async def test_breadcrumb_prefixes_embed_text_only(settings: Settings) -> None:
    doc = report()
    chunks = chunker(StructureChunker, settings, tokenizer="gemini").chunk(doc)
    enriched = await chunker(BreadcrumbEnricher, settings).enrich(chunks, doc, ParseContext())
    table = next(c for c in enriched if "412.6" in c.text)
    assert table.embed_text.startswith("Acme plc > Segment performance\n\n")
    assert table.text == next(c for c in chunks if "412.6" in c.text).text
    assert table.meta["enrichment"]["enricher.breadcrumb"]["prefix"].endswith("performance")


async def test_contextual_and_questions_enrich_selected_chunks(settings: Settings) -> None:
    doc = report()
    chunks = chunker(StructureChunker, settings, tokenizer="gemini", max_tokens=32).chunk(doc)
    context = ParseContext(gateway=FakeGateway("From Acme's FY2025 annual report, segments."))
    contextual = chunker(ContextualEnricher, settings, only_chunks="1")
    enriched = await contextual.enrich(chunks, doc, context)
    assert enriched[1].embed_text.startswith("From Acme's FY2025 annual report")
    assert "skipped" in enriched[0].meta["enrichment"]["enricher.contextual"]
    assert "<document>" in context.gateway.calls[0][1]["content"]

    asking = ParseContext(gateway=FakeGateway("1. What was Acme's revenue?\n2. Who is CEO?"))
    questions = chunker(QuestionsEnricher, settings, max_chunks=1, questions=2)
    asked = await questions.enrich(chunks, doc, asking)
    assert asked[0].embed_text.endswith("- What was Acme's revenue?\n- Who is CEO?")
    assert asked[0].text == chunks[0].text
    replaced = await chunker(QuestionsEnricher, settings, max_chunks=1, mode="replace").enrich(
        chunks, doc, asking
    )
    assert replaced[0].embed_text.startswith("- What was Acme's revenue?")


def test_select_chunks_parses_lists_and_ranges() -> None:
    assert select_chunks(10, "", 3) == [0, 1, 2]
    assert select_chunks(10, "1, 4-6, 40", 10) == [1, 4, 5, 6]
    assert select_chunks(10, "2-9", 2) == [2, 3]
    with pytest.raises(ValueError):
        select_chunks(10, "a-b", 3)


# --- tokenizers and the matcher -----------------------------------------------------------


def test_approx_tokenizer_reports_where_truncation_cuts() -> None:
    counter = get_counter("gemini")
    assert counter.approximate and TOKENIZERS["gemini"].max_tokens == 2048
    short, long = counter.count_many(["word " * 10, "x" * 10_000])
    assert short.cut_at is None and long.cut_at == 2048 * 4
    assert length_function("characters", "gemini")("abcd") == 4


def test_short_quotes_must_match_exactly() -> None:
    assert not contains_evidence("400 338.3 331.2 316.7", "Q3 331.2")
    assert contains_evidence("| Q3 | 331.2 |", "Q3 331.2")


@pytest.mark.integration
def test_bge_tokenizer_counts_wordpieces_and_finds_the_cut() -> None:
    counter = get_counter("bge-small")
    assert not counter.approximate
    assert counter.count("Revenue grew") == 4  # [CLS] revenue grew [SEP]
    text = "revenue " * 600
    (result,) = counter.count_many([text])
    assert result.tokens == 602 and result.cut_at is not None
    assert text[: result.cut_at].count("revenue") == 510
