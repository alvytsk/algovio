"""Problem read model."""

from __future__ import annotations

from algovio_contracts import ProblemDetail, ProblemSummary, WorkedExample
from app.api.errors import NotFoundError
from app.modules.problems.models import Problem
from app.modules.problems.repository import ProblemRepository


class ProblemService:
    def __init__(self, repository: ProblemRepository) -> None:
        self._repository = repository

    async def list_problems(self) -> list[ProblemSummary]:
        problems = await self._repository.list_visible()
        return [_to_summary(problem) for problem in problems]

    async def get_problem(self, slug: str) -> ProblemDetail:
        problem = await self._repository.get_by_slug(slug)
        if problem is None:
            raise NotFoundError(f"no problem with slug '{slug}'")
        version = problem.current_version
        if version is None:
            raise NotFoundError(f"problem '{slug}' has no published version")

        return ProblemDetail(
            **_to_summary(problem).model_dump(),
            statement=problem.statement,
            examples=tuple(WorkedExample.model_validate(item) for item in problem.examples),
            constraints=tuple(problem.constraints),
            problem_version_id=version.id,
            version=version.version,
            signature=version.signature,
            starter_code=version.starter_code,
            public_test_count=version.public_test_count,
        )


def _to_summary(problem: Problem) -> ProblemSummary:
    return ProblemSummary(
        id=problem.id,
        slug=problem.slug,
        title=problem.title,
        difficulty=problem.difficulty,
        status=problem.status,
        topics=tuple(problem.topics),
        patterns=tuple(problem.patterns),
        available=problem.is_available,
    )
