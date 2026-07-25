"""The sandbox backend contract.

Everything upstream of a sandbox — the API and the dispatcher — talks to this
Protocol and nothing else. Swapping the local development runner for a
Firecracker microVM backend must not require a change anywhere but the factory
that chooses the implementation.
"""

from typing import Protocol, runtime_checkable

from algovio_contracts.execution import ExecutionRequest, ExecutionResult


@runtime_checkable
class SandboxBackend(Protocol):
    """Executes one :class:`ExecutionRequest` and returns a result.

    Implementations must:

    - never raise for user-caused failures — a bad solution is a *result* with
      a failing verdict, not an exception;
    - always return within roughly ``request.manifest.limits.wall_time_ms``
      plus their own fixed overhead;
    - be safe to call concurrently;
    - treat ``execution_id`` + ``attempt_number`` as an idempotency key, so a
      redelivered job never produces two parallel executions.
    """

    async def execute(self, request: ExecutionRequest) -> ExecutionResult: ...
