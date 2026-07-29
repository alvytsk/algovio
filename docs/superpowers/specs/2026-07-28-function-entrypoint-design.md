# A solution is a function, not a class

**Status:** approved design, ready for implementation planning
**Date:** 2026-07-28

## Summary

A solution to an Algovio problem is currently a method on a `class Solution`, in both languages.
The class carries no information: it has no state, no second method, and is instantiated fresh for
every test case. It exists because LeetCode does it that way.

This design removes it. An entrypoint becomes a top-level function, named by
`EntrypointSpec.function`, and both harnesses call it directly.

The Python harness switches from keyword to positional argument binding at the same time, matching
what the TypeScript harness already does.

## Scope

**In scope.** `EntrypointSpec`; the entrypoint-resolution and invocation paths in both harnesses;
the two-sum content (starters, references, `problem.yaml`, including its `version:` bump); the
starter/entrypoint structural check in `test_content_validation.py`; the test fixtures that carry
solution source or entrypoint dicts; `docs/execution-flow.md`.

**Out of scope.** Harness versioning (see D3), database migrations (see D3), the REST API shape
beyond the `entrypoint` field it already passes through, the sandbox IPC protocol, the checker
registry, and the web editor beyond its test fixtures.

**Non-goals.** Supporting design-style problems, where a stateful object receives a sequence of
method calls. Those need a harness that drives a call script, which the current one-call-per-case
harness is not, with or without a class. Removing the class costs nothing here: such a harness
would carry its own entrypoint shape regardless.

## Decisions

### D1 — `EntrypointSpec` names a function; the class is gone

```python
class EntrypointSpec(ContractModel):
    """Which callable the harness must invoke."""

    function: str = Field(min_length=1)
    params: tuple[str, ...] = ()
```

`class_name` is removed rather than made optional, and `method` is renamed to `function`. Making
it optional would leave both harnesses carrying two resolution paths — instantiate-then-getattr
and direct lookup — and two sets of tests, to serve zero current problems and no planned ones.
One problem exists in `content/`; removing outright costs one content edit and the version bump
in D3.

`params` keeps its `()` default so a zero-argument entrypoint stays expressible. The loader's
existing check that `params` matches every case's `args` (`loader.py:107-118`) is what makes that
safe, and it needs no change.

The docstring on `params` loses its paragraph about the Python harness binding by keyword and
about rows migrated from the v1 schema carrying an empty tuple. After D2 both harnesses bind
positionally, and the migrated rows the paragraph describes are superseded by the version bump in
D3 — no version a submission can bind to carries an empty `params` again.

### D2 — Both harnesses bind arguments positionally

The Python harness invokes `fn(*[args[name] for name in params])` instead of `fn(**args)`.

Under keyword binding, a user who renames a parameter — `nums` to `numbers` — gets a `TypeError`
about an unexpected keyword argument, which reads as a bug in their code rather than a naming
constraint nobody told them about. Positional binding makes only the *order* load-bearing, which
is what the signature shown in the editor communicates. It also makes the two harnesses agree:
TypeScript already maps `params` to a positional call.

The parameter *names* still matter to content authors, because `params` must match the test-case
`args` keys, but that is a manifest-level contract checked at load time, not something a solver
can break.

### D3 — Change in place; no harness version bump, no migration

The harness ids stay `python-function-v1` and `typescript-function-v1`, and `problem.yaml` stays
at `schema_version: 2`.

The payload contract does change shape, so a version bump is defensible in principle. It buys
replayability of submissions recorded against the old shape — of which there are none worth
keeping, in a pre-release system with one problem. The cost is a second copy of both harness
files, a schema version, and an Alembic data migration, all maintained forever for that.

`entrypoint` is a JSON column (`problem_version_solutions.entrypoint`), so no DDL is involved.

**The problem's own `version:` must go 2 → 3.** A stored `ProblemVersion` is an immutable
execution snapshot, and `upsert_problem` raises `SnapshotConflictError` when a published version's
entrypoint, signature or starter differs from the manifest (`seed.py:165-176`). An entrypoint
change is exactly what that guard is for, so the content bumps the version rather than being
force-seeded over.

**Consequence.** The v2 row survives, carrying a `{class, method}` entrypoint the contract can no
longer parse. It is inert: `current_version_id` moves to v3, new submissions bind to v3, and the
only reader of a stored entrypoint is submission creation (`service.py:174`), which never sees a
superseded version. Nothing needs to migrate it; a local database can also just be reset.

### D4 — Error messages name the function

Both harnesses report `no function named '<name>' was defined` when the lookup finds nothing, and
`'<name>' is not a function` (TypeScript) / `'<name>' is not callable` (Python) when the name is
bound to a non-callable. Both keep the existing `missing_entrypoint` error code and
`runtime_error` verdict, so nothing downstream of the harness changes.

