"""Runner configuration, read from the environment."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default))


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw else default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class RunnerConfig:
    spool_dir: Path
    workspace_root: Path
    python_executable: str
    poll_interval_seconds: float
    sweep_after_seconds: float
    apply_rlimits: bool
    apply_process_limit: bool = True
    """Off outside the container: RLIMIT_NPROC is per-uid, so on a developer's
    account it would be charged against their whole session. See
    :class:`local_runner.executor.ExecutorConfig`."""

    node_executable: str = "node"
    """Resolved from PATH: the sandbox image installs Node alongside Python."""

    @classmethod
    def from_env(cls) -> RunnerConfig:
        return cls(
            spool_dir=_env_path("SANDBOX_SPOOL_DIR", "/spool"),
            workspace_root=_env_path("SANDBOX_WORKSPACE_DIR", "/workspace"),
            python_executable=os.environ.get("SANDBOX_PYTHON", sys.executable),
            node_executable=os.environ.get("SANDBOX_NODE", "node"),
            poll_interval_seconds=_env_int("SANDBOX_POLL_INTERVAL_MS", 50) / 1000,
            sweep_after_seconds=_env_int("SANDBOX_SWEEP_AFTER_SECONDS", 600),
            apply_rlimits=_env_bool("SANDBOX_APPLY_RLIMITS", True),
            apply_process_limit=_env_bool("SANDBOX_APPLY_PROCESS_LIMIT", True),
        )
