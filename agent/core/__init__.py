"""Core agent public API with lazy tool exports."""

from __future__ import annotations

from typing import Any

__all__ = [
    "ToolRouter",
    "ToolSpec",
    "create_builtin_tools",
]


def __getattr__(name: str) -> Any:
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    from agent.core.tools import ToolRouter, ToolSpec, create_builtin_tools

    exports = {
        "ToolRouter": ToolRouter,
        "ToolSpec": ToolSpec,
        "create_builtin_tools": create_builtin_tools,
    }
    globals().update(exports)
    return exports[name]


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
