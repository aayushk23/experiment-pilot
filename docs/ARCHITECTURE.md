# ExperimentPilot Architecture

This document describes the ExperimentPilot extension as implemented in this repository. It separates the upstream `ml-intern` runtime from the new experiment-provenance path and follows one run from submission through storage, comparison, and export.

> ExperimentPilot is based on Hugging Face's open-source `ml-intern` project: [huggingface/ml-intern](https://github.com/huggingface/ml-intern).

## System Context

ExperimentPilot adds an experiment control plane around the existing autonomous ML agent. It does not replace the agent loop, approval system, ToolRouter, MCP client, Hugging Face integrations, or session transport.

```mermaid
flowchart LR
    subgraph Clients
        Browser[React browser app]
        AgentCLI[Autonomous agent CLI]
        ExperimentCLI[Experiment CLI]
    end

    subgraph Application
        API[FastAPI]
        Loop[Agent submission loop]
        Session[Session and event queue]
        Router[ToolRouter]
        Recorder[ExperimentRecorder]
        Service[ExperimentService]
        Compare[Comparison engine]
        Render[Manifest and report renderers]
    end

    subgraph Integrations
        Builtins[Built-in tools]
        MCP[MCP servers]
        HF[Hugging Face Hub, Jobs, sandboxes]
        LLM[LiteLLM providers]
    end

    subgraph Data
        SQLite[(SQLite)]
        Mongo[(MongoDB)]
    end

    Browser -->|REST requests| API
    API --> Loop
    Loop --> Session
    Session -->|SSE events| Browser
    AgentCLI --> Loop

    Loop --> LLM
    Loop --> Router
    Router --> Builtins
    Router --> MCP
    Router --> HF

    Session -->|events| Recorder
    Router -->|tool boundaries| Recorder
    Recorder --> Service
    ExperimentCLI --> Service
    API --> Service
    Service --> Compare
    Service --> Render
    Service --> SQLite
    Service --> Mongo
```

The browser's live agent channel is REST plus Server-Sent Events (SSE). There is no active WebSocket endpoint. Experiment registry operations are normal request/response REST calls.

## Major Components

| Component | Responsibility |
|---|---|
| `agent/core/agent_loop.py` | Routes submissions, runs the LLM/tool loop, handles approvals and terminal events, and attaches/resumes a recorder. |
| `agent/core/session.py` | Owns session state and the central event seam; forwards emitted events to the recorder on a best-effort basis. |
| `agent/core/tools.py` | Registers built-in/MCP tools and records start/finish boundaries for every routed call. |
| `agent/experiments/models.py` | Strict experiment aggregate and provenance value objects. |
| `agent/experiments/collectors.py` | Best-effort Git, environment, dependency, CPU, RAM, GPU, and CUDA collection. |
| `agent/experiments/recorder.py` | Concurrency-safe bridge from session events and tool calls to one active experiment. |
| `agent/experiments/tool.py` | Structured `experiment_log` tool for ML facts that generic events cannot infer safely. |
| `agent/experiments/storage.py` | Async store contract plus SQLite, MongoDB, and initialization-fallback adapters. |
| `agent/experiments/service.py` | Owner-scoped lifecycle, query, comparison, export, and demo orchestration. |
| `agent/experiments/comparison.py` | Deterministic field and direction-aware metric comparison. |
| `agent/experiments/reproducibility.py` | Versioned rule-based provenance classification. |
| `agent/experiments/rendering.py` | Secret-redacted JSON manifest and Markdown report generation. |
| `backend/routes/experiments.py` | Authenticated, bounded API surface. |
| `frontend/src/components/Experiments/` | Dashboard, detail, and comparison views. |

## Domain Model

`ExperimentRun` is the aggregate persisted by every store. It contains:

