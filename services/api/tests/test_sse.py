"""The submission event stream.

These run without Redis, so the stream is exercised on its fallback path:
polling PostgreSQL (SQLite here). That is deliberate — it is the path that must
still be correct when a notification is dropped.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from httpx import AsyncClient

from algovio_contracts import ExecutionResult, SseEvent, SseEventType, Verdict
from app.config import Settings
from app.infrastructure.database.session import get_sessionmaker
from app.infrastructure.redis.events import InMemoryEventBus
from app.modules.executions.models import Execution
from app.modules.executions.repository import ExecutionRepository
from app.modules.executions.service import ExecutionService
from app.modules.problems.models import Problem
from app.modules.submissions.events import format_sse, submission_event_stream

SOLUTION = "class Solution:\n    def two_sum(self, nums, target):\n        return [0, 1]\n"


def _parse(frame: str) -> tuple[str, dict[str, Any]] | None:
    """Parse one `event:`/`data:` frame."""
    lines = [line for line in frame.strip().splitlines() if line]
    event_name = next((line[7:] for line in lines if line.startswith("event: ")), None)
    payload = next((line[6:] for line in lines if line.startswith("data: ")), None)
    if event_name is None or payload is None:
        return None
    return event_name, json.loads(payload)


async def _drain(stream: AsyncGenerator[str], limit: int = 40) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    async for frame in stream:
        parsed = _parse(frame)
        if parsed is not None:
            events.append(parsed)
        if len(events) >= limit:
            break
    return events


def test_format_sse_produces_a_valid_frame() -> None:
    event = SseEvent(
        type=SseEventType.EXECUTION_RUNNING,
        emitted_at=datetime.now(UTC),
        submission_id=uuid.uuid4(),
    )

    frame = format_sse(event)

    assert frame.startswith("event: execution.running\n")
    assert frame.endswith("\n\n")
    assert "data: " in frame


async def test_stream_emits_a_snapshot_then_closes_on_a_terminal_status(
    client: AsyncClient, seeded_problem: Problem, settings: Settings
) -> None:
    """An already-finished submission gets one event and a closed stream.

    A client that connects late must not wait for an event that already
    happened.
    """
    created = (
        await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    ).json()
    submission_id = uuid.UUID(created["submissionId"])
    await _complete(uuid.UUID(created["executionId"]), Verdict.WRONG_ANSWER)

    events = await _drain(submission_event_stream(submission_id, InMemoryEventBus(), settings))

    assert len(events) == 1
    name, payload = events[0]
    assert name == "execution.completed"
    assert payload["verdict"] == "wrong_answer"
    assert payload["submission"]["sourceCode"] == SOLUTION


async def test_stream_follows_an_execution_to_its_terminal_event(
    client: AsyncClient, seeded_problem: Problem, settings: Settings
) -> None:
    """The whole vertical flow as the frontend sees it."""
    created = (
        await client.post("/api/v1/problems/two-sum/submit", json={"sourceCode": SOLUTION})
    ).json()
    submission_id = uuid.UUID(created["submissionId"])
    execution_id = uuid.UUID(created["executionId"])

    async def advance() -> None:
        await asyncio.sleep(0.05)
        await _advance_to_running(execution_id)
        await asyncio.sleep(0.05)
        await _complete(execution_id, Verdict.ACCEPTED, already_running=True)

    worker = asyncio.create_task(advance())
    events = await asyncio.wait_for(
        _drain(submission_event_stream(submission_id, InMemoryEventBus(), settings)),
        timeout=10,
    )
    await worker

    names = [name for name, _ in events]
    assert names[0] == "submission.created"
    assert "execution.running" in names
    assert names[-1] == "execution.completed"

    terminal = events[-1][1]
    assert terminal["verdict"] == "accepted"
    assert terminal["status"] == "completed"
    submission = terminal["submission"]
    assert submission["testsPassed"] == 3
    assert submission["testsTotal"] == 3


async def test_stream_sends_heartbeats_while_nothing_happens(
    client: AsyncClient, seeded_problem: Problem, settings: Settings
) -> None:
    """An idle connection must not look dead to a proxy."""
    created = (
        await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    ).json()
    submission_id = uuid.UUID(created["submissionId"])

    stream = submission_event_stream(submission_id, InMemoryEventBus(), settings)
    events: list[str] = []
    async for frame in stream:
        parsed = _parse(frame)
        if parsed is not None:
            events.append(parsed[0])
        if events.count("heartbeat") >= 2:
            break
    await stream.aclose()

    assert events[0] == "submission.created"
    assert events.count("heartbeat") >= 2


async def test_unknown_submission_closes_the_stream_immediately(
    settings: Settings, database: None
) -> None:
    events = await _drain(
        submission_event_stream(uuid.uuid4(), InMemoryEventBus(), settings), limit=5
    )

    assert [name for name, _ in events] == ["execution.failed"]


async def test_http_endpoint_serves_the_event_stream(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    created = (
        await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    ).json()
    await _complete(uuid.UUID(created["executionId"]), Verdict.ACCEPTED)

    async with client.stream(
        "GET", f"/api/v1/submissions/{created['submissionId']}/events"
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"].startswith("no-cache")
        body = "".join([chunk async for chunk in response.aiter_text()])

    assert "retry: 3000" in body
    assert "event: execution.completed" in body


# --------------------------------------------------------------------------


async def _advance_to_running(execution_id: uuid.UUID) -> None:
    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        execution = await session.get(Execution, execution_id)
        assert execution is not None
        await service.mark_queued(execution)
        leased = await service.try_lease(execution_id, 1)
        assert leased is not None
        await service.mark_preparing(leased)
        await service.mark_running(leased)
        await session.commit()


async def _complete(
    execution_id: uuid.UUID, verdict: Verdict, *, already_running: bool = False
) -> None:
    if not already_running:
        await _advance_to_running(execution_id)
    async with get_sessionmaker()() as session:
        service = ExecutionService(session, ExecutionRepository(session), InMemoryEventBus())
        execution = await session.get(Execution, execution_id)
        assert execution is not None
        await service.complete(
            execution,
            ExecutionResult(
                execution_id=execution_id,
                attempt_number=1,
                verdict=verdict,
                tests_total=3,
                tests_passed=3 if verdict is Verdict.ACCEPTED else 1,
                wall_time_ms=12,
            ),
        )
        await session.commit()
