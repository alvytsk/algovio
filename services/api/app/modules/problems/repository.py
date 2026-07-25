"""Data access for problems."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import ProblemStatus
from app.modules.problems.models import Problem, ProblemVersion


class ProblemRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_visible(self) -> Sequence[Problem]:
        """Published problems, newest first.

        Drafts and archived problems are not listed: the catalogue is what a
        user can actually work on.
        """
        statement = (
            select(Problem)
            .where(Problem.status == ProblemStatus.PUBLISHED)
            .order_by(Problem.created_at.desc())
        )
        return (await self._session.scalars(statement)).unique().all()

    async def get_by_slug(self, slug: str) -> Problem | None:
        statement = select(Problem).where(Problem.slug == slug)
        return (await self._session.scalars(statement)).unique().one_or_none()

    async def get_version(self, version_id: UUID) -> ProblemVersion | None:
        return await self._session.get(ProblemVersion, version_id)
