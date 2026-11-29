"""Base types for pluggable RAG components.

Each algorithm (a parser, a chunker, a reranker…) is one ``Component`` subclass with:

* ``meta`` — what it is and the trade-offs the UI teaches (pros, cons, cost, license, whether data
  leaves the machine), and
* ``Params`` — a Pydantic model whose JSON Schema drives the auto-generated settings form.
"""

from __future__ import annotations

import importlib.util
import os
from enum import StrEnum
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field

from app.settings import Settings


class Stage(StrEnum):
    """Component types. The UI's 12 lab stages map onto one or more of these."""

    PARSER = "parser"
    TRANSFORM = "transform"
    CHUNKER = "chunker"
    ENRICHER = "enricher"
    EMBEDDER = "embedder"
    VECTOR_STORE = "vector_store"
    SPARSE = "sparse"
    QUERY_TRANSFORM = "query_transform"
    RETRIEVER = "retriever"
    RERANKER = "reranker"
    CONTEXT_BUILDER = "context_builder"
    GENERATOR = "generator"
    CITATION = "citation"
    GUARD = "guard"
    EVALUATOR = "evaluator"
    GRAPH = "graph"
    DEMO = "demo"


STAGE_ORDER: dict[Stage, int] = {stage: index for index, stage in enumerate(Stage)}


class LatencyClass(StrEnum):
    INSTANT = "instant"  # < 100 ms
    FAST = "fast"  # < 1 s
    MODERATE = "moderate"  # < 10 s
    SLOW = "slow"  # > 10 s


class CostClass(StrEnum):
    FREE = "free"  # runs locally
    FREE_TIER = "free_tier"  # free allowance on a hosted API
    PAID = "paid"


class Egress(StrEnum):
    """Whether using the component sends document or query text off this machine."""

    LOCAL = "local"
    CLOUD = "cloud"
    PROVIDER_DEPENDENT = "provider_dependent"  # depends on the LLM/embedding provider chosen


class Requirements(BaseModel):
    env_keys: list[str] = Field(
        default_factory=list, description="Environment variables that must be set"
    )
    python_packages: list[str] = Field(default_factory=list, description="Importable module names")


class ComponentMeta(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(description="'<stage>.<name>', e.g. 'parser.pypdf'")
    stage: Stage
    name: str
    summary: str
    version: str = "1"
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    best_for: list[str] = Field(default_factory=list)
    latency: LatencyClass = LatencyClass.FAST
    cost: CostClass = CostClass.FREE
    egress: Egress = Egress.LOCAL
    license: str | None = None
    phase: int = Field(0, description="Roadmap phase that delivers this component")
    tags: list[str] = Field(default_factory=list)
    requires: Requirements = Field(default_factory=Requirements)


class EmptyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Availability(BaseModel):
    available: bool
    reasons: list[str] = Field(default_factory=list)


class Component:
    """Base class for every registered algorithm."""

    meta: ClassVar[ComponentMeta]
    Params: ClassVar[type[BaseModel]] = EmptyParams

    def __init__(self, params: BaseModel, settings: Settings) -> None:
        self.params = params
        self.settings = settings

    @classmethod
    def parse_params(cls, raw: dict[str, Any] | None = None) -> BaseModel:
        return cls.Params.model_validate(raw or {})

    @classmethod
    def availability(cls, settings: Settings) -> Availability:
        reasons: list[str] = []
        for key in cls.meta.requires.env_keys:
            if not os.environ.get(key, "").strip():
                reasons.append(f"Set {key} in .env")
        for package in cls.meta.requires.python_packages:
            if importlib.util.find_spec(package) is None:
                reasons.append(f"Python package '{package}' is not installed")
        if settings.privacy_mode and cls.meta.egress is Egress.CLOUD:
            reasons.append("Privacy mode blocks components that send data to cloud services")
        return Availability(available=not reasons, reasons=reasons)
