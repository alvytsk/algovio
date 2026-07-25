"""The outbox relay."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import FakeBroker

from algovio_contracts import ExecutionStatus
from app.config import Settings
from app.infrastructure.database.session import get_sessionmaker
from app.infrastructure.redis.events import InMemoryEventBus
from app.modules.executions.models import Execution, ExecutionOutboxEvent
from app.modules.problems.models import Problem
from app.modules.submissions.models import Submission
from dispatcher.relay import OutboxRelay

SOLUTION = "class Solution:\n    def two_sum(self, nums, target):\n        return [0, 1]\n"


def _relay(broker: FakeBroker, settings: Settings) -> OutboxRelay:
    return OutboxRelay(broker, InMemoryEventBus(), settings)


async def test_relay_publishes_a_pending_event_and_marks_the_execution_queued(
    client: AsyncClient, seeded_problem: Problem, broker: FakeBroker, settings: Settings
) -> None:
    created = (
        await client.post("/api/v1/problems/two-sum/submit", json={"sourceCode": SOLUTION})
    ).json()

    published = await _relay(broker, settings).poll_once()

    assert published == 1
    assert len(broker.published) == 1
    payload = broker.published[0]
    assert payload["executionId"] == created["executionId"]
    assert payload["testBundleRef"] == "problems/two-sum/v1/tests.hidden.json"

    async with get_sessionmaker()() as session:
        execution = (await session.scalars(select(Execution))).unique().one()
        submission = (await session.scalars(select(Submission))).unique().one()
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()

    assert execution.status is ExecutionStatus.QUEUED
    assert submission.status is ExecutionStatus.QUEUED
    assert event.published_at is not None
    assert event.attempts == 1


async def test_relay_never_publishes_the_same_event_twice(
    client: AsyncClient, seeded_problem: Problem, broker: FakeBroker, settings: Settings
) -> None:
    """A second poll must find nothing left to do."""
    await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    relay = _relay(broker, settings)

    assert await relay.poll_once() == 1
    assert await relay.poll_once() == 0
    assert await relay.poll_once() == 0
    assert len(broker.published) == 1


async def test_relay_publishes_every_pending_event_in_order(
    client: AsyncClient, seeded_problem: Problem, broker: FakeBroker, settings: Settings
) -> None:
    for _ in range(3):
        await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})

    assert await _relay(broker, settings).poll_once() == 3
    assert len({payload["executionId"] for payload in broker.published}) == 3


async def test_a_broker_failure_leaves_the_event_pending_and_the_execution_untouched(
    client: AsyncClient, seeded_problem: Problem, broker: FakeBroker, settings: Settings
) -> None:
    """A broker outage delays work; it must never lose or corrupt it."""
    await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    broker.fail_with = ConnectionError("redis is down")

    assert await _relay(broker, settings).poll_once() == 0

    async with get_sessionmaker()() as session:
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()
        execution = (await session.scalars(select(Execution))).unique().one()

    assert event.published_at is None
    assert event.attempts == 1
    assert "redis is down" in (event.last_error or "")
    assert execution.status is ExecutionStatus.PENDING

    # Once the broker recovers, the same event goes out.
    broker.fail_with = None
    assert await _relay(broker, settings).poll_once() == 1


async def test_a_poison_event_is_abandoned_after_max_attempts(
    client: AsyncClient, seeded_problem: Problem, broker: FakeBroker, settings: Settings
) -> None:
    """A permanently failing event must not be retried forever."""
    await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    broker.fail_with = ValueError("permanently malformed")
    relay = _relay(broker, settings)

    for _ in range(settings.outbox_max_attempts):
        assert await relay.poll_once() == 0

    async with get_sessionmaker()() as session:
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()
    assert event.attempts == settings.outbox_max_attempts

    # Further polls no longer pick it up.
    assert await relay.poll_once() == 0
    async with get_sessionmaker()() as session:
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()
    assert event.attempts == settings.outbox_max_attempts


async def test_relay_does_nothing_when_the_outbox_is_empty(
    database: None, broker: FakeBroker, settings: Settings
) -> None:
    assert await _relay(broker, settings).poll_once() == 0
    assert broker.published == []
