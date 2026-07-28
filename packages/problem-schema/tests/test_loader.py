"""Loading and validating v2 problem directories."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from algovio_contracts import Language
from algovio_problem_schema import ProblemContentError, load_problem

MANIFEST: dict[str, Any] = {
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


def write_problem(
    root: Path, manifest: dict[str, Any], *, extra_files: dict[str, str] | None = None
) -> Path:
    directory = root / str(manifest["slug"])
    directory.mkdir()
    (directory / "problem.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    (directory / "statement.md").write_text("# Sample", encoding="utf-8")
    (directory / "tests.public.json").write_text(json.dumps(CASES), encoding="utf-8")
    (directory / "tests.hidden.json").write_text(json.dumps(CASES), encoding="utf-8")
    (directory / "starter.py").write_text(
        "class Solution:\n    def solve(self, a, b): ...\n", encoding="utf-8"
    )
    (directory / "reference.py").write_text(
        "class Solution:\n    def solve(self, a, b): return a + b\n", encoding="utf-8"
    )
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
            "reference.ts": (
                "class Solution { solve(a: number, b: number): number { return a + b; } }"
            ),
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
            "reference.ts": (
                "class Solution { solve(a: number, b: number): number { return a + b; } }"
            ),
        },
    )
    with pytest.raises(ProblemContentError, match="192"):
        load_problem(directory)


def test_rejects_an_unknown_runtime(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["solutions"]["typescript"] = {
        "runtime": "bun-1-v1",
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
            "reference.ts": (
                "class Solution { solve(a: number, b: number): number { return a + b; } }"
            ),
        },
    )
    with pytest.raises(ProblemContentError, match="bun-1-v1"):
        load_problem(directory)


def test_rejects_a_runtime_id_that_merely_resembles_node(tmp_path: Path) -> None:
    """A near-miss like ``node24-v1`` must not silently bypass the memory floor
    the way a ``startswith("node-")`` check would."""
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["limits"]["memory_bytes"] = 134_217_728
    manifest["solutions"]["typescript"] = {
        "runtime": "node24-v1",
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
            "reference.ts": (
                "class Solution { solve(a: number, b: number): number { return a + b; } }"
            ),
        },
    )
    with pytest.raises(ProblemContentError, match="node24-v1"):
        load_problem(directory)


def test_rejects_schema_version_one(tmp_path: Path) -> None:
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["schema_version"] = 1
    with pytest.raises(ProblemContentError):
        load_problem(write_problem(tmp_path, manifest))
