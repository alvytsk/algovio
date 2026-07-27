# TypeScript Solution Language Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add TypeScript as a second solution language, generalising the content model from one language per problem to a set of per-language solutions.

**Architecture:** `problem.yaml` gains a `solutions:` map; the database gains a `problem_version_solutions` child table; `entrypoint` moves from the test bundle into the execution manifest so one bundle serves every language. The sandbox gains Node 24 in the same container, a `typescript-function-v1` harness that strips types and evaluates in a fresh `vm` context, and a runtime-keyed memory policy because `RLIMIT_AS` is incompatible with V8.

**Tech Stack:** Python 3.13 / FastAPI / SQLAlchemy 2 / Alembic / Pydantic 2 · Node 24 / TypeScript 5.9 · React 19 / Vite / Monaco · pytest / vitest · Docker Compose · uv / pnpm

**Design spec:** `docs/superpowers/specs/2026-07-27-typescript-solution-language-design.md`

## Global Constraints

Every task's requirements implicitly include this section.

- **Execution contract version is `execution-contract/v2`.** Declared as `Literal["execution-contract/v2"]`, not a default. Both the Python constant and `packages/contracts/src/execution.ts:34` move together.
- **Bundle version is `Literal[2]`.** `problem.yaml` `schema_version` is `Literal[2]`.
- **Runtime id is `node-24-v1`; harness id is `typescript-function-v1`.** Never `latest`.
- **`NODE_RSS_FLOOR_MB = 64`. `NODE_MIN_MEMORY_BYTES = 201326592` (192 MiB).**
- **`RLIMIT_AS` must never be applied to a Node process.** At 128 MiB Node hangs indefinitely; at 512 MiB it aborts. This is a hard correctness constraint, not a tuning preference.
- **Authored TypeScript starters may not use default or rest parameters.** Content validation rejects them, because `Function.length` is the arity check.
- **Monaco is `monaco-editor@0.56.0`, bundling TypeScript 5.9.3.** `erasableSyntaxOnly` is available; no upgrade needed.
- **Existing style:** `from __future__ import annotations` at the top of Python modules; Pydantic contracts use `ContractModel` (camelCase aliases); frontend responses are parsed with Zod, never cast.
- **Commit after every task.** Run `make lint` and `make typecheck` before committing.

---

## File Structure

**Created**

| Path | Responsibility |
| --- | --- |
| `sandbox/local-runner/local_runner/harness/typescript_function_v1.ts` | The TypeScript harness — strip, evaluate in a fresh vm context, run cases, write `result.json` |
| `sandbox/local-runner/local_runner/runtimes.py` | The `(runtime_id, harness_version)` registry, `MemoryPolicy`, argv builders |
| `sandbox/local-runner/tests/test_typescript_harness.py` | TypeScript harness integration tests |
| `sandbox/local-runner/tests/test_termination.py` | Unit tests for the termination classifier |
| `sandbox/local-runner/tests/test_checker_conformance.py` | Conformance fixture driven through both harnesses |
| `packages/contracts/checker-conformance.json` | Shared checker fixture |
| `services/api/alembic/versions/0002_per_language_solutions.py` | Migration up/down |
| `services/api/tests/test_content_validation.py` | Reference-solution execution + structural starter checks |
| `content/problems/two-sum/starter.ts`, `reference.ts` | TypeScript solution files |
| `apps/web/src/features/editor/language-switcher.tsx` | Language selector |
| `docs/adr/0007-multi-language-execution.md` | ADR |

**Modified**

| Path | Change |
| --- | --- |
| `packages/contracts/algovio_contracts/{enums,version,execution,problems}.py` | v2 contract |
| `packages/contracts/src/{enums,execution,problems}.ts` | TypeScript mirror |
| `packages/problem-schema/algovio_problem_schema/{schema,loader}.py` | `solutions:` map |
| `services/api/app/modules/problems/{models,repository,service}.py` | Child table, `?language=` |
| `services/api/app/modules/submissions/service.py` | Per-language manifest build |
| `services/api/app/cli/seed.py` | Per-language upsert + immutability |
| `sandbox/local-runner/local_runner/executor.py` | Registry, memory policy, outcome ordering |
| `infrastructure/docker/sandbox.Dockerfile` | Node 24 per `TARGETARCH` |
| `conftest.py` | Build solution rows |
| `apps/web/src/{lib/api.ts,features/**,pages/**}` | Language throughout |

---

## Task 1: Contract v2

**Files:**
- Modify: `packages/contracts/algovio_contracts/enums.py`
- Modify: `packages/contracts/algovio_contracts/version.py`
- Modify: `packages/contracts/algovio_contracts/execution.py`
- Modify: `packages/contracts/src/enums.ts`, `packages/contracts/src/execution.ts:34`
- Test: `packages/contracts/tests/test_execution_contract.py` (create)

**Interfaces:**
- Consumes: nothing.
- Produces: `Language.TYPESCRIPT`; `EntrypointSpec(class_name, method, params: tuple[str, ...])`; `ExecutionLimitsOverride` with `.merge_onto(base: ExecutionLimits) -> ExecutionLimits`; `TestBundle(bundle_version: Literal[2], checker, cases)` — **no** `entrypoint`, **no** `harness_version`; `ExecutionManifest.entrypoint: EntrypointSpec`; `EXECUTION_CONTRACT_VERSION == "execution-contract/v2"`; `HARNESS_TYPESCRIPT_FUNCTION_V1`, `RUNTIME_NODE_24_V1`.

- [ ] **Step 1: Write the failing tests**

Create `packages/contracts/tests/test_execution_contract.py`:

```python
"""The v2 execution contract: versions are enforced, not merely defaulted."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from algovio_contracts import (
    CheckerId,
    EntrypointSpec,
    ExecutionLimits,
    ExecutionLimitsOverride,
    Language,
    TestBundle,
    TestCase,
)


def _limits() -> ExecutionLimits:
    return ExecutionLimits(
        cpu_time_ms=1000,
        wall_time_ms=2000,
        memory_bytes=134_217_728,
        output_bytes=65_536,
        processes=16,
    )


def test_typescript_is_a_language() -> None:
    assert Language("typescript") is Language.TYPESCRIPT


def test_entrypoint_carries_ordered_params() -> None:
    spec = EntrypointSpec.model_validate(
        {"class": "Solution", "method": "twoSum", "params": ["nums", "target"]}
    )
    assert spec.params == ("nums", "target")


def test_bundle_rejects_version_one() -> None:
    with pytest.raises(ValidationError):
        TestBundle.model_validate(
            {
                "bundleVersion": 1,
                "checker": "exact",
                "cases": [{"id": "a", "args": {"n": 1}, "expected": 1}],
            }
        )


def test_bundle_no_longer_accepts_entrypoint() -> None:
    with pytest.raises(ValidationError):
        TestBundle.model_validate(
            {
                "bundleVersion": 2,
                "checker": "exact",
                "entrypoint": {"class": "Solution", "method": "two_sum"},
                "cases": [{"id": "a", "args": {"n": 1}, "expected": 1}],
            }
        )


def test_limits_override_merges_only_supplied_fields() -> None:
    merged = ExecutionLimitsOverride(memory_bytes=268_435_456).merge_onto(_limits())
    assert merged.memory_bytes == 268_435_456
    assert merged.cpu_time_ms == 1000
    assert isinstance(merged, ExecutionLimits)


def test_empty_override_returns_the_baseline_unchanged() -> None:
    base = _limits()
    assert ExecutionLimitsOverride().merge_onto(base) == base


def test_override_bounds_match_execution_limits() -> None:
    with pytest.raises(ValidationError):
        ExecutionLimitsOverride(memory_bytes=4 * 1024**3)


def test_bundle_is_minimal() -> None:
    bundle = TestBundle(
        checker=CheckerId.EXACT,
        cases=(TestCase(id="a", args={"n": 1}, expected=1),),
    )
    assert set(bundle.model_dump(by_alias=True)) == {"bundleVersion", "checker", "cases"}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest packages/contracts/tests/test_execution_contract.py -v`
Expected: FAIL — `ImportError: cannot import name 'ExecutionLimitsOverride'`

- [ ] **Step 3: Implement the contract changes**

In `packages/contracts/algovio_contracts/enums.py`, add to `Language`:

```python
class Language(StrEnum):
    """Supported submission languages."""

    PYTHON = "python"
    TYPESCRIPT = "typescript"
    """Executed by Node's native type stripping. Plain JavaScript is valid
    TypeScript, so untyped solutions use this language too."""
```

Replace the contents of `packages/contracts/algovio_contracts/version.py` constants:

```python
EXECUTION_CONTRACT_VERSION: Final = "execution-contract/v2"
"""Version of the dispatcher <-> sandbox job/result contract."""

HARNESS_PYTHON_FUNCTION_V1: Final = "python-function-v1"
HARNESS_TYPESCRIPT_FUNCTION_V1: Final = "typescript-function-v1"

RUNTIME_PYTHON_313_V1: Final = "python-3.13-v1"
RUNTIME_NODE_24_V1: Final = "node-24-v1"
```

In `packages/contracts/algovio_contracts/execution.py`, add `Literal` to the `typing` import, then:

```python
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
```

Change `TestCase.args`'s docstring — it must no longer claim the values are keyword arguments:

```python
class TestCase(ContractModel):
    """A single test case.

    ``args`` maps parameter name to value. A harness binds them by keyword or
    positionally, using ``EntrypointSpec.params`` for the order; which one is a
    property of the harness, not of the data. ``expected`` is interpreted by
    the bundle's checker and may be ``None`` for checkers that validate a
    property of the answer rather than a literal value.
    """
```

Replace `TestBundle` and add `entrypoint` to `ExecutionManifest`:

```python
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
```

Export `ExecutionLimitsOverride` from `packages/contracts/algovio_contracts/__init__.py` alongside the existing execution exports.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest packages/contracts/tests/test_execution_contract.py -v`
Expected: PASS (8 tests)

- [ ] **Step 5: Mirror the contract in TypeScript**

In `packages/contracts/src/enums.ts`, change `languageSchema`:

```ts
export const languageSchema = z.enum(['python', 'typescript']);
```

In `packages/contracts/src/execution.ts:34`:

```ts
/** Version of the dispatcher <-> sandbox contract. */
export const EXECUTION_CONTRACT_VERSION = 'execution-contract/v2';
```

- [ ] **Step 6: Verify the whole suite still typechecks**

Run: `uv run mypy packages/contracts && pnpm run typecheck`
Expected: no errors. Other suites will fail at this point — that is expected; Task 2 onward repairs them.

- [ ] **Step 7: Commit**

```bash
git add packages/contracts/
git commit -m "feat(contracts): v2 execution contract with per-language entrypoints

Moves entrypoint and harness_version out of TestBundle and onto
ExecutionManifest, making a bundle language-independent: one bundle now
serves every language of a problem version.

