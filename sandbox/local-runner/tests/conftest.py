from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

import pytest

from algovio_contracts import (
    ExecutionLimits,
    ExecutionManifest,
    ExecutionMode,
    ExecutionRequest,
    Language,
    TestBundle,
)
from algovio_problem_schema import load_problem

REPO_ROOT = Path(__file__).resolve().parents[3]
TWO_SUM = REPO_ROOT / "content" / "problems" / "two-sum"

IN_SANDBOX_CONTAINER = os.environ.get("ALGOVIO_SANDBOX_CONTAINER") == "1"

_CONTAINER_ONLY_REASON = (
    "network and filesystem isolation come from the sandbox container "
    "(network_mode: none, read_only, dropped capabilities), not from the "
    "executor. Run inside it with ALGOVIO_SANDBOX_CONTAINER=1."
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip `@pytest.mark.container` tests outside the sandbox container.

    Running them on a developer's host would pass or fail for reasons that have
    nothing to do with the isolation being asserted.
    """
    if IN_SANDBOX_CONTAINER:
        return
    skip = pytest.mark.skip(reason=_CONTAINER_ONLY_REASON)
    for item in items:
        if "container" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def two_sum_public_bundle() -> TestBundle:
    return load_problem(TWO_SUM).public_bundle


@pytest.fixture(scope="session")
def two_sum_hidden_bundle() -> TestBundle:
    return load_problem(TWO_SUM).hidden_bundle


@pytest.fixture
def limits() -> ExecutionLimits:
    """Tight but realistic limits, so timeout tests finish quickly."""
    return ExecutionLimits(
        cpu_time_ms=1000,
        wall_time_ms=2000,
        memory_bytes=256 * 1024 * 1024,
        output_bytes=16 * 1024,
        processes=32,
    )


@pytest.fixture
def make_request(
    two_sum_public_bundle: TestBundle, limits: ExecutionLimits
) -> Callable[..., ExecutionRequest]:
    def factory(
        source_code: str,
        *,
        bundle: TestBundle | None = None,
        mode: ExecutionMode = ExecutionMode.RUN,
        attempt_number: int = 1,
        overrides: ExecutionLimits | None = None,
    ) -> ExecutionRequest:
        return ExecutionRequest(
            manifest=ExecutionManifest(
                execution_id=uuid4(),
                submission_id=uuid4(),
                problem_version_id=uuid4(),
                attempt_number=attempt_number,
                runtime_id="python-3.13-v1",
                language=Language.PYTHON,
                mode=mode,
                source_code=source_code,
                test_bundle_ref="problems/two-sum/v1/tests.public.json",
                harness_version="python-function-v1",
                limits=overrides or limits,
            ),
            test_bundle=bundle or two_sum_public_bundle,
        )

    return factory


@pytest.fixture
def executor(tmp_path: Path):
    from local_runner.executor import ExecutorConfig, LocalExecutor

    return LocalExecutor(
        ExecutorConfig(
            workspace_root=tmp_path / "workspace",
            python_executable=sys.executable,
            apply_rlimits=True,
            apply_process_limit=IN_SANDBOX_CONTAINER,
        )
    )
