"""Celery application.

Redis is the broker. Celery carries *job delivery*; it is not the source of
truth for anything — that is PostgreSQL. Losing the broker loses latency, not
work: unpublished outbox rows are still there when it comes back.
"""

from __future__ import annotations

from celery import Celery

from app.config import get_settings

EXECUTE_TASK = "algovio.execute"
"""The single task name. Versioned by the execution contract inside the payload."""

EXECUTION_QUEUE = "executions"


def build_celery_app() -> Celery:
    settings = get_settings()
    celery_app = Celery(
        "algovio",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
        include=["dispatcher.tasks"],
    )
    celery_app.conf.update(
        task_default_queue=EXECUTION_QUEUE,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        # Acknowledge only after the task finishes, so a worker that dies mid
        # execution results in redelivery. The lease guard makes that safe.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        # One job at a time per worker process: executions are CPU-bound and
        # the sandbox runs them serially anyway.
        worker_prefetch_multiplier=1,
        worker_max_tasks_per_child=100,
        broker_connection_retry_on_startup=True,
        result_expires=3600,
    )
    return celery_app


celery_app = build_celery_app()
