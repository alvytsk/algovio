"""Submission-facing API contracts."""

from datetime import datetime
from uuid import UUID

from algovio_contracts._base import ContractModel
from algovio_contracts.enums import ExecutionMode, ExecutionStatus, Language, Verdict
from algovio_contracts.execution import TestCaseResult


class SubmissionAccepted(ContractModel):
    """``202 Accepted`` body for ``run`` and ``submit``.

    The work has not happened yet. The client follows the SSE stream (or polls
    the submission) for the outcome.
    """

    submission_id: UUID
    execution_id: UUID
    status: ExecutionStatus


class SubmissionSummary(ContractModel):
    """Row in the submission history list."""

    id: UUID
    problem_slug: str
    mode: ExecutionMode
    language: Language
    status: ExecutionStatus
    verdict: Verdict | None = None
    tests_passed: int = 0
    tests_total: int = 0
    wall_time_ms: int | None = None
    created_at: datetime
    completed_at: datetime | None = None


class SubmissionDetail(SubmissionSummary):
    """Full submission, including the outcome of its latest execution attempt.

    For ``submit`` executions the per-case results carry no inputs or expected
    values: hidden tests must not leak through this endpoint.
    """

    execution_id: UUID
    source_code: str
    attempt_number: int = 1
    memory_bytes: int | None = None
    cpu_time_ms: int | None = None
    stdout_preview: str = ""
    stderr_preview: str = ""
    error_code: str | None = None
    cases: tuple[TestCaseResult, ...] = ()
