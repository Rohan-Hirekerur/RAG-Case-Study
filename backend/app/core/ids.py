"""Identifier helpers."""

from __future__ import annotations

import secrets
import time


def new_id(prefix: str) -> str:
    """Return a time-sortable, URL-safe id such as ``run_0193f0a1b2c3d4e5f6a7``."""
    return f"{prefix}_{int(time.time() * 1000):012x}{secrets.token_hex(4)}"
