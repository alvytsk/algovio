"""per-language solutions

Move per-language execution config out of problem_versions and into
problem_version_solutions.

Revision ID: 0002_per_language_solutions
Revises: 0001_initial
Create Date: 2026-07-28
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_per_language_solutions"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB, "postgresql")

MOVED_COLUMNS = ("entrypoint", "signature", "starter_code", "runtime_id", "harness_version")


def upgrade() -> None:
    op.create_table(
        "problem_version_solutions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("problem_version_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("runtime_id", sa.String(length=64), nullable=False),
        sa.Column("harness_version", sa.String(length=64), nullable=False),
        sa.Column("entrypoint", JSON_TYPE, nullable=False),
        sa.Column("signature", sa.String(length=400), nullable=False),
        sa.Column("starter_code", sa.Text(), nullable=False),
        sa.Column("limits_override", JSON_TYPE, nullable=True),
        sa.ForeignKeyConstraint(
            ["problem_version_id"],
            ["problem_versions.id"],
            name=op.f("fk_problem_version_solutions_problem_version_id_problem_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_problem_version_solutions")),
        sa.UniqueConstraint(
            "problem_version_id",
            "language",
            name=op.f("uq_problem_version_solutions_problem_version_id_language"),
        ),
    )
    op.create_index(
        "ix_pvs_language", "problem_version_solutions", ["language", "problem_version_id"]
    )

    # Backfill through Python rather than a JSON SQL expression: the migration
    # tests run on SQLite and a PostgreSQL-specific expression would break them.
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, entrypoint, signature, starter_code, runtime_id, harness_version "
            "FROM problem_versions"
        )
    ).fetchall()
    for row in rows:
        entrypoint = (
            row.entrypoint if isinstance(row.entrypoint, dict) else json.loads(row.entrypoint)
        )
        # v1 content predates positional invocation; the Python harness binds
        # by keyword, so an empty params list is correct for migrated rows.
        entrypoint.setdefault("params", [])
        connection.execute(
            sa.text(
                "INSERT INTO problem_version_solutions (id, problem_version_id, language, "
                "runtime_id, harness_version, entrypoint, signature, starter_code, limits_override) "
                "VALUES (:id, :version_id, 'python', :runtime_id, :harness_version, :entrypoint, "
                ":signature, :starter_code, NULL)"
            ),
            {
                "id": str(uuid4()),
                "version_id": str(row.id),
                "runtime_id": row.runtime_id,
                "harness_version": row.harness_version,
                "entrypoint": json.dumps(entrypoint),
                "signature": row.signature,
                "starter_code": row.starter_code,
            },
        )

    with op.batch_alter_table("problem_versions") as batch:
        for column in MOVED_COLUMNS:
            batch.drop_column(column)


def downgrade() -> None:
    """Reverse the schema. Supported only before the first TypeScript submission.

    Reversing the schema is not by itself an application rollback: v1 code
    cannot deserialise a TypeScript submission, and current_version_id still
    points at a v2-shaped bundle in object storage. A real rollback must also
    run the v1 seed artifact to repoint problems at their retained v1 versions.
    """
    connection = op.get_bind()

    typescript = connection.execute(
        sa.text("SELECT COUNT(*) FROM submissions WHERE language = 'typescript'")
    ).scalar_one()
    if typescript:
        raise RuntimeError(
            f"cannot downgrade: {typescript} typescript submission(s) exist and v1 code "
            f"cannot deserialise them. Rollback is supported only before the first "
            f"TypeScript submission; after that it needs a compatibility release."
        )

    orphans = connection.execute(
        sa.text(
            "SELECT pv.id FROM problem_versions pv WHERE NOT EXISTS ("
            "  SELECT 1 FROM problem_version_solutions s "
            "  WHERE s.problem_version_id = pv.id AND s.language = 'python')"
        )
    ).fetchall()
    if orphans:
        raise RuntimeError(
            f"cannot downgrade: {len(orphans)} problem version(s) have no python solution "
            f"and cannot be represented in the v1 schema: {[str(o.id) for o in orphans]}"
        )

    with op.batch_alter_table("problem_versions") as batch:
        batch.add_column(sa.Column("entrypoint", JSON_TYPE, nullable=True))
        batch.add_column(sa.Column("signature", sa.String(length=400), nullable=True))
        batch.add_column(sa.Column("starter_code", sa.Text(), nullable=True))
        batch.add_column(sa.Column("runtime_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("harness_version", sa.String(length=64), nullable=True))

    connection.execute(
        sa.text(
            "UPDATE problem_versions SET "
            "  entrypoint = (SELECT s.entrypoint FROM problem_version_solutions s "
            "                WHERE s.problem_version_id = problem_versions.id "
            "                  AND s.language = 'python'), "
            "  signature = (SELECT s.signature FROM problem_version_solutions s "
            "               WHERE s.problem_version_id = problem_versions.id "
            "                 AND s.language = 'python'), "
            "  starter_code = (SELECT s.starter_code FROM problem_version_solutions s "
            "                  WHERE s.problem_version_id = problem_versions.id "
            "                    AND s.language = 'python'), "
            "  runtime_id = (SELECT s.runtime_id FROM problem_version_solutions s "
            "                WHERE s.problem_version_id = problem_versions.id "
            "                  AND s.language = 'python'), "
            "  harness_version = (SELECT s.harness_version FROM problem_version_solutions s "
            "                     WHERE s.problem_version_id = problem_versions.id "
            "                       AND s.language = 'python')"
        )
    )

    with op.batch_alter_table("problem_versions") as batch:
        for column in MOVED_COLUMNS:
            batch.alter_column(column, nullable=False)

    op.drop_index("ix_pvs_language", table_name="problem_version_solutions")
    op.drop_table("problem_version_solutions")
