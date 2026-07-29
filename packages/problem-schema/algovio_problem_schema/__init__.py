"""Schema for Algovio problem content.

A problem lives in ``content/problems/<slug>/`` as plain files under version
control. This package defines what a valid ``problem.yaml`` looks like and how
to load a whole problem directory into memory, so that both the seed command
and any future content CI validate content the same way.
"""

from algovio_problem_schema.loader import (
    LoadedProblem,
    LoadedSolution,
    ProblemContentError,
    load_problem,
)
from algovio_problem_schema.schema import (
    PROBLEM_SCHEMA_VERSION,
    ProblemFiles,
    ProblemManifest,
)

__all__ = [
    "PROBLEM_SCHEMA_VERSION",
    "LoadedProblem",
    "LoadedSolution",
    "ProblemContentError",
    "ProblemFiles",
    "ProblemManifest",
    "load_problem",
]
