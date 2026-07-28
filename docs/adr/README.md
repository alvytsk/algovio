# Architecture decision records

Short documents recording a decision that was expensive to make and would be expensive to
reverse: the context, what was decided, what it costs, and what was rejected.

An ADR is immutable once accepted. If a decision changes, add a new ADR that supersedes it.

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-modular-monolith.md) | A modular monolith, not microservices | Accepted |
| [0002](0002-transactional-outbox.md) | A transactional outbox between the API and the queue | Accepted |
| [0003](0003-sse-for-execution-status.md) | Server-sent events for execution status | Accepted |
| [0004](0004-garage-object-storage.md) | Garage for object storage | Accepted |
| [0005](0005-local-sandbox-and-firecracker-roadmap.md) | A development-only local sandbox, with Firecracker as the roadmap | Accepted |
| [0006](0006-sandbox-job-spool-ipc.md) | A file spool as the dispatcher ↔ sandbox channel | Accepted |
| [0007](0007-multi-language-execution.md) | Multi-language execution through a runtime capability registry | Accepted |
