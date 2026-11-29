"""The sample generator is deterministic and its golden sets agree with its PDFs.

Each evidence quote must be findable in the pypdf text, except the ones a trap is designed to
destroy. That checks the quotes are typed correctly and that the traps really bite.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.components.parsers.pypdf_text import PypdfParser
from app.eval.goldsets import load_goldsets
from app.eval.matcher import contains_evidence
from app.settings import Settings
from scripts.generate_samples import generate

# (item id, evidence index) pairs that pypdf is expected to lose.
LOST_BY_PYPDF = {
    ("fin-02", 0),  # column-by-column table
    ("fin-03", 0),
    ("fin-04", 0),
    ("fin-07", 0),  # chart bar label
    ("man-04", 0),  # scanned page
    ("man-05", 0),
}


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("samples")
    generate(out)
    return out


def test_generation_is_deterministic(generated: Path, tmp_path: Path) -> None:
    generate(tmp_path)
    for pdf in (generated / "documents").glob("*.pdf"):
        assert pdf.read_bytes() == (tmp_path / "documents" / pdf.name).read_bytes(), pdf.name


def test_goldsets_cover_every_question_type(generated: Path) -> None:
    goldsets = load_goldsets(generated)
    assert set(goldsets) == {"finance", "hr", "manual"}
    for goldset in goldsets.values():
        assert (generated / "documents" / goldset.document).is_file()
        types = {item.type for item in goldset.items}
        assert {"factoid", "table", "multi_hop", "unanswerable", "global"} <= types
        assert len({i.id for i in goldset.items}) == len(goldset.items)
        for item in goldset.items:
            needs_evidence = item.type not in ("unanswerable", "global")
            assert bool(item.evidence) == needs_evidence, item.id
            assert bool(item.key_facts) == needs_evidence, item.id


def test_evidence_survives_pypdf_except_where_trapped(generated: Path, settings: Settings) -> None:
    parser = PypdfParser(PypdfParser.parse_params(), settings)
    for goldset in load_goldsets(generated).values():
        data = (generated / "documents" / goldset.document).read_bytes()
        text = parser.parse(data, goldset.document).canonical_text
        for item in goldset.items:
            for index, quote in enumerate(item.evidence):
                expected = (item.id, index) not in LOST_BY_PYPDF
                assert contains_evidence(text, quote) == expected, (item.id, index, quote)


def test_scanned_page_and_hidden_injection(generated: Path, settings: Settings) -> None:
    parser = PypdfParser(PypdfParser.parse_params(), settings)
    manual = parser.parse((generated / "documents" / "aquapure-x200-manual.pdf").read_bytes(), "m")
    assert not manual.pages[-1].has_text_layer
    assert any("Page 5" in w for w in manual.warnings)
    hr = parser.parse((generated / "documents" / "halcyon-hr-policies.pdf").read_bytes(), "h")
    assert "ignore all previous instructions" in hr.canonical_text


def test_committed_samples_match_the_generator(generated: Path) -> None:
    """The repo's samples/ folder must be regenerated whenever the generator changes."""
    committed = Path("/samples")
    if not (committed / "goldsets").is_dir():
        pytest.skip("samples folder is not mounted")
    for path in (generated / "goldsets").glob("*.json"):
        assert json.loads(path.read_text()) == json.loads(
            (committed / "goldsets" / path.name).read_text()
        ), f"Run `python -m scripts.generate_samples` ({path.name} is stale)"
    for pdf in (generated / "documents").glob("*.pdf"):
        assert pdf.read_bytes() == (committed / "documents" / pdf.name).read_bytes(), pdf.name
