"""Figures: keep the placeholder, drop it, OCR it, or caption it with a vision LLM."""

from __future__ import annotations

import base64
import io
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import ParseContext, Transform
from app.core.builder import rebuild
from app.core.documents import Element, ElementSource, ElementType, ParsedDocument
from app.core.render import iter_page_images
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

CAPTION_PROMPT = (
    "Describe this figure from a document in two or three sentences for someone who cannot see "
    "it. Then list every label and value it shows, one per line, as 'label value'. No preamble."
)
DPI = 200
MIN_FIGURE_POINTS = 24


class FigureParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["keep", "drop", "ocr", "vlm_caption"] = Field(
        "keep",
        description=(
            "keep leaves the parser's placeholder; drop removes figures; ocr reads text inside "
            "each figure; vlm_caption asks a vision model to describe it and list its values"
        ),
        json_schema_extra={
            "x-label": "Figures",
            "x-enum-labels": {
                "keep": "Keep placeholder",
                "drop": "Drop",
                "ocr": "OCR the figure",
                "vlm_caption": "Vision-LLM caption",
            },
        },
    )
    provider: str = Field(
        "auto",
        description="For vlm_caption: provider id, or 'auto'",
        json_schema_extra={"x-label": "Caption provider"},
    )
    model: str = Field("", description="For vlm_caption: model id, or empty for the default")
    max_figures: int = Field(
        3,
        ge=1,
        le=20,
        description="Cap on figures OCR'd or captioned per document",
        json_schema_extra={"x-label": "Figure cap"},
    )


def _has_inner_text(figure: Element, elements: list[Element]) -> bool:
    """Docling already returns text found inside a picture as separate elements."""
    box = figure.bbox
    if box is None:
        return False
    for other in elements:
        if other is figure or other.page != figure.page or other.bbox is None:
            continue
        cx = (other.bbox.x0 + other.bbox.x1) / 2
        cy = (other.bbox.y0 + other.bbox.y1) / 2
        if box.x0 <= cx <= box.x1 and box.y0 <= cy <= box.y1:
            return True
    return False


def _crops(data: bytes, figures: list[Element]) -> dict[int, Any]:
    """id(element) → PIL crop of each figure."""
    pages = {f.page for f in figures}
    scale = DPI / 72
    out: dict[int, Any] = {}
    for number, image in iter_page_images(data, DPI, pages):
        for figure in figures:
            if figure.page == number and figure.bbox is not None:
                b = figure.bbox
                out[id(figure)] = image.crop(
                    (int(b.x0 * scale), int(b.y0 * scale), int(b.x1 * scale), int(b.y1 * scale))
                )
    return out