- Identity: schema version, experiment ID, owner, session, task, demo marker.
- Lifecycle: queued/running/waiting-approval/completed/failed/interrupted/cancelled, timestamps, and duration.
- Source: repository root/URL, commit, branch, detached state, dirty state, collection source, and collection error.
- Environment: Python, implementation, OS/platform, architecture, dependency list/fingerprint, scope, and collection error.
- Hardware: CPU model/count, RAM, GPU models/count, CUDA version, and accelerator availability.
- ML inputs: agent/workload/evaluator models, dataset revisions/fingerprints, configuration, hyperparameters, and seeds.
- Execution: tool calls, Hugging Face Jobs, artifacts, outputs, errors, and warnings.
- Results: typed numerical metrics with split, step, unit, source, and direction.
- Usage: prompt/completion/cache tokens, call count, latency, estimated cost, availability flag, source, and currency.
- Reproducibility: deterministic assessment, individual checks, and explicit missing-provenance reasons.

The model uses Pydantic with `extra="forbid"` and assignment validation. Unknowns remain `None` or empty collections. Zero remains a legitimate observed value. The `ProvenanceSource` enum distinguishes collected, tool-event, user-provided, agent-reported, script-literal, and demo evidence.

## Agent Lifecycle

The upstream submission loop remains the workflow authority. ExperimentPilot adds hooks around that flow.

```mermaid
sequenceDiagram
    actor User
    participant Transport as Web/CLI transport
    participant Loop as submission_loop
    participant Session
    participant Recorder
    participant Router as ToolRouter
    participant Tool as Built-in/MCP/HF tool
    participant Store as ExperimentService/Store

    User->>Transport: top-level prompt
    Transport->>Loop: USER_INPUT operation
    Loop->>Recorder: attach or resume recorder
    Loop->>Recorder: begin(task)
    Recorder->>Recorder: collect Git + environment
    Recorder->>Store: create running experiment
    Loop->>Session: processing event
    Session->>Recorder: observe_event(processing)

    loop Agent iterations
        Loop->>Session: llm_call event
        Session->>Recorder: usage update
        Loop->>Router: call_tool(name, args, session, id)
        Router->>Recorder: tool_started
        Router->>Tool: execute
        Tool-->>Router: output and success
        Router->>Recorder: tool_finished
        Recorder->>Store: save redacted aggregate
    end

    alt approval is required
        Loop->>Session: approval_required
        Session->>Recorder: waiting_approval
        User->>Transport: approval decision
        Transport->>Loop: EXEC_APPROVAL
        Loop->>Recorder: resume active session run
    end

    alt successful turn
        Loop->>Session: turn_complete
        Session->>Recorder: finish completed
    else agent error
        Loop->>Session: error
        Session->>Recorder: finish failed
    else interrupt
        Loop->>Session: interrupted
        Session->>Recorder: finish interrupted
    else shutdown
        Loop->>Session: shutdown
        Session->>Recorder: finish cancelled
    end
```

### Submission boundaries

One non-empty top-level user input creates one experiment. Before a new run begins, pending approval work is abandoned using the existing approval machinery. A stale active run is finished as interrupted, avoiding two active experiments for one recorder.

`NEW` and `RESUME` conversation operations interrupt the active run before replacing session context. `EXEC_APPROVAL` asks the service for the newest non-terminal run for the session, which reconnects a recorder after server/session restoration.

### Failure isolation

Provenance is observational. Recorder setup, event capture, tool capture, and persistence errors are logged but do not fail the agent's primary task. Recorder methods serialize mutation with an `asyncio.Lock`, then save a complete sanitized aggregate.

## Experiment Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Running: begin
    Running --> WaitingApproval: approval_required
    WaitingApproval --> Running: approval decision received
    Running --> Completed: turn_complete
    Running --> Failed: error / session_terminated
    WaitingApproval --> Failed: session_terminated
    Running --> Interrupted: interrupted / replaced
    WaitingApproval --> Interrupted: replaced
    Running --> Cancelled: shutdown
    WaitingApproval --> Cancelled: shutdown
    Completed --> [*]
    Failed --> [*]
    Interrupted --> [*]
    Cancelled --> [*]
