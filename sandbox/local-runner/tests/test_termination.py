"""Termination classification, including the abort rules the vm context
makes unreachable from user code."""

from __future__ import annotations

import signal

import pytest

from algovio_contracts import Verdict
from local_runner.runtimes import MemoryPolicy, classify_termination, node_old_space_mb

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