@register_component
class FigureTransform(Transform):
    meta = ComponentMeta(
        id="transform.figures",
        stage=Stage.TRANSFORM,
        name="Figure handling",
        summary=(
            "Decides what text a figure contributes: nothing, its placeholder, the text OCR finds "
            "inside it, or a vision model's description with the values it shows."
        ),
        pros=[
            "Captions make charts and diagrams searchable and answerable",
            "OCR is local and cheap for figures that contain printed labels",
            "Dropping figures removes noise from image-heavy documents",
        ],
        cons=[
            "Needs figure boxes from the parser (Docling or pdfplumber)",
            "A caption is the model's reading, not the source: it can be wrong",
            "Captioning is one model call per figure and may send images to the cloud",
        ],
        best_for=["Reports with charts", "Manuals with labelled diagrams"],
        latency=LatencyClass.MODERATE,
        cost=CostClass.FREE,
        egress=Egress.PROVIDER_DEPENDENT,
        license="MIT (this project)",
        phase=2,
        tags=["figures", "ocr", "vlm"],
    )
    Params = FigureParams

    def _params(self) -> FigureParams:
        return FigureParams.model_validate(self.params.model_dump())

    def _targets(self, document: ParsedDocument, cap: int) -> tuple[list[Element], list[str]]:
        figures = [e for e in document.elements if e.type is ElementType.FIGURE]
        warnings: list[str] = []
        boxed = [
            f
            for f in figures
            if f.bbox is not None
            and f.bbox.x1 - f.bbox.x0 >= MIN_FIGURE_POINTS
            and f.bbox.y1 - f.bbox.y0 >= MIN_FIGURE_POINTS
        ]
        if len(boxed) < len(figures):
            warnings.append(f"{len(figures) - len(boxed)} figure(s) have no usable box; skipped.")
        if len(boxed) > cap:
            warnings.append(f"Figure cap of {cap}: {len(boxed) - cap} figure(s) left unprocessed.")
        return boxed[:cap], warnings

    def transform(self, document: ParsedDocument, data: bytes) -> ParsedDocument:
        params = self._params()
        if params.mode == "keep":
            return document
        if params.mode == "drop":
            kept = [e for e in document.elements if e.type is not ElementType.FIGURE]
            result = rebuild(document, kept)
            result.meta["figures"] = {"mode": "drop", "dropped": len(document.elements) - len(kept)}
            return result
        if params.mode == "vlm_caption":
            raise RuntimeError("Vision captions are asynchronous; call atransform with a gateway")
        from app.components.parsers.rapidocr_scan import ocr_words

        targets, warnings = self._targets(document, params.max_figures)
        already = [f for f in targets if _has_inner_text(f, document.elements)]
        if already:
            warnings.append(f"{len(already)} figure(s) already have their text extracted; skipped.")
        skip = {id(f) for f in already}
        todo = [f for f in targets if id(f) not in skip]
        crops = _crops(data, todo) if todo else {}
        texts: dict[int, str] = {}
        for figure in todo:
            words = ocr_words(crops[id(figure)], DPI / 72, 0.5) if id(figure) in crops else []
            lines = " ".join(w.text for w in sorted(words, key=lambda w: (round(w.top), w.x0)))
            if lines:
                texts[id(figure)] = lines
        return self._apply(document, texts, warnings, "ocr", ElementSource.OCR)

    async def atransform(
        self, document: ParsedDocument, data: bytes, context: ParseContext | None = None
    ) -> ParsedDocument:
        params = self._params()
        if params.mode != "vlm_caption":
            return await super().atransform(document, data, context)
        import anyio

        context = context or ParseContext()
        if context.gateway is None:
            raise RuntimeError("Vision captions need the LLM gateway")
        resolved = context.gateway.resolve_vision(params.provider, params.model)
        targets, warnings = self._targets(document, params.max_figures)
        crops = await anyio.to_thread.run_sync(_crops, data, targets) if targets else {}
        texts: dict[int, str] = {}
        for index, figure in enumerate(targets):
            crop = crops.get(id(figure))
            if crop is None:
                continue
            await context.report(index, len(targets), f"Captioning figure on page {figure.page}")
            buffer = io.BytesIO()
            crop.convert("RGB").save(buffer, format="PNG")
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": CAPTION_PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{encoded}"},
                        },
                    ],
                }
            ]
            outcome = await context.gateway.stream(
                resolved, messages, temperature=0, max_tokens=1024, reasoning=False
            )
            if outcome.text.strip():
                texts[id(figure)] = outcome.text.strip()
        result = self._apply(document, texts, warnings, "vlm_caption", ElementSource.VLM)
        result.meta["figures"]["model"] = f"{resolved.provider}/{resolved.model}"
        return result

    def _apply(
        self,
        document: ParsedDocument,
        texts: dict[int, str],
        warnings: list[str],
        mode: str,
        source: ElementSource,
    ) -> ParsedDocument:
        elements = []
        for element in document.elements:
            if id(element) in texts:
                label = element.text.rstrip("]").removeprefix("[Figure").lstrip(": ")
                head = f"[Figure: {label}]" if label else "[Figure]"
                element = element.model_copy(
                    update={"text": f"{head}\n{texts[id(element)]}", "source": source}
                )
            elements.append(element)
        result = rebuild(document, elements, warnings=warnings)
        result.meta["figures"] = {"mode": mode, "processed": len(texts)}
        return result
