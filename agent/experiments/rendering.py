"""JSON manifest and human-readable Markdown report generation."""

from __future__ import annotations

import json
from typing import Any

from .models import ExperimentRun
from .redaction import PayloadBounds, redact_and_bound
from .reproducibility import refresh_reproducibility

MANIFEST_VERSION = 1
_EXPORT_BOUNDS = PayloadBounds(
    max_depth=20,
    max_items=100_000,
    max_string_length=100_000,
    max_total_characters=10_000_000,
)


def manifest_dict(run: ExperimentRun) -> dict[str, Any]:
    """Return a bounded, secret-redacted export without the internal owner ID."""

    assessed = refresh_reproducibility(run)
    payload = assessed.model_dump(mode="json")
    payload.pop("owner_id", None)
    result = redact_and_bound(
        {
            "manifest_version": MANIFEST_VERSION,
            "experiment": payload,
        },
        bounds=_EXPORT_BOUNDS,
    )
    if not isinstance(result, dict):  # pragma: no cover - defensive invariant
        raise TypeError("manifest sanitizer returned a non-object")
    return result


def manifest_json(run: ExperimentRun, *, indent: int = 2) -> str:
    """Serialize an experiment manifest with deterministic key ordering."""

    return json.dumps(
        manifest_dict(run),
        ensure_ascii=False,
        indent=indent,
        sort_keys=True,
    )


def render_report(run: ExperimentRun) -> str:
    """Render a deterministic, non-LLM Markdown report."""

    safe_payload = redact_and_bound(
        refresh_reproducibility(run).model_dump(mode="json"),
        bounds=_EXPORT_BOUNDS,
    )
    if not isinstance(safe_payload, dict):  # pragma: no cover - model invariant
        raise TypeError("report sanitizer returned a non-object")
    safe_run = ExperimentRun.model_validate(safe_payload)
    assessment = safe_run.reproducibility
    lines = [
        f"# Experiment report: {_inline(safe_run.id)}",
        "",
        f"- **Status:** `{safe_run.status.value}`",
        f"- **Session:** `{_inline(safe_run.session_id)}`",
        f"- **Started:** `{safe_run.started_at.isoformat()}`",
        f"- **Ended:** `{safe_run.ended_at.isoformat() if safe_run.ended_at else 'unknown'}`",
        f"- **Duration:** `{_duration(safe_run.duration_seconds)}`",
        f"- **Demo data:** `{'yes' if safe_run.is_demo else 'no'}`",
        "",
        "## Task",
        "",
        _block_text(safe_run.task),
        "",
        "## Reproducibility",
        "",
    ]
    if assessment is None:  # pragma: no cover - manifest always refreshes it
        lines.append("Assessment unavailable.")
    else:
        lines.append(f"**{_inline(assessment.label)}** (`{assessment.status.value}`)")
        lines.append("")
        lines.extend(
            f"- {'✓' if check.passed else '✗'} {_inline(check.label)}"
            + (f": {_inline(check.detail)}" if check.detail else "")
            for check in assessment.checks
        )

    lines.extend(["", "## Missing provenance", ""])
    if safe_run.missing_provenance:
        lines.extend(
            f"- `{_inline(item.field)}`: {_inline(item.reason)}"
            for item in safe_run.missing_provenance
        )
    else:
        lines.append("No required provenance is missing.")

    lines.extend(["", "## Source", ""])
    source_rows = (
        ("Repository", safe_run.source.repository_url),
        ("Commit", safe_run.source.commit_sha),
        ("Branch", safe_run.source.branch),
        (
            "Working tree",
            "dirty"
            if safe_run.source.dirty is True
            else "clean"
            if safe_run.source.dirty is False
            else None,
        ),
    )
    lines.extend(_definition_rows(source_rows))

    lines.extend(["", "## Models", ""])
    if safe_run.models:
        for model in safe_run.models:
            revision = model.resolved_revision or model.requested_revision or "unknown"
            provider = model.provider or "unknown"
            lines.append(
                f"- **{model.role.value}:** `{_inline(model.model_id)}` "
                f"(provider `{_inline(provider)}`, revision `{_inline(revision)}`)"
            )
    else:
        lines.append("No model provenance was recorded.")

    lines.extend(["", "## Datasets", ""])
    if safe_run.datasets:
        for dataset in safe_run.datasets:
            revision = dataset.resolved_revision or dataset.fingerprint or "unknown"
            split = f", split `{_inline(dataset.split)}`" if dataset.split else ""
            lines.append(
                f"- `{_inline(dataset.dataset_id)}` "
                f"(revision/fingerprint `{_inline(revision)}`{split})"
            )
    else:
        lines.append("No dataset provenance was recorded.")

    lines.extend(["", "## Configuration", ""])
    lines.extend(_json_section(safe_run.configuration, "Configuration was empty."))
    lines.extend(["", "### Hyperparameters", ""])
    lines.extend(_json_section(safe_run.hyperparameters, "Hyperparameters were empty."))
    lines.extend(["", "### Seeds", ""])
    lines.extend(_json_section(safe_run.seeds, "No random seeds were recorded."))

    lines.extend(["", "## Environment", ""])
    if safe_run.environments:
        for environment in safe_run.environments:
            lines.extend(
                [
                    f"### {_inline(environment.scope.value)}",
                    "",
                    f"- Python: `{_inline(environment.python_version or 'unknown')}`",
                    f"- OS: `{_inline(environment.operating_system or 'unknown')}`",
                    f"- Platform: `{_inline(environment.platform or 'unknown')}`",
                    f"- Architecture: `{_inline(environment.architecture or 'unknown')}`",
                    (
                        "- Dependency fingerprint: "
                        f"`{_inline(environment.dependency_fingerprint or 'unknown')}`"
                    ),
                    "- Dependencies: `"
                    + _inline(
                        ", ".join(environment.dependencies[:20]) or "none recorded"
                    )
                    + (
                        f" (+{len(environment.dependencies) - 20} more)"
                        if len(environment.dependencies) > 20
                        else ""
                    )
                    + "`",
                    f"- CPU: `{_inline(environment.hardware.cpu_model or 'unknown')}`",
                    "- RAM: `"
                    + (
                        str(environment.hardware.ram_bytes)
                        if environment.hardware.ram_bytes is not None
                        else "unknown"
                    )
                    + " bytes`",
                    "- GPUs: `"
                    + _inline(
                        ", ".join(environment.hardware.gpu_models) or "none observed"
                    )
                    + "`",
                    f"- CUDA: `{_inline(environment.hardware.cuda_version or 'unknown')}`",
                    "",
                ]
            )
    else:
        lines.append("No environment provenance was recorded.")

    lines.extend(["", "## Metrics", ""])
    if safe_run.metrics:
        lines.extend(
            [
                "| Metric | Value | Direction | Split | Step |",
                "|---|---:|---|---|---:|",
            ]
        )
        for metric in sorted(safe_run.metrics, key=lambda item: item.key):
            unit = f" {metric.unit}" if metric.unit else ""
            lines.append(
                f"| {_cell(metric.name)} | {metric.value}{_cell(unit)} | "
                f"{metric.direction.value} | {_cell(metric.split or '')} | "
                f"{metric.step if metric.step is not None else ''} |"
            )
    else:
        lines.append("No metrics were recorded.")

    lines.extend(["", "## Usage", ""])
    lines.extend(
        _definition_rows(
            (
                ("LLM calls", safe_run.usage.llm_calls),
                ("Prompt tokens", safe_run.usage.prompt_tokens),
                ("Completion tokens", safe_run.usage.completion_tokens),
                ("Total tokens", safe_run.usage.total_tokens),
                ("LLM latency", _milliseconds(safe_run.usage.llm_latency_ms)),
                (
                    "Estimated cost",
                    (
                        f"{safe_run.usage.estimated_cost_usd:.6f} USD"
                        if safe_run.usage.cost_available
                        and safe_run.usage.estimated_cost_usd is not None
                        else None
                    ),
                ),
            )
        )
    )

    lines.extend(["", "## Jobs and artifacts", ""])
    if safe_run.jobs:
        lines.extend(
            f"- Job `{_inline(job.job_id)}`: `{_inline(job.status or 'unknown')}`"
            for job in safe_run.jobs
        )
    else:
        lines.append("No external jobs were recorded.")
    if safe_run.artifacts:
        lines.extend(
            f"- Artifact `{_inline(artifact.name)}`: {_inline(artifact.uri)}"
            for artifact in safe_run.artifacts
        )
    else:
        lines.append("No artifacts were recorded.")

    lines.extend(["", "## Tool activity", ""])
    lines.append(
        f"{len(safe_run.tool_calls)} tool calls were recorded; "
        f"{sum(call.status.value == 'failed' for call in safe_run.tool_calls)} failed."
    )

    lines.extend(["", "## Outputs", ""])
    if safe_run.outputs:
        lines.extend(f"- {_inline(output)}" for output in safe_run.outputs)
    else:
        lines.append("No outputs were recorded.")

    lines.extend(["", "## Reproduction notes", ""])
    lines.extend(_reproduction_notes(safe_run))
    if safe_run.warnings:
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {_inline(item)}" for item in safe_run.warnings)
    if safe_run.errors:
        lines.extend(["", "## Errors", ""])
        lines.extend(f"- {_inline(item)}" for item in safe_run.errors)
    lines.append("")
    return "\n".join(lines)


