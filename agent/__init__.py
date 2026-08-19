"""ML Intern agent package with a lightweight import boundary.

The legacy ``submission_loop`` export is resolved on demand.
"""

from __future__ import annotations

from typing import Any

# Keep experiment storage, API schemas, and local CLI imports lightweight.

__all__ = ["submission_loop"]


def _load_submission_loop() -> Any:
    import litellm

    # Preserve the historical process-wide LiteLLM behavior before loading
    # the agent loop that consumes it.
    litellm.drop_params = True
    litellm.suppress_debug_info = True
    litellm.modify_params = True

    from agent.core.agent_loop import submission_loop

    return submission_loop


def __getattr__(name: str) -> Any:
    if name != "submission_loop":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = _load_submission_loop()
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
