"""Safe provenance helpers for Hugging Face Jobs submissions."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from .redaction import redact_string

MAX_JOB_DEPENDENCIES = 100
MAX_JOB_DEPENDENCY_LENGTH = 512


def submitted_payload_sha256(arguments: Mapping[str, Any]) -> str | None:
    """Hash the exact submitted script or canonical command without returning it."""

    if arguments.get("script") is not None:
        payload = arguments["script"]
    elif arguments.get("command") is not None:
        payload = arguments["command"]
    else:
        return None
    if isinstance(payload, str):
        serialized = payload
    else:
        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
            default=str,
        )
    return hashlib.sha256(serialized.encode("utf-8", errors="replace")).hexdigest()


def bounded_job_dependencies(value: Any) -> list[str]:
    """Return a short, redacted dependency inventory safe for event persistence."""

    if not isinstance(value, (list, tuple)):
        return []
    result: list[str] = []
    for dependency in value[:MAX_JOB_DEPENDENCIES]:
        safe = redact_string(str(dependency))
        if len(safe) > MAX_JOB_DEPENDENCY_LENGTH:
            safe = f"{safe[: MAX_JOB_DEPENDENCY_LENGTH - 12]}…[TRUNCATED]"
        result.append(safe)
    return result
