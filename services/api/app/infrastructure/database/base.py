"""Declarative base and the column types shared by every model."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import DateTime, Dialect, MetaData, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON, TypeDecorator

# Explicit constraint naming, so Alembic autogenerate produces stable names and
# a downgrade can actually find what it needs to drop.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

JsonColumn = JSON().with_variant(JSONB, "postgresql")
"""JSONB on PostgreSQL, plain JSON elsewhere.

Production runs on PostgreSQL. The variant exists so the test suite can run on
SQLite without a live database, which keeps `make test` usable before
`docker compose up`.
"""

TimestampColumn = DateTime(timezone=True)


class StrEnumType[E: StrEnum](TypeDecorator[E]):
    """Store a :class:`StrEnum` as text and read it back as the enum.

    Without this, a value loaded from the database is a plain ``str``, so
    ``execution.status is ExecutionStatus.RUNNING`` silently becomes false.
    Storing the *value* (not the member name) keeps the column readable in SQL
    and identical to the wire format.
    """

    impl = String
    cache_ok = True

    def __init__(self, enum_class: type[E], length: int = 32) -> None:
        self._enum_class = enum_class
        super().__init__(length=length)

    def process_bind_param(self, value: E | str | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        return str(self._enum_class(value).value)

    def process_result_value(self, value: str | None, dialect: Dialect) -> E | None:
        if value is None:
            return None
        return self._enum_class(value)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy reads this as a plain dict
        dict[str, Any]: JsonColumn,
        list[str]: JsonColumn,
        list[Any]: JsonColumn,
        datetime: TimestampColumn,
    }


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        TimestampColumn, nullable=False, server_default=func.now(), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        TimestampColumn,
        nullable=False,
        server_default=func.now(),
        default=utcnow,
        onupdate=utcnow,
    )
