"""Authenticated ExperimentPilot read, comparison, and export endpoints."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any

from dependencies import get_current_user
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.experiments import (
    ExperimentFilters,
    ExperimentNotFoundError,
    ExperimentService,
    ExperimentComparison,
    ExperimentStatus,
    ExperimentStoreError,
)
from agent.experiments.models import (
    EnvironmentProvenance,
    ExperimentArtifact,
    ExperimentDataset,
    ExperimentJob,
    ExperimentMetric,
    ExperimentModelInfo,
    ExperimentUsage,
    GitProvenance,
    MissingProvenance,
    ReproducibilityAssessment,
    ToolCallRecord,
)

router = APIRouter(prefix="/api/experiments", tags=["experiments"])

_SAFE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
ExperimentId = Annotated[
    str,
    Path(
        min_length=1,
        max_length=128,
        pattern=_SAFE_ID_PATTERN,
        description="Experiment UUID or deterministic demo identifier.",
    ),
]


class ExperimentCompareRequest(BaseModel):
    """Bounded pair of owner-scoped experiment identifiers."""

    left_id: str = Field(min_length=1, max_length=128, pattern=_SAFE_ID_PATTERN)
    right_id: str = Field(min_length=1, max_length=128, pattern=_SAFE_ID_PATTERN)


class ExperimentResponse(BaseModel):
    """Public experiment payload; deliberately omits the storage owner partition."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=1, ge=1)
    id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=512)
    task: str = Field(min_length=1, max_length=100_000)
    status: ExperimentStatus = ExperimentStatus.QUEUED
    is_demo: bool = False
    started_at: datetime
    ended_at: datetime | None = None
    updated_at: datetime
    duration_seconds: float | None = Field(default=None, ge=0)
    source: GitProvenance = Field(default_factory=GitProvenance)
    environments: list[EnvironmentProvenance] = Field(default_factory=list)
    models: list[ExperimentModelInfo] = Field(default_factory=list)
    datasets: list[ExperimentDataset] = Field(default_factory=list)
    configuration: dict[str, Any] = Field(default_factory=dict)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    seeds: dict[str, int | str | None] = Field(default_factory=dict)
    metrics: list[ExperimentMetric] = Field(default_factory=list)
    artifacts: list[ExperimentArtifact] = Field(default_factory=list)
    jobs: list[ExperimentJob] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    usage: ExperimentUsage = Field(default_factory=ExperimentUsage)
    outputs: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    missing_provenance: list[MissingProvenance] = Field(default_factory=list)
    reproducibility: ReproducibilityAssessment | None = None
    tags: list[str] = Field(default_factory=list)


class ExperimentListResponse(BaseModel):
    """Stable, paginated public experiment collection."""

    items: list[ExperimentResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class DemoSeedResponse(BaseModel):
    """Public response for deterministic demo seeding."""

    items: list[ExperimentResponse]
    count: int = Field(ge=0)


class DemoSeedRequest(BaseModel):
    """Options for deterministic local demo data."""

    replace: bool = False


def experiment_service_from_app(request: Request) -> ExperimentService:
    """Return the application-scoped service initialized by the lifespan."""
    service = getattr(request.app.state, "experiment_service", None)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Experiment storage is not initialized.",
        )
    return service


def _owner_id(user: dict[str, Any]) -> str:
    """Resolve the authenticated storage partition without exposing tokens."""
    owner_id = user.get("user_id") or user.get("username")
    if not isinstance(owner_id, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user has no stable identifier.",
        )
    owner_id = owner_id.strip()
    if not owner_id or owner_id.casefold() == "unknown" or len(owner_id) > 512:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user identifier."
        )
    return owner_id


def _download_headers(experiment_id: str, suffix: str) -> dict[str, str]:
    """Build an attachment header from a conservative filename alphabet."""
    safe_id = re.sub(r"[^A-Za-z0-9._-]", "-", experiment_id).strip(".-")
    if not safe_id:
        safe_id = "experiment"
    return {
        "Content-Disposition": (
            f'attachment; filename="experiment-{safe_id}-{suffix}"'
        ),
        "X-Content-Type-Options": "nosniff",
    }


def _not_found(experiment_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Experiment {experiment_id!r} was not found.",
    )


def _store_unavailable(exc: Exception) -> HTTPException:
    # Do not leak local paths, Mongo connection strings, or driver details.
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Experiment storage is temporarily unavailable.",
    )


def _public_experiment(value: Any) -> ExperimentResponse:
    """Validate the stable public projection and remove storage-only owner data."""
    if isinstance(value, BaseModel):
        payload = value.model_dump(mode="python")
    elif isinstance(value, dict):
        payload = dict(value)
    else:
        raise TypeError("Experiment service returned an invalid run payload.")
    payload.pop("owner_id", None)
    if "id" not in payload and "experiment_id" in payload:
        payload["id"] = payload.pop("experiment_id")
    return ExperimentResponse.model_validate(payload)


