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


class ProblemSolution(ContractModel):
    """One language a problem can be solved in."""

    language: Language
    signature: str
    """Human-readable entrypoint signature, shown above the editor."""

    starter_code: str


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

    languages: tuple[Language, ...]
    """Deliberately no default: a default would mask a backend that forgot to
    populate it, which is the bug the old hardcoded ``["python"]`` was. An
    unavailable problem may legitimately serialise an empty tuple."""


class ProblemDetail(ProblemSummary):
    """Everything the problem workspace needs to render and to submit."""

    statement: str
    """Markdown."""

    examples: tuple[WorkedExample, ...] = ()
    constraints: tuple[str, ...] = ()
    problem_version_id: UUID
    version: int = Field(ge=1)
    solutions: tuple[ProblemSolution, ...] = Field(min_length=1)
    public_test_count: int = 0