Contract and bundle versions are Literal, not defaulted, so a runner
genuinely refuses versions it does not understand."
```

---

## Task 2: `problem.yaml` v2 schema and loader

**Files:**
- Modify: `packages/problem-schema/algovio_problem_schema/schema.py`
- Modify: `packages/problem-schema/algovio_problem_schema/loader.py`
- Test: `packages/problem-schema/tests/test_loader.py` (create)

**Interfaces:**
- Consumes: Task 1's `EntrypointSpec`, `ExecutionLimitsOverride`, `TestBundle`, `Language`.
- Produces: `SolutionManifest(runtime, harness, entrypoint, signature, starter, reference, limits: ExecutionLimitsOverride | None)`; `ProblemManifest.solutions: Mapping[Language, SolutionManifest]`; `ProblemManifest.schema_version: Literal[2]`; `LoadedSolution(manifest, starter_code, reference_code, limits: ExecutionLimits)`; `LoadedProblem.solutions: Mapping[Language, LoadedSolution]`. `LoadedProblem.statement`, `.public_bundle`, `.hidden_bundle`, `.bundle_for`, `.bundle_ref` are unchanged. `LoadedProblem.starter_code` and `.reference_code` are **removed**.

- [ ] **Step 1: Write the failing tests**

Create `packages/problem-schema/tests/test_loader.py`:

```python
"""Loading and validating v2 problem directories."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from algovio_contracts import Language
from algovio_problem_schema import ProblemContentError, load_problem

MANIFEST: dict = {
    "schema_version": 2,
    "slug": "sample",
    "title": "Sample",
    "difficulty": "easy",
    "status": "published",
    "version": 1,
    "checker": "exact",
    "limits": {
        "cpu_time_ms": 1000,
        "wall_time_ms": 2000,
        "memory_bytes": 268_435_456,
        "output_bytes": 65_536,
        "processes": 16,
    },
    "solutions": {
        "python": {
            "runtime": "python-3.13-v1",
            "harness": "python-function-v1",
            "entrypoint": {"class": "Solution", "method": "solve", "params": ["a", "b"]},
            "signature": "def solve(self, a: int, b: int) -> int",
            "starter": "starter.py",
            "reference": "reference.py",
        }
    },
}

CASES = [{"id": "c1", "args": {"a": 1, "b": 2}, "expected": 3}]


def write_problem(root: Path, manifest: dict, *, extra_files: dict[str, str] | None = None) -> Path:
    directory = root / manifest["slug"]
    directory.mkdir()
    (directory / "problem.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    (directory / "statement.md").write_text("# Sample", encoding="utf-8")
    (directory / "tests.public.json").write_text(json.dumps(CASES), encoding="utf-8")
    (directory / "tests.hidden.json").write_text(json.dumps(CASES), encoding="utf-8")
    (directory / "starter.py").write_text("class Solution:\n    def solve(self, a, b): ...\n", encoding="utf-8")
    (directory / "reference.py").write_text("class Solution:\n    def solve(self, a, b): return a + b\n", encoding="utf-8")
    for name, content in (extra_files or {}).items():
        (directory / name).write_text(content, encoding="utf-8")
    return directory


def test_loads_a_single_language_problem(tmp_path: Path) -> None:
    loaded = load_problem(write_problem(tmp_path, MANIFEST))
    assert set(loaded.solutions) == {Language.PYTHON}
    assert loaded.solutions[Language.PYTHON].limits.memory_bytes == 268_435_456


def test_bundle_carries_no_entrypoint(tmp_path: Path) -> None:
    loaded = load_problem(write_problem(tmp_path, MANIFEST))
    assert not hasattr(loaded.public_bundle, "entrypoint")
    assert loaded.public_bundle.bundle_version == 2


def test_per_language_limits_override_merges_over_the_baseline(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["solutions"]["typescript"] = {
        "runtime": "node-24-v1",
        "harness": "typescript-function-v1",
        "entrypoint": {"class": "Solution", "method": "solve", "params": ["a", "b"]},
        "signature": "solve(a: number, b: number): number",
        "starter": "starter.ts",
        "reference": "reference.ts",
        "limits": {"memory_bytes": 536_870_912},
    }
    directory = write_problem(
        tmp_path,
        manifest,
        extra_files={
            "starter.ts": "class Solution { solve(a: number, b: number): number { return 0; } }",
            "reference.ts": "class Solution { solve(a: number, b: number): number { return a + b; } }",
        },
    )
    loaded = load_problem(directory)
    assert loaded.solutions[Language.TYPESCRIPT].limits.memory_bytes == 536_870_912
    assert loaded.solutions[Language.TYPESCRIPT].limits.cpu_time_ms == 1000
    assert loaded.solutions[Language.PYTHON].limits.memory_bytes == 268_435_456


def test_rejects_params_that_do_not_match_case_args(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["solutions"]["python"]["entrypoint"]["params"] = ["a", "wrong"]
    with pytest.raises(ProblemContentError, match="params"):
        load_problem(write_problem(tmp_path, manifest))


def test_rejects_duplicate_params(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["solutions"]["python"]["entrypoint"]["params"] = ["a", "a"]
    with pytest.raises(ProblemContentError, match="duplicate"):
        load_problem(write_problem(tmp_path, manifest))


def test_rejects_an_empty_solutions_map(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["solutions"] = {}
    with pytest.raises(ProblemContentError):
        load_problem(write_problem(tmp_path, manifest))


def test_rejects_a_missing_starter_file(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["solutions"]["python"]["starter"] = "nope.py"
    with pytest.raises(ProblemContentError, match="starter"):
        load_problem(write_problem(tmp_path, manifest))


def test_rejects_a_node_budget_below_the_minimum(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["limits"]["memory_bytes"] = 134_217_728
    manifest["solutions"]["typescript"] = {
        "runtime": "node-24-v1",
        "harness": "typescript-function-v1",
        "entrypoint": {"class": "Solution", "method": "solve", "params": ["a", "b"]},
        "signature": "solve(a: number, b: number): number",
        "starter": "starter.ts",
        "reference": "reference.ts",
    }
    directory = write_problem(
        tmp_path,
        manifest,
        extra_files={
            "starter.ts": "class Solution { solve(a: number, b: number): number { return 0; } }",
            "reference.ts": "class Solution { solve(a: number, b: number): number { return a + b; } }",
        },
    )
    with pytest.raises(ProblemContentError, match="192"):
        load_problem(directory)


def test_rejects_schema_version_one(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["schema_version"] = 1
    with pytest.raises(ProblemContentError):
        load_problem(write_problem(tmp_path, manifest))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest packages/problem-schema/tests/test_loader.py -v`
Expected: FAIL — the manifest still requires top-level `language`/`runtime`/`harness`.

- [ ] **Step 3: Rewrite the manifest schema**

Replace the tail of `packages/problem-schema/algovio_problem_schema/schema.py` (keep `_ManifestModel` as it is; `PROBLEM_SCHEMA_VERSION` becomes `2`). Delete `ProblemFiles.starter` and `ProblemFiles.reference`:

```python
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
```

Imports to add: `Literal`, `Mapping` (from `collections.abc`), and `EntrypointSpec`, `ExecutionLimitsOverride` from `algovio_contracts`. `Language` is already imported.

- [ ] **Step 4: Rewrite the loader**

In `packages/problem-schema/algovio_problem_schema/loader.py`, replace `LoadedProblem` and `load_problem`:

```python
@dataclass(frozen=True, slots=True)
class LoadedSolution:
    """One language of a problem, read into memory."""

    language: Language
    manifest: SolutionManifest
    starter_code: str
    reference_code: str
    limits: ExecutionLimits
    """The problem's baseline limits with this solution's override applied."""


@dataclass(frozen=True, slots=True)
class LoadedProblem:
    """A problem directory read into memory and validated."""

    directory: Path
    manifest: ProblemManifest
    statement: str
    solutions: Mapping[Language, LoadedSolution]
    public_bundle: TestBundle
    hidden_bundle: TestBundle

    def bundle_for(self, mode: ExecutionMode) -> TestBundle:
        return self.public_bundle if mode is ExecutionMode.RUN else self.hidden_bundle

    def bundle_ref(self, mode: ExecutionMode) -> str:
        kind = "public" if mode is ExecutionMode.RUN else "hidden"
        return f"problems/{self.manifest.slug}/v{self.manifest.version}/tests.{kind}.json"


def load_problem(directory: Path) -> LoadedProblem:
    """Read ``directory`` as an Algovio problem.

    Raises :class:`ProblemContentError` with an actionable message for any
    missing file or schema violation.
    """
    manifest = _read_manifest(directory / "problem.yaml")
    files = manifest.files

    if manifest.slug != directory.name:
        raise ProblemContentError(
            f"{directory}: slug '{manifest.slug}' does not match directory name '{directory.name}'"
        )

    statement = _read_text(directory / files.statement, "statement")
    public_cases = _read_cases(directory / files.public_tests, hidden=False)
    hidden_cases = _read_cases(directory / files.hidden_tests, hidden=True)

    solutions = {
        language: _load_solution(directory, manifest, language, solution, public_cases + hidden_cases)
        for language, solution in manifest.solutions.items()
    }

    return LoadedProblem(
        directory=directory,
        manifest=manifest,
        statement=statement,
        solutions=solutions,
        public_bundle=_build_bundle(manifest, public_cases),
        hidden_bundle=_build_bundle(manifest, hidden_cases),
    )


def _load_solution(
    directory: Path,
    manifest: ProblemManifest,
    language: Language,
    solution: SolutionManifest,
    cases: tuple[TestCase, ...],
) -> LoadedSolution:
    params = solution.entrypoint.params
    if len(set(params)) != len(params):
        raise ProblemContentError(
            f"{directory}: {language} entrypoint has duplicate params: {list(params)}"
        )
    for case in cases:
        if set(params) != set(case.args):
            raise ProblemContentError(
                f"{directory}: {language} entrypoint params {list(params)} do not match "
                f"the arguments of case '{case.id}': {sorted(case.args)}"
            )

    limits = solution.limits.merge_onto(manifest.limits) if solution.limits else manifest.limits
    if solution.runtime.startswith("node-") and limits.memory_bytes < NODE_MIN_MEMORY_BYTES:
        raise ProblemContentError(
            f"{directory}: {language} needs at least {NODE_MIN_MEMORY_BYTES} bytes "
            f"({NODE_MIN_MEMORY_BYTES // 1024 // 1024} MiB) of memory, got {limits.memory_bytes}. "
            f"Below this V8 cannot reserve its address space and the process hangs. "
            f"Set solutions.{language}.limits.memory_bytes."
        )

    return LoadedSolution(
        language=language,
        manifest=solution,
        starter_code=_read_text(directory / solution.starter, f"{language} starter code"),
        reference_code=_read_text(directory / solution.reference, f"{language} reference solution"),
        limits=limits,
    )


def _build_bundle(manifest: ProblemManifest, cases: tuple[TestCase, ...]) -> TestBundle:
    return TestBundle(bundle_version=2, checker=manifest.checker, cases=cases)
```

Add `Language`, `ExecutionLimits` to the `algovio_contracts` import, `SolutionManifest`, `NODE_MIN_MEMORY_BYTES` to the schema import, and `Mapping` from `collections.abc`. Export `LoadedSolution` from `algovio_problem_schema/__init__.py`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest packages/problem-schema/tests/test_loader.py -v`
Expected: PASS (9 tests)

- [ ] **Step 6: Commit**

```bash
git add packages/problem-schema/
git commit -m "feat(problem-schema): per-language solutions in problem.yaml v2

Adds a solutions: map keyed by language, each with its own runtime,
harness, entrypoint, signature, starter, reference and optional limits
override.

Validation catches at authoring time what would otherwise be a silent
wrong answer: entrypoint params must match every case's argument keys
exactly, and a Node runtime below 192MiB is rejected because V8 hangs
rather than failing there."
```

---

## Task 3: Migrate `two-sum` to v2 and add its TypeScript solution

**Files:**
- Modify: `content/problems/two-sum/problem.yaml`
- Create: `content/problems/two-sum/starter.ts`, `content/problems/two-sum/reference.ts`
- Test: `packages/problem-schema/tests/test_two_sum_content.py` (create)

**Interfaces:**
- Consumes: Task 2's loader.
- Produces: `content/problems/two-sum` at `version: 2` with `python` and `typescript` solutions. The entrypoint method for TypeScript is `twoSum`; for Python it stays `two_sum`.

- [ ] **Step 1: Write the failing test**

Create `packages/problem-schema/tests/test_two_sum_content.py`:

```python
"""two-sum is the reference content: it must load and offer both languages."""

from __future__ import annotations

from pathlib import Path

from algovio_contracts import Language
from algovio_problem_schema import load_problem

TWO_SUM = Path(__file__).resolve().parents[3] / "content" / "problems" / "two-sum"


def test_two_sum_offers_both_languages() -> None:
    loaded = load_problem(TWO_SUM)
    assert set(loaded.solutions) == {Language.PYTHON, Language.TYPESCRIPT}


def test_two_sum_is_at_version_two() -> None:
    assert load_problem(TWO_SUM).manifest.version == 2


def test_typescript_gets_enough_memory_for_node() -> None:
    loaded = load_problem(TWO_SUM)
    assert loaded.solutions[Language.TYPESCRIPT].limits.memory_bytes >= 192 * 1024 * 1024
    assert loaded.solutions[Language.PYTHON].limits.memory_bytes == 134_217_728


def test_typescript_starter_has_no_default_or_rest_parameters() -> None:
    starter = load_problem(TWO_SUM).solutions[Language.TYPESCRIPT].starter_code
    assert "..." not in starter
    assert "=" not in starter.split("twoSum(")[1].split(")")[0]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest packages/problem-schema/tests/test_two_sum_content.py -v`
Expected: FAIL — `problem.yaml` is still v1.

- [ ] **Step 3: Rewrite `content/problems/two-sum/problem.yaml`**

```yaml
schema_version: 2
slug: two-sum
title: Two Sum
difficulty: easy
status: published
version: 2

patterns:
  - hash-map-lookup
  - complement-search
topics:
  - array
  - hash-table

checker: two_sum_indices

limits:
  cpu_time_ms: 1000
  wall_time_ms: 2000
  memory_bytes: 134217728
  output_bytes: 65536
  processes: 16

solutions:
  python:
    runtime: python-3.13-v1
    harness: python-function-v1
    entrypoint:
      class: Solution
      method: two_sum
      params: [nums, target]
    signature: "def two_sum(self, nums: list[int], target: int) -> list[int]"
    starter: starter.py
    reference: reference.py

  typescript:
    runtime: node-24-v1
    harness: typescript-function-v1
    entrypoint:
      class: Solution
      method: twoSum
      params: [nums, target]
    signature: "twoSum(nums: number[], target: number): number[]"
    starter: starter.ts
    reference: reference.ts
    limits:
      # Node's floor is ~40MiB RSS before user data. The 128MiB baseline is
      # below NODE_MIN_MEMORY_BYTES and would be rejected at load time.
      memory_bytes: 268435456

examples:
  - input: "nums = [2, 7, 11, 15], target = 9"
    output: "[0, 1]"
    explanation: "nums[0] + nums[1] == 2 + 7 == 9, so the answer is [0, 1]."
  - input: "nums = [3, 2, 4], target = 6"
    output: "[1, 2]"
    explanation: "nums[1] + nums[2] == 2 + 4 == 6."
  - input: "nums = [3, 3], target = 6"
    output: "[0, 1]"
    explanation: "The same value may be used twice as long as the indices differ."

constraints:
  - "2 <= len(nums) <= 10^4"
  - "-10^9 <= nums[i] <= 10^9"
  - "-10^9 <= target <= 10^9"
  - "Exactly one valid answer exists."
  - "You may not use the same element twice."

files:
  statement: statement.md
  public_tests: tests.public.json
  hidden_tests: tests.hidden.json
```

- [ ] **Step 4: Create the TypeScript solution files**

`content/problems/two-sum/starter.ts`:

```ts
class Solution {
  twoSum(nums: number[], target: number): number[] {
    // Your code here.
    return [];
  }
}
```

`content/problems/two-sum/reference.ts`:

```ts
class Solution {
  twoSum(nums: number[], target: number): number[] {
    const seen = new Map<number, number>();
    for (let i = 0; i < nums.length; i++) {
      const complement = target - nums[i];
      const found = seen.get(complement);
      if (found !== undefined) return [found, i];
      seen.set(nums[i], i);
    }
    return [];
  }
}
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest packages/problem-schema/tests/ -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add content/problems/two-sum/
git commit -m "feat(content): migrate two-sum to schema v2 with a TypeScript solution

Bumps version: 1 -> 2 so the v2-shaped bundle is written to a new object
key rather than overwriting the v1 bundle in place, which an in-flight
execution could still be reading.

TypeScript overrides memory_bytes to 256MiB: the 128MiB baseline sits
below the Node minimum and would be rejected at load time."
```

---

## Task 4: `problem_version_solutions` table and migration 0002

**Files:**
- Modify: `services/api/app/modules/problems/models.py`
- Modify: `services/api/app/models.py`
- Create: `services/api/alembic/versions/0002_per_language_solutions.py`
- Modify: `conftest.py:107-127`
- Test: `services/api/tests/test_migrations.py` (extend)

**Interfaces:**
- Consumes: Task 1's `Language`.
- Produces: `ProblemVersionSolution` with columns `id, problem_version_id, language, runtime_id, harness_version, entrypoint, signature, starter_code, limits_override`; `ProblemVersion.solutions: list[ProblemVersionSolution]` (`lazy="selectin"`, `order_by=language`); `ProblemVersion.solution_for(language) -> ProblemVersionSolution | None`. `ProblemVersion` **no longer has** `entrypoint`, `signature`, `starter_code`, `runtime_id`, `harness_version`.

- [ ] **Step 1: Write the failing tests**

Append to `services/api/tests/test_migrations.py`:

```python
def test_0002_moves_execution_config_into_solution_rows(alembic_config) -> None:
    """The upgrade must preserve existing Python config, not discard it."""
    command.upgrade(alembic_config, "0001_initial")
    engine = create_engine(alembic_config.get_main_option("sqlalchemy.url"))
    problem_id, version_id = uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO problems (id, slug, title, statement, difficulty, status, "
                "topics, patterns, examples, constraints, created_at, updated_at) VALUES "
                "(:id, 'p', 'P', 's', 'easy', 'published', '[]', '[]', '[]', '[]', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": str(problem_id)},
        )
        connection.execute(
            text(
                "INSERT INTO problem_versions (id, problem_id, version, entrypoint, signature, "
                "starter_code, runtime_id, harness_version, checker, limits, test_bundle_ref, "
                "public_test_bundle_ref, public_test_count, created_at) VALUES "
                "(:id, :problem_id, 1, :entrypoint, 'sig', 'code', 'python-3.13-v1', "
                "'python-function-v1', 'exact', '{}', 'h', 'p', 1, CURRENT_TIMESTAMP)"
            ),
            {
                "id": str(version_id),
                "problem_id": str(problem_id),
                "entrypoint": '{"class": "Solution", "method": "solve"}',
            },
        )

    command.upgrade(alembic_config, "0002_per_language_solutions")

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT language, runtime_id, harness_version, signature, starter_code, entrypoint "
                "FROM problem_version_solutions WHERE problem_version_id = :id"
            ),
            {"id": str(version_id)},
        ).one()
    assert row.language == "python"
    assert row.runtime_id == "python-3.13-v1"
    assert row.starter_code == "code"
    assert json.loads(row.entrypoint)["params"] == []


def test_0002_downgrade_refuses_when_typescript_submissions_exist(alembic_config) -> None:
    """Reversing the schema is not an application rollback once v2 has traffic."""
    command.upgrade(alembic_config, "0002_per_language_solutions")
    engine = create_engine(alembic_config.get_main_option("sqlalchemy.url"))
    _insert_typescript_submission(engine)

    with pytest.raises(RuntimeError, match="typescript"):
        command.downgrade(alembic_config, "0001_initial")


def test_0002_downgrade_refuses_a_version_without_a_python_row(alembic_config) -> None:
    command.upgrade(alembic_config, "0002_per_language_solutions")
    engine = create_engine(alembic_config.get_main_option("sqlalchemy.url"))
    _insert_typescript_only_version(engine)

    with pytest.raises(RuntimeError, match="no python solution"):
        command.downgrade(alembic_config, "0001_initial")
```

Add these module-level helpers to the same file (import `json`, `pytest`, `uuid4`, `create_engine`, `text` as needed):

```python
def _insert_problem_and_version(connection, problem_id, version_id) -> None:
    connection.execute(
        text(
            "INSERT INTO problems (id, slug, title, statement, difficulty, status, topics, "
            "patterns, examples, constraints, created_at, updated_at) VALUES "
            "(:id, :slug, 'P', 's', 'easy', 'published', '[]', '[]', '[]', '[]', "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {"id": str(problem_id), "slug": f"p-{str(problem_id)[:8]}"},
    )
    connection.execute(
        text(
            "INSERT INTO problem_versions (id, problem_id, version, checker, limits, "
            "test_bundle_ref, public_test_bundle_ref, public_test_count, created_at) VALUES "
            "(:id, :problem_id, 1, 'exact', '{}', 'h', 'p', 1, CURRENT_TIMESTAMP)"
        ),
        {"id": str(version_id), "problem_id": str(problem_id)},
    )


def _insert_solution(connection, version_id, language) -> None:
    connection.execute(
        text(
            "INSERT INTO problem_version_solutions (id, problem_version_id, language, runtime_id, "
            "harness_version, entrypoint, signature, starter_code, limits_override) VALUES "
            "(:id, :version_id, :language, 'r-v1', 'h-v1', :entrypoint, 'sig', 'code', NULL)"
        ),
        {
            "id": str(uuid4()),
            "version_id": str(version_id),
            "language": language,
            "entrypoint": json.dumps({"class": "Solution", "method": "solve", "params": []}),
        },
    )


def _insert_typescript_submission(engine) -> None:
    """A submission v1 code could not deserialise: its Language enum has no
    'typescript' member."""
    problem_id, version_id = uuid4(), uuid4()
    with engine.begin() as connection:
        _insert_problem_and_version(connection, problem_id, version_id)
        _insert_solution(connection, version_id, "python")
        _insert_solution(connection, version_id, "typescript")
        connection.execute(
            text(
                "INSERT INTO submissions (id, problem_id, problem_version_id, language, "
                "source_code, mode, status, created_at, updated_at) VALUES "
                "(:id, :problem_id, :version_id, 'typescript', 'x', 'submit', 'completed', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {
                "id": str(uuid4()),
                "problem_id": str(problem_id),
                "version_id": str(version_id),
            },
        )


def _insert_typescript_only_version(engine) -> None:
    """A version the v1 schema cannot represent: no python row to back-fill from."""
    problem_id, version_id = uuid4(), uuid4()
    with engine.begin() as connection:
        _insert_problem_and_version(connection, problem_id, version_id)
        _insert_solution(connection, version_id, "typescript")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest services/api/tests/test_migrations.py -v`
Expected: FAIL — revision `0002_per_language_solutions` does not exist.

- [ ] **Step 3: Add the model**

In `services/api/app/modules/problems/models.py`, delete the five columns from `ProblemVersion` (`entrypoint`, `signature`, `starter_code`, `runtime_id`, `harness_version`), then add:

```python
class ProblemVersionSolution(Base):
    """Everything about executing one language for one problem version.

    Part of the version's immutable snapshot: changing any of it requires a
    new problem version, not an in-place update.
    """

    __tablename__ = "problem_version_solutions"
    __table_args__ = (
        UniqueConstraint("problem_version_id", "language"),
        Index("ix_pvs_language", "language", "problem_version_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    problem_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("problem_versions.id", ondelete="CASCADE")
    )
    language: Mapped[Language] = mapped_column(StrEnumType(Language, 16))

    runtime_id: Mapped[str] = mapped_column(String(64))
    harness_version: Mapped[str] = mapped_column(String(64))
    entrypoint: Mapped[dict[str, Any]] = mapped_column(JsonColumn)
    signature: Mapped[str] = mapped_column(String(400))
    starter_code: Mapped[str] = mapped_column(Text)
    limits_override: Mapped[dict[str, Any] | None] = mapped_column(JsonColumn, nullable=True)

    version: Mapped[ProblemVersion] = relationship(back_populates="solutions")
```

Add to `ProblemVersion`:

```python
    solutions: Mapped[list[ProblemVersionSolution]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
        # `selectin`, not `joined`: a joined collection here would issue one
        # query per version on the list endpoint's N problems.
        lazy="selectin",
        order_by="ProblemVersionSolution.language",
    )

    def solution_for(self, language: Language) -> ProblemVersionSolution | None:
        return next((s for s in self.solutions if s.language is language), None)

    @property
    def languages(self) -> tuple[Language, ...]:
        return tuple(solution.language for solution in self.solutions)
```

Import `Index` from `sqlalchemy` and `Language` from `algovio_contracts`. Register `ProblemVersionSolution` in `services/api/app/models.py`'s imports and `__all__`.

- [ ] **Step 4: Write the migration**

Create `services/api/alembic/versions/0002_per_language_solutions.py`:

```python
"""Move per-language execution config into problem_version_solutions.

