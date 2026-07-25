"""Seed problem content into PostgreSQL and object storage.

Idempotent by construction: running it twice is a no-op, and running it after
editing content updates what changed. Publishing a *new* problem version means
bumping `version:` in `problem.yaml` — bundles are written to a
version-scoped key, so an execution already in flight never sees its tests
change underneath it.

    python -m app.cli.seed              # every problem under content/problems
    python -m app.cli.seed two-sum      # just one
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import ExecutionMode, ProblemStatus
from algovio_problem_schema import LoadedProblem, ProblemContentError, load_problem
from app.config import Settings, get_settings
from app.infrastructure.database.session import session_scope
from app.infrastructure.storage.s3 import ObjectStorage, ObjectStorageError, TestBundleStore
from app.modules.problems.models import Problem, ProblemVersion

logger = logging.getLogger("algovio.seed")


def discover(content_dir: Path, slugs: list[str]) -> list[Path]:
    if slugs:
        directories = [content_dir / slug for slug in slugs]
        missing = [str(d) for d in directories if not d.is_dir()]
        if missing:
            raise ProblemContentError(f"no such problem directory: {', '.join(missing)}")
        return directories
    return sorted(d for d in content_dir.iterdir() if d.is_dir() and (d / "problem.yaml").is_file())


async def upload_bundles(problem: LoadedProblem, store: TestBundleStore) -> None:
    """Write both bundles to object storage.

    The hidden bundle only ever exists here and in the dispatcher's memory: it
    is never served by the REST API and never reaches the frontend.
    """
    for mode in (ExecutionMode.RUN, ExecutionMode.SUBMIT):
        ref = problem.bundle_ref(mode)
        await store.put(ref, problem.bundle_for(mode))
        logger.info("uploaded %s (%d cases)", ref, len(problem.bundle_for(mode).cases))


async def upsert_problem(session: AsyncSession, loaded: LoadedProblem) -> tuple[Problem, bool]:
    """Create or update the problem row and its current version."""
    manifest = loaded.manifest
    existing = (
        (await session.scalars(select(Problem).where(Problem.slug == manifest.slug)))
        .unique()
        .one_or_none()
    )

    problem = existing or Problem(id=uuid4(), slug=manifest.slug)
    problem.title = manifest.title
    problem.statement = loaded.statement
    problem.difficulty = manifest.difficulty
    problem.status = manifest.status
    problem.topics = list(manifest.topics)
    problem.patterns = list(manifest.patterns)
    problem.examples = [example.model_dump(by_alias=True) for example in manifest.examples]
    problem.constraints = list(manifest.constraints)
    if existing is None:
        session.add(problem)
    await session.flush()

    version = (
        await session.scalars(
            select(ProblemVersion).where(
                ProblemVersion.problem_id == problem.id,
                ProblemVersion.version == manifest.version,
            )
        )
    ).one_or_none()
    created_version = version is None
    if version is None:
        version = ProblemVersion(id=uuid4(), problem_id=problem.id, version=manifest.version)
        session.add(version)

    version.entrypoint = manifest.entrypoint.model_dump(by_alias=True)
    version.signature = manifest.signature
    version.starter_code = loaded.starter_code
    version.runtime_id = manifest.runtime
    version.harness_version = manifest.harness
    version.checker = manifest.checker
    version.limits = manifest.limits.model_dump(by_alias=True)
    version.test_bundle_ref = loaded.bundle_ref(ExecutionMode.SUBMIT)
    version.public_test_bundle_ref = loaded.bundle_ref(ExecutionMode.RUN)
    version.public_test_count = len(loaded.public_bundle.cases)
    await session.flush()

    if manifest.status is ProblemStatus.PUBLISHED:
        problem.current_version_id = version.id
    await session.flush()
    return problem, created_version


async def seed(settings: Settings, slugs: list[str]) -> int:
    directories = discover(settings.content_dir, slugs)
    if not directories:
        logger.warning("no problems found under %s", settings.content_dir)
        return 0

    storage = ObjectStorage(settings)
    await storage.ensure_bucket()
    store = TestBundleStore(storage)

    seeded = 0
    for directory in directories:
        loaded = load_problem(directory)
        await upload_bundles(loaded, store)
        async with session_scope() as session:
            problem, created_version = await upsert_problem(session, loaded)
        logger.info(
            "seeded %s (%s, version %d%s)",
            problem.slug,
            problem.status,
            loaded.manifest.version,
            ", new" if created_version else "",
        )
        seeded += 1
    return seeded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed Algovio problem content (idempotent).")
    parser.add_argument("slugs", nargs="*", help="problem slugs to seed; default: all")
    args = parser.parse_args(argv)

    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper(), format="%(levelname)-7s %(message)s")

    try:
        count = asyncio.run(seed(settings, args.slugs))
    except ProblemContentError as exc:
        logger.error("invalid problem content: %s", exc)
        return 2
    except ObjectStorageError as exc:
        logger.error("object storage is unavailable: %s", exc)
        return 3

    logger.info("done: %d problem(s) seeded", count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
