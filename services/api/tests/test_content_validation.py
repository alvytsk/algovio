"""Every authored problem must actually execute in every language it claims.

Reference solutions were previously loaded and never run, so a broken
entrypoint, a wrong params order or a checker that disagrees between the two
harnesses would only surface when a user hit it.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from algovio_contracts import (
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
CASE_IDS = [f"{directory.name}-{language}" for directory, language in CASES]

NODE = shutil.which("node")

IN_SANDBOX_CONTAINER = os.environ.get("ALGOVIO_SANDBOX_CONTAINER") == "1"


def _requires_node(language: Language) -> None:
    if language is not Language.PYTHON and NODE is None:
        pytest.skip("node is not installed")


@pytest.mark.parametrize(("directory", "language"), CASES, ids=CASE_IDS)
@pytest.mark.parametrize("mode", [ExecutionMode.RUN, ExecutionMode.SUBMIT])
def test_reference_solution_is_accepted(
    directory: Path, language: Language, mode: ExecutionMode, tmp_path: Path
) -> None:
    _requires_node(language)
    loaded = load_problem(directory)
    solution = loaded.solutions[language]
    executor = LocalExecutor(
        ExecutorConfig(
            workspace_root=tmp_path / "ws",
            # Resolved here rather than left as "node": the sandbox env gives
            # the child a fixed PATH that a version-manager install is not on.
            node_executable=NODE or "node",
            apply_rlimits=True,
            # On in the container, off on a host: RLIMIT_NPROC is per-uid, so
            # on a shared account it would be charged against the developer's
            # whole session. `make validate-content` runs in the container, so
            # that is where the real process limit is exercised.
            apply_process_limit=IN_SANDBOX_CONTAINER,
        )
    )

    result = executor.execute(
        ExecutionRequest(
            manifest=ExecutionManifest(
                execution_id=uuid4(),
                submission_id=uuid4(),
                problem_version_id=uuid4(),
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


@pytest.mark.parametrize(("directory", "language"), CASES, ids=CASE_IDS)
def test_starter_matches_the_declared_entrypoint(directory: Path, language: Language) -> None:
    """Python checks names exactly; TypeScript checks arity.

    The Python harness binds by keyword, so a renamed parameter is a real bug.
    TypeScript invokes positionally, so only the count is load-bearing — which
    is why authored TypeScript starters may not use default or rest params.
    """
    _requires_node(language)
    solution = load_problem(directory).solutions[language]
    entrypoint = solution.manifest.entrypoint

    if language is Language.PYTHON:
        tree = ast.parse(solution.starter_code)
        classes = [
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == entrypoint.class_name
        ]
        assert classes, f"{directory}: no class {entrypoint.class_name} in the starter"
        methods = [
            node
            for node in classes[0].body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name == entrypoint.method
        ]
        assert methods, f"{directory}: no method {entrypoint.method} in the starter"
        names = [arg.arg for arg in methods[0].args.args if arg.arg != "self"]
        assert names == list(entrypoint.params), (
            f"{directory}: {names} != {list(entrypoint.params)}"
        )
    else:
        assert "..." not in solution.starter_code, f"{directory}: rest parameters are not allowed"
        arity = _typescript_arity(solution.starter_code, entrypoint.class_name, entrypoint.method)
        assert arity == len(entrypoint.params), (
            f"{directory}: starter takes {arity} parameters, entrypoint declares "
            f"{len(entrypoint.params)}"
        )


_ARITY_SCRIPT = (
    "const m=require('node:module'),vm=require('node:vm');"
    "const [src,cls,fn]=JSON.parse(process.argv[1]);"
    "const js=m.stripTypeScriptTypes(src,{mode:'strip'});"
    "const C=new vm.Script(js+'\\n'+cls+';',{filename:'starter.ts'})"
    ".runInContext(vm.createContext({}));"
    "process.stdout.write(String(C.prototype[fn].length));"
)


def _typescript_arity(source: str, class_name: str, method: str) -> int:
    """Arity of the starter's method, via the same stripping the sandbox uses.

    `Function.length` stops at the first default or rest parameter, which is
    why authored starters may use neither.
    """
    completed = subprocess.run(
        [
            NODE or "node",
            "--disable-warning=ExperimentalWarning",
            "-e",
            _ARITY_SCRIPT,
            json.dumps([source, class_name, method]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(completed.stdout)
