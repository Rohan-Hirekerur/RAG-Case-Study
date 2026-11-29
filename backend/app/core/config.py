"""Pipeline configuration: which component fills each slot, with which parameters.

Saved configurations are recipes (``recipes/*.yaml``). Every slot is validated against the
registry and its parameters are expanded to the full set of defaults, so two configs that mean
the same thing produce the same cache keys.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.registry import ComponentRegistry, Stage


class Slot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    params: dict[str, Any] = Field(default_factory=dict)


class IngestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parser: Slot = Slot(id="parser.pypdf")
    transforms: list[Slot] = Field(
        default_factory=list, description="Applied in order after parsing, before chunking"
    )
    chunker: Slot = Slot(id="chunker.recursive")
    enrichers: list[Slot] = Field(
        default_factory=list, description="Applied in order to the chunks, before embedding"
    )
    embedder: Slot = Slot(id="embedder.fastembed")
    store: Slot = Slot(id="vector_store.chroma")


class QueryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rag_type: Literal["naive"] = "naive"
    retriever: Slot = Slot(id="retriever.dense")
    context: Slot = Slot(id="context_builder.simple")
    generator: Slot = Slot(id="generator.llm")
    citation: Slot = Slot(id="citation.inline")


class PipelineConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = "naive"
    title: str = "Naive RAG"
    description: str = ""
    ingest: IngestConfig = IngestConfig()
    query: QueryConfig = QueryConfig()


SLOT_STAGES: dict[str, Stage] = {
    "parser": Stage.PARSER,
    "chunker": Stage.CHUNKER,
    "embedder": Stage.EMBEDDER,
    "store": Stage.VECTOR_STORE,
    "retriever": Stage.RETRIEVER,
    "context": Stage.CONTEXT_BUILDER,
    "generator": Stage.GENERATOR,
    "citation": Stage.CITATION,
}


class RecipeNotFoundError(KeyError):
    def __str__(self) -> str:
        return f"Recipe '{self.args[0]}' not found"


class InvalidConfigError(ValueError):
    pass


def _slots(config: PipelineConfig) -> dict[str, tuple[BaseModel, str]]:
    return {
        **{
            name: (config.ingest, name)
            for name in IngestConfig.model_fields
            if name not in ("transforms", "enrichers")
        },
        **{name: (config.query, name) for name in QueryConfig.model_fields if name != "rag_type"},
    }


def apply_overrides(config: PipelineConfig, overrides: dict[str, dict[str, Any]]) -> PipelineConfig:
    """Merge parameter overrides into named slots, e.g. ``{"retriever": {"top_k": 8}}``."""
    result = config.model_copy(deep=True)
    slots = _slots(result)
    for name, params in overrides.items():
        if name not in slots:
            raise InvalidConfigError(f"Unknown slot '{name}'")
        holder, field = slots[name]
        slot: Slot = getattr(holder, field)
        setattr(holder, field, Slot(id=slot.id, params={**slot.params, **params}))
    return result


def normalize_config(config: PipelineConfig, registry: ComponentRegistry) -> PipelineConfig:
    """Check every slot holds a component of the right stage and fill in default parameters."""
    result = config.model_copy(deep=True)
    for name, (holder, field) in _slots(result).items():
        slot: Slot = getattr(holder, field)
        cls = registry.get(slot.id)
        if cls.meta.stage is not SLOT_STAGES[name]:
            raise InvalidConfigError(
                f"Slot '{name}' needs a {SLOT_STAGES[name].value} component, not '{slot.id}'"
            )
        params = cls.parse_params(slot.params).model_dump(mode="json")
        setattr(holder, field, Slot(id=slot.id, params=params))
    result.ingest.transforms = [normalize_transform(t, registry) for t in result.ingest.transforms]
    result.ingest.enrichers = [normalize_enricher(e, registry) for e in result.ingest.enrichers]
    return result


def normalize_slot(slot: Slot, registry: ComponentRegistry, stage: Stage) -> Slot:
    """Check the slot holds a component of ``stage`` and fill in its default parameters."""
    cls = registry.get(slot.id)
    if cls.meta.stage is not stage:
        name = stage.value.replace("_", " ")
        article = "an" if name[0] in "aeiou" else "a"
        raise InvalidConfigError(f"'{slot.id}' is not {article} {name}")
    return Slot(id=slot.id, params=cls.parse_params(slot.params).model_dump(mode="json"))


def normalize_transform(slot: Slot, registry: ComponentRegistry) -> Slot:
    return normalize_slot(slot, registry, Stage.TRANSFORM)


def normalize_enricher(slot: Slot, registry: ComponentRegistry) -> Slot:
    return normalize_slot(slot, registry, Stage.ENRICHER)


def list_recipes(recipes_dir: Path) -> list[PipelineConfig]:
    recipes = [load_recipe(recipes_dir, p.stem) for p in sorted(recipes_dir.glob("*.yaml"))]
    return recipes or [PipelineConfig()]


def load_recipe(recipes_dir: Path, name: str) -> PipelineConfig:
    if not name.replace("-", "").replace("_", "").isalnum():
        raise RecipeNotFoundError(name)
    path = recipes_dir / f"{name}.yaml"
    if not path.is_file():
        if name == "naive":  # built-in default, so the app works without the recipes folder
            return PipelineConfig()
        raise RecipeNotFoundError(name)
    data = yaml.safe_load(path.read_text("utf-8")) or {}
    return PipelineConfig.model_validate({"name": name, **data})
