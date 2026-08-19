# ExperimentPilot Portfolio Guide

This guide helps explain ExperimentPilot accurately in a technical interview. It describes the repository's design and tradeoffs; it does not invent personal history, team context, usage numbers, or benchmark results.

> ExperimentPilot is based on Hugging Face's open-source `ml-intern` project: [huggingface/ml-intern](https://github.com/huggingface/ml-intern).

## Thirty-Second Explanation

ExperimentPilot extends an autonomous Hugging Face ML agent with lifecycle-native experiment provenance. Each top-level task becomes an experiment that captures source, environment, hardware, models, datasets, configuration, tools, jobs, metrics, usage, artifacts, and failures. Runs are stored locally in SQLite or optionally in MongoDB, exposed through an owner-scoped FastAPI API, explored in a React dashboard, compared with direction-aware metric semantics, and exported as deterministic JSON manifests or Markdown reproduction reports.

The key engineering idea is that tracking is attached to existing Session events and ToolRouter boundaries. It is not a separate fake training workflow.

## Problem Being Solved

An autonomous agent may produce code, launch a job, and report a metric, yet leave too little evidence to answer:

- Which source revision produced the result?
- Was the working tree clean?
- Which exact model and dataset revisions were used?
- What configuration and random seeds mattered?
- Where did the work run, with which dependencies and hardware?
- Which tools and Hugging Face Jobs executed, and how long did they take?
- Is a metric actually better, and what does “better” mean for that metric?
- What is missing before another person can reproduce the result?

ExperimentPilot turns those questions into a validated experiment record. The product is useful even when collection is incomplete because unknowns and their reasons are first-class data.

## Upstream Boundary

The following major capabilities come from upstream `ml-intern` and must not be presented as original ExperimentPilot work:

- the autonomous LLM agent loop and context management;
- approvals, interruption, compaction, and session operations;
- built-in tools, MCP client support, and ToolRouter foundation;
- Hugging Face research, Hub, Jobs, and sandbox integrations;
- LiteLLM model access and the original CLI behavior;
- the FastAPI/session backend and original React chat interface;
- session events, SSE streaming, authentication, and existing persistence/telemetry foundations.

The Apache-2.0 license and upstream Git history are preserved.

## Original ExperimentPilot Contributions

The implementation added:

1. Strict experiment/provenance domain models with explicit unknowns, evidence sources, and bounded fields.
2. Graceful Git, Python/dependency, operating-system, CPU, RAM, GPU, and CUDA collectors.
3. An `ExperimentRecorder` integrated with top-level submissions, Session events, ToolRouter calls, approvals/resume, Hugging Face Job events, and terminal states.
4. A reserved `experiment_log` tool for structured model, dataset, configuration, hyperparameter, seed, metric, and artifact metadata.
5. An async storage contract with SQLite, optional MongoDB, owner isolation, filtering, and initialization fallback.
6. Direction-aware field/metric comparisons that do not assume larger is always better.
7. Deterministic Complete/Partial/Insufficient provenance classification.
8. Secret-redacted JSON manifests and Markdown reproduction reports.
9. Authenticated owner-scoped experiment APIs and a bounded CLI namespace.
10. A React Experiments dashboard, detail view, comparison view, filters, and export controls.
11. Four stable runs marked as demo data, including successful and failed cases.
12. Key-aware redaction and explicit cost-availability hardening across experiment/session persistence.
13. Tests and architecture/portfolio documentation for those additions.

## System Architecture

```mermaid
flowchart TB
    User --> Web[React UI]
    User --> CLI[Agent / experiment CLI]
    Web -->|REST + SSE| FastAPI
    FastAPI --> Agent[Existing agent loop]
    CLI --> Agent
    Agent --> Router[ToolRouter + MCP + HF tools]
    Agent -->|events| Recorder[ExperimentRecorder]
    Router -->|tool start/finish| Recorder
    Recorder --> Collectors[Provenance collectors]
    Recorder --> Service[ExperimentService]
    FastAPI --> Service
    CLI --> Service
    Service --> Store[(SQLite / MongoDB)]
    Service --> Comparison
    Service --> Exports[Manifest / report]
    Comparison --> Web
    Exports --> Web
```

