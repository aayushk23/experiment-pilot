"""Agent lifecycle recorder that turns events and tool calls into experiments."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
import re
from pathlib import Path
from typing import Any

from .models import (
    TERMINAL_EXPERIMENT_STATUSES,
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
    HardwareProvenance,
    ToolCallRecord,
    ToolCallStatus,
    utc_now,
)
from .redaction import PayloadBounds, bounded_preview, redact_and_bound, redact_string
from .service import ExperimentService
from .storage import ExperimentStoreError

logger = logging.getLogger(__name__)

_EVENT_BOUNDS = PayloadBounds(
    max_depth=12,
    max_items=2_000,
    max_string_length=10_000,
    max_total_characters=1_000_000,
)


def infer_model_provider(model_id: str | None) -> str | None:
    """Infer an explicit routing suffix without guessing from a model vendor."""

    if not model_id:
        return None
    _, separator, suffix = model_id.rpartition(":")
    if not separator or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", suffix):
        return None
    return suffix


class ExperimentRecorder:
    """Concurrency-safe, best-effort bridge from one agent session to one run."""

    def __init__(
        self,
        service: ExperimentService,
        *,
        owner_id: str,
        session_id: str,
        model_id: str | None = None,
        model_provider: str | None = None,
        cwd: str | Path | None = None,
    ):
        self.service = service
        self.owner_id = owner_id
        self.session_id = session_id
        self.model_id = model_id
        self.model_provider = model_provider or infer_model_provider(model_id)
        self.cwd = cwd
        self._active: ExperimentRun | None = None
        self._lock = asyncio.Lock()
        self.last_error: str | None = None

    @property
    def active_experiment_id(self) -> str | None:
        return self._active.id if self._active else None

    @property
    def active_run(self) -> ExperimentRun | None:
        return self._active

    async def begin(self, task: str) -> ExperimentRun:
        """Start a run, interrupting any stale active run owned by this recorder."""

        async with self._lock:
            if self._active and self._active.status not in TERMINAL_EXPERIMENT_STATUSES:
                await self._finish_locked(
                    ExperimentStatus.INTERRUPTED,
                    warnings=["A new submission replaced this active experiment."],
                )
            self._active = await self.service.start_run(
                owner_id=self.owner_id,
                session_id=self.session_id,
                task=task,
                model_id=self.model_id,
                model_provider=self.model_provider,
                cwd=self.cwd,
            )
            self.last_error = None
            return self._active

    async def resume(self) -> ExperimentRun | None:
        """Reconnect this recorder to the newest active run for its session."""

        async with self._lock:
            self._active = await self.service.get_active_for_session(
                self.owner_id,
                self.session_id,
            )
            return self._active

    async def observe_event(
        self,
        event_type: str,
        data: Mapping[str, Any] | None = None,
    ) -> None:
        """Consume a Session event. Store errors are deliberately non-fatal."""

        if self._active is None:
            return
        safe_data = redact_and_bound(dict(data or {}), bounds=_EVENT_BOUNDS)
        if not isinstance(safe_data, dict):
            safe_data = {}
        try:
            async with self._lock:
                if self._active is None:
                    return
                should_save = self._apply_event(event_type, safe_data)
                if event_type == "turn_complete":
                    final_response = _string(safe_data.get("final_response"))
                    if final_response:
                        self._active = self._active.model_copy(
                            update={
                                "outputs": [*self._active.outputs, final_response],
                                "updated_at": utc_now(),
                            }
                        )
                    await self._finish_locked(ExperimentStatus.COMPLETED)
                    return
                if event_type == "error":
                    message = (
                        _string(safe_data.get("error")) or "Agent reported an error"
                    )
                    await self._finish_locked(ExperimentStatus.FAILED, errors=[message])
                    return
                if event_type == "interrupted":
                    await self._finish_locked(ExperimentStatus.INTERRUPTED)
                    return
                if event_type == "session_terminated":
                    reason = _string(safe_data.get("reason")) or "session terminated"
                    failed = bool(safe_data.get("error")) or "failed" in reason.lower()
                    await self._finish_locked(
                        ExperimentStatus.FAILED
                        if failed
                        else ExperimentStatus.INTERRUPTED,
                        errors=[reason] if failed else (),
                        warnings=() if failed else [reason],
                    )
                    return
                if event_type == "shutdown":
                    await self._finish_locked(
                        ExperimentStatus.CANCELLED,
                        warnings=["Session shut down before the experiment completed."],
                    )
                    return
                if should_save:
                    await self._persist_locked()
        except ExperimentStoreError as exc:
            self.last_error = redact_string(str(exc))[:2_000]
            logger.warning("Experiment event persistence failed: %s", self.last_error)

    async def tool_started(
        self,
        tool_call_id: str,
        name: str,
        arguments: Mapping[str, Any] | None,
    ) -> None:
        if self._active is None:
            return
        safe_arguments = redact_and_bound(dict(arguments or {}), bounds=_EVENT_BOUNDS)
        if not isinstance(safe_arguments, dict):
            safe_arguments = {}
        try:
            async with self._lock:
                if self._active is None:
                    return
                calls = [
                    call
                    for call in self._active.tool_calls
                    if call.tool_call_id != tool_call_id
                ]
                if len(calls) >= 4_999:
                    calls = calls[-4_998:]
                calls.append(
                    ToolCallRecord(
                        tool_call_id=tool_call_id,
                        name=name,
                        arguments=safe_arguments,
                        status=ToolCallStatus.RUNNING,
                        started_at=utc_now(),
                    )
                )
                self._active = self._active.model_copy(
                    update={"tool_calls": calls, "updated_at": utc_now()}
                )
                await self._persist_locked()
        except ExperimentStoreError as exc:
            self._record_nonfatal_error(exc)

    async def tool_finished(
        self,
        tool_call_id: str,
        name: str,
        output: Any,
        success: bool,
    ) -> None:
        if self._active is None:
            return
        preview, digest = bounded_preview(output)
        try:
            async with self._lock:
                if self._active is None:
                    return
                now = utc_now()
                calls = list(self._active.tool_calls)
                index = next(
                    (
                        position
                        for position, call in enumerate(calls)
                        if call.tool_call_id == tool_call_id
                    ),
                    None,
                )
                if index is None:
                    record = ToolCallRecord(
                        tool_call_id=tool_call_id,
                        name=name,
                        status=(
                            ToolCallStatus.SUCCEEDED
                            if success
                            else ToolCallStatus.FAILED
                        ),
                        ended_at=now,
                        output_preview=preview,
                        output_sha256=digest,
                        error=None if success else preview,
                    )
                    calls.append(record)
                else:
                    previous = calls[index]
                    duration_ms = None
                    if previous.started_at is not None:
                        duration_ms = max(
                            int((now - previous.started_at).total_seconds() * 1_000),
                            0,
                        )
                    calls[index] = previous.model_copy(
                        update={
                            "status": (
                                ToolCallStatus.SUCCEEDED
                                if success
                                else ToolCallStatus.FAILED
                            ),
                            "ended_at": now,
                            "duration_ms": duration_ms,
                            "output_preview": preview,
                            "output_sha256": digest,
                            "error": None if success else preview,
                        }
                    )
                self._active = self._active.model_copy(
                    update={"tool_calls": calls[-5_000:], "updated_at": now}
                )
                await self._persist_locked()
        except ExperimentStoreError as exc:
            self._record_nonfatal_error(exc)

    async def log(
        self,
        *,
        metrics: Sequence[ExperimentMetric] = (),
        models: Sequence[ExperimentModelInfo] = (),
        datasets: Sequence[ExperimentDataset] = (),
        configuration: Mapping[str, Any] | None = None,
        hyperparameters: Mapping[str, Any] | None = None,
        seeds: Mapping[str, int | str | None] | None = None,
        artifacts: Sequence[ExperimentArtifact] = (),
    ) -> ExperimentRun | None:
        """Merge explicitly reported experiment metadata into the active run."""

        async with self._lock:
            if self._active is None:
                return None
            config = _safe_mapping(configuration)
            params = _safe_mapping(hyperparameters)
            safe_seeds = _safe_mapping(seeds)
            self._active = self._active.model_copy(
                update={
                    "metrics": [*self._active.metrics, *metrics],
                    "models": _merge_models(self._active.models, models),
                    "datasets": _merge_datasets(self._active.datasets, datasets),
                    "configuration": {**self._active.configuration, **config},
                    "hyperparameters": {**self._active.hyperparameters, **params},
                    "seeds": {**self._active.seeds, **safe_seeds},
                    "artifacts": [*self._active.artifacts, *artifacts],
                    "updated_at": utc_now(),
                }
            )
            await self._persist_locked()
            return self._active

    async def finish(
        self,
        status: ExperimentStatus = ExperimentStatus.COMPLETED,
        *,
        errors: Sequence[str] = (),
        warnings: Sequence[str] = (),
    ) -> ExperimentRun | None:
        async with self._lock:
            return await self._finish_locked(status, errors=errors, warnings=warnings)

    async def flush(self) -> ExperimentRun | None:
        async with self._lock:
            if self._active is None:
                return None
            await self._persist_locked()
            return self._active

    def _apply_event(self, event_type: str, data: dict[str, Any]) -> bool:
        if self._active is None:
            return False
        now = utc_now()
        if event_type == "processing":
            self._active = self._active.model_copy(
                update={"status": ExperimentStatus.RUNNING, "updated_at": now}
            )
            return True
        if event_type == "approval_required":
            self._active = self._active.model_copy(
                update={"status": ExperimentStatus.WAITING_APPROVAL, "updated_at": now}
            )
            return True
        if event_type == "llm_call":
            self._active = self._active.model_copy(
                update={
                    "usage": _updated_usage(self._active.usage, data),
                    "updated_at": now,
                }
            )
            return True
        if event_type == "hf_job_submit":
            job_id = _string(data.get("job_id"))
            if not job_id:
                return False
            job = ExperimentJob(
                job_id=job_id,
                url=_string(data.get("job_url")),
                status="submitted",
                namespace=_string(data.get("namespace")),
                image=_string(data.get("image")),
                hardware_flavor=_string(data.get("flavor")),
                script_sha256=_string(data.get("script_sha256")),
                dependencies=_string_list(data.get("dependencies")),
                submitted_at=now,
                metadata={
                    key: data[key]
                    for key in ("timeout", "job_type", "push_to_hub")
                    if key in data
                },
            )
            self._active = self._active.model_copy(
                update={"jobs": _upsert_job(self._active.jobs, job), "updated_at": now}
            )
            return True
        if event_type == "hf_job_complete":
            job_id = _string(data.get("job_id"))
            if not job_id:
                return False
            existing = next(
                (job for job in self._active.jobs if job.job_id == job_id),
                ExperimentJob(job_id=job_id),
            )
            raw_cost = data.get("estimated_cost_usd")
            cost = _number(raw_cost)
            completed = existing.model_copy(
                update={
                    "status": _string(data.get("final_status")) or "unknown",
                    "completed_at": now,
                    "wall_time_seconds": _integer(data.get("wall_time_s")),
                    "estimated_cost_usd": cost,
                    "cost_source": (
                        _string(data.get("cost_estimate_source"))
                        if cost is not None
                        else None
                    ),
                }
            )
            self._active = self._active.model_copy(
                update={
                    "jobs": _upsert_job(self._active.jobs, completed),
                    "updated_at": now,
                }
            )
            return True
        if event_type == "sandbox_create":
            hardware = _string(data.get("hardware"))
            environment = EnvironmentProvenance(
                scope=EnvironmentScope.SANDBOX,
                platform=f"Sandbox hardware flavor: {hardware}" if hardware else None,
                hardware=HardwareProvenance(accelerator_available=None),
                collected_at=now,
            )
            self._active = self._active.model_copy(
                update={
                    "environments": [*self._active.environments, environment][-64:],
                    "updated_at": now,
                }
            )
            return True
        if event_type == "sandbox_destroy":
            return False
        if event_type == "tool_state_change":
            return self._update_tool_state(data, now)
        return False

    def _update_tool_state(self, data: dict[str, Any], now: Any) -> bool:
        if self._active is None:
            return False
        call_id = _string(data.get("tool_call_id"))
        raw_status = (
            _string(data.get("state")) or _string(data.get("status")) or ""
        ).lower()
        status_map = {
            "rejected": ToolCallStatus.REJECTED,
            "cancelled": ToolCallStatus.CANCELLED,
            "canceled": ToolCallStatus.CANCELLED,
            "failed": ToolCallStatus.FAILED,
            "abandoned": ToolCallStatus.CANCELLED,
            "completed": ToolCallStatus.SUCCEEDED,
            "succeeded": ToolCallStatus.SUCCEEDED,
        }
        if not call_id or raw_status not in status_map:
            return False
        calls = list(self._active.tool_calls)
        for index, call in enumerate(calls):
            if call.tool_call_id == call_id:
                calls[index] = call.model_copy(
                    update={"status": status_map[raw_status], "ended_at": now}
                )
                self._active = self._active.model_copy(
                    update={"tool_calls": calls, "updated_at": now}
                )
                return True
        return False

    async def _finish_locked(
        self,
        status: ExperimentStatus,
        *,
        errors: Sequence[str] = (),
        warnings: Sequence[str] = (),
    ) -> ExperimentRun | None:
        if self._active is None:
            return None
        if self._active.status in TERMINAL_EXPERIMENT_STATUSES:
            return self._active
        ended_at = utc_now()
        self._active = self._active.model_copy(
            update={
                "status": status,
                "ended_at": ended_at,
                "updated_at": ended_at,
                "duration_seconds": max(
                    (ended_at - self._active.started_at).total_seconds(),
                    0.0,
                ),
                "errors": [*self._active.errors, *map(redact_string, errors)],
                "warnings": [*self._active.warnings, *map(redact_string, warnings)],
            }
        )
        await self._persist_locked()
        return self._active

    async def _persist_locked(self) -> None:
        if self._active is not None:
            self._active = await self.service.save(self._active)
            self.last_error = None

    def _record_nonfatal_error(self, exc: ExperimentStoreError) -> None:
        self.last_error = redact_string(str(exc))[:2_000]
        logger.warning("Experiment tool persistence failed: %s", self.last_error)


def _updated_usage(
    current: ExperimentUsage, data: Mapping[str, Any]
) -> ExperimentUsage:
    current_calls = current.llm_calls
    cost = _number(data.get("cost_usd"))
    call_cost_available = data.get("cost_available") is True and cost is not None
    all_costs_available = (
        current_calls == 0 or current.cost_available
    ) and call_cost_available
    total_cost = None
    cost_source = None
    if all_costs_available:
        total_cost = (current.estimated_cost_usd or 0.0) + (cost or 0.0)
        cost_source = _string(data.get("cost_source")) or current.cost_source
    return current.model_copy(
        update={
            "prompt_tokens": _add_optional(
                current.prompt_tokens, data.get("prompt_tokens")
            ),
            "completion_tokens": _add_optional(
                current.completion_tokens, data.get("completion_tokens")
            ),
            "cache_read_tokens": _add_optional(
                current.cache_read_tokens, data.get("cache_read_tokens")
            ),
            "cache_creation_tokens": _add_optional(
                current.cache_creation_tokens, data.get("cache_creation_tokens")
            ),
            "total_tokens": _add_optional(
                current.total_tokens, data.get("total_tokens")
            ),
            "llm_calls": current_calls + 1,
            "llm_latency_ms": _add_optional(
                current.llm_latency_ms, data.get("latency_ms")
            ),
            "estimated_cost_usd": total_cost,
            "cost_available": all_costs_available,
            "cost_source": cost_source,
        }
    )


def _add_optional(current: int | None, incoming: Any) -> int | None:
    value = _integer(incoming)
    if value is None:
        return current
    return (current or 0) + value


def _integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        converted = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return converted if converted >= 0 else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return converted if converted >= 0 else None


def _string(value: Any) -> str | None:
    return redact_string(str(value))[:4_096] if value is not None else None


def _string_list(value: Any, *, max_items: int = 100) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value[:max_items]:
        safe = _string(item)
        if safe is not None:
            result.append(safe)
    return result


def _safe_mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
    result = redact_and_bound(dict(value or {}), bounds=_EVENT_BOUNDS)
    return result if isinstance(result, dict) else {}


def _upsert_job(
    jobs: list[ExperimentJob], updated: ExperimentJob
) -> list[ExperimentJob]:
    result = [job for job in jobs if job.job_id != updated.job_id]
    result.append(updated)
    return result[-2_000:]


def _merge_models(
    existing: Sequence[ExperimentModelInfo],
    incoming: Sequence[ExperimentModelInfo],
) -> list[ExperimentModelInfo]:
    keyed = {(item.role.value, item.model_id): item for item in existing}
    keyed.update({(item.role.value, item.model_id): item for item in incoming})
    return [keyed[key] for key in sorted(keyed)]


def _merge_datasets(
    existing: Sequence[ExperimentDataset],
    incoming: Sequence[ExperimentDataset],
) -> list[ExperimentDataset]:
    keyed = {item.dataset_id: item for item in existing}
    keyed.update({item.dataset_id: item for item in incoming})
    return [keyed[key] for key in sorted(keyed)]
