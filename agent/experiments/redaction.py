"""Recursive secret redaction and deterministic payload bounding."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import SplitResult, urlsplit, urlunsplit

REDACTED = "[REDACTED]"
TRUNCATED = "[TRUNCATED]"

_SENSITIVE_KEY = re.compile(
    r"(?:^|[_\-.])(?:api[_-]?key|access[_-]?key|auth(?:orization)?|bearer|"
    r"client[_-]?secret|cookie|credential|passwd|password|private[_-]?key|"
    r"refresh[_-]?token|secret|session[_-]?token|token)(?:$|[_\-.])",
    re.IGNORECASE,
)
_ALLOWED_COMPACT_TOKEN_KEYS = {
    "cachecreationtokens",
    "cachereadtokens",
    "cachedtokens",
    "completiontokens",
    "inputtokens",
    "maxtokens",
    "mintokens",
    "outputtokens",
    "prompttokens",
    "tokencount",
    "totaltokens",
}
_SENSITIVE_COMPACT_SUFFIXES = (
    "accesskey",
    "accesstoken",
    "apikey",
    "authorization",
    "bearer",
    "clientsecret",
    "cookie",
    "credential",
    "password",
    "passwd",
    "privatekey",
    "refreshtoken",
    "secret",
    "sessiontoken",
)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:hf|gh[opusr])_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(
        r"(?i)(api[_-]?key|password|secret|token)\s*[=:]\s*"
        r"(['\"]?)[^\s,'\";&]+\2"
    ),
)


@dataclass(slots=True)
class PayloadBounds:
    """Limits applied by :func:`redact_and_bound`."""

    max_depth: int = 10
    max_items: int = 500
    max_string_length: int = 10_000
    max_total_characters: int = 1_000_000


@dataclass(slots=True)
class _Budget:
    remaining_items: int
    remaining_characters: int


def is_sensitive_key(key: object) -> bool:
    """Return whether a mapping key conventionally contains a secret."""

    raw = str(key)
    compact = re.sub(r"[^a-z0-9]", "", raw.lower())
    if compact in _ALLOWED_COMPACT_TOKEN_KEYS:
        return False
    return (
        bool(_SENSITIVE_KEY.search(raw))
        or compact.endswith(_SENSITIVE_COMPACT_SUFFIXES)
        or compact.endswith(("token", "tokens"))
    )


def redact_string(value: str) -> str:
    """Remove known inline credentials and URL user information."""

    redacted = value
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(REDACTED, redacted)
    return _redact_url_credentials(redacted)


def redact_and_bound(
    value: Any,
    *,
    bounds: PayloadBounds | None = None,
) -> Any:
    """Return a JSON-compatible, redacted, bounded representation.

    Mapping keys are sorted so that truncation is deterministic. Unknown values
    remain ``None``; they are never changed to zero or an empty string.
    """

    limits = bounds or PayloadBounds()
    budget = _Budget(
        remaining_items=max(limits.max_items, 0),
        remaining_characters=max(limits.max_total_characters, 0),
    )
    return _walk(value, limits=limits, budget=budget, depth=0, reserve_items=0)


def bounded_preview(value: Any, *, max_length: int = 2_000) -> tuple[str, str]:
    """Return a redacted preview and SHA-256 of the complete redacted value."""

    complete_redacted = _redact_complete(value)
    if isinstance(complete_redacted, str):
        serialized = complete_redacted
    else:
        serialized = json.dumps(
            complete_redacted,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
    digest = hashlib.sha256(serialized.encode("utf-8", errors="replace")).hexdigest()
    if len(serialized) <= max_length:
        return serialized, digest
    kept = max(max_length - len(TRUNCATED) - 1, 0)
    return f"{serialized[:kept]}\u2026{TRUNCATED}", digest


def _redact_complete(
    value: Any,
    *,
    depth: int = 0,
    seen: set[int] | None = None,
) -> Any:
    """Redact without truncation for a complete content digest."""

    if depth > 100:
        return "[MAX_DEPTH]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, bytes):
        return redact_string(value.decode("utf-8", errors="replace"))
    tracked = seen if seen is not None else set()
    if isinstance(value, Mapping):
        identity = id(value)
        if identity in tracked:
            return "[CYCLE]"
        tracked.add(identity)
        try:
            return {
                str(key): (
                    REDACTED
                    if is_sensitive_key(key)
                    else _redact_complete(item, depth=depth + 1, seen=tracked)
                )
                for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            }
        finally:
            tracked.remove(identity)
    if isinstance(value, Sequence):
        identity = id(value)
        if identity in tracked:
            return "[CYCLE]"
        tracked.add(identity)
        try:
            return [
                _redact_complete(item, depth=depth + 1, seen=tracked) for item in value
            ]
        finally:
            tracked.remove(identity)
    return redact_string(str(value))


def sanitize_url(value: str | None) -> str | None:
    """Strip URL credentials and query/fragment values from a provenance URL."""

    if value is None:
        return None
    candidate = value.strip()
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return redact_string(candidate)
    if not parsed.scheme or not parsed.netloc:
        return redact_string(candidate)
    hostname = parsed.hostname or ""
    if parsed.port is not None:
        hostname = f"{hostname}:{parsed.port}"
    sanitized = SplitResult(parsed.scheme, hostname, parsed.path, "", "")
    return urlunsplit(sanitized)


def _walk(
    value: Any,
    *,
    limits: PayloadBounds,
    budget: _Budget,
    depth: int,
    reserve_items: int,
) -> Any:
    if depth > limits.max_depth:
        return "[MAX_DEPTH]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _bounded_string(redact_string(value), limits, budget)
    if isinstance(value, bytes):
        return _bounded_string(value.decode("utf-8", errors="replace"), limits, budget)
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        ordered = sorted(value.items(), key=lambda item: str(item[0]))
        for index, (raw_key, raw_value) in enumerate(ordered):
            sibling_reserve = reserve_items + len(ordered) - index - 1
            if budget.remaining_items <= sibling_reserve:
                result["__truncated__"] = TRUNCATED
                break
            budget.remaining_items -= 1
            key = _bounded_string(str(raw_key), limits, budget)
            if is_sensitive_key(key):
                result[key] = REDACTED
            else:
                result[key] = _walk(
                    raw_value,
                    limits=limits,
                    budget=budget,
                    depth=depth + 1,
                    reserve_items=sibling_reserve,
                )
        return result
    if isinstance(value, Sequence):
        result_list: list[Any] = []
        for item in value:
            if budget.remaining_items <= reserve_items:
                result_list.append(TRUNCATED)
                break
            budget.remaining_items -= 1
            result_list.append(
                _walk(
                    item,
                    limits=limits,
                    budget=budget,
                    depth=depth + 1,
                    reserve_items=reserve_items,
                )
            )
        return result_list
    return _bounded_string(redact_string(str(value)), limits, budget)


def _bounded_string(value: str, limits: PayloadBounds, budget: _Budget) -> str:
    allowed = min(limits.max_string_length, budget.remaining_characters)
    if len(value) <= allowed:
        budget.remaining_characters -= len(value)
        return value
    marker = f"\u2026{TRUNCATED}"
    kept = max(allowed - len(marker), 0)
    budget.remaining_characters = max(budget.remaining_characters - allowed, 0)
    return f"{value[:kept]}{marker}" if allowed else TRUNCATED


def _redact_url_credentials(value: str) -> str:
    """Redact user information in URLs embedded as a complete string."""

    try:
        parsed = urlsplit(value)
    except ValueError:
        return value
    if not parsed.scheme or not parsed.netloc or "@" not in parsed.netloc:
        return value
    host = parsed.hostname or ""
    if parsed.port is not None:
        host = f"{host}:{parsed.port}"
    return urlunsplit(
        SplitResult(
            parsed.scheme,
            f"{REDACTED}@{host}",
            parsed.path,
            parsed.query,
            parsed.fragment,
        )
    )
