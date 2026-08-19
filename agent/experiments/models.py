"""Domain models for ExperimentPilot experiment provenance.

The models deliberately distinguish unknown values (``None``) from measured
zeroes and pair missing values with ``MissingProvenance`` reasons.  This keeps
exports honest when a collector is unavailable or an external service cannot
resolve a revision.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from math import isfinite
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> datetime:
    """Return an aware UTC timestamp."""

    return datetime.now(UTC)


class ExperimentModel(BaseModel):
    """Base class with strict, stable serialization semantics."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ExperimentStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"


TERMINAL_EXPERIMENT_STATUSES = {
    ExperimentStatus.COMPLETED,
    ExperimentStatus.FAILED,
    ExperimentStatus.INTERRUPTED,
    ExperimentStatus.CANCELLED,
}


class ProvenanceSource(str, Enum):
    COLLECTED = "collected"
    TOOL_EVENT = "tool_event"
    USER_PROVIDED = "user_provided"
    AGENT_REPORTED = "agent_reported"
    SCRIPT_LITERAL = "script_literal"
    DEMO = "demo"


class EnvironmentScope(str, Enum):
    CONTROLLER = "controller"
    LOCAL_EXECUTION = "local_execution"
    SANDBOX = "sandbox"
    HF_JOB = "hf_job"


class ModelRole(str, Enum):
    AGENT = "agent"
    WORKLOAD = "workload"
    EVALUATOR = "evaluator"


class MetricDirection(str, Enum):
    MAXIMIZE = "maximize"
    MINIMIZE = "minimize"
    NEUTRAL = "neutral"
    UNKNOWN = "unknown"


class ReproducibilityStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"

    @property
    def label(self) -> str:
        return {
            self.COMPLETE: "Complete provenance",
            self.PARTIAL: "Partial provenance",
            self.INSUFFICIENT: "Insufficient provenance",
        }[self]


class ToolCallStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class MetricOutcome(str, Enum):
    IMPROVED = "improved"
    REGRESSED = "regressed"
    UNCHANGED = "unchanged"
    NOT_COMPARABLE = "not_comparable"


class MissingProvenance(ExperimentModel):
    field: str = Field(min_length=1, max_length=256)
    reason: str = Field(min_length=1, max_length=1000)
    required: bool = True


class GitProvenance(ExperimentModel):
    root: str | None = Field(default=None, max_length=4096)
    repository_url: str | None = Field(default=None, max_length=4096)
    commit_sha: str | None = Field(default=None, max_length=128)
    branch: str | None = Field(default=None, max_length=512)
    detached: bool | None = None
    dirty: bool | None = None
    collected_at: datetime | None = None
    source: ProvenanceSource = ProvenanceSource.COLLECTED
    error: str | None = Field(default=None, max_length=1000)

    @field_validator("collected_at")
    @classmethod
    def _normalize_time(cls, value: datetime | None) -> datetime | None:
        return normalize_datetime(value)


class HardwareProvenance(ExperimentModel):
    cpu_model: str | None = Field(default=None, max_length=1000)
    cpu_logical_count: int | None = Field(default=None, ge=0)
    ram_bytes: int | None = Field(default=None, ge=0)
    gpu_models: list[str] = Field(default_factory=list, max_length=64)
    gpu_count: int | None = Field(default=None, ge=0)
    cuda_version: str | None = Field(default=None, max_length=128)
    accelerator_available: bool | None = None


class EnvironmentProvenance(ExperimentModel):
    scope: EnvironmentScope = EnvironmentScope.CONTROLLER
    python_version: str | None = Field(default=None, max_length=256)
    python_implementation: str | None = Field(default=None, max_length=128)
    operating_system: str | None = Field(default=None, max_length=1000)
    platform: str | None = Field(default=None, max_length=2000)
    architecture: str | None = Field(default=None, max_length=128)
    dependency_fingerprint: str | None = Field(default=None, max_length=128)
    dependencies: list[str] = Field(default_factory=list, max_length=5000)
    hardware: HardwareProvenance = Field(default_factory=HardwareProvenance)
    collected_at: datetime | None = None
    source: ProvenanceSource = ProvenanceSource.COLLECTED
    error: str | None = Field(default=None, max_length=1000)

    @field_validator("collected_at")
    @classmethod
    def _normalize_time(cls, value: datetime | None) -> datetime | None:
        return normalize_datetime(value)


class ExperimentModelInfo(ExperimentModel):
    role: ModelRole = ModelRole.WORKLOAD
    provider: str | None = Field(default=None, max_length=256)
    model_id: str = Field(min_length=1, max_length=1000)
    name: str | None = Field(default=None, max_length=1000)
    requested_revision: str | None = Field(default=None, max_length=512)
    resolved_revision: str | None = Field(default=None, max_length=512)
    configuration: dict[str, Any] = Field(default_factory=dict)
    hf_url: str | None = Field(default=None, max_length=4096)
    source: ProvenanceSource = ProvenanceSource.COLLECTED


