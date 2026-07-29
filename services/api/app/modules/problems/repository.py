"""Data access for problems."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import Language, ProblemStatus
from app.modules.problems.models import Problem, ProblemVersion, ProblemVersionSolution


class ProblemRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_visible(self, language: Language | None = None) -> Sequence[Problem]:
        """Published problems, newest first.

        Drafts and archived problems are not listed: the catalogue is what a
        user can actually work on. `language` narrows that further to problems
        whose current version declares a solution in it — exposing the field on
        the summary alone would not have made the endpoint filterable.
        """
        statement = select(Problem).where(Problem.status == ProblemStatus.PUBLISHED)
        if language is not None:
            statement = statement.where(
                exists().where(
                    ProblemVersionSolution.problem_version_id == Problem.current_version_id,
                    ProblemVersionSolution.language == language,
                )
            )
        statement = statement.order_by(Problem.created_at.desc())
        return (await self._session.scalars(statement)).unique().all()

    async def get_by_slug(self, slug: str) -> Problem | None:
        statement = select(Problem).where(Problem.slug == slug)
        return (await self._session.scalars(statement)).unique().one_or_none()

    async def get_version(self, version_id: UUID) -> ProblemVersion | None:
        return await self._session.get(ProblemVersion, version_id)
