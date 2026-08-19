from __future__ import annotations

import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agent.experiments import (
    ExperimentFilters,
    ExperimentRun,
    ExperimentStatus,
    ExperimentStoreError,
    FallbackExperimentStore,
    HardwareProvenance,
    SQLiteExperimentStore,
)
from agent.experiments import collectors


def test_git_collector_degrades_when_git_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(collectors.shutil, "which", lambda _name: None)

    provenance = collectors.collect_git_provenance(tmp_path)

    assert provenance.commit_sha is None
    assert provenance.branch is None
    assert provenance.dirty is None
    assert provenance.error == "Git executable is unavailable"


def test_environment_collector_fingerprints_sorted_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dependencies = ["alpha==1.0", "beta==2.0"]
    monkeypatch.setattr(
        collectors,
        "_installed_dependencies",
        lambda _limit: dependencies,
    )
    monkeypatch.setattr(
        collectors,
        "collect_hardware_provenance",
        lambda: HardwareProvenance(cpu_model="test-cpu", ram_bytes=1024),
    )

    environment = collectors.collect_environment_provenance()

    expected = hashlib.sha256("\n".join(dependencies).encode()).hexdigest()
    assert environment.dependencies == dependencies
    assert environment.dependency_fingerprint == expected
    assert environment.hardware.cpu_model == "test-cpu"
    assert environment.python_version
    assert environment.operating_system


def test_hardware_collector_has_cpu_only_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "psutil", None)
    monkeypatch.setattr(collectors, "_portable_ram_bytes", lambda: 4096)
    monkeypatch.setattr(collectors, "_nvidia_gpu_models", lambda: [])
    monkeypatch.setattr(collectors.platform, "processor", lambda: "test-cpu")
    monkeypatch.setattr(collectors.os, "cpu_count", lambda: 4)
    monkeypatch.delenv("CUDA_VERSION", raising=False)

    hardware = collectors.collect_hardware_provenance()

    assert hardware.cpu_model == "test-cpu"
    assert hardware.cpu_logical_count == 4
    assert hardware.ram_bytes == 4096
    assert hardware.gpu_models == []
    assert hardware.gpu_count == 0
    assert hardware.accelerator_available is False
    assert hardware.cuda_version is None


class _UnavailableStore:
    def __init__(self) -> None:
        self.closed = False

    async def initialize(self) -> None:
        raise ExperimentStoreError("primary unavailable")

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_store_falls_back_to_sqlite_when_primary_is_unavailable(
    tmp_path: Path,
) -> None:
    primary = _UnavailableStore()
    local = SQLiteExperimentStore(tmp_path / "fallback.sqlite3")
    store = FallbackExperimentStore(primary, local)  # type: ignore[arg-type]
    await store.initialize()
    run = ExperimentRun(
        id="fallback-run",
        owner_id="owner-a",
        session_id="session-a",
        task="verify fallback",
        status=ExperimentStatus.RUNNING,
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )

    await store.create(run)

    assert primary.closed is True
    assert store.active is local
    assert await store.get(run.id, run.owner_id) == run
    assert (await store.list(run.owner_id, ExperimentFilters())).total == 1
    await store.close()
