"""Declarative description of ``content/problems/<slug>/problem.yaml``."""

from typing import Final

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from algovio_contracts import (
    CheckerId,
    Difficulty,
    EntrypointSpec,
    ExecutionLimits,
    Language,
    ProblemStatus,
    WorkedExample,
)

PROBLEM_SCHEMA_VERSION: Final = 1


class _ManifestModel(BaseModel):
    """Accepts both ``snake_case`` (preferred in YAML) and ``camelCase`` keys."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        frozen=True,
    )


class ProblemFiles(_ManifestModel):
    """Names of the sibling files that make up the problem, relative to
    ``problem.yaml``."""

    statement: str = "statement.md"
    starter: str = "starter.py"
    reference: str = "reference.py"
    public_tests: str = "tests.public.json"
    hidden_tests: str = "tests.hidden.json"


class ProblemManifest(_ManifestModel):
    """The contents of ``problem.yaml``.

    Everything the execution pipeline needs is declared here: there is no place
    for a content author to specify a command, an image or an environment
    variable. The runtime is a pinned identifier, never ``latest``.
    """

    schema_version: int = Field(default=PROBLEM_SCHEMA_VERSION, ge=1)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)
    title: str = Field(min_length=1, max_length=200)
    difficulty: Difficulty
    status: ProblemStatus = ProblemStatus.PUBLISHED
    version: int = Field(default=1, ge=1)

    patterns: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()

    language: Language = Language.PYTHON
    runtime: str = Field(pattern=r"^[a-z0-9.\-]+-v\d+$")
    """Pinned runtime identifier, e.g. ``python-3.13-v1``."""

    harness: str
    checker: CheckerId
    entrypoint: EntrypointSpec
    signature: str

    limits: ExecutionLimits
    examples: tuple[WorkedExample, ...] = ()
    constraints: tuple[str, ...] = ()
    files: ProblemFiles = ProblemFiles()
