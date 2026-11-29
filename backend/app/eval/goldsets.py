"""Golden question sets bundled with the sample documents (samples/goldsets/*.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

ItemType = Literal["factoid", "table", "multi_hop", "unanswerable", "global"]


class GoldItem(BaseModel):
    id: str
    question: str
    type: ItemType
    reference_answer: str
    evidence: list[str] = Field(
        default_factory=list, description="Quotes, as a reader sees them, that answer it"
    )
    key_facts: list[str] = Field(
        default_factory=list, description="Short facts a correct answer must contain"
    )
    page: int | None = None
    trap: str | None = Field(None, description="Why a naive pipeline is expected to fail")

    @property
    def has_evidence(self) -> bool:
        return bool(self.evidence)


class GoldSet(BaseModel):
    id: str
    title: str
    domain: str
    document: str
    description: str
    traps: list[str] = Field(default_factory=list)
    items: list[GoldItem]

    def item(self, item_id: str) -> GoldItem | None:
        return next((i for i in self.items if i.id == item_id), None)


class GoldSetNotFoundError(KeyError):
    def __str__(self) -> str:
        return f"Golden set '{self.args[0]}' not found"


def load_goldsets(samples_dir: Path) -> dict[str, GoldSet]:
    folder = samples_dir / "goldsets"
    if not folder.is_dir():
        return {}
    sets = (
        GoldSet.model_validate(json.loads(path.read_text("utf-8")))
        for path in sorted(folder.glob("*.json"))
    )
    return {s.id: s for s in sets}


def goldset_for_document(samples_dir: Path, filename: str) -> GoldSet | None:
    return next((g for g in load_goldsets(samples_dir).values() if g.document == filename), None)
