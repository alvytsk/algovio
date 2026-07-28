"""Test harness ``python-function-v1``.

This file is copied into the sandbox workspace and executed there as a
standalone script. It must therefore:

- import nothing outside the standard library;
- import nothing from ``local_runner`` (the sandbox has no access to it);
- never raise out of ``main`` — every outcome is a structured JSON result.

Contract with the executor::

    python -I -B harness.py payload.json

``payload.json`` describes the entrypoint, the checker and the cases. The
harness writes ``result.json`` next to it and exits 0 for every *user* outcome,
including a wrong answer. A non-zero exit means the harness itself failed and
the executor reports ``sandbox_error``.
"""

from __future__ import annotations

import io
import json
import os
import resource
import sys
import time
import traceback
from typing import Any

HARNESS_VERSION = "python-function-v1"

VERDICT_ACCEPTED = "accepted"
VERDICT_WRONG_ANSWER = "wrong_answer"
VERDICT_COMPILATION_ERROR = "compilation_error"
VERDICT_RUNTIME_ERROR = "runtime_error"
VERDICT_MEMORY_LIMIT_EXCEEDED = "memory_limit_exceeded"
VERDICT_OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"

MAX_MESSAGE_CHARS = 2000
MAX_VALUE_REPR_CHARS = 400


class BoundedWriter(io.TextIOBase):
    """A text sink that stops storing data past ``limit`` bytes.

    User code that prints in a loop must not be able to exhaust the sandbox's
    memory before the wall-clock timeout fires, so the buffer is capped rather
    than merely truncated at the end.
    """

    def __init__(self, limit: int) -> None:
        super().__init__()
        self._limit = limit
        self._chunks: list[str] = []
        self._size = 0
        self.truncated = False

    def writable(self) -> bool:
        return True

    def write(self, s: str, /) -> int:
        encoded = len(s.encode("utf-8", "replace"))
        remaining = self._limit - self._size
        if remaining <= 0:
            self.truncated = True
            return len(s)
        if encoded > remaining:
            self.truncated = True
            s = s[:remaining]
        self._chunks.append(s)
        self._size += len(s.encode("utf-8", "replace"))
        return len(s)

    def value(self) -> str:
        return "".join(self._chunks)


# --------------------------------------------------------------------------
# Checkers
#
# Checkers are referenced by identifier from the test bundle. Content never
# ships checker *code*, so adding a problem can never add executable logic to
# the sandbox.
# --------------------------------------------------------------------------


def _check_exact(args: dict[str, Any], expected: Any, actual: Any) -> tuple[bool, str | None]:
    if actual == expected:
        return True, None
    return False, f"expected {_short(expected)}, got {_short(actual)}"


def _check_unordered(args: dict[str, Any], expected: Any, actual: Any) -> tuple[bool, str | None]:
    if not isinstance(actual, (list, tuple)):
        return False, f"expected a sequence, got {type(actual).__name__}"
    if sorted(map(repr, actual)) == sorted(map(repr, expected)):
        return True, None
    return False, f"expected the elements of {_short(expected)}, got {_short(actual)}"


def _check_two_sum_indices(
    args: dict[str, Any], expected: Any, actual: Any
) -> tuple[bool, str | None]:
    """Any two *distinct* indices whose values sum to ``target`` are correct.

    The order of the returned indices is irrelevant, and a solution is not
    required to reproduce the indices recorded in ``expected``.
    """
    nums = args.get("nums")
    target = args.get("target")
    if not isinstance(nums, list) or not isinstance(target, int):
        return False, "malformed test case: expected 'nums' and 'target' arguments"

    if not isinstance(actual, (list, tuple)):
        return False, f"expected a list of two indices, got {type(actual).__name__}"
    if len(actual) != 2:
        return False, f"expected exactly 2 indices, got {len(actual)}"

    first, second = actual
    if not isinstance(first, int) or not isinstance(second, int):
        return False, f"indices must be integers, got {_short(actual)}"
    if isinstance(first, bool) or isinstance(second, bool):
        return False, f"indices must be integers, got {_short(actual)}"
    if first == second:
        return False, f"indices must be distinct, got {_short(actual)}"
    if not (0 <= first < len(nums)) or not (0 <= second < len(nums)):
        return False, f"indices out of range for an array of length {len(nums)}: {_short(actual)}"

    total = nums[first] + nums[second]
    if total != target:
        return False, (
            f"nums[{first}] + nums[{second}] == {nums[first]} + {nums[second]} == {total}, "
            f"expected {target}"
        )
    return True, None


