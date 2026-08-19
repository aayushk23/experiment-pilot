from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

if "agent" not in sys.modules:
    package = types.ModuleType("agent")
    package.__path__ = [str(Path(__file__).resolve().parents[2] / "agent")]
    sys.modules["agent"] = package

from agent.experiments import (
    EnvironmentProvenance,
    ExperimentMetric,
    ExperimentModelInfo,
    ExperimentRun,
    ExperimentStatus,
    GitProvenance,
    MetricDirection,
    MetricOutcome,
    ModelRole,
    ReproducibilityStatus,
    assess_reproducibility,
    compare_experiments,
    manifest_dict,
    redact_and_bound,
    refresh_reproducibility,
    render_report,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def complete_run(experiment_id: str = "run-a") -> ExperimentRun:
    return ExperimentRun(
        id=experiment_id,
        owner_id="owner-a",
        session_id="session-a",
        task="Measure a baseline",
        status=ExperimentStatus.COMPLETED,
        started_at=NOW,
        ended_at=NOW,
        updated_at=NOW,
        source=GitProvenance(
            repository_url="https://example.invalid/repo.git",
            commit_sha="a" * 40,
            branch="main",
            dirty=False,
            collected_at=NOW,
        ),
        environments=[
            EnvironmentProvenance(
                python_version="3.11.9",
                dependency_fingerprint="deps-v1",
                collected_at=NOW,
            )
        ],
        models=[
            ExperimentModelInfo(
                role=ModelRole.AGENT,
                provider="provider-a",
                model_id="agent-a",
                resolved_revision="agent-revision-a",
            )
        ],
    )


def test_missing_values_are_distinct_from_measured_zero() -> None:
    run = complete_run()
    assert run.usage.prompt_tokens is None
    measured = run.model_copy(
        update={"usage": run.usage.model_copy(update={"prompt_tokens": 0})}
    )
    assert measured.usage.prompt_tokens == 0
    assert measured.model_dump(mode="json")["usage"]["prompt_tokens"] == 0


def test_metric_rejects_boolean_and_non_finite_values() -> None:
    with pytest.raises(ValidationError):
        ExperimentMetric(name="loss", value=float("inf"))
    with pytest.raises(ValidationError):
        ExperimentMetric(name="loss", value=True)


def test_recursive_redaction_is_key_aware_and_bounded() -> None:
    payload = {
        "nested": {
            "api_key": "top-secret",
            "accessToken": "camel-secret",
            "clientSecret": "nested-secret",
            "prompt_tokens": 12,
            "safe": "hf_abcdefghijklmnopqrstuvwxyz",
            "items": list(range(1_000)),
        }
    }
    safe = redact_and_bound(payload)
    assert safe["nested"]["api_key"] == "[REDACTED]"
    assert "hf_abcdefghijklmnopqrstuvwxyz" not in safe["nested"]["safe"]
    assert len(safe["nested"]["items"]) < 1_000
    assert safe["nested"]["accessToken"] == "[REDACTED]"
    assert safe["nested"]["clientSecret"] == "[REDACTED]"
    assert safe["nested"]["prompt_tokens"] == 12


def test_reproducibility_classifier_is_deterministic() -> None:
    run = complete_run()
    first = assess_reproducibility(run)
    second = assess_reproducibility(run)
    assert first == second
    assert first.status == ReproducibilityStatus.COMPLETE

    incomplete = run.model_copy(update={"source": GitProvenance()})

    partial = run.model_copy(
        update={
            "models": [
                ExperimentModelInfo(
                    role=ModelRole.AGENT, provider="provider-a", model_id="agent-a"
                )
            ]
        }
    )
    refreshed = refresh_reproducibility(partial)
    assert refreshed.reproducibility.status == ReproducibilityStatus.PARTIAL
    assert "agent_model_revision" in {
        item.field for item in refreshed.missing_provenance
    }
    assert (
        assess_reproducibility(incomplete).status == ReproducibilityStatus.INSUFFICIENT
    )


def test_comparison_requires_known_direction_even_when_equal() -> None:
    left = complete_run("left").model_copy(
        update={
            "metrics": [
                ExperimentMetric(
                    name="opaque-score",
                    value=1,
                    direction=MetricDirection.UNKNOWN,
                )
            ]
        }
    )
    right = complete_run("right").model_copy(
        update={
            "metrics": [
                ExperimentMetric(
                    name="opaque-score",
                    value=1,
                    direction=MetricDirection.UNKNOWN,
                )
            ]
        }
    )
    comparison = compare_experiments(left, right)
    assert comparison.left_id == "left"
    assert comparison.right_id == "right"
    assert comparison.metric_comparisons[0].outcome == MetricOutcome.NOT_COMPARABLE


def test_comparison_exposes_scalar_model_and_usage_rows() -> None:
    left = complete_run("left")
    right = complete_run("right").model_copy(
        update={
            "models": [
                ExperimentModelInfo(
                    role=ModelRole.AGENT,
                    provider="provider-b",
                    model_id="agent-b",
                )
            ],
            "usage": left.usage.model_copy(
                update={"total_tokens": 100, "llm_latency_ms": 25}
            ),
        }
    )
    changes = {
        change.path: change for change in compare_experiments(left, right).changes
    }
    assert changes["agent_model.id"].right == "agent-b"
    assert changes["usage.total_tokens"].right == 100
    assert changes["usage.latency_ms"].right == 25


def test_manifest_and_report_redact_secrets_and_omit_owner() -> None:
    run = complete_run().model_copy(
        update={"configuration": {"password": "secret", "batch_size": 8}}
    )
    manifest = manifest_dict(run)
    assert "owner_id" not in manifest["experiment"]
    assert manifest["experiment"]["configuration"]["password"] == "[REDACTED]"
    report = render_report(run)
    assert "secret" not in report
    assert "Complete provenance" in report
