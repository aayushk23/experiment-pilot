"""Secret scrubbing for session trajectories before upload.

Users frequently paste HF / API / GitHub tokens into the chat, or scripts echo
them via env dumps. This module applies regex-based redaction to any string
value found recursively in a trajectory payload. The goal is best-effort —
strict formats are matched; we won't catch free-form leaks like "my password
is hunter2".
"""

from __future__ import annotations

import re
from typing import Any

# Each entry: (compiled regex, replacement placeholder).
# Patterns are conservative: they only match tokens with the canonical prefix
# and a minimum body length so we don't paint over normal text.
_PATTERNS: list[tuple[re.Pattern, str]] = [
    # Hugging Face tokens: hf_[A-Za-z0-9]{30,}
    (re.compile(r"hf_[A-Za-z0-9]{30,}"), "[REDACTED_HF_TOKEN]"),
    # Provider API keys with common sk-* prefixes.
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"), "[REDACTED_PROVIDER_API_KEY]"),
    (re.compile(r"sk-(?!ant-)[A-Za-z0-9_\-]{40,}"), "[REDACTED_PROVIDER_API_KEY]"),
    # GitHub classic PATs: ghp_, gho_, ghu_, ghs_, ghr_ followed by 36+ chars
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"), "[REDACTED_GITHUB_TOKEN]"),
    # GitHub fine-grained PATs: github_pat_<alphanumeric_underscore>
    (re.compile(r"github_pat_[A-Za-z0-9_]{36,}"), "[REDACTED_GITHUB_TOKEN]"),
    # AWS access key IDs: AKIA / ASIA + 16 uppercase alnum
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), "[REDACTED_AWS_KEY_ID]"),
    # Generic 'Bearer <token>' header values
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.=]{20,}"), "Bearer [REDACTED]"),
]

# Env-var-like exports: we scrub the value but keep the name so callers can
# still see which secret was referenced. Covers `KEY=value` and `KEY: value`
# when the key looks secret-y.
_SECRETY_NAMES = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:TOKEN|API_KEY|SECRET|PASSWORD|ACCESS_KEY_ID))"
    r"\s*[:=]\s*([^\s\"']+)"
)

# Structured payloads need key-aware protection as well as value-pattern
# matching. Short or non-standard secrets (for example ``{"password": "x"}``)
# cannot be identified reliably from their value alone, while the field name is
# an unambiguous signal. Normalising separators keeps camelCase, kebab-case and
# environment-variable spellings under the same policy.
_SENSITIVE_KEY_PARTS = {
    "apikey",
    "accesskey",
    "authorization",
    "clientsecret",
    "cookie",
    "credential",
    "credentials",
    "password",
    "passwd",
    "privatekey",
    "secret",
    "secretkey",
    "sessioncookie",
}
_SENSITIVE_TOKEN_KEYS = {
    "accesstoken",
    "apitoken",
    "authtoken",
    "bearertoken",
    "csrftoken",
    "githubtoken",
    "hftoken",
    "idtoken",
    "oauthtoken",
    "refreshtoken",
    "sessiontoken",
    "slackbottoken",
    "token",
}
_REDACTED_VALUE = "[REDACTED]"


def _normalized_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def is_sensitive_key(value: Any) -> bool:
    """Return whether a structured field name denotes secret material."""
    key = _normalized_key(value)
    return bool(key) and (
        key in _SENSITIVE_TOKEN_KEYS
        or any(key.endswith(part) for part in _SENSITIVE_KEY_PARTS)
    )


def _scrub_field(key: Any, value: Any) -> Any:
    if not is_sensitive_key(key):
        return scrub(value)
    if isinstance(value, str):
        patterned = scrub_string(value)
        if patterned != value:
            return patterned
    return _REDACTED_VALUE


def scrub_string(s: str) -> str:
    """Apply all redaction patterns to a single string. Safe on non-strings."""
    if not isinstance(s, str) or not s:
        return s
    out = s
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    out = _SECRETY_NAMES.sub(lambda m: f"{m.group(1)}=[REDACTED]", out)
    return out


def scrub(obj: Any) -> Any:
    """Recursively scrub every string value in a nested dict/list structure.

    Returns a new object — inputs are not mutated."""
    if isinstance(obj, str):
        return scrub_string(obj)
    if isinstance(obj, dict):
        return {k: _scrub_field(k, v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(scrub(v) for v in obj)
    return obj
