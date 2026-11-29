"""Section breadcrumb: prefix each chunk with the document title and its heading path."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Enricher, ParseContext
from app.components.enrichers.common import APPLY_TO_FIELD, ApplyTo, document_title
from app.components.enrichers.common import with_enrichment as enrich_one
from app.core.documents import Chunk, ElementType, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class BreadcrumbParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_document: bool = Field(True, description="Start the path with the document title")
    max_depth: int = Field(4, ge=1, le=8, description="Deepest heading level kept")
    separator: str = Field(" > ", max_length=8, description="Between path parts")
    apply_to: ApplyTo = APPLY_TO_FIELD


@register_component
class BreadcrumbEnricher(Enricher):
    meta = ComponentMeta(
        id="enricher.breadcrumb",
        stage=Stage.ENRICHER,
        name="Section breadcrumb",
        summary=(
            "Prefixes every chunk with where it sits: document title and heading path, e.g. "
            '"Annual Report > Segment performance". Free, local and instant.'
        ),
        pros=[
            'A chunk that never names its subject ("it rose 10.9%") gains it from the path',
            "No LLM calls: free, instant and deterministic",
            "Helps filters and citations show where a chunk came from",
        ],
        cons=[
            "Only as good as the headings the parser found (none after pypdf)",
            "Adds tokens to every chunk, eating into the embedder's limit",
            "Repeated prefixes make chunks from one section look alike to the embedder",
        ],
        best_for=["Structured reports, manuals and policies", "Any structure-aware chunker"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Own code (MIT)",
        phase=3,
        tags=["recommended"],
    )
    Params = BreadcrumbParams

    async def enrich(
        self, chunks: list[Chunk], document: ParsedDocument, context: ParseContext
    ) -> list[Chunk]:
        params = BreadcrumbParams.model_validate(self.params.model_dump())
        first_title = next((e.text for e in document.elements if e.type is ElementType.TITLE), None)
        title = document_title(document.filename, " ".join((first_title or "").split()))
        result = []
        for chunk in chunks:
            path = list(chunk.section_path[: params.max_depth])
            if params.include_document and (not path or path[0] != title):
                path = [title, *path]
            if not path:
                result.append(chunk)
                continue
            crumb = params.separator.join(path)
            result.append(
                enrich_one(
                    chunk,
                    self.meta.id,
                    {"prefix": crumb},
                    prefix=f"{crumb}\n\n",
                    apply_to=params.apply_to,
                )
            )
        return result
