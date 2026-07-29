"""Run one execution.

The worker never executes user code itself. It resolves the test bundle, hands
an :class:`ExecutionRequest` to a :class:`SandboxBackend`, and records what
comes back. If this process were compromised it would still not be running
anyone's Python — that happens in another container with no network.

Each step runs in its own short transaction so an SSE stream sees progress as
it happens rather than everything at the end.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import (
    EXECUTION_CONTRACT_VERSION,
    ExecutionManifest,
    ExecutionRequest,
    ExecutionResult,
    SandboxBackend,
    is_terminal,
)
from app.infrastructure.database.session import session_scope
from app.infrastructure.redis.events import ExecutionEventBus
from app.infrastructure.storage.s3 import ObjectStorageError, TestBundleStore
from app.modules.executions.models import Execution
from app.modules.executions.repository import ExecutionRepository
from app.modules.executions.service import ExecutionService

logger = logging.getLogger(__name__)


class ExecutionWorker:
    def __init__(
        self,
        backend: SandboxBackend,
        bundles: TestBundleStore,
        event_bus: ExecutionEventBus,
    ) -> None:
        self._backend = backend
        self._bundles = bundles
        self._events = event_bus

    async def run(self, payload: dict[str, Any]) -> ExecutionResult | None:
        """Execute one job. Returns ``None`` if the job was a redelivery."""
        # Preflighted before validation: `contract_version` is a `Literal`, so
        # validating first would turn "this worker does not speak v1" into an
        # opaque field error and the refusal below would never be reached.
        declared = payload.get("contractVersion") or payload.get("contract_version")
        if declared != EXECUTION_CONTRACT_VERSION:
            execution_id = payload.get("executionId") or payload.get("execution_id")
            logger.error(
                "refusing job %s: contract %s, this worker speaks %s",
                execution_id,
                declared,
                EXECUTION_CONTRACT_VERSION,
            )
            if execution_id is not None:
                await self._fail(UUID(str(execution_id)), "contract_version_mismatch")
            return None

        manifest = ExecutionManifest.model_validate(payload)

        if not await self._lease(manifest):
            return None

        try:
            return await self._run_leased(manifest)
        except Exception:
            # The execution is ours and no longer pending: if we leave without
            # a terminal status, nothing else will ever move this row, the SSE
            # stream never closes, and the submission sits at "queued" in the
            # browser forever. A visible sandbox error beats a silent hang.
            logger.exception("unexpected failure while running %s", manifest.execution_id)
            await self._fail(manifest.execution_id, "dispatcher_error")
            return None

    async def _run_leased(self, manifest: ExecutionManifest) -> ExecutionResult | None:
        try:
            bundle = await self._bundles.get(manifest.test_bundle_ref)
        except ObjectStorageError:
            logger.exception("cannot read test bundle %s", manifest.test_bundle_ref)
            await self._fail(manifest.execution_id, "test_bundle_unavailable")
            return None

        await self._mark_running(manifest.execution_id)

        request = ExecutionRequest(manifest=manifest, test_bundle=bundle)
        try:
            result = await self._backend.execute(request)
        except Exception:  # a broken backend must not lose the execution
            logger.exception("sandbox backend raised for %s", manifest.execution_id)
            await self._fail(manifest.execution_id, "sandbox_backend_error")
            return None

        await self._record(manifest.execution_id, result)
        logger.info(
            "execution %s finished: %s (%d/%d, %dms)",
            manifest.execution_id,
            result.verdict,
            result.tests_passed,
            result.tests_total,
            result.wall_time_ms,
        )
        return result

    # ------------------------------------------------------------------ steps

    async def _lease(self, manifest: ExecutionManifest) -> bool:
        async with session_scope() as session:
            service = self._service(session)
            execution = await service.try_lease(manifest.execution_id, manifest.attempt_number)
            if execution is None:
                # Expected whenever the broker redelivers; not an error.
                return False
            await service.mark_preparing(execution)
        return True

    async def _mark_running(self, execution_id: UUID) -> None:
        async with session_scope() as session:
            service = self._service(session)
            execution = await self._load(session, execution_id)
            if execution is None:  # pragma: no cover - the row cannot vanish
                return
            await service.mark_running(execution)

    async def _record(self, execution_id: UUID, result: ExecutionResult) -> None:
        async with session_scope() as session:
            service = self._service(session)
            execution = await self._load(session, execution_id)
            if execution is None:  # pragma: no cover - the row cannot vanish
                logger.error("execution %s disappeared before its result", execution_id)
                return
            await service.complete(execution, result)

    async def _fail(self, execution_id: UUID, error_code: str) -> None:
        async with session_scope() as session:
            service = self._service(session)
            execution = await self._load(session, execution_id)
            if execution is None:
                return
            if is_terminal(execution.status):
                return
            # `failed` is reachable from every non-terminal status.
            await service.fail(execution, error_code)

    async def _load(self, session: AsyncSession, execution_id: UUID) -> Execution | None:
        return await ExecutionRepository(session).get(execution_id)

    def _service(self, session: AsyncSession) -> ExecutionService:
        return ExecutionService(session, ExecutionRepository(session), self._events)
