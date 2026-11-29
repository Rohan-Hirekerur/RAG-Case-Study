"""A simulated pipeline used to test live event streaming before any real stage exists."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.registry import (
    Component,
    ComponentMeta,
    CostClass,
    Egress,
    LatencyClass,
    Stage,
    register_component,
)


class TickerParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stages: int = Field(4, ge=1, le=12, description="How many pipeline stages to simulate")
    steps_per_stage: int = Field(3, ge=1, le=10, description="Progress updates per stage")
    delay_ms: int = Field(
        300, ge=50, le=2000, multiple_of=50, description="Pause between progress updates"
    )
    mode: Literal["steady", "jittery"] = Field(
        "steady", description="steady uses the fixed delay; jittery varies it randomly"
    )
    stream_tokens: bool = Field(True, description="Stream a fake answer token by token at the end")
    fail_at_stage: int | None = Field(
        None, ge=1, le=12, description="Fail deliberately at this stage to test error handling"
    )


@register_component
class DemoTicker(Component):
    meta = ComponentMeta(
        id="demo.ticker",
        stage=Stage.DEMO,
        name="Demo ticker",
        summary=(
            "Simulates a multi-stage pipeline run so live progress streaming can be tested "
            "end to end before real stages exist."
        ),
        pros=["Deterministic and instant to set up", "Exercises runs, events and replay"],
        cons=["Produces no real output"],
        best_for=["Checking that the browser receives live run events"],
        latency=LatencyClass.FAST,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=0,
        tags=["developer"],
    )
    Params = TickerParams
