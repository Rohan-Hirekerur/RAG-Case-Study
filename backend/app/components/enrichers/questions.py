"""Hypothetical questions: an LLM lists questions each chunk answers, embedded with it.

Users ask questions, but chunks are statements, so their vectors sit in different places.
Generating the questions a chunk answers and embedding them with (or instead of) the chunk
moves the chunk's vector towards the questions people will actually ask. It is the
ingestion-time mirror of HyDE, which writes a hypothetical *answer* at query time.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Enricher, ParseContext
from app.components.enrichers.common import (
    ONLY_CHUNKS_FIELD,
    select_chunks,
    skipped,
    with_enrichment,
)
from app.components.llm_tasks import MODEL_FIELD, PROVIDER_FIELD, ask, parse_list
from app.core.documents import Chunk, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

SYSTEM_PROMPT = (
    "You write the questions a passage answers. Each question must be answerable from the "
    "passage alone, name its subject explicitly (no 'it' or 'this company'), and use the words "
    "a business user would type. Return only a JSON array of strings."
)


class QuestionsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = PROVIDER_FIELD
    model: str = MODEL_FIELD
    questions: int = Field(3, ge=1, le=10, description="Questions written per chunk")
    mode: Literal["append", "replace"] = Field(
        "append",
        description="Embed the chunk with its questions, or the questions alone",
        json_schema_extra={
            "x-enum-labels": {"append": "Chunk + questions", "replace": "Questions only"}
        },
    )
    max_chunks: int = Field(
        6, ge=1, le=500, description="Most chunks enriched (one LLM call each); the rest skipped"
    )
    only_chunks: str = ONLY_CHUNKS_FIELD


@register_component
class QuestionsEnricher(Enricher):
    meta = ComponentMeta(
        id="enricher.questions",
        stage=Stage.ENRICHER,
        name="Hypothetical questions",
        summary=(
            "An LLM writes the questions each chunk answers; they are embedded with the chunk "
            "(or instead of it) so the vector sits closer to real user questions."
        ),
        pros=[
            "Bridges the gap between question wording and document wording",
            "Helps tables and terse text that share few words with questions",
            "Questions are inspectable, so it is easy to see why a chunk matches",
        ],
        cons=[
            "One LLM call per chunk (capped here)",
            "Questions the LLM didn't think of get no benefit",
            "'Questions only' loses the chunk's own wording for keyword-like queries",
        ],
        best_for=["FAQ-style and support corpora", "Table-heavy documents"],
        latency=LatencyClass.SLOW,
        cost=CostClass.FREE_TIER,
        egress=Egress.PROVIDER_DEPENDENT,
        license="Own code (MIT)",
        phase=3,
        tags=["llm"],
    )
    Params = QuestionsParams

    async def enrich(
        self, chunks: list[Chunk], document: ParsedDocument, context: ParseContext
    ) -> list[Chunk]:
        params = QuestionsParams.model_validate(self.params.model_dump())
        selected = set(select_chunks(len(chunks), params.only_chunks, params.max_chunks))
        result: list[Chunk] = []
        done = 0
        for chunk in chunks:
            if chunk.index not in selected:
                result.append(skipped(chunk, self.meta.id, "not selected (LLM call cap)"))
                continue
            done += 1
            await context.report(done, len(selected), f"Chunk {chunk.index}: writing questions")
            section = " > ".join(chunk.section_path)
            user = (
                (f"Document: {document.filename}\n")
                + (f"Section: {section}\n" if section else "")
                + f"\nPassage:\n{chunk.text}\n\nWrite {params.questions} questions."
            )
            answer, record = await ask(
                context, params.provider, params.model, SYSTEM_PROMPT, user, max_tokens=300
            )
            questions = parse_list(answer)[: params.questions]
            block = "\n".join(f"- {q}" for q in questions)
            if not questions:
                result.append(skipped(chunk, self.meta.id, "the LLM returned no questions"))
                continue
            if params.mode == "replace":
                enriched = with_enrichment(
                    chunk,
                    self.meta.id,
                    {"questions": questions, "mode": "replace", **record},
                    replace_embed_text=block,
                )
            else:
                enriched = with_enrichment(
                    chunk,
                    self.meta.id,
                    {"questions": questions, "mode": "append", **record},
                    suffix=f"\n\nQuestions this passage answers:\n{block}",
                )
            result.append(enriched)
        return result
