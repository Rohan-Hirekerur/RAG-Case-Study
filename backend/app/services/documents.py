"""Uploaded documents: validation, de-duplication, storage on disk, and ingest bookkeeping."""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import anyio
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.hashing import sha256_bytes
from app.core.ids import new_id
from app.settings import Settings
from app.storage.db import Database
from app.storage.models import Document
from app.storage.types import utcnow

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"


class DocumentNotFoundError(KeyError):
    def __str__(self) -> str:
        return f"Document '{self.args[0]}' not found"


class InvalidUploadError(ValueError):
    pass


class IngestSummary(BaseModel):
    run_id: str | None = None
    index_key: str
    collection: str
    chunks: int
    recipe: str
    finished_at: datetime


class DocumentInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    filename: str
    content_type: str
    sha256: str
    size_bytes: int
    page_count: int | None
    created_at: datetime
    sample_id: str | None = Field(None, description="Golden set id for bundled samples")
    last_ingest: IngestSummary | None = None


def _info(row: Document) -> DocumentInfo:
    meta = row.meta or {}
    last = meta.get("ingests", {}).get(meta.get("last_ingest", ""))
    return DocumentInfo(
        id=row.id,
        workspace_id=row.workspace_id,
        filename=row.filename,
        content_type=row.content_type,
        sha256=row.sha256,
        size_bytes=row.size_bytes,
        page_count=row.page_count,
        created_at=row.created_at,
        sample_id=meta.get("sample_id"),
        last_ingest=IngestSummary.model_validate(last) if last else None,
    )


def safe_filename(name: str) -> str:
    """Keep only the base name, without control characters, at most 200 characters."""
    base = Path(name.replace("\\", "/")).name
    base = "".join(ch for ch in unicodedata.normalize("NFC", base) if ch.isprintable())
    base = re.sub(r"\s+", " ", base).strip(" .")
    return (base or "document.pdf")[:200]


CONTENT_TYPES: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "html": "text/html",
}
_OFFICE_PARTS = {
    "docx": "word/document.xml",
    "pptx": "ppt/presentation.xml",
    "xlsx": "xl/workbook.xml",
}
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024


def format_of(content_type: str) -> str:
    """'pdf', 'docx', … for a stored content type."""
    return next((fmt for fmt, ct in CONTENT_TYPES.items() if ct == content_type), "pdf")


class UploadCheck(BaseModel):
    format: str
    content_type: str
    pages: int


