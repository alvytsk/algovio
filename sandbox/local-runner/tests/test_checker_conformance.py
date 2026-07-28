"""Both harnesses must agree on what every checker accepts.

Driven through the real harness entrypoint rather than an importable copy of
the checker code, so the thing under test is the thing production runs.
"""

from __future__ import annotations

import json
import os
import shutil
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from algovio_contracts import (
    CheckerId,
    EntrypointSpec,
    ExecutionLimits,
    ExecutionManifest,
    ExecutionMode,
    ExecutionRequest,
    ExecutionResult,
    Language,
    TestBundle,
    TestCase,
    Verdict,
)

FIXTURE = (
    Path(__file__).resolve().parents[3] / "packages" / "contracts" / "checker-conformance.json"
)
ROWS: list[dict[str, Any]] = json.loads(FIXTURE.read_text(encoding="utf-8"))
POSITIVE = [row for row in ROWS if row["shouldPass"]]
NEGATIVE = [row for row in ROWS if not row["shouldPass"]]

NODE_MISSING = shutil.which("node") is None
IN_SANDBOX_CONTAINER = os.environ.get("ALGOVIO_SANDBOX_CONTAINER") == "1"

# JSON.stringify emits no spaces; json.dumps emits ", " by default. The lookup
# keys are built in Python and read back in both languages, so both sides must
# use the compact form or every TypeScript lookup misses.
COMPACT = (",", ":")

ConformanceRunner = Callable[[str, list[dict[str, Any]]], ExecutionResult]


def _bundle(rows: list[dict[str, Any]]) -> TestBundle:
    return TestBundle(
        checker=CheckerId(rows[0]["checker"]),
        cases=tuple(
            TestCase(id=row["id"], args=row["args"], expected=row["expected"]) for row in rows
        ),
    )


def _lookup(rows: list[dict[str, Any]], params: list[str]) -> dict[str, Any]:
    """Map each row's argument tuple to the `actual` value it should produce.

    Arguments are the only thing the synthetic solution can key on, so two
    rows in one bundle sharing arguments would silently collapse into one and
    leave the other untested while still reporting green.
    """
    table: dict[str, Any] = {}
    for row in rows:
        key = json.dumps([row["args"][p] for p in params], separators=COMPACT)
        if key in table:
            raise AssertionError(
                f"conformance rows {row['id']} and an earlier row share arguments {key}; "
                f"give every row in a checker group distinct args"
            )
        table[key] = row["actual"]
    return table


def _python_source(rows: list[dict[str, Any]], params: list[str]) -> str:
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


def _typescript_source(rows: list[dict[str, Any]], params: list[str]) -> str:
    signature = ", ".join(f"{p}: unknown" for p in params)
    table = json.dumps(_lookup(rows, params), separators=COMPACT)
    return (
        f"const TABLE: Record<string, unknown> = {table};\n"
        f"class Solution {{\n"
        f"  solve({signature}): unknown {{\n"
        f"    return TABLE[JSON.stringify([{', '.join(params)}])];\n"
        f"  }}\n"
        f"}}\n"
    )


def _group(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["checker"]].append(row)
    return dict(grouped)


@pytest.fixture
def conformance_runner(tmp_path: Path) -> ConformanceRunner:
    """Run conformance rows through the real executor for one language.

    The synthetic solution returns each row's recorded `actual`, looked up by
    its arguments, so the checker sees exactly the value the fixture describes.
    """
    from local_runner.executor import ExecutorConfig, LocalExecutor

    executor = LocalExecutor(
        ExecutorConfig(
            workspace_root=tmp_path / "workspace",
            # Resolved here rather than left as "node": the sandbox env gives
            # the child a fixed PATH that a version-manager install is not on.
            node_executable=shutil.which("node") or "node",
            apply_rlimits=True,
            apply_process_limit=IN_SANDBOX_CONTAINER,
        )
    )

    def run(language: str, rows: list[dict[str, Any]]) -> ExecutionResult:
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
                        _python_source(rows, params)
                        if is_python
                        else _typescript_source(rows, params)
                    ),
                    test_bundle_ref="conformance",
                    harness_version=(
                        "python-function-v1" if is_python else "typescript-function-v1"
                    ),
                    # The same sorted list the sources key on, so the positional
                    # TypeScript call and the keyword Python call agree on which
                    # value is which.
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


@pytest.mark.parametrize("checker", sorted(_group(POSITIVE)))
def test_python_accepts_every_positive_case(
    checker: str, conformance_runner: ConformanceRunner
) -> None:
    """Positives are batched: they do not short-circuit, so one run covers all."""
    rows = _group(POSITIVE)[checker]

    result = conformance_runner("python", rows)

    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == len(rows)


@pytest.mark.skipif(NODE_MISSING, reason="node is not installed")
@pytest.mark.parametrize("checker", sorted(_group(POSITIVE)))
def test_typescript_accepts_every_positive_case(
    checker: str, conformance_runner: ConformanceRunner
) -> None:
    rows = _group(POSITIVE)[checker]

    result = conformance_runner("typescript", rows)

    assert result.verdict is Verdict.ACCEPTED
    assert result.tests_passed == len(rows)


@pytest.mark.parametrize("row", NEGATIVE, ids=lambda row: str(row["id"]))
def test_python_rejects_each_negative_case(
    row: dict[str, Any], conformance_runner: ConformanceRunner
) -> None:
    """One negative per bundle.

    The harness returns on the first failing case, so batching negatives would
    leave every row after the first untested while still asserting green.
    """
    result = conformance_runner("python", [row])

    assert result.verdict is Verdict.WRONG_ANSWER
    assert result.tests_passed == 0


@pytest.mark.skipif(NODE_MISSING, reason="node is not installed")
@pytest.mark.parametrize("row", NEGATIVE, ids=lambda row: str(row["id"]))
def test_typescript_rejects_each_negative_case(
    row: dict[str, Any], conformance_runner: ConformanceRunner
) -> None:
    result = conformance_runner("typescript", [row])

    assert result.verdict is Verdict.WRONG_ANSWER
    assert result.tests_passed == 0