class ExperimentDataset(ExperimentModel):
    dataset_id: str = Field(min_length=1, max_length=1000)
    requested_revision: str | None = Field(default=None, max_length=512)
    resolved_revision: str | None = Field(default=None, max_length=512)
    fingerprint: str | None = Field(default=None, max_length=512)
    config_name: str | None = Field(default=None, max_length=512)
    split: str | None = Field(default=None, max_length=512)
    hf_url: str | None = Field(default=None, max_length=4096)
    source: ProvenanceSource = ProvenanceSource.COLLECTED


class ExperimentMetric(ExperimentModel):
    name: str = Field(min_length=1, max_length=256)
    value: float | int
    unit: str | None = Field(default=None, max_length=128)
    direction: MetricDirection = MetricDirection.UNKNOWN
    split: str | None = Field(default=None, max_length=128)
    step: int | None = Field(default=None, ge=0)
    timestamp: datetime | None = None
    source: ProvenanceSource = ProvenanceSource.AGENT_REPORTED

    @field_validator("value", mode="before")
    @classmethod
    def _finite_value(cls, value: Any) -> Any:
        if isinstance(value, bool) or not isfinite(float(value)):
            raise ValueError("metric value must be a finite number")
        return value

    @field_validator("timestamp")
    @classmethod
    def _normalize_time(cls, value: datetime | None) -> datetime | None:
        return normalize_datetime(value)

    @property
    def key(self) -> str:
        return ":".join(
            (
                self.name,
                self.split or "",
                "" if self.step is None else str(self.step),
            )
        )


class ExperimentArtifact(ExperimentModel):
    name: str = Field(min_length=1, max_length=512)
    uri: str = Field(min_length=1, max_length=4096)
    artifact_type: str = Field(default="other", max_length=128)
    revision: str | None = Field(default=None, max_length=512)
    sha256: str | None = Field(default=None, max_length=128)
    size_bytes: int | None = Field(default=None, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)
    source: ProvenanceSource = ProvenanceSource.TOOL_EVENT


