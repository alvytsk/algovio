"""The full execution path, end to end.

These tests drive the real chain: HTTP submit → outbox → relay payload →
worker → `LocalSandboxBackend` → spool → `RunnerService` → executor → result →
database. The only stand-ins are the broker (a list) and object storage (a
dict); the sandbox itself is real.

That is deliberate. The single most important property of this design is that
user code runs in *neither* the API process nor the worker process, and the
only honest way to check the plumbing that enforces it is to run it.
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import FakeBroker, InMemoryBundleStore

from algovio_contracts import (
    EXECUTION_CONTRACT_VERSION,
    ExecutionStatus,
    InvalidStatusTransitionError,
    Verdict,
)
from app.config import Settings
from app.infrastructure.database.session import get_sessionmaker
from app.infrastructure.redis.events import InMemoryEventBus
from app.modules.executions.models import Execution
from app.modules.executions.service import ExecutionService
from app.modules.problems.models import Problem
from app.modules.submissions.models import Submission
from dispatcher.relay import OutboxRelay
from dispatcher.worker import ExecutionWorker
from local_runner.backend import LocalSandboxBackend

WRONG_ANSWER = """
def two_sum(nums, target):
    return [0, 1]
"""

INFINITE_LOOP = """
def two_sum(nums, target):
    while True:
        pass
"""


async def _submit(client: AsyncClient, source_code: str, *, endpoint: str = "submit") -> Any:
    response = await client.post(
        f"/api/v1/problems/two-sum/{endpoint}", json={"sourceCode": source_code}
    )
    assert response.status_code == 202
    return response.json()


async def _relay_payload(broker: FakeBroker, settings: Settings) -> dict[str, Any]:
    """Publish the outbox and return the job exactly as the broker saw it."""
    published = await OutboxRelay(broker, InMemoryEventBus(), settings).poll_once()
    assert published == 1
    return broker.published[0]


def _worker(sandbox: LocalSandboxBackend, bundles: InMemoryBundleStore) -> ExecutionWorker:
    return ExecutionWorker(sandbox, bundles, InMemoryEventBus())


async def _stored() -> tuple[Execution, Submission]:
    async with get_sessionmaker()() as session:
        execution = (await session.scalars(select(Execution))).unique().one()
        submission = (await session.scalars(select(Submission))).unique().one()
    return execution, submission


async def test_a_correct_solution_is_accepted_end_to_end(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
    reference_solution: str,
) -> None:
    created = await _submit(client, reference_solution)
    payload = await _relay_payload(broker, settings)

    result = await _worker(sandbox, bundle_store).run(payload)

    assert result is not None
    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == result.tests_total > 0

    execution, submission = await _stored()
    assert execution.status is ExecutionStatus.COMPLETED
    assert execution.verdict is Verdict.ACCEPTED
    assert execution.tests_passed == execution.tests_total
    assert execution.completed_at is not None
    assert submission.status is ExecutionStatus.COMPLETED
    assert submission.verdict is Verdict.ACCEPTED

    detail = (await client.get(f"/api/v1/submissions/{created['submissionId']}")).json()
    assert detail["status"] == "completed"
    assert detail["verdict"] == "accepted"


async def test_hidden_test_inputs_never_reach_the_api_response(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
) -> None:
    """A failed *submit* may say which case failed, never what was in it."""
    created = await _submit(client, WRONG_ANSWER)
    payload = await _relay_payload(broker, settings)
    assert payload["testBundleRef"].endswith("tests.hidden.json")

    await _worker(sandbox, bundle_store).run(payload)

    detail = (await client.get(f"/api/v1/submissions/{created['submissionId']}")).json()
    assert detail["verdict"] == "wrong_answer"
    assert detail["cases"], "expected per-case feedback"
    for case in detail["cases"]:
        assert case.get("args") is None
        assert case.get("expected") is None
        assert case.get("actual") is None


async def test_a_wrong_answer_is_a_completed_execution(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
) -> None:
    """The platform did its job; only platform failures are `failed`."""
    await _submit(client, WRONG_ANSWER, endpoint="run")
    payload = await _relay_payload(broker, settings)

    result = await _worker(sandbox, bundle_store).run(payload)

    assert result is not None and result.verdict is Verdict.WRONG_ANSWER
    execution, submission = await _stored()
    assert execution.status is ExecutionStatus.COMPLETED
    assert execution.verdict is Verdict.WRONG_ANSWER
    assert submission.verdict is Verdict.WRONG_ANSWER


async def test_an_infinite_loop_times_out(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
) -> None:
    await _submit(client, INFINITE_LOOP, endpoint="run")
    payload = await _relay_payload(broker, settings)

    result = await _worker(sandbox, bundle_store).run(payload)

    assert result is not None and result.verdict is Verdict.TIME_LIMIT_EXCEEDED
    execution, _ = await _stored()
    assert execution.status is ExecutionStatus.COMPLETED
    assert execution.verdict is Verdict.TIME_LIMIT_EXCEEDED
    # The limit came from the published problem version, not from the client.
    assert payload["limits"]["wallTimeMs"] == 2000


async def test_a_redelivered_job_is_not_executed_twice(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
    reference_solution: str,
) -> None:
    """At-least-once delivery must not become at-least-once *execution*."""
    await _submit(client, reference_solution)
    payload = await _relay_payload(broker, settings)
    worker = _worker(sandbox, bundle_store)

    first = await worker.run(payload)
    execution_before, _ = await _stored()

    second = await worker.run(payload)
    execution_after, _ = await _stored()

    assert first is not None
    assert second is None, "the redelivery must be dropped, not re-executed"
    assert execution_after.updated_at == execution_before.updated_at
    assert execution_after.verdict is Verdict.ACCEPTED


async def test_an_unreadable_test_bundle_becomes_a_sandbox_error(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    empty_bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
    reference_solution: str,
) -> None:
    """Storage being down is the platform's fault, so the execution `failed`."""
    await _submit(client, reference_solution)
    payload = await _relay_payload(broker, settings)

    result = await _worker(sandbox, empty_bundle_store).run(payload)

    assert result is None
    execution, submission = await _stored()
    assert execution.status is ExecutionStatus.FAILED
    assert execution.verdict is Verdict.SANDBOX_ERROR
    assert execution.error_code == "test_bundle_unavailable"
    assert submission.status is ExecutionStatus.FAILED


