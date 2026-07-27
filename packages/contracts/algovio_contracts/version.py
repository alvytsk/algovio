"""Contract version identifiers.

The dispatcher <-> sandbox contract is versioned independently from the REST
API. The REST API is versioned by URL prefix (``/api/v1``) and described by
OpenAPI; the execution contract is versioned by this constant and is embedded
in every job handed to a sandbox backend.

Bump the version when a change is not backwards compatible for a runner that
was built against the previous version.
"""

from typing import Final

EXECUTION_CONTRACT_VERSION: Final = "execution-contract/v2"
"""Version of the dispatcher <-> sandbox job/result contract."""

HARNESS_PYTHON_FUNCTION_V1: Final = "python-function-v1"
HARNESS_TYPESCRIPT_FUNCTION_V1: Final = "typescript-function-v1"

RUNTIME_PYTHON_313_V1: Final = "python-3.13-v1"
RUNTIME_NODE_24_V1: Final = "node-24-v1"
