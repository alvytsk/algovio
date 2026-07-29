# Algovio

**Master patterns. Explain solutions. Pass interviews.**

Algovio is a practice platform for algorithmic coding interviews. You open a problem, write a
Python or TypeScript solution, run it against the public examples, submit it against a hidden
test suite, and watch the verdict arrive live. Every submission is executed in an isolated
sandbox — never inside the API and never inside a queue worker.

This repository is **milestone 1**: a technical foundation plus one complete vertical slice
(problem → editor → run → submit → sandboxed execution → live status → history).

> [!WARNING]
> **The local sandbox is a development sandbox, not a production security boundary.**
> It is hardened enough to keep a developer's machine usable while iterating (no network, a
> read-only root filesystem, dropped capabilities, `no-new-privileges`, a tmpfs workspace, and
> CPU/memory/process/output limits) but it is **not** safe for executing untrusted code from the
> public internet. Production execution requires one disposable Firecracker microVM per
> submission. See [docs/security-boundaries.md](docs/security-boundaries.md) and
> [ADR-0005](docs/adr/0005-local-sandbox-and-firecracker-roadmap.md).

---

## Architecture

```mermaid
flowchart LR
    subgraph browser["Browser"]
        web["apps/web<br/>React 19 · Vite · Monaco"]
    end

    subgraph app["Application tier"]
        api["services/api<br/>FastAPI modular monolith"]
        dispatcher["services/dispatcher<br/>outbox relay + worker"]
    end

    subgraph data["Data tier"]
        pg[("PostgreSQL<br/>source of truth")]
        redis[("Redis<br/>queue + wake-ups")]
        garage[("Garage<br/>S3 object storage")]
    end

    subgraph exec["Execution tier"]
        sandbox["sandbox-local<br/>no network · read-only · unprivileged"]
    end

    web -- "REST /api/v1" --> api
    api -- "SSE /submissions/:id/events" --> web
    api -- "submission + execution + outbox event<br/>(one transaction)" --> pg
    dispatcher -- "poll outbox" --> pg
    dispatcher -- "publish job" --> redis
    redis -- "deliver job" --> dispatcher
    dispatcher -- "read test bundle" --> garage
    dispatcher -- "job file on a shared volume" --> sandbox
    sandbox -- "result file" --> dispatcher
    dispatcher -- "write result" --> pg
    api -- "read state" --> pg
    redis -. "wake up the SSE stream" .-> api
```

The sandbox has **no network at all** and holds **no credentials**: the dispatcher fetches the
test bundle from Garage and inlines it into the job. See
[docs/execution-flow.md](docs/execution-flow.md) and
[ADR-0006](docs/adr/0006-sandbox-job-spool-ipc.md).

---

## Requirements

