"""Server-sent events for a submission.

SSE rather than WebSocket: the traffic is one-directional, short-lived and
plain text. A WebSocket would add a second protocol, its own reconnect logic
and its own proxy problems for no benefit. See ADR-0003.

The stream re-reads PostgreSQL rather than trusting a message bus, and uses
Redis only to be woken early. A dropped notification therefore costs one poll
interval of latency instead of leaving a client stuck on "running" forever.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from uuid import UUID

from algovio_contracts import (
    STATUS_TO_SSE_EVENT,
    ExecutionStatus,
    SseEvent,
    SseEventType,
    SubmissionDetail,
    is_terminal,
)
from app.api.errors import NotFoundError
from app.config import Settings
from app.infrastructure.database.base import utcnow
from app.infrastructure.database.session import session_scope
from app.infrastructure.redis.events import ExecutionEventBus
from app.modules.executions.repository import ExecutionRepository, OutboxRepository
from app.modules.problems.repository import ProblemRepository
from app.modules.submissions.repository import SubmissionRepository
from app.modules.submissions.service import SubmissionService

logger = logging.getLogger(__name__)


def format_sse(event: SseEvent) -> str:
    """Render one event in the `text/event-stream` wire format."""
    payload = event.model_dump_json(by_alias=True, exclude_none=True)
    return f"event: {event.type.value}\ndata: {payload}\n\n"


async def _load_detail(submission_id: UUID) -> SubmissionDetail:
    """Read the current state in its own short transaction.

    A stream can stay open for minutes; holding a connection (and a snapshot)
    for that long would be wrong on both counts.
    """
    async with session_scope() as session:
        service = SubmissionService(
            session,
            SubmissionRepository(session),
            ProblemRepository(session),
            ExecutionRepository(session),
            OutboxRepository(session),
        )
        return await service.get_detail(submission_id)


def _event_for(detail: SubmissionDetail) -> SseEvent:
    event_type = STATUS_TO_SSE_EVENT.get(detail.status, SseEventType.EXECUTION_RUNNING)
    terminal = event_type in (SseEventType.EXECUTION_COMPLETED, SseEventType.EXECUTION_FAILED)
    return SseEvent(
        type=event_type,
        emitted_at=utcnow(),
        submission_id=detail.id,
        execution_id=detail.execution_id,
        status=detail.status,
        verdict=detail.verdict,
        submission=detail if terminal else None,
    )


def _heartbeat() -> SseEvent:
    return SseEvent(type=SseEventType.HEARTBEAT, emitted_at=utcnow())


async def submission_event_stream(
    submission_id: UUID, event_bus: ExecutionEventBus, settings: Settings
) -> AsyncGenerator[str]:
    """Yield SSE frames until the execution reaches a terminal status.

    The connection is closed by returning from this generator, which FastAPI
    turns into a clean end of response — clients see the stream finish rather
    than a dropped socket.
    """
    try:
        detail = await _load_detail(submission_id)
    except NotFoundError:
        # The stream is opened right after a 202; a 404 here means a bad id.
        yield format_sse(
            SseEvent(
                type=SseEventType.EXECUTION_FAILED, emitted_at=utcnow(), submission_id=submission_id
            )
        )
        return

    # Tell the browser how long to wait before reconnecting if the socket drops.
    yield "retry: 3000\n\n"
    yield format_sse(_event_for(detail))
    if is_terminal(detail.status):
        return

    poll_interval = settings.sse_poll_interval_ms / 1000
    deadline = time.monotonic() + settings.sse_max_duration_seconds
    last_heartbeat = time.monotonic()
    last_status: ExecutionStatus = detail.status

    async with event_bus.subscribe(submission_id) as subscription:
        while time.monotonic() < deadline:
            try:
                await subscription.wait(poll_interval)
            except asyncio.CancelledError:  # client went away
                raise

            detail = await _load_detail(submission_id)
            if detail.status != last_status:
                last_status = detail.status
                yield format_sse(_event_for(detail))
                last_heartbeat = time.monotonic()
                if is_terminal(detail.status):
                    return

            if time.monotonic() - last_heartbeat >= settings.sse_heartbeat_seconds:
                last_heartbeat = time.monotonic()
                yield format_sse(_heartbeat())

    logger.info(
        "sse stream for %s timed out after %ss", submission_id, settings.sse_max_duration_seconds
    )
    yield format_sse(
        SseEvent(
            type=SseEventType.EXECUTION_FAILED,
            emitted_at=utcnow(),
            submission_id=submission_id,
            execution_id=detail.execution_id,
            status=detail.status,
        )
    )


def sse_headers() -> dict[str, str]:
    return {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        # Tell nginx and friends not to buffer the stream.
        "X-Accel-Buffering": "no",
    }


__all__ = ["format_sse", "sse_headers", "submission_event_stream"]
