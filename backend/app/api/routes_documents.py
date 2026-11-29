"""Documents, bundled samples, golden sets, recipes and stored stage outputs."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.api.deps import ServicesDep
from app.components.base import VectorStore
from app.core.config import PipelineConfig, list_recipes, load_recipe
from app.eval.goldsets import GoldSet, GoldSetNotFoundError, load_goldsets
from app.services.documents import DocumentInfo, InvalidUploadError
from app.services.workspaces import DEFAULT_WORKSPACE_ID
from app.storage.artifacts import ArtifactNotFoundError, ArtifactRef

router = APIRouter()

READ_CHUNK = 1024 * 1024


class SampleInfo(BaseModel):
    id: str
    title: str
    domain: str
    description: str
    document: str
    traps: list[str]
    question_count: int
    available: bool
    document_id: str | None = None


class ArtifactPage(BaseModel):
    ref: ArtifactRef
    total: int | None = None
    offset: int = 0
    limit: int | None = None
    data: Any


@router.get("/documents", response_model=list[DocumentInfo], tags=["documents"])
async def list_documents(
    services: ServicesDep, workspace_id: str = DEFAULT_WORKSPACE_ID
) -> list[DocumentInfo]:
    return await services.documents.list_for(workspace_id)


@router.post(
    "/documents",
    response_model=DocumentInfo,
    status_code=status.HTTP_201_CREATED,
    tags=["documents"],
)
async def upload_document(
    services: ServicesDep,
    file: Annotated[UploadFile, File(description="A PDF, Word, PowerPoint, Excel or HTML file")],
    workspace_id: Annotated[str, Form()] = DEFAULT_WORKSPACE_ID,
) -> DocumentInfo:
    limit = services.settings.max_upload_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(READ_CHUNK):  # stop reading as soon as the cap is passed
        data.extend(chunk)
        if len(data) > limit:
            raise InvalidUploadError(
                f"The file is larger than {services.settings.max_upload_mb} MB"
            )
    return await services.documents.add(
        workspace_id=workspace_id, filename=file.filename or "document.pdf", data=bytes(data)
    )


@router.get("/documents/{document_id}", response_model=DocumentInfo, tags=["documents"])
async def get_document(document_id: str, services: ServicesDep) -> DocumentInfo:
    return await services.documents.get(document_id)


@router.get(
    "/documents/{document_id}/file",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}},
    tags=["documents"],
)
async def document_file(document_id: str, services: ServicesDep) -> FileResponse:
    document = await services.documents.get(document_id)
    path = await services.documents.file_path(document_id)
    is_pdf = document.content_type == "application/pdf"
    # Only PDFs open inline; anything else (notably HTML) downloads, so it can't run as a page.
    return FileResponse(
        path,
        media_type=document.content_type if is_pdf else "application/octet-stream",
        filename=document.filename,
        content_disposition_type="inline" if is_pdf else "attachment",
        headers={"X-Content-Type-Options": "nosniff"}
        | ({} if is_pdf else {"Content-Security-Policy": "sandbox"}),
    )


@router.delete(
    "/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["documents"]
)
async def delete_document(document_id: str, services: ServicesDep) -> Response:
    collections = await services.documents.collections(document_id)
    if collections:
        store = services.registry.create("vector_store.chroma", None, services.settings)
        if isinstance(store, VectorStore):
            for name in collections:
                await store.delete(name)
    await services.documents.delete(document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/samples", response_model=list[SampleInfo], tags=["samples"])
async def list_samples(
    services: ServicesDep, workspace_id: str = DEFAULT_WORKSPACE_ID
) -> list[SampleInfo]:
    imported = {d.sample_id: d.id for d in await services.documents.list_for(workspace_id)}
    folder = services.settings.samples_dir / "documents"
    return [
        SampleInfo(
            id=g.id,
            title=g.title,
            domain=g.domain,
            description=g.description,
            document=g.document,
            traps=g.traps,
            question_count=len(g.items),
            available=(folder / g.document).is_file(),
            document_id=imported.get(g.id),
        )
        for g in load_goldsets(services.settings.samples_dir).values()
    ]


@router.post(
    "/samples/{sample_id}/import",
    response_model=DocumentInfo,
    status_code=status.HTTP_201_CREATED,
    tags=["samples"],
)
async def import_sample(
    sample_id: str, services: ServicesDep, workspace_id: str = DEFAULT_WORKSPACE_ID
) -> DocumentInfo:
    goldset = load_goldsets(services.settings.samples_dir).get(sample_id)
    if goldset is None:
        raise GoldSetNotFoundError(sample_id)
    path = services.settings.samples_dir / "documents" / goldset.document
    if not path.is_file():
        raise InvalidUploadError(
            "Sample PDF missing. Run: docker compose exec api python -m scripts.generate_samples"
        )
    return await services.documents.add(
        workspace_id=workspace_id,
        filename=goldset.document,
        data=path.read_bytes(),
        meta={"sample_id": goldset.id},
    )


@router.get("/goldsets/{goldset_id}", response_model=GoldSet, tags=["samples"])
async def get_goldset(goldset_id: str, services: ServicesDep) -> GoldSet:
    goldset = load_goldsets(services.settings.samples_dir).get(goldset_id)
    if goldset is None:
        raise GoldSetNotFoundError(goldset_id)
    return goldset


@router.get("/recipes", response_model=list[PipelineConfig], tags=["recipes"])
async def get_recipes(services: ServicesDep) -> list[PipelineConfig]:
    return list_recipes(services.settings.recipes_dir)


@router.get("/recipes/{name}", response_model=PipelineConfig, tags=["recipes"])
async def get_recipe(name: str, services: ServicesDep) -> PipelineConfig:
    return load_recipe(services.settings.recipes_dir, name)


@router.get("/artifacts/{key}", response_model=ArtifactPage, tags=["artifacts"])
async def get_artifact(
    key: str,
    services: ServicesDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int | None, Query(ge=1, le=1000)] = None,
) -> ArtifactPage:
    """A stored JSON stage output. List payloads (such as chunks) can be paged."""
    ref = await services.artifacts.get_ref(key)
    if ref is None or not ref.path.endswith(".json"):
        raise ArtifactNotFoundError(key)
    payload = await services.artifacts.get_json(key)
    if isinstance(payload, list):
        end = offset + limit if limit else None
        return ArtifactPage(
            ref=ref, total=len(payload), offset=offset, limit=limit, data=payload[offset:end]
        )
    return ArtifactPage(ref=ref, data=payload)
