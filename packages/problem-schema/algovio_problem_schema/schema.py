"""Declarative description of ``content/problems/<slug>/problem.yaml``."""

from collections.abc import Mapping
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from algovio_contracts import (
    CheckerId,
    Difficulty,
    EntrypointSpec,
    ExecutionLimits,
    ExecutionLimitsOverride,
    Language,
    ProblemStatus,
    WorkedExample,
)


class _ManifestModel(BaseModel):
    """Accepts both ``snake_case`` (preferred in YAML) and ``camelCase`` keys."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        frozen=True,
    )


PROBLEM_SCHEMA_VERSION: Final = 2

NODE_MIN_MEMORY_BYTES: Final = 192 * 1024 * 1024
"""Smallest memory budget a Node runtime can be given.

Below this, V8 cannot reserve its address space and the process hangs rather
than failing — see the design spec's Evidence section. Enforced at load time
so the failure is an authoring error, not a mystery timeout.
"""


class ProblemFiles(_ManifestModel):
    """Sibling files shared by every language, relative to ``problem.yaml``."""

    statement: str = "statement.md"
    public_tests: str = "tests.public.json"
    hidden_tests: str = "tests.hidden.json"


class SolutionManifest(_ManifestModel):
    """Everything needed to execute one language for this problem."""

    runtime: str = Field(pattern=r"^[a-z0-9.\-]+-v\d+$")
    harness: str
    entrypoint: EntrypointSpec
    signature: str
    starter: str
    reference: str
    limits: ExecutionLimitsOverride | None = None
    """Merged over the problem's baseline limits. Absent means "inherit"."""


class ProblemManifest(_ManifestModel):
    """The contents of ``problem.yaml``."""

    schema_version: Literal[2] = PROBLEM_SCHEMA_VERSION
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)
    title: str = Field(min_length=1, max_length=200)
    difficulty: Difficulty
    status: ProblemStatus = ProblemStatus.PUBLISHED
    version: int = Field(default=1, ge=1)

    patterns: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()

    checker: CheckerId
    limits: ExecutionLimits
    solutions: Mapping[Language, SolutionManifest] = Field(min_length=1)

    examples: tuple[WorkedExample, ...] = ()
    constraints: tuple[str, ...] = ()
    files: ProblemFiles = ProblemFiles()
