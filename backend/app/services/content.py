"""Serve the case-study Markdown content (Learn tabs, scenarios, glossary)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import frontmatter
from pydantic import BaseModel, Field


class ContentNotFoundError(KeyError):
    def __init__(self, path: str) -> None:
        super().__init__(path)
        self.path = path

    def __str__(self) -> str:
        return f"Content '{self.path}' not found"


class ContentEntry(BaseModel):
    path: str = Field(description="Path relative to the content folder, without '.md'")
    title: str
    summary: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class ContentDoc(ContentEntry):
    body: str


def _json_safe(meta: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(meta, default=str))


def _title_from(body: str, fallback: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


class ContentService:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _resolve(self, rel_path: str) -> Path:
        cleaned = rel_path.strip().strip("/")
        if not cleaned:
            raise ContentNotFoundError(rel_path)
        if not cleaned.endswith(".md"):
            cleaned += ".md"
        root = self.root.resolve()
        candidate = (root / cleaned).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise ContentNotFoundError(rel_path)
        return candidate

    def _entry_path(self, file: Path) -> str:
        return file.resolve().relative_to(self.root.resolve()).with_suffix("").as_posix()

    def get(self, rel_path: str) -> ContentDoc:
        file = self._resolve(rel_path)
        post = frontmatter.load(file)
        meta = _json_safe(dict(post.metadata))
        return ContentDoc(
            path=self._entry_path(file),
            title=str(meta.get("title") or _title_from(post.content, file.stem)),
            summary=meta.get("summary"),
            meta=meta,
            body=post.content,
        )

    def list(self) -> list[ContentEntry]:
        if not self.root.is_dir():
            return []
        entries = []
        for file in sorted(self.root.rglob("*.md")):
            post = frontmatter.load(file)
            meta = _json_safe(dict(post.metadata))
            entries.append(
                ContentEntry(
                    path=self._entry_path(file),
                    title=str(meta.get("title") or _title_from(post.content, file.stem)),
                    summary=meta.get("summary"),
                    meta=meta,
                )
            )
        return entries
