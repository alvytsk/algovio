"""File-spool IPC between the dispatcher and the local runner.

The local runner container runs with ``network_mode: none`` — it has no way to
reach the dispatcher, the database, Redis or Garage, and nothing can reach it.
The only channel between the two is a shared directory:

```text
<spool>/jobs/<key>.json       dispatcher writes, runner claims
<spool>/claimed/<key>.json    in flight
<spool>/results/<key>.json    runner writes, dispatcher reads and deletes
```

``<key>`` is ``<execution_id>-<attempt_number>`` — the execution idempotency
key — so a redelivered job maps onto the same files and cannot start a second
parallel execution.

Every write is "write to ``.tmp`` then ``os.replace``", which is atomic within
a filesystem, so a reader never observes a partial file. Claiming is
``os.rename`` from ``jobs/`` to ``claimed/``: exactly one runner can win.

Rationale for choosing this over HTTP is in ADR-0006.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from algovio_contracts import ExecutionRequest, ExecutionResult


def spool_key(execution_id: UUID, attempt_number: int) -> str:
    """The idempotency key used as a filename stem."""
    return f"{execution_id}-{attempt_number}"


@dataclass(frozen=True, slots=True)
class SpoolLayout:
    """The three directories that make up the channel."""

    root: Path

    @property
    def jobs(self) -> Path:
        return self.root / "jobs"

    @property
    def claimed(self) -> Path:
        return self.root / "claimed"

    @property
    def results(self) -> Path:
        return self.root / "results"

    def ensure(self) -> None:
        for directory in (self.jobs, self.claimed, self.results):
            directory.mkdir(parents=True, exist_ok=True)

    # -- dispatcher side ----------------------------------------------------

    def submit(self, request: ExecutionRequest) -> str:
        """Publish a job. Returns its spool key."""
        key = spool_key(request.manifest.execution_id, request.manifest.attempt_number)
        _atomic_write_json(
            self.jobs / f"{key}.json", request.model_dump(by_alias=True, mode="json")
        )
        return key

    def take_result(self, key: str) -> ExecutionResult | None:
        """Read and remove the result for ``key``, if the runner produced one."""
        path = self.results / f"{key}.json"
        payload = _read_json(path)
        if payload is None:
            return None
        path.unlink(missing_ok=True)
        return ExecutionResult.model_validate(payload)

    # -- runner side --------------------------------------------------------

    def claim_next(self) -> tuple[str, ExecutionRequest] | None:
        """Atomically claim one pending job, or return ``None`` if idle."""
        for entry in sorted(self.jobs.glob("*.json")):
            key = entry.stem
            if (self.results / f"{key}.json").exists():
                # Already executed; a redelivery must not run it a second time.
                entry.unlink(missing_ok=True)
                continue
            destination = self.claimed / f"{key}.json"
            try:
                os.rename(entry, destination)
            except OSError:
                continue  # another worker won the race, or the file vanished
            payload = _read_json(destination)
            if payload is None:
                destination.unlink(missing_ok=True)
                continue
            return key, ExecutionRequest.model_validate(payload)
        return None

    def publish_result(self, key: str, result: ExecutionResult) -> None:
        _atomic_write_json(
            self.results / f"{key}.json", result.model_dump(by_alias=True, mode="json")
        )
        (self.claimed / f"{key}.json").unlink(missing_ok=True)

    def sweep(self, max_age_seconds: float) -> int:
        """Delete abandoned files (a dispatcher that died mid-flight).

        Returns the number of files removed.
        """
        cutoff = time.time() - max_age_seconds
        removed = 0
        for directory in (self.claimed, self.results):
            for entry in directory.glob("*.json"):
                try:
                    if entry.stat().st_mtime < cutoff:
                        entry.unlink(missing_ok=True)
                        removed += 1
                except OSError:  # the file may vanish under us
                    continue
        return removed


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f"{path.name}.tmp"
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None
