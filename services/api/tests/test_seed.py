"""Seeding is idempotent, and a published version is immutable."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import Language
from algovio_problem_schema import LoadedProblem
from app.cli.seed import SnapshotConflictError, upsert_problem
from app.modules.problems.models import Problem


async def _reload(session: AsyncSession, slug: str) -> Problem:
    """Re-read the problem with its eager loaders applied.

    `upsert_problem` sets `current_version_id` on an instance whose
    `current_version` relationship was never loaded, and an async session
    refuses the implicit IO a lazy load would need. Committing expires the
    identity map, so the next query genuinely reloads.
    """
    await session.commit()
    return (await session.scalars(select(Problem).where(Problem.slug == slug))).unique().one()


async def test_seeding_twice_is_a_no_op(
    session: AsyncSession, loaded_two_sum: LoadedProblem
) -> None:
    await upsert_problem(session, loaded_two_sum)
    await session.flush()
    _, created = await upsert_problem(session, loaded_two_sum)
    assert created is False

    problem = await _reload(session, loaded_two_sum.manifest.slug)
    assert problem.current_version is not None
    assert {s.language for s in problem.current_version.solutions} == {
        Language.PYTHON,
        Language.TYPESCRIPT,
    }


async def test_changing_a_solution_without_bumping_the_version_is_refused(
    session: AsyncSession,
    loaded_two_sum: LoadedProblem,
    mutate_solution: Callable[..., LoadedProblem],
) -> None:
    await upsert_problem(session, loaded_two_sum)
    await session.flush()
    changed = mutate_solution(loaded_two_sum, Language.PYTHON, signature="def other(self) -> None")

    with pytest.raises(SnapshotConflictError, match="version"):
        await upsert_problem(session, changed)


async def test_removing_a_language_without_bumping_the_version_is_refused(
    session: AsyncSession,
    loaded_two_sum: LoadedProblem,
    drop_solution: Callable[[LoadedProblem, Language], LoadedProblem],
) -> None:
    await upsert_problem(session, loaded_two_sum)
    await session.flush()

    with pytest.raises(SnapshotConflictError, match="typescript"):
        await upsert_problem(session, drop_solution(loaded_two_sum, Language.TYPESCRIPT))


async def test_changing_baseline_limits_without_bumping_the_version_is_refused(
    session: AsyncSession,
    loaded_two_sum: LoadedProblem,
    mutate_limits: Callable[..., LoadedProblem],
) -> None:
    await upsert_problem(session, loaded_two_sum)
    await session.flush()

    with pytest.raises(SnapshotConflictError, match="limits"):
        await upsert_problem(session, mutate_limits(loaded_two_sum, cpu_time_ms=5000))


async def test_force_allows_an_overwrite_locally(
    session: AsyncSession,
    loaded_two_sum: LoadedProblem,
    mutate_solution: Callable[..., LoadedProblem],
) -> None:
    await upsert_problem(session, loaded_two_sum)
    await session.flush()
    changed = mutate_solution(loaded_two_sum, Language.PYTHON, signature="def other(self) -> None")

    await upsert_problem(session, changed, force=True)

    problem = await _reload(session, loaded_two_sum.manifest.slug)
    assert problem.current_version is not None
    python = problem.current_version.solution_for(Language.PYTHON)
    assert python is not None and python.signature == "def other(self) -> None"