### Request and event paths

- Agent work enters through a top-level `USER_INPUT` operation.
- The submission loop creates one experiment and captures controller provenance.
- Session events update state and usage; ToolRouter wraps actual tool execution.
- An approval event moves the run to `waiting_approval`; an approval operation resumes the same active run.
- The agent can call `experiment_log` when it learns ML-specific evidence that generic telemetry cannot infer.
- Terminal events finalize status and duration.
- API, UI, and CLI all read through the same owner-scoped service and store contract.

## Difficult Engineering Problems

### 1. Adding tracking without duplicating the product workflow

A standalone “experiment runner” would have produced attractive demo records but failed to represent real agent execution. The implementation instead uses two existing seams: `Session.send_event` for lifecycle/telemetry and `ToolRouter.call_tool` for execution boundaries. This covers web and CLI transports because both converge on the same agent loop.

### 2. Preserving identity across approval pauses

Approval can split one logical task across requests or reconstructed session state. Closing at `approval_required` would create multiple runs; leaving everything open could orphan runs. ExperimentPilot marks the run waiting, then looks up the newest non-terminal run by owner/session during approval resume. New submissions and conversation replacements explicitly interrupt stale work.

### 3. Recording incomplete evidence honestly

Git, GPUs, revisions, tokens, and cost are not always observable. Using empty strings or zero would blur “unknown” with a real measurement. The models use nullable values, evidence sources, availability flags, collector errors, and required `missing_provenance` reasons. Reproducibility consumes those facts deterministically.

### 4. Defining metric improvement correctly

Accuracy is usually maximized; loss and latency are minimized; some metrics are neutral or ambiguous. The comparison engine requires matching known directions before labeling a change improved/regressed/unchanged. Otherwise it reports `not_comparable` while still allowing the raw delta to be shown.

### 5. Offering zero-setup and deployable persistence

Recruiter demos should not need cloud infrastructure, while a web deployment may already use MongoDB. A common async store contract supports both. SQLite uses WAL and short-lived connections for local operation. Configured MongoDB is attempted with short timeouts and falls back to SQLite only during initialization, avoiding silent split-brain behavior after writes begin.

### 6. Preventing observability from becoming a secret sink

Tool arguments and model output are precisely where secrets can appear. The system performs nested key-aware redaction, string/URL scrubbing, depth/item/string/total-size bounds, bounded previews, and output hashing. Sanitization occurs before persistence and again before export. API exports never accept a caller-controlled server path.

### 7. Adding navigation without breaking live chat

The existing app has long-lived session hooks that own SSE connections. Unmounting chat during experiment navigation would stop background updates. Hash routes avoid server rewrite requirements, and `AppLayout` hides but keeps chat components mounted while the Experiments area renders.

## Important Design Decisions

| Decision | Why | Tradeoff |
|---|---|---|
| Observe Session and ToolRouter seams | Covers real web/CLI execution with limited coupling. | Depends on stable event names and router usage. |
| Persist a validated aggregate | Simple exports, schema validation, and store portability. | Saves rewrite the full document rather than append-only events. |
| Make tracking best effort | A monitoring failure should not abort expensive ML work. | The registry may be incomplete; logs and missing provenance must make this visible. |
| Keep `None` distinct from zero | Prevents false claims about cost, tokens, GPU count, or metrics. | UI/renderers need explicit unknown handling. |
| Use deterministic reproducibility rules | Explainable, testable, stable, and no extra LLM cost. | Rules must evolve deliberately as new workloads are supported. |
| Require metric directionality | Avoids semantically wrong “improved” labels. | Some valid comparisons remain deliberately unclassified. |
| Prefer SQLite locally, Mongo optionally | Immediate demo plus a shared deployment option. | SQLite is not the multi-instance recommendation. |
| Fall back only at initialization | Avoids splitting later writes between databases. | A selected Mongo outage surfaces as an error. |
| Generate exports in memory | Removes path traversal and server-file concerns. | Very large records require payload bounds. |
| Keep trace sharing opt-in | Local experiment tracking does not imply trajectory publication. | Operators must configure trace destinations explicitly if desired. |
| Use REST + SSE | Matches mostly server-to-client event streaming and existing architecture. | Full-duplex WebSocket semantics are not available. |

