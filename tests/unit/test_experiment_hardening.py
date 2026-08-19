from __future__ import annotations

import hashlib
import logging
import sys
import types
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

if "agent" not in sys.modules:
    package = types.ModuleType("agent")
    package.__path__ = [str(Path(__file__).resolve().parents[2] / "agent")]
    sys.modules["agent"] = package

from agent.core import telemetry
from agent.experiments import (
    ExperimentFilters,
    ExperimentListResult,
    ExperimentMetric,
    ExperimentRecorder,
    ExperimentRun,
    ExperimentService,
    ExperimentStore,
    ExperimentStoreError,
    FallbackExperimentStore,
    MetricDirection,
    SQLiteExperimentStore,
    bounded_preview,
    compare_experiments,
    infer_model_provider,
)
from agent.experiments.hf_provenance import (
    MAX_JOB_DEPENDENCIES,
    MAX_JOB_DEPENDENCY_LENGTH,
    bounded_job_dependencies,
    submitted_payload_sha256,
)

NOW = datetime(2026, 7, 1, tzinfo=UTC)


def _run(experiment_id: str, metrics: list[ExperimentMetric]) -> ExperimentRun:
    return ExperimentRun(
        id=experiment_id,
        owner_id="owner-a",
        session_id="session-a",
        task="Compare split metrics",
        started_at=NOW,
        updated_at=NOW,
        metrics=metrics,
    )


def test_metric_comparison_retains_split_and_step_identity() -> None:
    def metric(split: str, step: int, value: float) -> ExperimentMetric:
        return ExperimentMetric(
            name="loss",
            value=value,
            unit="score",
            direction=MetricDirection.MINIMIZE,
            split=split,
            step=step,
        )

    comparison = compare_experiments(
        _run("left", [metric("train", 1, 0.8), metric("validation", 1, 0.9)]),
        _run("right", [metric("train", 1, 0.7), metric("validation", 1, 0.85)]),
    )

    aligned = {(item.split, item.step): item for item in comparison.metric_comparisons}
    assert set(aligned) == {("train", 1), ("validation", 1)}
    assert aligned[("train", 1)].key != aligned[("validation", 1)].key
    assert aligned[("train", 1)].left == 0.8
    assert aligned[("validation", 1)].right == 0.85


def test_bounded_preview_hashes_content_beyond_preview_boundary() -> None:
    common = "x" * 12_000
    left_preview, left_digest = bounded_preview(f"{common}A", max_length=200)
    right_preview, right_digest = bounded_preview(f"{common}B", max_length=200)

    assert left_preview == right_preview
    assert len(left_preview) <= 200
    assert left_digest != right_digest


class _FailingStore(ExperimentStore):
    def __init__(self) -> None:
        self.closed = False

    async def initialize(self) -> None:
        raise ExperimentStoreError(
            "mongodb://user:password@db.example/?accessToken=super-secret"
        )

    async def close(self) -> None:
        self.closed = True

    async def create(self, run: ExperimentRun) -> ExperimentRun:
        raise AssertionError("primary store should be inactive")

    async def save(self, run: ExperimentRun) -> ExperimentRun:
        raise AssertionError("primary store should be inactive")

    async def get(self, experiment_id: str, owner_id: str) -> ExperimentRun | None:
        raise AssertionError("primary store should be inactive")

    async def list(
        self,
        owner_id: str,
        filters: ExperimentFilters,
    ) -> ExperimentListResult:
        raise AssertionError("primary store should be inactive")

    async def delete(self, experiment_id: str, owner_id: str) -> bool:
        raise AssertionError("primary store should be inactive")


@pytest.mark.asyncio
async def test_fallback_activation_logs_credential_safe_warning(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    primary = _FailingStore()
    fallback = SQLiteExperimentStore(tmp_path / "fallback.sqlite3")
    store = FallbackExperimentStore(primary, fallback)
    caplog.set_level(logging.WARNING, logger="agent.experiments.storage")

    await store.initialize()

    warning = " ".join(record.getMessage() for record in caplog.records)
    assert "activated fallback store" in warning
    assert "_FailingStore" in warning
    assert "SQLiteExperimentStore" in warning
    assert "mongodb://" not in warning
    assert "password" not in warning
    assert "super-secret" not in warning
    assert primary.closed is True
    await store.close()


def test_recorder_derives_only_explicit_model_provider_suffix(tmp_path: Path) -> None:
    service = ExperimentService(data_dir=tmp_path)
    recorder = ExperimentRecorder(
        service,
        owner_id="owner-a",
        session_id="session-a",
        model_id="org/model:novita",
    )
    explicit = ExperimentRecorder(
        service,
        owner_id="owner-a",
        session_id="session-b",
        model_id="org/model:novita",
        model_provider="configured-provider",
    )

    assert infer_model_provider("org/model:novita") == "novita"
    assert infer_model_provider("org/model") is None
    assert recorder.model_id == "org/model:novita"
    assert recorder.model_provider == "novita"
    assert explicit.model_provider == "configured-provider"


@dataclass
class _Event:
    event_type: str
    data: dict[str, Any]


class _EventSession:
    def __init__(self) -> None:
        self.events: list[_Event] = []

    async def send_event(self, event: _Event) -> None:
        self.events.append(event)


@pytest.mark.asyncio
async def test_hf_job_telemetry_hashes_script_and_recorder_keeps_safe_metadata(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    script = "print('exact submitted script')\n"
    dependencies = [
        "torch==2.8.0",
        "https://user:password@example.com/private.whl",
        "x" * 700,
        *[f"package-{index}" for index in range(150)],
    ]
    expected_digest = hashlib.sha256(script.encode()).hexdigest()
    args = {"script": script, "dependencies": dependencies}
    safe_dependencies = bounded_job_dependencies(dependencies)

    assert submitted_payload_sha256(args) == expected_digest
    assert len(safe_dependencies) == MAX_JOB_DEPENDENCIES
    assert all(len(item) <= MAX_JOB_DEPENDENCY_LENGTH for item in safe_dependencies)
    assert "password" not in " ".join(safe_dependencies)

    fake_session_module = types.ModuleType("agent.core.session")
    fake_session_module.Event = _Event
    monkeypatch.setitem(sys.modules, "agent.core.session", fake_session_module)
    event_session = _EventSession()
    await telemetry.record_hf_job_submit(
        event_session,
        SimpleNamespace(id="job-1", url="https://hf.example/jobs/job-1"),
        args,
        image="python:3.11",
        job_type="Python",
    )
    event_data = event_session.events[0].data
    assert event_data["script_sha256"] == expected_digest
    assert event_data["dependencies"] == safe_dependencies
    assert "script" not in event_data and "command" not in event_data
    assert script not in repr(event_data)

    service = ExperimentService(data_dir=tmp_path)
    active = await service.start_run(
        owner_id="owner-a",
        session_id="session-a",
        task="Submit an HF job",
        collect_provenance=False,
    )
    recorder = ExperimentRecorder(
        service,
        owner_id="owner-a",
        session_id="session-a",
    )
    assert (await recorder.resume()).id == active.id
    await recorder.observe_event("hf_job_submit", event_data)
    saved = await service.require(active.id, "owner-a")

    assert saved.jobs[0].script_sha256 == expected_digest
    assert saved.jobs[0].dependencies == safe_dependencies
    assert script not in saved.model_dump_json()
    await service.close()
