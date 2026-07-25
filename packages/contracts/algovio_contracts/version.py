"""Contract version identifiers.

The dispatcher <-> sandbox contract is versioned independently from the REST
API. The REST API is versioned by URL prefix (``/api/v1``) and described by
OpenAPI; the execution contract is versioned by this constant and is embedded
in every job handed to a sandbox backend.

Bump the version when a change is not backwards compatible for a runner that
was built against the previous version.
"""

from typing import Final

EXECUTION_CONTRACT_VERSION: Final = "execution-contract/v1"
"""Version of the dispatcher <-> sandbox job/result contract."""

HARNESS_PYTHON_FUNCTION_V1: Final = "python-function-v1"
"""Identifier of the Python "call a method on Solution" test harness."""

RUNTIME_PYTHON_313_V1: Final = "python-3.13-v1"
"""Identifier of the pinned Python 3.13 runtime image. Never use ``latest``."""
