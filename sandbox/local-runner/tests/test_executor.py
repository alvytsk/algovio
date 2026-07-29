"""Integration tests for the local sandbox executor.

These exercise the real thing: a real child process, real rlimits, a real
workspace. They deliberately do **not** claim the sandbox is secure — see
`test_isolation.py` for what can only be verified inside the container.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from algovio_contracts import ExecutionLimits, ExecutionRequest, TestBundle, Verdict
from local_runner.executor import LocalExecutor

MakeRequest = Callable[..., ExecutionRequest]

WRONG_ANSWER = """
def two_sum(nums, target):
    return [0, 1]
"""

SYNTAX_ERROR = """
def two_sum(nums, target)
    return [0, 1]
"""

RUNTIME_ERROR = """
def two_sum(nums, target):
    raise ValueError("deliberate failure")
"""

INFINITE_LOOP = """
def two_sum(nums, target):
    while True:
        pass
"""

EXCESSIVE_STDOUT = """
def two_sum(nums, target):
    for _ in range(200_000):
        print("x" * 512)
    return [0, 1]
"""

MISSING_ENTRYPOINT = """
def twoSum(nums, target):
    return [0, 1]
"""

NON_CALLABLE = """
two_sum = 5
"""

# A working solution whose parameter names match nothing in the manifest: the
# arguments can only have arrived by position.
RENAMED_PARAMETERS = """
def two_sum(a, b):
    seen = {}
    for index, value in enumerate(a):
        if b - value in seen:
            return [seen[b - value], index]
        seen[value] = index
    return []
"""

RETURNS_SAME_INDEX_TWICE = """
def two_sum(nums, target):
    return [0, 0]
"""

MEMORY_HOG = """
def two_sum(nums, target):
    blocks = []
    while True:
        blocks.append(bytearray(8 * 1024 * 1024))
"""


def test_correct_solution_is_accepted(
    executor: LocalExecutor, make_request: MakeRequest, reference_solution: str
) -> None:
    result = executor.execute(make_request(reference_solution))

    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == result.tests_total == 3
    assert all(case.passed for case in result.cases)
    assert result.error_code is None


def test_wrong_answer_reports_the_failing_case(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(WRONG_ANSWER))

    assert result.verdict is Verdict.WRONG_ANSWER
    # Stops at the first failure: case 1 passes, case 2 does not.
    assert result.tests_passed == 1
    failing = result.cases[-1]
    assert not failing.passed
    assert failing.message is not None


def test_syntax_error_is_a_compilation_error(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(SYNTAX_ERROR))

    assert result.verdict is Verdict.COMPILATION_ERROR
    assert result.error_code == "syntax_error"
    assert "SyntaxError" in result.stderr_preview or "SyntaxError" in str(result.cases)


def test_runtime_exception_is_reported_with_a_user_traceback(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(RUNTIME_ERROR))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "exception"
    message = result.cases[-1].message or ""
    assert "deliberate failure" in message
    # The harness's own frames must not leak into the user's traceback.
    assert "harness.py" not in message


def test_infinite_loop_hits_the_wall_clock_limit(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(INFINITE_LOOP))

    assert result.verdict is Verdict.TIME_LIMIT_EXCEEDED
    assert result.error_code in {"wall_timeout", "cpu_timeout"}


def test_excessive_stdout_is_capped(
    executor: LocalExecutor, make_request: MakeRequest, limits: ExecutionLimits
) -> None:
    result = executor.execute(make_request(EXCESSIVE_STDOUT))

    assert result.verdict is Verdict.OUTPUT_LIMIT_EXCEEDED
    assert result.output_truncated
    assert len(result.stdout_preview.encode()) <= limits.output_bytes


def test_a_missing_function_is_a_runtime_error(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(MISSING_ENTRYPOINT))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "missing_entrypoint"


def test_a_non_callable_name_is_a_runtime_error(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(NON_CALLABLE))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "missing_entrypoint"


def test_parameters_bind_by_position_not_by_name(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    """The solver owns their parameter names; only the order is load-bearing."""
    result = executor.execute(make_request(RENAMED_PARAMETERS))

    assert result.verdict is Verdict.ACCEPTED


def test_checker_rejects_a_repeated_index(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    """The two-sum checker must require two *distinct* indices."""
    result = executor.execute(make_request(RETURNS_SAME_INDEX_TWICE))

    assert result.verdict is Verdict.WRONG_ANSWER
    assert "distinct" in (result.cases[-1].message or "")


def test_any_valid_index_pair_is_accepted(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    """Index order must not matter, and a solution need not match `expected`."""
    reversed_indices = """
def two_sum(nums, target):
    for i in range(len(nums)):
        for j in range(len(nums)):
            if i != j and nums[i] + nums[j] == target:
                return [j, i]
    return []
"""
    result = executor.execute(make_request(reversed_indices))

    assert result.verdict is Verdict.ACCEPTED


def test_memory_hog_is_stopped(executor: LocalExecutor, make_request: MakeRequest) -> None:
    tight = ExecutionLimits(
        cpu_time_ms=2000,
        wall_time_ms=5000,
        memory_bytes=128 * 1024 * 1024,
        output_bytes=16 * 1024,
        processes=32,
    )
    result = executor.execute(make_request(MEMORY_HOG, overrides=tight))

    assert result.verdict in {Verdict.MEMORY_LIMIT_EXCEEDED, Verdict.TIME_LIMIT_EXCEEDED}


def test_workspace_is_cleaned_up(
    executor: LocalExecutor,
    make_request: MakeRequest,
    reference_solution: str,
    tmp_path: Path,
) -> None:
    executor.execute(make_request(reference_solution))

    workspace_root = tmp_path / "workspace"
    assert list(workspace_root.iterdir()) == []


def test_hidden_cases_do_not_leak_their_inputs(
    executor: LocalExecutor,
    make_request: MakeRequest,
    reference_solution: str,
    two_sum_hidden_bundle: TestBundle,
) -> None:
    result = executor.execute(make_request(reference_solution, bundle=two_sum_hidden_bundle))

    assert result.verdict is Verdict.ACCEPTED
    assert result.cases, "expected per-case results"
    for case in result.cases:
        assert case.args is None
        assert case.expected is None
        assert case.actual is None


def test_a_result_written_before_a_timeout_does_not_win(
    executor: LocalExecutor, make_request: MakeRequest, limits: ExecutionLimits
) -> None:
    """Process outcome outranks result.json.

    A solution that produces a verdict and then hangs was previously reported
    with its earlier verdict, because the executor read result.json before
    looking at how the child exited.
    """
    source = """
def two_sum(nums, target):
    import time

    time.sleep(30)
    return [0, 1]
"""
    request = make_request(source, overrides=limits.model_copy(update={"wall_time_ms": 500}))

    result = executor.execute(request)

    assert result.verdict is Verdict.TIME_LIMIT_EXCEEDED
