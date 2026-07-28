"""Creating a run/submit and reading it back."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy import select

from algovio_contracts import ExecutionMode, ExecutionStatus
from app.infrastructure.database.session import get_sessionmaker
from app.modules.executions.models import Execution, ExecutionOutboxEvent
from app.modules.problems.models import Problem
from app.modules.submissions.models import Submission

SOLUTION = "class Solution:\n    def two_sum(self, nums, target):\n        return [0, 1]\n"


async def test_run_returns_202_and_an_accepted_body(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    response = await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending"
    assert body["submissionId"]
    assert body["executionId"]


async def test_submit_records_the_hidden_bundle_reference(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """`run` uses public tests, `submit` uses hidden ones.

    The client never says which — the mode is part of the URL and the backend
    resolves the bundle from the published problem version.
    """
    run = await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    submit = await client.post("/api/v1/problems/two-sum/submit", json={"sourceCode": SOLUTION})

    async with get_sessionmaker()() as session:
        events = (
            await session.scalars(
                select(ExecutionOutboxEvent).order_by(ExecutionOutboxEvent.created_at)
            )
        ).all()

    assert len(events) == 2
    run_payload = next(e.payload for e in events if e.payload["mode"] == "run")
    submit_payload = next(e.payload for e in events if e.payload["mode"] == "submit")

    assert run_payload["testBundleRef"] == "problems/two-sum/v2/tests.public.json"
    assert submit_payload["testBundleRef"] == "problems/two-sum/v2/tests.hidden.json"
    assert run.json()["submissionId"] != submit.json()["submissionId"]


async def test_the_manifest_is_derived_entirely_from_the_problem_version(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """A client cannot choose its own limits, runtime, harness or bundle."""
    await client.post("/api/v1/problems/two-sum/submit", json={"sourceCode": SOLUTION})

    async with get_sessionmaker()() as session:
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()

    payload = event.payload
    assert payload["limits"] == {
        "cpuTimeMs": 1000,
        "wallTimeMs": 2000,
        "memoryBytes": 134217728,
        "outputBytes": 65536,
        "processes": 16,
    }
    assert payload["runtimeId"] == "python-3.13-v1"
    assert payload["harnessVersion"] == "python-function-v1"
    assert payload["testBundleRef"] == "problems/two-sum/v2/tests.hidden.json"
    assert payload["contractVersion"] == "execution-contract/v2"
    # The entrypoint travels on the manifest, not in the bundle: that is what
    # lets one bundle serve every language of a version.
    assert payload["entrypoint"] == {
        "class": "Solution",
        "method": "two_sum",
        "params": ["nums", "target"],
    }
    # Nothing resembling a command, an image or an environment is present.
    assert not {"command", "image", "env", "entrypointPath"} & payload.keys()


async def test_client_supplied_execution_parameters_are_rejected(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """Unknown fields are refused, not quietly dropped.

    Silently ignoring `limits` would leave a caller believing they had set one.
    Rejecting the request makes the boundary unambiguous.
    """
    for forbidden in (
        {"limits": {"wallTimeMs": 999_999}},
        {"testBundleRef": "problems/two-sum/v2/tests.public.json"},
        {"runtimeId": "python-3.13-latest"},
        {"command": "sh -c 'cat /etc/passwd'"},
        {"env": {"AWS_SECRET_ACCESS_KEY": "x"}},
    ):
        response = await client.post(
            "/api/v1/problems/two-sum/submit", json={"sourceCode": SOLUTION, **forbidden}
        )
        assert response.status_code == 422, forbidden

    async with get_sessionmaker()() as session:
        assert (await session.scalars(select(ExecutionOutboxEvent))).all() == []


async def test_submission_execution_and_outbox_event_are_written_together(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """The transactional outbox: all three rows, or none.

    This is what makes "202 Accepted" honest — the intent to run is committed
    with the submission, so it cannot be lost between the response and the
    queue.
    """
    response = await client.post("/api/v1/problems/two-sum/submit", json={"sourceCode": SOLUTION})
    body = response.json()

    async with get_sessionmaker()() as session:
        submission = (await session.scalars(select(Submission))).unique().one()
        execution = (await session.scalars(select(Execution))).unique().one()
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()

    assert str(submission.id) == body["submissionId"]
    assert submission.mode is ExecutionMode.SUBMIT
    assert submission.status is ExecutionStatus.PENDING
    assert submission.user_id is None  # until authentication exists

    assert execution.submission_id == submission.id
    assert execution.attempt_number == 1
    assert execution.status is ExecutionStatus.PENDING
    assert execution.runtime_id == "python-3.13-v1"

    assert event.execution_id == execution.id
    assert event.event_type == "execution.requested"
    assert event.published_at is None
    assert event.attempts == 0


async def test_empty_source_code_is_rejected(client: AsyncClient, seeded_problem: Problem) -> None:
    response = await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": ""})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_oversized_source_code_is_rejected(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    response = await client.post(
        "/api/v1/problems/two-sum/run", json={"sourceCode": "#" * (64 * 1024 + 1)}
    )

    assert response.status_code == 422


async def test_running_an_unknown_problem_is_a_404(client: AsyncClient) -> None:
    response = await client.post("/api/v1/problems/nope/run", json={"sourceCode": SOLUTION})

    assert response.status_code == 404


async def test_get_submission_returns_its_current_state(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    created = (
        await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})
    ).json()

    response = await client.get(f"/api/v1/submissions/{created['submissionId']}")

    assert response.status_code == 200
    detail = response.json()
    assert detail["id"] == created["submissionId"]
    assert detail["executionId"] == created["executionId"]
    assert detail["status"] == "pending"
    assert detail["verdict"] is None
    assert detail["sourceCode"] == SOLUTION
    assert detail["problemSlug"] == "two-sum"
    assert detail["cases"] == []


async def test_get_unknown_submission_is_a_404(client: AsyncClient) -> None:
    response = await client.get("/api/v1/submissions/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 404


async def test_submission_history_is_newest_first(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    for _ in range(3):
        await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": SOLUTION})

    response = await client.get("/api/v1/problems/two-sum/submissions")

    assert response.status_code == 200
    history = response.json()
    assert len(history) == 3
    timestamps = [row["createdAt"] for row in history]
    assert timestamps == sorted(timestamps, reverse=True)
    assert all(row["problemSlug"] == "two-sum" for row in history)


async def test_submitting_typescript_uses_the_typescript_runtime(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    response = await client.post(
        "/api/v1/problems/two-sum/submit",
        json={
            "sourceCode": "class Solution { twoSum() { return []; } }",
            "language": "typescript",
        },
    )

    assert response.status_code == 202

    async with get_sessionmaker()() as session:
        event = (await session.scalars(select(ExecutionOutboxEvent))).one()
        execution = (await session.scalars(select(Execution))).one()

    assert event.payload["runtimeId"] == "node-24-v1"
    assert event.payload["harnessVersion"] == "typescript-function-v1"
    assert event.payload["entrypoint"]["method"] == "twoSum"
    # The TypeScript solution overrides the 128MiB baseline; V8 cannot start
    # below the Node floor.
    assert event.payload["limits"]["memoryBytes"] == 268_435_456
    assert execution.runtime_id == "node-24-v1"


async def test_submitting_an_undeclared_language_is_rejected(
    client: AsyncClient, seeded_python_only_problem: Problem
) -> None:
    response = await client.post(
        "/api/v1/problems/python-only/submit",
        json={"sourceCode": "x", "language": "typescript"},
    )

    assert response.status_code == 422
