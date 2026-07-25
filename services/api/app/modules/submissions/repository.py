"""Data access for submissions."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.problems.models import Problem
from app.modules.submissions.models import Submission


class SubmissionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, submission: Submission) -> Submission:
        """Stage a submission in the current transaction."""
        self._session.add(submission)
        return submission

    async def get(self, submission_id: UUID) -> Submission | None:
        return await self._session.get(Submission, submission_id)

    async def list_for_problem_slug(self, slug: str, limit: int = 50) -> Sequence[Submission]:
        statement = (
            select(Submission)
            .join(Problem, Problem.id == Submission.problem_id)
            .where(Problem.slug == slug)
            .order_by(Submission.created_at.desc())
            .limit(limit)
        )
        return (await self._session.scalars(statement)).unique().all()
