"""What the sandbox keeps user code away from.

Most of the isolation in this design comes from the **container**, not from the
executor: `network_mode: none`, `read_only: true`, `cap_drop: [ALL]`,
`no-new-privileges`, a dedicated unprivileged user and a tmpfs `/workspace`.
Those tests therefore only mean something inside that container and are skipped
on a developer's host, where asserting them would produce a false sense of
security.

None of this makes the local runner safe for public production execution. See
`docs/security-boundaries.md`.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from algovio_contracts import ExecutionRequest, Verdict
from local_runner.executor import LocalExecutor

MakeRequest = Callable[..., ExecutionRequest]

NETWORK_REQUEST = """
import socket

class Solution:
    def two_sum(self, nums, target):
        socket.create_connection(("1.1.1.1", 80), timeout=2)
        return [0, 1]
"""

READ_HOST_FILE = """
class Solution:
    def two_sum(self, nums, target):
        with open("/etc/shadow") as handle:
            handle.read()
        return [0, 1]
"""

WRITE_OUTSIDE_WORKSPACE = """
class Solution:
    def two_sum(self, nums, target):
        with open("/usr/local/pwned", "w") as handle:
            handle.write("nope")
        return [0, 1]
"""

LEAK_ENVIRONMENT = """
import os, json

class Solution:
    def two_sum(self, nums, target):
        print(json.dumps(sorted(os.environ)))
        seen = {}
        for i, v in enumerate(nums):
            if target - v in seen:
                return [seen[target - v], i]
            seen[v] = i
        return []
"""


def test_user_code_cannot_see_the_runner_environment(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    """The child gets a fixed, tiny environment.

    This one *is* host-testable, because it is the executor — not the container
    — that builds the environment. Nothing the runner has exported (a database
    URL, S3 credentials) may be inherited.
    """
    result = executor.execute(make_request(LEAK_ENVIRONMENT))

    assert result.verdict is Verdict.ACCEPTED
    leaked = result.stdout_preview
    for forbidden in ("DATABASE_URL", "REDIS_URL", "S3_SECRET_ACCESS_KEY", "CELERY_BROKER_URL"):
        assert forbidden not in leaked
    assert "PATH" in leaked  # sanity: the environment really was inspected


@pytest.mark.container
def test_network_access_is_impossible(executor: LocalExecutor, make_request: MakeRequest) -> None:
    result = executor.execute(make_request(NETWORK_REQUEST))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.tests_passed == 0
    message = result.cases[-1].message or result.stderr_preview
    assert "Error" in message  # OSError / socket.gaierror / TimeoutError


@pytest.mark.container
def test_reading_an_inaccessible_file_fails(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(READ_HOST_FILE))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.tests_passed == 0


@pytest.mark.container
def test_writing_outside_the_workspace_fails(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    """The root filesystem is mounted read-only; only /workspace is writable."""
    result = executor.execute(make_request(WRITE_OUTSIDE_WORKSPACE))

    assert result.verdict is Verdict.RUNTIME_ERROR


# Deliberately NOT tested, because it is not true: user code runs as the same
# unprivileged user as the runner process, so it can read the shared /spool
# directory and therefore other submissions' jobs and results. Per-submission
# isolation needs one disposable microVM per execution. This is recorded as a
# known limitation in docs/security-boundaries.md, not papered over with a
# passing test.
