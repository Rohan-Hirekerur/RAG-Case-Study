"""Small-to-big chunking: embed a small, precise unit but give the LLM a larger window around it.

Small chunks match questions sharply, because their vector isn't diluted by unrelated text,
but they carry too little context to answer from. These chunkers decouple the two:

- **sentence window**: each sentence is embedded on its own, and ``text`` is the sentence
  with ``window`` sentences either side (LlamaIndex's SentenceWindowNodeParser);
- **parent-child**: the document is cut into large parents, each parent into small
  children; children are embedded, and ``text`` is the whole parent (LangChain's
  ParentDocumentRetriever, LlamaIndex's auto-merging retriever).

The chunk span covers the small unit (what is matched); ``meta["window"]`` is the span of the
text the LLM sees. Several chunks share a window, so the context builder should deduplicate.
"""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.components.base import Chunker
from app.components.chunkers.common import make_chunk, pack, sentence_spans
from app.core.documents import Chunk, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class SentenceWindowParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window: int = Field(2, ge=0, le=10, description="Sentences on each side given to the LLM")


@register_component
class SentenceWindowChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.sentence_window",
        stage=Stage.CHUNKER,
        name="Sentence window (small-to-big)",
        summary=(
            "Embeds every sentence on its own for sharp matching, then gives the LLM that "
            "sentence plus a window of neighbouring sentences."
        ),
        pros=[
            "Very precise matching: one idea per vector",
            "The LLM still gets surrounding context",
            "No size tuning beyond the window",
        ],
        cons=[
            "Many more vectors to store and search (one per sentence)",
            "A single sentence often lacks the words a question uses (e.g. the subject)",
            "Neighbouring hits return overlapping windows that must be deduplicated",
        ],
        best_for=["Fact lookup in dense prose", "Pairing with a reranker"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Own code (MIT)",
        phase=3,
        tags=["small-to-big"],
    )
    Params = SentenceWindowParams

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        params = SentenceWindowParams.model_validate(self.params.model_dump())
        text = document.canonical_text
        units = sentence_spans(text)
        chunks: list[Chunk] = []
        for i, (start, end) in enumerate(units):
            first = units[max(0, i - params.window)][0]
            last = units[min(len(units) - 1, i + params.window)][1]
            chunks.append(
                make_chunk(
                    document,
                    len(chunks),
                    start,
                    end,
                    text=text[first:last],
                    embed_text=text[start:end],
                    meta={"window": [first, last]},
                )
            )
        return chunks


class ParentChildParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parent_chars: int = Field(
        1200, ge=200, le=8000, description="Largest parent (what the LLM sees), in characters"
    )
    child_chars: int = Field(
        250, ge=50, le=2000, description="Largest child (what is embedded), in characters"
    )

    @model_validator(mode="after")
    def _child_smaller_than_parent(self) -> Self:
        if self.child_chars >= self.parent_chars:
            raise ValueError("child_chars must be smaller than parent_chars")
        return self


@register_component
class ParentChildChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.parent_child",
        stage=Stage.CHUNKER,
        name="Parent-child (small-to-big)",
        summary=(
            "Cuts the document into large parent passages and each parent into small "
            "children. Children are embedded and matched; the LLM receives the whole parent."
        ),
        pros=[
            "Precise matching on small children, rich context from the parent",
            "Parents can be sized for the LLM, children for the embedder",
            "A common, well-understood enterprise pattern",
        ],
        cons=[
            "More vectors than plain chunking, and a parent store to maintain",
            "Several children of one parent can fill the top-k with the same text",
            "Parents still cut across sections unless built from structure",
        ],
        best_for=["Long policy and manual sections", "Questions needing nearby context"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Own code (MIT)",
        phase=3,
        tags=["small-to-big"],
    )
    Params = ParentChildParams

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        params = ParentChildParams.model_validate(self.params.model_dump())
        text = document.canonical_text
        units = sentence_spans(text)
        chunks: list[Chunk] = []
        for parent_no, parent in enumerate(
            pack(units, params.parent_chars, lambda s: s[1] - s[0] + 1)
        ):
            p_start, p_end = units[parent[0]][0], units[parent[-1]][1]
            members = [units[i] for i in parent]
            for child in pack(members, params.child_chars, lambda s: s[1] - s[0] + 1):
                c_start, c_end = members[child[0]][0], members[child[-1]][1]
                chunks.append(
                    make_chunk(
                        document,
                        len(chunks),
                        c_start,
                        c_end,
                        text=text[p_start:p_end],
                        embed_text=text[c_start:c_end],
                        meta={"parent_id": f"parent-{parent_no:04d}", "window": [p_start, p_end]},
                    )
                )
        return chunks
