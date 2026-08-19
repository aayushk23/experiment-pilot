from __future__ import annotations

import sys
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

if "agent" not in sys.modules:
    package = types.ModuleType("agent")
    package.__path__ = [str(Path(__file__).resolve().parents[2] / "agent")]
    sys.modules["agent"] = package

from agent.experiments import ExperimentStoreError, create_experiment_log_tool


@pytest.mark.asyncio
async def test_experiment_log_degrades_gracefully_when_store_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @dataclass
    class FakeToolSpec:
        name: str
        description: str
        parameters: dict[str, Any]
        handler: Any

    class UnavailableRecorder:
        active_experiment_id = "active-run"

        async def log(self, **_arguments: Any) -> None:
            raise ExperimentStoreError("private/database/path")

    fake_tools = types.ModuleType("agent.core.tools")
    fake_tools.ToolSpec = FakeToolSpec
    monkeypatch.setitem(sys.modules, "agent.core.tools", fake_tools)
    session = types.SimpleNamespace(experiment_recorder=UnavailableRecorder())

    tool = create_experiment_log_tool(session)
    message, success = await tool.handler({"metrics": [{"name": "loss", "value": 1.0}]})

    assert success is False
    assert "storage is unavailable" in message
    assert "private/database/path" not in message