## Technologies Used

- **Python 3.11+ and asyncio:** agent lifecycle, collectors, recorder, service, and concurrent non-blocking orchestration.
- **Pydantic v2:** strict domain schemas, field bounds, validation, enums, and deterministic serialization.
- **FastAPI:** dependency-based identity, typed query/body validation, async endpoints, and in-memory export responses.
- **SQLite:** zero-setup local persistence with WAL and parameterized filters.
- **MongoDB/PyMongo:** optional owner-scoped shared persistence and indexes.
- **LiteLLM:** existing model gateway and token/latency/cost telemetry source when available.
- **Hugging Face Hub/Jobs/sandboxes:** existing execution ecosystem whose events feed provenance.
- **MCP/FastMCP:** existing external tool discovery/execution through ToolRouter.
- **React 18 and TypeScript:** experiment dashboard, detail, comparison, and downloads.
- **Material UI and Zustand:** visual system and client state management.
- **SSE:** existing live server-to-browser agent event stream.
- **pytest, pytest-asyncio, Ruff, Vitest, ESLint, TypeScript:** backend/frontend verification.

## What to Understand Before an Interview

Be able to explain these points without relying on marketing language:

1. Where upstream `ml-intern` ends and ExperimentPilot begins.
2. Why a top-level agent submission is the experiment boundary.
3. Why Session events and ToolRouter are the right observation seams.
4. How approval waits resume one run instead of creating another.
5. The difference between telemetry, a trace, and reproducibility provenance.
6. How Git commit, dirty state, model/dataset revisions, dependencies, and seeds affect reproducibility.
7. Why unavailable data is represented explicitly and why unknown cost is not `$0`.
8. How metric directionality changes comparison semantics.
9. Why reproducibility is deterministic and what makes a run Complete, Partial, or Insufficient.
10. How SQLite and MongoDB implement the same owner-scoped contract, and where fallback occurs.
11. How authentication and owner IDs constrain API reads.
12. Why the current live transport is SSE rather than WebSockets.
13. What MCP provides and how built-in name collisions are prevented.
14. Where redaction/bounds run and what risks still remain.
15. How the frontend preserves chat SSE connections while navigating experiments.
16. How tests avoid GPUs, paid APIs, remote jobs, and remote MongoDB.

## Truthful Portfolio Bullets

- Extended an open-source autonomous ML agent with lifecycle-native experiment provenance spanning Git, environments, models, datasets, tool calls, Hugging Face Jobs, metrics, usage, artifacts, and explicit missing evidence.
- Designed a local-first experiment platform with validated Pydantic models, SQLite/MongoDB persistence, owner-scoped FastAPI endpoints, direction-aware comparisons, and deterministic JSON/Markdown reproducibility exports.
- Built a React/TypeScript experiment dashboard and hardened the end-to-end tracking path with nested secret redaction, bounded payloads, approval-resume continuity, credential-free demo fixtures, and isolated automated tests.

## Interview Questions and Answer Guidance

### 1. What makes ExperimentPilot an agent extension rather than a separate experiment tracker?

**Answer guidance:** The experiment boundary is created inside the existing submission loop. Session events and ToolRouter execution update the record, so the same real workflow that researches, writes code, requests approval, and launches Hugging Face Jobs supplies provenance. There is no demo-only runner.

### 2. Why is one top-level user submission mapped to one experiment?

**Answer guidance:** It is the clearest transport-independent unit of user intent. Tool calls and LLM iterations are subordinate activity. Approvals may pause that activity but do not change the task identity. A new prompt that supersedes pending work interrupts the old experiment before opening a new one.

### 3. What is provenance, and how is it different from ordinary logging?

**Answer guidance:** Logs describe events for debugging; provenance records evidence required to interpret and reproduce a result. ExperimentPilot structures commit, dirty state, model/dataset revisions, configuration, seeds, dependencies, hardware, tools, jobs, metrics, usage, and artifacts into a validated aggregate with evidence sources and missing reasons.

