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
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import ExecutionMode, ProblemStatus
from algovio_problem_schema import LoadedProblem, ProblemContentError, load_problem
from app.config import Settings, get_settings
from app.infrastructure.database.session import session_scope
from app.infrastructure.storage.s3 import ObjectStorage, ObjectStorageError, TestBundleStore
from app.modules.problems.models import Problem, ProblemVersion, ProblemVersionSolution

logger = logging.getLogger("algovio.seed")


class SnapshotConflictError(ProblemContentError):
    """A published problem version was changed without bumping its version."""


def discover(content_dir: Path, slugs: list[str]) -> list[Path]:
    if slugs:
        directories = [content_dir / slug for slug in slugs]
        missing = [str(d) for d in directories if not d.is_dir()]
        if missing:
            raise ProblemContentError(f"no such problem directory: {', '.join(missing)}")
        return directories
    return sorted(d for d in content_dir.iterdir() if d.is_dir() and (d / "problem.yaml").is_file())


async def upload_bundles(problem: LoadedProblem, store: TestBundleStore, *, force: bool) -> None:
    """Write both bundles to object storage.

    The hidden bundle only ever exists here and in the dispatcher's memory: it
    is never served by the REST API and never reaches the frontend.

    A versioned key is immutable: comparing as validated `TestBundle` values
    rather than raw bytes means a harmless serialisation difference does not
    read as a conflict.
    """
    for mode in (ExecutionMode.RUN, ExecutionMode.SUBMIT):
        ref = problem.bundle_ref(mode)
        bundle = problem.bundle_for(mode)
        if not force:
            stored = await store.get_if_exists(ref)
            if stored is not None and stored != bundle:
                raise SnapshotConflictError(
                    f"{ref} already exists with different content. Bump `version:` in "
                    f"problem.yaml instead of mutating a published version, or pass "
                    f"--force (local environment only)."
                )
        await store.put(ref, bundle)
        logger.info("uploaded %s (%d cases)", ref, len(bundle.cases))


def _stored_snapshot(version: ProblemVersion) -> dict[str, Any]:
    """Everything about a stored version that affects execution."""
    return {
        "checker": str(version.checker),
        "limits": version.limits,
        "public_test_count": version.public_test_count,
        "test_bundle_ref": version.test_bundle_ref,
        "public_test_bundle_ref": version.public_test_bundle_ref,
        "solutions": {
            str(s.language): {
                "runtime_id": s.runtime_id,
                "harness_version": s.harness_version,
                "entrypoint": s.entrypoint,
                "signature": s.signature,
                "starter_code": s.starter_code,
                "limits_override": s.limits_override,
            }
            for s in version.solutions
        },
    }


def _loaded_snapshot(loaded: LoadedProblem) -> dict[str, Any]:
    """The same shape, built from content on disk."""
    manifest = loaded.manifest
    return {
        "checker": str(manifest.checker),
        "limits": manifest.limits.model_dump(by_alias=True),
        "public_test_count": len(loaded.public_bundle.cases),
        "test_bundle_ref": loaded.bundle_ref(ExecutionMode.SUBMIT),
        "public_test_bundle_ref": loaded.bundle_ref(ExecutionMode.RUN),
        "solutions": {
            str(language): {
                "runtime_id": solution.manifest.runtime,
                "harness_version": solution.manifest.harness,
                "entrypoint": solution.manifest.entrypoint.model_dump(by_alias=True),
                "signature": solution.manifest.signature,
                "starter_code": solution.starter_code,
                "limits_override": (
                    solution.manifest.limits.model_dump(by_alias=True, exclude_none=True)
                    if solution.manifest.limits
                    else None
                ),
            }
            for language, solution in loaded.solutions.items()
        },
    }


def _describe_difference(stored: dict[str, Any], loaded: dict[str, Any]) -> str:
    """A message naming what changed, so the author knows what to bump for."""
    changed = [key for key in loaded if key != "solutions" and stored.get(key) != loaded[key]]
    stored_langs, loaded_langs = set(stored["solutions"]), set(loaded["solutions"])
    changed.extend(f"added {language}" for language in sorted(loaded_langs - stored_langs))
    changed.extend(f"removed {language}" for language in sorted(stored_langs - loaded_langs))
    changed.extend(
        f"changed {language}"
        for language in sorted(stored_langs & loaded_langs)
        if stored["solutions"][language] != loaded["solutions"][language]
    )
    return ", ".join(changed)


async def upsert_problem(
    session: AsyncSession, loaded: LoadedProblem, *, force: bool = False
) -> tuple[Problem, bool]:
    """Create or update the problem row, its version and its solution rows.

    A stored version is an immutable execution snapshot: runtime, harness,
    entrypoint, signature, starter, limits and the set of languages all affect
    how a submission runs, so changing any of them requires a new version.
    """
    manifest = loaded.manifest
    existing = (
        (await session.scalars(select(Problem).where(Problem.slug == manifest.slug)))
        .unique()
        .one_or_none()
    )

    stored_version = None
    if existing is not None:
        stored_version = (
            await session.scalars(
                select(ProblemVersion).where(
                    ProblemVersion.problem_id == existing.id,
                    ProblemVersion.version == manifest.version,
                )
            )
        ).one_or_none()

    # Compare before touching anything: a half-applied change that then hits a
    # conflict would leave a snapshot that is neither the old nor the new one.
    if stored_version is not None and not force:
        difference = _describe_difference(
            _stored_snapshot(stored_version), _loaded_snapshot(loaded)
        )
        if difference:
            raise SnapshotConflictError(
                f"{manifest.slug} v{manifest.version} is already published and differs "
                f"({difference}). Bump `version:` in problem.yaml instead of mutating a "
                f"published version, or pass --force (local environment only)."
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

    version = stored_version
    created_version = version is None
    if version is None:
        version = ProblemVersion(id=uuid4(), problem_id=problem.id, version=manifest.version)
        # Populate the collection while the object is still pending: reading it
        # after the flush below would need a lazy load, and an async session
        # refuses the implicit IO that takes. A stored version arrives with its
        # solutions already eager-loaded.
        version.solutions = []
        session.add(version)

    version.checker = manifest.checker
    version.limits = manifest.limits.model_dump(by_alias=True)
    version.test_bundle_ref = loaded.bundle_ref(ExecutionMode.SUBMIT)
    version.public_test_bundle_ref = loaded.bundle_ref(ExecutionMode.RUN)
    version.public_test_count = len(loaded.public_bundle.cases)
    await session.flush()

    by_language = {s.language: s for s in version.solutions}
    for language, solution in loaded.solutions.items():
        row = by_language.pop(language, None)
        if row is None:
            row = ProblemVersionSolution(id=uuid4(), language=language)
            version.solutions.append(row)
        row.runtime_id = solution.manifest.runtime
        row.harness_version = solution.manifest.harness
        row.entrypoint = solution.manifest.entrypoint.model_dump(by_alias=True)
        row.signature = solution.manifest.signature
        row.starter_code = solution.starter_code
        row.limits_override = (
            solution.manifest.limits.model_dump(by_alias=True, exclude_none=True)
            if solution.manifest.limits
            else None
        )
    # Detaching from the collection is what deletes the row: `delete-orphan`
    # turns a removal into a DELETE, and keeps the in-memory collection
    # consistent with what the flush writes.
    for orphan in by_language.values():
        version.solutions.remove(orphan)
    await session.flush()

    if manifest.status is ProblemStatus.PUBLISHED:
        problem.current_version_id = version.id
    await session.flush()
    return problem, created_version


async def seed(settings: Settings, slugs: list[str], *, force: bool = False) -> int:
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
        await upload_bundles(loaded, store, force=force)
        async with session_scope() as session:
            problem, created_version = await upsert_problem(session, loaded, force=force)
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
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an already-published version instead of refusing (local only)",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper(), format="%(levelname)-7s %(message)s")

    if args.force and settings.environment != "local":
        parser.error(
            f"--force overwrites a published version and is only allowed when "
            f"environment=local (this is {settings.environment})"
        )

    try:
        count = asyncio.run(seed(settings, args.slugs, force=args.force))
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
