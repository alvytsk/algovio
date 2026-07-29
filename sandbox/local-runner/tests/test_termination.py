"""Termination classification, including the abort rules the vm context
makes unreachable from user code."""

from __future__ import annotations

import signal

import pytest

from algovio_contracts import Language, Verdict
from local_runner.runtimes import (
    NODE_MIN_PROCESSES,
    MemoryPolicy,
    classify_termination,
    lookup_harness,
    node_old_space_mb,
)

V8_OOM = (
    "<--- Last few GCs --->\n"
    "FATAL ERROR: Reached heap limit Allocation failed - "
    "JavaScript heap out of memory\n"
)


def test_wall_timeout_outranks_everything() -> None:
    verdict, code = classify_termination(0, True, "", MemoryPolicy.V8_OLD_SPACE)
    assert verdict is Verdict.TIME_LIMIT_EXCEEDED
    assert code == "wall_timeout"


def test_sigabrt_with_a_v8_diagnostic_is_a_memory_limit() -> None:
    verdict, code = classify_termination(-signal.SIGABRT, False, V8_OOM, MemoryPolicy.V8_OLD_SPACE)
    assert verdict is Verdict.MEMORY_LIMIT_EXCEEDED
    assert code == "v8_oom"


def test_sigabrt_without_a_diagnostic_is_a_runtime_error() -> None:
    verdict, code = classify_termination(
        -signal.SIGABRT, False, "something else entirely", MemoryPolicy.V8_OLD_SPACE
    )
    assert verdict is Verdict.RUNTIME_ERROR
    assert code == "aborted"


def test_sigabrt_under_the_python_policy_is_not_reinterpreted() -> None:
    verdict, _ = classify_termination(-signal.SIGABRT, False, V8_OOM, MemoryPolicy.RLIMIT_AS)
    assert verdict is Verdict.SANDBOX_ERROR


@pytest.mark.parametrize(
    ("returncode", "expected"),
    [
        (-signal.SIGXCPU, Verdict.TIME_LIMIT_EXCEEDED),
        (-signal.SIGXFSZ, Verdict.OUTPUT_LIMIT_EXCEEDED),
        (-signal.SIGKILL, Verdict.MEMORY_LIMIT_EXCEEDED),
    ],
)
def test_signal_mapping_is_unchanged_for_both_policies(returncode: int, expected: Verdict) -> None:
    for policy in MemoryPolicy:
        assert classify_termination(returncode, False, "", policy)[0] is expected


def test_old_space_leaves_room_for_the_node_baseline() -> None:
    assert node_old_space_mb(256 * 1024 * 1024) == 192
    assert node_old_space_mb(192 * 1024 * 1024) == 128


def test_node_reserves_tasks_for_its_own_threads() -> None:
    """`RLIMIT_NPROC` counts threads, and V8's pool exists before user code.

    Two-sum authors `processes: 16`, which aborts Node at start-up. The floor
    is a runtime capability, so content does not have to know about it.
    """
    node = lookup_harness("node-24-v1", "typescript-function-v1", Language.TYPESCRIPT)
    python = lookup_harness("python-3.13-v1", "python-function-v1", Language.PYTHON)

    assert node is not None and node.min_processes == NODE_MIN_PROCESSES
    assert NODE_MIN_PROCESSES > 16
    # CPython needs no floor: the authored ceiling is applied as written.
    assert python is not None and python.min_processes == 1
