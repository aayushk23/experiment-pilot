"""Stable high-level API for experiment lifecycle and integrations."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

from .collectors import collect_environment_provenance, collect_git_provenance
from .comparison import compare_experiments
from .demo import build_demo_experiments
from .models import (
    TERMINAL_EXPERIMENT_STATUSES,
    ExperimentComparison,
    ExperimentFilters,
    ExperimentListResult,
    ExperimentMetric,
    ExperimentModelInfo,
    ExperimentRun,
    ExperimentStatus,
    MissingProvenance,
    ModelRole,
    ProvenanceSource,
    utc_now,
)
from .redaction import PayloadBounds, redact_and_bound
from .rendering import manifest_dict, render_report
from .reproducibility import refresh_reproducibility
from .storage import (
    ExperimentConflictError,
    ExperimentStore,
    FallbackExperimentStore,
    MongoExperimentStore,
    SQLiteExperimentStore,
)

_PERSISTENCE_BOUNDS = PayloadBounds(
    max_depth=20,
    max_items=100_000,
    max_string_length=100_000,
    max_total_characters=10_000_000,
)


class ExperimentNotFoundError(LookupError):
    """Raised when an owner cannot access the requested experiment."""


class ExperimentService:
    """Owner-scoped experiment API shared by agent, CLI, and web layers."""

    def __init__(
        self,
        store: ExperimentStore | None = None,
        *,
        data_dir: str | Path | None = None,
    ):
        self.store = store or default_experiment_store(data_dir)
        self._initialized = False
        self._initialize_lock = asyncio.Lock()

    async def initialize(self) -> None:
        if self._initialized:
            return
        async with self._initialize_lock:
            if self._initialized:
                return
            await self.store.initialize()
            self._initialized = True

    async def close(self) -> None:
        if not self._initialized:
            return
        await self.store.close()
        self._initialized = False

    async def start_run(
        self,
        *,
        owner_id: str,
        session_id: str,
        task: str,
        model_id: str | None = None,
        model_provider: str | None = None,
        cwd: str | Path | None = None,
        is_demo: bool = False,
        experiment_id: str | None = None,
        collect_provenance: bool = True,
    ) -> ExperimentRun:
        """Create and persist an active run, collecting local provenance off-loop."""

        now = utc_now()
        if collect_provenance:
            source, environment = await asyncio.gather(
                asyncio.to_thread(collect_git_provenance, cwd),
                asyncio.to_thread(collect_environment_provenance),
            )
            environments = [environment]
        else:
            from .models import GitProvenance

            source = GitProvenance(
                error="Provenance collection was disabled",
                source=ProvenanceSource.USER_PROVIDED,
            )
            environments = []

        models: list[ExperimentModelInfo] = []
        if model_id:
            models.append(
                ExperimentModelInfo(
                    role=ModelRole.AGENT,
                    provider=model_provider,
                    model_id=model_id,
                    source=ProvenanceSource.COLLECTED,
                )
            )
        missing = _initial_missing(source.commit_sha, source.repository_url, models)
        if not environments or not environments[0].dependency_fingerprint:
            missing.append(
                MissingProvenance(
                    field="environment_fingerprint",
                    reason="A dependency fingerprint could not be collected",
                )
            )
        run = ExperimentRun(
            id=experiment_id or str(uuid4()),
            owner_id=owner_id,
            session_id=session_id,
            task=task,
            status=ExperimentStatus.RUNNING,
            is_demo=is_demo,
            started_at=now,
            updated_at=now,
            source=source,
            environments=environments,
            models=models,
            missing_provenance=missing,
        )
        return await self.create(run)

    async def create(self, run: ExperimentRun) -> ExperimentRun:
        await self.initialize()
        prepared = _prepare_for_persistence(run)
        return await self.store.create(prepared)

    async def save(self, run: ExperimentRun) -> ExperimentRun:
        await self.initialize()
        prepared = _prepare_for_persistence(run)
        return await self.store.save(prepared)

    async def finish(
        self,
        experiment_id: str,
        owner_id: str,
        *,
        status: ExperimentStatus = ExperimentStatus.COMPLETED,
        metrics: Sequence[ExperimentMetric] | None = None,
        outputs: Sequence[str] | None = None,
        errors: Sequence[str] | None = None,
        warnings: Sequence[str] | None = None,
    ) -> ExperimentRun:
        if status not in TERMINAL_EXPERIMENT_STATUSES:
            raise ValueError("finish status must be terminal")
        run = await self.require(experiment_id, owner_id)
        ended_at = utc_now()
        updated = run.model_copy(
            update={
                "status": status,
                "ended_at": ended_at,
                "updated_at": ended_at,
                "duration_seconds": max(
                    (ended_at - run.started_at).total_seconds(),
                    0.0,
                ),
                "metrics": [*run.metrics, *(metrics or ())],
                "outputs": [*run.outputs, *(outputs or ())],
                "errors": [*run.errors, *(errors or ())],
                "warnings": [*run.warnings, *(warnings or ())],
            }
        )
        return await self.save(updated)

    async def get(self, experiment_id: str, owner_id: str) -> ExperimentRun | None:
        await self.initialize()
        return await self.store.get(experiment_id, owner_id)

    async def require(self, experiment_id: str, owner_id: str) -> ExperimentRun:
        run = await self.get(experiment_id, owner_id)
        if run is None:
            raise ExperimentNotFoundError(f"Experiment {experiment_id!r} was not found")
        return run

    async def list(
        self,
        owner_id: str,
        filters: ExperimentFilters | None = None,
    ) -> ExperimentListResult:
        await self.initialize()
        return await self.store.list(owner_id, filters or ExperimentFilters())

    async def get_active_for_session(
        self,
        owner_id: str,
        session_id: str,
    ) -> ExperimentRun | None:
        """Return the newest non-terminal run for approval/session restoration."""

        result = await self.list(
            owner_id,
            ExperimentFilters(session_id=session_id, limit=100),
        )
        return next(
            (
                run
                for run in result.items
                if run.status not in TERMINAL_EXPERIMENT_STATUSES
            ),
            None,
        )

    async def compare(
        self,
        left_id: str,
        right_id: str,
        owner_id: str,
    ) -> ExperimentComparison:
        left, right = await asyncio.gather(
            self.require(left_id, owner_id),
            self.require(right_id, owner_id),
        )
        return compare_experiments(left, right)

    async def manifest(self, experiment_id: str, owner_id: str) -> dict[str, object]:
        return manifest_dict(await self.require(experiment_id, owner_id))

    async def report(self, experiment_id: str, owner_id: str) -> str:
        return render_report(await self.require(experiment_id, owner_id))

    async def delete(self, experiment_id: str, owner_id: str) -> bool:
        await self.initialize()
        return await self.store.delete(experiment_id, owner_id)

    async def seed_demo(
        self,
        owner_id: str = "dev",
        *,
        replace: bool = False,
    ) -> list[ExperimentRun]:
        await self.initialize()
        seeded: list[ExperimentRun] = []
        for run in build_demo_experiments(owner_id):
            existing = await self.store.get(run.id, owner_id)
            if existing is not None and not replace:
                seeded.append(existing)
                continue
            if existing is not None:
                seeded.append(await self.save(run))
                continue
            try:
                seeded.append(await self.create(run))
            except ExperimentConflictError:
                raced = await self.store.get(run.id, owner_id)
                if raced is None:
                    raise
                seeded.append(raced)
        return seeded


def default_sqlite_path(data_dir: str | Path | None = None) -> Path:
    """Resolve the local default without writing until service initialization."""

    configured = data_dir or os.environ.get("EXPERIMENTPILOT_DATA_DIR")
    base = Path(configured) if configured else Path.cwd() / ".experiment-pilot"
    return base.expanduser().resolve() / "experiments.sqlite3"


def default_experiment_store(data_dir: str | Path | None = None) -> ExperimentStore:
    """Prefer configured MongoDB, with a fast local SQLite fallback."""

    local = SQLiteExperimentStore(default_sqlite_path(data_dir))
    uri = os.environ.get("MONGODB_URI")
    if not uri:
        return local
    try:
        from pymongo import MongoClient, errors
    except ImportError:
        return local
    client = None
    try:
        client = MongoClient(
            uri,
            connect=False,
            connectTimeoutMS=1_500,
            serverSelectionTimeoutMS=1_500,
            socketTimeoutMS=3_000,
        )
        database_name = os.environ.get("MONGODB_DB") or "experiment_pilot"
        primary = MongoExperimentStore(client[database_name], client=client)
    except (errors.PyMongoError, TypeError, ValueError):
        if client is not None:
            client.close()
        return local
    return FallbackExperimentStore(primary, local)


def _prepare_for_persistence(run: ExperimentRun) -> ExperimentRun:
    assessed = refresh_reproducibility(run)
    payload = redact_and_bound(
        assessed.model_dump(mode="json"),
        bounds=_PERSISTENCE_BOUNDS,
    )
    if not isinstance(payload, dict):  # pragma: no cover - model dumps are objects
        raise TypeError("experiment sanitizer returned a non-object")
    return ExperimentRun.model_validate(payload)


def _initial_missing(
    commit_sha: str | None,
    repository_url: str | None,
    models: list[ExperimentModelInfo],
) -> list[MissingProvenance]:
    missing: list[MissingProvenance] = []
    if not commit_sha:
        missing.append(
            MissingProvenance(
                field="source_commit",
                reason="A Git commit SHA could not be collected",
            )
        )
    if not repository_url:
        missing.append(
            MissingProvenance(
                field="source_repository",
                reason="A Git repository URL could not be collected",
            )
        )
    if not models:
        missing.append(
            MissingProvenance(
                field="agent_model",
                reason="The active agent model was not provided",
            )
        )
    return missing


_process_service: ExperimentService | None = None
_process_service_lock = asyncio.Lock()


async def get_experiment_service() -> ExperimentService:
    """Return one initialized process service shared by CLI and web lifecycles."""

    global _process_service
    async with _process_service_lock:
        if _process_service is None:
            _process_service = ExperimentService()
        await _process_service.initialize()
        return _process_service


async def close_experiment_service() -> None:
    """Close and clear the process service during application shutdown."""

    global _process_service
    async with _process_service_lock:
        service = _process_service
        _process_service = None
    if service is not None:
        await service.close()