```

The status set also includes `queued` for imported or future work, although lifecycle-created runs start in `running`. Finishing is idempotent for an already terminal in-memory run.

## Provenance Collection

### Git

The collector invokes Git without a shell and captures:

- repository root;
- credential-sanitized remote URL;
- `HEAD` commit SHA;
- current branch or detached state;
- dirty working-tree state;
- collection time and bounded error.

Remote lookup follows branch configuration when available and otherwise checks conventional configured remotes. Missing Git, a non-repository directory, an unborn branch, or command failure produces an explicit error/unknown rather than preventing the run.

### Controller environment and hardware

Collection records Python/runtime details, OS/platform/architecture, sorted installed distributions, and a deterministic dependency fingerprint. Hardware collection records CPU, logical cores, RAM, and best-effort NVIDIA GPU/CUDA data. Dependency and GPU discovery run with bounds and graceful fallback.

### Models, datasets, metrics, and artifacts

Generic events cannot reliably infer every workload fact. The reserved built-in `experiment_log` tool accepts schema-validated arrays/objects for:

- agent, workload, and evaluator models;
- requested and resolved model revisions;
- dataset ID, revision, fingerprint, configuration, and split;
- run configuration, hyperparameters, and random seeds;
- finite metrics with maximize/minimize/neutral/unknown direction;
- artifact URI, type, revision, digest, size, and metadata.

MCP registration cannot overwrite a built-in name, so an MCP server cannot replace this tool.

### Event-derived facts

| Event or seam | Experiment update |
|---|---|
| `processing` | Status becomes running. |
| `approval_required` | Status becomes waiting for approval. |
| `llm_call` | Token counts, call count, aggregate latency, and cost availability/source update. |
| `hf_job_submit` | Job ID, URL, namespace, image, hardware flavor, time, and bounded metadata are added. |
| `hf_job_complete` | Terminal status, completion time, wall time, and responsible cost estimate update. |
| `sandbox_create` | A sandbox-scoped environment record is added. |
| ToolRouter start/finish | Redacted arguments, state, duration, bounded output preview, digest, and failure detail update. |
| `tool_state_change` | Rejection, cancellation, failure, or success is reflected for approval-managed calls. |
| Terminal session event | Status, end time, duration, and errors/warnings are finalized. |

High-volume assistant chunks and ordinary tool logs do not become duplicate experiment fields.

## Persistence

```mermaid
flowchart TD
    Caller[Recorder / API / CLI] --> Service[ExperimentService]
    Service --> Sanitize[Recompute reproducibility + redact + bound]
    Sanitize --> Selection{MONGODB_URI set?}
    Selection -->|No| SQLite[(SQLiteExperimentStore)]
    Selection -->|Yes| MongoInit[Initialize MongoExperimentStore]
    MongoInit -->|Success| Mongo[(MongoDB experiments)]
    MongoInit -->|Failure| SQLite
