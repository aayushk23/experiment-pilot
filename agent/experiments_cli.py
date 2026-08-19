"""Local ExperimentPilot experiment inspection and export commands."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from agent.experiments import (
    ExperimentFilters,
    ExperimentNotFoundError,
    ExperimentService,
    ExperimentStatus,
    ExperimentStoreError,
)

# Match the FastAPI process: project-local settings select the same Mongo or
# SQLite store, while explicit process environment variables keep precedence.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

_EXPERIMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _datetime_arg(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "expected an ISO-8601 date or timestamp"
        ) from exc


def _owner_arg(value: str) -> str:
    owner = value.strip()
    if not owner or len(owner) > 256:
        raise argparse.ArgumentTypeError("owner must contain 1 to 256 characters")
    return owner


def _experiment_id_arg(value: str) -> str:
    if not _EXPERIMENT_ID_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "experiment id must use 1 to 128 letters, numbers, dots, dashes, or underscores"
        )
    return value


def _positive_limit(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("limit must be an integer") from exc
    if not 1 <= parsed <= 100:
        raise argparse.ArgumentTypeError("limit must be between 1 and 100")
    return parsed


def _offset(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("offset must be an integer") from exc
    if not 0 <= parsed <= 100_000:
        raise argparse.ArgumentTypeError("offset must be between 0 and 100000")
    return parsed


def build_parser(prog: str = "experiment-pilot experiment") -> argparse.ArgumentParser:
    """Create the subcommand parser without touching the legacy agent parser."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Inspect, compare, export, and seed ExperimentPilot runs.",
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("EXPERIMENTPILOT_DATA_DIR"),
        help=(
            "Local store directory (default: EXPERIMENTPILOT_DATA_DIR or "
            ".experiment-pilot)"
        ),
    )
    parser.add_argument(
        "--owner",
        type=_owner_arg,
        default=os.environ.get("EXPERIMENTPILOT_OWNER_ID", "dev"),
        help="Owner partition for local data (default: dev)",
    )

    commands = parser.add_subparsers(dest="experiment_command", required=True)

    list_parser = commands.add_parser("list", help="List experiments")
    list_parser.add_argument("--search")
    list_parser.add_argument(
        "--status",
        choices=[item.value for item in ExperimentStatus],
    )
    list_parser.add_argument("--model")
    list_parser.add_argument("--dataset")
    list_parser.add_argument("--session")
    list_parser.add_argument("--date-from", type=_datetime_arg)
    list_parser.add_argument("--date-to", type=_datetime_arg)
    demo_group = list_parser.add_mutually_exclusive_group()
    demo_group.add_argument("--demo-only", action="store_true")
    demo_group.add_argument("--real-only", action="store_true")
    list_parser.add_argument("--limit", type=_positive_limit, default=50)
    list_parser.add_argument("--offset", type=_offset, default=0)
    list_parser.add_argument("--json", action="store_true", dest="as_json")

    show_parser = commands.add_parser("show", help="Show one experiment as JSON")
    show_parser.add_argument("experiment_id", type=_experiment_id_arg)

    compare_parser = commands.add_parser("compare", help="Compare two experiments")
    compare_parser.add_argument("left_id", type=_experiment_id_arg)
    compare_parser.add_argument("right_id", type=_experiment_id_arg)

    report_parser = commands.add_parser("report", help="Render a Markdown report")
    report_parser.add_argument("experiment_id", type=_experiment_id_arg)
    _add_output_arguments(report_parser, default_suffix=".md")

    manifest_parser = commands.add_parser("manifest", help="Render a JSON manifest")
    manifest_parser.add_argument("experiment_id", type=_experiment_id_arg)
    _add_output_arguments(manifest_parser, default_suffix=".json")

    seed_parser = commands.add_parser(
        "seed-demo",
        help="Load deterministic experiments marked as demo data",
    )
    seed_parser.add_argument("--replace", action="store_true")

    return parser


def _add_output_arguments(
    parser: argparse.ArgumentParser, *, default_suffix: str
) -> None:
    parser.add_argument(
        "--output",
        type=Path,
        help=f"Write to this {default_suffix} file instead of stdout",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow replacing an existing output file",
    )


def _bounded_optional(value: str | None, *, name: str, limit: int) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if len(value) > limit:
        raise ValueError(f"{name} must not exceed {limit} characters")
    return value


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _print_json(value: Any) -> None:
    print(json.dumps(_jsonable(value), indent=2, sort_keys=True, ensure_ascii=False))


