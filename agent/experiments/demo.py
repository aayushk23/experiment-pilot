"""Deterministic, clearly marked demo experiments for first-run exploration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid5

from .models import (
    EnvironmentProvenance,
    EnvironmentScope,
    ExperimentArtifact,
    ExperimentDataset,
    ExperimentJob,
    ExperimentMetric,
    ExperimentModelInfo,
    ExperimentRun,
    ExperimentStatus,
    ExperimentUsage,
    GitProvenance,
    HardwareProvenance,
    MetricDirection,
    ModelRole,
    ProvenanceSource,
)
from .reproducibility import refresh_reproducibility

_DEMO_NAMESPACE = UUID("8b795a55-d475-4d64-84be-b867c7ddaeec")
_DEMO_START = datetime(2026, 1, 12, 14, 0, tzinfo=UTC)


def build_demo_experiments(owner_id: str = "dev") -> list[ExperimentRun]:
    """Build four stable examples; IDs are deterministic within an owner."""

    specs = (
        {
            "slug": "baseline",
            "task": "DEMO: establish a text-classification baseline",
            "model": "distilbert/distilbert-base-uncased",
            "revision": "demo-revision-baseline",
            "status": ExperimentStatus.COMPLETED,
            "accuracy": 0.842,
            "loss": 0.421,
            "learning_rate": 5e-5,
            "seed": 17,
            "duration": 743.2,
        },
        {
            "slug": "tuned",
            "task": "DEMO: tune learning rate and warmup",
            "model": "distilbert/distilbert-base-uncased",
            "revision": "demo-revision-baseline",
            "status": ExperimentStatus.COMPLETED,
            "accuracy": 0.879,
            "loss": 0.348,
            "learning_rate": 3e-5,
            "seed": 17,
            "duration": 801.8,
        },
        {
            "slug": "small-model",
            "task": "DEMO: compare a smaller encoder under the same protocol",
            "model": "google/bert_uncased_L-4_H-256_A-4",
            "revision": "demo-revision-small",
            "status": ExperimentStatus.COMPLETED,
            "accuracy": 0.851,
            "loss": 0.397,
            "learning_rate": 3e-5,
            "seed": 17,
            "duration": 426.5,
        },
        {
            "slug": "interrupted",
            "task": "DEMO: explore a larger batch size (job failed)",
            "model": "distilbert/distilbert-base-uncased",
            "revision": None,
            "status": ExperimentStatus.FAILED,
            "accuracy": None,
            "loss": None,
            "learning_rate": 3e-5,
            "seed": None,
            "duration": 91.4,
        },
    )
    runs: list[ExperimentRun] = []
    for index, spec in enumerate(specs):
        started_at = _DEMO_START + timedelta(days=index)
        ended_at = started_at + timedelta(seconds=float(spec["duration"]))
        experiment_id = str(uuid5(_DEMO_NAMESPACE, f"{owner_id}:{spec['slug']}"))
        metrics = []
        if spec["accuracy"] is not None:
            metrics = [
                ExperimentMetric(
                    name="accuracy",
                    value=float(spec["accuracy"]),
                    direction=MetricDirection.MAXIMIZE,
                    split="validation",
                    source=ProvenanceSource.DEMO,
                ),
                ExperimentMetric(
                    name="loss",
                    value=float(spec["loss"]),
                    direction=MetricDirection.MINIMIZE,
                    split="validation",
                    source=ProvenanceSource.DEMO,
                ),
            ]
        run = ExperimentRun(
            id=experiment_id,
            owner_id=owner_id,
            session_id=f"demo-session-{index + 1}",
            task=str(spec["task"]),
            status=spec["status"],
            is_demo=True,
            started_at=started_at,
            ended_at=ended_at,
            updated_at=ended_at,
            duration_seconds=float(spec["duration"]),
            source=GitProvenance(
                root=None,
                repository_url="https://example.invalid/experiment-pilot-demo.git",
                commit_sha="d3a09f" + str(index) * 34,
                branch="demo",
                detached=False,
                dirty=index == 3,
                collected_at=started_at,
                source=ProvenanceSource.DEMO,
            ),
            environments=[_demo_environment(started_at, index)],
            models=[
                ExperimentModelInfo(
                    role=ModelRole.AGENT,
                    provider="demo-provider",
                    model_id="demo-agent-model",
                    resolved_revision="demo-agent-revision-v1",
                    source=ProvenanceSource.DEMO,
                ),
                ExperimentModelInfo(
                    role=ModelRole.WORKLOAD,
                    provider="huggingface",
                    model_id=str(spec["model"]),
                    requested_revision="main",
                    resolved_revision=spec["revision"],
                    source=ProvenanceSource.DEMO,
                ),
            ],
            datasets=[
                ExperimentDataset(
                    dataset_id="demo-org/demo-sentiment",
                    requested_revision="main",
                    resolved_revision="demo-dataset-revision",
                    fingerprint="demo-dataset-fingerprint-v1",
                    split="train+validation",
                    source=ProvenanceSource.DEMO,
                )
            ],
            configuration={
                "epochs": 3,
                "batch_size": 64 if index == 3 else 32,
                "optimizer": "adamw",
            },
            hyperparameters={"learning_rate": spec["learning_rate"]},
            seeds={"training": spec["seed"]} if spec["seed"] is not None else {},
            metrics=metrics,
            artifacts=(
                [
                    ExperimentArtifact(
                        name="demo-checkpoint",
                        uri=f"hf://demo-org/demo-{spec['slug']}@demo-revision",
                        artifact_type="model",
                        revision="demo-revision",
                        source=ProvenanceSource.DEMO,
                    )
                ]
                if spec["status"] == ExperimentStatus.COMPLETED
                else []
            ),
            jobs=[
                ExperimentJob(
                    job_id=f"demo-job-{index + 1}",
                    status=(
                        "completed"
                        if spec["status"] == ExperimentStatus.COMPLETED
                        else "failed"
                    ),
                    submitted_at=started_at,
                    completed_at=ended_at,
                    wall_time_seconds=int(float(spec["duration"])),
                    estimated_cost_usd=round(float(spec["duration"]) * 0.0001, 4),
                    cost_source="demo fixture",
                    metadata={"fixture": True},
                )
            ],
            usage=ExperimentUsage(
                prompt_tokens=1_200 + index * 100,
                completion_tokens=400 + index * 50,
                total_tokens=1_600 + index * 150,
                llm_calls=4 + index,
                llm_latency_ms=2_400 + index * 200,
                estimated_cost_usd=0.012 + index * 0.002,
                cost_available=True,
                cost_source="demo fixture",
            ),
            errors=["DEMO: training process exited with status 1"]
            if spec["status"] == ExperimentStatus.FAILED
            else [],
            warnings=["This record is deterministic demo data, not a real experiment."],
            tags=["demo", str(spec["slug"])],
        )
        runs.append(refresh_reproducibility(run))
    return runs


def _demo_environment(collected_at: datetime, index: int) -> EnvironmentProvenance:
    return EnvironmentProvenance(
        scope=EnvironmentScope.HF_JOB,
        python_version="3.11.9",
        python_implementation="CPython",
        operating_system="Linux (demo)",
        platform="demo-linux-x86_64",
        architecture="x86_64",
        dependency_fingerprint=f"demo-dependency-fingerprint-{index + 1}",
        dependencies=["datasets==4.4.1", "transformers==4.57.0"],
        hardware=HardwareProvenance(
            cpu_model="Demo CPU",
            cpu_logical_count=8,
            ram_bytes=32 * 1024**3,
            gpu_models=["Demo GPU T4"],
            gpu_count=1,
            accelerator_available=True,
        ),
        collected_at=collected_at,
        source=ProvenanceSource.DEMO,
    )
