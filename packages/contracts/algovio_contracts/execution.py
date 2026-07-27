"""The dispatcher <-> sandbox execution contract (``execution-contract/v2``).

Design rule: the manifest is **declarative**. It never contains a shell
command, an executable path, an image reference or arbitrary environment
variables. A sandbox backend decides how to satisfy the manifest; the caller
only states what must be executed and under which limits.

Every value in the manifest is derived by the backend from the published
problem version. None of it is client-controlled.
"""

from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from algovio_contracts._base import ContractModel
from algovio_contracts.enums import ExecutionMode, Language, Verdict
from algovio_contracts.version import EXECUTION_CONTRACT_VERSION


class CheckerId(StrEnum):
    """Answer checkers understood by the harness.

    A test bundle names a checker; it never ships checker *code*. That keeps
    bundles inert data and stops content from becoming another way to run
    arbitrary code in the sandbox.
    """

    EXACT = "exact"
    """Deep equality against the expected value."""

    UNORDERED = "unordered"
    """Equality as multisets (order of elements is irrelevant)."""

    TWO_SUM_INDICES = "two_sum_indices"
    """Two distinct indices into ``nums`` whose values sum to ``target``."""


class ExecutionLimits(ContractModel):
    """Resource ceilings for one execution. Enforced by the sandbox backend."""

    cpu_time_ms: int = Field(gt=0, le=60_000)
    wall_time_ms: int = Field(gt=0, le=120_000)
    memory_bytes: int = Field(gt=0, le=2 * 1024**3)
    output_bytes: int = Field(gt=0, le=8 * 1024**2)
    processes: int = Field(gt=0, le=256)


class EntrypointSpec(ContractModel):
    """Which callable the harness must invoke."""

    class_name: str = Field(alias="class", min_length=1)
    method: str = Field(min_length=1)
    params: tuple[str, ...] = ()
    """Ordered parameter names.

    Required by harnesses that invoke positionally (TypeScript). The Python
    harness binds by keyword and tolerates an empty tuple, which is what rows
    migrated from the v1 schema carry.
    """


class ExecutionLimitsOverride(ContractModel):
    """A partial :class:`ExecutionLimits`, merged over a version's baseline.

    Every field is optional and carries the same bounds as the full model, so
    an override can never widen a limit past what the contract allows.
    """

    cpu_time_ms: int | None = Field(default=None, gt=0, le=60_000)
    wall_time_ms: int | None = Field(default=None, gt=0, le=120_000)
    memory_bytes: int | None = Field(default=None, gt=0, le=2 * 1024**3)
    output_bytes: int | None = Field(default=None, gt=0, le=8 * 1024**2)
    processes: int | None = Field(default=None, gt=0, le=256)

    def merge_onto(self, base: ExecutionLimits) -> ExecutionLimits:
        """Return ``base`` with every supplied field replaced.

        The result is validated as a complete :class:`ExecutionLimits`, so a
        merge can never produce limits the sandbox would reject.
        """
        supplied = self.model_dump(exclude_none=True)
        return ExecutionLimits.model_validate({**base.model_dump(), **supplied})


class TestCase(ContractModel):
    """A single test case.

    ``args`` maps parameter name to value. A harness binds them by keyword or
    positionally, using ``EntrypointSpec.params`` for the order; which one is a
    property of the harness, not of the data. ``expected`` is interpreted by
    the bundle's checker and may be ``None`` for checkers that validate a
    property of the answer rather than a literal value.
    """

    id: str = Field(min_length=1)
    args: dict[str, Any]
    expected: Any = None
    hidden: bool = False


class TestBundle(ContractModel):
    """Resolved test data for one problem version and one execution mode.

    Language-independent by construction: a bundle is a checker and a list of
    cases. Everything about *how* code runs — the entrypoint, the harness —
    lives on the manifest, which is what lets one bundle serve every language
    of a problem version.
    """

    bundle_version: Literal[2] = 2
    checker: CheckerId
    cases: tuple[TestCase, ...] = Field(min_length=1)


class ExecutionManifest(ContractModel):
    """What must be executed, declaratively.

    This is the object described in the architecture spec. It carries a
    *reference* to a test bundle, not the bundle itself, so it stays small and
    can be logged in full.
    """

    contract_version: Literal["execution-contract/v2"] = EXECUTION_CONTRACT_VERSION
    execution_id: UUID
    submission_id: UUID
    problem_version_id: UUID
    attempt_number: int = Field(ge=1)
    runtime_id: str
    language: Language
    mode: ExecutionMode
    source_code: str
    test_bundle_ref: str
    harness_version: str
    entrypoint: EntrypointSpec
    limits: ExecutionLimits

    @property
    def idempotency_key(self) -> str:
        """Key that makes redelivery of the same job a no-op."""
        return f"{self.execution_id}:{self.attempt_number}"


class ExecutionRequest(ContractModel):
    """A manifest plus the test bundle it refers to.

    The dispatcher resolves ``manifest.test_bundle_ref`` against object storage
    and inlines the result here. This is what a :class:`SandboxBackend`
    receives, and it is deliberately the *only* thing it receives: a sandbox
    backend needs no storage credentials, no database and no network.
    """

    manifest: ExecutionManifest
    test_bundle: TestBundle


class TestCaseResult(ContractModel):
    """Outcome of one test case.

    ``args``/``expected``/``actual`` are populated only for public (non-hidden)
    cases. For hidden cases the API must not leak the inputs, so the harness
    omits them.
    """

    case_id: str
    passed: bool
    duration_ms: int = 0
    message: str | None = None
    args: dict[str, Any] | None = None
    expected: Any = None
    actual: Any = None


class ExecutionResult(ContractModel):
    """What a sandbox backend returns.

    A result is produced for *every* outcome, including sandbox failures: the
    dispatcher never has to guess why nothing came back.
    """

    contract_version: str = EXECUTION_CONTRACT_VERSION
    execution_id: UUID
    attempt_number: int = Field(ge=1)
    verdict: Verdict
    tests_total: int = 0
    tests_passed: int = 0
    wall_time_ms: int = 0
    cpu_time_ms: int = 0
    memory_bytes: int = 0
    stdout_preview: str = ""
    stderr_preview: str = ""
    output_truncated: bool = False
    error_code: str | None = None
    cases: tuple[TestCaseResult, ...] = ()

    @property
    def is_accepted(self) -> bool:
        return self.verdict is Verdict.ACCEPTED
