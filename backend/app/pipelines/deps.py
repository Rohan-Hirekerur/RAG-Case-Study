"""What pipeline graphs need from the application, gathered in one place."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar

from app.components.base import Embedder, VectorStore
from app.core.config import IngestConfig, Slot
from app.core.hashing import stable_hash
from app.llm.cache import EmbeddingCache
from app.llm.gateway import LLMGateway
from app.registry import Component, ComponentRegistry
from app.services.documents import DocumentService
from app.settings import Settings
from app.storage.artifacts import ArtifactStore

C = TypeVar("C", bound=Component)


@dataclass
class PipelineDeps:
    settings: Settings
    registry: ComponentRegistry
    artifacts: ArtifactStore
    documents: DocumentService
    embedding_cache: EmbeddingCache | None
    gateway: LLMGateway

    def create(self, slot: Slot, expected: type[C]) -> C:
        """Instantiate a slot's component. Tests override this to swap in fakes."""
        component = self.registry.create(slot.id, slot.params, self.settings)
        if not isinstance(component, expected):
            raise TypeError(f"'{slot.id}' is not a {expected.__name__}")
        return component

    def version(self, slot: Slot) -> str:
        return self.registry.get(slot.id).meta.version


@dataclass(frozen=True)
class IngestKeys:
    """Content-derived cache keys for each ingestion stage, plus the vector collection name."""

    parse: str
    chunk: str
    embed: str
    index: str
    transforms: tuple[str, ...] = ()
    enrich: tuple[str, ...] = ()

    @property
    def parsed(self) -> str:
        """Key of the document the chunker sees: after the last transform, if any."""
        return self.transforms[-1] if self.transforms else self.parse

    @property
    def chunked(self) -> str:
        """Key of the chunks the embedder sees: after the last enricher, if any."""
        return self.enrich[-1] if self.enrich else self.chunk

    @property
    def collection(self) -> str:
        return f"rag_{self.index[:40]}"


def ingest_keys(deps: PipelineDeps, sha256: str, config: IngestConfig) -> IngestKeys:
    make = deps.artifacts.make_key
    parse = make(
        kind="parsed",
        component_id=config.parser.id,
        params=config.parser.params,
        upstream_key=sha256,
        version=deps.version(config.parser),
    )
    transforms = transform_keys(deps, parse, config.transforms)
    chunk = make(
        kind="chunks",
        component_id=config.chunker.id,
        params=config.chunker.params,
        upstream_key=transforms[-1] if transforms else parse,
        version=deps.version(config.chunker),
    )
    enrich = enrich_keys(deps, chunk, config.enrichers)
    embed = make(
        kind="embeddings",
        component_id=config.embedder.id,
        params=config.embedder.params,
        upstream_key=enrich[-1] if enrich else chunk,
        version=deps.version(config.embedder),
    )
    index = make(
        kind="index",
        component_id=config.store.id,
        params=config.store.params,
        upstream_key=embed,
        version=deps.version(config.store),
    )
    return IngestKeys(
        parse=parse,
        chunk=chunk,
        embed=embed,
        index=index,
        transforms=transforms,
        enrich=enrich,
    )


def parse_keys(deps: PipelineDeps, sha256: str, parser: Slot, transforms: list[Slot]) -> list[str]:
    """Keys of the parsed document and of each transform's output, in order."""
    parse = deps.artifacts.make_key(
        kind="parsed",
        component_id=parser.id,
        params=parser.params,
        upstream_key=sha256,
        version=deps.version(parser),
    )
    return [parse, *transform_keys(deps, parse, transforms)]


def transform_keys(deps: PipelineDeps, upstream: str, transforms: list[Slot]) -> tuple[str, ...]:
    keys: list[str] = []
    for slot in transforms:
        upstream = deps.artifacts.make_key(
            kind="parsed",
            component_id=slot.id,
            params=slot.params,
            upstream_key=upstream,
            version=deps.version(slot),
        )
        keys.append(upstream)
    return tuple(keys)


def chunk_keys(
    deps: PipelineDeps, parsed_key: str, chunker: Slot, enrichers: list[Slot]
) -> list[str]:
    """Keys of the chunker's output and of each enricher's output, in order."""
    chunk = deps.artifacts.make_key(
        kind="chunks",
        component_id=chunker.id,
        params=chunker.params,
        upstream_key=parsed_key,
        version=deps.version(chunker),
    )
    return [chunk, *enrich_keys(deps, chunk, enrichers)]


def enrich_keys(deps: PipelineDeps, upstream: str, enrichers: list[Slot]) -> tuple[str, ...]:
    keys: list[str] = []
    for slot in enrichers:
        upstream = deps.artifacts.make_key(
            kind="chunks",
            component_id=slot.id,
            params=slot.params,
            upstream_key=upstream,
            version=deps.version(slot),
        )
        keys.append(upstream)
    return tuple(keys)


def query_embedder_and_store(
    deps: PipelineDeps, config: IngestConfig
) -> tuple[Embedder, VectorStore]:
    """Queries must be embedded with the same model, and searched in the same store, as ingest."""
    return deps.create(config.embedder, Embedder), deps.create(config.store, VectorStore)


def config_hash(config: IngestConfig) -> str:
    return stable_hash(config.model_dump(mode="json"))[:12]
