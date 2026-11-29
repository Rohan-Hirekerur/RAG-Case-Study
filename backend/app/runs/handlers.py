"""Run handlers by kind. Later phases add parse, chunk, eval… here."""

from __future__ import annotations

import asyncio
import random
import time
from typing import TYPE_CHECKING, Any, cast

from app.components.demo.ticker import DemoTicker, TickerParams
from app.core.runs import RunKind
from app.runs.manager import HandlerSpec, RunContext

if TYPE_CHECKING:
    from app.pipelines.deps import PipelineDeps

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


def default_handlers(deps: PipelineDeps | None = None) -> dict[RunKind, HandlerSpec]:
    handlers = {
        RunKind.DEMO: HandlerSpec(
            handler=run_demo,
            description="Simulated pipeline run for testing live streaming",
            phase=0,
            validate=_validate_demo,
        ),
    }
    if deps is not None:
        from app.pipelines.runs import ingest_handler, make_validators, query_handler

        validate_ingest, validate_query = make_validators(deps)
        handlers[RunKind.INGEST] = HandlerSpec(
            handler=ingest_handler(deps),
            description="Parse, chunk, embed and index a document",
            phase=1,
            validate=validate_ingest,
        )
        from app.pipelines.parse_lab import parse_lab_handler, validate_parse_lab

        handlers[RunKind.PARSE] = HandlerSpec(
            handler=parse_lab_handler(deps),
            description="Run one parser and its transforms, and measure the result",
            phase=2,
            validate=validate_parse_lab(deps),
        )
        from app.pipelines.chunk_lab import chunk_lab_handler, validate_chunk_lab

        handlers[RunKind.CHUNK] = HandlerSpec(
            handler=chunk_lab_handler(deps),
            description="Chunk a parsed document, apply enrichers, and diagnose the chunks",
            phase=3,
            validate=validate_chunk_lab(deps),
        )
        handlers[RunKind.QUERY] = HandlerSpec(
            handler=query_handler(deps),
            description="Answer a question through a pipeline recipe",
            phase=1,
            validate=validate_query,
        )
    return handlers
