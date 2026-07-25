"""Dispatcher fixtures.

The database, HTTP client and seeded-problem fixtures come from the repository
root `conftest.py` — the dispatcher is part of the same monolith and uses the
same schema. Added here: a fake broker and an in-memory bundle store.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from algovio_contracts import ExecutionMode, TestBundle
from algovio_problem_schema import load_problem
from app.infrastructure.storage.s3 import ObjectStorageError, TestBundleStore
from local_runner.backend import LocalSandboxBackend
from local_runner.config import RunnerConfig
from local_runner.service import RunnerService

REPO_ROOT = Path(__file__).resolve().parents[3]
TWO_SUM_DIR = REPO_ROOT / "content" / "problems" / "two-sum"


class FakeBroker:
    """Records published payloads instead of talking to Redis.

    Can be told to raise, so the relay's retry accounting is testable without
    a broker that is genuinely down.
    """

    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []
        self.fail_with: Exception | None = None

    def publish(self, payload: dict[str, Any]) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.published.append(payload)


class InMemoryBundleStore(TestBundleStore):
    """Serves bundles from memory — these tests have no Garage."""

    def __init__(self, bundles: dict[str, TestBundle]) -> None:
        self._bundles = bundles

    async def get(self, ref: str) -> TestBundle:
        if ref not in self._bundles:
            raise ObjectStorageError(f"cannot read {ref}: not found")
        return self._bundles[ref]


@pytest.fixture
def broker() -> FakeBroker:
    return FakeBroker()


@pytest.fixture
def bundle_store() -> InMemoryBundleStore:
    loaded = load_problem(TWO_SUM_DIR)
    return InMemoryBundleStore(
        {
            loaded.bundle_ref(ExecutionMode.RUN): loaded.public_bundle,
            loaded.bundle_ref(ExecutionMode.SUBMIT): loaded.hidden_bundle,
        }
    )


@pytest.fixture
def empty_bundle_store() -> InMemoryBundleStore:
    return InMemoryBundleStore({})


@pytest.fixture
async def sandbox(tmp_path: Path) -> AsyncIterator[LocalSandboxBackend]:
    """A real runner process loop behind a real `SandboxBackend`.

    Same code path as the compose stack — a job file goes into the spool, the
    runner claims it, executes the harness in a child process and writes the
    result back — minus the container. What the container adds (no network, a
    read-only root, dropped capabilities) is asserted in the sandbox suite's
    `@pytest.mark.container` tests, not here.
    """
    spool_dir = tmp_path / "spool"
    service = RunnerService(
        RunnerConfig(
            spool_dir=spool_dir,
            workspace_root=tmp_path / "workspace",
            python_executable=sys.executable,
            poll_interval_seconds=0.01,
            sweep_after_seconds=600,
            apply_rlimits=True,
            # Per-uid on a developer's account; see RunnerConfig.
            apply_process_limit=False,
        )
    )
    loop = asyncio.create_task(service.run_forever())
    try:
        yield LocalSandboxBackend(spool_dir, poll_interval_seconds=0.01, overhead_seconds=30.0)
    finally:
        service.request_stop()
        loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop
