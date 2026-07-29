"""Fixtures shared by the API and dispatcher suites.

They live at the repository root because both `services/api/tests` and
`services/dispatcher/tests` need them, and pytest only allows fixture plugins
to be declared in the root conftest.

The suite runs against SQLite (aiosqlite) on a temporary file rather than
PostgreSQL, so `make test` works before `docker compose up`. The models use
portable column types (`sa.Uuid`, `JSON` with a JSONB variant) precisely so
this is possible. Anything genuinely PostgreSQL-specific — `FOR UPDATE SKIP
LOCKED` in the outbox relay — is guarded by a dialect check and exercised
against PostgreSQL in the compose stack.

Each test gets its own empty database file; there is no shared state to leak.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import ExecutionMode, Language
from algovio_problem_schema import LoadedProblem, load_problem
from app.config import Settings, get_settings
from app.infrastructure.database import session as session_module
from app.infrastructure.redis.events import InMemoryEventBus
from app.main import create_app
from app.models import Base
from app.modules.problems.models import Problem, ProblemVersion, ProblemVersionSolution

REPO_ROOT = Path(__file__).resolve().parent
TWO_SUM_DIR = REPO_ROOT / "content" / "problems" / "two-sum"


def _reset_caches() -> None:
    """Drop the process-wide settings/engine caches between tests."""
    get_settings.cache_clear()
    session_module.get_engine.cache_clear()
    session_module.get_sessionmaker.cache_clear()


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    """Real `Settings`, built from the environment like in production."""
    database_path = tmp_path / "algovio-test.sqlite"
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{database_path}")
    monkeypatch.setenv("DATABASE_SYNC_URL", f"sqlite:///{database_path}")
    # No Redis in the test suite: the SSE stream falls back to polling, which
    # is exactly the degraded path we want covered anyway.
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setenv("SSE_POLL_INTERVAL_MS", "20")
    monkeypatch.setenv("SSE_HEARTBEAT_SECONDS", "0.05")
    monkeypatch.setenv("SSE_MAX_DURATION_SECONDS", "5")

    _reset_caches()
    yield get_settings()
    _reset_caches()


@pytest.fixture
async def database(settings: Settings) -> AsyncIterator[None]:
    engine = session_module.get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture
async def session(database: None) -> AsyncIterator[AsyncSession]:
    async with session_module.get_sessionmaker()() as db_session:
        yield db_session


async def _seed(loaded: LoadedProblem, slug: str | None = None) -> Problem:
    """Write a loaded problem through the model layer.

    Not the seed command: that also uploads bundles to object storage, and
    these tests have no Garage.
    """
    manifest = loaded.manifest
    slug = slug or manifest.slug

    async with session_module.get_sessionmaker()() as db_session:
        problem = Problem(
            id=uuid.uuid4(),
            slug=slug,
            title=manifest.title,
            statement=loaded.statement,
            difficulty=manifest.difficulty,
            status=manifest.status,
            topics=list(manifest.topics),
            patterns=list(manifest.patterns),
            examples=[example.model_dump(by_alias=True) for example in manifest.examples],
            constraints=list(manifest.constraints),
        )
        db_session.add(problem)
        await db_session.flush()

        version = ProblemVersion(
            id=uuid.uuid4(),
            problem_id=problem.id,
            version=manifest.version,
            checker=manifest.checker,
            limits=manifest.limits.model_dump(by_alias=True),
            test_bundle_ref=loaded.bundle_ref(ExecutionMode.SUBMIT),
            public_test_bundle_ref=loaded.bundle_ref(ExecutionMode.RUN),
            public_test_count=len(loaded.public_bundle.cases),
        )
        db_session.add(version)
        await db_session.flush()

        for language, solution in loaded.solutions.items():
            db_session.add(
                ProblemVersionSolution(
                    id=uuid.uuid4(),
                    problem_version_id=version.id,
                    language=language,
                    runtime_id=solution.manifest.runtime,
                    harness_version=solution.manifest.harness,
                    entrypoint=solution.manifest.entrypoint.model_dump(by_alias=True),
                    signature=solution.manifest.signature,
                    starter_code=solution.starter_code,
                    limits_override=(
                        solution.manifest.limits.model_dump(by_alias=True, exclude_none=True)
                        if solution.manifest.limits
                        else None
                    ),
                )
            )
        await db_session.flush()
        problem.current_version_id = version.id
        await db_session.commit()
        await db_session.refresh(problem)
        return problem


@pytest.fixture
async def seeded_problem(database: None) -> Problem:
    """The Two Sum problem, straight from `content/problems/two-sum`."""
    return await _seed(load_problem(TWO_SUM_DIR))


@pytest.fixture
async def seeded_python_only_problem(
    database: None,
    loaded_two_sum: LoadedProblem,
    drop_solution: Callable[[LoadedProblem, Language], LoadedProblem],
) -> Problem:
    """A problem that declares Python and nothing else.

    Two Sum with its TypeScript solution dropped, so a request for a language
    the problem does not offer has something real to be refused against.
    """
    python_only = drop_solution(loaded_two_sum, Language.TYPESCRIPT)
    return await _seed(python_only, slug="python-only")


@pytest.fixture
async def client(settings: Settings, database: None) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.state.settings = settings
    app.state.event_bus = InMemoryEventBus()
    app.state.bundle_store = None  # the HTTP surface never reads bundles

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client


@pytest.fixture
def reference_solution() -> str:
    return (TWO_SUM_DIR / "reference.py").read_text(encoding="utf-8")


@pytest.fixture
def loaded_two_sum() -> LoadedProblem:
    return load_problem(TWO_SUM_DIR)


# The seed tests need content that differs from `content/problems/two-sum` in
# exactly one execution-affecting way. Editing files on disk would make those
# tests order-dependent, so they copy the loaded value instead.


@pytest.fixture
def mutate_solution() -> Callable[..., LoadedProblem]:
    """Copy a loaded problem with one field of one solution changed."""

    def factory(
        loaded: LoadedProblem,
        language: Language,
        *,
        starter_code: str | None = None,
        **manifest_changes: object,
    ) -> LoadedProblem:
        solution = loaded.solutions[language]
        replaced = replace(
            solution,
            manifest=(
                solution.manifest.model_copy(update=manifest_changes)
                if manifest_changes
                else solution.manifest
            ),
            starter_code=solution.starter_code if starter_code is None else starter_code,
        )
        return replace(loaded, solutions={**loaded.solutions, language: replaced})

    return factory


@pytest.fixture
def drop_solution() -> Callable[[LoadedProblem, Language], LoadedProblem]:
    def factory(loaded: LoadedProblem, language: Language) -> LoadedProblem:
        remaining = {k: v for k, v in loaded.solutions.items() if k is not language}
        return replace(loaded, solutions=remaining)

    return factory


@pytest.fixture
def mutate_limits() -> Callable[..., LoadedProblem]:
    """Change the problem's *baseline* limits, which every solution inherits."""

    def factory(loaded: LoadedProblem, **changes: int) -> LoadedProblem:
        manifest = loaded.manifest.model_copy(
            update={"limits": loaded.manifest.limits.model_copy(update=changes)}
        )
        return replace(loaded, manifest=manifest)

    return factory
