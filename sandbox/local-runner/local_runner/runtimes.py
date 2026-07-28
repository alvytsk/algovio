"""Runtime capabilities: which interpreter runs a harness, and how its memory
limit is actually enforced.

Memory enforcement is a property of the *runtime*, not of the language. V8
reserves a large virtual address space at start-up, so ``RLIMIT_AS`` — which
works correctly for CPython — makes Node hang indefinitely at small budgets and
abort at moderate ones. Attaching the policy to the runtime keeps that fact in
one place instead of spreading language conditionals through the executor.
"""

from __future__ import annotations

import signal
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from algovio_contracts import ExecutionLimits, Language, Verdict

NODE_RSS_FLOOR_MB = 64
"""Headroom reserved for Node itself before user data.

Measured: ~40MiB RSS for a bare process, ~57MiB for a harness-shaped module.
"""

MIN_OLD_SPACE_MB = 32

NODE_MIN_PROCESSES = 64
"""Task floor for a Node process.

`RLIMIT_NPROC` counts *tasks* per uid, and threads are tasks: V8's platform
pool and libuv's thread pool are created before user code runs. Measured in the
sandbox image, a bare `node -e` aborts at 16 and starts from 32; the floor is
64 so the runner's own tasks fit alongside it, still well under the container's
`pids_limit`.

Authored content sets `processes` as a fork-bomb ceiling, not as a budget for
the runtime's own threads — which is why this is a runtime capability rather
than an authoring error.
"""

V8_OOM_PATTERNS = ("JavaScript heap out of memory", "Fatal process out of memory")
"""Diagnostics V8 prints when it aborts for lack of memory.

Matched against a raw stderr tail rather than the user-facing preview: a fatal
diagnostic appears at the very end and must stay detectable after a solution
has produced output of its own.
"""


class MemoryPolicy(StrEnum):
    RLIMIT_AS = "rlimit_as"
    """POSIX address-space cap. Correct for CPython."""

    V8_OLD_SPACE = "v8_old_space"
    """``--max-old-space-size``. RLIMIT_AS must NOT be set for this runtime."""


def node_old_space_mb(memory_bytes: int) -> int:
    """V8 old-space budget for a total memory budget.

    Approximate by construction: old space is not RSS. ``memory_bytes`` stays
    the intended total budget and the container cgroup is the hard backstop;
    an exact boundary is a production/Firecracker responsibility.
    """
    return max(MIN_OLD_SPACE_MB, memory_bytes // (1024 * 1024) - NODE_RSS_FLOOR_MB)


def _python_argv(limits: ExecutionLimits) -> list[str]:
    return ["-I", "-B", "harness.py", "payload.json"]


def _node_argv(limits: ExecutionLimits) -> list[str]:
    return [
        # stripTypeScriptTypes is experimental and prints a warning that would
        # otherwise land in the user's stderr preview.
        "--disable-warning=ExperimentalWarning",
        f"--max-old-space-size={node_old_space_mb(limits.memory_bytes)}",
        "harness.ts",
        "payload.json",
    ]


@dataclass(frozen=True, slots=True)
class HarnessSpec:
    filename: str
    language: Language
    memory_policy: MemoryPolicy
    build_argv: Callable[[ExecutionLimits], list[str]]
    min_processes: int = 1
    """Tasks the runtime needs before user code runs. See NODE_MIN_PROCESSES."""


_SPECS: dict[tuple[str, str], HarnessSpec] = {
    ("python-3.13-v1", "python-function-v1"): HarnessSpec(
        "python_function_v1.py", Language.PYTHON, MemoryPolicy.RLIMIT_AS, _python_argv
    ),
    ("node-24-v1", "typescript-function-v1"): HarnessSpec(
        "typescript_function_v1.ts",
        Language.TYPESCRIPT,
        MemoryPolicy.V8_OLD_SPACE,
        _node_argv,
        min_processes=NODE_MIN_PROCESSES,
    ),
}


def lookup_harness(runtime_id: str, harness_version: str, language: Language) -> HarnessSpec | None:
    """Resolve a manifest's runtime, harness and language to a spec.

    Keyed by ``(runtime, harness)`` rather than harness alone so one harness
    revision cannot silently serve a future runtime, and the language is
    checked too so a mismatched manifest is rejected rather than executed.
    """
    spec = _SPECS.get((runtime_id, harness_version))
    if spec is None or spec.language is not language:
        return None
    return spec


def classify_termination(
    returncode: int, timed_out: bool, stderr_tail: str, policy: MemoryPolicy
) -> tuple[Verdict, str]:
    """Map how a child died onto a verdict."""
    if timed_out:
        return Verdict.TIME_LIMIT_EXCEEDED, "wall_timeout"
    if returncode == -signal.SIGXCPU:
        return Verdict.TIME_LIMIT_EXCEEDED, "cpu_timeout"
    if returncode == -signal.SIGXFSZ:
        return Verdict.OUTPUT_LIMIT_EXCEEDED, "file_size_limit"
    if returncode == -signal.SIGKILL:
        # The kernel OOM killer and a cgroup memory limit both land here.
        return Verdict.MEMORY_LIMIT_EXCEEDED, "killed"
    if policy is MemoryPolicy.V8_OLD_SPACE and returncode in (-signal.SIGABRT, 134):
        # Only an abort carrying a V8 out-of-memory diagnostic is a memory
        # limit. Any other abort is the user's or the harness's doing.
        if any(pattern in stderr_tail for pattern in V8_OOM_PATTERNS):
            return Verdict.MEMORY_LIMIT_EXCEEDED, "v8_oom"
        return Verdict.RUNTIME_ERROR, "aborted"
    return Verdict.SANDBOX_ERROR, f"exit_{returncode}"