def _field(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _nested(value: Any, *names: str) -> Any:
    current = value
    for name in names:
        current = _field(current, name)
        if current is None:
            return None
    return current


def _print_list(items: list[Any], *, total: int, offset: int) -> None:
    if not items:
        print("No experiments found.")
        return

    print("ID\tSTATUS\tMODEL\tSTARTED\tTASK")
    for item in items:
        experiment_id = _field(item, "id") or _field(item, "experiment_id", "unknown")
        status_value = _field(item, "status", "unknown")
        status_text = getattr(status_value, "value", status_value)
        models = _field(item, "models", []) or []
        model = (
            (_field(models[0], "model_id") if models else None)
            or _nested(item, "model", "model_id")
            or _field(item, "model_id")
            or "-"
        )
        started = _field(item, "started_at") or _field(item, "created_at") or "-"
        if isinstance(started, datetime):
            started = started.isoformat()
        task = str(_field(item, "task", "")).replace("\t", " ").replace("\n", " ")
        print(f"{experiment_id}\t{status_text}\t{model}\t{started}\t{task}")
    print(f"Showing {len(items)} of {total} experiments (offset {offset}).")


def _emit(content: str, output: Path | None, *, force: bool) -> None:
    if output is None:
        print(content)
        return
    if output.exists() and not force:
        raise FileExistsError(f"refusing to replace existing file: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")
    print(f"Wrote {output}")


async def _execute(args: argparse.Namespace) -> int:
    service = ExperimentService(data_dir=args.data_dir)
    await service.initialize()
    try:
        command = args.experiment_command
        if command == "list":
            date_from = args.date_from
            date_to = args.date_to
            demo = True if args.demo_only else False if args.real_only else None
            filters = ExperimentFilters(
                search=_bounded_optional(args.search, name="search", limit=200),
                status=ExperimentStatus(args.status) if args.status else None,
                model=_bounded_optional(args.model, name="model", limit=256),
                dataset=_bounded_optional(args.dataset, name="dataset", limit=512),
                session_id=_bounded_optional(
                    args.session,
                    name="session",
                    limit=128,
                ),
                date_from=date_from,
                date_to=date_to,
                demo=demo,
                limit=args.limit,
                offset=args.offset,
            )
            result = await service.list(args.owner, filters)
            if args.as_json:
                _print_json(
                    {
                        "items": result.items,
                        "total": result.total,
                        "limit": args.limit,
                        "offset": args.offset,
                    }
                )
            else:
                _print_list(result.items, total=result.total, offset=args.offset)
            return 0

        if command == "show":
            experiment = await service.get(args.experiment_id, args.owner)
            if experiment is None:
                raise ExperimentNotFoundError(args.experiment_id)
            _print_json(experiment)
            return 0

        if command == "compare":
            comparison = await service.compare(args.left_id, args.right_id, args.owner)
            _print_json(comparison)
            return 0

        if command == "report":
            report = await service.report(args.experiment_id, args.owner)
            _emit(report, args.output, force=args.force)
            return 0

        if command == "manifest":
            manifest = await service.manifest(args.experiment_id, args.owner)
            content = json.dumps(
                _jsonable(manifest),
                indent=2,
                sort_keys=True,
                ensure_ascii=False,
            )
            _emit(content, args.output, force=args.force)
            return 0

        if command == "seed-demo":
            items = await service.seed_demo(owner_id=args.owner, replace=args.replace)
            print(f"Seeded {len(items)} deterministic demo experiments.")
            for item in items:
                print(_field(item, "id") or _field(item, "experiment_id", "unknown"))
            return 0

        raise ValueError(f"unsupported experiment command: {command}")
    finally:
        await service.close()


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str = "experiment-pilot experiment",
) -> int:
    """Run an experiment command and return a process-style exit code."""
    parser = build_parser(prog)
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_execute(args))
    except ExperimentNotFoundError as exc:
        print(f"Experiment not found: {exc}", file=sys.stderr)
        return 2
    except ExperimentStoreError:
        print("Experiment storage is unavailable.", file=sys.stderr)
        return 1
    except (FileExistsError, OSError, ValueError) as exc:
        print(f"Experiment command failed: {exc}", file=sys.stderr)
        return 1


def cli() -> None:
    """Standalone entry point useful for local debugging."""
    raise SystemExit(main())


def product_cli() -> None:
    """Branded entry point with lightweight experiment subcommands."""
    executable = Path(sys.argv[0]).name or "experiment-pilot"
    if len(sys.argv) > 1 and sys.argv[1] == "experiment":
        raise SystemExit(main(sys.argv[2:], prog=f"{executable} experiment"))

    # Keep the historical interactive agent behavior for all other invocations,
    # but defer its heavier LLM imports until they are actually needed.
    from agent.main import cli as legacy_cli

    legacy_cli()


if __name__ == "__main__":
    cli()
