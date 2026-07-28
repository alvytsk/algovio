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

from algovio_contracts import (
    EXECUTION_CONTRACT_VERSION,
    ExecutionRequest,
    ExecutionResult,
    Verdict,
)


def spool_key(execution_id: UUID, attempt_number: int) -> str:
    """The idempotency key used as a filename stem."""
    return f"{execution_id}-{attempt_number}"


class ContractMismatchError(RuntimeError):
    """A job was written by a dispatcher speaking a different contract version."""

    def __init__(self, found: str, execution_id: str | None) -> None:
        super().__init__(
            f"job declares contract version {found!r}, this runner speaks "
            f"{EXECUTION_CONTRACT_VERSION!r}"
        )
        self.found = found
        self.execution_id = execution_id


def _preflight(payload: dict[str, Any]) -> None:
    """Check the version before the model rejects the payload for shape.

    The manifest's ``contract_version`` is a ``Literal``, so validating first
    would turn a version mismatch into an unreadable field error.
    """
    manifest = payload.get("manifest")
    manifest = manifest if isinstance(manifest, dict) else {}
    found = manifest.get("contractVersion") or manifest.get("contract_version")
    if found != EXECUTION_CONTRACT_VERSION:
        execution_id = manifest.get("executionId") or manifest.get("execution_id")
        raise ContractMismatchError(str(found), str(execution_id) if execution_id else None)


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
            _preflight(payload)
            return key, ExecutionRequest.model_validate(payload)
        return None

    def publish_failure(self, execution_id: str, message: str) -> None:
        """Record a job that could not even be parsed as a failed execution.

        Without this the dispatcher would wait for a result that is never
        coming, and the user would see a timeout rather than the real reason.
        """
        result = ExecutionResult(
            execution_id=UUID(execution_id),
            attempt_number=1,
            verdict=Verdict.SANDBOX_ERROR,
            stderr_preview=message,
            error_code="contract_mismatch",
        )
        self.publish_result(spool_key(result.execution_id, result.attempt_number), result)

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
