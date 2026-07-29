"""Problem catalogue and the two ways to execute a solution."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from algovio_contracts import (
    ExecutionMode,
    Language,
    ProblemDetail,
    ProblemSummary,
    SubmissionAccepted,
    SubmissionSummary,
)
from app.api.dependencies import ProblemServiceDep, SubmissionServiceDep
from app.modules.submissions.schemas import SubmissionRequest

router = APIRouter(prefix="/problems", tags=["problems"])


@router.get("", response_model=list[ProblemSummary], summary="List problems")
async def list_problems(
    service: ProblemServiceDep,
    language: Annotated[Language | None, Query(description="Only problems offering it")] = None,
) -> list[ProblemSummary]:
    """List published problems, optionally only those offering `language`."""
    return await service.list_problems(language)


@router.get("/{slug}", response_model=ProblemDetail, summary="Get a problem")
async def get_problem(slug: str, service: ProblemServiceDep) -> ProblemDetail:
    return await service.get_problem(slug)


@router.post(
    "/{slug}/run",
    response_model=SubmissionAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Run against the public tests",
)
async def run(
    slug: str, request: SubmissionRequest, service: SubmissionServiceDep
) -> SubmissionAccepted:
    """Execute against **public** tests only.

    Returns `202 Accepted`: nothing has run yet. Follow
    `GET /submissions/{id}/events` for the outcome.
    """
    return await service.create(slug, ExecutionMode.RUN, request)


@router.post(
    "/{slug}/submit",
    response_model=SubmissionAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit against the hidden tests",
)
async def submit(
    slug: str, request: SubmissionRequest, service: SubmissionServiceDep
) -> SubmissionAccepted:
    """Execute against the **hidden** tests.

    The hidden bundle is read server-side from object storage; neither its
    contents nor its inputs are ever returned to the client.
    """
    return await service.create(slug, ExecutionMode.SUBMIT, request)


@router.get(
    "/{slug}/submissions",
    response_model=list[SubmissionSummary],
    summary="Submission history for a problem",
)
async def list_submissions(
    slug: str, service: SubmissionServiceDep, limit: int = 50
) -> list[SubmissionSummary]:
    return await service.list_for_problem(slug, limit=min(limit, 200))
