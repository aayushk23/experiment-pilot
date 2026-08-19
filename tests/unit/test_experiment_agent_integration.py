from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agent import experiments
from agent.config import Config
from agent.core import agent_loop
from agent.core.agent_loop import (
    _ensure_experiment_recorder,
    finalize_session_experiment,
    process_submission,
)
from agent.core.session import Event, OpType, Session
from agent.core.tools import ToolRouter, ToolSpec
from agent.experiments import ExperimentService, ExperimentStatus


class _SessionToolRouter:
    def __init__(self) -> None:
        self.tools: dict[str, ToolSpec] = {}

    def register_tool(self, tool: ToolSpec) -> None:
        self.tools[tool.name] = tool

    def get_tool_specs_for_llm(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in self.tools.values()
        ]


class _RecordingRecorder:
    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []
        self.started: list[tuple[str, str, dict]] = []
        self.finished: list[tuple[str, str, object, bool]] = []

    async def observe_event(self, event_type, data) -> None:
        self.events.append((event_type, data))

    async def tool_started(self, call_id, name, arguments) -> None:
        self.started.append((call_id, name, arguments))

    async def tool_finished(self, call_id, name, output, success) -> None:
        self.finished.append((call_id, name, output, success))


def _config() -> Config:
    return Config.model_validate(
        {"model_name": "test/model", "save_sessions": False, "share_traces": False}
    )


@pytest.mark.asyncio
async def test_session_exposes_experiment_log_and_observes_events() -> None:
    router = _SessionToolRouter()
    session = Session(
        asyncio.Queue(),
        config=_config(),
        tool_router=router,
        context_manager=SimpleNamespace(items=[]),
        session_id="session-provenance",
    )
    recorder = _RecordingRecorder()
    session.experiment_recorder = recorder

    assert "experiment_log" in router.tools

    await session.send_event(Event(event_type="processing", data={"message": "run"}))

    assert recorder.events == [("processing", {"message": "run"})]
    queued = await session.event_queue.get()
    assert queued.event_type == "processing"


@pytest.mark.asyncio
async def test_tool_router_records_success_and_failure() -> None:
    router = ToolRouter({})
    recorder = _RecordingRecorder()
    session = SimpleNamespace(experiment_recorder=recorder)

    async def succeeds(arguments):
        return f"value={arguments['value']}", True

    async def fails(_arguments):
        raise RuntimeError("tool exploded")

    router.register_tool(
        ToolSpec("recorded_success", "test", {"type": "object"}, succeeds)
    )
    router.register_tool(
        ToolSpec("recorded_failure", "test", {"type": "object"}, fails)
    )

    result = await router.call_tool(
        "recorded_success", {"value": 3}, session=session, tool_call_id="call-ok"
    )
    assert result == ("value=3", True)
    assert recorder.started[0] == ("call-ok", "recorded_success", {"value": 3})
    assert recorder.finished[0] == (
        "call-ok",
        "recorded_success",
        "value=3",
        True,
    )

    with pytest.raises(RuntimeError, match="tool exploded"):
        await router.call_tool(
            "recorded_failure", {}, session=session, tool_call_id="call-fail"
        )
    assert recorder.finished[-1] == (
        "call-fail",
        "recorded_failure",
        "RuntimeError: tool exploded",
        False,
    )


@pytest.mark.asyncio
async def test_user_submission_abandons_approval_before_starting_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    async def abandon(_session) -> None:
        calls.append("abandon")

    async def begin(_session, task: str) -> None:
        assert task == "train a classifier"
        calls.append("begin")

    async def run(_session, text: str) -> None:
        assert text == "train a classifier"
        calls.append("run")

    monkeypatch.setattr(agent_loop.Handlers, "_abandon_pending_approval", abandon)
    monkeypatch.setattr(agent_loop, "_begin_experiment", begin)
    monkeypatch.setattr(agent_loop.Handlers, "run_agent", run)
    session = SimpleNamespace(pending_approval={"tool_calls": []})
    submission = SimpleNamespace(
        operation=SimpleNamespace(
            op_type=OpType.USER_INPUT,
            data={"text": "train a classifier"},
        )
    )

    assert await process_submission(session, submission)
    assert calls == ["abandon", "begin", "run"]


@pytest.mark.asyncio
async def test_approval_restores_recorder_before_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ensure = AsyncMock()
    execute = AsyncMock()
    monkeypatch.setattr(agent_loop, "_ensure_experiment_recorder", ensure)
    monkeypatch.setattr(agent_loop.Handlers, "exec_approval", execute)
    session = SimpleNamespace()
    approvals = [{"tool_call_id": "call-1", "approved": True}]
    submission = SimpleNamespace(
        operation=SimpleNamespace(
            op_type=OpType.EXEC_APPROVAL,
            data={"approvals": approvals},
        )
    )

    assert await process_submission(session, submission)
    ensure.assert_awaited_once_with(session, resume=True)
    execute.assert_awaited_once_with(session, approvals)


@pytest.mark.asyncio
async def test_recorder_rebinds_after_session_rotation_and_model_change(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    service = ExperimentService(data_dir=tmp_path)

    async def get_service():
        return service

    monkeypatch.setattr(experiments, "get_experiment_service", get_service)
    session = SimpleNamespace(
        experiment_recorder=None,
        user_id="owner-a",
        session_id="session-one",
        config=SimpleNamespace(model_name="model-a"),
    )

    first = await _ensure_experiment_recorder(session, resume=True)
    session.session_id = "session-two"
    session.config.model_name = "model-b:novita"
    second = await _ensure_experiment_recorder(session, resume=True)

    assert first is not second
    assert second.session_id == "session-two"
    assert second.model_id == "model-b:novita"
    assert second.model_provider == "novita"
    await service.close()


@pytest.mark.asyncio
async def test_finalizer_resumes_and_closes_restored_active_run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    service = ExperimentService(data_dir=tmp_path)
    active = await service.start_run(
        owner_id="owner-a",
        session_id="restored-session",
        task="await approval",
        collect_provenance=False,
    )

    async def get_service():
        return service

    monkeypatch.setattr(experiments, "get_experiment_service", get_service)
    session = SimpleNamespace(
        experiment_recorder=None,
        user_id="owner-a",
        session_id="restored-session",
        config=SimpleNamespace(model_name="model-a"),
    )

    await finalize_session_experiment(session, warning="runtime ended")

    saved = await service.require(active.id, "owner-a")
    assert saved.status == ExperimentStatus.INTERRUPTED
    assert "runtime ended" in saved.warnings
    await service.close()
