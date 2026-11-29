from typing import Literal

import pytest
from pydantic import BaseModel, Field

from app.registry import (
    Component,
    ComponentMeta,
    ComponentRegistry,
    Egress,
    Requirements,
    Stage,
    UnknownComponentError,
    registry,
)
from app.registry.schema import describe_component, flatten_schema
from app.settings import Settings


def _component(component_id: str, stage: Stage = Stage.CHUNKER, **meta: object) -> type[Component]:
    class _Temp(Component):
        pass

    _Temp.meta = ComponentMeta(id=component_id, stage=stage, name="Temp", summary="x", **meta)
    return _Temp


def test_register_and_lookup() -> None:
    reg = ComponentRegistry()
    cls = reg.register(_component("chunker.fixed"))
    assert reg.get("chunker.fixed") is cls
    assert reg.all(Stage.CHUNKER) == [cls]
    assert reg.all(Stage.PARSER) == []


def test_id_must_match_stage_prefix() -> None:
    reg = ComponentRegistry()
    with pytest.raises(ValueError, match="must look like"):
        reg.register(_component("parser.fixed", Stage.CHUNKER))


def test_duplicate_ids_are_rejected() -> None:
    reg = ComponentRegistry()
    reg.register(_component("chunker.fixed"))
    with pytest.raises(ValueError, match="already registered"):
        reg.register(_component("chunker.fixed"))


def test_unknown_component_raises() -> None:
    with pytest.raises(UnknownComponentError):
        ComponentRegistry().get("chunker.nope")


def test_availability_reports_missing_keys_packages_and_privacy(tmp_path) -> None:
    cls = _component(
        "chunker.cloudy",
        egress=Egress.CLOUD,
        requires=Requirements(
            env_keys=["SOME_MISSING_KEY"], python_packages=["not_a_real_pkg_xyz"]
        ),
    )
    settings = Settings(_env_file=None, data_dir=tmp_path, privacy_mode=True)
    availability = cls.availability(settings)
    assert not availability.available
    assert len(availability.reasons) == 3


def test_flatten_schema_inlines_refs() -> None:
    class Inner(BaseModel):
        mode: Literal["a", "b"] = "a"

    class Outer(BaseModel):
        inner: Inner = Field(default_factory=Inner, description="nested")

    flat = flatten_schema(Outer.model_json_schema())
    assert "$defs" not in flat
    inner = flat["properties"]["inner"]
    assert inner["description"] == "nested"
    assert inner["properties"]["mode"]["enum"] == ["a", "b"]


def test_every_registered_component_honours_the_contract(settings: Settings) -> None:
    """Contract for all components: valid meta, defaults for every param, JSON-schema output."""
    registry.discover("app.components")
    assert len(registry) >= 1
    for cls in registry.all():
        description = describe_component(cls, settings)
        assert description.meta.id.startswith(f"{description.meta.stage.value}.")
        assert description.params_schema.get("type") == "object"
        assert "$defs" not in description.params_schema
        cls.Params.model_validate(description.defaults)  # defaults round-trip
        assert description.meta.summary and description.meta.name
