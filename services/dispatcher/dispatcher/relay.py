"""The transactional outbox relay.

Reads unpublished rows from `execution_outbox_events` and publishes them to the
broker. This is the bridge between "committed in PostgreSQL" and "queued for
execution", and it is what makes the API's `202 Accepted` truthful.

Delivery is **at least once**. If publishing succeeds but the transaction that
marks the row published does not commit, the job is published again. That is
safe because leasing an execution is guarded by
`execution_id + attempt_number`: the second delivery finds the row already
leased and stops.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Any, Protocol

from algovio_contracts import ExecutionStatus
from app.config import Settings
from app.infrastructure.database.session import session_scope
from app.infrastructure.redis.events import ExecutionEventBus
from app.modules.executions.repository import ExecutionRepository, OutboxRepository
from app.modules.executions.service import ExecutionService

logger = logging.getLogger(__name__)


class JobPublisher(Protocol):
    """Whatever puts a job on the broker."""

    def publish(self, payload: dict[str, Any]) -> None: ...


class CeleryJobPublisher:
    def __init__(self) -> None:
        from dispatcher.celery_app import EXECUTE_TASK, EXECUTION_QUEUE, celery_app

        self._celery = celery_app
        self._task = EXECUTE_TASK
        self._queue = EXECUTION_QUEUE

    def publish(self, payload: dict[str, Any]) -> None:
        self._celery.send_task(self._task, args=[payload], queue=self._queue)


class OutboxRelay:
    def __init__(
        self,
        publisher: JobPublisher,
        event_bus: ExecutionEventBus,
        settings: Settings,
    ) -> None:
        self._publisher = publisher
        self._events = event_bus
        self._settings = settings
        self._stopping = asyncio.Event()

    def request_stop(self) -> None:
        self._stopping.set()

    async def run_forever(self) -> None:
        interval = self._settings.outbox_poll_interval_ms / 1000
        logger.info(
            "outbox relay started (poll every %dms)", self._settings.outbox_poll_interval_ms
        )
        while not self._stopping.is_set():
            try:
                published = await self.poll_once()
            except Exception:  # the relay must never die
                logger.exception("outbox poll failed; retrying")
                published = 0
            if published == 0:
                await asyncio.sleep(interval)
        logger.info("outbox relay stopped")

    async def poll_once(self) -> int:
        """Publish one batch. Returns how many events were published."""
        published = 0
        async with session_scope() as session:
            outbox = OutboxRepository(session)
            executions = ExecutionRepository(session)
            service = ExecutionService(session, executions, self._events)

            events = await outbox.fetch_unpublished(
                limit=self._settings.outbox_batch_size,
                max_attempts=self._settings.outbox_max_attempts,
            )
            for event in events:
                try:
                    self._publisher.publish(event.payload)
                except Exception as exc:  # noqa: BLE001 - a broker hiccup is retryable
                    logger.warning(
                        "could not publish outbox event %s (attempt %d): %s",
                        event.id,
                        event.attempts + 1,
                        exc,
                    )
                    await outbox.mark_failed(event, repr(exc))
                    continue

                await outbox.mark_published(event)
                execution = await executions.get(event.execution_id)
                if execution is not None and execution.status is ExecutionStatus.PENDING:
                    await service.mark_queued(execution)
                published += 1

        if published:
            logger.info("published %d execution job(s)", published)
        return published


async def main() -> None:
    from app.config import get_settings
    from app.main import build_event_bus

    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)-7s [relay] %(message)s",
    )
    relay = OutboxRelay(CeleryJobPublisher(), build_event_bus(settings), settings)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, relay.request_stop)

    await relay.run_forever()