Revision ID: 0002_per_language_solutions
Revises: 0001_initial
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "0002_per_language_solutions"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "problem_version_solutions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "problem_version_id",
            sa.Uuid(),
            sa.ForeignKey("problem_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("runtime_id", sa.String(64), nullable=False),
        sa.Column("harness_version", sa.String(64), nullable=False),
        sa.Column("entrypoint", sa.JSON(), nullable=False),
        sa.Column("signature", sa.String(400), nullable=False),
        sa.Column("starter_code", sa.Text(), nullable=False),
        sa.Column("limits_override", sa.JSON(), nullable=True),
        sa.UniqueConstraint("problem_version_id", "language"),
    )
    op.create_index(
        "ix_pvs_language", "problem_version_solutions", ["language", "problem_version_id"]
    )

    # Backfill through Python rather than a JSON SQL expression: the migration
    # tests run on SQLite and a PostgreSQL-specific expression would break them.
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, entrypoint, signature, starter_code, runtime_id, harness_version "
            "FROM problem_versions"
        )
    ).fetchall()
    for row in rows:
        entrypoint = row.entrypoint if isinstance(row.entrypoint, dict) else json.loads(row.entrypoint)
        # v1 content predates positional invocation; the Python harness binds
        # by keyword, so an empty params list is correct for migrated rows.
        entrypoint.setdefault("params", [])
        connection.execute(
            sa.text(
                "INSERT INTO problem_version_solutions (id, problem_version_id, language, "
                "runtime_id, harness_version, entrypoint, signature, starter_code, limits_override) "
                "VALUES (:id, :version_id, 'python', :runtime_id, :harness_version, :entrypoint, "
                ":signature, :starter_code, NULL)"
            ),
            {
                "id": str(uuid4()),
                "version_id": str(row.id),
                "runtime_id": row.runtime_id,
                "harness_version": row.harness_version,
                "entrypoint": json.dumps(entrypoint),
                "signature": row.signature,
                "starter_code": row.starter_code,
            },
        )

    with op.batch_alter_table("problem_versions") as batch:
        for column in ("entrypoint", "signature", "starter_code", "runtime_id", "harness_version"):
            batch.drop_column(column)