CHECKERS = {
    "exact": _check_exact,
    "unordered": _check_unordered,
    "two_sum_indices": _check_two_sum_indices,
}


def _short(value: Any) -> str:
    try:
        text = repr(value)
    except Exception:  # noqa: BLE001 - a __repr__ can raise; never let that abort the run
        return "<unrepresentable>"
    if len(text) > MAX_VALUE_REPR_CHARS:
        return text[:MAX_VALUE_REPR_CHARS] + "…"
    return text


def _jsonable(value: Any) -> Any:
    """Reduce ``value`` to something ``json.dumps`` accepts."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return _short(value)


def _cpu_time_ms() -> int:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return int((usage.ru_utime + usage.ru_stime) * 1000)


def _peak_memory_bytes() -> int:
    # ru_maxrss is in kilobytes on Linux.
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def _load_solution(source: str, stdout: BoundedWriter, stderr: BoundedWriter) -> Any:
    """Compile and import the user's module, returning the ``Solution`` class.

    Raises :class:`_UserError` for anything the user is responsible for.
    """
    try:
        code = compile(source, "solution.py", "exec")
    except SyntaxError as exc:
        raise _UserError(
            VERDICT_COMPILATION_ERROR,
            f"{type(exc).__name__}: {exc.msg} (line {exc.lineno})",
            "syntax_error",
        ) from exc

    module_globals: dict[str, Any] = {"__name__": "solution", "__file__": "solution.py"}
    try:
        with _Redirect(stdout, stderr):
            exec(code, module_globals)  # noqa: S102 - this is the point of the sandbox
    except MemoryError as exc:
        raise _UserError(
            VERDICT_MEMORY_LIMIT_EXCEEDED, "memory limit exceeded while importing", "oom"
        ) from exc
    except BaseException as exc:  # user code may raise anything
        raise _UserError(VERDICT_RUNTIME_ERROR, _format_exception(exc), "import_error") from exc
    return module_globals


class _UserError(Exception):
    def __init__(self, verdict: str, message: str, error_code: str) -> None:
        super().__init__(message)
        self.verdict = verdict
        self.message = message
        self.error_code = error_code


class _Redirect:
    """``contextlib.redirect_stdout``/``stderr`` combined, without the import."""

    def __init__(self, stdout: BoundedWriter, stderr: BoundedWriter) -> None:
        self._stdout = stdout
        self._stderr = stderr

    def __enter__(self) -> None:
        self._saved = (sys.stdout, sys.stderr)
        sys.stdout, sys.stderr = self._stdout, self._stderr

    def __exit__(self, *exc_info: object) -> None:
        sys.stdout, sys.stderr = self._saved


def _format_exception(exc: BaseException) -> str:
    """Format a traceback with the harness frames stripped.

    A user should see their own stack, not ours.
    """
    parts = traceback.format_exception(type(exc), exc, exc.__traceback__)
    kept = [part for part in parts if "harness.py" not in part]
    text = "".join(kept or parts).strip()
    if len(text) > MAX_MESSAGE_CHARS:
        text = text[-MAX_MESSAGE_CHARS:]
    return text


def run(payload: dict[str, Any]) -> dict[str, Any]:
    limits = payload["limits"]
    output_limit = int(limits["outputBytes"])
    stdout = BoundedWriter(output_limit)
    stderr = BoundedWriter(output_limit)

    bundle = payload["testBundle"]
    # The entrypoint arrives on the payload, not in the bundle: a bundle is
    # language-independent, so one serves every language of a problem version.
    entrypoint = payload["entrypoint"]
    checker_id = bundle["checker"]
    checker = CHECKERS.get(checker_id)
    started = time.monotonic()

    def finish(
        verdict: str,
        cases: list[dict[str, Any]],
        *,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        truncated = stdout.truncated or stderr.truncated
        # An output-limit violation outranks a correctness verdict: the run did
        # not happen under valid conditions, and runaway printing is the more
        # actionable thing to tell the user about. It does not outrank a
        # compilation or runtime error, which explain themselves.
        if truncated and verdict in (VERDICT_ACCEPTED, VERDICT_WRONG_ANSWER):
            verdict = VERDICT_OUTPUT_LIMIT_EXCEEDED
            error_code = error_code or "output_limit"
        return {
            "harnessVersion": HARNESS_VERSION,
            "verdict": verdict,
            "errorCode": error_code,
            "testsTotal": len(bundle["cases"]),
            "testsPassed": sum(1 for case in cases if case["passed"]),
            "cases": cases,
            "stdout": stdout.value(),
            "stderr": stderr.value(),
            "outputTruncated": truncated,
            "wallTimeMs": int((time.monotonic() - started) * 1000),
            "cpuTimeMs": _cpu_time_ms(),
            "memoryBytes": _peak_memory_bytes(),
        }

    if checker is None:
        return finish(VERDICT_RUNTIME_ERROR, [], error_code=f"unknown_checker:{checker_id}")

    try:
        module_globals = _load_solution(payload["sourceCode"], stdout, stderr)
    except _UserError as failure:
        # The message is the whole point for a syntax or import error: surface
        # it on stderr rather than leaving the user with a bare error code.
        stderr.write(failure.message + "\n")
        return finish(failure.verdict, [], error_code=failure.error_code)

    class_name = entrypoint["class"]
    method_name = entrypoint["method"]

    solution_class = module_globals.get(class_name)
    if solution_class is None:
        stderr.write(f"no class named '{class_name}' was defined\n")
        return finish(VERDICT_RUNTIME_ERROR, [], error_code="missing_entrypoint")
    if not callable(solution_class):
        stderr.write(f"'{class_name}' is not callable\n")
        return finish(VERDICT_RUNTIME_ERROR, [], error_code="missing_entrypoint")

    cases: list[dict[str, Any]] = []
    for case in bundle["cases"]:
        hidden = bool(case.get("hidden"))
        args = case.get("args") or {}
        case_started = time.monotonic()
        try:
            with _Redirect(stdout, stderr):
                instance = solution_class()
                method = getattr(instance, method_name)
                actual = method(**args)
        except MemoryError:
            cases.append(_case_result(case, hidden, False, "memory limit exceeded", case_started))
            return finish(VERDICT_MEMORY_LIMIT_EXCEEDED, cases, error_code="oom")
        except BaseException as exc:  # noqa: BLE001 - user code may raise anything
            cases.append(_case_result(case, hidden, False, _format_exception(exc), case_started))
            return finish(VERDICT_RUNTIME_ERROR, cases, error_code="exception")

        passed, message = checker(args, case.get("expected"), actual)
        cases.append(_case_result(case, hidden, passed, message, case_started, actual=actual))
        if not passed:
            return finish(VERDICT_WRONG_ANSWER, cases)

    return finish(VERDICT_ACCEPTED, cases)


def _case_result(
    case: dict[str, Any],
    hidden: bool,
    passed: bool,
    message: str | None,
    started: float,
    actual: Any = None,
) -> dict[str, Any]:
    """Build one case result, withholding inputs for hidden cases."""
    result: dict[str, Any] = {
        "caseId": case["id"],
        "passed": passed,
        "durationMs": int((time.monotonic() - started) * 1000),
        "message": message,
    }
    if not hidden:
        result["args"] = _jsonable(case.get("args") or {})
        result["expected"] = _jsonable(case.get("expected"))
        result["actual"] = _jsonable(actual)
    return result


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("usage: harness.py <payload.json>\n")
        return 2
    payload_path = argv[1]
    with open(payload_path, encoding="utf-8") as handle:
        payload = json.load(handle)

    result = run(payload)

    out_path = os.path.join(os.path.dirname(os.path.abspath(payload_path)), "result.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
