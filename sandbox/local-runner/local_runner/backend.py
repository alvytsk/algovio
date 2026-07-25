"""The dispatcher-side client for the local runner.

Implements :class:`algovio_contracts.SandboxBackend` on top of the file spool.
This is the *only* class that knows the local runner exists; the dispatcher
selects it through a factory and otherwise programs against the Protocol.
"""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from algovio_contracts import ExecutionRequest, ExecutionResult, Verdict
from local_runner.spool import SpoolLayout

logger = logging.getLogger(__name__)

# How long to keep waiting after the wall limit before giving up on the runner
# itself. Covers container start-up, interpreter boot and spool latency.
_RUNNER_OVERHEAD_SECONDS = 20.0


class LocalSandboxBackend:
    """Hands a job to the local runner and waits for its result file."""

    def __init__(
        self,
        spool_dir: Path,
        *,
        poll_interval_seconds: float = 0.05,
        overhead_seconds: float = _RUNNER_OVERHEAD_SECONDS,
    ) -> None:
        self._spool = SpoolLayout(spool_dir)
        self._spool.ensure()
        self._poll_interval = poll_interval_seconds
        self._overhead = overhead_seconds

    async def execute(self, request: ExecutionRequest) -> ExecutionResult:
        manifest = request.manifest
        key = await asyncio.to_thread(self._spool.submit, request)
        deadline = time.monotonic() + manifest.limits.wall_time_ms / 1000 + self._overhead

        while time.monotonic() < deadline:
            result = await asyncio.to_thread(self._spool.take_result, key)
            if result is not None:
                return result
            await asyncio.sleep(self._poll_interval)

        logger.error("local runner did not answer for execution %s", manifest.execution_id)
        return ExecutionResult(
            execution_id=manifest.execution_id,
            attempt_number=manifest.attempt_number,
            verdict=Verdict.SANDBOX_ERROR,
            tests_total=len(request.test_bundle.cases),
            error_code="runner_timeout",
            stderr_preview="the sandbox runner did not return a result in time",
        )