def downgrade() -> None:
    """Reverse the schema. Supported only before the first TypeScript submission.

    Reversing the schema is not by itself an application rollback: v1 code
    cannot deserialise a TypeScript submission, and current_version_id still
    points at a v2-shaped bundle in object storage. A real rollback must also
    run the v1 seed artifact to repoint problems at their retained v1 versions.
    """
    connection = op.get_bind()

    typescript = connection.execute(
        sa.text("SELECT COUNT(*) FROM submissions WHERE language = 'typescript'")
    ).scalar_one()
    if typescript:
        raise RuntimeError(
            f"cannot downgrade: {typescript} typescript submission(s) exist and v1 code "
            f"cannot deserialise them. Rollback is supported only before the first "
            f"TypeScript submission; after that it needs a compatibility release."
        )

    orphans = connection.execute(
        sa.text(
            "SELECT pv.id FROM problem_versions pv WHERE NOT EXISTS ("
            "  SELECT 1 FROM problem_version_solutions s "
            "  WHERE s.problem_version_id = pv.id AND s.language = 'python')"
        )
    ).fetchall()
    if orphans:
        raise RuntimeError(
            f"cannot downgrade: {len(orphans)} problem version(s) have no python solution "
            f"and cannot be represented in the v1 schema: {[str(o.id) for o in orphans]}"
        )

    with op.batch_alter_table("problem_versions") as batch:
        batch.add_column(sa.Column("entrypoint", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("signature", sa.String(400), nullable=True))
        batch.add_column(sa.Column("starter_code", sa.Text(), nullable=True))
        batch.add_column(sa.Column("runtime_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("harness_version", sa.String(64), nullable=True))

    connection.execute(
        sa.text(
            "UPDATE problem_versions SET "
            "  entrypoint = (SELECT s.entrypoint FROM problem_version_solutions s "
            "                WHERE s.problem_version_id = problem_versions.id AND s.language = 'python'), "
            "  signature = (SELECT s.signature FROM problem_version_solutions s "
            "               WHERE s.problem_version_id = problem_versions.id AND s.language = 'python'), "
            "  starter_code = (SELECT s.starter_code FROM problem_version_solutions s "
            "                  WHERE s.problem_version_id = problem_versions.id AND s.language = 'python'), "
            "  runtime_id = (SELECT s.runtime_id FROM problem_version_solutions s "
            "                WHERE s.problem_version_id = problem_versions.id AND s.language = 'python'), "
            "  harness_version = (SELECT s.harness_version FROM problem_version_solutions s "
            "                     WHERE s.problem_version_id = problem_versions.id AND s.language = 'python')"
        )
    )

    with op.batch_alter_table("problem_versions") as batch:
        for column in ("entrypoint", "signature", "starter_code", "runtime_id", "harness_version"):
            batch.alter_column(column, nullable=False)

    op.drop_index("ix_pvs_language", table_name="problem_version_solutions")
    op.drop_table("problem_version_solutions")
```

- [ ] **Step 5: Update the root conftest**

In `conftest.py:107-127`, the `ProblemVersion(...)` construction sets the five removed columns. Replace it with a version plus a solution row per loaded language:

```python
        version = ProblemVersion(
            id=uuid.uuid4(),
            problem_id=problem.id,
            version=manifest.version,
            checker=manifest.checker,
            limits=manifest.limits.model_dump(by_alias=True),
            test_bundle_ref=loaded.bundle_ref(ExecutionMode.SUBMIT),
            public_test_bundle_ref=loaded.bundle_ref(ExecutionMode.RUN),
            public_test_count=len(loaded.public_bundle.cases),
        )
        db_session.add(version)
        await db_session.flush()

        for language, solution in loaded.solutions.items():
            db_session.add(
                ProblemVersionSolution(
                    id=uuid.uuid4(),
                    problem_version_id=version.id,
                    language=language,
                    runtime_id=solution.manifest.runtime,
                    harness_version=solution.manifest.harness,
                    entrypoint=solution.manifest.entrypoint.model_dump(by_alias=True),
                    signature=solution.manifest.signature,
                    starter_code=solution.starter_code,
                    limits_override=(
                        solution.manifest.limits.model_dump(by_alias=True, exclude_none=True)
                        if solution.manifest.limits
                        else None
                    ),
                )
            )
        await db_session.flush()
```

Import `ProblemVersionSolution` at the top of `conftest.py`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest services/api/tests/test_migrations.py -v`
Expected: PASS

- [ ] **Step 7: Verify the migration against PostgreSQL 17**

The suite runs on SQLite; this migration moves real data and uses JSON, constraints and column drops, so the production dialect gets one direct run.

```bash
docker run -d --rm --name algovio-mig -e POSTGRES_PASSWORD=algovio -e POSTGRES_USER=algovio \
  -e POSTGRES_DB=algovio -p 55432:5432 postgres:17-alpine
sleep 5
DATABASE_SYNC_URL=postgresql+psycopg://algovio:algovio@localhost:55432/algovio \
  uv run alembic -c services/api/alembic.ini upgrade head
DATABASE_SYNC_URL=postgresql+psycopg://algovio:algovio@localhost:55432/algovio \
  uv run alembic -c services/api/alembic.ini downgrade 0001_initial
docker stop algovio-mig
```

Expected: both commands exit 0.

- [ ] **Step 8: Commit**

```bash
git add services/api/ conftest.py
git commit -m "feat(db): per-language solution rows and migration 0002

Data migration, not a reset: existing versions keep their config as a
python solution row so historical submissions stay meaningful.

The downgrade refuses two cases it cannot represent losslessly — any
TypeScript submission, and any version without a python row — rather
than silently picking a solution."
```

---

## Task 5: Seed CLI — per-language upsert and snapshot immutability

**Files:**
- Modify: `services/api/app/cli/seed.py`
- Modify: `services/api/app/infrastructure/storage/s3.py` (add `get_if_exists`)
- Test: `services/api/tests/test_seed.py` (create)

**Interfaces:**
- Consumes: Task 2's `LoadedProblem.solutions`, Task 4's `ProblemVersionSolution`.
- Produces: `seed(settings, slugs, *, force: bool = False) -> int`; `SnapshotConflictError(ProblemContentError)` raised when a stored version differs from the loaded one; `TestBundleStore.get_if_exists(ref) -> TestBundle | None`.

- [ ] **Step 1: Write the failing tests**

Create `services/api/tests/test_seed.py`:

```python
"""Seeding is idempotent, and a published version is immutable."""

from __future__ import annotations

import pytest

from algovio_contracts import Language
from app.cli.seed import SnapshotConflictError, upsert_problem


async def test_seeding_twice_is_a_no_op(db_session, loaded_two_sum) -> None:
    await upsert_problem(db_session, loaded_two_sum)
    await db_session.flush()
    problem, created = await upsert_problem(db_session, loaded_two_sum)
    assert created is False
    assert {s.language for s in problem.current_version.solutions} == {
        Language.PYTHON,
        Language.TYPESCRIPT,
    }


async def test_changing_a_solution_without_bumping_the_version_is_refused(
    db_session, loaded_two_sum, mutate_solution
) -> None:
    await upsert_problem(db_session, loaded_two_sum)
    await db_session.flush()
    changed = mutate_solution(loaded_two_sum, Language.PYTHON, signature="def other(self) -> None")

    with pytest.raises(SnapshotConflictError, match="version"):
        await upsert_problem(db_session, changed)


async def test_removing_a_language_without_bumping_the_version_is_refused(
    db_session, loaded_two_sum, drop_solution
) -> None:
    await upsert_problem(db_session, loaded_two_sum)
    await db_session.flush()

    with pytest.raises(SnapshotConflictError, match="typescript"):
        await upsert_problem(db_session, drop_solution(loaded_two_sum, Language.TYPESCRIPT))


async def test_changing_baseline_limits_without_bumping_the_version_is_refused(
    db_session, loaded_two_sum, mutate_limits
) -> None:
    await upsert_problem(db_session, loaded_two_sum)
    await db_session.flush()

    with pytest.raises(SnapshotConflictError, match="limits"):
        await upsert_problem(db_session, mutate_limits(loaded_two_sum, cpu_time_ms=5000))


async def test_force_allows_an_overwrite_locally(db_session, loaded_two_sum, mutate_solution) -> None:
    await upsert_problem(db_session, loaded_two_sum)
    await db_session.flush()
    changed = mutate_solution(loaded_two_sum, Language.PYTHON, signature="def other(self) -> None")

    problem, _ = await upsert_problem(db_session, changed, force=True)
    python = problem.current_version.solution_for(Language.PYTHON)
    assert python is not None and python.signature == "def other(self) -> None"
```

Add these fixtures to `services/api/tests/conftest.py`:

```python
@pytest.fixture
def loaded_two_sum() -> LoadedProblem:
    return load_problem(TWO_SUM_DIR)


@pytest.fixture
def mutate_solution() -> Callable[..., LoadedProblem]:
    """Copy a loaded problem with one field of one solution changed."""

    def factory(loaded: LoadedProblem, language: Language, **changes: object) -> LoadedProblem:
        solution = loaded.solutions[language]
        manifest_changes = {k: v for k, v in changes.items() if k != "starter_code"}
        replaced = replace(
            solution,
            manifest=(
                solution.manifest.model_copy(update=manifest_changes)
                if manifest_changes
                else solution.manifest
            ),
            **{k: v for k, v in changes.items() if k == "starter_code"},
        )
        return replace(loaded, solutions={**loaded.solutions, language: replaced})

    return factory


@pytest.fixture
def drop_solution() -> Callable[[LoadedProblem, Language], LoadedProblem]:
    def factory(loaded: LoadedProblem, language: Language) -> LoadedProblem:
        remaining = {k: v for k, v in loaded.solutions.items() if k is not language}
        return replace(loaded, solutions=remaining)

    return factory


@pytest.fixture
def mutate_limits() -> Callable[..., LoadedProblem]:
    """Change the problem's *baseline* limits, which every solution inherits."""

    def factory(loaded: LoadedProblem, **changes: int) -> LoadedProblem:
        manifest = loaded.manifest.model_copy(
            update={"limits": loaded.manifest.limits.model_copy(update=changes)}
        )
        return replace(loaded, manifest=manifest)

    return factory
```

Imports for the file: `from dataclasses import replace`, `from collections.abc import Callable`, `from algovio_contracts import Language`, `from algovio_problem_schema import LoadedProblem, load_problem`. `TWO_SUM_DIR` already exists in the root `conftest.py` — re-declare it here or import it.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest services/api/tests/test_seed.py -v`
Expected: FAIL — `ImportError: cannot import name 'SnapshotConflictError'`

- [ ] **Step 3: Implement snapshot comparison and per-language upsert**

In `services/api/app/cli/seed.py`, add:

```python
class SnapshotConflictError(ProblemContentError):
    """A published problem version was changed without bumping its version."""


def _stored_snapshot(version: ProblemVersion) -> dict[str, Any]:
    """Everything about a stored version that affects execution."""
    return {
        "checker": str(version.checker),
        "limits": version.limits,
        "public_test_count": version.public_test_count,
        "test_bundle_ref": version.test_bundle_ref,
        "public_test_bundle_ref": version.public_test_bundle_ref,
        "solutions": {
            str(s.language): {
                "runtime_id": s.runtime_id,
                "harness_version": s.harness_version,
                "entrypoint": s.entrypoint,
                "signature": s.signature,
                "starter_code": s.starter_code,
                "limits_override": s.limits_override,
            }
            for s in version.solutions
        },
    }


def _loaded_snapshot(loaded: LoadedProblem) -> dict[str, Any]:
    """The same shape, built from content on disk."""
    manifest = loaded.manifest
    return {
        "checker": str(manifest.checker),
        "limits": manifest.limits.model_dump(by_alias=True),
        "public_test_count": len(loaded.public_bundle.cases),
        "test_bundle_ref": loaded.bundle_ref(ExecutionMode.SUBMIT),
        "public_test_bundle_ref": loaded.bundle_ref(ExecutionMode.RUN),
        "solutions": {
            str(language): {
                "runtime_id": solution.manifest.runtime,
                "harness_version": solution.manifest.harness,
                "entrypoint": solution.manifest.entrypoint.model_dump(by_alias=True),
                "signature": solution.manifest.signature,
                "starter_code": solution.starter_code,
                "limits_override": (
                    solution.manifest.limits.model_dump(by_alias=True, exclude_none=True)
                    if solution.manifest.limits
                    else None
                ),
            }
            for language, solution in loaded.solutions.items()
        },
    }


def _describe_difference(stored: dict[str, Any], loaded: dict[str, Any]) -> str:
    """A message naming what changed, so the author knows what to bump for."""
    changed = [key for key in loaded if key != "solutions" and stored.get(key) != loaded[key]]
    stored_langs, loaded_langs = set(stored["solutions"]), set(loaded["solutions"])
    for language in sorted(loaded_langs - stored_langs):
        changed.append(f"added {language}")
    for language in sorted(stored_langs - loaded_langs):
        changed.append(f"removed {language}")
    for language in sorted(stored_langs & loaded_langs):
        if stored["solutions"][language] != loaded["solutions"][language]:
            changed.append(f"changed {language}")
    return ", ".join(changed)
```

Rewrite `upsert_problem` so that **all comparison completes before any mutation**:

```python
async def upsert_problem(
    session: AsyncSession, loaded: LoadedProblem, *, force: bool = False
) -> tuple[Problem, bool]:
    """Create or update the problem row, its version and its solution rows.

    A stored version is an immutable execution snapshot: runtime, harness,
    entrypoint, signature, starter, limits and the set of languages all affect
    how a submission runs, so changing any of them requires a new version.
    """
    manifest = loaded.manifest
    existing = (
        (await session.scalars(select(Problem).where(Problem.slug == manifest.slug)))
        .unique()
        .one_or_none()
    )

    stored_version = None
    if existing is not None:
        stored_version = (
            await session.scalars(
                select(ProblemVersion).where(
                    ProblemVersion.problem_id == existing.id,
                    ProblemVersion.version == manifest.version,
                )
            )
        ).one_or_none()

    # Compare before touching anything: a half-applied change that then hits a
    # conflict would leave a snapshot that is neither the old nor the new one.
    if stored_version is not None and not force:
        difference = _describe_difference(_stored_snapshot(stored_version), _loaded_snapshot(loaded))
        if difference:
            raise SnapshotConflictError(
                f"{manifest.slug} v{manifest.version} is already published and differs "
                f"({difference}). Bump `version:` in problem.yaml instead of mutating a "
                f"published version, or pass --force (local environment only)."
            )

    problem = existing or Problem(id=uuid4(), slug=manifest.slug)
    problem.title = manifest.title
    problem.statement = loaded.statement
    problem.difficulty = manifest.difficulty
    problem.status = manifest.status
    problem.topics = list(manifest.topics)
    problem.patterns = list(manifest.patterns)
    problem.examples = [example.model_dump(by_alias=True) for example in manifest.examples]
    problem.constraints = list(manifest.constraints)
    if existing is None:
        session.add(problem)
    await session.flush()

    version = stored_version
    created_version = version is None
    if version is None:
        version = ProblemVersion(id=uuid4(), problem_id=problem.id, version=manifest.version)
        session.add(version)

    version.checker = manifest.checker
    version.limits = manifest.limits.model_dump(by_alias=True)
    version.test_bundle_ref = loaded.bundle_ref(ExecutionMode.SUBMIT)
    version.public_test_bundle_ref = loaded.bundle_ref(ExecutionMode.RUN)
    version.public_test_count = len(loaded.public_bundle.cases)
    await session.flush()

    by_language = {s.language: s for s in version.solutions}
    for language, solution in loaded.solutions.items():
        row = by_language.pop(language, None)
        if row is None:
            row = ProblemVersionSolution(
                id=uuid4(), problem_version_id=version.id, language=language
            )
            session.add(row)
        row.runtime_id = solution.manifest.runtime
        row.harness_version = solution.manifest.harness
        row.entrypoint = solution.manifest.entrypoint.model_dump(by_alias=True)
        row.signature = solution.manifest.signature
        row.starter_code = solution.starter_code
        row.limits_override = (
            solution.manifest.limits.model_dump(by_alias=True, exclude_none=True)
            if solution.manifest.limits
            else None
        )
    for orphan in by_language.values():
        await session.delete(orphan)
    await session.flush()

    if manifest.status is ProblemStatus.PUBLISHED:
        problem.current_version_id = version.id
    await session.flush()
    return problem, created_version
```

- [ ] **Step 4: Enforce bundle immutability in object storage**

Add to `TestBundleStore` in `services/api/app/infrastructure/storage/s3.py`:

```python
    async def get_if_exists(self, ref: str) -> TestBundle | None:
        """Read a bundle, or ``None`` when the key is absent."""
        try:
            return await self.get(ref)
        except ObjectStorageError:
            return None
```

Then in `upload_bundles`, compare as validated bundles rather than bytes:

```python
async def upload_bundles(problem: LoadedProblem, store: TestBundleStore, *, force: bool) -> None:
    """Write both bundles to object storage.

    A versioned key is immutable: comparing as validated `TestBundle` values
    rather than raw bytes means a harmless serialisation difference does not
    read as a conflict.
    """
    for mode in (ExecutionMode.RUN, ExecutionMode.SUBMIT):
        ref = problem.bundle_ref(mode)
        bundle = problem.bundle_for(mode)
        if not force:
            stored = await store.get_if_exists(ref)
            if stored is not None and stored != bundle:
                raise SnapshotConflictError(
                    f"{ref} already exists with different content. Bump `version:` in "
                    f"problem.yaml instead of mutating a published version, or pass "
                    f"--force (local environment only)."
                )
        await store.put(ref, bundle)
        logger.info("uploaded %s (%d cases)", ref, len(bundle.cases))
```

Add a `--force` argument in `main`, and gate it:

```python
    if args.force and settings.environment != "local":
        parser.error(
            f"--force overwrites a published version and is only allowed when "
            f"environment=local (this is {settings.environment})"
        )
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest services/api/tests/test_seed.py -v`
Expected: PASS (5 tests)

- [ ] **Step 6: Commit**

```bash
git add services/api/
git commit -m "feat(seed): per-language upsert with an immutable version snapshot

Solution config is as execution-affecting as the test bundle, so the
immutability rule now covers the whole snapshot — baseline limits,
checker, bundle refs and contents, public test count, and every field of
every solution row.

All comparison completes before any upload or database mutation, so a
conflict cannot leave a version half-applied."
```

---

## Task 6: REST API — per-language problem detail and submissions

**Files:**
- Modify: `packages/contracts/algovio_contracts/problems.py`
- Modify: `packages/contracts/src/problems.ts`
- Modify: `services/api/app/modules/problems/{repository,service,router}.py`
- Modify: `services/api/app/modules/submissions/service.py`
- Test: `services/api/tests/test_problems.py`, `services/api/tests/test_submissions.py`

**Interfaces:**
- Consumes: Task 4's `ProblemVersion.solutions`, `solution_for`, `languages`.
- Produces: `ProblemSolution(language, signature, starter_code)`; `ProblemSummary.languages: tuple[Language, ...]` (**required**, no default); `ProblemDetail.solutions: tuple[ProblemSolution, ...]` (min_length 1, replaces flat `signature`/`starter_code`); `ProblemRepository.list_published(language: Language | None = None)`; `GET /api/v1/problems?language=typescript`.

- [ ] **Step 1: Write the failing tests**

Append to `services/api/tests/test_problems.py`:

```python
async def test_detail_returns_one_solution_per_language(client, seeded_problem) -> None:
    response = await client.get("/api/v1/problems/two-sum")
    body = response.json()
    languages = {solution["language"] for solution in body["solutions"]}
    assert languages == {"python", "typescript"}
    assert sorted(body["languages"]) == ["python", "typescript"]


async def test_detail_no_longer_carries_a_flat_starter(client, seeded_problem) -> None:
    body = (await client.get("/api/v1/problems/two-sum")).json()
    assert "starterCode" not in body
    assert "signature" not in body


async def test_each_solution_carries_its_own_signature(client, seeded_problem) -> None:
    body = (await client.get("/api/v1/problems/two-sum")).json()
    by_language = {s["language"]: s for s in body["solutions"]}
    assert by_language["python"]["signature"].startswith("def two_sum")
    assert by_language["typescript"]["signature"].startswith("twoSum")
    assert "class Solution" in by_language["typescript"]["starterCode"]


async def test_list_filters_by_language(client, seeded_problem) -> None:
    assert len((await client.get("/api/v1/problems?language=typescript")).json()) == 1
    assert len((await client.get("/api/v1/problems?language=python")).json()) == 1


async def test_list_rejects_an_unknown_language(client, seeded_problem) -> None:
    assert (await client.get("/api/v1/problems?language=cobol")).status_code == 422
```

Append to `services/api/tests/test_submissions.py`:

```python
async def test_submitting_typescript_uses_the_typescript_runtime(client, seeded_problem) -> None:
    response = await client.post(
        "/api/v1/problems/two-sum/submit",
        json={"sourceCode": "class Solution { twoSum() { return []; } }", "language": "typescript"},
    )
    assert response.status_code == 202


async def test_submitting_an_undeclared_language_is_rejected(
    client, seeded_python_only_problem
) -> None:
    response = await client.post(
        "/api/v1/problems/python-only/submit",
        json={"sourceCode": "x", "language": "typescript"},
    )
    assert response.status_code == 422
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest services/api/tests/test_problems.py services/api/tests/test_submissions.py -v`
Expected: FAIL — `solutions` is not in the response.

- [ ] **Step 3: Update the response contracts**

In `packages/contracts/algovio_contracts/problems.py`:

```python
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
    languages: tuple[Language, ...]
    """Deliberately no default: a default would mask a backend that forgot to
    populate it, which is the bug the old hardcoded ``["python"]`` was. An
    unavailable problem may legitimately serialise an empty tuple."""


class ProblemDetail(ProblemSummary):
    """Everything the problem workspace needs to render and to submit."""

    statement: str
    examples: tuple[WorkedExample, ...] = ()
    constraints: tuple[str, ...] = ()
    problem_version_id: UUID
    version: int = Field(ge=1)
    solutions: tuple[ProblemSolution, ...] = Field(min_length=1)
    public_test_count: int = 0
```

Mirror in `packages/contracts/src/problems.ts`, with `languages` required (no `.default()`):

```ts
export const problemSolutionSchema = z.object({
  language: languageSchema,
  signature: z.string(),
  starterCode: z.string(),
});
export type ProblemSolution = z.infer<typeof problemSolutionSchema>;

export const problemSummarySchema = z.object({
  id: z.uuid(),
  slug: z.string(),
  title: z.string(),
  difficulty: difficultySchema,
  status: problemStatusSchema,
  topics: z.array(z.string()).default([]),
  patterns: z.array(z.string()).default([]),
  available: z.boolean().default(true),
  languages: z.array(languageSchema),
});

export const problemDetailSchema = problemSummarySchema.extend({
  statement: z.string(),
  examples: z.array(workedExampleSchema).default([]),
  constraints: z.array(z.string()).default([]),
  problemVersionId: z.uuid(),
  version: z.number().int().positive(),
  solutions: z.array(problemSolutionSchema).min(1),
  publicTestCount: z.number().int().nonnegative().default(0),
});
```

- [ ] **Step 4: Implement the repository filter and service mapping**

In `services/api/app/modules/problems/repository.py`, add the `EXISTS` filter — exposing `languages` alone does not make the endpoint filterable:

```python
    async def list_published(self, language: Language | None = None) -> list[Problem]:
        statement = select(Problem).where(Problem.status == ProblemStatus.PUBLISHED)
        if language is not None:
            statement = statement.where(
                exists().where(
                    ProblemVersionSolution.problem_version_id == Problem.current_version_id,
                    ProblemVersionSolution.language == language,
                )
            )
        return list((await self._session.scalars(statement.order_by(Problem.slug))).unique().all())
```

Import `exists` from `sqlalchemy` and `ProblemVersionSolution` from `.models`.

In `services/api/app/modules/problems/service.py`, derive both fields from the same rows so they cannot drift:

```python
def _languages(problem: Problem) -> tuple[Language, ...]:
    version = problem.current_version
    return version.languages if version is not None else ()


def _solutions(version: ProblemVersion) -> tuple[ProblemSolution, ...]:
    return tuple(
        ProblemSolution(
            language=solution.language,
            signature=solution.signature,
            starter_code=solution.starter_code,
        )
        for solution in version.solutions
    )
```

Use `_languages(problem)` when building both `ProblemSummary` and `ProblemDetail`, and `_solutions(version)` for the detail.

In `services/api/app/modules/problems/router.py`, add the query parameter:

```python
@router.get("", response_model=list[ProblemSummary])
async def list_problems(
    service: Annotated[ProblemService, Depends(get_problem_service)],
    language: Language | None = Query(default=None),
) -> list[ProblemSummary]:
    """List published problems, optionally only those offering ``language``."""
    return await service.list_problems(language=language)
```

An unknown value is rejected as `422` by FastAPI's enum validation, which is what the test asserts.

- [ ] **Step 5: Build the manifest from the solution row**

In `services/api/app/modules/submissions/service.py`, delete `_supported_languages` (it parsed the runtime id string) and use the row instead. In `create`:

```python
        solution = version.solution_for(request.language)
        if solution is None:
            raise UnprocessableError(
                f"language '{request.language}' is not supported for this problem"
            )
```

Pass `solution` into `_build_manifest`, and build from it:

```python
def _build_manifest(
    submission: Submission,
    execution: Execution,
    version: ProblemVersion,
    solution: ProblemVersionSolution,
    mode: ExecutionMode,
) -> ExecutionManifest:
    baseline = ExecutionLimits.model_validate(version.limits)
    limits = (
        ExecutionLimitsOverride.model_validate(solution.limits_override).merge_onto(baseline)
        if solution.limits_override
        else baseline
    )
    return ExecutionManifest(
        execution_id=execution.id,
        submission_id=submission.id,
        problem_version_id=version.id,
        attempt_number=execution.attempt_number,
        runtime_id=solution.runtime_id,
        language=submission.language,
        mode=mode,
        source_code=submission.source_code,
        test_bundle_ref=(
            version.public_test_bundle_ref if mode is ExecutionMode.RUN else version.test_bundle_ref
        ),
        harness_version=solution.harness_version,
        entrypoint=EntrypointSpec.model_validate(solution.entrypoint),
        limits=limits,
    )
```

`Execution.runtime_id` is set from `solution.runtime_id` rather than `version.runtime_id`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest services/api/tests/ -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add packages/contracts/ services/api/
git commit -m "feat(api): per-language problem detail and submission routing

ProblemDetail carries one solution per language instead of a flat
starter and signature. languages is required in both Pydantic and Zod —
a default would mask a backend omission, which is exactly what the old
hardcoded [\"python\"] did.

Adds ?language= backed by an EXISTS filter; exposing the field alone
would not have made the endpoint filterable."
```

---

## Task 7: Executor — runtime registry, memory policy, outcome ordering

**Files:**
- Create: `sandbox/local-runner/local_runner/runtimes.py`
- Modify: `sandbox/local-runner/local_runner/executor.py`
- Test: `sandbox/local-runner/tests/test_termination.py` (create), `sandbox/local-runner/tests/test_executor.py` (extend)

**Interfaces:**
- Consumes: Task 1's `ExecutionManifest.entrypoint`, `ExecutionLimits`.
- Produces: `MemoryPolicy` (`RLIMIT_AS`, `V8_OLD_SPACE`); `HarnessSpec(filename, language, memory_policy, build_argv)`; `lookup_harness(runtime_id, harness_version, language) -> HarnessSpec | None`; `classify_termination(returncode, timed_out, stderr_tail, policy) -> tuple[Verdict, str]`; `node_old_space_mb(memory_bytes) -> int`; constants `NODE_RSS_FLOOR_MB = 64`, `V8_OOM_PATTERNS`.

- [ ] **Step 1: Write the failing tests**

Create `sandbox/local-runner/tests/test_termination.py`:

```python
"""Termination classification, including the abort rules the vm context
makes unreachable from user code."""

from __future__ import annotations

import signal

import pytest

from algovio_contracts import Verdict
from local_runner.runtimes import MemoryPolicy, classify_termination, node_old_space_mb

V8_OOM = (
    "<--- Last few GCs --->\n"
    "FATAL ERROR: Reached heap limit Allocation failed - "
    "JavaScript heap out of memory\n"
)


def test_wall_timeout_outranks_everything() -> None:
    verdict, code = classify_termination(0, True, "", MemoryPolicy.V8_OLD_SPACE)
    assert verdict is Verdict.TIME_LIMIT_EXCEEDED
    assert code == "wall_timeout"


def test_sigabrt_with_a_v8_diagnostic_is_a_memory_limit() -> None:
    verdict, code = classify_termination(-signal.SIGABRT, False, V8_OOM, MemoryPolicy.V8_OLD_SPACE)
    assert verdict is Verdict.MEMORY_LIMIT_EXCEEDED
    assert code == "v8_oom"


def test_sigabrt_without_a_diagnostic_is_a_runtime_error() -> None:
    verdict, code = classify_termination(
        -signal.SIGABRT, False, "something else entirely", MemoryPolicy.V8_OLD_SPACE
    )
    assert verdict is Verdict.RUNTIME_ERROR
    assert code == "aborted"


def test_sigabrt_under_the_python_policy_is_not_reinterpreted() -> None:
    verdict, _ = classify_termination(-signal.SIGABRT, False, V8_OOM, MemoryPolicy.RLIMIT_AS)
    assert verdict is Verdict.SANDBOX_ERROR


@pytest.mark.parametrize(
    ("returncode", "expected"),
    [
        (-signal.SIGXCPU, Verdict.TIME_LIMIT_EXCEEDED),
        (-signal.SIGXFSZ, Verdict.OUTPUT_LIMIT_EXCEEDED),
        (-signal.SIGKILL, Verdict.MEMORY_LIMIT_EXCEEDED),
    ],
)
def test_signal_mapping_is_unchanged_for_both_policies(returncode: int, expected: Verdict) -> None:
    for policy in MemoryPolicy:
        assert classify_termination(returncode, False, "", policy)[0] is expected


def test_old_space_leaves_room_for_the_node_baseline() -> None:
    assert node_old_space_mb(256 * 1024 * 1024) == 192
    assert node_old_space_mb(192 * 1024 * 1024) == 128
```

Append to `sandbox/local-runner/tests/test_executor.py` — the regression for the pre-existing defect:

```python
WRITES_A_RESULT_THEN_HANGS = """
import json, os, time
class Solution:
    def two_sum(self, nums, target):
        return [0, 1]
"""


def test_a_result_written_before_a_timeout_does_not_win(
    executor: LocalExecutor, make_request: MakeRequest, limits: ExecutionLimits
) -> None:
    \"\"\"Process outcome outranks result.json.

    A solution that produces a verdict and then hangs was previously reported
    with its earlier verdict, because the executor read result.json before
    looking at how the child exited.
    \"\"\"
    source = """
class Solution:
    def two_sum(self, nums, target):
        import time
        time.sleep(30)
        return [0, 1]
"""
    request = make_request(source, overrides=limits.model_copy(update={"wall_time_ms": 500}))
    result = executor.execute(request)
    assert result.verdict is Verdict.TIME_LIMIT_EXCEEDED
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest sandbox/local-runner/tests/test_termination.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'local_runner.runtimes'`

- [ ] **Step 3: Create the runtime registry**

Create `sandbox/local-runner/local_runner/runtimes.py`:

```python
"""Runtime capabilities: which interpreter runs a harness, and how its memory
limit is actually enforced.

Memory enforcement is a property of the *runtime*, not of the language. V8
reserves a large virtual address space at start-up, so ``RLIMIT_AS`` — which
works correctly for CPython — makes Node hang indefinitely at small budgets and
abort at moderate ones. Attaching the policy to the runtime keeps that fact in
one place instead of spreading language conditionals through the executor.
"""

from __future__ import annotations

import signal
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from algovio_contracts import ExecutionLimits, Language, Verdict

NODE_RSS_FLOOR_MB = 64
"""Headroom reserved for Node itself before user data.

Measured: ~40MiB RSS for a bare process, ~57MiB for a harness-shaped module.
"""

MIN_OLD_SPACE_MB = 32

V8_OOM_PATTERNS = ("JavaScript heap out of memory", "Fatal process out of memory")
"""Diagnostics V8 prints when it aborts for lack of memory.

Matched against a raw stderr tail rather than the user-facing preview: a fatal
diagnostic appears at the very end and must stay detectable after a solution
has produced output of its own.
"""


class MemoryPolicy(StrEnum):
    RLIMIT_AS = "rlimit_as"
    """POSIX address-space cap. Correct for CPython."""

    V8_OLD_SPACE = "v8_old_space"
    """``--max-old-space-size``. RLIMIT_AS must NOT be set for this runtime."""


def node_old_space_mb(memory_bytes: int) -> int:
    """V8 old-space budget for a total memory budget.

    Approximate by construction: old space is not RSS. ``memory_bytes`` stays
    the intended total budget and the container cgroup is the hard backstop;
    an exact boundary is a production/Firecracker responsibility.
    """
    return max(MIN_OLD_SPACE_MB, memory_bytes // (1024 * 1024) - NODE_RSS_FLOOR_MB)


def _python_argv(limits: ExecutionLimits) -> list[str]:
    return ["-I", "-B", "harness.py", "payload.json"]


def _node_argv(limits: ExecutionLimits) -> list[str]:
    return [
        # stripTypeScriptTypes is experimental and prints a warning that would
        # otherwise land in the user's stderr preview.
        "--disable-warning=ExperimentalWarning",
        f"--max-old-space-size={node_old_space_mb(limits.memory_bytes)}",
        "harness.ts",
        "payload.json",
    ]


@dataclass(frozen=True, slots=True)
class HarnessSpec:
    filename: str
    language: Language
    memory_policy: MemoryPolicy
    build_argv: Callable[[ExecutionLimits], list[str]]


_SPECS: dict[tuple[str, str], HarnessSpec] = {
    ("python-3.13-v1", "python-function-v1"): HarnessSpec(
        "python_function_v1.py", Language.PYTHON, MemoryPolicy.RLIMIT_AS, _python_argv
    ),
    ("node-24-v1", "typescript-function-v1"): HarnessSpec(
        "typescript_function_v1.ts", Language.TYPESCRIPT, MemoryPolicy.V8_OLD_SPACE, _node_argv
    ),
}


def lookup_harness(runtime_id: str, harness_version: str, language: Language) -> HarnessSpec | None:
    """Resolve a manifest's runtime, harness and language to a spec.

    Keyed by ``(runtime, harness)`` rather than harness alone so one harness
    revision cannot silently serve a future runtime, and the language is
    checked too so a mismatched manifest is rejected rather than executed.
    """
    spec = _SPECS.get((runtime_id, harness_version))
    if spec is None or spec.language is not language:
        return None
    return spec


def classify_termination(
    returncode: int, timed_out: bool, stderr_tail: str, policy: MemoryPolicy
) -> tuple[Verdict, str]:
    """Map how a child died onto a verdict."""
    if timed_out:
        return Verdict.TIME_LIMIT_EXCEEDED, "wall_timeout"
    if returncode == -signal.SIGXCPU:
        return Verdict.TIME_LIMIT_EXCEEDED, "cpu_timeout"
    if returncode == -signal.SIGXFSZ:
        return Verdict.OUTPUT_LIMIT_EXCEEDED, "file_size_limit"
    if returncode == -signal.SIGKILL:
        # The kernel OOM killer and a cgroup memory limit both land here.
        return Verdict.MEMORY_LIMIT_EXCEEDED, "killed"
    if policy is MemoryPolicy.V8_OLD_SPACE and returncode in (-signal.SIGABRT, 134):
        # Only an abort carrying a V8 out-of-memory diagnostic is a memory
        # limit. Any other abort is the user's or the harness's doing.
        if any(pattern in stderr_tail for pattern in V8_OOM_PATTERNS):
            return Verdict.MEMORY_LIMIT_EXCEEDED, "v8_oom"
        return Verdict.RUNTIME_ERROR, "aborted"
    return Verdict.SANDBOX_ERROR, f"exit_{returncode}"
```

- [ ] **Step 4: Rewire the executor**

In `sandbox/local-runner/local_runner/executor.py`:

1. Delete the `_HARNESSES` dict; import from `local_runner.runtimes`.
2. `ExecutorConfig` gains `node_executable: str = "node"`.
3. In `execute`, replace the harness lookup:

```python
        spec = lookup_harness(manifest.runtime_id, manifest.harness_version, manifest.language)
        if spec is None:
            return _failure(
                request,
                Verdict.SANDBOX_ERROR,
                f"unknown runtime/harness/language combination: "
                f"{manifest.runtime_id} / {manifest.harness_version} / {manifest.language}",
                error_code="unknown_harness",
            )
```

4. The payload gains the entrypoint, which now lives on the manifest:

```python
        payload = {
            "sourceCode": manifest.source_code,
            "entrypoint": manifest.entrypoint.model_dump(by_alias=True, mode="json"),
            "testBundle": request.test_bundle.model_dump(by_alias=True, mode="json"),
            "limits": limits.model_dump(by_alias=True, mode="json"),
        }
```

The harness file is copied to `harness.py` or `harness.ts` according to `spec.filename`'s suffix.

5. Build argv from the spec:

```python
        interpreter = (
            self._config.python_executable
            if spec.memory_policy is MemoryPolicy.RLIMIT_AS
            else self._config.node_executable
        )
        argv = [interpreter, *spec.build_argv(limits)]
```

6. `_rlimit_setter` takes the policy and skips `RLIMIT_AS` for Node:

```python
def _rlimit_setter(
    limits: ExecutionLimits, apply_process_limit: bool, policy: MemoryPolicy
) -> Any:
    """Build the ``preexec_fn`` that applies POSIX limits in the child."""

    cpu_seconds = max(1, -(-limits.cpu_time_ms // 1000))
    address_space = limits.memory_bytes
    file_size = max(limits.output_bytes * 4, 1 << 20)
    processes = limits.processes
    # V8 reserves a large virtual address space at start-up. Under RLIMIT_AS
    # Node hangs at small budgets and aborts at moderate ones, so its memory
    # limit is enforced by --max-old-space-size instead.
    apply_address_space = policy is MemoryPolicy.RLIMIT_AS

    def apply_limits() -> None:  # pragma: no cover - runs in the forked child
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        if apply_address_space:
            resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_size, file_size))
        if apply_process_limit:
            resource.setrlimit(resource.RLIMIT_NPROC, (processes, processes))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.umask(0o077)

    return apply_limits
```

7. **Reorder the outcome check.** Replace the block that reads `result.json` first:

```python
        wall_time_ms = int((time.monotonic() - started) * 1000)
        stderr_preview = _read_capped(stderr_path, limits.output_bytes)
        stdout_preview = _read_capped(stdout_path, limits.output_bytes)

        # Process outcome outranks result.json. A solution that writes a
        # verdict and then hangs or exhausts memory must not keep the earlier
        # verdict just because the file exists.
        if timed_out or returncode != 0:
            stderr_tail = _read_tail(stderr_path, _STDERR_TAIL_BYTES)
            verdict, error_code = classify_termination(
                returncode, timed_out, stderr_tail, spec.memory_policy
            )
            return ExecutionResult(
                execution_id=manifest.execution_id,
                attempt_number=manifest.attempt_number,
                verdict=verdict,
                tests_total=len(request.test_bundle.cases),
                tests_passed=0,
                wall_time_ms=wall_time_ms,
                stdout_preview=stdout_preview,
                stderr_preview=stderr_preview,
                error_code=error_code,
            )

        harness_result = _read_result(workspace / "result.json")
        if harness_result is None:
            return _failure(
                request,
                Verdict.SANDBOX_ERROR,
                "the harness exited cleanly without writing a result",
                error_code="missing_result",
            )
        return _from_harness(request, harness_result, wall_time_ms)
```

8. Add the raw-tail reader and its constant:

```python
_STDERR_TAIL_BYTES = 8192
"""Raw stderr kept for diagnostics, independent of the user-facing preview.

A V8 fatal error prints at the very end, so it must stay reachable after a
solution has filled the preview with its own output.
"""


def _read_tail(path: Path, limit: int) -> str:
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - limit))
            raw = handle.read()
    except OSError:
        return ""
    return raw.decode("utf-8", "replace")
```

- [ ] **Step 5: Preflight the contract version before validating the manifest**

`SpoolLayout.claim_next` calls `ExecutionRequest.model_validate(payload)`. Now that `contract_version` is a `Literal`, a v1 payload raises an opaque `ValidationError` *before* the version mismatch can be reported — the documented "refuse versions it does not understand" behaviour would never be reached.

Add to `sandbox/local-runner/local_runner/spool.py`:

```python
class ContractMismatchError(RuntimeError):
    """A job was written by a dispatcher speaking a different contract version."""

    def __init__(self, found: str, execution_id: str | None) -> None:
        super().__init__(
            f"job declares contract version {found!r}, this runner speaks "
            f"{EXECUTION_CONTRACT_VERSION!r}"
        )
        self.found = found
        self.execution_id = execution_id


def _preflight(payload: dict[str, Any]) -> None:
    """Check the version before the model rejects the payload for shape.

    The manifest's ``contract_version`` is a ``Literal``, so validating first
    would turn a version mismatch into an unreadable field error.
    """
    manifest = payload.get("manifest")
    manifest = manifest if isinstance(manifest, dict) else {}
    found = manifest.get("contractVersion") or manifest.get("contract_version")
    if found != EXECUTION_CONTRACT_VERSION:
        execution_id = manifest.get("executionId") or manifest.get("execution_id")
        raise ContractMismatchError(str(found), str(execution_id) if execution_id else None)
```

Call `_preflight(payload)` in `claim_next` before `ExecutionRequest.model_validate(payload)`, and let `RunnerService.run_once` catch both `ContractMismatchError` and `ValidationError`. A malformed job must fail its execution cleanly rather than wedging the loop:

```python
        try:
            claimed = await asyncio.to_thread(self._spool.claim_next)
        except ContractMismatchError as mismatch:
            # Publish a result when we can identify the execution, so the
            # dispatcher records a failure instead of waiting for a timeout.
            logger.error("rejecting job: %s", mismatch)
            if mismatch.execution_id is not None:
                await asyncio.to_thread(
                    self._spool.publish_failure, mismatch.execution_id, str(mismatch)
                )
            return True
```

Add a matching test in `sandbox/local-runner/tests/test_spool.py`:

```python
def test_a_v1_job_is_rejected_with_a_version_message(tmp_path: Path) -> None:
    layout = SpoolLayout(tmp_path)
    layout.ensure()
    (layout.jobs / "abc-1.json").write_text(
        json.dumps(
            {
                "manifest": {"contractVersion": "execution-contract/v1", "executionId": "abc"},
                "testBundle": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ContractMismatchError) as caught:
        layout.claim_next()
    assert "execution-contract/v1" in str(caught.value)
    assert caught.value.execution_id == "abc"
```

Implement `publish_failure(execution_id, message)` on `SpoolLayout` as a thin wrapper that writes an `ExecutionResult` with `Verdict.SANDBOX_ERROR` and `error_code="contract_mismatch"`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest sandbox/local-runner/tests/ -v`
Expected: PASS, including the new Python timeout regression and the contract preflight.

- [ ] **Step 7: Commit**

```bash
git add sandbox/local-runner/
git commit -m "fix(sandbox): runtime-keyed memory policy and outcome ordering

RLIMIT_AS is incompatible with V8: at 128MiB Node hangs indefinitely
rather than failing, which would reach the user as TIME_LIMIT_EXCEEDED
for code that never ran. Memory enforcement is now a runtime capability,
with Node using --max-old-space-size.

Also fixes a pre-existing defect: the executor read result.json before
checking how the child exited, so a solution that wrote a verdict and
then hung kept the earlier verdict. Affected Python too; the regression
test is written against Python for that reason.

The contract version is preflighted before manifest validation, so a v1
job produces a version-mismatch message rather than an opaque field
error from the new Literal."
```

---

## Task 8: The TypeScript harness

**Files:**
- Create: `sandbox/local-runner/local_runner/harness/typescript_function_v1.ts`
- Modify: `sandbox/local-runner/local_runner/harness/python_function_v1.py` (read entrypoint from the payload)
- Test: `sandbox/local-runner/tests/test_typescript_harness.py` (create)

**Interfaces:**
- Consumes: Task 7's registry and payload shape.
- Produces: a harness that reads `payload.json` (`sourceCode`, `entrypoint`, `testBundle`, `limits`) and writes `result.json` with the same keys the Python harness writes: `harnessVersion, verdict, errorCode, testsTotal, testsPassed, cases, stdout, stderr, outputTruncated, wallTimeMs, cpuTimeMs, memoryBytes`.

- [ ] **Step 1: Write the failing tests**

Create `sandbox/local-runner/tests/test_typescript_harness.py`:

```python
"""Integration tests for the TypeScript harness — a real node child process."""

from __future__ import annotations

import shutil

import pytest

from algovio_contracts import ExecutionLimits, Verdict

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

ACCEPTED = """
class Solution {
  twoSum(nums: number[], target: number): number[] {
    const seen = new Map<number, number>();
    for (let i = 0; i < nums.length; i++) {
      const found = seen.get(target - nums[i]);
      if (found !== undefined) return [found, i];
      seen.set(nums[i], i);
    }
    return [];
  }
}
"""

WRONG_ANSWER = "class Solution { twoSum(nums: number[], t: number): number[] { return [0, 1]; } }"

SYNTAX_ERROR = "class Solution { twoSum(nums: number[] { return []; } }"

NON_ERASABLE = "enum Direction { Up } class Solution { twoSum(): number[] { return []; } }"

RUNTIME_ERROR = """
class Solution {
  twoSum(nums: number[], target: number): number[] {
    throw new Error("deliberate failure");
  }
}
"""

ASYNC_SOLUTION = """
class Solution {
  async twoSum(nums: number[], target: number): Promise<number[]> {
    const seen = new Map<number, number>();
    for (let i = 0; i < nums.length; i++) {
      const found = seen.get(target - nums[i]);
      if (found !== undefined) return [found, i];
      seen.set(nums[i], i);
    }
    return [];
  }
}
"""

MISSING_CLASS = "function twoSum(nums: number[], t: number): number[] { return [0, 1]; }"

EXCESSIVE_STDOUT = """
class Solution {
  twoSum(nums: number[], target: number): number[] {
    for (let i = 0; i < 200000; i++) console.log("x".repeat(512));
    return [0, 1];
  }
}
"""

INFINITE_LOOP = "class Solution { twoSum(): number[] { for (;;) {} } }"


def test_accepted(ts_executor, make_ts_request, two_sum_public_bundle) -> None:
    result = ts_executor.execute(make_ts_request(ACCEPTED))
    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == result.tests_total


def test_wrong_answer(ts_executor, make_ts_request) -> None:
    assert ts_executor.execute(make_ts_request(WRONG_ANSWER)).verdict is Verdict.WRONG_ANSWER


def test_syntax_error_is_a_compilation_error(ts_executor, make_ts_request) -> None:
    result = ts_executor.execute(make_ts_request(SYNTAX_ERROR))
    assert result.verdict is Verdict.COMPILATION_ERROR


def test_non_erasable_syntax_is_a_compilation_error(ts_executor, make_ts_request) -> None:
    result = ts_executor.execute(make_ts_request(NON_ERASABLE))
    assert result.verdict is Verdict.COMPILATION_ERROR
    assert "enum" in result.stderr_preview.lower()


def test_runtime_error_reports_the_user_line(ts_executor, make_ts_request) -> None:
    result = ts_executor.execute(make_ts_request(RUNTIME_ERROR))
    assert result.verdict is Verdict.RUNTIME_ERROR
    assert "solution.ts" in result.stderr_preview
    assert "harness" not in result.stderr_preview


def test_an_async_solution_is_awaited(ts_executor, make_ts_request) -> None:
    assert ts_executor.execute(make_ts_request(ASYNC_SOLUTION)).verdict is Verdict.ACCEPTED


def test_a_missing_class_is_reported(ts_executor, make_ts_request) -> None:
    result = ts_executor.execute(make_ts_request(MISSING_CLASS))
    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "missing_entrypoint"


def test_excessive_output_is_capped(ts_executor, make_ts_request) -> None:
    assert ts_executor.execute(make_ts_request(EXCESSIVE_STDOUT)).verdict is (
        Verdict.OUTPUT_LIMIT_EXCEEDED
    )


def test_an_infinite_loop_times_out(ts_executor, make_ts_request, ts_limits) -> None:
    request = make_ts_request(
        INFINITE_LOOP, overrides=ts_limits.model_copy(update={"wall_time_ms": 1000})
    )
    assert ts_executor.execute(request).verdict is Verdict.TIME_LIMIT_EXCEEDED


def test_eval_is_unavailable_in_the_context(ts_executor, make_ts_request) -> None:
    source = 'class Solution { twoSum(): number[] { return eval("[0,1]"); } }'
    assert ts_executor.execute(make_ts_request(source)).verdict is Verdict.RUNTIME_ERROR
```

Add to `sandbox/local-runner/tests/conftest.py`:

```python
@pytest.fixture
def ts_limits() -> ExecutionLimits:
    """Node needs more headroom than Python; below 192MiB V8 cannot start."""
    return ExecutionLimits(
        cpu_time_ms=2000,
        wall_time_ms=4000,
        memory_bytes=256 * 1024 * 1024,
        output_bytes=16 * 1024,
        processes=32,
    )


@pytest.fixture
def make_ts_request(
    two_sum_public_bundle: TestBundle, ts_limits: ExecutionLimits
) -> Callable[..., ExecutionRequest]:
    def factory(
        source_code: str,
        *,
        bundle: TestBundle | None = None,
        mode: ExecutionMode = ExecutionMode.RUN,
        overrides: ExecutionLimits | None = None,
    ) -> ExecutionRequest:
        return ExecutionRequest(
            manifest=ExecutionManifest(
                execution_id=uuid4(),
                submission_id=uuid4(),
                problem_version_id=uuid4(),
                attempt_number=1,
                runtime_id="node-24-v1",
                language=Language.TYPESCRIPT,
                mode=mode,
                source_code=source_code,
                test_bundle_ref="problems/two-sum/v2/tests.public.json",
                harness_version="typescript-function-v1",
                entrypoint=EntrypointSpec.model_validate(
                    {"class": "Solution", "method": "twoSum", "params": ["nums", "target"]}
                ),
                limits=overrides or ts_limits,
            ),
            test_bundle=bundle or two_sum_public_bundle,
        )

    return factory


@pytest.fixture
def ts_executor(tmp_path: Path):
    from local_runner.executor import ExecutorConfig, LocalExecutor

    return LocalExecutor(
        ExecutorConfig(
            workspace_root=tmp_path / "workspace",
            apply_rlimits=True,
            apply_process_limit=IN_SANDBOX_CONTAINER,
        )
    )
```

Also update the existing `make_request` fixture to pass `entrypoint=EntrypointSpec.model_validate({"class": "Solution", "method": "two_sum", "params": ["nums", "target"]})`, since the manifest now requires it.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest sandbox/local-runner/tests/test_typescript_harness.py -v`
Expected: FAIL — `unknown_harness`, the harness file does not exist.

- [ ] **Step 3: Write the harness**

Create `sandbox/local-runner/local_runner/harness/typescript_function_v1.ts`:

```ts
/**
 * Test harness `typescript-function-v1`.
 *
 * Copied into the sandbox workspace and executed there as a standalone script.
 * It must therefore import nothing outside `node:` builtins, import nothing
 * from the runner, and never throw out of `main` — every outcome is a
 * structured JSON result.
 *
 * Contract with the executor:
 *
 *     node --disable-warning=ExperimentalWarning --max-old-space-size=<mb> \
 *          harness.ts payload.json
 *
 * The harness writes `result.json` next to the payload and exits 0 for every
 * *user* outcome, including a wrong answer. A non-zero exit means the harness
 * itself failed and the executor reports `sandbox_error`.
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
import { dirname, resolve } from 'node:path';
import { createContext, Script } from 'node:vm';

const HARNESS_VERSION = 'typescript-function-v1';

const VERDICT_ACCEPTED = 'accepted';
const VERDICT_WRONG_ANSWER = 'wrong_answer';
const VERDICT_COMPILATION_ERROR = 'compilation_error';
const VERDICT_RUNTIME_ERROR = 'runtime_error';
const VERDICT_OUTPUT_LIMIT_EXCEEDED = 'output_limit_exceeded';

const MAX_MESSAGE_CHARS = 2000;
const MAX_VALUE_REPR_CHARS = 400;

/**
 * A text sink that stops storing data past `limit` bytes.
 *
 * User code that prints in a loop must not exhaust the sandbox's memory before
 * the wall-clock timeout fires, so the buffer is capped rather than truncated
 * at the end.
 */
class BoundedWriter {
  private chunks: string[] = [];
  private size = 0;
  truncated = false;

  constructor(private readonly limit: number) {}

  write(text: string): void {
    const encoded = Buffer.byteLength(text, 'utf8');
    const remaining = this.limit - this.size;
    if (remaining <= 0) {
      this.truncated = true;
      return;
    }
    let slice = text;
    if (encoded > remaining) {
      this.truncated = true;
      slice = text.slice(0, remaining);
    }
    this.chunks.push(slice);
    this.size += Buffer.byteLength(slice, 'utf8');
  }

  value(): string {
    return this.chunks.join('');
  }
}

/** Reduce a value to plain data using harness-realm operations only.
 *
 * User code runs in its own vm context and can replace its own intrinsics, so
 * a returned object's own `map`/`sort`/`toJSON` are never called. Index access
 * and harness-realm `Array.isArray`/`Object.keys` are cross-realm safe.
 */
function normalise(value: unknown, depth = 0): unknown {
  if (depth > 64) return '<too deep>';
  if (value === null) return null;
  const type = typeof value;
  if (type === 'number' || type === 'boolean' || type === 'string') return value;
  if (type === 'bigint') return String(value);
  if (type === 'undefined' || type === 'function' || type === 'symbol') return null;
  if (Array.isArray(value)) {
    const out: unknown[] = [];
    for (let i = 0; i < (value as unknown[]).length; i++) {
      out.push(normalise((value as unknown[])[i], depth + 1));
    }
    return out;
  }
  if (type === 'object') {
    const out: Record<string, unknown> = {};
    for (const key of Object.keys(value as object)) {
      out[key] = normalise((value as Record<string, unknown>)[key], depth + 1);
    }
    return out;
  }
  return null;
}

function short(value: unknown): string {
  let text: string;
  try {
    text = JSON.stringify(normalise(value)) ?? String(value);
  } catch {
    return '<unrepresentable>';
  }
  return text.length > MAX_VALUE_REPR_CHARS ? `${text.slice(0, MAX_VALUE_REPR_CHARS)}…` : text;
}

function deepEqual(a: unknown, b: unknown): boolean {
  return JSON.stringify(normalise(a)) === JSON.stringify(normalise(b));
}

type CheckResult = [boolean, string | null];
type Checker = (args: Record<string, unknown>, expected: unknown, actual: unknown) => CheckResult;

const CHECKERS: Record<string, Checker> = {
  exact(_args, expected, actual) {
    if (deepEqual(expected, actual)) return [true, null];
    return [false, `expected ${short(expected)}, got ${short(actual)}`];
  },

  unordered(_args, expected, actual) {
    if (!Array.isArray(actual)) return [false, `expected a sequence, got ${typeof actual}`];
    const key = (items: unknown) =>
      (normalise(items) as unknown[]).map((item) => JSON.stringify(item)).sort();
    if (deepEqual(key(expected), key(actual))) return [true, null];
    return [false, `expected the elements of ${short(expected)}, got ${short(actual)}`];
  },

  two_sum_indices(args, _expected, actual) {
    const nums = normalise(args.nums);
    const target = args.target;
    if (!Array.isArray(nums) || typeof target !== 'number') {
      return [false, "malformed test case: expected 'nums' and 'target' arguments"];
    }
    const got = normalise(actual);
    if (!Array.isArray(got)) return [false, `expected a list of two indices, got ${typeof actual}`];
    if (got.length !== 2) return [false, `expected exactly 2 indices, got ${got.length}`];
    const [first, second] = got as number[];
    if (!Number.isInteger(first) || !Number.isInteger(second)) {
      return [false, `indices must be integers, got ${short(actual)}`];
    }
    if (first === second) return [false, `indices must be distinct, got ${short(actual)}`];
    const length = (nums as number[]).length;
    if (first < 0 || first >= length || second < 0 || second >= length) {
      return [false, `indices out of range for an array of length ${length}: ${short(actual)}`];
    }
    const total = (nums as number[])[first] + (nums as number[])[second];
    if (total !== target) {
      return [
        false,
        `nums[${first}] + nums[${second}] == ${(nums as number[])[first]} + ` +
          `${(nums as number[])[second]} == ${total}, expected ${target}`,
      ];
    }
    return [true, null];
  },
};

/** Format an error with harness frames stripped — the user sees their stack. */
function formatError(error: unknown): string {
  if (!(error instanceof Error)) return short(error);
  const stack = error.stack ?? `${error.name}: ${error.message}`;
  const kept = stack
    .split('\n')
    .filter((line) => !line.includes('harness.ts') && !line.includes('node:'))
    .join('\n')
    .trim();
  const text = kept || stack;
  return text.length > MAX_MESSAGE_CHARS ? text.slice(-MAX_MESSAGE_CHARS) : text;
}

interface Payload {
  sourceCode: string;
  entrypoint: { class: string; method: string; params: string[] };
  testBundle: { checker: string; cases: Array<Record<string, unknown>> };
  limits: { outputBytes: number };
}

async function run(payload: Payload): Promise<Record<string, unknown>> {
  const outputLimit = payload.limits.outputBytes;
  const stdout = new BoundedWriter(outputLimit);
  const stderr = new BoundedWriter(outputLimit);
  const started = process.hrtime.bigint();

  const bundle = payload.testBundle;
  const checker = CHECKERS[bundle.checker];
  const cases: Array<Record<string, unknown>> = [];

  const finish = (verdict: string, errorCode: string | null = null): Record<string, unknown> => {
    const truncated = stdout.truncated || stderr.truncated;
    // An output-limit violation outranks a correctness verdict, but not a
    // compilation or runtime error, which explain themselves.
    let final = verdict;
    let code = errorCode;
    if (truncated && (verdict === VERDICT_ACCEPTED || verdict === VERDICT_WRONG_ANSWER)) {
      final = VERDICT_OUTPUT_LIMIT_EXCEEDED;
      code = code ?? 'output_limit';
    }
    return {
      harnessVersion: HARNESS_VERSION,
      verdict: final,
      errorCode: code,
      testsTotal: bundle.cases.length,
      testsPassed: cases.filter((c) => c.passed).length,
      cases,
      stdout: stdout.value(),
      stderr: stderr.value(),
      outputTruncated: truncated,
      wallTimeMs: Number((process.hrtime.bigint() - started) / 1_000_000n),
      cpuTimeMs: Math.round((process.cpuUsage().user + process.cpuUsage().system) / 1000),
      memoryBytes: process.memoryUsage().rss,
    };
  };

  if (checker === undefined) {
    return finish(VERDICT_RUNTIME_ERROR, `unknown_checker:${bundle.checker}`);
  }

  // Strip types. A SyntaxError here is a genuine compilation failure — either
  // unparseable source, or syntax that cannot be erased (enum, namespace,
  // parameter properties), which Node refuses by design.
  let js: string;
  try {
    js = stripTypeScriptTypes(payload.sourceCode, { mode: 'strip' });
  } catch (error) {
    stderr.write(`${formatError(error)}\n`);
    return finish(VERDICT_COMPILATION_ERROR, 'syntax_error');
  }

  // A fresh context, not runInThisContext: user code gets its own intrinsics
  // and globals, so replacing Array.prototype.map cannot corrupt the checker.
  // This is harness integrity, NOT a security boundary — see ADR-0005.
  const context = createContext(
    {
      console: Object.freeze({
        log: (...parts: unknown[]) => stdout.write(`${parts.map(short).join(' ')}\n`),
        error: (...parts: unknown[]) => stderr.write(`${parts.map(short).join(' ')}\n`),
        warn: (...parts: unknown[]) => stderr.write(`${parts.map(short).join(' ')}\n`),
        info: (...parts: unknown[]) => stdout.write(`${parts.map(short).join(' ')}\n`),
        debug: (...parts: unknown[]) => stdout.write(`${parts.map(short).join(' ')}\n`),
      }),
    },
    // No eval or new Function: an algorithm solution needs neither, and
    // disabling them removes a whole class of surprise from the context.
    { codeGeneration: { strings: false, wasm: false } },
  );

  let SolutionClass: unknown;
  try {
    // `filename` is what makes a thrown error report solution.ts:<line>. Type
    // stripping replaces types with spaces, so positions stay accurate.
    SolutionClass = new Script(`${js}\nSolution;`, { filename: 'solution.ts' }).runInContext(
      context,
    );
  } catch (error) {
    stderr.write(`${formatError(error)}\n`);
    if (error instanceof SyntaxError) return finish(VERDICT_COMPILATION_ERROR, 'syntax_error');
    return finish(VERDICT_RUNTIME_ERROR, 'import_error');
  }

  if (typeof SolutionClass !== 'function') {
    stderr.write(`no class named '${payload.entrypoint.class}' was defined\n`);
    return finish(VERDICT_RUNTIME_ERROR, 'missing_entrypoint');
  }

  const { method, params } = payload.entrypoint;

  for (const testCase of bundle.cases) {
    const hidden = Boolean(testCase.hidden);
    const args = (testCase.args ?? {}) as Record<string, unknown>;
    const caseStarted = process.hrtime.bigint();
    let actual: unknown;
    try {
      const instance = new (SolutionClass as new () => Record<string, unknown>)();
      const fn = instance[method];
      if (typeof fn !== 'function') {
        stderr.write(`'${payload.entrypoint.class}' has no method '${method}'\n`);
        return finish(VERDICT_RUNTIME_ERROR, 'missing_entrypoint');
      }
      // Awaited, so an `async` method works rather than returning a Promise
      // the checker would reject.
      actual = await (fn as (...a: unknown[]) => unknown).apply(
        instance,
        params.map((name) => args[name]),
      );
    } catch (error) {
      cases.push(caseResult(testCase, hidden, false, formatError(error), caseStarted));
      return finish(VERDICT_RUNTIME_ERROR, 'exception');
    }

    const [passed, message] = checker(args, testCase.expected, actual);
    cases.push(caseResult(testCase, hidden, passed, message, caseStarted, actual));
    if (!passed) return finish(VERDICT_WRONG_ANSWER);
  }

  return finish(VERDICT_ACCEPTED);
}

function caseResult(
  testCase: Record<string, unknown>,
  hidden: boolean,
  passed: boolean,
  message: string | null,
  started: bigint,
  actual?: unknown,
): Record<string, unknown> {
  const result: Record<string, unknown> = {
    caseId: testCase.id,
    passed,
    durationMs: Number((process.hrtime.bigint() - started) / 1_000_000n),
    message,
  };
  // Hidden cases must never leak their inputs back to the client.
  if (!hidden) {
    result.args = normalise(testCase.args ?? {});
    result.expected = normalise(testCase.expected);
    result.actual = normalise(actual);
  }
  return result;
}

async function main(argv: string[]): Promise<number> {
  if (argv.length !== 3) {
    process.stderr.write('usage: harness.ts <payload.json>\n');
    return 2;
  }
  const payloadPath = resolve(argv[2]);
  const payload = JSON.parse(readFileSync(payloadPath, 'utf8')) as Payload;
  const result = await run(payload);
  writeFileSync(resolve(dirname(payloadPath), 'result.json'), JSON.stringify(result), 'utf8');
  return 0;
}

main(process.argv).then(
  (code) => process.exit(code),
  (error) => {
    process.stderr.write(`harness failure: ${String(error)}\n`);
    process.exit(1);
  },
);
```

- [ ] **Step 4: Point the Python harness at the payload entrypoint**

In `sandbox/local-runner/local_runner/harness/python_function_v1.py`, `run` reads `bundle["entrypoint"]`. Change it to read from the payload, since the entrypoint now travels on the manifest:

```python
    bundle = payload["testBundle"]
    entrypoint = payload["entrypoint"]
    checker_id = bundle["checker"]
```

The Python harness continues to bind by keyword (`method(**args)`); `params` is not consulted.

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest sandbox/local-runner/tests/ -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add sandbox/local-runner/
git commit -m "feat(sandbox): typescript-function-v1 harness

Strips types with node:module and evaluates in a fresh vm context with
its own intrinsics, a frozen bounded console, no process/require/timers
and code generation disabled. Defence against harness corruption, not a
security boundary — ADR-0005 owns that.

vm.Script with filename: solution.ts reports the user's own line
numbers; type stripping preserves source positions, so a thrown error
points at the line they wrote."
```

---

## Task 9: Checker conformance across both harnesses

**Files:**
- Create: `packages/contracts/checker-conformance.json`
- Create: `sandbox/local-runner/tests/test_checker_conformance.py`

**Interfaces:**
- Consumes: Tasks 7 and 8.
- Produces: a fixture consumed by both harnesses through the real executor.

- [ ] **Step 1: Write the fixture**

Create `packages/contracts/checker-conformance.json`. Each row is `{id, checker, args, expected, actual, shouldPass}`:

```json
[
  {"id": "exact-scalar", "checker": "exact", "args": {"a": 1}, "expected": 3, "actual": 3, "shouldPass": true},
  {"id": "exact-scalar-mismatch", "checker": "exact", "args": {"a": 1}, "expected": 3, "actual": 4, "shouldPass": false},
  {"id": "exact-list", "checker": "exact", "args": {"a": 1}, "expected": [1, 2], "actual": [1, 2], "shouldPass": true},
  {"id": "exact-list-order", "checker": "exact", "args": {"a": 1}, "expected": [1, 2], "actual": [2, 1], "shouldPass": false},
  {"id": "exact-nested", "checker": "exact", "args": {"a": 1}, "expected": [[1], [2]], "actual": [[1], [2]], "shouldPass": true},
  {"id": "exact-empty", "checker": "exact", "args": {"a": 1}, "expected": [], "actual": [], "shouldPass": true},
  {"id": "exact-null", "checker": "exact", "args": {"a": 1}, "expected": null, "actual": null, "shouldPass": true},
  {"id": "unordered-same", "checker": "unordered", "args": {"a": 1}, "expected": [1, 2, 3], "actual": [3, 1, 2], "shouldPass": true},
  {"id": "unordered-missing", "checker": "unordered", "args": {"a": 1}, "expected": [1, 2, 3], "actual": [1, 2], "shouldPass": false},
  {"id": "unordered-duplicates", "checker": "unordered", "args": {"a": 1}, "expected": [1, 1, 2], "actual": [1, 2, 1], "shouldPass": true},
  {"id": "unordered-not-a-list", "checker": "unordered", "args": {"a": 1}, "expected": [1], "actual": 1, "shouldPass": false},
  {"id": "two-sum-ok", "checker": "two_sum_indices", "args": {"nums": [2, 7, 11, 15], "target": 9}, "expected": [0, 1], "actual": [0, 1], "shouldPass": true},
  {"id": "two-sum-reversed", "checker": "two_sum_indices", "args": {"nums": [2, 7, 11, 15], "target": 9}, "expected": [0, 1], "actual": [1, 0], "shouldPass": true},
  {"id": "two-sum-alternative", "checker": "two_sum_indices", "args": {"nums": [3, 3], "target": 6}, "expected": [0, 1], "actual": [1, 0], "shouldPass": true},
  {"id": "two-sum-same-index", "checker": "two_sum_indices", "args": {"nums": [3, 2, 4], "target": 6}, "expected": [1, 2], "actual": [0, 0], "shouldPass": false},
  {"id": "two-sum-out-of-range", "checker": "two_sum_indices", "args": {"nums": [3, 2, 4], "target": 6}, "expected": [1, 2], "actual": [0, 9], "shouldPass": false},
  {"id": "two-sum-wrong-sum", "checker": "two_sum_indices", "args": {"nums": [3, 2, 4], "target": 6}, "expected": [1, 2], "actual": [0, 1], "shouldPass": false},
  {"id": "two-sum-wrong-arity", "checker": "two_sum_indices", "args": {"nums": [3, 2, 4], "target": 6}, "expected": [1, 2], "actual": [1], "shouldPass": false}
]
```

- [ ] **Step 2: Write the failing test**

Create `sandbox/local-runner/tests/test_checker_conformance.py`:

```python
"""Both harnesses must agree on what every checker accepts.

Driven through the real harness entrypoint rather than an importable copy of
the checker code, so the thing under test is the thing production runs.
"""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from pathlib import Path

import pytest

from algovio_contracts import CheckerId, TestBundle, TestCase, Verdict

FIXTURE = (
    Path(__file__).resolve().parents[3] / "packages" / "contracts" / "checker-conformance.json"
)
ROWS = json.loads(FIXTURE.read_text(encoding="utf-8"))
POSITIVE = [row for row in ROWS if row["shouldPass"]]
NEGATIVE = [row for row in ROWS if not row["shouldPass"]]

NODE_MISSING = shutil.which("node") is None


def _bundle(rows: list[dict]) -> TestBundle:
    return TestBundle(
        checker=CheckerId(rows[0]["checker"]),
        cases=tuple(
            TestCase(id=row["id"], args=row["args"], expected=row["expected"]) for row in rows
        ),
    )


# JSON.stringify emits no spaces; json.dumps emits ", " by default. The lookup
# keys are built in Python and read back in both languages, so both sides must
# use the compact form or every TypeScript lookup misses.
COMPACT = (",", ":")


def _lookup(rows: list[dict], params: list[str]) -> dict[str, object]:
    """Map each row's argument tuple to the `actual` value it should produce."""
    return {
        json.dumps([row["args"][p] for p in params], separators=COMPACT): row["actual"]
        for row in rows
    }


def _python_source(rows: list[dict], params: list[str]) -> str:
    """A solution returning each row's recorded `actual`, keyed by its arguments."""
    signature = ", ".join(params)
    table = json.dumps(_lookup(rows, params), separators=COMPACT)
    return (
        f"import json\n"
        f"TABLE = json.loads({json.dumps(table)})\n"
        f"class Solution:\n"
        f"    def solve(self, {signature}):\n"
        f"        return TABLE[json.dumps([{signature}], separators=(',', ':'))]\n"
    )


def _typescript_source(rows: list[dict], params: list[str]) -> str:
    signature = ", ".join(f"{p}: any" for p in params)
    table = json.dumps(_lookup(rows, params), separators=COMPACT)
    return (
        f"const TABLE: Record<string, unknown> = {table};\n"
        f"class Solution {{\n"
        f"  solve({signature}): unknown {{\n"
        f"    return TABLE[JSON.stringify([{', '.join(params)}])];\n"
        f"  }}\n"
        f"}}\n"
    )
```

Then the two parametrised bodies — positives batched, negatives one per bundle:

```python
def _group(rows: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["checker"]].append(row)
    return dict(grouped)


@pytest.mark.parametrize("checker", sorted(_group(POSITIVE)))
def test_python_accepts_every_positive_case(checker, conformance_runner) -> None:
    """Positives are batched: they do not short-circuit, so one run covers all."""
    rows = _group(POSITIVE)[checker]
    result = conformance_runner("python", rows)
    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == len(rows)


@pytest.mark.skipif(NODE_MISSING, reason="node is not installed")
@pytest.mark.parametrize("checker", sorted(_group(POSITIVE)))
def test_typescript_accepts_every_positive_case(checker, conformance_runner) -> None:
    rows = _group(POSITIVE)[checker]
    result = conformance_runner("typescript", rows)
    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == len(rows)


@pytest.mark.parametrize("row", NEGATIVE, ids=lambda row: row["id"])
def test_python_rejects_each_negative_case(row, conformance_runner) -> None:
    """One negative per bundle.

    The harness returns on the first failing case, so batching negatives would
    leave every row after the first untested while still asserting green.
    """
    result = conformance_runner("python", [row])
    assert result.verdict is Verdict.WRONG_ANSWER
    assert result.tests_passed == 0


@pytest.mark.skipif(NODE_MISSING, reason="node is not installed")
@pytest.mark.parametrize("row", NEGATIVE, ids=lambda row: row["id"])
def test_typescript_rejects_each_negative_case(row, conformance_runner) -> None:
    result = conformance_runner("typescript", [row])
    assert result.verdict is Verdict.WRONG_ANSWER
    assert result.tests_passed == 0
```

Add the `conformance_runner` fixture to `sandbox/local-runner/tests/conftest.py`:

```python
@pytest.fixture
def conformance_runner(tmp_path: Path) -> Callable[[str, list[dict]], ExecutionResult]:
    """Run conformance rows through the real executor for one language.

    The synthetic solution returns each row's recorded `actual`, looked up by
    its arguments, so the checker sees exactly the value the fixture describes.
    """
    from local_runner.executor import ExecutorConfig, LocalExecutor

    from tests.test_checker_conformance import _bundle, _python_source, _typescript_source

    executor = LocalExecutor(
        ExecutorConfig(
            workspace_root=tmp_path / "workspace",
            apply_rlimits=True,
            apply_process_limit=IN_SANDBOX_CONTAINER,
        )
    )

    def run(language: str, rows: list[dict]) -> ExecutionResult:
        params = sorted(rows[0]["args"])
        is_python = language == "python"
        return executor.execute(
            ExecutionRequest(
                manifest=ExecutionManifest(
                    execution_id=uuid4(),
                    submission_id=uuid4(),
                    problem_version_id=uuid4(),
                    attempt_number=1,
                    runtime_id="python-3.13-v1" if is_python else "node-24-v1",
                    language=Language.PYTHON if is_python else Language.TYPESCRIPT,
                    mode=ExecutionMode.RUN,
                    source_code=(
                        _python_source(rows, params) if is_python else _typescript_source(rows, params)
                    ),
                    test_bundle_ref="conformance",
                    harness_version=(
                        "python-function-v1" if is_python else "typescript-function-v1"
                    ),
                    entrypoint=EntrypointSpec.model_validate(
                        {"class": "Solution", "method": "solve", "params": params}
                    ),
                    limits=ExecutionLimits(
                        cpu_time_ms=2000,
                        wall_time_ms=4000,
                        memory_bytes=256 * 1024 * 1024,
                        output_bytes=16 * 1024,
                        processes=32,
                    ),
                ),
                test_bundle=_bundle(rows),
            )
        )

    return run
```

Note the params ordering: both `_python_source` and `_typescript_source` build their lookup key from `sorted(row["args"])`, and the fixture passes the same `sorted(...)` list as `entrypoint.params`, so the positional TypeScript call and the keyword Python call agree on which value is which.

- [ ] **Step 3: Run tests to verify they fail, then pass**

Run: `uv run pytest sandbox/local-runner/tests/test_checker_conformance.py -v`
Expected: initially FAIL (fixture missing), then PASS after Step 1 and the `conformance_runner` fixture exist. If any TypeScript checker disagrees with Python, fix the harness — that disagreement is exactly what this fixture exists to catch.

- [ ] **Step 4: Commit**

```bash
git add packages/contracts/checker-conformance.json sandbox/local-runner/
git commit -m "test(sandbox): shared checker conformance across both harnesses

Positives are batched per checker; negatives run one per bundle because
the harness returns on the first failing case, so a batched negative
suite would leave every row after the first untested while still
reporting green."
```

---

## Task 10: Node 24 in the sandbox image

**Files:**
- Modify: `infrastructure/docker/sandbox.Dockerfile`
- Modify: `docker-compose.yml` (sandbox-local memory limit)

**Interfaces:**
- Consumes: nothing.
- Produces: `node` on `PATH` in both the `test` and `runtime` stages, version 24, for `amd64` and `arm64`.

- [ ] **Step 1: Add Node to the base stage**

In `infrastructure/docker/sandbox.Dockerfile`, after the `uv sync` line and before the user creation, add:

```dockerfile
# ---------------------------------------------------------------------------
# Node 24, for the TypeScript harness.
#
# Only the `node` binary is installed: no npm, no corepack, no node_modules.
# The harness has no dependencies, so the image keeps its "no application
# code, no credentials" property.
#
# Tarballs and checksums are architecture-specific; a single pinned URL would
# hand an ARM developer the wrong binary.
# ---------------------------------------------------------------------------
ARG TARGETARCH
ARG NODE_VERSION=24.18.0
ARG NODE_SHA256_AMD64=55aa7153f9d88f28d765fcdad5ae6945b5c0f98a36881703817e4c450fa76742
ARG NODE_SHA256_ARM64=58c9520501f6ae2b52d5b210444e24b9d0c029a58c5011b797bc1fe7105886f6

RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64) NODE_ARCH=x64; NODE_SHA256="${NODE_SHA256_AMD64}" ;; \
      arm64) NODE_ARCH=arm64; NODE_SHA256="${NODE_SHA256_ARM64}" ;; \
      *) echo "unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    apt-get update && apt-get install -y --no-install-recommends curl xz-utils; \
    curl -fsSLO "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz"; \
    echo "${NODE_SHA256}  node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz" | sha256sum -c -; \
    tar -xJf "node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz" \
        --strip-components=2 -C /usr/local/bin \
        "node-v${NODE_VERSION}-linux-${NODE_ARCH}/bin/node"; \
    rm -f "node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz"; \
    apt-get purge -y curl xz-utils && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*; \
    node --version
