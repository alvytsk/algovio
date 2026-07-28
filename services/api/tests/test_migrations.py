"""The Alembic migration must describe the same schema as the models.

Hand-written migrations drift from models silently, and the failure only shows
up in production. This runs the migration on a scratch database and compares
the result to `Base.metadata`.

It runs on SQLite, so it verifies *names* — tables, columns, nullability — not
PostgreSQL-specific types. That is the drift that actually happens.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, text

from app.config import Settings
from app.models import Base

API_ROOT = Path(__file__).resolve().parents[1]


def _alembic_config() -> Config:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    return config


@pytest.fixture
def alembic_config(settings: Settings) -> Config:
    """Alembic pointed at this test's scratch database.

    `alembic/env.py` injects the same URL from `Settings`; setting it here too
    means a test can build an engine from the config without first running a
    command.
    """
    config = _alembic_config()
    config.set_main_option("sqlalchemy.url", settings.database_sync_url)
    return config


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    scratch = sa.create_engine(settings.database_sync_url)
    try:
        yield scratch
    finally:
        scratch.dispose()


def test_migration_creates_the_schema_the_models_expect(settings: Settings) -> None:
    command.upgrade(_alembic_config(), "head")

    engine = sa.create_engine(settings.database_sync_url)
    try:
        inspector = sa.inspect(engine)
        migrated_tables = set(inspector.get_table_names()) - {"alembic_version"}
        expected_tables = set(Base.metadata.tables)
        assert migrated_tables == expected_tables

        for table_name in sorted(expected_tables):
            migrated_columns = {
                column["name"]: column for column in inspector.get_columns(table_name)
            }
            expected_columns = Base.metadata.tables[table_name].columns

            assert set(migrated_columns) == {column.name for column in expected_columns}, table_name

            for column in expected_columns:
                assert migrated_columns[column.name]["nullable"] == column.nullable, (
                    f"{table_name}.{column.name} nullability differs"
                )
    finally:
        engine.dispose()


def test_migration_downgrades_cleanly(settings: Settings) -> None:
    config = _alembic_config()
    command.upgrade(config, "head")
    command.downgrade(config, "base")

    engine = sa.create_engine(settings.database_sync_url)
    try:
        remaining = set(sa.inspect(engine).get_table_names()) - {"alembic_version"}
        assert remaining == set()
    finally:
        engine.dispose()


def _insert_problem_and_version(connection: Connection, problem_id: UUID, version_id: UUID) -> None:
    connection.execute(
        text(
            "INSERT INTO problems (id, slug, title, statement, difficulty, status, topics, "
            "patterns, examples, constraints, created_at, updated_at) VALUES "
            "(:id, :slug, 'P', 's', 'easy', 'published', '[]', '[]', '[]', '[]', "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {"id": str(problem_id), "slug": f"p-{str(problem_id)[:8]}"},
    )
    connection.execute(
        text(
            "INSERT INTO problem_versions (id, problem_id, version, checker, limits, "
            "test_bundle_ref, public_test_bundle_ref, public_test_count, created_at) VALUES "
            "(:id, :problem_id, 1, 'exact', '{}', 'h', 'p', 1, CURRENT_TIMESTAMP)"
        ),
        {"id": str(version_id), "problem_id": str(problem_id)},
    )


def _insert_solution(connection: Connection, version_id: UUID, language: str) -> None:
    connection.execute(
        text(
            "INSERT INTO problem_version_solutions (id, problem_version_id, language, runtime_id, "
            "harness_version, entrypoint, signature, starter_code, limits_override) VALUES "
            "(:id, :version_id, :language, 'r-v1', 'h-v1', :entrypoint, 'sig', 'code', NULL)"
        ),
        {
            "id": str(uuid4()),
            "version_id": str(version_id),
            "language": language,
            "entrypoint": json.dumps({"class": "Solution", "method": "solve", "params": []}),
        },
    )


def _insert_typescript_submission(engine: Engine) -> None:
    """A submission v1 code could not deserialise: its Language enum has no
    'typescript' member."""
    problem_id, version_id = uuid4(), uuid4()
    with engine.begin() as connection:
        _insert_problem_and_version(connection, problem_id, version_id)
        _insert_solution(connection, version_id, "python")
        _insert_solution(connection, version_id, "typescript")
        connection.execute(
            text(
                "INSERT INTO submissions (id, problem_id, problem_version_id, language, "
                "source_code, mode, status, created_at, updated_at) VALUES "
                "(:id, :problem_id, :version_id, 'typescript', 'x', 'submit', 'completed', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {
                "id": str(uuid4()),
                "problem_id": str(problem_id),
                "version_id": str(version_id),
            },
        )


def _insert_typescript_only_version(engine: Engine) -> None:
    """A version the v1 schema cannot represent: no python row to back-fill from."""
    problem_id, version_id = uuid4(), uuid4()
    with engine.begin() as connection:
        _insert_problem_and_version(connection, problem_id, version_id)
        _insert_solution(connection, version_id, "typescript")


def test_0002_moves_execution_config_into_solution_rows(
    alembic_config: Config, engine: Engine
) -> None:
    """The upgrade must preserve existing Python config, not discard it."""
    command.upgrade(alembic_config, "0001_initial")
    problem_id, version_id = uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO problems (id, slug, title, statement, difficulty, status, "
                "topics, patterns, examples, constraints, created_at, updated_at) VALUES "
                "(:id, 'p', 'P', 's', 'easy', 'published', '[]', '[]', '[]', '[]', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": str(problem_id)},
        )
        connection.execute(
            text(
                "INSERT INTO problem_versions (id, problem_id, version, entrypoint, signature, "
                "starter_code, runtime_id, harness_version, checker, limits, test_bundle_ref, "
                "public_test_bundle_ref, public_test_count, created_at) VALUES "
                "(:id, :problem_id, 1, :entrypoint, 'sig', 'code', 'python-3.13-v1', "
                "'python-function-v1', 'exact', '{}', 'h', 'p', 1, CURRENT_TIMESTAMP)"
            ),
            {
                "id": str(version_id),
                "problem_id": str(problem_id),
                "entrypoint": '{"class": "Solution", "method": "solve"}',
            },
        )

    command.upgrade(alembic_config, "0002_per_language_solutions")

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT language, runtime_id, harness_version, signature, starter_code, entrypoint "
                "FROM problem_version_solutions WHERE problem_version_id = :id"
            ),
            {"id": str(version_id)},
        ).one()
    assert row.language == "python"
    assert row.runtime_id == "python-3.13-v1"
    assert row.starter_code == "code"
    assert json.loads(row.entrypoint)["params"] == []


def test_0002_downgrade_refuses_when_typescript_submissions_exist(
    alembic_config: Config, engine: Engine
) -> None:
    """Reversing the schema is not an application rollback once v2 has traffic."""
    command.upgrade(alembic_config, "0002_per_language_solutions")
    _insert_typescript_submission(engine)

    with pytest.raises(RuntimeError, match="typescript"):
        command.downgrade(alembic_config, "0001_initial")


def test_0002_downgrade_refuses_a_version_without_a_python_row(
    alembic_config: Config, engine: Engine
) -> None:
    command.upgrade(alembic_config, "0002_per_language_solutions")
    _insert_typescript_only_version(engine)

    with pytest.raises(RuntimeError, match="no python solution"):
        command.downgrade(alembic_config, "0001_initial")
