import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from dependencies import get_current_user  # noqa: E402
from routes.experiments import router  # noqa: E402

from agent.experiments import ExperimentStoreError  # noqa: E402


class FakeExperimentService:
    def __init__(self):
        self.calls = []
        self.items = [
            {
                "id": "exp-1",
                "session_id": "session-1",
                "started_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
                "owner_id": "owner-a",
                "task": "Evaluate a classifier",
                "status": "completed",
            }
        ]
        self.missing = False
        self.fail_store = False

    async def list(self, owner_id, filters):
        self.calls.append(("list", owner_id, filters))
        if self.fail_store:
            raise ExperimentStoreError("sqlite path C:/private/experiments.sqlite3")
        return SimpleNamespace(items=self.items, total=len(self.items))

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
            "changes": [
                {
                    "path": "model.model_id",
                    "label": "Model",
                    "left": "model-a",
                    "right": "model-b",
                    "changed": True,
                }
            ],
            "metric_comparisons": [
                {
                    "name": "Accuracy",
                    "key": "accuracy",
                    "left": 0.8,
                    "right": 0.9,
                    "direction": "maximize",
                    "outcome": "improved",
                    "delta": 0.1,
                }
            ],
        }

    async def manifest(self, experiment_id, owner_id):
        self.calls.append(("manifest", experiment_id, owner_id))
        return {"experiment_id": experiment_id, "owner_id": owner_id}

    async def report(self, experiment_id, owner_id):
        self.calls.append(("report", experiment_id, owner_id))
        return f"# Experiment {experiment_id}\n\nOwner: {owner_id}\n"

    async def seed_demo(self, *, owner_id, replace):
        self.calls.append(("seed_demo", owner_id, replace))
        return [
            {
                "id": "demo-1",
                "owner_id": owner_id,
                "session_id": "demo-session",
                "task": "Explore deterministic demo data",
                "is_demo": True,
                "started_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        ]


def _client(service=None, *, owner_id="owner-a"):
    app = FastAPI()
    app.state.experiment_service = service or FakeExperimentService()
    app.dependency_overrides[get_current_user] = lambda: {"user_id": owner_id}
    app.include_router(router)
    return TestClient(app), app.state.experiment_service


def test_list_applies_owner_scoped_bounded_filters_and_pagination():
    client, service = _client()

    response = client.get(
        "/api/experiments",
        params={
            "search": "classifier",
            "status": "completed",
            "model": "org/model-a",
            "dataset": "org/data-a",
            "session": "session-1",
            "date_from": "2026-01-01T00:00:00Z",
            "date_to": "2026-02-01T00:00:00Z",
            "demo": "true",
            "limit": 20,
            "offset": 5,
        },
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["limit"] == 20
    assert response.json()["offset"] == 5
    _, owner_id, filters = service.calls[0]
    assert owner_id == "owner-a"
    assert filters.search == "classifier"
    assert filters.status.value == "completed"
    assert filters.model == "org/model-a"
    assert filters.dataset == "org/data-a"
    assert filters.session_id == "session-1"
    assert filters.date_from == datetime(2026, 1, 1, tzinfo=UTC)
    assert filters.date_to == datetime(2026, 2, 1, tzinfo=UTC)
    assert filters.demo is True
    assert filters.limit == 20
    assert filters.offset == 5


def test_list_rejects_unbounded_or_reversed_queries_before_storage():
    client, service = _client()

    assert client.get("/api/experiments?limit=101").status_code == 422
    assert client.get("/api/experiments?offset=100001").status_code == 422
    assert (
        client.get(
            "/api/experiments?date_from=2026-02-01&date_to=2026-01-01"
        ).status_code
        == 422
    )
    assert service.calls == []


def test_detail_is_owner_scoped_and_missing_is_404():
    client, service = _client(owner_id="owner-b")

    response = client.get("/api/experiments/exp-123")
    assert response.status_code == 200
    assert "owner_id" not in response.json()
    assert service.calls[-1] == ("get", "exp-123", "owner-b")

    service.missing = True
    response = client.get("/api/experiments/not-mine")
    assert response.status_code == 404
    assert "owner" not in response.text.lower()


def test_compare_supports_get_and_post_with_stable_shape():
    client, service = _client()

    get_response = client.get(
        "/api/experiments/compare",
        params={"left_id": "exp-a", "right_id": "exp-b"},
    )
    post_response = client.post(
        "/api/experiments/compare",
        json={"left_id": "exp-a", "right_id": "exp-b"},
    )

    for response in (get_response, post_response):
        assert response.status_code == 200
        payload = response.json()
        assert payload["left_id"] == "exp-a"
        assert payload["right_id"] == "exp-b"
        assert payload["changes"][0]["changed"] is True
        assert payload["metric_comparisons"][0]["outcome"] == "improved"
    assert service.calls[-1] == ("compare", "exp-a", "exp-b", "owner-a")


def test_manifest_and_report_are_in_memory_safe_attachments():
    client, service = _client()

    manifest = client.get("/api/experiments/exp-123/manifest")
    assert manifest.status_code == 200
    assert manifest.json()["experiment_id"] == "exp-123"
    assert (
        manifest.headers["content-disposition"]
        == 'attachment; filename="experiment-exp-123-manifest.json"'
    )
    assert manifest.headers["x-content-type-options"] == "nosniff"

    report = client.get("/api/experiments/exp-123/report")
    assert report.status_code == 200
    assert report.text.startswith("# Experiment exp-123")
    assert report.headers["content-type"].startswith("text/markdown")
    assert (
        report.headers["content-disposition"]
        == 'attachment; filename="experiment-exp-123-report.md"'
    )
    assert service.calls[-1] == ("report", "exp-123", "owner-a")


def test_identifiers_reject_path_and_header_injection():
    client, _ = _client()

    assert client.get("/api/experiments/%2E%2E%2Fsecret/manifest").status_code == 404
    assert (
        client.get(
            "/api/experiments/compare",
            params={"left_id": 'exp-a"\r\nX-Test: bad', "right_id": "exp-b"},
        ).status_code
        == 422
    )


def test_seed_demo_is_owner_scoped_and_explicitly_marked():
    client, service = _client(owner_id="recruiter")

    response = client.post("/api/experiments/seed-demo", json={"replace": True})

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert "owner_id" not in response.json()["items"][0]
    assert response.json()["items"][0]["is_demo"] is True
    assert service.calls[-1] == ("seed_demo", "recruiter", True)


def test_openapi_declares_public_experiment_responses_without_owner_id():
    client, _ = _client()

    document = client.get("/openapi.json").json()
    schemas = document["components"]["schemas"]
    public_run = schemas["ExperimentResponse"]

    assert "owner_id" not in public_run["properties"]
    assert (
        document["paths"]["/api/experiments"]["get"]["responses"]["200"]["content"][
            "application/json"
        ]["schema"]["$ref"]
        == "#/components/schemas/ExperimentListResponse"
    )
    assert (
        document["paths"]["/api/experiments/{experiment_id}"]["get"]["responses"][
            "200"
        ]["content"]["application/json"]["schema"]["$ref"]
        == "#/components/schemas/ExperimentResponse"
    )
    assert (
        document["paths"]["/api/experiments/seed-demo"]["post"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]["$ref"]
        == "#/components/schemas/DemoSeedResponse"
    )
    comparison = schemas["ExperimentComparison"]
    assert (
        comparison["properties"]["changes"]["items"]["$ref"]
        == "#/components/schemas/FieldComparison"
    )
    assert "label" in schemas["FieldComparison"]["properties"]


def test_storage_errors_do_not_leak_paths_or_driver_details():
    client, service = _client()
    service.fail_store = True

    response = client.get("/api/experiments")

    assert response.status_code == 503
    assert "private" not in response.text
    assert "sqlite" not in response.text.lower()


def test_unknown_identity_sentinel_is_rejected() -> None:
    client, service = _client(owner_id="unknown")

    response = client.get("/api/experiments")

    assert response.status_code == 401
    assert service.calls == []