def inspect_pdf(data: bytes, max_pages: int) -> int:
    """Return the page count, or raise InvalidUploadError for anything we refuse to process."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise InvalidUploadError("Encrypted PDFs are not supported")
        pages = len(reader.pages)
    except PdfReadError as exc:
        raise InvalidUploadError(f"The PDF could not be read: {exc}") from exc
    if pages == 0:
        raise InvalidUploadError("The PDF has no pages")
    if pages > max_pages:
        raise InvalidUploadError(f"The PDF has {pages} pages; the limit is {max_pages}")
    return pages


def _inspect_office(data: bytes) -> tuple[str, int]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise InvalidUploadError("The file is not a valid Office document") from exc
    with archive:
        infos = archive.infolist()
        names = {info.filename for info in infos}
        if sum(info.file_size for info in infos) > MAX_UNZIPPED_BYTES:
            raise InvalidUploadError("The document expands to more than 200 MB when unzipped")
        if any(name.lower().endswith("vbaproject.bin") for name in names):
            raise InvalidUploadError("Documents with macros are not accepted")
        for fmt, part in _OFFICE_PARTS.items():
            if part in names:
                slides = sum(bool(_SLIDE_PART.fullmatch(n)) for n in names)
                return fmt, max(slides, 1) if fmt == "pptx" else 1
    raise InvalidUploadError("Only Word (.docx), PowerPoint (.pptx) and Excel (.xlsx) zips")


_SLIDE_PART = re.compile(r"ppt/slides/slide\d+\.xml")


def _looks_like_html(data: bytes, filename: str) -> bool:
    if not filename.lower().endswith((".html", ".htm")):
        return False
    try:
        head = data[:4096].decode("utf-8").lower()
    except UnicodeDecodeError:
        return False
    return any(tag in head for tag in ("<!doctype html", "<html", "<body", "<head"))


def inspect_upload(data: bytes, filename: str, max_pages: int) -> UploadCheck:
    """Identify the format by content (not by name alone) and refuse anything unsafe."""
    if data.startswith(PDF_MAGIC):
        fmt, pages = "pdf", inspect_pdf(data, max_pages)
    elif data.startswith(ZIP_MAGIC):
        fmt, pages = _inspect_office(data)
    elif _looks_like_html(data, filename):
        fmt, pages = "html", 1
    else:
        raise InvalidUploadError(
            "Unsupported file. Upload a PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx) "
            "or HTML file."
        )
    if pages > max_pages:
        raise InvalidUploadError(f"The document has {pages} pages; the limit is {max_pages}")
    return UploadCheck(format=fmt, content_type=CONTENT_TYPES[fmt], pages=pages)


class DocumentService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def _path(self, sha256: str, fmt: str = "pdf") -> Path:
        return self.settings.uploads_dir / sha256[:2] / f"{sha256}.{fmt}"

    async def add(
        self,
        *,
        workspace_id: str,
        filename: str,
        data: bytes,
        meta: dict[str, Any] | None = None,
    ) -> DocumentInfo:
        limit = self.settings.max_upload_mb * 1024 * 1024
        if not data:
            raise InvalidUploadError("The file is empty")
        if len(data) > limit:
            raise InvalidUploadError(f"The file is larger than {self.settings.max_upload_mb} MB")
        check = await anyio.to_thread.run_sync(
            inspect_upload, data, filename, self.settings.max_upload_pages
        )
        digest = sha256_bytes(data)

        async with self.db.session() as session:
            existing = await session.scalar(
                select(Document).where(
                    Document.workspace_id == workspace_id, Document.sha256 == digest
                )
            )
            if existing is not None:
                return _info(existing)

        path = self._path(digest, check.format)
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            await anyio.to_thread.run_sync(path.write_bytes, data)
        row = Document(
            id=new_id("doc"),
            workspace_id=workspace_id,
            filename=safe_filename(filename),
            content_type=check.content_type,
            sha256=digest,
            size_bytes=len(data),
            page_count=check.pages,
            storage_path=str(path.relative_to(self.settings.uploads_dir)),
            meta=dict(meta or {}),
            created_at=utcnow(),
        )
        async with self.db.session() as session:
            session.add(row)
            await session.commit()
            return _info(row)

    async def _row(self, document_id: str) -> Document:
        async with self.db.session() as session:
            row = await session.get(Document, document_id)
            if row is None:
                raise DocumentNotFoundError(document_id)
            return row

    async def get(self, document_id: str) -> DocumentInfo:
        return _info(await self._row(document_id))

    async def list_for(self, workspace_id: str) -> list[DocumentInfo]:
        async with self.db.session() as session:
            rows = await session.scalars(
                select(Document)
                .where(Document.workspace_id == workspace_id)
                .order_by(Document.created_at.desc())
            )
            return [_info(row) for row in rows]

    async def file_path(self, document_id: str) -> Path:
        row = await self._row(document_id)
        path = self.settings.uploads_dir / row.storage_path
        if not path.is_file():
            raise DocumentNotFoundError(document_id)
        return path

    async def read_bytes(self, document_id: str) -> bytes:
        return await anyio.to_thread.run_sync((await self.file_path(document_id)).read_bytes)

    async def collections(self, document_id: str) -> list[str]:
        row = await self._row(document_id)
        return sorted({i["collection"] for i in (row.meta or {}).get("ingests", {}).values()})

    async def record_ingest(self, document_id: str, summary: IngestSummary) -> None:
        async with self.db.session() as session:
            row = await session.get(Document, document_id)
            if row is None:
                raise DocumentNotFoundError(document_id)
            meta = dict(row.meta or {})
            ingests = dict(meta.get("ingests", {}))
            ingests[summary.index_key] = summary.model_dump(mode="json")
            meta["ingests"] = ingests
            meta["last_ingest"] = summary.index_key
            row.meta = meta  # reassign so SQLAlchemy sees the JSON change
            await session.commit()

    async def delete(self, document_id: str) -> None:
        async with self.db.session() as session:
            row = await session.get(Document, document_id)
            if row is None:
                raise DocumentNotFoundError(document_id)
            sha, storage_path = row.sha256, row.storage_path
            await session.delete(row)
            await session.commit()
            remaining = await session.scalar(
                select(func.count()).select_from(Document).where(Document.sha256 == sha)
            )
        if not remaining:
            (self.settings.uploads_dir / storage_path).unlink(missing_ok=True)
