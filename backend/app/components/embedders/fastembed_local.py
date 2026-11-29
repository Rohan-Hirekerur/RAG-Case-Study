"""Local ONNX embeddings through FastEmbed (no PyTorch, CPU friendly)."""

from __future__ import annotations

import threading
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Embedder, EmbeddingInfo
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

# model id → (dimensions, max input tokens)
MODELS: dict[str, tuple[int, int]] = {
    "BAAI/bge-small-en-v1.5": (384, 512),
}

_models: dict[str, Any] = {}
_lock = threading.Lock()


def _load(model_name: str, cache_dir: str | None) -> Any:
    """Load once per process; later phases move this into the local model manager (LRU)."""
    with _lock:
        model = _models.get(model_name)
        if model is None:
            from fastembed import TextEmbedding

            model = TextEmbedding(model_name=model_name, cache_dir=cache_dir, threads=2)
            _models[model_name] = model
        return model


class FastEmbedParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: Literal["BAAI/bge-small-en-v1.5"] = Field(
        "BAAI/bge-small-en-v1.5",
        description="Embedding model (more arrive in the Phase 4 Embedding lab)",
    )
    use_query_prefix: bool = Field(
        True,
        description=(
            "Prepend bge's instruction to queries (not documents), as the model was trained"
        ),
    )
    batch_size: int = Field(32, ge=1, le=256, description="Texts embedded per batch")


@register_component
class FastEmbedEmbedder(Embedder):
    meta = ComponentMeta(
        id="embedder.fastembed",
        stage=Stage.EMBEDDER,
        name="bge-small-en v1.5 (FastEmbed, local)",
        summary=(
            "A small 384-dimension English embedding model run locally with ONNX Runtime. "
            "Text never leaves the machine."
        ),
        pros=[
            "Free, private and fast on CPU (about 67 MB quantised)",
            "Strong retrieval quality for its size",
            "Embeddings are cached, so re-ingesting is instant",
        ],
        cons=[
            "English only",
            "Truncates input after 512 tokens, silently dropping the rest of long chunks",
            "Lower quality than larger or hosted models on hard queries",
        ],
        best_for=["Local baselines", "Privacy-sensitive documents"],
        latency=LatencyClass.FAST,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT (model) · Apache-2.0 (FastEmbed)",
        phase=1,
        tags=["baseline", "local", "dense"],
        requires={"python_packages": ["fastembed"]},
    )
    Params = FastEmbedParams

    @property
    def _p(self) -> FastEmbedParams:
        return FastEmbedParams.model_validate(self.params.model_dump())

    def info(self) -> EmbeddingInfo:
        params = self._p
        dims, max_tokens = MODELS[params.model]
        query_prefix = BGE_QUERY_PREFIX if params.use_query_prefix else ""
        return EmbeddingInfo(
            model_key=f"fastembed:{params.model}:v{self.meta.version}",
            model=params.model,
            dims=dims,
            max_tokens=max_tokens,
            query_prefix=query_prefix,
        )

    def _embed_sync(self, texts: list[str]) -> np.ndarray:
        params = self._p
        if not texts:
            return np.zeros((0, MODELS[params.model][0]), dtype=np.float32)
        cache_dir = str(self.settings.model_cache_dir / "fastembed")
        model = _load(params.model, cache_dir)
        vectors = list(model.embed(texts, batch_size=params.batch_size))
        return np.asarray(vectors, dtype=np.float32)