```

The checksums above are the real published values for v24.18.0, taken from `https://nodejs.org/dist/v24.18.0/SHASUMS256.txt`. If you bump `NODE_VERSION`, replace both from that release's `SHASUMS256.txt` — `sha256sum -c -` fails the build loudly if they do not match, which is the intended behaviour.

- [ ] **Step 2: Raise the sandbox container memory limit**

In `docker-compose.yml`, the `sandbox-local` service's memory limit must exceed the largest per-problem budget plus Node's own floor. `two-sum`'s TypeScript solution declares 256 MiB, so set the container limit to at least `512m` and note why:

```yaml
    # Must exceed the largest per-problem memory_bytes plus Node's ~64MiB
    # floor: the cgroup is the hard backstop behind --max-old-space-size,
    # which bounds V8's old space rather than total RSS.
    mem_limit: 512m
```

- [ ] **Step 3: Verify the image builds and runs both runtimes**

```bash
docker compose build sandbox-local
docker compose run --rm sandbox-local node --version
docker compose run --rm sandbox-local python --version
```

Expected: `v24.18.0` and `Python 3.13.x`.

- [ ] **Step 4: Verify on the pinned image that the harness mechanism works**

This closes risk R1 in the spec — every Node measurement so far was taken on a developer host, not the pinned build.

