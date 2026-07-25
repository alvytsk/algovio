"""Problem-facing API contracts.

Nothing here may expose hidden test data: these models are serialised straight
into HTTP responses.
"""

from uuid import UUID

from pydantic import Field

from algovio_contracts._base import ContractModel
from algovio_contracts.enums import Difficulty, Language, ProblemStatus


class WorkedExample(ContractModel):
    """A worked example shown next to the statement."""

    input: str
    output: str
    explanation: str | None = None


class ProblemSummary(ContractModel):
    """Row in the problem list."""

    id: UUID
    slug: str
    title: str
    difficulty: Difficulty
    status: ProblemStatus
    topics: tuple[str, ...] = ()
    patterns: tuple[str, ...] = ()
    available: bool = True
    """Whether the problem has a published version that can be executed."""


class ProblemDetail(ProblemSummary):
    """Everything the problem workspace needs to render and to submit."""

    statement: str
    """Markdown."""

    examples: tuple[WorkedExample, ...] = ()
    constraints: tuple[str, ...] = ()
    problem_version_id: UUID
    version: int = Field(ge=1)
    signature: str
    """Human-readable entrypoint signature, shown above the editor."""

    starter_code: str
    languages: tuple[Language, ...] = (Language.PYTHON,)
    public_test_count: int = 0
