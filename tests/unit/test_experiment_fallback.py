from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import pytest

if "agent" not in sys.modules:
    package = types.ModuleType("agent")
    package.__path__ = [str(Path(__file__).resolve().parents[2] / "agent")]
    sys.modules["agent"] = package

from agent.experiments import (
    ExperimentFilters,
    ExperimentListResult,
    ExperimentRun,
    ExperimentStore,
    ExperimentStoreError,
    FallbackExperimentStore,
    SQLiteExperimentStore,
)


class FailingPrimary(ExperimentStore):
    def __init__(self) -> None:
        self.closed = False

    async def initialize(self) -> None:
        raise ExperimentStoreError("primary unavailable")

    async def close(self) -> None:
        self.closed = True

    async def create(self, run: ExperimentRun) -> ExperimentRun:
        raise AssertionError("inactive primary was used")

    async def save(self, run: ExperimentRun) -> ExperimentRun:
        raise AssertionError("inactive primary was used")

    async def get(self, experiment_id: str, owner_id: str) -> ExperimentRun | None:
        raise AssertionError("inactive primary was used")

    async def list(
        self,
        owner_id: str,
        filters: ExperimentFilters,
    ) -> ExperimentListResult:
        raise AssertionError("inactive primary was used")

    async def delete(self, experiment_id: str, owner_id: str) -> bool:
        raise AssertionError("inactive primary was used")


@pytest.mark.asyncio
async def test_initialization_failure_activates_local_fallback(tmp_path: Path) -> None:
    primary = FailingPrimary()
    local = SQLiteExperimentStore(tmp_path / "fallback.sqlite3")
    store = FallbackExperimentStore(primary, local)
    await store.initialize()

    now = datetime(2026, 6, 1, tzinfo=UTC)
    run = ExperimentRun(
        id="fallback-run",
        owner_id="owner-a",
        session_id="session-a",
        task="Exercise fallback",
        started_at=now,
        updated_at=now,
    )
    await store.create(run)

    assert store.active is local
    assert primary.closed is True
    assert store.primary_error is not None
    assert (await store.get(run.id, run.owner_id)).task == "Exercise fallback"
    assert (await store.list(run.owner_id, ExperimentFilters())).total == 1
    assert await store.delete(run.id, run.owner_id) is True
    await store.close()