```bash
docker compose run --rm sandbox-local node --disable-warning=ExperimentalWarning -e "
const m = require('node:module'), vm = require('node:vm');
const js = m.stripTypeScriptTypes('class Solution { twoSum(n: number[], t: number): number[] { return [0,1]; } }', {mode:'strip'});
const S = new vm.Script(js + '\nSolution;', {filename:'solution.ts'}).runInContext(vm.createContext({}));
console.log('ok', new S().twoSum([2,7], 9));
"
```

Expected: `ok [ 0, 1 ]` with no warning on stderr. If `stripTypeScriptTypes` is absent or behaves differently on 24, stop and reconcile with the spec before continuing.

- [ ] **Step 5: Commit**

```bash
git add infrastructure/docker/sandbox.Dockerfile docker-compose.yml
git commit -m "build(sandbox): install Node 24 for the TypeScript harness

Only the node binary, selected per TARGETARCH with a verified checksum:
no npm, no corepack, no node_modules, so the image keeps its 'no
application code, no credentials' property.

Raises the container memory limit to 512m — the cgroup is the hard
backstop behind --max-old-space-size, which bounds V8's old space rather
than total RSS."
```

---

## Task 11: Content validation

**Files:**
- Create: `services/api/tests/test_content_validation.py`
- Modify: `Makefile`
- Modify: `infrastructure/docker/sandbox.Dockerfile` (test-stage command)

