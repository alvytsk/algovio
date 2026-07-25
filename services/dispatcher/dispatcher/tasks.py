"""Celery tasks.

The worker process owns one event loop and one set of long-lived objects (the
sandbox backend, the bundle cache, the event bus). Building them per task would
throw away the bundle cache and reconnect to Redis on every execution.
"""

from __future__ import annotations

import asyncio
import logging
from functools import lru_cache
from typing import Any

from app.config import get_settings
from app.infrastructure.storage.s3 import ObjectStorage, TestBundleStore
from dispatcher.celery_app import EXECUTE_TASK, celery_app
from dispatcher.sandbox import build_sandbox_backend
from dispatcher.worker import ExecutionWorker

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_worker() -> ExecutionWorker:
    from app.main import build_event_bus

    settings = get_settings()
    return ExecutionWorker(
        backend=build_sandbox_backend(settings),
        bundles=TestBundleStore(ObjectStorage(settings)),
        event_bus=build_event_bus(settings),
    )


@lru_cache(maxsize=1)
def get_loop() -> asyncio.AbstractEventLoop:
    """One event loop for the lifetime of the worker process.

    Celery tasks are synchronous; `asyncio.run` per task would create and tear
    down a loop — and with it every pooled database connection — for each
    execution.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    return loop


@celery_app.task(name=EXECUTE_TASK, bind=True, acks_late=True)
def execute(self: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Execute one submission in a sandbox.

    Returns a small summary for observability. The authoritative result is in
    PostgreSQL, written by the worker before this returns.
    """
    result = get_loop().run_until_complete(get_worker().run(payload))
    if result is None:
        return {"status": "skipped", "reason": "already leased or rejected"}
    return {
        "status": "completed",
        "executionId": str(result.execution_id),
        "verdict": result.verdict.value,
        "testsPassed": result.tests_passed,
        "testsTotal": result.tests_total,
    }
