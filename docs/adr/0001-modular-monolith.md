# ADR-0001: A modular monolith, not microservices

- **Status:** Accepted
- **Date:** 2026-07-25

## Context

Algovio needs an HTTP API, an asynchronous execution pipeline and a sandbox. The obvious
microservice decomposition — a problems service, a submissions service, an execution service —
would give each piece its own deployment, its own database and its own release cadence.

At milestone 1 there is one team, one database and one product surface. The parts that would
become services share a schema (`Submission` and `Execution` are joined on every read), share a
settings object, and always deploy together.

## Decision

`services/api` is a **modular monolith**: one FastAPI application, one database, internal modules
with explicit boundaries.

```
app/modules/{health,problems,submissions,executions}
app/infrastructure/{database,redis,storage}
```

Each module owns its models, schemas, repository, service and router. Modules call each other's
*services*, never each other's repositories or tables.

`services/dispatcher` is a **second entrypoint into the same monolith**, not a separate service.
It depends on `algovio-api` as a package and reuses its models, settings and session factory. It
is a different process because a two-second execution must not occupy an HTTP worker — but it is
the same codebase and deploys with the same version.

The sandbox is genuinely separate: it is a different trust domain (see
[ADR-0005](0005-local-sandbox-and-firecracker-roadmap.md)) and communicates only through a
versioned contract.

## Consequences

**Good**

- One migration history, one transaction boundary. The submission, its execution and the outbox
  event are written atomically — impossible across service boundaries without a saga.
- Refactoring is a rename, not a coordinated release across repositories.
- The `SandboxBackend` Protocol is the only abstraction we pay for, and it earns its place
  because a second implementation (Firecracker) is planned.

**Bad**

- The dispatcher inherits the API's dependency tree even though it never serves HTTP.
- Nothing mechanically prevents a module from importing another module's repository. This is
  enforced in review, not by the type system.
- Horizontal scaling is per-process, not per-module. Acceptable: the expensive work already
  happens in a separate container.

## Alternatives considered

**Microservices from day one.** Rejected: it would buy independent deployment we do not need and
cost us the transactional guarantee we do need.

**A single process running both HTTP and the worker.** Rejected: a slow or crashing execution
would take HTTP requests down with it.
