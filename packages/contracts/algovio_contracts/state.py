"""Centralised execution state machine.

Every status change in the platform goes through :func:`assert_transition_allowed`.
Keeping the table here (rather than in each service) means the API and the
dispatcher cannot drift apart.
"""

from algovio_contracts.enums import ExecutionStatus

_ALLOWED: dict[ExecutionStatus, frozenset[ExecutionStatus]] = {
    ExecutionStatus.PENDING: frozenset(
        {ExecutionStatus.QUEUED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
    ),
    ExecutionStatus.QUEUED: frozenset(
        {ExecutionStatus.LEASED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
    ),
    ExecutionStatus.LEASED: frozenset(
        {ExecutionStatus.PREPARING, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
    ),
    ExecutionStatus.PREPARING: frozenset(
        {ExecutionStatus.RUNNING, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
    ),
    ExecutionStatus.RUNNING: frozenset(
        {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
    ),
    ExecutionStatus.COMPLETED: frozenset(),
    ExecutionStatus.FAILED: frozenset(),
    ExecutionStatus.CANCELLED: frozenset(),
}

TERMINAL_EXECUTION_STATUSES: frozenset[ExecutionStatus] = frozenset(
    status for status, successors in _ALLOWED.items() if not successors
)


class InvalidStatusTransitionError(RuntimeError):
    """Raised when code attempts an execution status change that cannot happen."""

    def __init__(self, current: ExecutionStatus, target: ExecutionStatus) -> None:
        self.current = current
        self.target = target
        super().__init__(f"invalid execution status transition: {current} -> {target}")


def is_terminal(status: ExecutionStatus) -> bool:
    """Return whether ``status`` admits no further transitions."""
    return status in TERMINAL_EXECUTION_STATUSES


def is_transition_allowed(current: ExecutionStatus, target: ExecutionStatus) -> bool:
    """Return whether ``current -> target`` is a legal transition."""
    return target in _ALLOWED[current]


def assert_transition_allowed(current: ExecutionStatus, target: ExecutionStatus) -> None:
    """Raise :class:`InvalidStatusTransitionError` if the transition is illegal."""
    if not is_transition_allowed(current, target):
        raise InvalidStatusTransitionError(current, target)
