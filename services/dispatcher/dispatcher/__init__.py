"""Algovio dispatcher.

A second entrypoint into the same modular monolith as `services/api`: it
reuses the API's models, settings and session factory rather than keeping a
second copy of the schema. What it adds is the machinery that moves an
execution from "committed" to "finished":

- `relay` — the transactional outbox relay;
- `tasks` / `worker` — the Celery worker that drives a sandbox backend;
- `sandbox` — the factory that picks a backend.

It never executes user code itself.
"""

from dispatcher.relay import CeleryJobPublisher, JobPublisher, OutboxRelay
from dispatcher.sandbox import build_sandbox_backend
from dispatcher.worker import ExecutionWorker

__all__ = [
    "CeleryJobPublisher",
    "ExecutionWorker",
    "JobPublisher",
    "OutboxRelay",
    "build_sandbox_backend",
]
