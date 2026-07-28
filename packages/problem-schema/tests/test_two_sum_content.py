"""two-sum is the reference content: it must load and offer both languages."""

from __future__ import annotations

from pathlib import Path

from algovio_contracts import Language
from algovio_problem_schema import load_problem

TWO_SUM = Path(__file__).resolve().parents[3] / "content" / "problems" / "two-sum"


def test_two_sum_offers_both_languages() -> None:
    loaded = load_problem(TWO_SUM)
    assert set(loaded.solutions) == {Language.PYTHON, Language.TYPESCRIPT}


def test_two_sum_is_at_version_three() -> None:
    assert load_problem(TWO_SUM).manifest.version == 3


def test_typescript_gets_enough_memory_for_node() -> None:
    loaded = load_problem(TWO_SUM)
    assert loaded.solutions[Language.TYPESCRIPT].limits.memory_bytes >= 192 * 1024 * 1024
    assert loaded.solutions[Language.PYTHON].limits.memory_bytes == 134_217_728


def test_typescript_starter_has_no_default_or_rest_parameters() -> None:
    starter = load_problem(TWO_SUM).solutions[Language.TYPESCRIPT].starter_code
    assert "..." not in starter
    assert "=" not in starter.split("twoSum(")[1].split(")")[0]


def test_typescript_sources_are_evaluable_as_scripts() -> None:
    """The harness evaluates solutions with vm.Script, which is script context.

    `export` is module-only syntax and is a hard SyntaxError there, so it must
    never appear in authored TypeScript content.
    """
    loaded = load_problem(TWO_SUM)
    solution = loaded.solutions[Language.TYPESCRIPT]
    for source in (solution.starter_code, solution.reference_code):
        assert "export " not in source
        assert "import " not in source


def test_typescript_starter_parameters_match_the_declared_signature() -> None:
    """A user sees the signature line and the starter side by side."""
    solution = load_problem(TWO_SUM).solutions[Language.TYPESCRIPT]
    assert "twoSum(nums: number[], target: number)" in solution.starter_code
