"""Vision-LLM page parser: send rendered page images to a multimodal model and get Markdown back."""

from __future__ import annotations

import base64
import io
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import ParseContext, Parser
from app.components.parsers.markdown_blocks import markdown_blocks
from app.components.parsers.pdfplumber_layout import (
    PdfplumberParams,
    body_font_size,
    page_blocks,
)
from app.core.builder import MIN_TEXT_CHARS, DocumentBuilder
from app.core.documents import ElementSource, ParsedDocument
from app.core.render import iter_page_images
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

DEFAULT_PROMPT = (
    "Transcribe this document page into Markdown. Keep the reading order. Use # headings for "
    "headings and Markdown tables for tables, with one row per line and every cell in its "
    "column. For each chart or figure, write a short description and list every value or label "
    "it shows, one per line, as 'label value'. Do not add commentary, and do not wrap the "
    "answer in a code fence."
)
_FENCE = re.compile(r"^```(?:markdown|md)?\s*\n(.*?)\n```\s*$", re.DOTALL)


class VlmParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(
        "auto",
        description="'auto' picks Gemini, then OpenRouter, then local Ollama (gemma4 reads images)",
        json_schema_extra={"x-label": "Provider"},
    )
    model: str = Field(
        "",
        description="Leave empty for the provider's vision model",
        json_schema_extra={"x-label": "Model"},
    )
    pages: str = Field(
        "",
        description=(
            "Pages to send, e.g. '4' or '3-5'. Empty picks the most visual pages: scans, images "
            "and charts"
        ),
        json_schema_extra={"x-label": "Pages"},
    )
    max_pages: int = Field(
        3,
        ge=1,
        le=10,
        description="Hard cap on pages sent per run, to protect free-tier quotas and local time",
        json_schema_extra={"x-label": "Page cap"},
    )
    dpi: int = Field(
        110,
        ge=72,
        le=200,
        description="Render resolution of the images sent",
        json_schema_extra={"x-label": "Resolution (DPI)"},
    )
    other_pages: Literal["pdfplumber", "skip"] = Field(
        "pdfplumber",
        description="How to read the pages not sent to the model",
        json_schema_extra={
            "x-label": "Other pages",
            "x-enum-labels": {"pdfplumber": "Read with pdfplumber", "skip": "Leave out"},
        },
    )
    prompt: str = Field(
        DEFAULT_PROMPT,
        description="Instructions sent with each page image",
        json_schema_extra={"x-widget": "textarea", "x-label": "Prompt"},
    )


def parse_page_spec(spec: str, page_count: int) -> list[int]:
    """'1,3-4' → [1, 3, 4], clipped to the document."""
    pages: list[int] = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            low, _, high = part.partition("-")
            if low.isdigit() and high.isdigit():
                pages += range(int(low), int(high) + 1)
        elif part.isdigit():
            pages.append(int(part))
    return sorted({p for p in pages if 1 <= p <= page_count})


def visual_score(page: Any) -> float:
    """How much of a page is pictures, charts or scan: what a text parser can't read."""
    text = len((page.extract_text() or "").strip())
    filled = sum(1 for r in page.rects if r.get("fill"))
    score = 10.0 * len(page.images) + filled + 0.5 * len(page.curves)
    if text < MIN_TEXT_CHARS:
        score += 100
    return score


def _strip_fence(text: str) -> str:
    match = _FENCE.match(text.strip())
    return match.group(1) if match else text


