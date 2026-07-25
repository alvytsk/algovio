"""Problem and ProblemVersion tables."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from algovio_contracts import Difficulty, ProblemStatus
from app.infrastructure.database.base import (
    Base,
    JsonColumn,
    StrEnumType,
    TimestampColumn,
    TimestampMixin,
)


class Problem(Base, TimestampMixin):
    """A problem, independent of the version of its tests and limits."""

    __tablename__ = "problems"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    statement: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[Difficulty] = mapped_column(StrEnumType(Difficulty, 16))
    status: Mapped[ProblemStatus] = mapped_column(
        StrEnumType(ProblemStatus, 16), default=ProblemStatus.DRAFT
    )

    topics: Mapped[list[str]] = mapped_column(JsonColumn, default=list)
    patterns: Mapped[list[str]] = mapped_column(JsonColumn, default=list)
    examples: Mapped[list[Any]] = mapped_column(JsonColumn, default=list)
    constraints: Mapped[list[str]] = mapped_column(JsonColumn, default=list)

    current_version_id: Mapped[UUID | None] = mapped_column(
        # `use_alter` breaks the circular dependency with problem_versions:
        # a version points at its problem, and a problem points at its current
        # version. Alembic emits the constraint after both tables exist.
        ForeignKey("problem_versions.id", use_alter=True, name="fk_problems_current_version"),
        nullable=True,
    )

    versions: Mapped[list[ProblemVersion]] = relationship(
        back_populates="problem",
        foreign_keys="ProblemVersion.problem_id",
        cascade="all, delete-orphan",
        order_by="ProblemVersion.version",
    )
    current_version: Mapped[ProblemVersion | None] = relationship(
        foreign_keys=[current_version_id],
        post_update=True,
        lazy="joined",
    )

    @property
    def is_available(self) -> bool:
        """Whether the problem can actually be executed against right now."""
        return self.status is ProblemStatus.PUBLISHED and self.current_version_id is not None


class ProblemVersion(Base):
    """An immutable snapshot of everything execution depends on.

    A submission records the version it ran against, so re-publishing a problem
    never changes the meaning of an old result.
    """

    __tablename__ = "problem_versions"
    __table_args__ = (UniqueConstraint("problem_id", "version"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    problem_id: Mapped[UUID] = mapped_column(ForeignKey("problems.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)

    entrypoint: Mapped[dict[str, Any]] = mapped_column(JsonColumn)
    signature: Mapped[str] = mapped_column(String(400))
    starter_code: Mapped[str] = mapped_column(Text)

    runtime_id: Mapped[str] = mapped_column(String(64))
    harness_version: Mapped[str] = mapped_column(String(64))
    checker: Mapped[str] = mapped_column(String(64))
    limits: Mapped[dict[str, Any]] = mapped_column(JsonColumn)

    test_bundle_ref: Mapped[str] = mapped_column(String(400))
    """Object storage key of the **hidden** bundle. Never leaves the server."""

    public_test_bundle_ref: Mapped[str] = mapped_column(String(400))
    public_test_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        TimestampColumn, nullable=False, server_default=func.now()
    )

    problem: Mapped[Problem] = relationship(back_populates="versions", foreign_keys=[problem_id])
