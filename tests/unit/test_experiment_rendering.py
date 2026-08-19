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
    EnvironmentProvenance,
    ExperimentModelInfo,
    ExperimentRun,
    MissingProvenance,
    ModelRole,
    manifest_dict,
    render_report,
)


def test_report_includes_outputs_missing_provenance_and_provider() -> None:
    now = datetime(2026, 3, 1, tzinfo=UTC)
    run = ExperimentRun(
        id="report-run",
        owner_id="owner-a",
        session_id="session-a",
        task="Render a report",
        started_at=now,
        updated_at=now,
        models=[
            ExperimentModelInfo(
                role=ModelRole.AGENT,
                provider="provider-a",
                model_id="agent-a",
                resolved_revision="revision-a",
            )
        ],
        environments=[
            EnvironmentProvenance(
                operating_system="Demo OS",
                architecture="x86_64",
                dependency_fingerprint="deps-a",
                dependencies=["package-a==1.0"],
            )
        ],
        outputs=["final result"],
        missing_provenance=[
            MissingProvenance(field="dataset_revision", reason="not reported")
        ],
    )

    report = render_report(run)

    assert "## Outputs" in report
    assert "final result" in report
    assert "## Missing provenance" in report
    assert "dataset_revision" in report
    assert "provider `provider-a`" in report
    assert "Demo OS" in report
    assert "package-a==1.0" in report
    assert "No artifacts were recorded." in report


def test_manifest_preserves_more_than_default_sanitizer_item_limit() -> None:
    now = datetime(2026, 3, 1, tzinfo=UTC)
    run = ExperimentRun(
        id="large-manifest",
        owner_id="owner-a",
        session_id="session-a",
        task="Export a complete manifest",
        started_at=now,
        updated_at=now,
        hyperparameters={f"parameter_{index}": index for index in range(600)},
    )

    manifest = manifest_dict(run)

    hyperparameters = manifest["experiment"]["hyperparameters"]
    assert len(hyperparameters) == 600
    assert hyperparameters["parameter_599"] == 599
