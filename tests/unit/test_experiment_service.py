from __future__ import annotations

import json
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

from agent.experiments import (
    ExperimentRecorder,
    ExperimentService,
    ExperimentStatus,
    ToolCallStatus,
    create_experiment_log_tool,
)


@pytest.mark.asyncio
async def test_recorder_captures_usage_tool_state_and_final_response(
    tmp_path: Path,
) -> None:
    service = ExperimentService(data_dir=tmp_path)
    recorder = ExperimentRecorder(
        service,
        owner_id="owner-a",
        session_id="session-a",
        model_id="agent-model",
        model_provider="provider-a",
        cwd=tmp_path,
    )
    await recorder.begin("Run the experiment")
    await recorder.observe_event(
        "llm_call",
        {
            "prompt_tokens": 0,
            "completion_tokens": 4,
            "total_tokens": 4,
            "latency_ms": 20,
            "cost_usd": 0.0,
            "cost_available": False,
        },
    )
    await recorder.tool_started("call-1", "example", {"accessToken": "secret"})
    await recorder.observe_event(
        "tool_state_change",
        {"tool_call_id": "call-1", "state": "abandoned"},
    )
    await recorder.observe_event(
        "turn_complete",
        {"final_response": "done hf_abcdefghijklmnopqrstuvwxyz"},
    )

    saved = await service.require(recorder.active_experiment_id, "owner-a")
    assert saved.status == ExperimentStatus.COMPLETED
    assert saved.usage.prompt_tokens == 0
    assert saved.usage.estimated_cost_usd is None
    assert saved.usage.cost_available is False
    assert saved.tool_calls[0].arguments["accessToken"] == "[REDACTED]"
    assert saved.tool_calls[0].status == ToolCallStatus.CANCELLED
    assert saved.outputs == ["done [REDACTED]"]
    await service.close()


@pytest.mark.asyncio
async def test_recorder_resume_finds_waiting_approval_run(tmp_path: Path) -> None:
    service = ExperimentService(data_dir=tmp_path)
    first = ExperimentRecorder(
        service,
        owner_id="owner-a",
        session_id="session-a",
        cwd=tmp_path,
    )
    active = await first.begin("Await approval")
    await first.observe_event("approval_required", {})

    restored = ExperimentRecorder(
        service,
        owner_id="owner-a",
        session_id="session-a",
        cwd=tmp_path,
    )
    resumed = await restored.resume()
    assert resumed is not None
    assert resumed.id == active.id
    assert resumed.status == ExperimentStatus.WAITING_APPROVAL
    await service.close()


@pytest.mark.asyncio
async def test_experiment_log_tool_records_metadata_and_noops_without_run(
    monkeypatch,
    tmp_path: Path,
) -> None:
    @dataclass
    class FakeToolSpec:
        name: str
        description: str
        parameters: dict[str, Any]
        handler: Any

    fake_tools = types.ModuleType("agent.core.tools")
    fake_tools.ToolSpec = FakeToolSpec
    monkeypatch.setitem(sys.modules, "agent.core.tools", fake_tools)

    service = ExperimentService(data_dir=tmp_path)
    recorder = ExperimentRecorder(
        service,
        owner_id="owner-a",
        session_id="session-a",
        cwd=tmp_path,
    )
    session = types.SimpleNamespace(experiment_recorder=recorder)
    tool = create_experiment_log_tool(session)
    message, success = await tool.handler(
        {"metrics": [{"name": "accuracy", "value": 0.9}]}
    )
    assert success is True
    assert message == "No active experiment; nothing was recorded."

    await recorder.begin("Log metadata")
    message, success = await tool.handler(
        {
            "metrics": [
                {
                    "name": "accuracy",
                    "value": 0.9,
                    "direction": "maximize",
                }
            ],
            "hyperparameters": {"learning_rate": 0.001},
            "seeds": {"training": 42},
        }
    )
    result = json.loads(message)
    assert success is True
    assert result["metrics_recorded"] == 1
    assert recorder.active_run.metrics[0].name == "accuracy"
    assert recorder.active_run.seeds == {"training": 42}
    await service.close()
