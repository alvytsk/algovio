"""initial schema

Problems, versions, submissions, executions and the transactional outbox.

Revision ID: 0001_initial
Revises:
Create Date: 2026-07-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Same variant the models use: JSONB on PostgreSQL, plain JSON elsewhere so the
# test suite can run this migration against SQLite.
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB, "postgresql")


def upgrade() -> None:
    op.create_table(
        "problems",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("topics", JSON_TYPE, nullable=False),
        sa.Column("patterns", JSON_TYPE, nullable=False),
        sa.Column("examples", JSON_TYPE, nullable=False),
        sa.Column("constraints", JSON_TYPE, nullable=False),
        # The foreign key to problem_versions is added after that table exists.
        sa.Column("current_version_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_problems")),
    )
    op.create_index(op.f("ix_problems_slug"), "problems", ["slug"], unique=True)

    op.create_table(
        "problem_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("problem_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("entrypoint", JSON_TYPE, nullable=False),
        sa.Column("signature", sa.String(length=400), nullable=False),
        sa.Column("starter_code", sa.Text(), nullable=False),
        sa.Column("runtime_id", sa.String(length=64), nullable=False),
        sa.Column("harness_version", sa.String(length=64), nullable=False),
        sa.Column("checker", sa.String(length=64), nullable=False),
        sa.Column("limits", JSON_TYPE, nullable=False),
        sa.Column("test_bundle_ref", sa.String(length=400), nullable=False),
        sa.Column("public_test_bundle_ref", sa.String(length=400), nullable=False),
        sa.Column("public_test_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["problem_id"],
            ["problems.id"],
            name=op.f("fk_problem_versions_problem_id_problems"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_problem_versions")),
        sa.UniqueConstraint(
            "problem_id", "version", name=op.f("uq_problem_versions_problem_id_version")
        ),
    )

    # problems.current_version_id -> problem_versions.id closes a cycle, so the
    # constraint is added after both tables exist. SQLite cannot ALTER TABLE to
    # add a constraint; the test suite runs this migration on SQLite purely to
    # check that the schema matches the models, and does not need the
    # constraint to do that.
    if op.get_bind().dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_problems_current_version",
            "problems",
            "problem_versions",
            ["current_version_id"],
            ["id"],
        )

    op.create_table(
        "submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        # Nullable until authentication lands; see ADR-0001.
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("problem_id", sa.Uuid(), nullable=False),
        sa.Column("problem_version_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("source_code", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("verdict", sa.String(length=32), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["problem_id"],
            ["problems.id"],
            name=op.f("fk_submissions_problem_id_problems"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["problem_version_id"],
            ["problem_versions.id"],
            name=op.f("fk_submissions_problem_version_id_problem_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_submissions")),
    )
    op.create_index(op.f("ix_submissions_user_id"), "submissions", ["user_id"])
    op.create_index(
        "ix_submissions_problem_id_created_at", "submissions", ["problem_id", "created_at"]
    )

    op.create_table(
        "executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("runtime_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("verdict", sa.String(length=32), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("wall_time_ms", sa.Integer(), nullable=True),
        sa.Column("cpu_time_ms", sa.Integer(), nullable=True),
        sa.Column("memory_bytes", sa.Integer(), nullable=True),
        sa.Column("tests_total", sa.Integer(), nullable=False),
        sa.Column("tests_passed", sa.Integer(), nullable=False),
        sa.Column("stdout_preview", sa.Text(), nullable=False),
        sa.Column("stderr_preview", sa.Text(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("cases", JSON_TYPE, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["submissions.id"],
            name=op.f("fk_executions_submission_id_submissions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_executions")),
        # The idempotency key: one row per (execution, attempt).
        sa.UniqueConstraint(
            "submission_id",
            "attempt_number",
            name=op.f("uq_executions_submission_id_attempt_number"),
        ),
    )
    op.create_index(op.f("ix_executions_submission_id"), "executions", ["submission_id"])
    op.create_index(op.f("ix_executions_status"), "executions", ["status"])

    op.create_table(
        "execution_outbox_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["executions.id"],
            name=op.f("fk_execution_outbox_events_execution_id_executions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_execution_outbox_events")),
    )
    op.create_index(
        op.f("ix_execution_outbox_events_execution_id"),
        "execution_outbox_events",
        ["execution_id"],
    )
    # The relay's hot query: unpublished events, oldest first.
    op.create_index(
        "ix_execution_outbox_events_published_at_created_at",
        "execution_outbox_events",
        ["published_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("execution_outbox_events")
    op.drop_table("executions")
    op.drop_table("submissions")
    # Break the circular reference before dropping the table it points at.
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint("fk_problems_current_version", "problems", type_="foreignkey")
    op.drop_table("problem_versions")
    op.drop_table("problems")