**Interfaces:**
- Consumes: Tasks 2, 3, 7, 8, 10.
- Produces: `make validate-content`.

- [ ] **Step 1: Write the failing test**

Create `services/api/tests/test_content_validation.py`:

```python
"""Every authored problem must actually execute in every language it claims.

Reference solutions were previously loaded and never run, so a broken
entrypoint, a wrong params order or a checker that disagrees between the two
harnesses would only surface when a user hit it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from algovio_contracts import (
    EntrypointSpec,
    ExecutionManifest,
    ExecutionMode,
    ExecutionRequest,
    Language,
    Verdict,
)
from algovio_problem_schema import load_problem
from local_runner.executor import ExecutorConfig, LocalExecutor

CONTENT = Path(__file__).resolve().parents[3] / "content" / "problems"
PROBLEMS = sorted(d for d in CONTENT.iterdir() if d.is_dir() and (d / "problem.yaml").is_file())

CASES = [
    (directory, language)
    for directory in PROBLEMS
    for language in load_problem(directory).solutions
]


@pytest.mark.parametrize(
    ("directory", "language"), CASES, ids=[f"{d.name}-{lang}" for d, lang in CASES]
)
@pytest.mark.parametrize("mode", [ExecutionMode.RUN, ExecutionMode.SUBMIT])
def test_reference_solution_is_accepted(
    directory: Path, language: Language, mode: ExecutionMode, tmp_path: Path
) -> None:
    loaded = load_problem(directory)
    solution = loaded.solutions[language]
    executor = LocalExecutor(ExecutorConfig(workspace_root=tmp_path / "ws", apply_rlimits=True))

    result = executor.execute(
        ExecutionRequest(
            manifest=ExecutionManifest(
                execution_id=__import__("uuid").uuid4(),
                submission_id=__import__("uuid").uuid4(),
                problem_version_id=__import__("uuid").uuid4(),
                attempt_number=1,
                runtime_id=solution.manifest.runtime,
                language=language,
                mode=mode,
                source_code=solution.reference_code,
                test_bundle_ref=loaded.bundle_ref(mode),
                harness_version=solution.manifest.harness,
                entrypoint=solution.manifest.entrypoint,
                limits=solution.limits,
            ),
            test_bundle=loaded.bundle_for(mode),
        )
    )

    assert result.verdict is Verdict.ACCEPTED, result.stderr_preview
    assert result.tests_passed == result.tests_total


@pytest.mark.parametrize(
    ("directory", "language"), CASES, ids=[f"{d.name}-{lang}" for d, lang in CASES]
)
def test_starter_matches_the_declared_entrypoint(directory: Path, language: Language) -> None:
    """Python checks names exactly; TypeScript checks arity.

    The Python harness binds by keyword, so a renamed parameter is a real bug.
    TypeScript invokes positionally, so only the count is load-bearing — which
    is why authored TypeScript starters may not use default or rest params.
    """
    solution = load_problem(directory).solutions[language]
    entrypoint = solution.manifest.entrypoint

    if language is Language.PYTHON:
        tree = ast.parse(solution.starter_code)
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == entrypoint.class_name]
        assert classes, f"{directory}: no class {entrypoint.class_name} in the starter"
        methods = [
            n
            for n in classes[0].body
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == entrypoint.method
        ]
        assert methods, f"{directory}: no method {entrypoint.method} in the starter"
        names = [a.arg for a in methods[0].args.args if a.arg != "self"]
        assert names == list(entrypoint.params), f"{directory}: {names} != {list(entrypoint.params)}"
    else:
        assert "..." not in solution.starter_code, f"{directory}: rest parameters are not allowed"
        arity = _typescript_arity(solution.starter_code, entrypoint.class_name, entrypoint.method)
        assert arity == len(entrypoint.params), (
            f"{directory}: starter takes {arity} parameters, entrypoint declares "
            f"{len(entrypoint.params)}"
        )
```

Implement `_typescript_arity` as a module-level helper that shells out to `node`, strips the source, evaluates the class and reports `Solution.prototype[method].length`:

```python
def _typescript_arity(source: str, class_name: str, method: str) -> int:
    """Arity of the starter's method, via the same stripping the sandbox uses."""
    import json
    import subprocess

    script = (
        "const m=require('node:module'),vm=require('node:vm');"
        "const [src,cls,fn]=JSON.parse(process.argv[1]);"
        "const js=m.stripTypeScriptTypes(src,{mode:'strip'});"
        "const C=new vm.Script(js+'\\n'+cls+';',{filename:'starter.ts'})"
        ".runInContext(vm.createContext({}));"
        "process.stdout.write(String(C.prototype[fn].length));"
    )
    completed = subprocess.run(  # noqa: S603 - fixed argv, content is repo-local
        ["node", "--disable-warning=ExperimentalWarning", "-e", script, json.dumps([source, class_name, method])],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(completed.stdout)
```

- [ ] **Step 2: Run the test**

Run: `uv run pytest services/api/tests/test_content_validation.py -v`
Expected: PASS for both languages of `two-sum`, in both modes.

- [ ] **Step 3: Add the make target**

The runtime image deliberately has no repository content and no pytest, so validation runs in the existing `test` target:

```makefile
.PHONY: validate-content
validate-content: ## Execute every reference solution in the pinned sandbox runtimes
	docker build -f infrastructure/docker/sandbox.Dockerfile --target test -t algovio-sandbox-test .
	docker run --rm algovio-sandbox-test \
		python -m pytest services/api/tests/test_content_validation.py -v -p no:cacheprovider
```

This is what makes the check assert the **pinned** Python 3.13 and Node 24, rather than whatever the developer's host happens to have.

- [ ] **Step 4: Run it**

Run: `make validate-content`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add services/api/tests/test_content_validation.py Makefile
git commit -m "test(content): execute every reference solution in its pinned runtime

Reference solutions were loaded and never run, so they proved nothing.
Each is now executed through the real executor against both bundles, in
the Docker test target so the runtimes are the pinned ones.

Adds the structural starter check: exact parameter names for Python,
which binds by keyword, and arity for TypeScript, which does not."
```

---

## Task 12: Frontend — language reaches the API

**Files:**
- Modify: `apps/web/src/lib/api.ts`
- Modify: `apps/web/src/features/submissions/use-execution.ts`
- Modify: `apps/web/src/features/editor/editor-store.ts`
- Test: `apps/web/src/features/editor/editor-store.test.ts` (create)

**Interfaces:**
- Consumes: Task 6's `ProblemDetail.solutions`, `Language`.
- Produces: `api.run(slug, sourceCode, language)`, `api.submit(slug, sourceCode, language)`; `useExecution(slug).start(mode, sourceCode, language)`; `useEditorStore` keyed `${slug}:${language}` at persist `version: 2`.

- [ ] **Step 1: Write the failing test**

Create `apps/web/src/features/editor/editor-store.test.ts`:

```ts
import { beforeEach, describe, expect, it } from 'vitest';
import { migrateDrafts, useEditorStore } from './editor-store';