### 4. Why capture both Git commit and dirty working-tree state?

**Answer guidance:** A commit identifies only tracked committed content. If the tree is dirty, the executed code may include changes not recoverable from that SHA. The classifier therefore treats a dirty tree as partial provenance even when the commit is known.

### 5. How does the system behave when Git is unavailable?

**Answer guidance:** The collector fails gracefully and returns unknown fields plus a bounded error. Run creation continues. Missing commit/repository evidence appears in `missing_provenance`, and a missing foundational commit can make the classification insufficient.

### 6. How does persistence stay portable between local development and deployment?

**Answer guidance:** `ExperimentStore` defines async initialize/close/create/save/get/list/delete operations. SQLite and MongoDB implement the same owner-scoped contract. The service selects SQLite by default, or attempts MongoDB when configured and selects SQLite if Mongo initialization fails.

### 7. Why not switch from MongoDB to SQLite automatically after any runtime error?

**Answer guidance:** After writes begin, transparent switching can split an experiment's history across stores and make reads inconsistent. Fallback is limited to initialization. Later Mongo failures are reported so an operator can resolve them explicitly.

### 8. How does the FastAPI layer prevent one user from reading another user's run?

**Answer guidance:** The existing auth dependency resolves a stable user ID. Every service/store get, list, compare, and export includes that owner ID. IDs are not globally sufficient for access. Missing and wrong-owner records share not-found behavior, and store failures return a generic 503 without infrastructure details.

### 9. Does ExperimentPilot use WebSockets?

**Answer guidance:** No. The implemented agent transport uses REST to submit operations and SSE to stream server events. Experiment APIs are REST. A WebSocket package and proxy capability exist, but there is no active WebSocket route. SSE fits the mostly server-to-client stream; client actions already use HTTP.

### 10. When would WebSockets be preferable to SSE here?

**Answer guidance:** If the product needed one persistent, high-frequency, bidirectional protocol for commands and events, WebSockets could help. The migration would need authentication, reconnect/replay, ordering, backpressure, and REST compatibility—not simply changing the transport library.

### 11. What role does MCP play?

**Answer guidance:** MCP lets the existing ToolRouter discover and call external tools behind a common schema. ExperimentPilot wraps those calls at the router, so MCP and built-in tools receive the same start/finish provenance. MCP-discovered names cannot overwrite existing built-ins, protecting the reserved `experiment_log` tool.

### 12. How are Hugging Face operations represented?

**Answer guidance:** Existing Hugging Face tools execute through ToolRouter. Telemetry events add Job submit/complete state, namespace, image, hardware flavor, wall time, and reliable cost estimates when supplied. Sandbox creation adds an environment scope. Models, datasets, and artifacts can be logged with Hugging Face IDs, revisions, fingerprints, and URIs.

### 13. Why is `experiment_log` needed if tool calls are already recorded?

**Answer guidance:** Generic tool records prove that a call happened but cannot safely infer domain meaning from every arbitrary argument/output. `experiment_log` gives the agent a strict schema for model roles/revisions, dataset fingerprints, parameters, seeds, metric direction, and artifacts when those facts become known.

### 14. How does metric directionality prevent misleading comparisons?

**Answer guidance:** The engine only assigns improved/regressed/unchanged when both runs have a value and agree on `maximize` or `minimize`. Unknown, neutral, conflicting, or missing direction yields `not_comparable`. It may still return the numeric delta without giving it a value judgment.

### 15. How is reproducibility status calculated?

**Answer guidance:** A deterministic classifier evaluates versioned checks. Missing experiment identity, source commit, agent model, or dependency fingerprint is foundational and yields Insufficient. Other required failures yield Partial. Passing all required checks yields Complete. No LLM decides the label.

### 16. What is the difference between experiment provenance and observability telemetry?

**Answer guidance:** Telemetry is event-oriented and useful for runtime health, billing, and debugging. Experiment provenance is result-oriented and curated for comparison/reproduction. The recorder consumes selected telemetry—such as LLM usage and Job transitions—but avoids copying every high-volume stream chunk.

