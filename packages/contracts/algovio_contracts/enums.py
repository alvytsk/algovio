"""Enumerations shared across services.

Values are the exact strings used on the wire and in the database. Never
rename a value without a migration and a contract version bump.
"""

from enum import StrEnum


class ExecutionStatus(StrEnum):
    """Internal lifecycle of a single execution attempt.

    This is an *operational* state, not something a user reasons about. The
    user-facing outcome is :class:`Verdict`.
    """

    PENDING = "pending"
    """Row created, not yet published to the queue."""

    QUEUED = "queued"
    """Published to the queue by the dispatcher's outbox relay."""

    LEASED = "leased"
    """Claimed by a worker. Guarded by an idempotency key so a redelivered job
    cannot produce a second parallel execution."""

    PREPARING = "preparing"
    """Worker is resolving the problem version and fetching the test bundle."""

    RUNNING = "running"
    """The sandbox is executing user code."""

    COMPLETED = "completed"
    """The sandbox returned a result. The result may still be a failing verdict."""

    FAILED = "failed"
    """The platform failed (sandbox error, infrastructure error). Not the
    user's fault."""

    CANCELLED = "cancelled"
    """Superseded or explicitly cancelled."""


class Verdict(StrEnum):
    """User-facing outcome of an execution."""

    ACCEPTED = "accepted"
    WRONG_ANSWER = "wrong_answer"
    COMPILATION_ERROR = "compilation_error"
    RUNTIME_ERROR = "runtime_error"
    TIME_LIMIT_EXCEEDED = "time_limit_exceeded"
    MEMORY_LIMIT_EXCEEDED = "memory_limit_exceeded"
    OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"
    SANDBOX_ERROR = "sandbox_error"


class ExecutionMode(StrEnum):
    """Which test set an execution uses."""

    RUN = "run"
    """Public tests only. Results are fully visible to the user."""

    SUBMIT = "submit"
    """Hidden tests. Inputs are never returned to the client."""


class Language(StrEnum):
    """Supported submission languages."""

    PYTHON = "python"
    TYPESCRIPT = "typescript"
    """Executed by Node's native type stripping. Plain JavaScript is valid
    TypeScript, so untyped solutions use this language too."""


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ProblemStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class SseEventType(StrEnum):
    """Event names emitted on the submission SSE stream."""

    SUBMISSION_CREATED = "submission.created"
    EXECUTION_QUEUED = "execution.queued"
    EXECUTION_RUNNING = "execution.running"
    EXECUTION_COMPLETED = "execution.completed"
    EXECUTION_FAILED = "execution.failed"
    HEARTBEAT = "heartbeat"


STATUS_TO_SSE_EVENT: dict[ExecutionStatus, SseEventType] = {
    ExecutionStatus.PENDING: SseEventType.SUBMISSION_CREATED,
    ExecutionStatus.QUEUED: SseEventType.EXECUTION_QUEUED,
    ExecutionStatus.LEASED: SseEventType.EXECUTION_RUNNING,
    ExecutionStatus.PREPARING: SseEventType.EXECUTION_RUNNING,
    ExecutionStatus.RUNNING: SseEventType.EXECUTION_RUNNING,
    ExecutionStatus.COMPLETED: SseEventType.EXECUTION_COMPLETED,
    ExecutionStatus.FAILED: SseEventType.EXECUTION_FAILED,
    ExecutionStatus.CANCELLED: SseEventType.EXECUTION_FAILED,
}
"""Maps an internal status to the coarser event the frontend consumes.

The frontend deliberately does not learn about ``leased``/``preparing``: for a
user those are all "it is running".
"""
