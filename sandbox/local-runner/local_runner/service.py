"""The runner process: claim jobs from the spool, execute, publish results."""

from __future__ import annotations

import asyncio
import logging
import signal
import time

from pydantic import ValidationError

from local_runner.config import RunnerConfig
from local_runner.executor import ExecutorConfig, LocalExecutor
from local_runner.spool import ContractMismatchError, SpoolLayout

logger = logging.getLogger(__name__)

_SWEEP_INTERVAL_SECONDS = 60.0


class RunnerService:
    """Single-threaded job loop.

    Deliberately sequential: one execution at a time keeps CPU and memory
    accounting meaningful on a developer's machine, and the local sandbox is
    not meant to carry production throughput.
    """

    def __init__(self, config: RunnerConfig) -> None:
        self._config = config
        self._spool = SpoolLayout(config.spool_dir)
        self._spool.ensure()
        self._executor = LocalExecutor(
            ExecutorConfig(
                workspace_root=config.workspace_root,
                python_executable=config.python_executable,
                node_executable=config.node_executable,
                apply_rlimits=config.apply_rlimits,
                apply_process_limit=config.apply_process_limit,
            )
        )
        self._stopping = asyncio.Event()
        self._last_sweep = 0.0

    def request_stop(self) -> None:
        self._stopping.set()

    async def run_forever(self) -> None:
        logger.info(
            "local sandbox runner started (spool=%s workspace=%s) "
            "- DEVELOPMENT ONLY, not a production security boundary",
            self._config.spool_dir,
            self._config.workspace_root,
        )
        while not self._stopping.is_set():
            executed = await self.run_once()
            self._maybe_sweep()
            if not executed:
                await asyncio.sleep(self._config.poll_interval_seconds)
        logger.info("local sandbox runner stopped")

    async def run_once(self) -> bool:
        """Claim and execute at most one job. Returns whether one ran."""
        try:
            claimed = await asyncio.to_thread(self._spool.claim_next)
        except (ContractMismatchError, ValidationError) as rejected:
            # A job we cannot even parse must fail its execution rather than
            # wedge the loop. Publishing a result where we can identify the
            # execution means the dispatcher records a failure instead of
            # waiting for a timeout.
            logger.error("rejecting job: %s", rejected)
            execution_id = getattr(rejected, "execution_id", None)
            if execution_id is not None:
                await asyncio.to_thread(self._spool.publish_failure, execution_id, str(rejected))
            return True
        if claimed is None:
            return False
        key, request = claimed
        logger.info(
            "executing %s (mode=%s attempt=%s cases=%d)",
            request.manifest.execution_id,
            request.manifest.mode,
            request.manifest.attempt_number,
            len(request.test_bundle.cases),
        )
        result = await asyncio.to_thread(self._executor.execute, request)
        await asyncio.to_thread(self._spool.publish_result, key, result)
        logger.info(
            "finished %s verdict=%s (%d/%d cases, %dms)",
            request.manifest.execution_id,
            result.verdict,
            result.tests_passed,
            result.tests_total,
            result.wall_time_ms,
        )
        return True

    def _maybe_sweep(self) -> None:
        now = time.monotonic()
        if now - self._last_sweep < _SWEEP_INTERVAL_SECONDS:
            return
        self._last_sweep = now
        removed = self._spool.sweep(self._config.sweep_after_seconds)
        if removed:
            logger.info("swept %d abandoned spool files", removed)


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s [runner] %(message)s",
    )
    service = RunnerService(RunnerConfig.from_env())

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, service.request_stop)

    await service.run_forever()