async def test_an_unexpected_failure_still_leaves_the_execution_terminal(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
    reference_solution: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stranded execution is worse than a failed one.

    Whatever breaks, the row must reach a terminal status: the SSE stream
    closes on one, and a submission that never reaches one leaves the browser
    waiting forever. The error injected here is the one that actually happened
    — an illegal transition raised from a step the worker did not guard.
    """
    await _submit(client, reference_solution)
    payload = await _relay_payload(broker, settings)

    async def explode(*_: Any, **__: Any) -> None:
        raise InvalidStatusTransitionError(ExecutionStatus.QUEUED, ExecutionStatus.RUNNING)

    monkeypatch.setattr(ExecutionService, "mark_running", explode)

    assert await _worker(sandbox, bundle_store).run(payload) is None

    execution, submission = await _stored()
    assert execution.status is ExecutionStatus.FAILED
    assert execution.verdict is Verdict.SANDBOX_ERROR
    assert execution.error_code == "dispatcher_error"
    assert submission.status is ExecutionStatus.FAILED


class _DeadEventBus(InMemoryEventBus):
    """Redis unreachable for the whole execution."""

    async def publish(self, submission_id: Any) -> None:
        raise ConnectionError("redis is unreachable")


async def test_an_unreachable_wake_up_bus_does_not_strand_the_execution(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
    reference_solution: str,
) -> None:
    """Redis is a wake-up, not a record. Losing it costs a poll, not a verdict."""
    await _submit(client, reference_solution)
    payload = await _relay_payload(broker, settings)

    result = await ExecutionWorker(sandbox, bundle_store, _DeadEventBus()).run(payload)

    assert result is not None
    assert result.verdict is Verdict.ACCEPTED
    execution, submission = await _stored()
    assert execution.status is ExecutionStatus.COMPLETED
    assert submission.status is ExecutionStatus.COMPLETED


async def test_a_job_from_an_unknown_contract_version_is_refused(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    bundle_store: InMemoryBundleStore,
    sandbox: LocalSandboxBackend,
    settings: Settings,
    reference_solution: str,
) -> None:
    """A worker must never guess at a payload it does not understand."""
    await _submit(client, reference_solution)
    payload = dict(await _relay_payload(broker, settings))
    assert payload["contractVersion"] == EXECUTION_CONTRACT_VERSION
    payload["contractVersion"] = "execution-contract/v99"

    assert await _worker(sandbox, bundle_store).run(payload) is None

    execution, _ = await _stored()
    assert execution.status is ExecutionStatus.FAILED
    assert execution.error_code == "contract_version_mismatch"


@pytest.mark.parametrize("field", ["command", "image", "entrypointPath", "env"])
async def test_the_job_payload_carries_no_executable_instructions(
    client: AsyncClient,
    seeded_problem: Problem,
    broker: FakeBroker,
    settings: Settings,
    reference_solution: str,
    field: str,
) -> None:
    """The manifest is declarative: nothing in it tells the sandbox what to run.

    The harness and runtime are identifiers the sandbox resolves itself, so a
    compromised dispatcher cannot turn a job into an arbitrary command.
    """
    await _submit(client, reference_solution)
    payload = await _relay_payload(broker, settings)

    assert field not in payload
    assert payload["runtimeId"] == "python-3.13-v1"
    assert payload["harnessVersion"] == "python-function-v1"