@router.get("", response_model=ExperimentListResponse)
async def list_experiments(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[ExperimentService, Depends(experiment_service_from_app)],
    search: Annotated[str | None, Query(max_length=200)] = None,
    experiment_status: Annotated[
        ExperimentStatus | None,
        Query(alias="status"),
    ] = None,
    model: Annotated[str | None, Query(max_length=256)] = None,
    dataset: Annotated[str | None, Query(max_length=512)] = None,
    session_id: Annotated[
        str | None,
        Query(alias="session", max_length=128),
    ] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    demo: Annotated[bool | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> ExperimentListResponse:
    """List only the caller's runs using bounded filters and pagination."""
    try:
        filters = ExperimentFilters(
            search=search,
            status=experiment_status,
            model=model,
            dataset=dataset,
            session_id=session_id,
            date_from=date_from,
            date_to=date_to,
            demo=demo,
            limit=limit,
            offset=offset,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid experiment filters.",
        ) from exc
    try:
        result = await service.list(_owner_id(user), filters)
    except ExperimentStoreError as exc:
        raise _store_unavailable(exc) from exc

    return ExperimentListResponse(
        items=[_public_experiment(item) for item in result.items],
        total=result.total,
        limit=limit,
        offset=offset,
    )


async def _compare(
    *,
    left_id: str,
    right_id: str,
    owner_id: str,
    service: ExperimentService,
) -> Any:
    try:
        return await service.compare(left_id, right_id, owner_id)
    except ExperimentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or both experiments were not found.",
        ) from exc
    except ExperimentStoreError as exc:
        raise _store_unavailable(exc) from exc


@router.get("/compare", response_model=ExperimentComparison)
async def compare_experiments(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[ExperimentService, Depends(experiment_service_from_app)],
    left_id: Annotated[
        str,
        Query(min_length=1, max_length=128, pattern=_SAFE_ID_PATTERN),
    ],
    right_id: Annotated[
        str,
        Query(min_length=1, max_length=128, pattern=_SAFE_ID_PATTERN),
    ],
) -> Any:
    """Compare two runs owned by the authenticated caller."""
    comparison = await _compare(
        left_id=left_id,
        right_id=right_id,
        owner_id=_owner_id(user),
        service=service,
    )
    return comparison


@router.post("/compare", response_model=ExperimentComparison)
async def compare_experiments_post(
    payload: ExperimentCompareRequest,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[ExperimentService, Depends(experiment_service_from_app)],
) -> Any:
    """POST alternative for clients that avoid identifiers in query logs."""
    comparison = await _compare(
        left_id=payload.left_id,
        right_id=payload.right_id,
        owner_id=_owner_id(user),
        service=service,
    )
    return comparison


@router.post("/seed-demo", response_model=DemoSeedResponse)
async def seed_demo_experiments(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[ExperimentService, Depends(experiment_service_from_app)],
    payload: DemoSeedRequest | None = None,
) -> DemoSeedResponse:
    """Seed deterministic demo runs into only the caller's partition."""
    try:
        items = await service.seed_demo(
            owner_id=_owner_id(user),
            replace=payload.replace if payload else False,
        )
    except ExperimentStoreError as exc:
        raise _store_unavailable(exc) from exc
    return DemoSeedResponse(
        items=[_public_experiment(item) for item in items], count=len(items)
    )


@router.get("/{experiment_id}", response_model=ExperimentResponse)
async def get_experiment(
    experiment_id: ExperimentId,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[ExperimentService, Depends(experiment_service_from_app)],
) -> Any:
    """Return a run only when it belongs to the authenticated caller."""
    try:
        experiment = await service.get(experiment_id, _owner_id(user))
    except ExperimentStoreError as exc:
        raise _store_unavailable(exc) from exc
    if experiment is None:
        raise _not_found(experiment_id)
    return _public_experiment(experiment)


@router.get("/{experiment_id}/manifest")
async def download_experiment_manifest(
    experiment_id: ExperimentId,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[ExperimentService, Depends(experiment_service_from_app)],
) -> JSONResponse:
    """Generate a JSON manifest in memory; never accept a filesystem path."""
    try:
        manifest = await service.manifest(experiment_id, _owner_id(user))
    except ExperimentNotFoundError as exc:
        raise _not_found(experiment_id) from exc
    except ExperimentStoreError as exc:
        raise _store_unavailable(exc) from exc
    return JSONResponse(
        content=jsonable_encoder(manifest),
        headers=_download_headers(experiment_id, "manifest.json"),
    )


@router.get("/{experiment_id}/report")
async def download_experiment_report(
    experiment_id: ExperimentId,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[ExperimentService, Depends(experiment_service_from_app)],
) -> Response:
    """Generate a Markdown report in memory; never accept a filesystem path."""
    try:
        report = await service.report(experiment_id, _owner_id(user))
    except ExperimentNotFoundError as exc:
        raise _not_found(experiment_id) from exc
    except ExperimentStoreError as exc:
        raise _store_unavailable(exc) from exc
    return Response(
        content=report,
        media_type="text/markdown",
        headers=_download_headers(experiment_id, "report.md"),
    )
