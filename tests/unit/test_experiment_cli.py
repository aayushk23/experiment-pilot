import json
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

from agent import experiments_cli


class FakeExperimentService:
    def __init__(self):
        self.calls = []
        self.initialized = False
        self.closed = False
        self.missing = False
        self.items = [
            {
                "id": "exp-1",
                "task": "Train a classifier",
                "status": "completed",
                "models": [{"model_id": "org/model-a"}],
                "started_at": "2026-01-01T00:00:00Z",
            }
        ]

    async def initialize(self):
        self.initialized = True

    async def close(self):
        self.closed = True

    async def list(self, owner_id, filters):
        self.calls.append(("list", owner_id, filters))
        return SimpleNamespace(items=self.items, total=1)

    async def get(self, experiment_id, owner_id):
        self.calls.append(("get", experiment_id, owner_id))
        if self.missing:
            return None
        return {**self.items[0], "id": experiment_id, "owner_id": owner_id}

    async def compare(self, left_id, right_id, owner_id):
        self.calls.append(("compare", left_id, right_id, owner_id))
        return {
            "left_id": left_id,
            "right_id": right_id,
            "changes": [{"path": "model", "changed": True}],
            "metric_comparisons": [{"key": "accuracy", "outcome": "improved"}],
        }

    async def report(self, experiment_id, owner_id):
        self.calls.append(("report", experiment_id, owner_id))
        return f"# Experiment {experiment_id}\n"

    async def manifest(self, experiment_id, owner_id):
        self.calls.append(("manifest", experiment_id, owner_id))
        return {"experiment_id": experiment_id, "owner_id": owner_id}

    async def seed_demo(self, *, owner_id, replace):
        self.calls.append(("seed_demo", owner_id, replace))
        return [
            {"id": "demo-1"},
            {"id": "demo-2"},
            {"id": "demo-3"},
        ]


def _run(monkeypatch, service, argv):
    monkeypatch.setattr(
        experiments_cli,
        "ExperimentService",
        lambda *, data_dir=None: service,
    )
    result = experiments_cli.main(argv, prog="experiment-test")
    assert service.initialized is True
    assert service.closed is True
    return result


def test_list_json_passes_filters_owner_and_pagination(monkeypatch, capsys, tmp_path):
    service = FakeExperimentService()

    result = _run(
        monkeypatch,
        service,
        [
            "--data-dir",
            str(tmp_path),
            "--owner",
            "owner-a",
            "list",
            "--status",
            "completed",
            "--model",
            "org/model-a",
            "--session",
            "session-1",
            "--demo-only",
            "--limit",
            "10",
            "--offset",
            "2",
            "--json",
        ],
    )

    assert result == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["items"][0]["id"] == "exp-1"
    assert payload["limit"] == 10
    _, owner_id, filters = service.calls[0]
    assert owner_id == "owner-a"
    assert filters.status.value == "completed"
    assert filters.model == "org/model-a"
    assert filters.session_id == "session-1"
    assert filters.demo is True
    assert filters.offset == 2


def test_show_missing_returns_not_found_exit_code(monkeypatch, capsys):
    service = FakeExperimentService()
    service.missing = True

    result = _run(monkeypatch, service, ["show", "missing-id"])

    assert result == 2
    assert "Experiment not found" in capsys.readouterr().err


def test_compare_prints_stable_json(monkeypatch, capsys):
    service = FakeExperimentService()

    assert _run(monkeypatch, service, ["compare", "exp-a", "exp-b"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["left_id"] == "exp-a"
    assert payload["right_id"] == "exp-b"
    assert payload["metric_comparisons"][0]["outcome"] == "improved"


def test_report_and_manifest_can_export_without_overwriting(
    monkeypatch, capsys, tmp_path
):
    service = FakeExperimentService()
    report_path = tmp_path / "experiment-report.md"
    manifest_path = tmp_path / "experiment-manifest.json"

    assert (
        _run(
            monkeypatch,
            service,
            ["report", "exp-1", "--output", str(report_path)],
        )
        == 0
    )
    assert report_path.read_text(encoding="utf-8") == "# Experiment exp-1\n"

    assert (
        _run(
            monkeypatch,
            service,
            ["manifest", "exp-1", "--output", str(manifest_path)],
        )
        == 0
    )
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == {
        "experiment_id": "exp-1",
        "owner_id": "dev",
    }

    assert (
        _run(
            monkeypatch,
            service,
            ["manifest", "exp-1", "--output", str(manifest_path)],
        )
        == 1
    )
    assert "refusing to replace" in capsys.readouterr().err


def test_seed_demo_reports_deterministic_count(monkeypatch, capsys):
    service = FakeExperimentService()

    result = _run(monkeypatch, service, ["--owner", "demo-user", "seed-demo"])

    assert result == 0
    output = capsys.readouterr().out
    assert "Seeded 3 deterministic demo experiments" in output
    assert "demo-1" in output
    assert service.calls[-1] == ("seed_demo", "demo-user", False)


def test_cli_rejects_unbounded_pagination(monkeypatch):
    service = FakeExperimentService()
    monkeypatch.setattr(
        experiments_cli,
        "ExperimentService",
        lambda *, data_dir=None: service,
    )

    try:
        experiments_cli.main(["list", "--limit", "101"], prog="experiment-test")
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("argparse should reject limit > 100")
    assert service.initialized is False


def test_pyproject_keeps_legacy_command_and_adds_brand_alias():
    root = Path(__file__).resolve().parent.parent.parent
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))

    assert project["project"]["scripts"]["ml-intern"] == "agent.main:cli"
    assert project["project"]["scripts"]["experiment-pilot"] == (
        "agent.experiments_cli:product_cli"
    )


def test_experiment_cli_import_does_not_load_llm_runtime():
    root = Path(__file__).resolve().parent.parent.parent
    command = (
        "import sys; import agent.experiments_cli; "
        "assert 'litellm' not in sys.modules; "
        "assert 'agent.core.agent_loop' not in sys.modules"
    )

    result = subprocess.run(
        [sys.executable, "-c", command],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr


def test_product_cli_dispatches_without_importing_legacy_agent(monkeypatch):
    calls = []
    monkeypatch.setattr(
        experiments_cli,
        "main",
        lambda argv, *, prog: calls.append((argv, prog)) or 7,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["experiment-pilot", "experiment", "list", "--json"],
    )

    try:
        experiments_cli.product_cli()
    except SystemExit as exc:
        assert exc.code == 7
    else:
        raise AssertionError("product_cli should exit with the experiment result")

    assert calls == [(["list", "--json"], "experiment-pilot experiment")]
