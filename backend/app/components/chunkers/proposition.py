"""Proposition chunking: an LLM rewrites each passage as standalone atomic facts.

From "Dense X Retrieval: What Retrieval Granularity Should We Use?" (Chen et al., 2023). Each
proposition is one fact, written so it makes sense on its own (pronouns resolved, the subject
named). Every proposition becomes a chunk.

Passages come from the structure-aware chunker. Only the first ``max_passages`` are rewritten,
because each one is an LLM call; the rest are kept as ordinary chunks and marked as such.
Propositions are new text, so their span is the passage they came from.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Chunker, ParseContext
from app.components.chunkers.common import make_chunk
from app.components.chunkers.structure import StructureChunker
from app.components.llm_tasks import MODEL_FIELD, PROVIDER_FIELD, ask, parse_list
from app.core.documents import Chunk, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

SYSTEM_PROMPT = (
    "You decompose text into propositions: simple, atomic, self-contained statements of fact. "
    "Rules: split compound sentences; keep every number, name, date and unit exactly as "
    "written; replace pronouns and vague references with the full names they refer to; add "
    "the section or table context a reader would need. Return only a JSON array of strings."
)


class PropositionParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = PROVIDER_FIELD
    model: str = MODEL_FIELD
    max_passages: int = Field(
        4, ge=1, le=100, description="Passages rewritten by the LLM (one call each); rest kept"
    )
    passage_tokens: int = Field(
        300, ge=64, le=2000, description="Size of the passages the LLM rewrites, in tokens"
    )


@register_component
class PropositionChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.proposition",
        stage=Stage.CHUNKER,
        version="2",
        name="LLM propositions",
        summary=(
            "Asks an LLM to rewrite each passage as a list of standalone atomic facts, and "
            "indexes every fact as its own chunk."
        ),
        pros=[
            "Each chunk is one self-contained fact, with pronouns resolved",
            "Sharp matching for factoid questions",
            "Can restate table rows as readable sentences",
        ],
        cons=[
            "One LLM call per passage: slow and costly at scale (capped here)",
            "The LLM can drop, merge or hallucinate facts; the text is no longer the source's",
            "Rewritten numbers no longer match quotes word for word, which hurts auditability",
            "Sends the document to the LLM provider unless it runs locally",
        ],
        best_for=["High-value factoid corpora", "Experiments on retrieval granularity"],
        latency=LatencyClass.SLOW,
        cost=CostClass.FREE_TIER,
        egress=Egress.PROVIDER_DEPENDENT,
        license="Own code (MIT); method from Chen et al. 2023",
        phase=3,
        tags=["llm"],
    )
    Params = PropositionParams

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        raise RuntimeError("The proposition chunker calls an LLM; use achunk with a gateway")

    async def achunk(
        self, document: ParsedDocument, context: ParseContext | None = None
    ) -> list[Chunk]:
        params = PropositionParams.model_validate(self.params.model_dump())
        splitter = StructureChunker(
            StructureChunker.parse_params({"max_tokens": params.passage_tokens}), self.settings
        )
        passages = await splitter.achunk(document)
        chunks: list[Chunk] = []
        calls: list[dict[str, object]] = []
        todo = min(params.max_passages, len(passages))
        for n, passage in enumerate(passages):
            if n >= todo:
                chunks.append(
                    passage.model_copy(
                        update={
                            "id": f"chunk-{len(chunks):05d}",
                            "index": len(chunks),
                            "meta": {**passage.meta, "passage": n, "decomposed": False},
                        }
                    )
                )
                continue
            if context is not None:
                await context.report(n + 1, todo, f"Passage {n + 1} of {todo}: asking the LLM")
            section = " > ".join(passage.section_path)
            user = (
                f"Section: {section}\n\n" if section else ""
            ) + f"Passage:\n{passage.text}\n\nPropositions (JSON array of strings):"
            answer, record = await ask(
                context, params.provider, params.model, SYSTEM_PROMPT, user, max_tokens=1024
            )
            calls.append({"passage": n, **record})
            # Small models sometimes echo the "Section:" line of the prompt as a proposition.
            propositions = [
                p for p in parse_list(answer) if not p.lower().startswith("section:")
            ] or [passage.text]
            for proposition in propositions:
                chunks.append(
                    make_chunk(
                        document,
                        len(chunks),
                        passage.start,
                        passage.end,
                        text=proposition,
                        section_path=passage.section_path,
                        meta={"passage": n, "decomposed": True, "derived": True},
                    )
                )
        self.last_trace = {
            "kind": "llm",
            "calls": calls,
            "passages": len(passages),
            "decomposed": todo,
        }
        return chunks