### 17. How is API/model cost handled responsibly?

**Answer guidance:** Cost is saved only when the model gateway or job event can calculate it. The record carries `cost_available` and `cost_source`. When calculation fails, the estimate remains unavailable instead of being presented as zero. Demo costs are marked fixture data.

### 18. How does secret handling work end to end?

**Answer guidance:** Nested mappings/lists are scrubbed using sensitive key detection; strings and URL credentials are also redacted. Tool inputs and previews are bounded, and outputs get digests. The full aggregate is sanitized before persistence and again before exports. Session persistence uses the shared structured scrubber. Inputs and download filenames are bounded; API exports never accept paths.

### 19. What remains risky despite redaction?

**Answer guidance:** No heuristic redactor recognizes every novel secret format, and a secret embedded in an innocently named field may evade key detection. Hosted tools also send necessary data to external providers. Redaction is defense in depth; callers and tools must avoid placing credentials in experiment metadata or output.

### 20. How does frontend/backend integration work?

**Answer guidance:** A typed API utility builds bounded query parameters, normalizes defensive response shapes, and downloads exports. Zustand coordinates list/detail/comparison state. Hash routes map dashboard/detail/compare screens without a server rewrite. Chat components remain mounted while hidden so their SSE subscriptions survive experiment navigation.

### 21. How would you test this without external services?

**Answer guidance:** Use temporary Git repositories/non-repositories for collectors, temporary SQLite files for real storage, fakes for Mongo initialization and hardware commands, in-memory/fake services for lifecycle and API dependencies, and deterministic demo fixtures. Assert fallback/unknown behavior rather than requiring a GPU, paid LLM, remote MongoDB, or external Job.

### 22. How does the recorder handle concurrent events and tool calls?

**Answer guidance:** Recorder mutation is protected by an `asyncio.Lock`. ToolRouter can execute calls concurrently, but each start/finish update serializes aggregate mutation and persistence. Tool call IDs make updates idempotently target the correct record. The current full-document save model is simple; larger scale could motivate optimistic versions or append-only events.

### 23. Why use full-document aggregates instead of event sourcing?

**Answer guidance:** The aggregate makes list/detail/export logic simple and keeps SQLite/Mongo parity. The source event volume is bounded and experiment records are moderate. Event sourcing would improve audit/replay and reduce write contention at scale, but adds projections, migrations, and consistency complexity that the local-first scope does not require.

### 24. How would this design scale beyond a single local process?

**Answer guidance:** Use MongoDB, make writes version-aware to prevent lost updates, add background ingestion/queues for high event volume, introduce schema migrations, paginate large tool/metric collections, and move operational telemetry to a dedicated system. The current in-process singleton and SQLite path are intentionally optimized for one app instance and demos.

### 25. What is the most important next product improvement?

**Answer guidance:** Framework adapters for common trainers/evaluators would reduce reliance on agent-reported `experiment_log` calls. They could capture seeds, dataset fingerprints, checkpoints, and metric direction from authoritative runtime callbacks while preserving the same domain/service interfaces.

## Demo Talking Points

The four fixtures make the design visible without external services:

- **Baseline:** completed DistilBERT run with accuracy and loss.
- **Tuned:** same workload with a different learning rate and improved direction-aware metrics.
- **Smaller model:** different model and shorter runtime under the same protocol.
- **Failed job:** dirty source, missing model revision/seed/metrics, and a recorded error.

A concise interview walkthrough is: dashboard → tuned detail → baseline/tuned comparison → failed detail → manifest/report export. State explicitly that values are fixtures, not benchmark claims.

## Claims to Avoid

- Do not claim authorship of the underlying Hugging Face agent framework.
- Do not say the app uses WebSockets; it uses REST + SSE.
- Do not claim every run is fully reproducible; the system grades and explains missing evidence.
- Do not call unavailable cost zero.
- Do not call every positive metric delta an improvement.
- Do not describe MongoDB fallback as runtime replication or failover.
- Do not present demo metrics as real evaluation results.
- Do not imply secret redaction removes the need for careful input handling.
