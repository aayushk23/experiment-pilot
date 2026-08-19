"""Structured secret-redaction regression tests."""

from agent.core.redact import is_sensitive_key, scrub


def test_sensitive_field_names_redact_short_non_pattern_values():
    payload = {
        "password": "x",
        "nested": {
            "api_key": "tiny",
            "Authorization": "Basic abc",
            "clientSecret": "also-short",
            "apiToken": "api-short",
            "sessionToken": "session-short",
            "idToken": "identity-short",
            "secretKey": "secret-short",
            "aws_secret_access_key": "aws-short",
        },
    }

    assert scrub(payload) == {
        "password": "[REDACTED]",
        "nested": {
            "api_key": "[REDACTED]",
            "Authorization": "[REDACTED]",
            "clientSecret": "[REDACTED]",
            "apiToken": "[REDACTED]",
            "sessionToken": "[REDACTED]",
            "idToken": "[REDACTED]",
            "secretKey": "[REDACTED]",
            "aws_secret_access_key": "[REDACTED]",
        },
    }


def test_token_usage_fields_are_not_mistaken_for_credentials():
    payload = {
        "prompt_tokens": 12,
        "completion_tokens": 5,
        "total_tokens": 17,
        "token": "credential-value",
        "hf_token": "another-credential",
    }

    assert scrub(payload) == {
        "prompt_tokens": 12,
        "completion_tokens": 5,
        "total_tokens": 17,
        "token": "[REDACTED]",
        "hf_token": "[REDACTED]",
    }
    assert not is_sensitive_key("total_tokens")
