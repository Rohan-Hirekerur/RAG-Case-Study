"""Turn components into API descriptions the frontend can render as forms and Learn cards."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.registry.base import Availability, Component, ComponentMeta
from app.settings import Settings


def flatten_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline ``$ref`` pointers into ``$defs`` so the UI never has to resolve references."""
    defs: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: Any, depth: int = 0) -> Any:
        if depth > 20:
            raise ValueError("Schema nesting too deep (recursive model?)")
        if isinstance(node, dict):
            if "$ref" in node:
                target = defs[node["$ref"].rsplit("/", 1)[-1]]
                siblings = {k: v for k, v in node.items() if k != "$ref"}
                return {**resolve(target, depth + 1), **resolve(siblings, depth + 1)}
            return {k: resolve(v, depth + 1) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(item, depth + 1) for item in node]
        return node

    return resolve(schema)


class ComponentDescription(BaseModel):
    meta: ComponentMeta
    params_schema: dict[str, Any]
    defaults: dict[str, Any]
    availability: Availability
    has_doc: bool
    formats: list[str] = Field(
        default_factory=list, description="File types a parser reads (empty for other stages)"
    )


def describe_component(cls: type[Component], settings: Settings) -> ComponentDescription:
    doc_path = settings.content_dir / "components" / f"{cls.meta.id}.md"
    return ComponentDescription(
        meta=cls.meta,
        params_schema=flatten_schema(cls.Params.model_json_schema()),
        defaults=cls.Params().model_dump(mode="json"),
        availability=cls.availability(settings),
        has_doc=doc_path.is_file(),
        formats=sorted(getattr(cls, "formats", ())),
    )
