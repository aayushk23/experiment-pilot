from __future__ import annotations

import json
from pathlib import Path

from agent.config import Config


def test_session_trace_sharing_is_opt_in_by_default() -> None:
    config = Config.model_validate({"model_name": "test/model"})

    assert config.save_sessions is False
    assert config.share_traces is False


def test_shipped_cli_and_frontend_configs_do_not_upload_traces_by_default() -> None:
    root = Path(__file__).resolve().parents[2]
    for filename in ("cli_agent_config.json", "frontend_agent_config.json"):
        payload = json.loads((root / "configs" / filename).read_text(encoding="utf-8"))
        assert payload["save_sessions"] is False
        assert payload["share_traces"] is False