```

### Store contract

`ExperimentStore` exposes async `initialize`, `close`, `create`, `save`, `get`, `list`, and `delete`. Comparison is implemented above the store by fetching two owner-scoped aggregates. Every database operation runs synchronous drivers in worker threads so the async agent/API loop is not blocked.

### SQLite

The default path is `<data-dir>/experiments.sqlite3`, where the data directory comes from an explicit argument, `EXPERIMENTPILOT_DATA_DIR`, or `.experiment-pilot` under the process working directory. The directory is ignored by Git.

SQLite uses WAL mode, a busy timeout, short-lived connections, a composite `(owner_id, id)` primary key, queryable summary columns, and the validated full aggregate as JSON. Filters are parameterized. Search wildcard characters are escaped before `LIKE` queries.

### MongoDB

When `MONGODB_URI` exists, the service builds a Mongo adapter for `MONGODB_DB` (default `experiment_pilot`) and creates owner/status/session/model/dataset indexes. A short initialization timeout keeps local startup responsive. If initialization fails, the fallback adapter closes the failed client and selects SQLite for the process lifetime.

Fallback is deliberately not a mid-run replication strategy. Once MongoDB is selected, later operational failures surface as store errors; silently switching after writes could split one experiment history across databases.

### Owner isolation

Owner ID is part of every get/list/delete query and storage key. The web API derives it from the authenticated Hugging Face user, a resolvable `HF_TOKEN` in OAuth-disabled development, or the fallback local `dev` identity. A valid experiment ID owned by someone else returns the same not-found behavior as an absent ID.

## Reproducibility Classification

Classification is deterministic and versioned. It does not call an LLM.

The classifier checks identity, source commit/repository/cleanliness, dependency fingerprint, agent model, workload/evaluator revisions, dataset revision or fingerprint, configuration, seeds, terminal jobs, terminal tools, and run terminal state.

- **Insufficient provenance:** a foundational required check is missing—experiment identity, source commit, agent model, or environment fingerprint.
- **Partial provenance:** foundational checks pass, but another required check fails, such as a dirty tree, unresolved dataset revision, or absent required seed.
- **Complete provenance:** every required check passes.

Run terminal state is displayed but is not a required completeness check, allowing the provenance of an active run to be assessed without automatically classifying it as partial.

## Comparison Semantics

The comparison engine preserves caller-selected Run A/Run B ordering and returns:

- named scalar/structured field comparisons with left value, right value, and changed flag;
- metric comparisons keyed by metric name, split, and step;
- a summary of changed/unchanged fields and metric outcomes.

Source, agent/workload model identity and revision, primary dataset identity/revision/fingerprint, configuration, hyperparameters, seeds, environment fingerprint, hardware, jobs, artifacts, runtime, tokens, cost, latency, outputs, warnings, and errors are compared.

Metric outcome rules are intentionally conservative:

| Evidence | Outcome |
|---|---|
| Either value missing | `not_comparable` |
| Directions conflict or are neutral/unknown | `not_comparable` (delta may still be shown) |
| Shared `maximize`, right > left | `improved` |
| Shared `maximize`, right < left | `regressed` |
| Shared `minimize`, right < left | `improved` |
| Shared `minimize`, right > left | `regressed` |
| Known shared maximize/minimize and equal | `unchanged` |

This prevents the common but incorrect assumption that every larger metric is better.

## Manifest and Report Generation

Both exports are pure deterministic renderers over the stored aggregate:

- The JSON manifest adds a manifest schema version, removes internal `owner_id`, refreshes reproducibility, redacts secrets, bounds the payload, and sorts JSON keys in CLI output.
- The Markdown report includes summary, task, source, models, datasets, configuration, hyperparameters, seeds, environment/hardware, metrics, usage, jobs/artifacts, tool activity, reproduction notes, missing checks, warnings, and errors.

API downloads are generated in memory. Clients supply only a validated experiment ID, never a server path. Attachment filenames are reduced to a conservative alphabet and sent with `X-Content-Type-Options: nosniff`.

## API

The router prefix is `/api/experiments`.

| Method | Path | Input controls |
|---|---|---|
| `GET` | `/api/experiments` | Bounded search/filter strings, ISO dates, status enum, `limit` 1–100, `offset` 0–100000. |
| `GET` | `/api/experiments/{id}` | ID regex and owner scope. |
| `GET` | `/api/experiments/compare` | Two bounded ID query parameters. |
| `POST` | `/api/experiments/compare` | Strict bounded ID body. |
| `GET` | `/api/experiments/{id}/manifest` | Validated ID, in-memory JSON response. |
| `GET` | `/api/experiments/{id}/report` | Validated ID, in-memory Markdown response. |
| `POST` | `/api/experiments/seed-demo` | Optional Boolean replace flag, current owner only. |

The application lifespan initializes one process-wide `ExperimentService`, stores it on `app.state`, and closes it at shutdown. The agent recorder uses the same singleton so web writes and API reads share a store selection.

Store exceptions become generic `503` responses; connection strings, local paths, and driver details are not exposed. FastAPI/OpenAPI documentation is disabled on Hugging Face Spaces and retained for local development.

## Frontend

The React application adds hash routes without replacing the existing chat architecture:

- `#/experiments` — dashboard and filters;
- `#/experiments/{id}` — run detail and exports;
- `#/experiments/compare?left=...&right=...` — selection and side-by-side comparison.

