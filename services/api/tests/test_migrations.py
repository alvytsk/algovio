"""The Alembic migration must describe the same schema as the models.

Hand-written migrations drift from models silently, and the failure only shows
up in production. This runs the migration on a scratch database and compares
the result to `Base.metadata`.

It runs on SQLite, so it verifies *names* — tables, columns, nullability — not
PostgreSQL-specific types. That is the drift that actually happens.
"""

from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.config import Settings
from app.models import Base

API_ROOT = Path(__file__).resolve().parents[1]


def _alembic_config() -> Config:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    return config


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
