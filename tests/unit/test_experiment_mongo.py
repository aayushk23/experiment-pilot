from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from pathlib import Path

if "agent" not in sys.modules:
    package = types.ModuleType("agent")
    package.__path__ = [str(Path(__file__).resolve().parents[2] / "agent")]
    sys.modules["agent"] = package

from agent.experiments import ExperimentFilters, ExperimentRun
from agent.experiments.storage import (
    _mongo_document,
    _mongo_query,
    _mongo_storage_key,
)


def test_mongo_keys_are_owner_scoped_and_dates_use_canonical_utc() -> None:
    timestamp = datetime(2026, 4, 1, tzinfo=UTC)
    run = ExperimentRun(
        id="shared-id",
        owner_id="owner-a",
        session_id="session-a",
        task="Mongo serialization",
        started_at=timestamp,
        updated_at=timestamp,
    )
    document = _mongo_document(run)
    query = _mongo_query(
        "owner-a",
        ExperimentFilters(date_from=timestamp, date_to=timestamp),
    )

    assert document["started_at"] == "2026-04-01T00:00:00Z"
    assert query["started_at"] == {
        "$gte": document["started_at"],
        "$lte": document["started_at"],
    }
    assert _mongo_storage_key("owner-a", "shared-id") != _mongo_storage_key(
        "owner-b", "shared-id"
    )