Hash routing works with the existing static-file server without requiring a server-side SPA fallback. `AppLayout` hides the chat pane while rendering the Experiments area, but keeps every `SessionChat` mounted. Background SSE subscriptions and session state therefore continue while the user inspects runs.

`experimentStore.ts` coordinates list, detail, comparison, and demo-loading state. `experimentsApi.ts` owns request construction, status/error handling, defensive response normalization, and safe browser download names. The UI represents unknown values instead of substituting zeros and visually marks demo data and changed comparison rows.

## Transport: SSE, Not WebSockets

The agent API submits work over REST and streams event frames as `text/event-stream`. The frontend reconnects and uses status polling when necessary. SSE fits the current server-to-client event flow because approvals and new user operations are separate HTTP requests.

The repository includes a WebSocket dependency and the Vite proxy has WebSocket forwarding enabled, but that capability is not an implemented agent route. An interview explanation should not claim otherwise. A future WebSocket migration would need bidirectional protocol design, authentication/reconnect semantics, event ordering, and compatibility with existing REST clients—not just a dependency switch.

## Security and Privacy

Security controls are layered:

1. Structured redaction recognizes sensitive key names in nested dictionaries/lists.
2. String redaction handles common secret formats and credentials embedded in URLs.
3. Tool arguments and output previews are bounded; output digests preserve change evidence without retaining an unlimited body.
4. Every experiment is sanitized before database persistence and again before export.
5. Session message/event persistence uses the shared structured scrubber.
6. IDs, filters, pagination, body fields, and filenames are bounded and validated.
7. API access is owner-scoped through the existing authentication dependency.
8. Export routes do not read or write caller-selected paths.
9. Cost has a separate availability flag/source, so an unknown estimate cannot masquerade as zero spend.

Shipped configs set `save_sessions: false` and `share_traces: false`. Turning on `save_sessions` enables session trajectory saving/upload to the configured dataset; `share_traces` controls the additional personal trace mirror. These settings are independent of local experiment persistence.

Redaction is defense in depth, not a guarantee for arbitrary novel secret formats. Tools and callers should still avoid putting credentials in experiment metadata or model output.

## Graceful Degradation

| Missing capability | Behavior |
|---|---|
| No Git repository/command | Run is created with missing source evidence and bounded collector error. |
| No GPU or NVIDIA utility | CPU/environment facts remain; GPU values are empty or unknown. |
| No MongoDB URI | SQLite is selected directly. |
| MongoDB initialization fails | SQLite fallback is selected. |
| No API credentials | Demo registry/API/CLI still work; hosted agent actions do not. |
| Unknown model/dataset revision | Value remains unknown and lowers reproducibility when required. |
| Cost calculation unavailable | `cost_available=false`; no false zero-cost claim. |
| Experiment store operation fails | Agent work continues; registry operation reports/logs the storage failure. |

## Extension Points

- Add framework adapters that translate trainer/evaluator callbacks into `ExperimentMetric` and artifact records.
- Add Hub resolution collectors for immutable model/dataset revisions.
- Implement a new `ExperimentStore` without changing recorder/API/CLI call sites.
- Add new reproducibility checks by incrementing classifier behavior/version and covering it with deterministic fixtures.
- Add comparison fields without altering persisted data when they derive from the existing aggregate.
- Add new UI panels through normalized `ExperimentRun` fields while keeping API compatibility.

## Testing Boundaries

The ExperimentPilot tests isolate external dependencies. Temporary SQLite databases validate real local persistence. Mongo adapters use controlled fakes/failure paths. Git collectors use temporary repositories and non-repository directories. Hardware tests validate absence/fallback rather than requiring a GPU. API tests override authentication/service dependencies. Demo data is deterministic. Redaction tests include nested keys, URL credentials, session persistence, manifests, and reports.

The repository's quality commands are:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .

cd frontend
npm run lint
npm run test
npm run build
```

See [PORTFOLIO.md](PORTFOLIO.md) for concise interview explanations of the main tradeoffs.
