# Architecture

Algovio is a **modular monolith** with one asynchronous execution path. The whole platform is
four running processes plus three datastores, and the interesting complexity is all in one place:
getting user code executed somewhere it cannot hurt anyone, and getting the answer back to the
browser.

## Components

| Component | Runs | Responsibility |
| --- | --- | --- |
| `apps/web` | nginx (built bundle) | Problem catalogue, editor, live execution status |
| `services/api` | uvicorn | REST + SSE, the only writer of submissions and the only reader the browser talks to |
| `services/dispatcher` | two child processes | Outbox relay (PostgreSQL → Celery) and execution worker (Celery → sandbox → PostgreSQL) |
| `sandbox/local-runner` | its own container | Executes one submission at a time. No network, no credentials |
| PostgreSQL | container | Source of truth for problems, submissions, executions, outbox |
| Redis | container | Celery broker and SSE wake-up channel |
| Garage | container | S3-compatible storage for test bundles |

## Why a modular monolith

The API and the dispatcher share a schema, a settings object and a domain model. Splitting them
into separate services would mean either duplicating the model or introducing an internal API
between two things that always deploy together — cost without benefit at this size. They are
separate *processes* (a slow execution must never block an HTTP worker) but one *codebase*.

Module boundaries are enforced by convention and by direction of dependency:

```
app/
  main.py                 application factory, lifespan, error handlers
  config.py               one Settings object for API and dispatcher
  api/                    router assembly, dependencies, error translation
  modules/
    health/               readiness (database + redis)
    problems/             catalogue, problem versions
    submissions/          submission creation, SSE stream
    executions/           execution lifecycle, transactional outbox
  infrastructure/
    database/             engine, session, base model
    redis/                event bus (pub/sub with a polling fallback)
    storage/              S3 client and test-bundle cache
```

Each module has `models.py`, `schemas.py`, `repository.py`, `service.py` and `router.py` only
where it needs them. There is no generic repository base class and no service-locator: the
`submissions` module imports the `executions` service directly, because it genuinely depends on
it.

**One rule matters more than the layering:** every execution status change goes through
`ExecutionService`. That is where the state machine is enforced (see
`packages/contracts/algovio_contracts/state.py`), where the submission's mirrored status is kept
in sync, and where SSE wake-ups are published. Nothing else assigns to `execution.status`.

## Data model

```
Problem ──1:N──> ProblemVersion
   │                   │
   │                   └── runtime_id, harness_version, checker, limits,
   │                       test_bundle_ref (hidden), public_test_bundle_ref
   │
   └──1:N──> Submission ──1:N──> Execution ──1:1──> ExecutionOutboxEvent
```

- `Problem` is the catalogue entry; `ProblemVersion` is what actually gets executed. Every
  execution parameter lives on the version, so re-publishing a problem cannot change how old
  submissions were run.
- `Submission` is what the user did. `Execution` is one attempt at running it —
  `(submission_id, attempt_number)` is unique, which is also the idempotency key.
- `Submission.user_id` is nullable and unused. Authentication can arrive without a structural
  migration.
- `ExecutionOutboxEvent` is written in the same transaction as the submission. See
  [ADR-0002](adr/0002-transactional-outbox.md).

Column types are portable on purpose (`sa.Uuid`, `JSON` with a JSONB variant), so the test suite
can run on SQLite while production runs on PostgreSQL. The one PostgreSQL-specific query —
`SELECT … FOR UPDATE SKIP LOCKED` in the outbox relay — is guarded by a dialect check.

## Contracts

`packages/contracts` holds the shared vocabulary in two languages:

- **Python** (`algovio_contracts`) — Pydantic models used by the API, dispatcher and sandbox.
- **TypeScript** (`src/`) — Zod schemas used by the frontend, which *parses* every response
  rather than casting it.

They are kept in sync by hand and by tests. There is deliberately no code-generation pipeline
yet: with one client and one server, a generator would be more machinery than the problem
justifies. When the admin app arrives, generating the frontend client from the OpenAPI schema is
the first thing to reconsider.

The dispatcher ↔ sandbox contract is versioned separately (`execution-contract/v1`) because it
crosses a trust boundary and will outlive the current sandbox implementation. A worker that
receives a job with an unknown contract version refuses it instead of guessing.

## Frontend

React 19 with TanStack Router (code-based, four routes), TanStack Query for server state and
Zustand for the editor draft. Monaco is bundled locally and lazily — never from a CDN.

The one piece of genuinely tricky logic, turning a stream of server events into what the screen
shows, is a pure reducer (`features/submissions/execution-state.ts`) so it can be tested without
a browser: out-of-order events, heartbeats, events from a previous submission, and a stream that
dies mid-execution are all decided in one place.

## What is deliberately absent

- No Kubernetes, no Kafka, no service mesh.
- No generic repository/unit-of-work abstraction over SQLAlchemy.
- No plugin system for languages: there is one language, and adding the second is the moment to
  design the abstraction.
- No WebSocket. Execution status is one-directional server → client, which is exactly what SSE
  does ([ADR-0003](adr/0003-sse-for-execution-status.md)).
