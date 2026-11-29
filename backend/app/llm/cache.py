"""Response and embedding caches in a separate SQLite file (safe to delete at any time).

Free tiers allow only hundreds of calls a day, and comparison views repeat identical calls, so
deterministic (temperature-0) responses and every embedding are cached by a content hash.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite
import numpy as np

from app.core.hashing import sha256_bytes, stable_hash

_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_responses (
    key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS embeddings (
    model_key TEXT NOT NULL,
    input_type TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    dims INTEGER NOT NULL,
    vector BLOB NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (model_key, input_type, text_hash)
);
"""


class SqliteCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.executescript(_SCHEMA)
        await self._conn.commit()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Cache is not open")
        return self._conn

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None


def _now() -> str:
    return datetime.now(UTC).isoformat()


class ResponseCache:
    def __init__(self, cache: SqliteCache) -> None:
        self.cache = cache

    @staticmethod
    def make_key(provider: str, model: str, messages: Any, params: dict[str, Any]) -> str:
        return stable_hash(
            {"provider": provider, "model": model, "messages": messages, "params": params}
        )

    async def get(self, key: str) -> dict[str, Any] | None:
        async with self.cache.conn.execute(
            "SELECT response FROM llm_responses WHERE key = ?", (key,)
        ) as cursor:
            row = await cursor.fetchone()
        return json.loads(row[0]) if row else None

    async def put(self, key: str, provider: str, model: str, response: dict[str, Any]) -> None:
        await self.cache.conn.execute(
            "INSERT OR REPLACE INTO llm_responses (key, provider, model, response, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (key, provider, model, json.dumps(response), _now()),
        )
        await self.cache.conn.commit()


class EmbeddingCache:
    def __init__(self, cache: SqliteCache) -> None:
        self.cache = cache

    @staticmethod
    def text_hash(text: str) -> str:
        return sha256_bytes(text.encode("utf-8"))

    async def get_many(
        self, model_key: str, input_type: str, texts: Sequence[str]
    ) -> list[np.ndarray | None]:
        hashes = [self.text_hash(t) for t in texts]
        found: dict[str, np.ndarray] = {}
        # SQLite limits bound parameters per statement, so look up in batches.
        for start in range(0, len(hashes), 500):
            batch = hashes[start : start + 500]
            placeholders = ",".join("?" * len(batch))
            async with self.cache.conn.execute(
                f"SELECT text_hash, vector FROM embeddings WHERE model_key = ? AND input_type = ? "
                f"AND text_hash IN ({placeholders})",
                (model_key, input_type, *batch),
            ) as cursor:
                async for text_hash, blob in cursor:
                    found[text_hash] = np.frombuffer(blob, dtype=np.float32).copy()
        return [found.get(h) for h in hashes]

    async def put_many(
        self, model_key: str, input_type: str, texts: Sequence[str], vectors: np.ndarray
    ) -> None:
        if len(texts) != len(vectors):
            raise ValueError("texts and vectors must have the same length")
        matrix = np.asarray(vectors, dtype=np.float32)
        now = _now()
        rows = [
            (
                model_key,
                input_type,
                self.text_hash(text),
                int(vector.shape[0]),
                vector.tobytes(),
                now,
            )
            for text, vector in zip(texts, matrix, strict=True)
        ]
        await self.cache.conn.executemany(
            "INSERT OR REPLACE INTO embeddings "
            "(model_key, input_type, text_hash, dims, vector, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
        await self.cache.conn.commit()
