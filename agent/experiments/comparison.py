"""Deterministic experiment comparison with explicit metric directionality."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .models import (
    ComparisonSummary,
    ExperimentComparison,
    ExperimentMetric,
    ExperimentRun,
    FieldComparison,
    MetricComparison,
    MetricDirection,
    MetricOutcome,
    ModelRole,
)

_FieldGetter = Callable[[ExperimentRun], Any]


def compare_experiments(
    left: ExperimentRun,
    right: ExperimentRun,
) -> ExperimentComparison:
    """Compare two runs while preserving the caller's left/right ordering."""

    fields: tuple[tuple[str, str, _FieldGetter], ...] = (
        ("status", "Status", lambda run: run.status.value),
        ("task", "Task", lambda run: run.task),
        ("source.commit_sha", "Source commit", lambda run: run.source.commit_sha),
        ("source.dirty", "Source tree dirty", lambda run: run.source.dirty),
        (
            "agent_model.provider",
            "Agent model provider",
            lambda run: _model_value(run, ModelRole.AGENT, "provider"),
        ),
        (
            "agent_model.id",
            "Agent model ID",
            lambda run: _model_value(run, ModelRole.AGENT, "model_id"),
        ),
        (
            "agent_model.revision",
            "Agent model revision",
            lambda run: _model_value(run, ModelRole.AGENT, "resolved_revision"),
        ),
        (
            "workload_model.provider",
            "Workload model provider",
            lambda run: _model_value(run, ModelRole.WORKLOAD, "provider"),
        ),
        (
            "workload_model.id",
            "Workload model ID",
            lambda run: _model_value(run, ModelRole.WORKLOAD, "model_id"),
        ),
        (
            "workload_model.revision",
            "Workload model revision",
            lambda run: _model_value(run, ModelRole.WORKLOAD, "resolved_revision"),
        ),
        (
            "dataset.id",
            "Primary dataset ID",
            lambda run: _dataset_value(run, "dataset_id"),
        ),
        (
            "dataset.revision",
            "Primary dataset revision",
            lambda run: _dataset_value(run, "resolved_revision"),
        ),
        (
            "dataset.fingerprint",
            "Primary dataset fingerprint",
            lambda run: _dataset_value(run, "fingerprint"),
        ),
        ("usage.prompt_tokens", "Prompt tokens", lambda run: run.usage.prompt_tokens),
        (
            "usage.completion_tokens",
            "Completion tokens",
            lambda run: run.usage.completion_tokens,
        ),
        ("usage.total_tokens", "Total tokens", lambda run: run.usage.total_tokens),
        ("usage.cost_usd", "Estimated cost", lambda run: run.usage.estimated_cost_usd),
        (
            "usage.cost_available",
            "Cost available",
            lambda run: run.usage.cost_available,
        ),
        ("usage.latency_ms", "LLM latency", lambda run: run.usage.llm_latency_ms),
        (
            "environment.fingerprint",
            "Dependency fingerprint",
            lambda run: _environment_value(run, "dependency_fingerprint"),
        ),
        ("hardware.cpu", "CPU", lambda run: _hardware_value(run, "cpu_model")),
        ("hardware.ram_bytes", "RAM", lambda run: _hardware_value(run, "ram_bytes")),
        ("hardware.gpus", "GPUs", lambda run: _hardware_value(run, "gpu_models")),
        ("models", "Models", lambda run: _json(run.models)),
        ("datasets", "Datasets", lambda run: _json(run.datasets)),
        ("configuration", "Configuration", lambda run: run.configuration),
        ("hyperparameters", "Hyperparameters", lambda run: run.hyperparameters),
        ("seeds", "Random seeds", lambda run: run.seeds),
        ("environments", "Software and hardware", lambda run: _json(run.environments)),
        ("jobs", "External jobs", lambda run: _json(run.jobs)),
        ("artifacts", "Artifacts", lambda run: _json(run.artifacts)),
        ("usage", "Usage", lambda run: _json(run.usage)),
        ("duration_seconds", "Duration", lambda run: run.duration_seconds),
        ("outputs", "Outputs", lambda run: run.outputs),
        ("errors", "Errors", lambda run: run.errors),
        ("warnings", "Warnings", lambda run: run.warnings),
    )
    changes = [
        FieldComparison(
            path=path,
            label=label,
            left=getter(left),
            right=getter(right),
            changed=getter(left) != getter(right),
        )
        for path, label, getter in fields
    ]
    metrics = _compare_metrics(left.metrics, right.metrics)
    summary = ComparisonSummary(
        changed_fields=sum(change.changed for change in changes),
        unchanged_fields=sum(not change.changed for change in changes),
        improved_metrics=sum(
            metric.outcome == MetricOutcome.IMPROVED for metric in metrics
        ),
        regressed_metrics=sum(
            metric.outcome == MetricOutcome.REGRESSED for metric in metrics
        ),
        unchanged_metrics=sum(
            metric.outcome == MetricOutcome.UNCHANGED for metric in metrics
        ),
        not_comparable_metrics=sum(
            metric.outcome == MetricOutcome.NOT_COMPARABLE for metric in metrics
        ),
    )
    return ExperimentComparison(
        left_id=left.id,
        right_id=right.id,
        changes=changes,
        metric_comparisons=metrics,
        summary=summary,
    )