The TypeScript harness previously had two distinct failure points — no class, and a class without
the method — that now collapse into one. The `'<class>' has no method '<method>'` message goes
away with them.

### D5 — Authored starters still declare the entrypoint's parameter names

`test_content_validation.py::test_starter_matches_the_declared_entrypoint` checks the Python
starter's parameter names against `params` exactly, and the TypeScript starter's arity. D2 removes
the *execution* reason for the Python half: names no longer bind anything.

The check stays anyway, with its rationale rewritten. It applies to authored content, not to
solver code, and a starter whose parameter names disagree with the manifest — and therefore with
the statement and the displayed signature — is a content bug regardless of how the harness binds.
Python's AST makes the name check free to keep, so it is kept.

The TypeScript half is unchanged in substance: arity, via `Function.length`, which is why authored
starters may use neither default nor rest parameters.

## Changes by component

### `packages/contracts/algovio_contracts/execution.py`

`EntrypointSpec` per D1.

### `sandbox/local-runner/local_runner/harness/python_function_v1.py`

Entrypoint resolution (currently lines 295-303) becomes a single `module_globals.get(name)` plus a
`callable()` guard. The per-case body drops `solution_class()` and `getattr(instance, method)` and
calls the resolved function positionally per D2. `_load_solution`'s docstring stops saying it
returns the `Solution` class — it returns the module globals, which is what it already did.

### `sandbox/local-runner/local_runner/harness/typescript_function_v1.ts`

`SolutionClass` becomes `entryFn`, resolved by the same `new Script(...)` completion-value trick
already in place — `(typeof <name> === 'undefined' ? undefined : <name>)` resolves a top-level
`function` or `const` declaration equally well, so the compilation and script-construction paths
are untouched. The per-case body drops `new (...)` and the method lookup, and calls `entryFn`
directly; the `await` stays, so an `async` entrypoint still works.

### `content/problems/two-sum/`

Starters and references lose the class and, in Python, `self`:

```python
def two_sum(nums: list[int], target: int) -> list[int]:
    ...
```

```ts
function twoSum(nums: number[], target: number): number[] {
  return [];
}
```

The reference bodies are unchanged apart from dedenting — Python's still raises `ValueError` when
no pair exists, TypeScript's still returns `[]`.

In `problem.yaml`, `version:` goes from 2 to 3 per D3, and each language's entrypoint changes,
along with the Python signature:

```yaml
    entrypoint:
      function: two_sum
      params: [nums, target]
    signature: "def two_sum(nums: list[int], target: int) -> list[int]"
```

The TypeScript `signature` is already free-standing (`twoSum(nums: number[], target: number):
number[]`) and needs no edit.

### `docs/execution-flow.md`

Line 59 describes `entrypoint` as "class, method, ordered params". It becomes "function name and
ordered params".

The two documents under `docs/adr/` and `docs/superpowers/specs/` that describe the class-based
entrypoint are records of decisions made at the time and are left alone.

## Testing

The class appears as fixture text or as an entrypoint dict in five `services/api/tests/` files,
two `services/dispatcher/tests/` files, five `sandbox/local-runner/tests/` files,
`packages/problem-schema/tests/test_loader.py`, and two files under `apps/web/src/`. Updating them
is mechanical and is the bulk of the diff.

`services/api/tests/test_content_validation.py` needs real edits rather than a rename, in both
halves of `test_starter_matches_the_declared_entrypoint`: the Python branch walks
`ast.ClassDef` → method → args and must instead find a top-level `FunctionDef` named
`entrypoint.function`, dropping the `self` filter; `_typescript_arity` and `_ARITY_SCRIPT` take a
class and a method and read `C.prototype[fn].length`, and must instead resolve the function by
name and read its own `.length`. The docstring is rewritten per D5.

Three cases are worth adding rather than translating:

1. **Wrong name** — a solution defining `twoSum` when the entrypoint says `two_sum` (and the
   mirror in TypeScript). Asserts `runtime_error` with `missing_entrypoint`. This path exists
   today but is being rewritten, so it needs coverage on the new code.
2. **Non-callable name** — `two_sum = 5`. Asserts the same verdict and code via the other guard.
3. **Renamed parameters** — a Python solution declaring `def two_sum(a, b)`. Asserts `accepted`,
   which is the behaviour D2 introduces and which would have failed before.

`test_content_validation.py` already executes every reference solution in its pinned runtime
against both bundles (commit `628860d`), so `make validate-content` verifies the content change
end to end once the harnesses are updated.

## Verification

`make validate-content`, then `make seed` against a local database — the seed must create v3
rather than raise `SnapshotConflictError`, which is what proves the version bump landed. Then a
submission in each language through the web editor: the starter must fail, the reference must
pass.
