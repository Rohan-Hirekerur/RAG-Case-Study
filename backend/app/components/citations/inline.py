"""Inline [n] markers: ask the model to cite numbered sources, then check every marker."""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Citation, CitationResult, CitationStrategy, ContextResult
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

# Matches [1], [2, 3] and [1][2]; each bracket may list several numbers.
_MARKER = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_ABSTAIN = re.compile(
    r"\b(i (do not|don't) know|not (enough|sufficient) information|"
    r"(the )?(context|sources?) (does|do) not (contain|mention|say|provide)|cannot (be )?answer)",
    re.IGNORECASE,
)


class InlineParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(
        "Cite the sources you use with their numbers in square brackets, like [1] or [2][3], "
        "right after each claim. Only cite numbers that appear in the sources.",
        description="Citation rule added to the prompt",
        json_schema_extra={"x-widget": "textarea"},
    )


def split_sentences(text: str) -> list[str]:
    return [s for s in (part.strip() for part in _SENTENCE_END.split(text.strip())) if s]


def marker_numbers(text: str) -> list[int]:
    numbers: list[int] = []
    for match in _MARKER.finditer(text):
        numbers.extend(int(n) for n in re.split(r"\s*[,;]\s*", match.group(1)))
    return numbers


@register_component
class InlineCitations(CitationStrategy):
    meta = ComponentMeta(
        id="citation.inline",
        stage=Stage.CITATION,
        name="Inline [n] markers",
        summary=(
            "Asks the model to put source numbers after its claims, then checks that each "
            "number points to a source that was really in the prompt."
        ),
        pros=["Cheap: no extra model calls", "Readers can jump from a claim to its source"],
        cons=[
            "Only proves a source was cited, not that it supports the claim",
            "Models sometimes invent numbers or cite the wrong source",
            "Small models often forget to cite at all",
        ],
        best_for=["Baselines", "Chat-style answers"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=1,
        tags=["baseline"],
    )
    Params = InlineParams

    def instructions(self) -> str:
        return InlineParams.model_validate(self.params.model_dump()).instruction

    def postprocess(self, answer: str, context: ContextResult) -> CitationResult:
        by_number = {item.number: item for item in context.items}
        counts = Counter(marker_numbers(answer))
        citations = [
            Citation(
                number=number,
                chunk_id=by_number[number].chunk_id if number in by_number else None,
                pages=by_number[number].pages if number in by_number else [],
                valid=number in by_number,
                occurrences=count,
            )
            for number, count in sorted(counts.items())
        ]
        sentences = split_sentences(answer)
        return CitationResult(
            citations=citations,
            invalid_numbers=[c.number for c in citations if not c.valid],
            sentences=len(sentences),
            cited_sentences=sum(1 for s in sentences if _MARKER.search(s)),
            abstained=bool(_ABSTAIN.search(answer)),
        )
