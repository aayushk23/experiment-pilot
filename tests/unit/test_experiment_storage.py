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
    ExperimentRun,
    ExperimentService,
    ExperimentStatus,
    SQLiteExperimentStore,
)

NOW = datetime(2026, 2, 1, tzinfo=UTC)


def run(owner_id: str, *, task: str) -> ExperimentRun:
    return ExperimentRun(
        id="same-visible-id",
        owner_id=owner_id,
        session_id=f"session-{owner_id}",
        task=task,
        status=ExperimentStatus.RUNNING,
        started_at=NOW,
        updated_at=NOW,
    )


@pytest.mark.asyncio
async def test_sqlite_same_visible_id_is_isolated_by_owner(tmp_path: Path) -> None:
    store = SQLiteExperimentStore(tmp_path / "experiments.sqlite3")
    await store.initialize()
    await store.create(run("owner-a", task="owner A"))
    await store.create(run("owner-b", task="owner B"))

    owner_b = run("owner-b", task="owner B updated")
    await store.save(owner_b)

    assert (await store.get("same-visible-id", "owner-a")).task == "owner A"
    assert (await store.get("same-visible-id", "owner-b")).task == "owner B updated"
    assert await store.get("same-visible-id", "owner-c") is None
    assert (await store.list("owner-a", ExperimentFilters())).total == 1
    assert (await store.list("owner-b", ExperimentFilters())).total == 1


@pytest.mark.asyncio
async def test_demo_seed_is_deterministic_idempotent_and_owner_scoped(
    tmp_path: Path,
) -> None:
    service = ExperimentService(data_dir=tmp_path)
    first = await service.seed_demo("owner-a")
    repeated = await service.seed_demo("owner-a")
    other_owner = await service.seed_demo("owner-b")

    assert len(first) == len(repeated) == len(other_owner) == 4
    assert [item.id for item in first] == [item.id for item in repeated]
    assert {item.id for item in first}.isdisjoint(item.id for item in other_owner)
    assert (await service.list("owner-a", ExperimentFilters(demo=True))).total == 4
    assert (await service.list("owner-b", ExperimentFilters(demo=True))).total == 4
    await service.close()


@pytest.mark.asyncio
async def test_store_filters_and_pagination_return_pre_page_total(
    tmp_path: Path,
) -> None:
    store = SQLiteExperimentStore(tmp_path / "filters.sqlite3")
    await store.initialize()
    await store.create(run("owner-a", task="alpha model study"))
    second = run("owner-a", task="beta model study").model_copy(
        update={"id": "second", "status": ExperimentStatus.COMPLETED}
    )
    await store.create(second)

    result = await store.list(
        "owner-a",
        ExperimentFilters(search="model", limit=1, offset=1),
    )
    assert result.total == 2
    assert len(result.items) == 1
