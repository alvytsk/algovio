"""Shared Algovio contracts.

This package is the single source of truth for the data shapes exchanged
between the API, the dispatcher and the sandbox backends. The wire format is
versioned as ``execution-contract/v2`` (see :data:`EXECUTION_CONTRACT_VERSION`).

Anything that crosses a process boundary lives here. Anything that is internal
to one service does not.
"""

from algovio_contracts._base import ContractModel
from algovio_contracts.enums import (
    STATUS_TO_SSE_EVENT,
    Difficulty,
    ExecutionMode,
    ExecutionStatus,
    Language,
    ProblemStatus,
    SseEventType,
    Verdict,
)
from algovio_contracts.execution import (
    CheckerId,
    EntrypointSpec,
    ExecutionLimits,
    ExecutionLimitsOverride,
    ExecutionManifest,
    ExecutionRequest,
    ExecutionResult,
    TestBundle,
    TestCase,
    TestCaseResult,
)
from algovio_contracts.problems import (
    ProblemDetail,
    ProblemSolution,
    ProblemSummary,
    WorkedExample,
)
from algovio_contracts.runtimes import RUNTIME_MIN_MEMORY_BYTES
from algovio_contracts.sandbox import SandboxBackend
from algovio_contracts.sse import SseEvent
from algovio_contracts.state import (
    TERMINAL_EXECUTION_STATUSES,
    InvalidStatusTransitionError,
    assert_transition_allowed,
    is_terminal,
    is_transition_allowed,
)
from algovio_contracts.submissions import (
    SubmissionAccepted,
    SubmissionDetail,
    SubmissionSummary,
)
from algovio_contracts.version import (
    EXECUTION_CONTRACT_VERSION,
    HARNESS_PYTHON_FUNCTION_V1,
    HARNESS_TYPESCRIPT_FUNCTION_V1,
    RUNTIME_NODE_24_V1,
    RUNTIME_PYTHON_313_V1,
)

__all__ = [
    "EXECUTION_CONTRACT_VERSION",
    "HARNESS_PYTHON_FUNCTION_V1",
    "HARNESS_TYPESCRIPT_FUNCTION_V1",
    "RUNTIME_MIN_MEMORY_BYTES",
    "RUNTIME_NODE_24_V1",
    "RUNTIME_PYTHON_313_V1",
    "STATUS_TO_SSE_EVENT",
    "TERMINAL_EXECUTION_STATUSES",
    "CheckerId",
    "ContractModel",
    "Difficulty",
    "EntrypointSpec",
    "ExecutionLimits",
    "ExecutionLimitsOverride",
    "ExecutionManifest",
    "ExecutionMode",
    "ExecutionRequest",
    "ExecutionResult",
    "ExecutionStatus",
    "InvalidStatusTransitionError",
    "Language",
    "ProblemDetail",
    "ProblemSolution",
    "ProblemStatus",
    "ProblemSummary",
    "SandboxBackend",
    "SseEvent",
    "SseEventType",
    "SubmissionAccepted",
    "SubmissionDetail",
    "SubmissionSummary",
    "TestBundle",
    "TestCase",
    "TestCaseResult",
    "Verdict",
    "WorkedExample",
    "assert_transition_allowed",
    "is_terminal",
    "is_transition_allowed",
]
