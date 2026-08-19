"""Persistent session telemetry is sanitized before database writes."""

from types import SimpleNamespace

import pytest

from agent.core.session_persistence import MongoSessionStore, _safe_message_doc


def test_safe_message_doc_scrubs_structured_secrets():
    result = _safe_message_doc(
        {
            "role": "tool",
            "content": {
                "password": "short",
                "prompt_tokens": 12,
            },
        }
    )

    assert result["content"]["password"] == "[REDACTED]"
    assert result["content"]["prompt_tokens"] == 12


@pytest.mark.asyncio
async def test_append_event_scrubs_payload_before_insert(monkeypatch):
    inserted = []

    class _Collection:
        async def insert_one(self, document):
            inserted.append(document)

    store = MongoSessionStore("mongodb://unused", "test")
    store.enabled = True
    store.db = SimpleNamespace(session_events=_Collection())

    async def _next_seq(_counter_id):
        return 1

    monkeypatch.setattr(store, "_next_seq", _next_seq)

    await store.append_event(
        "session-1",
        "tool_call",
        {
            "authorization": "Bearer short",
            "total_tokens": 3,
        },
    )

    assert inserted[0]["data"]["authorization"] == "[REDACTED]"
    assert inserted[0]["data"]["total_tokens"] == 3
