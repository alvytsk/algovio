"""Execution and transactional outbox tables."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from algovio_contracts import ExecutionStatus, Verdict
from app.infrastructure.database.base import (
    Base,
    JsonColumn,
    StrEnumType,
    TimestampColumn,
    TimestampMixin,
)
from app.modules.submissions.models import Submission


class Execution(Base, TimestampMixin):
    """One attempt to execute a submission in a sandbox.

    ``(submission_id, attempt_number)`` is unique: a retry is a new row, and a
    redelivered job for an existing row can be recognised and ignored.
    """

    __tablename__ = "executions"
    __table_args__ = (UniqueConstraint("submission_id", "attempt_number"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    submission_id: Mapped[UUID] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE"), index=True
    )
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    runtime_id: Mapped[str] = mapped_column(String(64))

    status: Mapped[ExecutionStatus] = mapped_column(
        StrEnumType(ExecutionStatus, 16), default=ExecutionStatus.PENDING, index=True
    )
    verdict: Mapped[Verdict | None] = mapped_column(StrEnumType(Verdict, 32), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(TimestampColumn, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(TimestampColumn, nullable=True)

    wall_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cpu_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    tests_total: Mapped[int] = mapped_column(Integer, default=0)
    tests_passed: Mapped[int] = mapped_column(Integer, default=0)

    stdout_preview: Mapped[str] = mapped_column(Text, default="")
    stderr_preview: Mapped[str] = mapped_column(Text, default="")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    cases: Mapped[list[Any]] = mapped_column(JsonColumn, default=list)
    """Per-case results. Small by construction — the harness caps previews, and
    large artefacts belong in object storage, not in a row."""

    submission: Mapped[Submission] = relationship(lazy="joined")

    @property
    def idempotency_key(self) -> str:
        return f"{self.id}:{self.attempt_number}"


class ExecutionOutboxEvent(Base):
    """A job to publish, written in the same transaction as its execution.

    This is the whole point of the outbox: the API commits the submission, the
    execution and the intent to run it atomically. Either all three exist or
    none do, so there is no window in which a submission is accepted but never
    scheduled.
    """

    __tablename__ = "execution_outbox_events"
    __table_args__ = (
        # The relay's hot query: unpublished events, oldest first.
        Index("ix_execution_outbox_events_published_at_created_at", "published_at", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    execution_id: Mapped[UUID] = mapped_column(
        ForeignKey("executions.id", ondelete="CASCADE"), index=True
    )
    execution: Mapped[Execution] = relationship(lazy="raise")
    """Never loaded — declared so the unit of work knows the event depends on
    its execution and inserts the two in that order. SQLAlchemy derives flush
    ordering from relationships, not from `ForeignKey` columns, so without this
    the event is written first and PostgreSQL rejects it."""

    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JsonColumn)

    created_at: Mapped[datetime] = mapped_column(TimestampColumn, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(TimestampColumn, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
