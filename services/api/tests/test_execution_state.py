"""The execution state machine and the outbox relay's guarantees."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from algovio_contracts import (
    ExecutionResult,
    ExecutionStatus,
    InvalidStatusTransitionError,
    TestCaseResult,
    Verdict,
    is_terminal,
    is_transition_allowed,
)
from app.infrastructure.database.session import get_sessionmaker
from app.infrastructure.redis.events import InMemoryEventBus
from app.modules.executions.models import Execution, ExecutionOutboxEvent
from app.modules.executions.repository import ExecutionRepository, OutboxRepository
from app.modules.executions.service import ExecutionService
from app.modules.problems.models import Problem
from app.modules.submissions.models import Submission

SOLUTION = "def two_sum(nums, target):\n    return [0, 1]\n"


# --------------------------------------------------------------------------
# The transition table itself (pure logic, no database)
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ExecutionStatus.PENDING, ExecutionStatus.QUEUED),
        (ExecutionStatus.QUEUED, ExecutionStatus.LEASED),
        (ExecutionStatus.LEASED, ExecutionStatus.PREPARING),
        (ExecutionStatus.PREPARING, ExecutionStatus.RUNNING),
        (ExecutionStatus.RUNNING, ExecutionStatus.COMPLETED),
        (ExecutionStatus.RUNNING, ExecutionStatus.FAILED),
        (ExecutionStatus.QUEUED, ExecutionStatus.CANCELLED),
    ],
)
def test_legal_transitions(current: ExecutionStatus, target: ExecutionStatus) -> None:
    assert is_transition_allowed(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ExecutionStatus.PENDING, ExecutionStatus.RUNNING),  # cannot skip the queue
        (ExecutionStatus.PENDING, ExecutionStatus.COMPLETED),
        (ExecutionStatus.COMPLETED, ExecutionStatus.RUNNING),  # terminal is terminal
        (ExecutionStatus.FAILED, ExecutionStatus.COMPLETED),
        (ExecutionStatus.CANCELLED, ExecutionStatus.QUEUED),
        (ExecutionStatus.RUNNING, ExecutionStatus.LEASED),  # no going backwards
        (ExecutionStatus.QUEUED, ExecutionStatus.QUEUED),  # not idempotent by accident
    ],
)
def test_illegal_transitions(current: ExecutionStatus, target: ExecutionStatus) -> None:
    assert not is_transition_allowed(current, target)


def test_terminal_statuses() -> None:
    assert is_terminal(ExecutionStatus.COMPLETED)
    assert is_terminal(ExecutionStatus.FAILED)
    assert is_terminal(ExecutionStatus.CANCELLED)
    assert not is_terminal(ExecutionStatus.RUNNING)


# --------------------------------------------------------------------------
# The service enforces the table
# --------------------------------------------------------------------------


async def _create_submission(client: AsyncClient) -> tuple[uuid.UUID, uuid.UUID]:
    body = (await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})).json()
    return uuid.UUID(body["submissionId"]), uuid.UUID(body["executionId"])


async def test_service_refuses_an_illegal_transition(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    _, execution_id = await _create_submission(client)

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        execution = await session.get(Execution, execution_id)
        assert execution is not None

        # pending -> running skips queued and leased.
        with pytest.raises(InvalidStatusTransitionError):
            await service.mark_running(execution)


async def test_queueing_is_refused_once_a_worker_has_leased_the_execution(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """The relay's decision to queue must be guarded by the write, not by a read.

    The relay publishes to the broker inside its own transaction and marks the
    execution queued afterwards. A worker can lease the job — and advance it
    past `queued` — in that window, so a decision made from a value read
    earlier would overwrite the worker's progress and strand the execution.
    """
    _, execution_id = await _create_submission(client)

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        leased = await service.try_lease(execution_id, 1)
        assert leased is not None
        await service.mark_preparing(leased)
        await session.commit()

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        assert await service.try_mark_queued(execution_id) is False
        await session.commit()

    async with get_sessionmaker()() as session:
        execution = await session.get(Execution, execution_id)
        assert execution is not None
        assert execution.status is ExecutionStatus.PREPARING


async def test_queueing_claims_an_execution_that_is_still_pending(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    submission_id, execution_id = await _create_submission(client)
    bus = InMemoryEventBus()

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), bus)
        assert await service.try_mark_queued(execution_id) is True
        await session.commit()

    async with get_sessionmaker()() as session:
        execution = await session.get(Execution, execution_id)
        submission = await session.get(Submission, submission_id)
        assert execution is not None and submission is not None
        assert execution.status is ExecutionStatus.QUEUED
        # The submission mirrors its execution so history renders without a join.
        assert submission.status is ExecutionStatus.QUEUED

    assert bus.published, "queueing must wake the SSE streams"


async def test_a_full_successful_lifecycle(client: AsyncClient, seeded_problem: Problem) -> None:
    submission_id, execution_id = await _create_submission(client)
    bus = InMemoryEventBus()

    async with get_sessionmaker()() as session:
        repository = ExecutionRepository(session)
        service = ExecutionService(session, repository, bus)
        execution = await session.get(Execution, execution_id)
        assert execution is not None

        await service.mark_queued(execution)
        leased = await service.try_lease(execution_id, 1)
        assert leased is not None
        await service.mark_preparing(leased)
        await service.mark_running(leased)
        await service.complete(
            leased,
            ExecutionResult(
                execution_id=execution_id,
                attempt_number=1,
                verdict=Verdict.ACCEPTED,
                tests_total=3,
                tests_passed=3,
                wall_time_ms=42,
                cpu_time_ms=7,
                memory_bytes=10_000_000,
                stdout_preview="",
                cases=(TestCaseResult(case_id="public-1", passed=True),),
            ),
        )
        await session.commit()

    async with get_sessionmaker()() as session:
        execution = await session.get(Execution, execution_id)
        submission = await session.get(Submission, submission_id)
        assert execution is not None and submission is not None
        assert execution.status is ExecutionStatus.COMPLETED
        assert execution.verdict is Verdict.ACCEPTED
        assert execution.tests_passed == 3
        assert execution.completed_at is not None
        # The submission mirrors its latest execution, so the history list does
        # not have to join to render a verdict.
        assert submission.status is ExecutionStatus.COMPLETED
        assert submission.verdict is Verdict.ACCEPTED

    assert bus.published, "every transition must wake the SSE streams"


async def test_a_sandbox_error_becomes_a_failed_execution(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """A platform failure is `failed`, not `completed` with a bad verdict."""
    _, execution_id = await _create_submission(client)

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        execution = await session.get(Execution, execution_id)
        assert execution is not None
        await service.mark_queued(execution)
        leased = await service.try_lease(execution_id, 1)
        assert leased is not None
        await service.mark_preparing(leased)
        await service.mark_running(leased)
        await service.complete(
            leased,
            ExecutionResult(
                execution_id=execution_id,
                attempt_number=1,
                verdict=Verdict.SANDBOX_ERROR,
                error_code="runner_timeout",
            ),
        )
        await session.commit()

    async with get_sessionmaker()() as session:
        execution = await session.get(Execution, execution_id)
        assert execution is not None
        assert execution.status is ExecutionStatus.FAILED
        assert execution.verdict is Verdict.SANDBOX_ERROR
        assert execution.error_code == "runner_timeout"


# --------------------------------------------------------------------------
# Idempotency
# --------------------------------------------------------------------------


async def test_a_redelivered_job_cannot_be_leased_twice(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """`execution_id + attempt_number` is the idempotency key.

    The second lease attempt must return None rather than start a parallel
    execution — this is the guard against a broker redelivering a message.
    """
    _, execution_id = await _create_submission(client)

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        execution = await session.get(Execution, execution_id)
        assert execution is not None
        await service.mark_queued(execution)
        await session.commit()

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        first = await service.try_lease(execution_id, 1)
        await session.commit()
        assert first is not None

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        second = await service.try_lease(execution_id, 1)
        assert second is None


async def test_leasing_a_different_attempt_does_not_match(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    _, execution_id = await _create_submission(client)

    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        assert await service.try_lease(execution_id, attempt_number=2) is None


# --------------------------------------------------------------------------
# Outbox
# --------------------------------------------------------------------------


async def test_outbox_fetch_and_publish_is_idempotent(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """Once published, an event is never handed out again."""
    await _create_submission(client)

    async with get_sessionmaker()() as session:
        outbox = OutboxRepository(session)
        pending = await outbox.fetch_unpublished(limit=10, max_attempts=5)
        assert len(pending) == 1
        await outbox.mark_published(pending[0])
        await session.commit()

    async with get_sessionmaker()() as session:
        outbox = OutboxRepository(session)
        assert await outbox.fetch_unpublished(limit=10, max_attempts=5) == []
        assert await outbox.count_unpublished() == 0


async def test_a_failing_event_is_retried_then_given_up_on(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """Attempts are counted so a poison message cannot spin forever."""
    await _create_submission(client)
    max_attempts = 3

    for expected_attempts in range(1, max_attempts + 1):
        async with get_sessionmaker()() as session:
            outbox = OutboxRepository(session)
            pending = await outbox.fetch_unpublished(limit=10, max_attempts=max_attempts)
            assert len(pending) == 1
            await outbox.mark_failed(pending[0], "broker unreachable")
            await session.commit()
            assert pending[0].attempts == expected_attempts

    async with get_sessionmaker()() as session:
        outbox = OutboxRepository(session)
        assert await outbox.fetch_unpublished(limit=10, max_attempts=max_attempts) == []
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()
        assert event.published_at is None
        assert event.last_error == "broker unreachable"
