"""Load and validate a problem directory."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from algovio_contracts import (
    RUNTIME_MIN_MEMORY_BYTES,
    ExecutionLimits,
    ExecutionMode,
    Language,
    TestBundle,
    TestCase,
)
from algovio_problem_schema.schema import ProblemManifest, SolutionManifest


class ProblemContentError(RuntimeError):
    """Raised when a problem directory is missing files or fails validation."""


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
        """Object storage key for the bundle of ``mode``.

        Versioned by problem version so that re-publishing a problem never
        mutates the bundle an in-flight execution is reading.
        """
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
        language: _load_solution(
            directory, manifest, language, solution, public_cases + hidden_cases
        )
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
    floor = RUNTIME_MIN_MEMORY_BYTES.get(solution.runtime)
    if floor is None:
        raise ProblemContentError(
            f"{directory}: {language} declares unknown runtime '{solution.runtime}'. "
            f"Known runtimes: {sorted(RUNTIME_MIN_MEMORY_BYTES)}"
        )
    if limits.memory_bytes < floor:
        raise ProblemContentError(
            f"{directory}: {language} needs at least {floor} bytes "
            f"({floor // 1024 // 1024} MiB) of memory, got {limits.memory_bytes}. "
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


def _read_manifest(path: Path) -> ProblemManifest:
    if not path.is_file():
        raise ProblemContentError(f"{path}: missing problem.yaml")
    try:
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ProblemContentError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ProblemContentError(f"{path}: expected a mapping at the top level")
    try:
        return ProblemManifest.model_validate(raw)
    except ValidationError as exc:
        raise ProblemContentError(f"{path}: {exc}") from exc


def _read_text(path: Path, what: str) -> str:
    if not path.is_file():
        raise ProblemContentError(f"{path}: missing {what}")
    return path.read_text(encoding="utf-8")


def _read_cases(path: Path, *, hidden: bool) -> tuple[TestCase, ...]:
    if not path.is_file():
        raise ProblemContentError(f"{path}: missing test cases")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProblemContentError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise ProblemContentError(f"{path}: expected a non-empty JSON array of test cases")

    try:
        cases = tuple(TestCase.model_validate({**case, "hidden": hidden}) for case in raw)
    except ValidationError as exc:
        raise ProblemContentError(f"{path}: {exc}") from exc

    ids = [case.id for case in cases]
    duplicates = {case_id for case_id in ids if ids.count(case_id) > 1}
    if duplicates:
        raise ProblemContentError(f"{path}: duplicate test case ids: {sorted(duplicates)}")
    return cases
