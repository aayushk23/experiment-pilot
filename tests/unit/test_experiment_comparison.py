from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from pathlib import Path

if "agent" not in sys.modules:
    package = types.ModuleType("agent")
    package.__path__ = [str(Path(__file__).resolve().parents[2] / "agent")]
    sys.modules["agent"] = package

from agent.experiments import (
    ExperimentMetric,
    ExperimentRun,
    MetricDirection,
    MetricOutcome,
    compare_experiments,
)


def test_metrics_with_different_units_are_not_comparable() -> None:
    now = datetime(2026, 5, 1, tzinfo=UTC)
    common = {
        "owner_id": "owner-a",
        "session_id": "session-a",
        "task": "Compare latency",
        "started_at": now,
        "updated_at": now,
    }
    left = ExperimentRun(
        id="left",
        **common,
        metrics=[
            ExperimentMetric(
                name="latency",
                value=500,
                unit="ms",
                direction=MetricDirection.MINIMIZE,
            )
        ],
    )
    right = ExperimentRun(
        id="right",
        **common,
        metrics=[
            ExperimentMetric(
                name="latency",
                value=1,
                unit="s",
                direction=MetricDirection.MINIMIZE,
            )
        ],
    )

    metric = compare_experiments(left, right).metric_comparisons[0]
    assert metric.outcome == MetricOutcome.NOT_COMPARABLE
    assert metric.delta is None
    assert metric.unit is None
