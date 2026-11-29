"""Small helpers for components that ask an LLM to rewrite or annotate text.

All calls go through the gateway, so they respect privacy mode, the per-provider rate limits,
usage counters and the temperature-0 response cache (a repeated run replays instantly).
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import Field

from app.components.base import ParseContext

PROVIDER_FIELD: Any = Field(
    "auto",
    description="'auto' picks the first available chat provider (local Ollama without keys)",
    json_schema_extra={"x-label": "Provider"},
)
MODEL_FIELD: Any = Field(
    "",
    description="Leave empty for the provider's recommended chat model",
    json_schema_extra={"x-label": "Model"},
)

_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


class LlmTaskError(RuntimeError):
    pass


async def ask(
    context: ParseContext | None,
    provider: str,
    model: str,
    system: str,
    user: str,
    *,
    max_tokens: int = 512,
) -> tuple[str, dict[str, Any]]:
    """One temperature-0 completion; returns the text and a small record of the call."""
    if context is None or context.gateway is None:
        raise LlmTaskError("This component calls an LLM; run it through a pipeline")
    gateway = context.gateway
    resolved = gateway.resolve(provider, model)
    outcome = await gateway.stream(
        resolved,
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0,
        max_tokens=max_tokens,
        reasoning=False,
    )
    record = {
        "provider": resolved.provider,
        "model": resolved.model,
        "egress": resolved.egress,
        "cached": outcome.cached,
        "latency_ms": outcome.latency_ms,
        "hit_token_limit": outcome.hit_token_limit,
    }
    return outcome.text.strip(), record


def parse_list(text: str) -> list[str]:
    """A JSON array of strings if the model gave one, otherwise bullet or numbered lines."""
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if match:
        try:
            items = json.loads(match.group(0))
            if isinstance(items, list):
                return [" ".join(str(i).split()) for i in items if str(i).strip()]
        except json.JSONDecodeError:
            pass
    lines = [_BULLET.sub("", line).strip() for line in text.splitlines()]
    return [line for line in lines if line and not line.endswith(":")]