def _compare_metrics(
    left_metrics: list[ExperimentMetric],
    right_metrics: list[ExperimentMetric],
) -> list[MetricComparison]:
    left_by_key = {metric.key: metric for metric in left_metrics}
    right_by_key = {metric.key: metric for metric in right_metrics}
    comparisons: list[MetricComparison] = []
    for key in sorted(left_by_key.keys() | right_by_key.keys()):
        left = left_by_key.get(key)
        right = right_by_key.get(key)
        source_metric = left or right
        direction = _shared_direction(left, right)
        left_value = left.value if left else None
        right_value = right.value if right else None
        units_compatible = (
            left is not None and right is not None and left.unit == right.unit
        )
        if units_compatible:
            outcome, delta = _metric_outcome(left_value, right_value, direction)
            unit = left.unit
        else:
            outcome, delta = MetricOutcome.NOT_COMPARABLE, None
            unit = None
        comparisons.append(
            MetricComparison(
                name=source_metric.name,  # type: ignore[union-attr]
                key=key,
                split=source_metric.split,  # type: ignore[union-attr]
                step=source_metric.step,  # type: ignore[union-attr]
                left=left_value,
                right=right_value,
                unit=unit,
                direction=direction,
                outcome=outcome,
                delta=delta,
            )
        )
    return comparisons


def _shared_direction(
    left: ExperimentMetric | None,
    right: ExperimentMetric | None,
) -> MetricDirection:
    if left is None:
        return right.direction if right else MetricDirection.UNKNOWN
    if right is None:
        return left.direction
    if left.direction != right.direction:
        return MetricDirection.UNKNOWN
    return left.direction


def _metric_outcome(
    left: float | None,
    right: float | None,
    direction: MetricDirection,
) -> tuple[MetricOutcome, float | None]:
    if left is None or right is None:
        return MetricOutcome.NOT_COMPARABLE, None
    delta = float(right) - float(left)
    if direction not in {MetricDirection.MAXIMIZE, MetricDirection.MINIMIZE}:
        return MetricOutcome.NOT_COMPARABLE, delta
    if delta == 0:
        return MetricOutcome.UNCHANGED, 0.0
    if direction == MetricDirection.MAXIMIZE:
        return (
            MetricOutcome.IMPROVED if delta > 0 else MetricOutcome.REGRESSED,
            delta,
        )
    if direction == MetricDirection.MINIMIZE:
        return (
            MetricOutcome.IMPROVED if delta < 0 else MetricOutcome.REGRESSED,
            delta,
        )
    return MetricOutcome.NOT_COMPARABLE, delta


def _model_value(run: ExperimentRun, role: ModelRole, field: str) -> Any:
    model = next((item for item in run.models if item.role == role), None)
    return getattr(model, field, None) if model else None


def _dataset_value(run: ExperimentRun, field: str) -> Any:
    dataset = run.datasets[0] if run.datasets else None
    return getattr(dataset, field, None) if dataset else None


def _environment_value(run: ExperimentRun, field: str) -> Any:
    environment = run.environments[0] if run.environments else None
    return getattr(environment, field, None) if environment else None


def _hardware_value(run: ExperimentRun, field: str) -> Any:
    environment = run.environments[0] if run.environments else None
    return getattr(environment.hardware, field, None) if environment else None


def _json(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return [item.model_dump(mode="json") for item in value]
