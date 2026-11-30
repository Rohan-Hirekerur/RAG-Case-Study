"""Load & Parse lab: typed parsed documents, page images and the hidden-text scan."""

from __future__ import annotations

from typing import Annotated

import anyio
from fastapi import APIRouter, Query, Response

from app.api.deps import ServicesDep
from app.core.documents import ParsedDocument
from app.core.geometry import PageGeometry
from app.core.render import render_page_png
from app.core.runs import RunKind, RunStatus
from app.eval.hidden_text import HiddenTextFlag
from app.pipelines.geometry import document_geometry
from app.pipelines.parse_lab import ParseLabResult, hidden_text_flags
from app.services.documents import InvalidUploadError
from app.storage.artifacts import ArtifactNotFoundError

router = APIRouter(tags=["parse"])

PAGE_IMAGE_VERSION = "1"


@router.get("/parsed/{key}", response_model=ParsedDocument)
async def get_parsed(key: str, services: ServicesDep) -> ParsedDocument:
    """A parser's or transform's full output, by the artifact key from a run."""
    ref = await services.artifacts.get_ref(key)
    if ref is None or ref.kind != "parsed":
        raise ArtifactNotFoundError(key)
    return ParsedDocument.model_validate(await services.artifacts.get_json(key))


@router.get(
    "/documents/{document_id}/pages/{page}/image",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
async def page_image(
    document_id: str,
    page: int,
    services: ServicesDep,
    dpi: Annotated[int, Query(ge=48, le=200)] = 110,
) -> Response:
    """A PDF page rendered as PNG (cached), for drawing element boxes over it."""
    document = await services.documents.get(document_id)
    if document.content_type != "application/pdf":
        raise InvalidUploadError("Page images are only available for PDFs")
    if page < 1 or page > (document.page_count or 0):
        raise InvalidUploadError(f"Page {page} does not exist")
    key = services.artifacts.make_key(
        kind="page_image",
        component_id="render.pdfium",
        params={"page": page, "dpi": dpi},
        upstream_key=document.sha256,
        version=PAGE_IMAGE_VERSION,
    )
    if await services.artifacts.exists(key):
        png = await services.artifacts.get_bytes(key)
    else:
        data = await services.documents.read_bytes(document_id)
        png = await anyio.to_thread.run_sync(render_page_png, data, page, dpi)
        await services.artifacts.put_bytes(
            key=key,
            kind="page_image",
            filename=f"page-{page}.png",
            data=png,
            component_id="render.pdfium",
            upstream_key=document.sha256,
            params={"page": page, "dpi": dpi},
            meta={"page": page, "dpi": dpi},
        )
    return Response(
        png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"}
    )


@router.get("/runs/{run_id}/parse-result", response_model=ParseLabResult)
async def parse_result(run_id: str, services: ServicesDep) -> ParseLabResult:
    """The typed result of a completed parse run."""
    run = await services.runs.get(run_id)
    if run.kind != RunKind.PARSE or run.status != RunStatus.COMPLETED or not run.result:
        raise ArtifactNotFoundError(f"parse result of {run_id}")
    return ParseLabResult.model_validate(run.result)


@router.get("/documents/{document_id}/hidden-text", response_model=list[HiddenTextFlag])
async def hidden_text(document_id: str, services: ServicesDep) -> list[HiddenTextFlag]:
    """Text a reader can't see but a parser extracts (white, tiny or off-page)."""
    document = await services.documents.get(document_id)
    return await hidden_text_flags(services.artifacts, services.documents, document)


@router.get("/documents/{document_id}/geometry/{key}", response_model=PageGeometry)
async def page_geometry(
    document_id: str,
    key: str,
    services: ServicesDep,
    page: Annotated[int, Query(ge=1)] = 1,
) -> PageGeometry:
    """Where each word of a parsed document sits on one page of the PDF.

    Works for any parser: the parsed text is aligned to the file's own words, so pypdf gets
    word boxes too. Pages without a text layer (scans) return no words; OCR parsers draw their
    own boxes there.
    """
    document = await services.documents.get(document_id)
    if document.content_type != "application/pdf":
        raise InvalidUploadError("Page geometry is only available for PDFs")
    ref = await services.artifacts.get_ref(key)
    if ref is None or ref.kind != "parsed":
        raise ArtifactNotFoundError(key)
    geometry = await document_geometry(services.artifacts, services.documents, document, key)
    found = next((p for p in geometry.pages if p.page == page), None)
    if found is None:
        raise InvalidUploadError(f"Page {page} does not exist")
    return found
