from enum import Enum
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.core.hashing import canonical_json, stable_hash
from app.core.ids import new_id


class Color(Enum):
    RED = "red"


class Point(BaseModel):
    x: int
    y: int


def test_key_order_does_not_change_the_hash() -> None:
    assert stable_hash({"a": 1, "b": [1, 2]}) == stable_hash({"b": [1, 2], "a": 1})


def test_part_order_and_values_change_the_hash() -> None:
    assert stable_hash("a", "b") != stable_hash("b", "a")
    assert stable_hash({"a": 1}) != stable_hash({"a": 2})


def test_parts_are_delimited() -> None:
    assert stable_hash("ab", "c") != stable_hash("a", "bc")


def test_supported_types_serialise() -> None:
    text = canonical_json({"model": Point(x=1, y=2), "color": Color.RED, "path": Path("/x")})
    assert text == '{"color":"red","model":{"x":1,"y":2},"path":"/x"}'


def test_unsupported_types_raise() -> None:
    with pytest.raises(TypeError):
        canonical_json({"value": object()})


def test_ids_are_prefixed_unique_and_sortable() -> None:
    first, second = new_id("run"), new_id("run")
    assert first.startswith("run_") and first != second
    assert first[:16] <= second[:16]
