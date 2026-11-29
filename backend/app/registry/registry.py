"""The component registry and its discovery mechanism."""

from __future__ import annotations

import importlib
import pkgutil
from typing import Any

from app.registry.base import STAGE_ORDER, Component, ComponentMeta, Stage
from app.settings import Settings


class UnknownComponentError(KeyError):
    def __init__(self, component_id: str) -> None:
        super().__init__(component_id)
        self.component_id = component_id

    def __str__(self) -> str:
        return f"Unknown component '{self.component_id}'"


class ComponentRegistry:
    def __init__(self) -> None:
        self._components: dict[str, type[Component]] = {}

    def register[C: type[Component]](self, cls: C) -> C:
        meta = getattr(cls, "meta", None)
        if not isinstance(meta, ComponentMeta):
            raise TypeError(f"{cls.__name__} must define a ComponentMeta as `meta`")
        prefix = f"{meta.stage.value}."
        if not meta.id.startswith(prefix) or len(meta.id) == len(prefix):
            raise ValueError(f"Component id '{meta.id}' must look like '{prefix}<name>'")
        existing = self._components.get(meta.id)
        if existing is not None and existing is not cls:
            raise ValueError(
                f"Component id '{meta.id}' is already registered by {existing.__name__}"
            )
        self._components[meta.id] = cls
        return cls

    def get(self, component_id: str) -> type[Component]:
        try:
            return self._components[component_id]
        except KeyError:
            raise UnknownComponentError(component_id) from None

    def all(self, stage: Stage | None = None) -> list[type[Component]]:
        items = [c for c in self._components.values() if stage is None or c.meta.stage is stage]
        return sorted(items, key=lambda c: (STAGE_ORDER[c.meta.stage], c.meta.phase, c.meta.id))

    def create(
        self, component_id: str, raw_params: dict[str, Any] | None, settings: Settings
    ) -> Component:
        cls = self.get(component_id)
        return cls(cls.parse_params(raw_params), settings)

    def discover(self, package: str = "app.components") -> None:
        """Import every module under ``package`` so their ``@register_component`` decorators run."""
        root = importlib.import_module(package)
        for module in pkgutil.walk_packages(root.__path__, prefix=f"{package}."):
            importlib.import_module(module.name)

    def __len__(self) -> int:
        return len(self._components)


registry = ComponentRegistry()


def register_component[C: type[Component]](cls: C) -> C:
    """Class decorator that adds a component to the default registry."""
    return registry.register(cls)
