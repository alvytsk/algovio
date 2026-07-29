"""Integration tests for the TypeScript harness — a real node child process."""

from __future__ import annotations

import shutil
from collections.abc import Callable

import pytest

from algovio_contracts import ExecutionLimits, ExecutionRequest, Verdict
from local_runner.executor import LocalExecutor

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

MakeRequest = Callable[..., ExecutionRequest]

ACCEPTED = """
function twoSum(nums: number[], target: number): number[] {
  const seen = new Map<number, number>();
  for (let i = 0; i < nums.length; i++) {
    const found = seen.get(target - nums[i]);
    if (found !== undefined) return [found, i];
    seen.set(nums[i], i);
  }
  return [];
}
"""

WRONG_ANSWER = "function twoSum(nums: number[], t: number): number[] { return [0, 1]; }"

SYNTAX_ERROR = "function twoSum(nums: number[] { return []; }"

NON_ERASABLE = "enum Direction { Up } function twoSum(): number[] { return []; }"

RUNTIME_ERROR = """
function twoSum(nums: number[], target: number): number[] {
  throw new Error("deliberate failure");
}
"""

ASYNC_SOLUTION = """
async function twoSum(nums: number[], target: number): Promise<number[]> {
  const seen = new Map<number, number>();
  for (let i = 0; i < nums.length; i++) {
    const found = seen.get(target - nums[i]);
    if (found !== undefined) return [found, i];
    seen.set(nums[i], i);
  }
  return [];
}
"""

MISSING_ENTRYPOINT = "function solve(nums: number[], t: number): number[] { return [0, 1]; }"

NON_CALLABLE = "const twoSum = 5;"

EXCESSIVE_STDOUT = """
function twoSum(nums: number[], target: number): number[] {
  for (let i = 0; i < 200000; i++) console.log("x".repeat(512));
  return [0, 1];
}
"""

INFINITE_LOOP = "function twoSum(): number[] { for (;;) {} }"


def test_accepted(ts_executor: LocalExecutor, make_ts_request: MakeRequest) -> None:
    result = ts_executor.execute(make_ts_request(ACCEPTED))

    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == result.tests_total


def test_wrong_answer(ts_executor: LocalExecutor, make_ts_request: MakeRequest) -> None:
    assert ts_executor.execute(make_ts_request(WRONG_ANSWER)).verdict is Verdict.WRONG_ANSWER


def test_syntax_error_is_a_compilation_error(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    assert ts_executor.execute(make_ts_request(SYNTAX_ERROR)).verdict is Verdict.COMPILATION_ERROR


def test_non_erasable_syntax_is_a_compilation_error(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    result = ts_executor.execute(make_ts_request(NON_ERASABLE))

    assert result.verdict is Verdict.COMPILATION_ERROR
    assert "enum" in result.stderr_preview.lower()


def test_runtime_error_reports_the_user_line(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    result = ts_executor.execute(make_ts_request(RUNTIME_ERROR))

    assert result.verdict is Verdict.RUNTIME_ERROR
    message = result.cases[-1].message or ""
    assert "deliberate failure" in message
    assert "solution.ts" in message
    # The harness's own frames must not leak into the user's stack.
    assert "harness" not in message


def test_an_async_solution_is_awaited(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    assert ts_executor.execute(make_ts_request(ASYNC_SOLUTION)).verdict is Verdict.ACCEPTED


def test_a_missing_function_is_reported(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    result = ts_executor.execute(make_ts_request(MISSING_ENTRYPOINT))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "missing_entrypoint"


def test_a_non_callable_name_is_reported(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    result = ts_executor.execute(make_ts_request(NON_CALLABLE))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "missing_entrypoint"


def test_excessive_output_is_capped(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    assert (
        ts_executor.execute(make_ts_request(EXCESSIVE_STDOUT)).verdict
        is Verdict.OUTPUT_LIMIT_EXCEEDED
    )


def test_an_infinite_loop_times_out(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest, ts_limits: ExecutionLimits
) -> None:
    request = make_ts_request(
        INFINITE_LOOP, overrides=ts_limits.model_copy(update={"wall_time_ms": 1000})
    )

    assert ts_executor.execute(request).verdict is Verdict.TIME_LIMIT_EXCEEDED


def test_eval_is_unavailable_in_the_context(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    source = 'function twoSum(): number[] { return eval("[0,1]"); }'

    assert ts_executor.execute(make_ts_request(source)).verdict is Verdict.RUNTIME_ERROR


def test_hidden_cases_do_not_leak_their_inputs(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest, two_sum_hidden_bundle: object
) -> None:
    result = ts_executor.execute(make_ts_request(WRONG_ANSWER, bundle=two_sum_hidden_bundle))

    assert result.verdict is Verdict.WRONG_ANSWER
    assert all(case.args is None and case.expected is None for case in result.cases)
