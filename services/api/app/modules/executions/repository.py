"""Data access for executions and the transactional outbox."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import ExecutionStatus
from app.infrastructure.database.base import utcnow
from app.modules.executions.models import Execution, ExecutionOutboxEvent

EXECUTION_REQUESTED = "execution.requested"
"""The only outbox event type today: "this execution wants to run"."""

_LEASABLE_STATUSES = (ExecutionStatus.PENDING, ExecutionStatus.QUEUED)


class ExecutionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, execution_id: UUID) -> Execution | None:
        return await self._session.get(Execution, execution_id)

    async def latest_for_submission(self, submission_id: UUID) -> Execution | None:
        statement = (
            select(Execution)
            .where(Execution.submission_id == submission_id)
            .order_by(Execution.attempt_number.desc())
            .limit(1)
        )
        return (await self._session.scalars(statement)).unique().one_or_none()

    async def latest_for_submissions(self, submission_ids: Sequence[UUID]) -> dict[UUID, Execution]:
        """Latest execution per submission, for rendering a history list.

        One query instead of one per row — the history page is the only place
        that would otherwise N+1.
        """
        if not submission_ids:
            return {}
        statement = (
            select(Execution)
            .where(Execution.submission_id.in_(submission_ids))
            .order_by(Execution.submission_id, Execution.attempt_number.asc())
        )
        latest: dict[UUID, Execution] = {}
        for execution in (await self._session.scalars(statement)).unique().all():
            latest[execution.submission_id] = execution
        return latest

    async def try_mark_queued(self, execution_id: UUID) -> Execution | None:
        """Claim a still-pending execution for ``queued``, or return ``None``.

        Guarded in the ``WHERE`` clause rather than by an earlier read, because
        the relay publishes to the broker *before* it commits: a worker can
        lease the job and advance it past ``queued`` while this transaction is
        still open. A read-then-write would decide from a snapshot taken before
        that lease and overwrite it, leaving an execution that no worker will
        ever touch again. Here PostgreSQL re-checks the status against the row
        the worker actually committed, so the loser of the race writes nothing.
        """
        statement = (
            update(Execution)
            .where(
                Execution.id == execution_id,
                Execution.status == ExecutionStatus.PENDING,
            )
            .values(status=ExecutionStatus.QUEUED, updated_at=utcnow())
        )
        result = cast(CursorResult[Any], await self._session.execute(statement))
        if result.rowcount == 0:
            return None
        execution = await self.get(execution_id)
        if execution is not None:
            await self._session.refresh(execution)
        return execution

    async def try_lease(self, execution_id: UUID, attempt_number: int) -> Execution | None:
        """Claim an execution, or return ``None`` if it is already claimed.

        This is the idempotency guard for redelivered queue messages: the
        conditional UPDATE succeeds for exactly one caller, so the same
        ``execution_id + attempt_number`` can never run twice in parallel.
        """
        statement = (
            update(Execution)
            .where(
                Execution.id == execution_id,
                Execution.attempt_number == attempt_number,
                Execution.status.in_(_LEASABLE_STATUSES),
            )
            .values(status=ExecutionStatus.LEASED, started_at=utcnow(), updated_at=utcnow())
        )
        # `rowcount` is how the lease is decided, and only `CursorResult`
        # exposes it; `AsyncSession.execute` is typed as the wider `Result`.
        result = cast(CursorResult[Any], await self._session.execute(statement))
        if result.rowcount == 0:
            return None
        execution = await self.get(execution_id)
        if execution is not None:
            await self._session.refresh(execution)
        return execution


class OutboxRepository:
    """The relay side of the transactional outbox."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def enqueue(
        self, execution_id: UUID, event_type: str, payload: dict[str, Any]
    ) -> ExecutionOutboxEvent:
        """Add an event to the current transaction.

        Deliberately not ``async``: it only stages an object in the session, so
        it commits with whatever else the caller is doing. That atomicity is
        the entire point of the outbox.
        """
        event = ExecutionOutboxEvent(
            id=uuid4(),
            execution_id=execution_id,
            event_type=event_type,
            payload=payload,
            created_at=utcnow(),
            attempts=0,
        )
        self._session.add(event)
        return event

    async def fetch_unpublished(
        self, limit: int, max_attempts: int
    ) -> Sequence[ExecutionOutboxEvent]:
        """Claim a batch of pending events.

        On PostgreSQL this uses ``FOR UPDATE SKIP LOCKED`` so several relay
        instances can share the table without stepping on each other. SQLite
        (tests only) has no such thing and does not need it.
        """
        statement = (
            select(ExecutionOutboxEvent)
            .where(
                ExecutionOutboxEvent.published_at.is_(None),
                ExecutionOutboxEvent.attempts < max_attempts,
            )
            .order_by(ExecutionOutboxEvent.created_at)
            .limit(limit)
        )
        if self._session.bind is not None and self._session.bind.dialect.name == "postgresql":
            statement = statement.with_for_update(skip_locked=True)
        return (await self._session.scalars(statement)).all()

    async def mark_published(self, event: ExecutionOutboxEvent, at: datetime | None = None) -> None:
        event.published_at = at or utcnow()
        event.attempts += 1
        event.last_error = None

    async def mark_failed(self, event: ExecutionOutboxEvent, error: str) -> None:
        event.attempts += 1
        event.last_error = error[:2000]

    async def count_unpublished(self) -> int:
        statement = select(ExecutionOutboxEvent).where(ExecutionOutboxEvent.published_at.is_(None))
        return len((await self._session.scalars(statement)).all())
