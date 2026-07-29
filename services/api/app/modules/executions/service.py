"""Execution lifecycle.

Every status change in the platform goes through this class. The API, the
outbox relay and the worker all call it, so the transition table cannot be
bypassed by writing to `execution.status` from three different places.
"""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import (
    ExecutionResult,
    ExecutionStatus,
    Verdict,
    assert_transition_allowed,
    is_terminal,
)
from app.infrastructure.database.base import utcnow
from app.infrastructure.redis.events import ExecutionEventBus
from app.modules.executions.models import Execution
from app.modules.executions.repository import ExecutionRepository

logger = logging.getLogger(__name__)

_MAX_PREVIEW_CHARS = 20_000


class ExecutionService:
    def __init__(
        self,
        session: AsyncSession,
        repository: ExecutionRepository,
        event_bus: ExecutionEventBus,
    ) -> None:
        self._session = session
        self._repository = repository
        self._events = event_bus

    # -- transitions --------------------------------------------------------

    async def mark_queued(self, execution: Execution) -> None:
        """Called by the outbox relay once the job is on the broker."""
        await self._transition(execution, ExecutionStatus.QUEUED)

    async def try_mark_queued(self, execution_id: UUID) -> bool:
        """Mark an execution queued only while it is still pending.

        The relay's counterpart to :meth:`try_lease`, and for the same reason:
        the job is on the broker before this transaction commits, so a worker
        may already have leased it. Returns whether this call was the one that
        moved the row.
        """
        execution = await self._repository.try_mark_queued(execution_id)
        if execution is None:
            logger.info(
                "execution %s advanced past pending before the relay marked it queued",
                execution_id,
            )
            return False
        # `_transition` normally mirrors this; the guarded UPDATE above took
        # the row lock, so the worker cannot move the submission underneath us.
        execution.submission.status = ExecutionStatus.QUEUED
        await self._notify(execution)
        return True

    async def try_lease(self, execution_id: UUID, attempt_number: int) -> Execution | None:
        """Claim an execution for this worker.

        Returns ``None`` when another worker already holds it — which is the
        expected outcome for a redelivered message, not an error.
        """
        execution = await self._repository.try_lease(execution_id, attempt_number)
        if execution is None:
            logger.info(
                "execution %s attempt %s is already claimed; ignoring redelivery",
                execution_id,
                attempt_number,
            )
            return None
        await self._notify(execution)
        return execution

    async def mark_preparing(self, execution: Execution) -> None:
        await self._transition(execution, ExecutionStatus.PREPARING)

    async def mark_running(self, execution: Execution) -> None:
        await self._transition(execution, ExecutionStatus.RUNNING)

    async def complete(self, execution: Execution, result: ExecutionResult) -> None:
        """Record a sandbox result.

        A failing verdict is still a *completed* execution: the platform did
        its job. Only platform failures move to ``failed``.
        """
        if result.verdict is Verdict.SANDBOX_ERROR:
            await self.fail(execution, result.error_code or "sandbox_error", result=result)
            return

        await self._transition(
            execution,
            ExecutionStatus.COMPLETED,
            verdict=result.verdict,
            completed_at=utcnow(),
            wall_time_ms=result.wall_time_ms,
            cpu_time_ms=result.cpu_time_ms,
            memory_bytes=result.memory_bytes,
            tests_total=result.tests_total,
            tests_passed=result.tests_passed,
            stdout_preview=result.stdout_preview[:_MAX_PREVIEW_CHARS],
            stderr_preview=result.stderr_preview[:_MAX_PREVIEW_CHARS],
            error_code=result.error_code,
            cases=[case.model_dump(by_alias=True, mode="json") for case in result.cases],
        )

    async def fail(
        self,
        execution: Execution,
        error_code: str,
        *,
        result: ExecutionResult | None = None,
    ) -> None:
        """Record a platform failure. The user sees ``sandbox_error``."""
        await self._transition(
            execution,
            ExecutionStatus.FAILED,
            verdict=Verdict.SANDBOX_ERROR,
            completed_at=utcnow(),
            error_code=error_code,
            wall_time_ms=result.wall_time_ms if result else None,
            stderr_preview=(result.stderr_preview[:_MAX_PREVIEW_CHARS] if result else ""),
            tests_total=result.tests_total if result else 0,
        )

    async def cancel(self, execution: Execution) -> None:
        await self._transition(execution, ExecutionStatus.CANCELLED, completed_at=utcnow())

    # -- internals ----------------------------------------------------------

    async def _transition(
        self, execution: Execution, target: ExecutionStatus, **fields: object
    ) -> None:
        assert_transition_allowed(execution.status, target)

        execution.status = target
        for name, value in fields.items():
            if value is not None or name in {"verdict", "error_code"}:
                setattr(execution, name, value)
        execution.updated_at = utcnow()

        if is_terminal(target):
            submission = execution.submission
            submission.status = target
            submission.verdict = execution.verdict
            submission.completed_at = execution.completed_at or utcnow()
        elif target in {ExecutionStatus.RUNNING, ExecutionStatus.QUEUED}:
            execution.submission.status = target

        await self._session.flush()
        await self._notify(execution)

    async def _notify(self, execution: Execution) -> None:
        """Wake any SSE stream watching this submission.

        Best effort by design. The wake-up only saves the stream a poll — it
        already falls back to reading PostgreSQL — so a broker outage must not
        roll back a status change that is otherwise correct and committed.
        Losing a wake-up costs one poll interval; losing the transition strands
        the execution, and the browser waits forever.
        """
        try:
            await self._events.publish(execution.submission_id)
        except Exception:
            logger.warning(
                "could not wake the streams watching submission %s; they will fall back to polling",
                execution.submission_id,
                exc_info=True,
            )
