"""The dispatcher <-> runner spool channel."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from algovio_contracts import ExecutionRequest, ExecutionResult, Verdict
from local_runner.backend import LocalSandboxBackend
from local_runner.config import RunnerConfig
from local_runner.service import RunnerService
from local_runner.spool import ContractMismatchError, SpoolLayout, spool_key

MakeRequest = Callable[..., ExecutionRequest]

TRIVIAL = """
class Solution:
    def two_sum(self, nums, target):
        seen = {}
        for i, v in enumerate(nums):
            if target - v in seen:
                return [seen[target - v], i]
            seen[v] = i
        return []
"""


def _result_for(request: ExecutionRequest, verdict: Verdict = Verdict.ACCEPTED) -> ExecutionResult:
    return ExecutionResult(
        execution_id=request.manifest.execution_id,
        attempt_number=request.manifest.attempt_number,
        verdict=verdict,
    )


def test_submit_and_claim_round_trip(tmp_path: Path, make_request: MakeRequest) -> None:
    spool = SpoolLayout(tmp_path)
    spool.ensure()
    request = make_request(TRIVIAL)

    key = spool.submit(request)
    assert key == spool_key(request.manifest.execution_id, request.manifest.attempt_number)

    claimed = spool.claim_next()
    assert claimed is not None
    claimed_key, claimed_request = claimed
    assert claimed_key == key
    assert claimed_request.manifest.execution_id == request.manifest.execution_id
    assert claimed_request.test_bundle == request.test_bundle

    # The job left the queue, so a second runner finds nothing.
    assert spool.claim_next() is None

    spool.publish_result(key, _result_for(request))
    assert not (spool.claimed / f"{key}.json").exists()

    result = spool.take_result(key)
    assert result is not None
    assert result.verdict is Verdict.ACCEPTED
    # Reading a result consumes it.
    assert spool.take_result(key) is None


def test_redelivery_of_the_same_job_does_not_execute_twice(
    tmp_path: Path, make_request: MakeRequest
) -> None:
    """`execution_id + attempt_number` is the idempotency key.

    A job redelivered after it already produced a result must be discarded
    rather than claimed again.
    """
    spool = SpoolLayout(tmp_path)
    spool.ensure()
    request = make_request(TRIVIAL)

    key = spool.submit(request)
    claimed = spool.claim_next()
    assert claimed is not None
    spool.publish_result(key, _result_for(request))

    # The broker redelivers the identical job.
    spool.submit(request)
    assert spool.claim_next() is None
    assert not (spool.jobs / f"{key}.json").exists()


def test_a_different_attempt_is_a_different_job(tmp_path: Path, make_request: MakeRequest) -> None:
    spool = SpoolLayout(tmp_path)
    spool.ensure()
    first = make_request(TRIVIAL, attempt_number=1)
    second = ExecutionRequest(
        manifest=first.manifest.model_copy(update={"attempt_number": 2}),
        test_bundle=first.test_bundle,
    )

    key_one = spool.submit(first)
    key_two = spool.submit(second)
    assert key_one != key_two

    claimed_keys = set()
    for _ in range(2):
        claimed = spool.claim_next()
        assert claimed is not None
        claimed_keys.add(claimed[0])
    assert claimed_keys == {key_one, key_two}


def test_sweep_removes_abandoned_files(tmp_path: Path, make_request: MakeRequest) -> None:
    spool = SpoolLayout(tmp_path)
    spool.ensure()
    request = make_request(TRIVIAL)
    key = spool.submit(request)
    spool.claim_next()
    spool.publish_result(key, _result_for(request))

    assert spool.sweep(max_age_seconds=-1) == 1
    assert list(spool.results.iterdir()) == []


async def test_backend_and_runner_complete_an_execution(
    tmp_path: Path, make_request: MakeRequest
) -> None:
    """The full local path: backend publishes, runner executes, backend reads."""
    spool_dir = tmp_path / "spool"
    service = RunnerService(
        RunnerConfig(
            spool_dir=spool_dir,
            workspace_root=tmp_path / "workspace",
            python_executable=sys.executable,
            poll_interval_seconds=0.01,
            sweep_after_seconds=600,
            apply_rlimits=False,
        )
    )
    backend = LocalSandboxBackend(spool_dir, poll_interval_seconds=0.01)
    request = make_request(TRIVIAL)

    async def run_runner() -> None:
        # Polling, not an Event: the job arrives as a file, exactly as the
        # real runner loop sees it.
        while not await service.run_once():  # noqa: ASYNC110
            await asyncio.sleep(0.01)

    runner_task = asyncio.create_task(run_runner())
    result = await backend.execute(request)
    await runner_task

    assert result.verdict is Verdict.ACCEPTED
    assert result.execution_id == request.manifest.execution_id
    assert result.tests_passed == result.tests_total == 3


async def test_backend_reports_sandbox_error_when_no_runner_answers(
    tmp_path: Path, make_request: MakeRequest
) -> None:
    """A missing runner must surface as a result, never as a hang or a raise."""
    backend = LocalSandboxBackend(
        tmp_path / "spool", poll_interval_seconds=0.01, overhead_seconds=0.05
    )
    request = make_request(TRIVIAL)

    result = await backend.execute(request)

    assert result.verdict is Verdict.SANDBOX_ERROR
    assert result.error_code == "runner_timeout"


def test_a_v1_job_is_rejected_with_a_version_message(tmp_path: Path) -> None:
    """A version mismatch must read as one, not as a field error.

    `contract_version` is a `Literal`, so validating the manifest first would
    turn "this runner does not speak v1" into an unreadable shape complaint.
    """
    layout = SpoolLayout(tmp_path)
    layout.ensure()
    (layout.jobs / "abc-1.json").write_text(
        json.dumps(
            {
                "manifest": {"contractVersion": "execution-contract/v1", "executionId": "abc"},
                "testBundle": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ContractMismatchError) as caught:
        layout.claim_next()

    assert "execution-contract/v1" in str(caught.value)
    assert caught.value.execution_id == "abc"