class ExperimentJob(ExperimentModel):
    job_id: str = Field(min_length=1, max_length=512)
    provider: str = Field(default="huggingface", max_length=128)
    url: str | None = Field(default=None, max_length=4096)
    status: str | None = Field(default=None, max_length=128)
    namespace: str | None = Field(default=None, max_length=512)
    image: str | None = Field(default=None, max_length=1000)
    hardware_flavor: str | None = Field(default=None, max_length=256)
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    wall_time_seconds: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    cost_source: str | None = Field(default=None, max_length=256)
    script_sha256: str | None = Field(default=None, max_length=128)
    dependencies: list[str] = Field(default_factory=list, max_length=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("submitted_at", "completed_at")
    @classmethod
    def _normalize_time(cls, value: datetime | None) -> datetime | None:
        return normalize_datetime(value)


class ToolCallRecord(ExperimentModel):
    tool_call_id: str = Field(min_length=1, max_length=512)
    name: str = Field(min_length=1, max_length=256)
    operation: str | None = Field(default=None, max_length=256)
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: ToolCallStatus = ToolCallStatus.PENDING
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    output_preview: str | None = Field(default=None, max_length=5000)
    output_sha256: str | None = Field(default=None, max_length=128)
    error: str | None = Field(default=None, max_length=2000)

    @field_validator("started_at", "ended_at")
    @classmethod
    def _normalize_time(cls, value: datetime | None) -> datetime | None:
        return normalize_datetime(value)


class ExperimentUsage(ExperimentModel):
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    cache_read_tokens: int | None = Field(default=None, ge=0)
    cache_creation_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    llm_calls: int = Field(default=0, ge=0)
    llm_latency_ms: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    cost_available: bool = False
    cost_source: str | None = Field(default=None, max_length=256)
    currency: str = Field(default="USD", max_length=8)


class ReproducibilityCheck(ExperimentModel):
    key: str = Field(min_length=1, max_length=256)
    label: str = Field(min_length=1, max_length=512)
    passed: bool
    required: bool = True
    detail: str | None = Field(default=None, max_length=1000)


class ReproducibilityAssessment(ExperimentModel):
    status: ReproducibilityStatus
    label: str
    checks: list[ReproducibilityCheck] = Field(default_factory=list, max_length=1000)
    assessed_at: datetime = Field(default_factory=utc_now)
    classifier_version: int = 1

    @field_validator("assessed_at")
    @classmethod
    def _normalize_time(cls, value: datetime) -> datetime:
        return normalize_datetime(value) or utc_now()


class ExperimentRun(ExperimentModel):
    schema_version: int = Field(default=1, ge=1)
    id: str = Field(min_length=1, max_length=128)
    owner_id: str = Field(min_length=1, max_length=512)
    session_id: str = Field(min_length=1, max_length=512)
    task: str = Field(min_length=1, max_length=100_000)
    status: ExperimentStatus = ExperimentStatus.QUEUED
    is_demo: bool = False
    started_at: datetime = Field(default_factory=utc_now)
    ended_at: datetime | None = None
    updated_at: datetime = Field(default_factory=utc_now)
    duration_seconds: float | None = Field(default=None, ge=0)
    source: GitProvenance = Field(default_factory=GitProvenance)
    environments: list[EnvironmentProvenance] = Field(
        default_factory=list, max_length=64
    )
    models: list[ExperimentModelInfo] = Field(default_factory=list, max_length=128)
    datasets: list[ExperimentDataset] = Field(default_factory=list, max_length=256)
    configuration: dict[str, Any] = Field(default_factory=dict)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    seeds: dict[str, int | str | None] = Field(default_factory=dict)
    metrics: list[ExperimentMetric] = Field(default_factory=list, max_length=10_000)
    artifacts: list[ExperimentArtifact] = Field(default_factory=list, max_length=2000)
    jobs: list[ExperimentJob] = Field(default_factory=list, max_length=2000)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list, max_length=5000)
    usage: ExperimentUsage = Field(default_factory=ExperimentUsage)
    outputs: list[str] = Field(default_factory=list, max_length=1000)
    errors: list[str] = Field(default_factory=list, max_length=1000)
    warnings: list[str] = Field(default_factory=list, max_length=1000)
    missing_provenance: list[MissingProvenance] = Field(
        default_factory=list, max_length=2000
    )
    reproducibility: ReproducibilityAssessment | None = None
    tags: list[str] = Field(default_factory=list, max_length=256)

    @field_validator("started_at", "ended_at", "updated_at")
    @classmethod
    def _normalize_time(cls, value: datetime | None) -> datetime | None:
        return normalize_datetime(value)

    @model_validator(mode="after")
    def _validate_times(self) -> ExperimentRun:
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("ended_at cannot be before started_at")
        if self.updated_at < self.started_at:
            raise ValueError("updated_at cannot be before started_at")
        return self


class ExperimentFilters(ExperimentModel):
    search: str | None = Field(default=None, max_length=200)
    status: ExperimentStatus | None = None
    model: str | None = Field(default=None, max_length=1000)
    dataset: str | None = Field(default=None, max_length=1000)
    session_id: str | None = Field(default=None, max_length=512)
    date_from: datetime | None = None
    date_to: datetime | None = None
    demo: bool | None = None
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)

    @field_validator("date_from", "date_to")
    @classmethod
    def _normalize_time(cls, value: datetime | None) -> datetime | None:
        return normalize_datetime(value)

    @model_validator(mode="after")
    def _validate_range(self) -> ExperimentFilters:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from cannot be after date_to")
        return self


class ExperimentListResult(ExperimentModel):
    items: list[ExperimentRun]
    total: int = Field(ge=0)


class FieldComparison(ExperimentModel):
    path: str = Field(min_length=1, max_length=1000)
    label: str = Field(min_length=1, max_length=1000)
    left: Any = None
    right: Any = None
    changed: bool


class MetricComparison(ExperimentModel):
    name: str
    key: str
    split: str | None = Field(default=None, max_length=128)
    step: int | None = Field(default=None, ge=0)
    left: float | int | None = None
    right: float | int | None = None
    unit: str | None = None
    direction: MetricDirection = MetricDirection.UNKNOWN
    outcome: MetricOutcome
    delta: float | None = None


class ComparisonSummary(ExperimentModel):
    changed_fields: int = Field(default=0, ge=0)
    unchanged_fields: int = Field(default=0, ge=0)
    improved_metrics: int = Field(default=0, ge=0)
    regressed_metrics: int = Field(default=0, ge=0)
    unchanged_metrics: int = Field(default=0, ge=0)
    not_comparable_metrics: int = Field(default=0, ge=0)


class ExperimentComparison(ExperimentModel):
    left_id: str
    right_id: str
    changes: list[FieldComparison] = Field(default_factory=list)
    metric_comparisons: list[MetricComparison] = Field(default_factory=list)
    summary: ComparisonSummary = Field(default_factory=ComparisonSummary)


def normalize_datetime(value: datetime | None) -> datetime | None:
    """Normalize a datetime to aware UTC without inventing a timestamp."""

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
