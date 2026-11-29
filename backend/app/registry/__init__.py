"""Self-describing component registry: every RAG algorithm is a registered component."""

from app.registry.base import (
    Availability,
    Component,
    ComponentMeta,
    CostClass,
    Egress,
    EmptyParams,
    LatencyClass,
    Requirements,
    Stage,
)
from app.registry.registry import (
    ComponentRegistry,
    UnknownComponentError,
    register_component,
    registry,
)

__all__ = [
    "Availability",
    "Component",
    "ComponentMeta",
    "ComponentRegistry",
    "CostClass",
    "Egress",
    "EmptyParams",
    "LatencyClass",
    "Requirements",
    "Stage",
    "UnknownComponentError",
    "register_component",
    "registry",
]