| Tool | Version | Needed for |
| --- | --- | --- |
| Docker + Compose v2 | 24+ | running the whole stack |
| [uv](https://docs.astral.sh/uv/) | 0.11+ | Python workspace, tests, linting |
| Node.js | 20+ | frontend build |
| pnpm | 11+ | frontend workspace |
| GNU Make | any | the commands below |

Docker alone is enough to *run* Algovio. uv, Node and pnpm are needed to run the checks outside
of containers.

---

## Getting started

```bash
make env      # create .env from .env.example
make up       # build and start everything (docker compose up --build -d)
make seed     # load content/problems into PostgreSQL and Garage — idempotent
open http://localhost:3000
```

| Service | URL | Notes |
| --- | --- | --- |
| Web | <http://localhost:3000> | the application |
| API | <http://localhost:8000> | OpenAPI docs at `/docs` |
| Garage S3 | <http://localhost:3900> | S3-compatible API |
| Garage admin API | <http://localhost:3903> | HTTP admin API — Garage has no web UI |
| PostgreSQL | `localhost:5432` | user/password/database: `algovio` |
| Redis | `localhost:6379` | queue and SSE wake-ups |

Database migrations are applied automatically when the `api` container starts. To run them by
hand:

```bash
make migrate                       # alembic upgrade head
make migration m="add something"   # autogenerate a revision
```

Frontend work is faster outside the container — the Vite dev server proxies `/api` to
`localhost:8000`, so no CORS setup is needed:

```bash
make install
pnpm dev
```

---

## Commands

```bash
make up          # build and start the stack
make down        # stop it (volumes are kept)
make logs        # follow all logs
make reset       # stop and delete every volume
make seed        # (re-)seed problems and hidden test bundles
make migrate     # apply migrations
make test        # backend + sandbox (pytest) and frontend (vitest)
make lint        # ruff format --check, ruff check, biome ci
make typecheck   # mypy and tsc
make format      # ruff format, ruff check --fix, biome check --write
make check       # lint + typecheck + test
make validate-content  # run every reference solution in the pinned sandbox runtimes
make smoke       # end-to-end check against a running stack
make hooks       # install the lefthook git hooks
```

Tests run without Docker: the Python suite uses SQLite and an in-memory event bus, and the
sandbox tests spawn real child processes with real resource limits.

```bash
uv run pytest                  # backend, dispatcher and sandbox
pnpm --filter @algovio/web test  # frontend
```

Three sandbox isolation tests (no network, no host filesystem, no writes outside the workspace)
only mean something inside the hardened container and are skipped on the host. The command that
runs them where they count is in
[docs/security-boundaries.md](docs/security-boundaries.md#testing-the-boundary).

---

## Repository layout

```
apps/
  web/                  React 19 + Vite + Tailwind 4 client
  admin/                (placeholder — milestone 2)
services/
  api/                  FastAPI modular monolith: problems, submissions, executions
  dispatcher/           transactional-outbox relay + Celery execution worker
  sandbox-controller/   (placeholder — Firecracker orchestration)
sandbox/
  local-runner/         development sandbox: harness, executor, job spool
  guest-agent/          (placeholder — the in-microVM agent)
  runtime-images/       (placeholder — versioned language runtimes)
  firecracker/          (placeholder — microVM tooling)
packages/
  contracts/            shared execution/SSE/problem contracts (Python + TypeScript)
  problem-schema/       problem.yaml loading and validation
  ui/                   (placeholder — shared UI components)
content/problems/       authored problems (statement, tests, reference solution)
infrastructure/
  docker/               Dockerfiles, nginx and entrypoint scripts
  garage/               Garage configuration and cluster bootstrap
  monitoring/           (placeholder — metrics and tracing)
docs/                   architecture, execution flow, security boundaries, ADRs
```

---

## How an execution works

1. `POST /api/v1/problems/two-sum/submit` writes the `Submission`, the `Execution` **and** an
   outbox event in **one** database transaction, then returns `202 Accepted`.
2. The dispatcher's relay publishes unpublished outbox events to Celery and marks the execution
   `queued`.
3. The execution worker leases the execution with a conditional `UPDATE`. A redelivered message
   finds nothing to lease and is dropped, so at-least-once delivery never becomes at-least-once
   execution.
4. The worker reads the test bundle from Garage and writes a job file to a volume shared with the
   sandbox. The sandbox claims it, runs the harness in a child process under POSIX resource
   limits, and writes a result file back.
5. The worker records the result. Every status change publishes a wake-up on Redis; the SSE
   stream re-reads PostgreSQL and pushes `execution.running`, `execution.completed`, … to the
   browser, then closes.

The client cannot influence *how* code runs: the shell command, image, runtime, harness, test
bundle and resource limits all come from the published problem version. The request body carries
a source string and a language, and nothing else.

---

## Known limitations

- **The local sandbox is not a production security boundary.** All submissions share one runner
  container and one uid, so user code can read the job spool — including other submissions' jobs.
  Per-submission isolation needs one microVM per execution.
- **Firecracker is not implemented.** `SandboxBackend` exists and `LocalSandboxBackend`
  implements it; the Firecracker backend is a roadmap item, deliberately not stubbed out.
- **No authentication.** `Submission.user_id` is nullable and unused. JWT auth can be added
  without a structural migration.
- **The Node memory limit is approximate.** `RLIMIT_AS` cannot be applied to V8, so a TypeScript
  execution is bounded by `--max-old-space-size` with the container cgroup as the hard backstop.
  See [ADR-0007](docs/adr/0007-multi-language-execution.md).
- **One problem.** `two-sum`. Adding problems — or a language to an existing one — is a content
  change, not a code change.
- **Migrations run on API start-up.** Convenient locally, wrong for a real deployment; there it
  becomes an ordered deploy step.
- **Single-node Garage with `replication_factor = 1`.** Development sizing.
- **`make seed` needs Garage to be reachable.** Hidden tests live in object storage, never in the
  frontend bundle and never in an API response.

---

## Roadmap

1. **Execution hardening** — Firecracker microVMs (one disposable VM per submission), cgroups v2,
   seccomp, a guest agent, versioned runtime images.
2. **Accounts and progress** — JWT authentication, per-user history, spaced repetition over
   patterns.
3. **Content and coaching** — more problems and patterns, an admin app for authoring, and
   solution explanations.

---

## Documentation

- [Architecture](docs/architecture.md)
- [Local development](docs/local-development.md)
- [Execution flow](docs/execution-flow.md)
- [Security boundaries](docs/security-boundaries.md)
- [Architecture decision records](docs/adr/)
