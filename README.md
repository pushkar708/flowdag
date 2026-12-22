# FlowDAG - Pipeline Workflow Automation

A local-first DAG workflow automation system built with **Python (FastAPI, SQLite, asyncio)** and **React (Vite, TypeScript, Tailwind CSS)**.

Users can define directed acyclic graphs (DAGs) of tasks with explicit dependencies, edit existing pipelines without corrupting history, queue executions that run independent tasks concurrently, configure automatic retries, cancel in-flight runs, and monitor progress live via Server-Sent Events (SSE).

## Quick Start

Prerequisites: Python 3.10+ and Node.js 18+.

Start both backend and frontend with one command:

```bash
python3 start.py
```

(Or `npm start`.)

On first run, `start.py`:
1. Creates `backend/.venv` and installs `backend/requirements.txt`.
2. Installs frontend packages in `frontend/node_modules`.
3. Launches FastAPI on `http://127.0.0.1:8000` and Vite on `http://localhost:5173`.

- UI: `http://localhost:5173`
- API docs (OpenAPI): `http://127.0.0.1:8000/docs`

Press `Ctrl+C` to stop both services cleanly.

Three sample pipelines are seeded on an empty database:
1. **Parallel ETL Pipeline** - diamond fan-out/fan-in graph showing concurrent task execution.
2. **Genomics QC (With Failure)** - demonstrates failure isolation (`Align Reads` fails, downstream tasks are skipped, independent branches finish).
3. **CI Build & Release** - includes a flaky `Build Frontend` task (`max_retries=2`, `fail_first_n=1`) that fails attempt 1, retries automatically, and succeeds on attempt 2.

## Features

- **Pipeline CRUD & DAG validation:** Create, edit, inspect, and delete pipelines with Kahn's algorithm + DFS cycle detection (rejects empty names, blank tasks, duplicates, self-loops, unknown deps, and cycles).
- **Concurrent execution engine:** Event-driven `asyncio` scheduler dispatches unblocked tasks immediately without waiting for unrelated tasks in the same layer.
- **Graceful failure handling:** When a task fails after exhausting retries, transitive downstream dependents are marked `SKIPPED` while independent sibling branches finish cleanly.
- **Automatic retries:** Per-task `max_retries` (0-5) with capped exponential backoff, live attempt tracking (`attempt/max`), and optional `fail_first_n` (0-5) to test transient failure recovery.
- **Execution cancellation:** `POST /api/executions/{id}/cancel` interrupts in-flight tasks and retry backoffs cleanly, marking remaining tasks `CANCELLED` without leaving stuck `RUNNING` state.
- **Live updates:** SSE stream (`/api/events`) updates statuses, durations, retries, and errors in real time without manual refresh.
- **Persistent UI state:** Hash-based routing (`#/pipelines/<id>`, `#/pipelines/<id>/edit`, `#/pipelines/new`) and `localStorage` form drafts preserve view, selected task, and unsaved edits across page reloads.

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/events` | SSE live event stream |
| `GET` | `/api/pipelines` | List pipelines with latest execution status |
| `POST` | `/api/pipelines` | Validate DAG and create pipeline |
| `GET` | `/api/pipelines/{id}` | Pipeline definition, graph layers, and run history |
| `PUT` | `/api/pipelines/{id}` | Update pipeline (preserves past execution snapshots) |
| `DELETE` | `/api/pipelines/{id}` | Cancel active runs and delete pipeline |
| `POST` | `/api/pipelines/{id}/executions` | Queue a new execution (`202 Accepted`) |
| `GET` | `/api/pipelines/{id}/executions` | List execution history for a pipeline |
| `GET` | `/api/executions/{id}` | Execution detail and per-task states |
| `POST` | `/api/executions/{id}/cancel` | Cancel a queued or running execution (`409` if already finished) |

## Testing and Build

Run backend unit, integration, stress, and exploit/hardening tests:

```bash
PYTHONPATH=backend python3 -m pytest backend/tests -v
```

Type-check and build the frontend:

```bash
npm --prefix frontend run build
```

## Architecture

- **Backend (`backend/app/`):**
  - `config.py` - centralized configuration (DB path override, CORS origins, history/SSE limits).
  - `models.py` - Pydantic request/response schemas with strict bounds and blank-string validation.
  - `dag.py` - pure DAG validator and topological layer calculator.
  - `db.py` - SQLite persistence (WAL mode, foreign keys, atomic transactions, additive schema migrations, allowlisted update helper, startup recovery for orphaned runs).
  - `engine.py` - async scheduler with parallel dispatch, interruptible retries, cancellation, and safe failure propagation.
  - `events.py` - async pub/sub broadcaster for SSE with bounded queues and heartbeats.
  - `main.py` - FastAPI endpoints and consistent error responses.
  - `seed.py` - idempotent initial sample pipelines.
- **Frontend (`frontend/src/`):**
  - `api.ts` - typed HTTP client and SSE wrapper.
  - `hooks/usePipelineEvents.ts` - live SSE hook with connection indicator.
  - `hooks/usePipelineDraft.ts` - `localStorage` draft auto-save/restore hook for Create and Edit modes.
  - `utils/route.ts`, `utils/storage.ts`, `utils/format.ts`, `utils/dag.ts` - shared pure helpers.
  - `components/ui/` - reusable `Button`, `StatCard`, `SectionCard`, `AlertBanner`, and `DependencyChips`.
  - `components/` - `PipelineList`, `PipelineForm`, `ExecutionView`, `DagGraph`, and `StatusBadge`.

## Key Tradeoffs

1. **SQLite instead of Postgres/Redis:** Enables true single-command local startup with zero Docker dependency. In production, swap to Postgres plus a durable broker (Celery, Temporal, or Redis Streams).
2. **Simulated async tasks:** Tasks use async sleep with configurable duration, retry count, and failure modes so concurrency, retries, cancellation, and failure isolation are deterministic and safe. Real executors (shell, HTTP, containers) can replace `_execute_single_task()`.
3. **Failure policy:** Downstream dependents of a failed task are marked `SKIPPED` while independent sibling branches run to completion. Overall execution ends as `FAILED` with a summary.
4. **SSE instead of WebSockets:** Live updates are strictly server to client. SSE uses standard HTTP, auto-reconnects in the browser, and is simpler to run and debug than WebSockets.
5. **In-process execution queue with startup recovery:** Simple for local single-process operation. On restart, `recover_orphaned_executions()` marks any interrupted `QUEUED`/`RUNNING` runs as `FAILED` so nothing remains silently stuck.

## Production Next Steps

- Structured per-task log streaming alongside error messages.
- Retrying only failed/skipped tasks from a previous execution.
- Versioned pipeline revisions and audit trail.
- Authentication, authorization, and multi-worker scaling.
