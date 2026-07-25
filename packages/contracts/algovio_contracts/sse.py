"""Server-sent event payloads for the submission stream.

One event type per meaningful transition, plus a heartbeat so that proxies do
not drop an idle connection. The terminal events carry the full submission so
the client does not need a follow-up request to render the verdict.
"""

from datetime import datetime
from uuid import UUID

from algovio_contracts._base import ContractModel
from algovio_contracts.enums import ExecutionStatus, SseEventType, Verdict
from algovio_contracts.submissions import SubmissionDetail


class SseEvent(ContractModel):
    """A single event on ``GET /api/v1/submissions/{id}/events``."""

    type: SseEventType
    emitted_at: datetime
    submission_id: UUID | None = None
    execution_id: UUID | None = None
    status: ExecutionStatus | None = None
    verdict: Verdict | None = None
    submission: SubmissionDetail | None = None
    """Present on terminal events (``execution.completed`` / ``execution.failed``)."""

    @property
    def is_terminal(self) -> bool:
        return self.type in (SseEventType.EXECUTION_COMPLETED, SseEventType.EXECUTION_FAILED)
