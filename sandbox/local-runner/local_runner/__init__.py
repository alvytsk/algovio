"""Algovio local sandbox runner.

⚠️  DEVELOPMENT ONLY. This runner isolates user code well enough for local
development — an unprivileged user, a read-only root filesystem, no network, a
tmpfs workspace, dropped capabilities, cgroup limits and POSIX rlimits — but it
shares a kernel with the host and is **not** a security boundary against
hostile code. See `docs/security-boundaries.md` and ADR-0005.
"""

from local_runner.backend import LocalSandboxBackend
from local_runner.config import RunnerConfig
from local_runner.executor import ExecutorConfig, LocalExecutor
from local_runner.service import RunnerService
from local_runner.spool import SpoolLayout, spool_key

__all__ = [
    "ExecutorConfig",
    "LocalExecutor",
    "LocalSandboxBackend",
    "RunnerConfig",
    "RunnerService",
    "SpoolLayout",
    "spool_key",
]
