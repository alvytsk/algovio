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
    spec = EntrypointSpec.model_validate({"function": "twoSum", "params": ["nums", "target"]})
    assert spec.function == "twoSum"
    assert spec.params == ("nums", "target")


def test_entrypoint_no_longer_accepts_a_class() -> None:
    with pytest.raises(ValidationError):
        EntrypointSpec.model_validate(
            {"class": "Solution", "method": "twoSum", "params": ["nums", "target"]}
        )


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
                "entrypoint": {"function": "two_sum"},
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
