"""Run handlers by kind. Later phases add ingest, query, eval… here."""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any, cast

from app.components.demo.ticker import DemoTicker, TickerParams
from app.core.runs import RunKind
from app.runs.manager import HandlerSpec, RunContext

# The 12 lab stages, in pipeline order (slugs match content/stages/*.md and the frontend).
LAB_STAGES = [
    "load-parse",
    "chunk",
    "embed",
    "index",
    "query-transform",
    "retrieve",
    "rerank",
    "context",
    "generate",
    "cite",
    "guardrails",
    "evaluate",
]

DEMO_ANSWER = (
    "This is a simulated answer streamed token by token, the way a real model's reply "
    "will arrive in later phases [1]."
)


class SimulatedFailureError(RuntimeError):
    pass


def _validate_demo(raw: dict[str, Any]) -> dict[str, Any]:
    return DemoTicker.parse_params(raw).model_dump()


async def run_demo(ctx: RunContext) -> dict[str, Any]:
    params = cast(TickerParams, DemoTicker.parse_params(ctx.params))
    rng = random.Random(ctx.run_id)
    stages = LAB_STAGES[: params.stages]
    started = time.perf_counter()

    for number, stage in enumerate(stages, start=1):
        stage_started = time.perf_counter()
        await ctx.stage_started(stage, {"number": number, "of": len(stages)})
        for step in range(1, params.steps_per_stage + 1):
            delay = params.delay_ms / 1000
            if params.mode == "jittery":
                delay *= rng.uniform(0.3, 1.7)
            await asyncio.sleep(delay)
            await ctx.progress(stage, step, params.steps_per_stage, f"Step {step} of {stage}")
        if params.fail_at_stage == number:
            raise SimulatedFailureError(f"Simulated failure at stage {number} ({stage})")
        await ctx.artifact(stage, {"preview": f"Simulated output of {stage}", "items": number * 10})
        duration_ms = round((time.perf_counter() - stage_started) * 1000, 1)
        await ctx.metric(stage, "duration_ms", duration_ms, "ms")
        await ctx.stage_completed(stage, {"duration_ms": duration_ms})

    answer = ""
    if params.stream_tokens:
        for word in DEMO_ANSWER.split(" "):
            token = word + " "
            answer += token
            await ctx.token("generate", token)
            await asyncio.sleep(0.04)

    return {
        "stages": stages,
        "answer": answer.strip() or None,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def default_handlers() -> dict[RunKind, HandlerSpec]:
    return {
        RunKind.DEMO: HandlerSpec(
            handler=run_demo,
            description="Simulated pipeline run for testing live streaming",
            phase=0,
            validate=_validate_demo,
        ),
    }