describe('draft storage', () => {
  beforeEach(() => {
    useEditorStore.setState({ drafts: {} });
  });

  it('keeps drafts for the same problem in different languages apart', () => {
    useEditorStore.getState().setDraft('two-sum', 'python', 'py');
    useEditorStore.getState().setDraft('two-sum', 'typescript', 'ts');
    expect(useEditorStore.getState().drafts['two-sum:python']).toBe('py');
    expect(useEditorStore.getState().drafts['two-sum:typescript']).toBe('ts');
  });

  it('clears only the language it was asked to clear', () => {
    useEditorStore.getState().setDraft('two-sum', 'python', 'py');
    useEditorStore.getState().setDraft('two-sum', 'typescript', 'ts');
    useEditorStore.getState().clearDraft('two-sum', 'python');
    expect(useEditorStore.getState().drafts['two-sum:python']).toBeUndefined();
    expect(useEditorStore.getState().drafts['two-sum:typescript']).toBe('ts');
  });

  it('re-keys v1 drafts as python', () => {
    expect(migrateDrafts({ drafts: { 'two-sum': 'old' } }, 1)).toEqual({
      drafts: { 'two-sum:python': 'old' },
    });
  });

  it('discards persisted values that are not strings', () => {
    expect(migrateDrafts({ drafts: { 'two-sum': 42, ok: 'kept' } }, 1)).toEqual({
      drafts: { 'ok:python': 'kept' },
    });
  });

  it('leaves an unrecognised persisted shape empty rather than throwing', () => {
    expect(migrateDrafts(null, 1)).toEqual({ drafts: {} });
    expect(migrateDrafts({ drafts: 'nope' }, 1)).toEqual({ drafts: {} });
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pnpm --filter @algovio/web test editor-store`
Expected: FAIL — `migrateDrafts` is not exported.

- [ ] **Step 3: Rewrite the store**

Replace `apps/web/src/features/editor/editor-store.ts`:

```ts
/**
 * Unsent code, kept per problem and per language.
 *
 * Losing half an hour of work to an accidental reload is the fastest way to
 * make someone distrust a practice tool, so drafts survive in localStorage
 * until the user explicitly resets them.
 *
 * The key includes the language: keying by slug alone would hand someone their
 * Python draft the moment they switched to TypeScript.
 */
import type { Language } from '@algovio/contracts';
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export const DRAFTS_VERSION = 2;

export function draftKey(slug: string, language: Language): string {
  return `${slug}:${language}`;
}

interface EditorStore {
  drafts: Record<string, string>;
  setDraft: (slug: string, language: Language, code: string) => void;
  clearDraft: (slug: string, language: Language) => void;
}

/**
 * v1 keyed drafts by slug alone, and every one of them was Python.
 *
 * Persisted state is untrusted input — it survives across deploys and can be
 * edited by hand — so only string values are carried over.
 */
export function migrateDrafts(persisted: unknown, version: number): { drafts: Record<string, string> } {
  if (version >= DRAFTS_VERSION) {
    return persisted as { drafts: Record<string, string> };
  }
  const drafts: Record<string, string> = {};
  if (persisted && typeof persisted === 'object' && 'drafts' in persisted) {
    const previous = (persisted as { drafts: unknown }).drafts;
    if (previous && typeof previous === 'object' && !Array.isArray(previous)) {
      for (const [slug, code] of Object.entries(previous as Record<string, unknown>)) {
        if (typeof code === 'string') drafts[draftKey(slug, 'python')] = code;
      }
    }
  }
  return { drafts };
}

export const useEditorStore = create<EditorStore>()(
  persist(
    (set) => ({
      drafts: {},
      setDraft: (slug, language, code) =>
        set((state) => ({ drafts: { ...state.drafts, [draftKey(slug, language)]: code } })),
      clearDraft: (slug, language) =>
        set((state) => {
          const { [draftKey(slug, language)]: _removed, ...rest } = state.drafts;
          return { drafts: rest };
        }),
    }),
    { name: 'algovio.drafts', version: DRAFTS_VERSION, migrate: migrateDrafts },
  ),
);
```

- [ ] **Step 4: Thread language through the API client and the hook**

In `apps/web/src/lib/api.ts`:

```ts
  run: (slug: string, sourceCode: string, language: Language) =>
    request(`/problems/${slug}/run`, submissionAcceptedSchema, {
      method: 'POST',
      json: { sourceCode, language },
    }),

  submit: (slug: string, sourceCode: string, language: Language) =>
    request(`/problems/${slug}/submit`, submissionAcceptedSchema, {
      method: 'POST',
      json: { sourceCode, language },
    }),

  listProblems: (language?: Language) =>
    request(
      language ? `/problems?language=${language}` : '/problems',
      problemSummarySchema.array(),
    ),
```

Import `type Language` from `@algovio/contracts` and re-export it.

In `apps/web/src/features/submissions/use-execution.ts`, widen the signature — the SSE transport and `execution-state.ts` are untouched, because language never reaches them:

```ts
  start: (mode: ExecutionMode, sourceCode: string, language: Language) => Promise<void>;
```

and in the body:

```ts
    async (mode: ExecutionMode, sourceCode: string, language: Language) => {
      closeStream();
      dispatch({ type: 'start', mode });
      try {
        const accepted =
          mode === 'run'
            ? await api.run(slug, sourceCode, language)
            : await api.submit(slug, sourceCode, language);
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pnpm --filter @algovio/web test && pnpm run typecheck`
Expected: PASS. `problem.tsx` will not typecheck until Task 13 — complete both before committing, or stub the call site with the selected language.

- [ ] **Step 6: Commit**

```bash
git add apps/web/src/lib/api.ts apps/web/src/features/
git commit -m "feat(web): carry language into drafts and submissions

Drafts are keyed by slug and language at persist version 2; keying by
slug alone would hand someone their Python draft the moment they
switched to TypeScript. The migration treats persisted state as
untrusted input and keeps only string values."
```

---

## Task 13: Frontend — Monaco, the language switcher, and labels

**Files:**
- Modify: `apps/web/src/features/editor/monaco.ts`
- Modify: `apps/web/src/features/editor/code-editor.tsx`
- Create: `apps/web/src/features/editor/language-switcher.tsx`
- Modify: `apps/web/src/pages/problem.tsx`, `apps/web/src/pages/submission.tsx`
- Modify: `apps/web/src/features/submissions/submission-history.tsx`
- Test: `apps/web/src/pages/problem.test.tsx`

**Interfaces:**
- Consumes: Task 12's store and API client.
- Produces: `LanguageSwitcher({ languages, value, onChange, disabled })`; `CodeEditor({ value, onChange, language, path, readOnly })`.

- [ ] **Step 1: Write the failing tests**

Append to `apps/web/src/pages/problem.test.tsx`:

```tsx
it('offers every language the problem declares', async () => {
  renderProblem(twoSumDetail);
  expect(await screen.findByRole('button', { name: /python/i })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /typescript/i })).toBeInTheDocument();
});

it('swaps the starter and signature when the language changes', async () => {
  const user = userEvent.setup();
  renderProblem(twoSumDetail);
  await user.click(await screen.findByRole('button', { name: /typescript/i }));
  expect(screen.getByText(/twoSum\(nums: number\[\]/)).toBeInTheDocument();
});

it('renders a single-language problem without a broken switcher', async () => {
  renderProblem({ ...twoSumDetail, languages: ['python'], solutions: [pythonSolution] });
  expect(await screen.findByRole('button', { name: /python/i })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /typescript/i })).not.toBeInTheDocument();
});

it('disables the switcher while an execution is in flight', async () => {
  const user = userEvent.setup();
  renderProblem(twoSumDetail);
  await user.click(await screen.findByRole('button', { name: /^run$/i }));
  expect(screen.getByRole('button', { name: /typescript/i })).toBeDisabled();
});

it('sends the selected language when submitting', async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(api, 'submit').mockResolvedValue(accepted);
  renderProblem(twoSumDetail);
  await user.click(await screen.findByRole('button', { name: /typescript/i }));
  await user.click(screen.getByRole('button', { name: /^submit$/i }));
  expect(submit).toHaveBeenCalledWith('two-sum', expect.any(String), 'typescript');
});
```

Extend the existing test fixtures with a `twoSumDetail` carrying two `solutions` and `languages: ['python', 'typescript']`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pnpm --filter @algovio/web test problem`
Expected: FAIL — no language buttons are rendered.

- [ ] **Step 3: Register TypeScript in Monaco**

In `apps/web/src/features/editor/monaco.ts`, add the imports and worker routing:

```ts
import * as monaco from 'monaco-editor/editor/editor.api.js';
import 'monaco-editor/languages/definitions/python/register.js';
import 'monaco-editor/languages/definitions/typescript/register.js';
import editorWorker from 'monaco-editor/editor/editor.worker.js?worker';
// Fetched lazily by Monaco, and only when a TypeScript model exists — a
// Python-only user never downloads it.
import tsWorker from 'monaco-editor/languages/typescript/ts.worker.js?worker';
```

Inside `configureMonaco`:

```ts
  window.MonacoEnvironment = {
    getWorker: (_id, label) =>
      label === 'typescript' || label === 'javascript' ? new tsWorker() : new editorWorker(),
  };

  monaco.languages.typescript.typescriptDefaults.setCompilerOptions({
    target: monaco.languages.typescript.ScriptTarget.ES2023,
    lib: ['ES2023'],
    strict: true,
    noEmit: true,
    // The option that actually aligns the editor with the runtime: Node's type
    // stripping refuses enums, namespaces and parameter properties, which
    // strict/target/noEmit accept happily. Without this a user would only
    // learn at submit time. Requires TypeScript 5.8+; monaco 0.56 ships 5.9.3.
    erasableSyntaxOnly: true,
    verbatimModuleSyntax: true,
  } as monaco.languages.typescript.CompilerOptions);

  // With lib: ["ES2023"] alone Monaco does not know `console`. Declaring just
  // the bounded console the sandbox provides is honest; pulling in the DOM lib
  // would advertise APIs the vm context does not have.
  monaco.languages.typescript.typescriptDefaults.addExtraLib(
    `declare const console: {
       log(...data: unknown[]): void;
       error(...data: unknown[]): void;
       warn(...data: unknown[]): void;
       info(...data: unknown[]): void;
       debug(...data: unknown[]): void;
     };`,
    'algovio-sandbox-globals.d.ts',
  );
```

- [ ] **Step 4: Give each language its own editor model**

In `apps/web/src/features/editor/code-editor.tsx`, accept `language` and `path`. A stable per-language path is what keeps undo history separate — mutating one model's value and language would let Ctrl-Z restore Python source into the TypeScript editor:

```tsx
const MONACO_LANGUAGE: Record<Language, string> = {
  python: 'python',
  typescript: 'typescript',
};

interface CodeEditorProps {
  value: string;
  onChange: (value: string) => void;
  language: Language;
  path: string;
  readOnly?: boolean;
}

export function CodeEditor({ value, onChange, language, path, readOnly = false }: CodeEditorProps) {
  useEffect(configureMonaco, []);

  return (
    <Editor
      language={MONACO_LANGUAGE[language]}
      path={path}
      theme={EDITOR_THEME}
      value={value}
      onChange={(next) => onChange(next ?? '')}
      loading={<div className="p-4 font-mono text-xs text-graphite-400">Loading editor…</div>}
      options={{
        readOnly,
        fontFamily: "'JetBrains Mono Variable', ui-monospace, monospace",
        fontSize: 13,
        lineHeight: 21,
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        automaticLayout: true,
        tabSize: language === 'typescript' ? 2 : 4,
        insertSpaces: true,
        renderLineHighlight: 'gutter',
        smoothScrolling: true,
        padding: { top: 12, bottom: 12 },
        scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10 },
      }}
    />
  );
}
```

- [ ] **Step 5: Build the switcher**

Create `apps/web/src/features/editor/language-switcher.tsx`:

```tsx
import type { Language } from '@algovio/contracts';
import { cn } from '@/lib/cn';

const LABELS: Record<Language, string> = {
  python: 'Python',
  typescript: 'TypeScript',
};

interface LanguageSwitcherProps {
  languages: readonly Language[];
  value: Language;
  onChange: (language: Language) => void;
  disabled?: boolean;
}

/**
 * A problem offers whichever languages it was authored in, so a single-option
 * switcher is a real state rather than a degenerate one.
 */
export function LanguageSwitcher({
  languages,
  value,
  onChange,
  disabled = false,
}: LanguageSwitcherProps) {
  return (
    <div className="flex gap-1" role="group" aria-label="Solution language">
      {languages.map((language) => (
        <button
          key={language}
          type="button"
          // Switching mid-execution would show one language's source beside
          // another language's pending result.
          disabled={disabled}
          aria-pressed={language === value}
          onClick={() => onChange(language)}
          className={cn(
            'rounded-sm px-2 py-1 font-mono text-[11px] transition-colors',
            language === value
              ? 'bg-graphite-800 text-graphite-100'
              : 'text-graphite-500 hover:text-graphite-300',
            disabled && 'cursor-not-allowed opacity-50',
          )}
        >
          {LABELS[language]}
        </button>
      ))}
    </div>
  );
}
```

- [ ] **Step 6: Wire the workspace**

In `apps/web/src/pages/problem.tsx`, inside `ProblemWorkspace`:

```tsx
  const [language, setLanguage] = useState<Language>(problem.languages[0]);
  const solution =
    problem.solutions.find((candidate) => candidate.language === language) ?? problem.solutions[0];

  const draft = useEditorStore((state) => state.drafts[draftKey(problem.slug, language)]);
  const setDraft = useEditorStore((state) => state.setDraft);
  const { state, busy, start } = useExecution(problem.slug);

  // First visit to a problem in a language starts from its starter code.
  useEffect(() => {
    if (draft === undefined) setDraft(problem.slug, language, solution.starterCode);
  }, [draft, problem.slug, language, solution.starterCode, setDraft]);

  const sourceCode = draft ?? solution.starterCode;
```

Render `<LanguageSwitcher languages={problem.languages} value={language} onChange={setLanguage} disabled={busy} />` in the editor toolbar, show `solution.signature` where the flat `problem.signature` was, pass `language` and `path={`/problems/${problem.slug}/solution.${language === 'typescript' ? 'ts' : 'py'}`}` to `CodeEditor`, and pass `language` as the third argument to every `start(...)` call.

- [ ] **Step 7: Label the language in history and detail**

In `apps/web/src/features/submissions/submission-history.tsx`, render `submission.language` in each row. In `apps/web/src/pages/submission.tsx`, label the source block with the submission's language — a standalone submission page otherwise shows source with no indication of what it is.

- [ ] **Step 8: Run tests to verify they pass**

Run: `pnpm --filter @algovio/web test && pnpm run typecheck && pnpm exec biome ci .`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add apps/web/
git commit -m "feat(web): language switcher with per-language editor models

Each language gets its own Monaco model at a stable path, so undo
history cannot leak across languages — Ctrl-Z after switching would
otherwise restore Python source into the TypeScript editor.

erasableSyntaxOnly is what aligns the editor with the runtime: Node's
type stripping refuses enums and parameter properties that strict and
noEmit accept, and the editor is the only place a user learns that
before submitting."
```

---

## Task 14: Documentation

**Files:**
- Create: `docs/adr/0007-multi-language-execution.md`
- Modify: `docs/security-boundaries.md`, `docs/execution-flow.md`, `README.md`
- Modify: `content/problems/README.md:6`, `packages/problem-schema/README.md:5`, `packages/contracts/README.md:12`
- Modify: `sandbox/local-runner/README.md` if present

**Interfaces:**
- Consumes: everything.
- Produces: documentation matching the implementation.

- [ ] **Step 1: Write ADR-0007**

Create `docs/adr/0007-multi-language-execution.md` following the format of the existing ADRs (Status / Context / Decision / Consequences). It must record:

- the `(runtime_id, harness_version)` registry keyed on both, with the language validated, and why keying on harness alone was rejected;
- **capability-based memory policies**, with the measured evidence: `RLIMIT_AS` at 128 MiB makes Node hang indefinitely, at 512 MiB it aborts with `SegmentedTable::InitializeTable`, and `--max-old-space-size` does not rescue the small case because the failure precedes heap sizing;
- that `--max-old-space-size` bounds V8's old space rather than total RSS, making the local limit **approximate**, with the container cgroup as backstop and an exact boundary deferred to Firecracker (ADR-0005);
- moving `entrypoint` and `harness_version` from `TestBundle` to `ExecutionManifest`, making a bundle language-independent, and the `execution-contract/v2` bump;
- the fresh `vm` context as harness-integrity defence and explicitly **not** a security boundary;
- that ADR-0006's spool protocol is unchanged, and why one container was chosen over per-runtime lanes.

- [ ] **Step 2: Update the security documentation**

`docs/security-boundaries.md` describes limits as if `RLIMIT_AS` were universal and the threat model as if Python were the only runtime. Update both: state which rlimits apply to every runtime (`RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`, `RLIMIT_CORE`), that `RLIMIT_AS` is Python-only, and that Node's memory ceiling is approximate with the cgroup as the hard backstop. Note that the `vm` context is not a sandbox boundary.

- [ ] **Step 3: Update the remaining documentation**

- `docs/execution-flow.md` — the manifest carries the entrypoint; the bundle is a checker plus cases.
- `README.md` — remove the "One language. Python 3.13 only, runtime id `python-3.13-v1`" limitation; add `make validate-content` to the commands table. "One problem" stays.
- `content/problems/README.md:6` and `packages/problem-schema/README.md:5` — the directory trees show `starter.py`/`reference.py` at the top level; replace with the `solutions:` layout including `starter.ts`/`reference.ts`.
- `packages/contracts/README.md:12` — the Versioning section records `execution-contract/v2` and bundle version 2.

- [ ] **Step 4: Verify every documented command works**

```bash
make lint && make typecheck && make test && make validate-content
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add docs/ README.md content/problems/README.md packages/
git commit -m "docs: ADR-0007 and multi-language documentation updates

Records the runtime registry, capability-based memory policies and the
bundle/manifest split, with the measured evidence for why RLIMIT_AS
cannot be applied to Node.

Corrects security-boundaries.md, which described RLIMIT_AS as universal
and the threat model as Python-only."
```

---

## Rollout

Not a task — the deployment procedure once every task is merged. Dropping columns makes running v1 application code after the migration unsafe, so this is a coordinated **offline cutover**, not a rolling deploy.

1. Stop accepting submissions.
2. Drain unpublished outbox events, broker jobs, spool files and all non-terminal executions. Required independently of the column drop: a v1 manifest has no `entrypoint` and the v2 model rejects it at validation.
3. Stop the v1 application services.
4. Build the v2 artifact.
5. Apply `0002` and run `make seed` **using that artifact**, while the API is unavailable.
6. Start the v2 services.

**Rollback** is supported only before the first TypeScript submission, and needs both the downgrade *and* the v1 seed artifact to repoint problems at their retained v1 versions and bundles. After TypeScript traffic exists it requires a compatibility release, which this work does not deliver.

## Verification checklist

- [ ] `make check` passes
- [ ] `make validate-content` passes — both languages of `two-sum`, both bundles
- [ ] Migration `0002` up and down on SQLite **and** PostgreSQL 17
- [ ] `docker compose run --rm sandbox-local node --version` reports v24
- [ ] A TypeScript solution submitted through the UI returns `accepted`
- [ ] A TypeScript solution exceeding memory returns `memory_limit_exceeded`, not `time_limit_exceeded`
- [ ] Switching language in the editor preserves each language's draft and undo history separately
