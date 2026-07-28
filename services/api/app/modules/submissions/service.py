"""Creating and reading submissions."""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from algovio_contracts import (
    EXECUTION_CONTRACT_VERSION,
    EntrypointSpec,
    ExecutionLimits,
    ExecutionLimitsOverride,
    ExecutionManifest,
    ExecutionMode,
    ExecutionStatus,
    SubmissionAccepted,
    SubmissionDetail,
    SubmissionSummary,
    TestCaseResult,
)
from app.api.errors import NotFoundError, ProblemNotExecutableError, UnprocessableError
from app.modules.executions.models import Execution
from app.modules.executions.repository import (
    EXECUTION_REQUESTED,
    ExecutionRepository,
    OutboxRepository,
)
from app.modules.problems.models import ProblemVersion, ProblemVersionSolution
from app.modules.problems.repository import ProblemRepository
from app.modules.submissions.models import Submission
from app.modules.submissions.repository import SubmissionRepository
from app.modules.submissions.schemas import SubmissionRequest

logger = logging.getLogger(__name__)


class SubmissionService:
    def __init__(
        self,
        session: AsyncSession,
        submissions: SubmissionRepository,
        problems: ProblemRepository,
        executions: ExecutionRepository,
        outbox: OutboxRepository,
    ) -> None:
        self._session = session
        self._submissions = submissions
        self._problems = problems
        self._executions = executions
        self._outbox = outbox

    async def create(
        self, slug: str, mode: ExecutionMode, request: SubmissionRequest
    ) -> SubmissionAccepted:
        """Accept a solution for execution.

        The submission, its first execution and the outbox event are written in
        **one** transaction. Either the work is durably scheduled or the request
        failed; there is no state where a user is told "accepted" and nothing
        ever runs.
        """
        problem = await self._problems.get_by_slug(slug)
        if problem is None:
            raise NotFoundError(f"no problem with slug '{slug}'")
        version = problem.current_version
        if version is None or not problem.is_available:
            raise ProblemNotExecutableError(f"problem '{slug}' has no published version")

        solution = version.solution_for(request.language)
        if solution is None:
            raise UnprocessableError(
                f"language '{request.language}' is not supported for this problem"
            )

        submission = Submission(
            id=uuid4(),
            user_id=None,  # until authentication exists
            problem_id=problem.id,
            problem_version_id=version.id,
            language=request.language,
            source_code=request.source_code,
            mode=mode,
            status=ExecutionStatus.PENDING,
        )
        self._submissions.add(submission)

        execution = Execution(
            id=uuid4(),
            submission_id=submission.id,
            attempt_number=1,
            runtime_id=solution.runtime_id,
            status=ExecutionStatus.PENDING,
        )
        self._session.add(execution)

        manifest = _build_manifest(submission, execution, version, solution, mode)
        self._outbox.enqueue(
            execution.id,
            EXECUTION_REQUESTED,
            manifest.model_dump(by_alias=True, mode="json"),
        )

        await self._session.flush()
        logger.info(
            "accepted %s for %s (submission=%s execution=%s)",
            mode,
            slug,
            submission.id,
            execution.id,
        )
        return SubmissionAccepted(
            submission_id=submission.id,
            execution_id=execution.id,
            status=ExecutionStatus.PENDING,
        )

    async def get_detail(self, submission_id: UUID) -> SubmissionDetail:
        submission = await self._submissions.get(submission_id)
        if submission is None:
            raise NotFoundError(f"no submission {submission_id}")
        execution = await self._executions.latest_for_submission(submission_id)
        if execution is None:  # pragma: no cover - written in the same transaction
            raise NotFoundError(f"submission {submission_id} has no execution")
        return _to_detail(submission, execution)

    async def list_for_problem(self, slug: str, limit: int = 50) -> list[SubmissionSummary]:
        problem = await self._problems.get_by_slug(slug)
        if problem is None:
            raise NotFoundError(f"no problem with slug '{slug}'")
        submissions = await self._submissions.list_for_problem_slug(slug, limit=limit)
        executions = await self._executions.latest_for_submissions(
            [submission.id for submission in submissions]
        )
        return [
            _to_summary(submission, executions.get(submission.id)) for submission in submissions
        ]


def _build_manifest(
    submission: Submission,
    execution: Execution,
    version: ProblemVersion,
    solution: ProblemVersionSolution,
    mode: ExecutionMode,
) -> ExecutionManifest:
    """Derive the execution manifest entirely from server-side state.

    Everything language-specific comes from the solution row: the bundle is
    language-independent, so one bundle serves every language of a version.
    """
    bundle_ref = (
        version.public_test_bundle_ref if mode is ExecutionMode.RUN else version.test_bundle_ref
    )
    baseline = ExecutionLimits.model_validate(version.limits)
    limits = (
        ExecutionLimitsOverride.model_validate(solution.limits_override).merge_onto(baseline)
        if solution.limits_override
        else baseline
    )
    return ExecutionManifest(
        contract_version=EXECUTION_CONTRACT_VERSION,
        execution_id=execution.id,
        submission_id=submission.id,
        problem_version_id=version.id,
        attempt_number=execution.attempt_number,
        runtime_id=solution.runtime_id,
        language=submission.language,
        mode=mode,
        source_code=submission.source_code,
        test_bundle_ref=bundle_ref,
        harness_version=solution.harness_version,
        entrypoint=EntrypointSpec.model_validate(solution.entrypoint),
        limits=limits,
    )


def _to_summary(submission: Submission, execution: Execution | None) -> SubmissionSummary:
    return SubmissionSummary(
        id=submission.id,
        problem_slug=submission.problem.slug,
        mode=submission.mode,
        language=submission.language,
        status=submission.status,
        verdict=submission.verdict,
        tests_passed=execution.tests_passed if execution else 0,
        tests_total=execution.tests_total if execution else 0,
        wall_time_ms=execution.wall_time_ms if execution else None,
        created_at=submission.created_at,
        completed_at=submission.completed_at,
    )


def _to_detail(submission: Submission, execution: Execution) -> SubmissionDetail:
    return SubmissionDetail(
        **_to_summary(submission, execution).model_dump(),
        execution_id=execution.id,
        source_code=submission.source_code,
        attempt_number=execution.attempt_number,
        memory_bytes=execution.memory_bytes,
        cpu_time_ms=execution.cpu_time_ms,
        stdout_preview=execution.stdout_preview,
        stderr_preview=execution.stderr_preview,
        error_code=execution.error_code,
        cases=tuple(TestCaseResult.model_validate(case) for case in execution.cases),
    )
