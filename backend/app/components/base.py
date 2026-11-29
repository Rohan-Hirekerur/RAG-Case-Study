"""Stage interfaces. Each registered algorithm subclasses one of these.

Components stay framework-agnostic: they take plain inputs and return plain models, so LangGraph
nodes, scripts and tests can all call them directly. Heavy CPU work is synchronous and the
pipelines run it in a worker thread; network work is async.
"""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, ClassVar, Literal

import numpy as np
from pydantic import BaseModel, Field

from app.core.documents import Chunk, ParsedDocument, RetrievedChunk
from app.llm.cache import EmbeddingCache
from app.registry import Component

InputType = Literal["query", "document"]
TokenCallback = Callable[[str], Awaitable[None]]


ProgressCallback = Callable[[int, int, str], Awaitable[None]]


class ParseContext(BaseModel):
    """What a parser may use beyond the file: the LLM gateway and a progress reporter."""

    model_config = {"arbitrary_types_allowed": True}

    gateway: Any = None
    progress: Any = None  # ProgressCallback

    async def report(self, current: int, total: int, message: str) -> None:
        if self.progress is not None:
            await self.progress(current, total, message)


class Parser(Component):
    #: File types this parser reads (lower-case extensions without the dot).
    formats: ClassVar[frozenset[str]] = frozenset({"pdf"})

    @abstractmethod
    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        """Parse in a worker thread (CPU-bound). Network-bound parsers override ``aparse``."""

    async def aparse(
        self, data: bytes, filename: str, context: ParseContext | None = None
    ) -> ParsedDocument:
        """What pipelines call. The default runs ``parse`` in a worker thread.

        ``meta["compute_s"]`` is the time spent parsing, excluding any wait for the CPU slot,
        so seconds per page stays honest when two runs are queued together.
        """
        import anyio

        return await anyio.to_thread.run_sync(
            _timed, self.parse, data, filename, limiter=_cpu_limiter()
        )


class Transform(Component):
    """Post-processing between parsing and chunking: rewrite, drop or enrich elements."""

    @abstractmethod
    def transform(self, document: ParsedDocument, data: bytes) -> ParsedDocument:
        """CPU-bound transforms implement this; ``data`` is the original file."""

    async def atransform(
        self, document: ParsedDocument, data: bytes, context: ParseContext | None = None
    ) -> ParsedDocument:
        import anyio

        return await anyio.to_thread.run_sync(
            _timed, self.transform, document, data, limiter=_cpu_limiter()
        )


class Chunker(Component):
    """Splits a parsed document into chunks whose spans point back into its canonical text.

    ``start``/``end`` cover the part that is embedded and retrieved. ``text`` (what the LLM
    sees) is usually that same span, but small-to-big chunkers widen it to a parent or a
    window of sentences, recorded in ``meta["window"]``.
    """

    #: Set by chunkers that can show how they decided, e.g. the semantic distance curve.
    last_trace: dict[str, Any] | None = None

    @abstractmethod
    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        """CPU-bound chunkers implement this; network-bound ones override ``achunk``."""

    async def achunk(
        self, document: ParsedDocument, context: ParseContext | None = None
    ) -> list[Chunk]:
        import anyio

        return await anyio.to_thread.run_sync(self.chunk, document, limiter=_cpu_limiter())


class Enricher(Component):
    """Adds information to chunks after chunking, usually to ``embed_text`` only.

    Each enricher records what it added in ``chunk.meta["enrichment"][<its id>]`` so the UI can
    show the difference between ``text`` and ``embed_text``.
    """

    @abstractmethod
    async def enrich(
        self, chunks: list[Chunk], document: ParsedDocument, context: ParseContext
    ) -> list[Chunk]: ...


class EmbeddingInfo(BaseModel):
    model_key: str = Field(description="Cache key for this model and its settings")
    model: str
    dims: int
    max_tokens: int | None = None
    query_prefix: str = ""
    document_prefix: str = ""


class EmbedStats(BaseModel):
    count: int
    cached: int
    computed: int
    duration_ms: float