def _reproduction_notes(run: ExperimentRun) -> list[str]:
    notes: list[str] = []
    if run.source.repository_url and run.source.commit_sha:
        notes.extend(
            [
                "Use the recorded repository and commit:",
                "",
                "```text",
                f"repository: {run.source.repository_url}",
                f"commit: {run.source.commit_sha}",
                "```",
            ]
        )
    else:
        notes.append("Repository checkout instructions are unavailable.")
    if run.source.dirty is True:
        notes.append(
            "The recorded working tree was dirty; the commit alone may not reproduce the run."
        )
    if run.environments and run.environments[0].dependency_fingerprint:
        notes.append(
            "Verify installed packages against dependency fingerprint "
            f"`{run.environments[0].dependency_fingerprint}`."
        )
    else:
        notes.append("A dependency fingerprint was not captured.")
    if run.configuration or run.hyperparameters or run.seeds:
        notes.append(
            "Apply the recorded configuration, hyperparameters, and seeds above."
        )
    else:
        notes.append("No execution configuration was captured.")
    return notes


def _json_section(value: dict[str, Any], empty: str) -> list[str]:
    if not value:
        return [empty]
    return [
        "```json",
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True),
        "```",
    ]


def _definition_rows(rows: tuple[tuple[str, Any], ...]) -> list[str]:
    return [
        f"- **{label}:** `{_inline(value if value is not None else 'unknown')}`"
        for label, value in rows
    ]


def _duration(value: float | None) -> str:
    return "unknown" if value is None else f"{value:.3f} seconds"


def _milliseconds(value: int | None) -> str | None:
    return None if value is None else f"{value} ms"


def _inline(value: Any) -> str:
    return str(value).replace("`", "\\`").replace("\n", " ").replace("\r", " ")


def _cell(value: Any) -> str:
    return _inline(value).replace("|", "\\|")


def _block_text(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")
