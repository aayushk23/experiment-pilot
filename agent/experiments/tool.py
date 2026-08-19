"""Built-in tool for explicitly logging experiment metadata."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from .models import (
    ExperimentArtifact,
    ExperimentDataset,
    ExperimentMetric,
    ExperimentModelInfo,
)
from .storage import ExperimentStoreError

if TYPE_CHECKING:
    from agent.core.tools import ToolSpec


EXPERIMENT_LOG_TOOL_SPEC: dict[str, Any] = {
    "name": "experiment_log",
    "description": (
        "Record structured metrics and reproducibility metadata for the active "
        "experiment. Use this when a model, dataset, hyperparameter, seed, metric, "
        "or output artifact becomes known. Never include credentials."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "metrics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name", "value"],
                    "properties": {
                        "name": {"type": "string"},
                        "value": {"type": "number"},
                        "unit": {"type": ["string", "null"]},
                        "direction": {
                            "type": "string",
                            "enum": ["maximize", "minimize", "neutral", "unknown"],
                        },
                        "split": {"type": ["string", "null"]},
                        "step": {"type": ["integer", "null"], "minimum": 0},
                    },
                    "additionalProperties": False,
                },
            },
            "models": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["model_id"],
                    "properties": {
                        "role": {
                            "type": "string",
                            "enum": ["agent", "workload", "evaluator"],
                        },
                        "provider": {"type": ["string", "null"]},
                        "model_id": {"type": "string"},
                        "name": {"type": ["string", "null"]},
                        "requested_revision": {"type": ["string", "null"]},
                        "resolved_revision": {"type": ["string", "null"]},
                        "configuration": {"type": "object"},
                        "hf_url": {"type": ["string", "null"]},
                    },
                    "additionalProperties": False,
                },
            },
            "datasets": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["dataset_id"],
                    "properties": {
                        "dataset_id": {"type": "string"},
                        "requested_revision": {"type": ["string", "null"]},
                        "resolved_revision": {"type": ["string", "null"]},
                        "fingerprint": {"type": ["string", "null"]},
                        "config_name": {"type": ["string", "null"]},
                        "split": {"type": ["string", "null"]},
                        "hf_url": {"type": ["string", "null"]},
                    },
                    "additionalProperties": False,
                },
            },
            "configuration": {"type": "object"},
            "hyperparameters": {"type": "object"},
            "seeds": {
                "type": "object",
                "additionalProperties": {"type": ["integer", "string", "null"]},
            },
            "artifacts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name", "uri"],
                    "properties": {
                        "name": {"type": "string"},
                        "uri": {"type": "string"},
                        "artifact_type": {"type": "string"},
                        "revision": {"type": ["string", "null"]},
                        "sha256": {"type": ["string", "null"]},
                        "size_bytes": {"type": ["integer", "null"], "minimum": 0},
                        "metadata": {"type": "object"},
                    },
                    "additionalProperties": False,
                },
            },
        },
        "additionalProperties": False,
    },
}


def create_experiment_log_tool(session: Any) -> ToolSpec:
    """Create a ToolSpec whose handler writes to ``session.experiment_recorder``."""

    from agent.core.tools import ToolSpec

    async def handler(arguments: dict[str, Any]) -> tuple[str, bool]:
        recorder = getattr(session, "experiment_recorder", None)
        if recorder is None or recorder.active_experiment_id is None:
            return "No active experiment; nothing was recorded.", True
        try:
            metrics = [
                ExperimentMetric.model_validate(item)
                for item in arguments.get("metrics", [])
            ]
            models = [
                ExperimentModelInfo.model_validate(item)
                for item in arguments.get("models", [])
            ]
            datasets = [
                ExperimentDataset.model_validate(item)
                for item in arguments.get("datasets", [])
            ]
            artifacts = [
                ExperimentArtifact.model_validate(item)
                for item in arguments.get("artifacts", [])
            ]
            run = await recorder.log(
                metrics=metrics,
                models=models,
                datasets=datasets,
                configuration=arguments.get("configuration"),
                hyperparameters=arguments.get("hyperparameters"),
                seeds=arguments.get("seeds"),
                artifacts=artifacts,
            )
        except ExperimentStoreError:
            return (
                "Experiment metadata storage is unavailable; agent work can continue.",
                False,
            )
        except (TypeError, ValidationError, ValueError) as exc:
            return f"Experiment metadata was invalid: {exc}", False
        if run is None:
            return "No active experiment; nothing was recorded.", True
        summary = {
            "experiment_id": run.id,
            "metrics_recorded": len(metrics),
            "models_recorded": len(models),
            "datasets_recorded": len(datasets),
            "artifacts_recorded": len(artifacts),
        }
        return json.dumps(summary, sort_keys=True), True

    return ToolSpec(
        name=EXPERIMENT_LOG_TOOL_SPEC["name"],
        description=EXPERIMENT_LOG_TOOL_SPEC["description"],
        parameters=EXPERIMENT_LOG_TOOL_SPEC["parameters"],
        handler=handler,
    )
