"""Execute one request in an isolated workspace.

⚠️  DEVELOPMENT ONLY. The limits applied here (POSIX rlimits, a wall-clock
timeout, a tmpfs workspace and the container's own cgroup/network/capability
settings) are enough to keep a *developer's* machine usable while iterating.
They are **not** a security boundary against hostile code. Public production
execution requires one disposable Firecracker microVM per submission — see
`docs/security-boundaries.md` and ADR-0005.
"""

from __future__ import annotations

import json
import logging
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from algovio_contracts import (
    ExecutionLimits,
    ExecutionRequest,
    ExecutionResult,
    TestCaseResult,
    Verdict,
)
from local_runner.runtimes import HarnessSpec, MemoryPolicy, classify_termination, lookup_harness

logger = logging.getLogger(__name__)

# Killing the process group can take a moment; give it a fixed grace period on
# top of the user-visible wall limit before declaring the sandbox broken.
_KILL_GRACE_SECONDS = 2.0

# Overhead allowance for interpreter start-up, so a solution that is genuinely
# fast is not reported as a timeout because Python took 80ms to boot.
_STARTUP_ALLOWANCE_MS = 1500

_STDERR_TAIL_BYTES = 8192
"""Raw stderr kept for diagnostics, independent of the user-facing preview.

A V8 fatal error prints at the very end, so it must stay reachable after a
solution has filled the preview with its own output.
"""


@dataclass(frozen=True, slots=True)
class ExecutorConfig:
    """Knobs that differ between the container and a developer's machine."""

    workspace_root: Path
    python_executable: str = sys.executable
    node_executable: str = "node"
    apply_rlimits: bool = True

    apply_process_limit: bool = True
    """RLIMIT_NPROC is counted per *uid*, not per process tree. In the
    container the runner owns a dedicated unprivileged user, so it is exactly
    the right limit; on a shared developer account it would be counted against
    the whole session, so the host test run turns it off."""


class LocalExecutor:
    """Runs the harness as a child process in a throwaway workspace."""

    def __init__(self, config: ExecutorConfig) -> None:
        self._config = config
        self._config.workspace_root.mkdir(parents=True, exist_ok=True)

    def execute(self, request: ExecutionRequest) -> ExecutionResult:
        """Execute ``request`` synchronously. Never raises for user errors."""
        manifest = request.manifest
        spec = lookup_harness(manifest.runtime_id, manifest.harness_version, manifest.language)
        if spec is None:
            return _failure(
                request,
                Verdict.SANDBOX_ERROR,
                f"unknown runtime/harness/language combination: "
                f"{manifest.runtime_id} / {manifest.harness_version} / {manifest.language}",
                error_code="unknown_harness",
            )

        workspace = Path(
            tempfile.mkdtemp(
                prefix=f"exec-{manifest.execution_id}-", dir=self._config.workspace_root
            )
        )
        try:
            return self._run_in_workspace(request, workspace, spec)
        except Exception as exc:  # a broken sandbox is a result, not a crash
            logger.exception("sandbox failure for execution %s", manifest.execution_id)
            return _failure(request, Verdict.SANDBOX_ERROR, str(exc), error_code="executor_error")
        finally:
            # Always clean up: the workspace is on tmpfs and holds user code.
            shutil.rmtree(workspace, ignore_errors=True)

    # ------------------------------------------------------------------ internals

    def _run_in_workspace(
        self, request: ExecutionRequest, workspace: Path, spec: HarnessSpec
    ) -> ExecutionResult:
        manifest = request.manifest
        limits = manifest.limits

        payload = {
            "sourceCode": manifest.source_code,
            # The entrypoint travels on the manifest, not in the bundle: that
            # is what lets one bundle serve every language of a version.
            "entrypoint": manifest.entrypoint.model_dump(by_alias=True, mode="json"),
            "testBundle": request.test_bundle.model_dump(by_alias=True, mode="json"),
            "limits": limits.model_dump(by_alias=True, mode="json"),
        }
        (workspace / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
        harness_name = f"harness{Path(spec.filename).suffix}"
        shutil.copyfile(Path(__file__).parent / "harness" / spec.filename, workspace / harness_name)

        stdout_path = workspace / "stdout.log"
        stderr_path = workspace / "stderr.log"

        interpreter = (
            self._config.python_executable
            if spec.memory_policy is MemoryPolicy.RLIMIT_AS
            else self._config.node_executable
        )
        argv = [interpreter, *spec.build_argv(limits)]

        wall_timeout = (limits.wall_time_ms + _STARTUP_ALLOWANCE_MS) / 1000
        started = time.monotonic()

        with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
            process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell, no user input
                argv,
                cwd=workspace,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                env=_sandbox_env(workspace),
                start_new_session=True,
                preexec_fn=(
                    _rlimit_setter(limits, self._config.apply_process_limit, spec)
                    if self._config.apply_rlimits
                    else None
                ),
            )
            timed_out = False
            try:
                returncode = process.wait(timeout=wall_timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                returncode = _terminate_group(process)

        wall_time_ms = int((time.monotonic() - started) * 1000)
        stderr_preview = _read_capped(stderr_path, limits.output_bytes)
        stdout_preview = _read_capped(stdout_path, limits.output_bytes)

        # Process outcome outranks result.json. A solution that writes a
        # verdict and then hangs or exhausts memory must not keep the earlier
        # verdict just because the file exists.
        if timed_out or returncode != 0:
            stderr_tail = _read_tail(stderr_path, _STDERR_TAIL_BYTES)
            verdict, error_code = classify_termination(
                returncode, timed_out, stderr_tail, spec.memory_policy
            )
            return ExecutionResult(
                execution_id=manifest.execution_id,
                attempt_number=manifest.attempt_number,
                verdict=verdict,
                tests_total=len(request.test_bundle.cases),
                tests_passed=0,
                wall_time_ms=wall_time_ms,
                stdout_preview=stdout_preview,
                stderr_preview=stderr_preview,
                error_code=error_code,
            )

        harness_result = _read_result(workspace / "result.json")
        if harness_result is None:
            return _failure(
                request,
                Verdict.SANDBOX_ERROR,
                "the harness exited cleanly without writing a result",
                error_code="missing_result",
            )
        return _from_harness(request, harness_result, wall_time_ms)


def _sandbox_env(workspace: Path) -> dict[str, str]:
    """A deliberately tiny environment.

    Nothing from the runner's own environment is inherited: the child must not
    be able to read a connection string that happens to be exported.
    """
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(workspace),
        "TMPDIR": str(workspace),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONHASHSEED": "0",
        "PYTHONNOUSERSITE": "1",
    }