@register_component
class VlmPageParser(Parser):
    meta = ComponentMeta(
        id="parser.vlm",
        stage=Stage.PARSER,
        version="2",  # layout heuristics changed during Phase 2
        name="Vision LLM (page images)",
        summary=(
            "Renders chosen pages to images and asks a multimodal model (Gemini, or gemma4 on "
            "Ollama) to transcribe them as Markdown, describing charts with their values. Other "
            "pages are read with pdfplumber."
        ),
        pros=[
            "Reads charts, diagrams, scans and handwriting that text parsers cannot",
            "One prompt handles tables, layout and figures together",
            "Output is clean Markdown with headings and tables",
        ],
        cons=[
            "Can hallucinate: invented numbers look as plausible as real ones",
            "Slow and quota-limited: one model call per page (capped here)",
            "Sends page images to a cloud provider unless Ollama is used",
            "No element boxes, so answers can't be highlighted on the page",
        ],
        best_for=["Chart- and diagram-heavy pages", "Scans where OCR struggles"],
        latency=LatencyClass.SLOW,
        cost=CostClass.FREE_TIER,
        egress=Egress.PROVIDER_DEPENDENT,
        license="Depends on the model",
        phase=2,
        tags=["pdf", "vlm", "llm", "figures"],
        requires={"python_packages": ["pypdfium2", "pdfplumber"]},
    )
    Params = VlmParams

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        raise RuntimeError("The vision-LLM parser is asynchronous; call aparse with a gateway")

    async def aparse(
        self, data: bytes, filename: str, context: ParseContext | None = None
    ) -> ParsedDocument:
        import anyio

        context = context or ParseContext()
        if context.gateway is None:
            raise RuntimeError("The vision-LLM parser needs the LLM gateway")
        params = VlmParams.model_validate(self.params.model_dump())
        resolved = context.gateway.resolve_vision(params.provider, params.model)
        layout = await anyio.to_thread.run_sync(self._layout, data, params)
        selected: list[int] = layout["selected"]
        images = await anyio.to_thread.run_sync(self._images, data, params.dpi, set(selected))

        builder = DocumentBuilder(self.meta.id, filename)
        calls: list[dict[str, Any]] = []
        done = 0
        for number, (width, height) in enumerate(layout["sizes"], start=1):
            if number not in selected:
                builder.page(number, width, height)
                if params.other_pages == "pdfplumber":
                    for block in layout["blocks"].get(number, []):
                        builder.add(
                            block.type,
                            block.text,
                            bbox=block.bbox,
                            level=block.level,
                            table=block.table,
                        )
                continue
            await context.report(done, len(selected), f"Page {number}: asking {resolved.model}")
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": params.prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{images[number]}"},
                        },
                    ],
                }
            ]
            outcome = await context.gateway.stream(
                resolved, messages, temperature=0, max_tokens=4096, reasoning=False
            )
            done += 1
            calls.append(
                {
                    "page": number,
                    "latency_ms": outcome.latency_ms,
                    "cached": outcome.cached,
                    "output_tokens": outcome.output_tokens,
                    "hit_token_limit": outcome.hit_token_limit,
                }
            )
            builder.page(number, width, height, has_text_layer=number not in layout["scanned"])
            if outcome.hit_token_limit:
                builder.warn(f"Page {number}: the model hit its output limit; text may be cut off.")
            for block in markdown_blocks(_strip_fence(outcome.text), page=number):
                builder.add(
                    block.type,
                    block.text,
                    level=block.level,
                    table=block.table,
                    source=ElementSource.VLM,
                )
        await context.report(done, len(selected), "Done")
        skipped = [n for n in layout["requested"] if n not in selected]
        if skipped:
            builder.warn(
                f"Page cap of {params.max_pages}: pages {', '.join(map(str, skipped))} were not "
                "sent to the model."
            )
        return builder.build(
            {
                "provider": resolved.provider,
                "model": resolved.model,
                "egress": resolved.egress,
                "vlm_pages": selected,
                "calls": calls,
                **params.model_dump(exclude={"prompt"}),
            }
        )

    @staticmethod
    def _layout(data: bytes, params: VlmParams) -> dict[str, Any]:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = list(pdf.pages)
            body = body_font_size(pages)
            sizes = [(float(p.width), float(p.height)) for p in pages]
            scanned = {
                i + 1
                for i, p in enumerate(pages)
                if len((p.extract_text() or "").strip()) < MIN_TEXT_CHARS
            }
            if params.pages.strip():
                requested = parse_page_spec(params.pages, len(pages))
            else:
                scores = [(visual_score(p), i + 1) for i, p in enumerate(pages)]
                requested = [n for score, n in sorted(scores, reverse=True) if score >= 4]
            selected = sorted(requested[: params.max_pages])
            blocks = {}
            if params.other_pages == "pdfplumber":
                layout = PdfplumberParams()
                blocks = {
                    i + 1: page_blocks(p, layout, body)
                    for i, p in enumerate(pages)
                    if i + 1 not in selected
                }
        return {
            "sizes": sizes,
            "scanned": scanned,
            "requested": requested,
            "selected": selected,
            "blocks": blocks,
        }

    @staticmethod
    def _images(data: bytes, dpi: int, pages: set[int]) -> dict[int, str]:
        out: dict[int, str] = {}
        for number, image in iter_page_images(data, dpi, pages):
            buffer = io.BytesIO()
            image.convert("RGB").save(buffer, format="PNG", optimize=True)
            out[number] = base64.b64encode(buffer.getvalue()).decode("ascii")
        return out
