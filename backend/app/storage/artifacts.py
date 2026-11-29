"""Content-addressed store for stage outputs (parsed documents, chunks, embeddings…).

An artifact's key is a hash of everything that produced it: the upstream artifact key, the
component id and version, and its parameters. Changing one setting therefore produces a new key
for that stage and every stage after it, while unchanged upstream work is reused from disk.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import anyio
from pydantic import BaseModel, ConfigDict

from app.core.hashing import json_default, stable_hash
from app.storage.db import Database
from app.storage.models import Artifact
from app.storage.types import utcnow

PAYLOAD_FILENAME = "payload.json"


class ArtifactNotFoundError(KeyError):
    pass


class ArtifactRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    kind: str
    component_id: str | None
    upstream_key: str | None
    params: dict[str, Any]
    path: str
    size_bytes: int
    meta: dict[str, Any]
    created_at: datetime


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class ArtifactStore:
    def __init__(self, root: Path, db: Database) -> None:
        self.root = root
        self.db = db

    @staticmethod
    def make_key(
        *,
        kind: str,
        component_id: str,
        params: Mapping[str, Any],
        upstream_key: str | None,
        version: str,
    ) -> str:
        return stable_hash(
            {
                "kind": kind,
                "component_id": component_id,
                "version": version,
                "params": dict(params),
                "upstream_key": upstream_key,
            }
        )

    def directory(self, kind: str, key: str) -> Path:
        return self.root / kind / key[:2] / key

    async def get_ref(self, key: str) -> ArtifactRef | None:
        async with self.db.session() as session:
            row = await session.get(Artifact, key)
            return ArtifactRef.model_validate(row) if row else None

    async def exists(self, key: str) -> bool:
        ref = await self.get_ref(key)
        return ref is not None and (self.root / ref.path).is_file()

    async def put_json(
        self,
        *,
        key: str,
        kind: str,
        payload: Any,
        component_id: str | None = None,
        upstream_key: str | None = None,
        params: Mapping[str, Any] | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> ArtifactRef:
        data = json.dumps(payload, ensure_ascii=False, default=json_default).encode("utf-8")
        return await self.put_bytes(
            key=key,
            kind=kind,
            filename=PAYLOAD_FILENAME,
            data=data,
            component_id=component_id,
            upstream_key=upstream_key,
            params=params,
            meta=meta,
        )

    async def put_bytes(
        self,
        *,
        key: str,
        kind: str,
        filename: str,
        data: bytes,
        component_id: str | None = None,
        upstream_key: str | None = None,
        params: Mapping[str, Any] | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> ArtifactRef:
        target = self.directory(kind, key) / filename
        await anyio.to_thread.run_sync(_atomic_write, target, data)
        rel_path = str(target.relative_to(self.root))
        async with self.db.session() as session:
            row = await session.get(Artifact, key)
            if row is None:
                row = Artifact(key=key, kind=kind, path=rel_path)
                session.add(row)
            row.kind = kind
            row.component_id = component_id
            row.upstream_key = upstream_key
            row.params = dict(params or {})
            row.path = rel_path
            row.size_bytes = len(data)
            row.meta = dict(meta or {})
            row.created_at = utcnow()
            await session.commit()
            return ArtifactRef.model_validate(row)

    async def get_bytes(self, key: str) -> bytes:
        ref = await self.get_ref(key)
        if ref is None:
            raise ArtifactNotFoundError(key)
        path = self.root / ref.path
        if not path.is_file():
            raise ArtifactNotFoundError(key)
        return await anyio.to_thread.run_sync(path.read_bytes)

    async def get_json(self, key: str) -> Any:
        return json.loads(await self.get_bytes(key))
