"""The component catalogue: what each algorithm is, its settings schema and availability."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import ServicesDep
from app.registry import Stage
from app.registry.schema import ComponentDescription, describe_component

router = APIRouter(prefix="/registry", tags=["registry"])


@router.get("", response_model=list[ComponentDescription])
async def list_components(
    services: ServicesDep, stage: Stage | None = None
) -> list[ComponentDescription]:
    return [describe_component(c, services.settings) for c in services.registry.all(stage)]


@router.get("/{component_id}", response_model=ComponentDescription)
async def get_component(component_id: str, services: ServicesDep) -> ComponentDescription:
    return describe_component(services.registry.get(component_id), services.settings)