class Embedder(Component):
    @abstractmethod
    def info(self) -> EmbeddingInfo: ...

    @abstractmethod
    def _embed_sync(self, texts: list[str]) -> np.ndarray:
        """Embed already-prefixed texts; returns float32 (n, dims). Called in a worker thread."""

    def prefixed(self, texts: Sequence[str], input_type: InputType) -> list[str]:
        info = self.info()
        prefix = info.query_prefix if input_type == "query" else info.document_prefix
        return [prefix + text for text in texts]

    async def embed(
        self,
        texts: Sequence[str],
        input_type: InputType,
        cache: EmbeddingCache | None = None,
    ) -> tuple[np.ndarray, EmbedStats]:
        """Embed texts, reusing cached vectors (keyed by model, input type and text)."""
        import time

        import anyio

        started = time.perf_counter()
        inputs = self.prefixed(texts, input_type)
        info = self.info()
        found: list[np.ndarray | None] = (
            await cache.get_many(info.model_key, input_type, inputs)
            if cache
            else [None] * len(inputs)
        )
        missing = [i for i, vec in enumerate(found) if vec is None]
        if missing:
            computed = await anyio.to_thread.run_sync(
                self._embed_sync, [inputs[i] for i in missing], limiter=_cpu_limiter()
            )
            if cache:
                await cache.put_many(
                    info.model_key, input_type, [inputs[i] for i in missing], computed
                )
            for row, i in enumerate(missing):
                found[i] = computed[row]
        matrix = (
            np.vstack([v for v in found if v is not None]).astype(np.float32)
            if inputs
            else np.zeros((0, info.dims), dtype=np.float32)
        )
        stats = EmbedStats(
            count=len(inputs),
            cached=len(inputs) - len(missing),
            computed=len(missing),
            duration_ms=round((time.perf_counter() - started) * 1000, 1),
        )
        return matrix, stats


_LIMITER: Any = None


def _timed(work: Callable[..., ParsedDocument], *args: Any) -> ParsedDocument:
    import time

    started = time.perf_counter()
    document = work(*args)
    document.meta["compute_s"] = round(time.perf_counter() - started, 3)
    return document


def _cpu_limiter() -> Any:
    """One CPU-heavy model call at a time: the Docker VM is small and shared with Ollama."""
    global _LIMITER
    if _LIMITER is None:
        import anyio

        _LIMITER = anyio.CapacityLimiter(1)
    return _LIMITER


class SearchHit(BaseModel):
    id: str
    distance: float
    score: float
    document: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class VectorStore(Component):
    @abstractmethod
    async def upsert(
        self, collection: str, chunks: Sequence[Chunk], vectors: np.ndarray
    ) -> int: ...

    @abstractmethod
    async def search(self, collection: str, vector: np.ndarray, k: int) -> list[SearchHit]: ...

    @abstractmethod
    async def count(self, collection: str) -> int:
        """Number of vectors in the collection, or 0 if it doesn't exist."""

    @abstractmethod
    async def delete(self, collection: str) -> None: ...


class RetrievalResult(BaseModel):
    hits: list[RetrievedChunk]
    query_text: str = Field(description="Exactly what was embedded (with any prefix)")
    query_vector_preview: list[float] = Field(default_factory=list)
    embed_ms: float = 0
    search_ms: float = 0


class Retriever(Component):
    @abstractmethod
    async def retrieve(
        self,
        query: str,
        *,
        embedder: Embedder,
        store: VectorStore,
        collection: str,
        cache: EmbeddingCache | None = None,
    ) -> RetrievalResult: ...


class ContextItem(BaseModel):
    number: int = Field(ge=1, description="The [n] the LLM uses to cite this source")
    chunk_id: str
    pages: list[int]
    tokens: int
    text: str


class ContextResult(BaseModel):
    text: str
    items: list[ContextItem]
    dropped: list[str] = Field(default_factory=list, description="Chunk ids over the budget")
    tokens: int
    budget: int


class ContextBuilder(Component):
    @abstractmethod
    def build(self, question: str, hits: Sequence[RetrievedChunk]) -> ContextResult: ...


class GenerationResult(BaseModel):
    text: str
    provider: str
    model: str
    latency_ms: float
    ttft_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached: bool = False
    messages: list[dict[str, str]] = Field(default_factory=list)
    reasoning: str = Field("", description="The model's reasoning, when it was asked to show it")
    finish_reason: str | None = None
    hit_token_limit: bool = Field(False, description="Stopped because max_tokens ran out")


class Citation(BaseModel):
    number: int
    chunk_id: str | None
    pages: list[int] = Field(default_factory=list)
    valid: bool
    occurrences: int = 1


class CitationResult(BaseModel):
    citations: list[Citation]
    invalid_numbers: list[int] = Field(default_factory=list)
    sentences: int
    cited_sentences: int
    abstained: bool = False

    @property
    def coverage(self) -> float:
        return self.cited_sentences / self.sentences if self.sentences else 0.0


class CitationStrategy(Component):
    @abstractmethod
    def instructions(self) -> str:
        """Text added to the prompt telling the model how to cite."""

    @abstractmethod
    def postprocess(self, answer: str, context: ContextResult) -> CitationResult: ...
