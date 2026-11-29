"""Contextual retrieval: an LLM writes a sentence situating each chunk in the whole document.

Anthropic's "Contextual Retrieval" (2024): before embedding, prepend 50-100 tokens of context
generated from the full document, e.g. "This chunk is from Halcyon Ridge's FY2025 annual
report, segment table; it gives Cloud Services' revenue and margin." They reported 35% fewer
retrieval failures with contextual embeddings alone, 49% with contextual BM25 as well.

It costs one LLM call per chunk, each including the whole document, which is why providers'
prompt caching matters at scale. Here the number of chunks is capped and the response cache
makes repeated runs free.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Enricher, ParseContext
from app.components.enrichers.common import (
    APPLY_TO_FIELD,
    ONLY_CHUNKS_FIELD,
    ApplyTo,
    select_chunks,
    skipped,
    with_enrichment,
)
from app.components.llm_tasks import MODEL_FIELD, PROVIDER_FIELD, ask
from app.core.documents import Chunk, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

# Anthropic's published prompt, lightly adapted.
PROMPT = """<document>
{document}
</document>
Here is the chunk we want to situate within the whole document
<chunk>
{chunk}
</chunk>
Please give a short succinct context to situate this chunk within the overall document for \
the purposes of improving search retrieval of the chunk. Name the document, the section and \
the subject (company, product, segment, policy) the chunk is about. Answer only with the \
succinct context and nothing else."""


class ContextualParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = PROVIDER_FIELD
    model: str = MODEL_FIELD
    max_chunks: int = Field(
        6, ge=1, le=500, description="Most chunks enriched (one LLM call each); the rest skipped"
    )
    only_chunks: str = ONLY_CHUNKS_FIELD
    max_document_chars: int = Field(
        12000, ge=1000, le=200000, description="Document text sent with each call, truncated"
    )
    apply_to: ApplyTo = APPLY_TO_FIELD


@register_component
class ContextualEnricher(Enricher):
    meta = ComponentMeta(
        id="enricher.contextual",
        stage=Stage.ENRICHER,
        name="LLM contextual summary",
        summary=(
            "An LLM reads the whole document and writes one or two sentences situating each "
            "chunk (Anthropic's Contextual Retrieval), which are prepended before embedding."
        ),
        pros=[
            "Chunks gain the subject, period and section they never state themselves",
            "Large reported gains: 35% fewer retrieval failures (49% with contextual BM25)",
            "Leaves the LLM's text untouched by default; only the vector changes",
        ],
        cons=[
            "One LLM call per chunk, each carrying the whole document: slow and costly",
            "Needs prompt caching to be affordable on large corpora",
            "Generated context can be wrong, and sends the document to the provider",
        ],
        best_for=["Corpora where chunks lose their subject", "Pairing with hybrid search"],
        latency=LatencyClass.SLOW,
        cost=CostClass.FREE_TIER,
        egress=Egress.PROVIDER_DEPENDENT,
        license="Own code (MIT); method from Anthropic (2024)",
        phase=3,
        tags=["llm"],
    )
    Params = ContextualParams

    async def enrich(
        self, chunks: list[Chunk], document: ParsedDocument, context: ParseContext
    ) -> list[Chunk]:
        params = ContextualParams.model_validate(self.params.model_dump())
        selected = set(select_chunks(len(chunks), params.only_chunks, params.max_chunks))
        whole = document.canonical_text[: params.max_document_chars]
        result: list[Chunk] = []
        done = 0
        for chunk in chunks:
            if chunk.index not in selected:
                result.append(skipped(chunk, self.meta.id, "not selected (LLM call cap)"))
                continue
            done += 1
            await context.report(done, len(selected), f"Chunk {chunk.index}: writing context")
            answer, record = await ask(
                context,
                params.provider,
                params.model,
                "You write short retrieval context for document chunks.",
                PROMPT.format(document=whole, chunk=chunk.text),
                max_tokens=200,
            )
            summary = " ".join(answer.split())
            result.append(
                with_enrichment(
                    chunk,
                    self.meta.id,
                    {"prefix": summary, **record},
                    prefix=f"{summary}\n\n" if summary else "",
                    apply_to=params.apply_to,
                )
            )
        return result
