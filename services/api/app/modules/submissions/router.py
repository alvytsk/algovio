"""Reading a submission and following its execution."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from algovio_contracts import SubmissionDetail
from app.api.dependencies import EventBusDep, SettingsDep, SubmissionServiceDep
from app.modules.submissions.events import sse_headers, submission_event_stream

router = APIRouter(prefix="/submissions", tags=["submissions"])


@router.get("/{submission_id}", response_model=SubmissionDetail, summary="Get a submission")
async def get_submission(submission_id: UUID, service: SubmissionServiceDep) -> SubmissionDetail:
    return await service.get_detail(submission_id)


@router.get(
    "/{submission_id}/events",
    summary="Follow an execution (SSE)",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": (
                "A `text/event-stream` of `submission.created`, `execution.queued`, "
                "`execution.running`, `execution.completed`, `execution.failed` and "
                "`heartbeat` events. The server closes the stream after a terminal event."
            ),
        }
    },
)
async def stream_submission_events(
    submission_id: UUID, event_bus: EventBusDep, settings: SettingsDep
) -> StreamingResponse:
    return StreamingResponse(
        submission_event_stream(submission_id, event_bus, settings),
        media_type="text/event-stream",
        headers=sse_headers(),
    )
