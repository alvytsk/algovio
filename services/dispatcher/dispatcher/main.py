"""The dispatcher entrypoint.

One container, two responsibilities:

1. the **outbox relay** — move committed intent onto the broker;
2. the **Celery worker** — take jobs off the broker and drive executions.

They run as separate child processes rather than in one event loop, because a
Celery worker wants to own its process (it forks, handles its own signals and
recycles itself after N tasks). If either child exits, the parent brings the
whole container down so the orchestrator restarts it — a half-running
dispatcher is worse than a dead one, because submissions would be accepted and
never executed.
"""

from __future__ import annotations

import asyncio
import logging
import multiprocessing
import os
import signal
import sys
import time
from types import FrameType

from app.config import get_settings

logger = logging.getLogger("algovio.dispatcher")

_SHUTDOWN_GRACE_SECONDS = 10


def _run_relay() -> None:
    from dispatcher.relay import main as relay_main

    asyncio.run(relay_main())


def _run_celery_worker() -> None:
    from dispatcher.celery_app import EXECUTION_QUEUE, celery_app

    celery_app.worker_main(
        [
            "worker",
            "--loglevel=INFO",
            f"--queues={EXECUTION_QUEUE}",
            # Executions are serialised by the sandbox anyway; a single
            # concurrent slot keeps resource accounting meaningful.
            "--concurrency=1",
            "--without-gossip",
            "--without-mingle",
        ]
    )


def main() -> int:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)-7s [dispatcher] %(message)s",
    )
    logger.info("starting dispatcher (sandbox backend: %s)", settings.sandbox_backend)

    context = multiprocessing.get_context("spawn")
    children = {
        "relay": context.Process(target=_run_relay, name="relay"),
        "worker": context.Process(target=_run_celery_worker, name="worker"),
    }
    for child in children.values():
        child.start()

    stopping = False

    def _handle_signal(signum: int, _frame: FrameType | None) -> None:
        nonlocal stopping
        stopping = True
        logger.info("received signal %s; stopping children", signal.Signals(signum).name)
        for process in children.values():
            if process.pid:
                os.kill(process.pid, signal.SIGTERM)

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    exit_code = 0
    while not stopping:
        for name, process in children.items():
            if not process.is_alive():
                logger.error("%s exited with code %s; shutting down", name, process.exitcode)
                exit_code = process.exitcode or 1
                stopping = True
                break
        time.sleep(0.5)

    for name, process in children.items():
        if process.is_alive():
            process.terminate()
        process.join(timeout=_SHUTDOWN_GRACE_SECONDS)
        if process.is_alive():  # pragma: no cover - only if a child ignores SIGTERM
            logger.warning("%s did not stop in time; killing", name)
            process.kill()

    logger.info("dispatcher stopped")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
