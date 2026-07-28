"""Problem read model."""

from __future__ import annotations

from algovio_contracts import (
    Language,
    ProblemDetail,
    ProblemSolution,
    ProblemSummary,
    WorkedExample,
)
from app.api.errors import NotFoundError
from app.modules.problems.models import Problem, ProblemVersion
from app.modules.problems.repository import ProblemRepository


class ProblemService:
    def __init__(self, repository: ProblemRepository) -> None:
        self._repository = repository

    async def list_problems(self, language: Language | None = None) -> list[ProblemSummary]:
        problems = await self._repository.list_visible(language)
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
            solutions=_solutions(version),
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
        languages=_languages(problem),
    )


def _languages(problem: Problem) -> tuple[Language, ...]:
    """Derived from the same rows as `_solutions`, so the two cannot drift."""
    version = problem.current_version
    return version.languages if version is not None else ()


def _solutions(version: ProblemVersion) -> tuple[ProblemSolution, ...]:
    return tuple(
        ProblemSolution(
            language=solution.language,
            signature=solution.signature,
            starter_code=solution.starter_code,
        )
        for solution in version.solutions
    )