def _rlimit_setter(limits: ExecutionLimits, apply_process_limit: bool, spec: HarnessSpec) -> Any:
    """Build the ``preexec_fn`` that applies POSIX limits in the child."""

    cpu_seconds = max(1, -(-limits.cpu_time_ms // 1000))
    address_space = limits.memory_bytes
    # Generous relative to the harness's own cap: this exists to stop a process
    # writing gigabytes straight to fd 1, not to enforce the user-visible limit.
    file_size = max(limits.output_bytes * 4, 1 << 20)
    # RLIMIT_NPROC counts tasks per uid, and a runtime's own threads are tasks.
    # The authored value is a fork-bomb ceiling, so it is raised — never
    # lowered — to whatever the runtime needs before user code runs.
    processes = max(limits.processes, spec.min_processes)
    # V8 reserves a large virtual address space at start-up. Under RLIMIT_AS
    # Node hangs at small budgets and aborts at moderate ones, so its memory
    # limit is enforced by --max-old-space-size instead.
    apply_address_space = spec.memory_policy is MemoryPolicy.RLIMIT_AS

    def apply_limits() -> None:  # pragma: no cover - runs in the forked child
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        if apply_address_space:
            resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_size, file_size))
        if apply_process_limit:
            resource.setrlimit(resource.RLIMIT_NPROC, (processes, processes))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.umask(0o077)

    return apply_limits


def _terminate_group(process: subprocess.Popen[bytes]) -> int:
    """SIGKILL the whole process group so a forked child cannot outlive us."""
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        process.kill()
    try:
        return process.wait(timeout=_KILL_GRACE_SECONDS)
    except subprocess.TimeoutExpired:  # pragma: no cover - would mean an unkillable child
        logger.error("sandbox child %s survived SIGKILL", process.pid)
        return -signal.SIGKILL


def _read_result(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _read_capped(path: Path, limit: int) -> str:
    try:
        with path.open("rb") as handle:
            raw = handle.read(limit)
    except OSError:
        return ""
    return raw.decode("utf-8", "replace")


def _read_tail(path: Path, limit: int) -> str:
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - limit))
            raw = handle.read()
    except OSError:
        return ""
    return raw.decode("utf-8", "replace")


def _from_harness(
    request: ExecutionRequest, harness: dict[str, Any], wall_time_ms: int
) -> ExecutionResult:
    cases = tuple(
        TestCaseResult.model_validate(case)
        for case in harness.get("cases", [])
        if isinstance(case, dict)
    )
    return ExecutionResult(
        execution_id=request.manifest.execution_id,
        attempt_number=request.manifest.attempt_number,
        verdict=Verdict(harness["verdict"]),
        tests_total=int(harness.get("testsTotal", len(request.test_bundle.cases))),
        tests_passed=int(harness.get("testsPassed", 0)),
        wall_time_ms=wall_time_ms,
        cpu_time_ms=int(harness.get("cpuTimeMs", 0)),
        memory_bytes=int(harness.get("memoryBytes", 0)),
        stdout_preview=str(harness.get("stdout", "")),
        stderr_preview=str(harness.get("stderr", "")),
        output_truncated=bool(harness.get("outputTruncated", False)),
        error_code=harness.get("errorCode"),
        cases=cases,
    )


def _failure(
    request: ExecutionRequest, verdict: Verdict, message: str, *, error_code: str
) -> ExecutionResult:
    return ExecutionResult(
        execution_id=request.manifest.execution_id,
        attempt_number=request.manifest.attempt_number,
        verdict=verdict,
        tests_total=len(request.test_bundle.cases),
        stderr_preview=message,
        error_code=error_code,
    )
