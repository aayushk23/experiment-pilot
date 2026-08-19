"""Best-effort collectors for source, software, and hardware provenance."""

from __future__ import annotations

import hashlib
import importlib.metadata
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from .models import (
    EnvironmentProvenance,
    EnvironmentScope,
    GitProvenance,
    HardwareProvenance,
    ProvenanceSource,
)
from .redaction import redact_string, sanitize_url

_COMMAND_TIMEOUT_SECONDS = 5.0


def collect_git_provenance(cwd: str | Path | None = None) -> GitProvenance:
    """Collect Git state without raising when the directory is not a repository."""

    working_dir = Path(cwd).resolve() if cwd is not None else Path.cwd().resolve()
    collected_at = datetime.now(UTC)
    if shutil.which("git") is None:
        return GitProvenance(
            root=str(working_dir),
            collected_at=collected_at,
            error="Git executable is unavailable",
        )

    root = _git(["rev-parse", "--show-toplevel"], working_dir)
    if root is None:
        return GitProvenance(
            root=str(working_dir),
            collected_at=collected_at,
            error="Directory is not inside a Git work tree",
        )

    git_root = Path(root).resolve()
    commit = _git(["rev-parse", "HEAD"], git_root)
    branch = _git(["symbolic-ref", "--quiet", "--short", "HEAD"], git_root)
    detached = branch is None and commit is not None
    dirty_output = _git(
        ["status", "--porcelain", "--untracked-files=normal"],
        git_root,
        allow_empty=True,
    )
    dirty = bool(dirty_output) if dirty_output is not None else None

    tracking_branch = _git(
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"],
        git_root,
    )
    tracking_remote = tracking_branch.split("/", 1)[0] if tracking_branch else None
    remote = (
        _git(["remote", "get-url", tracking_remote], git_root)
        if tracking_remote
        else None
    )
    if remote is None:
        remote = _git(["remote", "get-url", "origin"], git_root)
    if remote is None:
        remote = _git(["remote", "get-url", "upstream"], git_root)

    return GitProvenance(
        root=str(git_root),
        repository_url=sanitize_url(remote),
        commit_sha=commit,
        branch=branch,
        detached=detached,
        dirty=dirty,
        collected_at=collected_at,
        source=ProvenanceSource.COLLECTED,
        error=None if commit else "Git commit could not be resolved",
    )


def collect_environment_provenance(
    *,
    scope: EnvironmentScope = EnvironmentScope.CONTROLLER,
    include_dependencies: bool = True,
    dependency_limit: int = 5_000,
) -> EnvironmentProvenance:
    """Collect deterministic controller environment metadata.

    Environment variables are intentionally excluded because they frequently
    contain credentials and are not needed for a useful dependency fingerprint.
    """

    errors: list[str] = []
    dependencies: list[str] = []
    if include_dependencies:
        try:
            dependencies = _installed_dependencies(dependency_limit)
        except (OSError, ValueError) as exc:  # pragma: no cover - package edge case
            errors.append(
                f"Dependency inventory unavailable: {redact_string(str(exc))}"
            )

    fingerprint = None
    if dependencies:
        canonical = "\n".join(dependencies).encode("utf-8")
        fingerprint = hashlib.sha256(canonical).hexdigest()

    return EnvironmentProvenance(
        scope=scope,
        python_version=platform.python_version(),
        python_implementation=platform.python_implementation(),
        operating_system=f"{platform.system()} {platform.release()}".strip(),
        platform=platform.platform(),
        architecture=platform.machine() or None,
        dependency_fingerprint=fingerprint,
        dependencies=dependencies,
        hardware=collect_hardware_provenance(),
        collected_at=datetime.now(UTC),
        source=ProvenanceSource.COLLECTED,
        error="; ".join(errors) or None,
    )


def collect_hardware_provenance() -> HardwareProvenance:
    """Collect best-effort CPU, memory, and accelerator metadata."""

    ram_bytes: int | None = None
    try:
        import psutil  # type: ignore[import-not-found]

        ram_bytes = int(psutil.virtual_memory().total)
    except (ImportError, OSError, RuntimeError):
        ram_bytes = _portable_ram_bytes()

    gpu_models = _nvidia_gpu_models()
    cuda_version = os.environ.get("CUDA_VERSION") or None
    return HardwareProvenance(
        cpu_model=(platform.processor() or platform.machine() or None),
        cpu_logical_count=os.cpu_count(),
        ram_bytes=ram_bytes,
        gpu_models=gpu_models,
        gpu_count=len(gpu_models) if gpu_models else 0,
        cuda_version=redact_string(cuda_version) if cuda_version else None,
        accelerator_available=bool(gpu_models),
    )


def _git(
    arguments: Sequence[str], cwd: Path, *, allow_empty: bool = False
) -> str | None:
    try:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            timeout=_COMMAND_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    output = completed.stdout.strip()
    return output if allow_empty else output or None


def _installed_dependencies(limit: int) -> list[str]:
    distributions: dict[str, str] = {}
    for distribution in importlib.metadata.distributions():
        name = distribution.metadata.get("Name")
        if not name:
            continue
        normalized = name.lower().replace("_", "-")
        distributions[normalized] = f"{name}=={distribution.version}"
    return [distributions[key] for key in sorted(distributions)[: max(limit, 0)]]


def _portable_ram_bytes() -> int | None:
    if not hasattr(os, "sysconf"):
        return None
    try:
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
        page_count = int(os.sysconf("SC_PHYS_PAGES"))
    except (OSError, ValueError):
        return None
    return page_size * page_count


def _nvidia_gpu_models() -> list[str]:
    executable = shutil.which("nvidia-smi")
    if executable is None:
        return []
    try:
        completed = subprocess.run(
            [executable, "--query-gpu=name", "--format=csv,noheader"],
            check=False,
            capture_output=True,
            text=True,
            timeout=_COMMAND_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if completed.returncode != 0:
        return []
    return [
        redact_string(line.strip())[:1_000]
        for line in completed.stdout.splitlines()
        if line.strip()
    ][:64]


def current_python_executable() -> str:
    """Expose the interpreter path for callers that choose to display it."""

    return sys.executable
