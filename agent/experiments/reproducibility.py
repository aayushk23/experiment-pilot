"""Deterministic reproducibility classification for experiment records."""

from __future__ import annotations

from .models import (
    TERMINAL_EXPERIMENT_STATUSES,
    ExperimentRun,
    MissingProvenance,
    ModelRole,
    ReproducibilityAssessment,
    ReproducibilityCheck,
    ReproducibilityStatus,
    ToolCallStatus,
)


def assess_reproducibility(run: ExperimentRun) -> ReproducibilityAssessment:
    """Classify a run using provenance fields only, with no LLM judgment."""

    checks = _build_checks(run)
    required_failures = [
        check for check in checks if check.required and not check.passed
    ]
    foundational_keys = {
        "experiment_identity",
        "source_commit",
        "agent_model",
        "environment_fingerprint",
    }
    if any(check.key in foundational_keys for check in required_failures):
        status = ReproducibilityStatus.INSUFFICIENT
    elif required_failures:
        status = ReproducibilityStatus.PARTIAL
    else:
        status = ReproducibilityStatus.COMPLETE
    return ReproducibilityAssessment(
        status=status,
        label=status.label,
        checks=checks,
        assessed_at=run.updated_at,
    )


def refresh_reproducibility(run: ExperimentRun) -> ExperimentRun:
    """Return a copy with a current assessment and deduplicated missing reasons."""

    assessment = assess_reproducibility(run)
    missing_by_field = {item.field: item for item in run.missing_provenance}
    for check in assessment.checks:
        if check.required and not check.passed:
            missing_by_field.setdefault(
                check.key,
                MissingProvenance(
                    field=check.key,
                    reason=check.detail or f"{check.label} was not captured",
                    required=True,
                ),
            )
    return run.model_copy(
        update={
            "reproducibility": assessment,
            "missing_provenance": [
                missing_by_field[key] for key in sorted(missing_by_field)
            ],
        }
    )


def _build_checks(run: ExperimentRun) -> list[ReproducibilityCheck]:
    agent_models = [model for model in run.models if model.role == ModelRole.AGENT]
    revision_models = [model for model in run.models if model.role != ModelRole.AGENT]
    environment_fingerprints = [
        environment.dependency_fingerprint
        for environment in run.environments
        if environment.dependency_fingerprint
    ]
    dataset_revisions = [
        bool(dataset.resolved_revision or dataset.fingerprint)
        for dataset in run.datasets
    ]
    needs_seed = bool(run.jobs or revision_models or run.datasets)
    needs_configuration = bool(run.jobs or revision_models or run.datasets)
    incomplete_jobs = [
        job.job_id
        for job in run.jobs
        if (job.status or "").lower()
        not in {"completed", "succeeded", "failed", "cancelled", "canceled", "error"}
    ]
    unfinished_tools = [
        call.tool_call_id
        for call in run.tool_calls
        if call.status in {ToolCallStatus.PENDING, ToolCallStatus.RUNNING}
    ]

    return [
        _check(
            "experiment_identity",
            "Experiment and session identity",
            bool(run.id and run.owner_id and run.session_id and run.task),
            "Run ID, owner, session, and task must all be present",
        ),
        _check(
            "source_commit",
            "Source commit",
            bool(run.source.commit_sha),
            run.source.error or "Git commit SHA was not captured",
        ),
        _check(
            "source_repository",
            "Source repository",
            bool(run.source.repository_url),
            "A credential-free repository URL was not captured",
        ),
        _check(
            "source_clean",
            "Clean source tree",
            run.source.dirty is False,
            (
                "Source tree contained uncommitted changes"
                if run.source.dirty is True
                else "Source tree cleanliness is unknown"
            ),
        ),
        _check(
            "environment_fingerprint",
            "Software environment fingerprint",
            bool(environment_fingerprints),
            "No dependency fingerprint was captured",
        ),
        _check(
            "agent_model",
            "Agent model identity",
            bool(agent_models and all(model.model_id for model in agent_models)),
            "The agent model ID was not captured",
        ),
        _check(
            "agent_model_provider",
            "Agent model provider",
            bool(agent_models and all(model.provider for model in agent_models)),
            "The agent model provider was not captured",
        ),
        _check(
            "agent_model_revision",
            "Agent model resolved revision",
            bool(
                agent_models and all(model.resolved_revision for model in agent_models)
            ),
            "The agent model resolved revision was not captured",
        ),
        _check(
            "workload_model_revisions",
            "Workload and evaluator model revisions",
            not revision_models
            or all(model.resolved_revision for model in revision_models),
            "At least one workload or evaluator model lacks a resolved revision",
        ),
        _check(
            "dataset_revisions",
            "Dataset revisions or fingerprints",
            not dataset_revisions or all(dataset_revisions),
            "At least one dataset lacks a resolved revision or fingerprint",
        ),
        _check(
            "configuration",
            "Configuration and hyperparameters",
            not needs_configuration or bool(run.configuration or run.hyperparameters),
            "A workload was observed without configuration or hyperparameters",
        ),
        _check(
            "random_seeds",
            "Random seeds",
            not needs_seed or bool(run.seeds),
            "A workload was observed without recorded random seeds",
        ),
        _check(
            "job_terminal_state",
            "External job terminal state",
            not incomplete_jobs,
            "Jobs without a terminal state: " + ", ".join(incomplete_jobs[:10]),
        ),
        _check(
            "tool_terminal_state",
            "Tool call terminal state",
            not unfinished_tools,
            "Tool calls without a terminal state: " + ", ".join(unfinished_tools[:10]),
        ),
        _check(
            "run_terminal_state",
            "Run terminal state",
            run.status in TERMINAL_EXPERIMENT_STATUSES,
            "The run is still active",
            required=False,
        ),
    ]


def _check(
    key: str,
    label: str,
    passed: bool,
    failure_detail: str,
    *,
    required: bool = True,
) -> ReproducibilityCheck:
    return ReproducibilityCheck(
        key=key,
        label=label,
        passed=passed,
        required=required,
        detail=None if passed else failure_detail,
    )
