"""Submission table."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from algovio_contracts import ExecutionMode, ExecutionStatus, Language, Verdict
from app.infrastructure.database.base import (
    Base,
    StrEnumType,
    TimestampColumn,
    TimestampMixin,
)
from app.modules.problems.models import Problem, ProblemVersion


class Submission(Base, TimestampMixin):
    """One attempt by a user to run or submit a solution."""

    __tablename__ = "submissions"
    __table_args__ = (Index("ix_submissions_problem_id_created_at", "problem_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    user_id: Mapped[UUID | None] = mapped_column(nullable=True, index=True)
    """Nullable until authentication exists.

    Present from day one so introducing JWT auth is a backfill and a NOT NULL
    constraint, not a table rewrite. See ADR-0001.
    """

    problem_id: Mapped[UUID] = mapped_column(ForeignKey("problems.id", ondelete="CASCADE"))
    problem_version_id: Mapped[UUID] = mapped_column(ForeignKey("problem_versions.id"))

    language: Mapped[Language] = mapped_column(StrEnumType(Language, 16))
    source_code: Mapped[str] = mapped_column(Text)
    mode: Mapped[ExecutionMode] = mapped_column(StrEnumType(ExecutionMode, 16))

    status: Mapped[ExecutionStatus] = mapped_column(
        StrEnumType(ExecutionStatus, 16), default=ExecutionStatus.PENDING
    )
    verdict: Mapped[Verdict | None] = mapped_column(StrEnumType(Verdict, 32), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(TimestampColumn, nullable=True)

    problem: Mapped[Problem] = relationship(lazy="joined")
    problem_version: Mapped[ProblemVersion] = relationship(lazy="joined")
