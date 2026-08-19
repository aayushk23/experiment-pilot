"""LLM cost provenance distinguishes unavailable values from measured zero."""

from types import SimpleNamespace

import pytest

from agent.core.telemetry import record_llm_call


class _Session:
    def __init__(self) -> None:
        self.events = []

    async def send_event(self, event) -> None:
        self.events.append(event)


@pytest.mark.asyncio
async def test_unknown_completion_cost_is_marked_unavailable(monkeypatch):
    def unavailable(**_):
        raise ValueError("unknown model pricing")

    monkeypatch.setattr("litellm.completion_cost", unavailable)
    session = _Session()

    result = await record_llm_call(
        session,
        model="provider/unknown",
        response=SimpleNamespace(usage={}),
        latency_ms=12,
        finish_reason="stop",
    )

    assert result["cost_usd"] == 0.0
    assert result["cost_available"] is False
    assert result["cost_source"] == "unavailable"
    assert session.events[0].data["cost_available"] is False


@pytest.mark.asyncio
async def test_reliably_reported_zero_cost_is_available(monkeypatch):
    monkeypatch.setattr("litellm.completion_cost", lambda **_: 0.0)
    session = _Session()

    result = await record_llm_call(
        session,
        model="local/test",
        response=SimpleNamespace(usage={}),
        latency_ms=4,
        finish_reason="stop",
    )

    assert result["cost_usd"] == 0.0
    assert result["cost_available"] is True
    assert result["cost_source"] == "litellm_completion_cost"
