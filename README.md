# ExperimentPilot

### Reproducible Autonomous ML Research

ExperimentPilot is an autonomous ML research workspace that records the context behind every run: source revision, models, datasets, configuration, environment, tools, Hugging Face Jobs, metrics, usage, artifacts, and failures. The result is a searchable experiment registry with honest provenance, direction-aware comparisons, and deterministic reproduction reports.

> ExperimentPilot is based on Hugging Face's open-source `ml-intern` project.
>
> Upstream: [huggingface/ml-intern](https://github.com/huggingface/ml-intern)

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![React](https://img.shields.io/badge/UI-React%20%2B%20TypeScript-149ECA)

## Demo

The deterministic demo works without an API key, GPU, MongoDB, or paid service. It seeds four runs—baseline, tuned, smaller-model, and failed-job cases—clearly marked as **DEMO DATA**.

| Experiments dashboard | Experiment detail | Run comparison |
|---|---|---|
| _Screenshot placeholder: searchable run registry_ | _Screenshot placeholder: provenance and reproducibility_ | _Screenshot placeholder: changed fields and metric outcomes_ |

To prepare the screenshots after starting the app:

1. Capture `docs/screenshots/experiments-dashboard.png` at `http://localhost:5173/#/experiments` with all four demo runs, summary cards, filters, and DEMO badges visible.
2. Open the tuned demo run and capture `docs/screenshots/experiment-detail.png` with the summary, **Complete provenance** badge, model, dataset, and export actions visible.
3. Scroll the same detail page and capture `docs/screenshots/experiment-provenance.png` with source, environment/hardware, metrics, usage, and missing-provenance sections visible.
4. Choose the baseline as Run A and tuned run as Run B, then capture `docs/screenshots/experiment-compare.png` with accuracy/loss outcomes and highlighted changed fields visible.
5. Export the tuned run's Markdown report and capture `docs/screenshots/experiment-report.png` rendered in a Markdown preview, including the reproducibility checklist and reproduction notes.

Replace the three placeholders above with the first, second, and fourth images once captured. Use a 1440 × 900 viewport, the dark theme, and no browser developer tools in frame.

## Why ExperimentPilot?

Autonomous agents can write training code and launch compute, but an answer alone does not explain what actually ran. Reproducing an ML result also requires the Git revision, model and dataset revisions, parameters, seeds, software environment, hardware, tool activity, usage, and artifacts.

ExperimentPilot attaches that record to the existing agent lifecycle instead of creating a parallel demo workflow. Every top-level submission opens an experiment. Session events and ToolRouter calls update it. Approvals survive a pause/resume boundary. Terminal events close it. When evidence is unavailable, the record stays explicit about what is missing rather than inventing a value.

## Key Features

- **Lifecycle-native tracking:** one experiment per top-level agent submission, including approval waits, resumed sessions, interrupts, errors, and shutdowns.
- **Structured provenance:** strict Pydantic models for Git, environments, hardware, models, datasets, metrics, jobs, tools, artifacts, usage, and missing evidence.
- **Graceful collectors:** Git, Python, platform, dependency, CPU, RAM, GPU, and CUDA collection degrades to explicit unknowns.
- **Agent-reported metadata:** the built-in `experiment_log` tool records workload/evaluator models, dataset revisions and fingerprints, configuration, hyperparameters, seeds, metrics, and artifacts as they become known.
- **Local-first persistence:** SQLite works out of the box; configured MongoDB is preferred with SQLite fallback when initialization fails.
- **Honest comparisons:** scalar and structured changes are shown side by side; numerical metrics are called improved, regressed, or unchanged only when directionality is known.
- **Deterministic reproducibility:** rule-based Complete, Partial, or Insufficient provenance classification—no LLM judgment.
- **Portable exports:** secret-redacted `experiment-manifest.json` and human-readable `experiment-report.md` generated in memory.
- **Owner-scoped API:** authenticated FastAPI routes for list, filter, inspect, compare, seed, and export operations.
- **Professional UI and CLI:** dashboard, detail, comparison, filters, downloads, and local inspection commands.
- **Credential-free demo:** four stable fixtures with different models, configurations, metrics, runtimes, and failure states.
- **Defense in depth:** key-aware secret redaction, URL credential removal, bounded payloads, safe IDs, safe download names, and no caller-controlled export paths.

## Architecture

```mermaid
flowchart TB
    User[User] --> Web[React web UI]
    User --> CLI[Agent and experiment CLI]

    Web -->|REST + SSE| API[FastAPI]
    API --> Agent[ML agent loop]
    CLI --> Agent

    Agent --> Router[ToolRouter]
    Router --> Builtins[Built-in tools]
    Router --> MCP[MCP servers]
    Router --> HF[Hugging Face Hub, Jobs, sandboxes]

    Agent -->|session events| Recorder[ExperimentRecorder]
    Router -->|tool start / finish| Recorder
    Recorder --> Collectors[Git, environment, hardware collectors]
    Recorder --> Service[ExperimentService]

    API --> Service
    CLI --> Service
    Service --> Store{ExperimentStore}
    Store --> SQLite[(SQLite)]
    Store --> Mongo[(MongoDB, optional)]

    Service --> Compare[Comparison engine]
    Service --> Exports[Manifest + Markdown report]
    Compare --> Web
    Exports --> Web
    Compare --> CLI
    Exports --> CLI
```

The web agent transport is REST plus Server-Sent Events (SSE). Experiment list/detail/comparison traffic is ordinary authenticated REST. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for lifecycle, event, persistence, and security details.

## Experiment Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Running: top-level user submission
    Running --> WaitingApproval: approval_required
    WaitingApproval --> Running: approval decision received
    WaitingApproval --> Interrupted: superseded
    Running --> Completed: turn_complete
    Running --> Failed: error or session_terminated
    Running --> Interrupted: interrupt or new submission
    Running --> Cancelled: shutdown
    Completed --> [*]
    Failed --> [*]
    Interrupted --> [*]
    Cancelled --> [*]
```

At run start, ExperimentPilot captures Git and controller-environment provenance. While the agent works, the Session event seam records LLM usage, approval state, Hugging Face Job transitions, and sandbox context. ToolRouter records bounded, redacted inputs and output previews for built-in and MCP tools. The `experiment_log` tool adds ML-specific facts discovered during execution. Persistence failures are best effort and do not crash the agent.

## Tech Stack

| Layer | Technologies |
|---|---|
| Agent runtime | Python 3.11+, asyncio, LiteLLM, Hugging Face Hub/Jobs, FastMCP |
| Domain and API | Pydantic v2, FastAPI, Uvicorn |
| Persistence | SQLite, optional MongoDB via PyMongo |
| Frontend | React 18, TypeScript, Material UI 6, Zustand, Vite |
| Live transport | REST + SSE |
| Quality | pytest, pytest-asyncio, Ruff, Vitest, ESLint, TypeScript |
| Packaging | uv, npm, multi-stage Docker build |

## Quick Start

### Prerequisites

- Git
- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Node.js 20 and npm

### Install

```bash
git clone https://github.com/YOUR_USERNAME/experiment-pilot.git
cd experiment-pilot
uv sync --extra dev

cd frontend
npm ci
cd ..
```

No credential is required to browse seeded experiments. Create `.env` only when you want the autonomous agent, Hugging Face services, MongoDB, or production OAuth:

```bash
cp .env.example .env
```

### Start the web app

Use one absolute experiment-data directory so the CLI and backend open the same SQLite database.

Terminal 1 (backend, Bash):

```bash
export EXPERIMENTPILOT_DATA_DIR="$PWD/.experiment-pilot"
uv run experiment-pilot experiment seed-demo
cd backend
uv run uvicorn main:app --host 127.0.0.1 --port 7860 --reload
```

PowerShell equivalent:

```powershell
$env:EXPERIMENTPILOT_DATA_DIR = Join-Path (Get-Location) ".experiment-pilot"
uv run experiment-pilot experiment seed-demo
Set-Location backend
uv run uvicorn main:app --host 127.0.0.1 --port 7860 --reload
```

Terminal 2 (frontend):

```bash
cd frontend
npm run dev
```

Open [http://localhost:5173/#/experiments](http://localhost:5173/#/experiments). Local development disables OAuth when `OAUTH_CLIENT_ID` is unset. Without a resolvable `HF_TOKEN`, data is partitioned under the `dev` owner; when a token resolves successfully, its Hugging Face username is used instead.

### Run the autonomous agent

Hosted inference and Hugging Face actions require an appropriate token:

```bash
export HF_TOKEN=hf_...
uv run experiment-pilot "Evaluate two text-classification configurations and record the metrics"
```

Interactive mode is also available:

```bash
uv run experiment-pilot
```

The original `ml-intern` entry point remains available for compatibility.

## Demo Mode

Seed four idempotent fixtures into the local owner partition:

```bash
uv run experiment-pilot experiment --data-dir .experiment-pilot seed-demo
```

Use `--replace` to restore the fixtures after editing them:

```bash
uv run experiment-pilot experiment --data-dir .experiment-pilot seed-demo --replace
```

You can also click **Load demo experiments** on an empty dashboard or seed through the running backend:

```bash
curl -X POST http://localhost:7860/api/experiments/seed-demo \
  -H "Content-Type: application/json" \
  -d '{"replace": false}'
```

Suggested walkthrough:

1. Open **Experiments** and filter the registry by status, model, dataset, date, or data source.
2. Inspect the tuned run; review its source, model/dataset revisions, configuration, environment, metrics, usage, artifacts, and reproducibility checks.
3. Compare the baseline and tuned runs. Accuracy is maximize, loss is minimize, so both outcomes have meaningful semantics.
4. Compare either completed run with the failed run to see missing provenance and non-comparable metrics.
5. Download the JSON manifest and Markdown report from the detail page.

The fixture values are illustrative demo data, not benchmark claims.

## API

All experiment routes are owner-scoped through the existing authentication dependency. With OAuth disabled and no resolvable `HF_TOKEN`, local requests use the `dev` owner. FastAPI docs are available at `http://localhost:7860/docs` outside Hugging Face Spaces.

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/experiments` | List and filter runs with bounded pagination |
| `GET` | `/api/experiments/{id}` | Fetch one owner-scoped run |
| `GET` | `/api/experiments/compare?left_id=...&right_id=...` | Compare two runs |
| `POST` | `/api/experiments/compare` | Compare using a JSON body |
| `GET` | `/api/experiments/{id}/manifest` | Download a redacted JSON manifest |
| `GET` | `/api/experiments/{id}/report` | Download a redacted Markdown report |
| `POST` | `/api/experiments/seed-demo` | Seed deterministic demo runs for the caller |

List filters are `search`, `status`, `model`, `dataset`, `session`, `date_from`, `date_to`, `demo`, `limit`, and `offset`.

```bash
curl "http://localhost:7860/api/experiments?status=completed&demo=true&limit=20"

curl -X POST http://localhost:7860/api/experiments/compare \
  -H "Content-Type: application/json" \
  -d '{"left_id":"RUN_A","right_id":"RUN_B"}'
```

Production deployments can authenticate with Hugging Face OAuth cookies or a Bearer token. Export endpoints never accept a filesystem path; reports are rendered in memory with conservative attachment names.

## CLI

The branded CLI keeps the autonomous agent as its default behavior and exposes experiment operations under the `experiment` namespace:

```bash
uv run experiment-pilot experiment list
uv run experiment-pilot experiment list --status completed --model distilbert/distilbert-base-uncased
uv run experiment-pilot experiment list --demo-only --json
uv run experiment-pilot experiment show <experiment-id>
uv run experiment-pilot experiment compare <run-a-id> <run-b-id>
uv run experiment-pilot experiment report <experiment-id>
uv run experiment-pilot experiment report <experiment-id> --output experiment-report.md
uv run experiment-pilot experiment manifest <experiment-id> --output experiment-manifest.json
uv run experiment-pilot experiment seed-demo
```

Global experiment options must appear before the operation:

```bash
uv run experiment-pilot experiment \
  --data-dir .experiment-pilot \
  --owner dev \
  list --limit 10
```

Output files are not overwritten unless `--force` is provided. Experiment IDs and pagination are validated before storage access.

## Example Experiment

This abbreviated record mirrors the seeded tuned fixture. It is explicitly demo data:

```json
{
  "id": "<deterministic-demo-id>",
  "is_demo": true,
  "task": "DEMO: tune learning rate and warmup",
  "status": "completed",
  "source": {
    "commit_sha": "<demo-commit>",
    "branch": "demo",
    "dirty": false
  },
  "models": [
    {
      "role": "workload",
      "provider": "huggingface",
      "model_id": "distilbert/distilbert-base-uncased",
      "resolved_revision": "demo-revision-baseline"
    }
  ],
  "datasets": [
    {
      "dataset_id": "demo-org/demo-sentiment",
      "resolved_revision": "demo-dataset-revision",
      "fingerprint": "demo-dataset-fingerprint-v1"
    }
  ],
  "hyperparameters": {
    "learning_rate": 0.00003
  },
  "seeds": {
    "training": 17
  },
  "metrics": [
    {"name": "accuracy", "value": 0.879, "direction": "maximize"},
    {"name": "loss", "value": 0.348, "direction": "minimize"}
  ],
  "reproducibility": {
    "status": "complete",
    "label": "Complete provenance"
  }
}
```

Unknown production values serialize as `null` or an empty collection and are accompanied by `missing_provenance` reasons where required. An unavailable cost is not represented as a measured zero.

## Testing

Run the repository checks from the project root:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Run frontend checks from `frontend/`:

```bash
npm run lint
npm run test
npm run build
```

The ExperimentPilot suite covers domain validation and serialization, Git/environment/hardware fallbacks, lifecycle capture, SQLite and Mongo fallback behavior, comparisons and metric directionality, reproducibility, manifests and reports, owner-scoped APIs and filtering, CLI flows, demo fixtures, payload bounds, and secret redaction. Tests do not require paid APIs, a GPU, remote MongoDB, or external Hugging Face Jobs.

## Project Structure

```text
experiment-pilot/
├── agent/
│   ├── core/                 # Agent loop, sessions, ToolRouter, events, telemetry
│   ├── experiments/          # Models, recorder, collectors, stores, compare, exports
│   ├── experiments_cli.py    # Experiment inspection/export command namespace
│   └── tools/                # Hugging Face, local, sandbox, and research tools
├── backend/
│   ├── routes/experiments.py # Owner-scoped experiment API
│   └── main.py               # FastAPI lifecycle and route registration
├── frontend/src/
│   ├── components/Experiments/ # Dashboard, detail, compare views
│   ├── store/experimentStore.ts
│   └── utils/experimentsApi.ts
├── tests/                    # Existing upstream tests plus ExperimentPilot coverage
├── docs/
│   ├── ARCHITECTURE.md
│   └── PORTFOLIO.md
├── configs/                  # CLI and web agent defaults
└── .experiment-pilot/        # Ignored local SQLite data (created at runtime)
```

## Design Decisions

1. **Integrate at stable seams.** Session events and ToolRouter calls already describe agent execution, so the recorder observes those seams instead of duplicating the workflow.
2. **Treat provenance as evidence.** Unknown values remain unknown, sources are labeled, and required gaps become explicit missing-provenance records.
3. **Keep classification deterministic.** Reproducibility is computed from versioned checks; the same record always receives the same status.
4. **Require metric semantics.** A numeric delta is always available when both values exist, but improvement/regression labels require a shared maximize/minimize direction.
5. **Prefer local-first operation.** SQLite is zero-setup. MongoDB is optional and falls back only when its initial connection cannot be established.
6. **Make observation non-fatal.** Tracking failures are logged without taking down the research task.
7. **Keep exports pure.** Reports and manifests are rendered from stored domain models, in memory, without user-selected server paths or an LLM.
8. **Preserve live chat state.** Hash-based experiment routes keep background chat components mounted so their SSE subscriptions continue while the dashboard is open.
9. **Bound untrusted data.** Tool arguments, outputs, IDs, filters, strings, and aggregate payloads have explicit limits before persistence or export.

## Privacy and Trace Sharing

The shipped CLI and frontend configs set both `save_sessions` and `share_traces` to `false`. Experiment data therefore stays in the configured SQLite or MongoDB store by default, and session trajectories are not uploaded.

These settings are separate from experiment storage:

- `save_sessions: true` enables local trajectory saves and upload of the row-format session record to `session_dataset_repo`.
- `share_traces: true` additionally allows the per-user trace mirror when session saving runs and an authenticated Hugging Face username is available.
- Keep **both false** for a local-only deployment.

Experiment records are sanitized before persistence and again before export. Key-aware redaction covers obvious secrets such as API keys, tokens, authorization headers, cookies, passwords, private keys, and credentials; URL user-info is removed; payload size/depth is bounded. This is defense in depth—do not intentionally pass secrets to `experiment_log` or place them in model outputs.

Using hosted inference, the Hugging Face Hub, MCP servers, OAuth, or Jobs still sends the data required by those services. Review each external service before enabling it.

## Limitations

- The live agent channel is REST + SSE, not WebSockets. The dependency and Vite proxy retain WebSocket capability, but the current backend exposes no WebSocket agent route.
- Demo browsing is credential-free; autonomous hosted inference, Hub writes, sandboxes, and Hugging Face Jobs require appropriate credentials and may incur provider charges.
- GPU and CUDA provenance is best effort. CPU-only systems remain supported and report absent or unknown accelerator details.
- MongoDB is optional. Fallback to SQLite happens during store initialization; an outage after MongoDB has been selected is surfaced as a storage error rather than silently switching databases mid-run.
- Git provenance can be incomplete outside a repository, in a detached/unborn state, or when a remote is unavailable. Dirty trees intentionally reduce reproducibility.
- Model and dataset revisions cannot always be inferred from generic tool output. The agent should use `experiment_log` when it resolves them.
- Evaluation metrics are captured through structured events and `experiment_log`; there is not yet a dedicated adapter for every training/evaluation framework.
- Cost is shown only when LiteLLM or a job event supplies a reliable estimate. Unsupported providers remain explicitly unavailable.
- SQLite is appropriate for local demos and a single application process; use MongoDB for shared/multi-instance deployments.
- Demo metrics are fixtures for product exploration, not real benchmark results.

## Roadmap

- Add adapters for common training and evaluation frameworks so metrics, dataset fingerprints, and seeds can be captured without explicit agent logging.
- Resolve Hugging Face model and dataset revisions against the Hub when credentials and network access are available.
- Add experiment tags, saved searches, pagination controls, and comparison sets larger than two runs.
- Add artifact integrity verification and one-command reproduction bundles.
- Add OpenTelemetry export for operational metrics while keeping experiment provenance separate.
- Add a migration/versioning command for long-lived experiment stores.
- Add deployment guidance for a multi-instance MongoDB-backed service.

## Upstream / Attribution

> ExperimentPilot is based on Hugging Face's open-source `ml-intern` project.

The autonomous agent loop, tool ecosystem, MCP and Hugging Face integrations, approval system, session/event architecture, CLI foundation, FastAPI application, and original React interface come from [huggingface/ml-intern](https://github.com/huggingface/ml-intern) and its contributors.

ExperimentPilot preserves the upstream Git history and the original [Apache-2.0 license](LICENSE). It does not claim authorship of Hugging Face's underlying agent framework.

## Original ExperimentPilot Contributions

The work added in this project is limited to:

- Strict experiment provenance domain models with explicit missing values and source labels.
- Git, Python/dependency, OS, CPU, RAM, GPU, and CUDA provenance collectors with graceful fallback.
- Experiment recording integrated into top-level submissions, Session events, ToolRouter calls, approvals/resume, Hugging Face Job telemetry, and terminal states.
- The structured `experiment_log` built-in tool for models, datasets, configuration, hyperparameters, seeds, metrics, and artifacts.
- An owner-scoped storage abstraction with zero-setup SQLite, optional MongoDB, and initialization fallback.
- Direction-aware experiment comparison across source, model, dataset, configuration, environment, hardware, metrics, runtime, usage, jobs, and artifacts.
- Deterministic reproducibility classification, JSON manifests, and Markdown reports.
- Authenticated experiment list/detail/compare/export/demo APIs with bounded inputs and safe in-memory downloads.
- The Experiments dashboard, detail view, comparison interface, filters, and export controls.
- Experiment CLI commands and four deterministic, clearly labeled demo runs.
- Experiment/session secret redaction hardening, bounded payload handling, and explicit cost-availability semantics.
- Tests and documentation for the ExperimentPilot workflows.

For a technical walkthrough and interview preparation, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/PORTFOLIO.md](docs/PORTFOLIO.md).
