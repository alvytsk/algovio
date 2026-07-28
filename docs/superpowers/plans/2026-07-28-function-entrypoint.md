# Function Entrypoint Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `class Solution` entrypoint with a top-level function, in the contract, both sandbox harnesses, and all content.

**Architecture:** `EntrypointSpec` drops `class_name` and renames `method` to `function`. Both harnesses resolve that name in the executed module's global scope and call it directly, positionally, instead of instantiating a class and looking up a method. The change is a single atomic rename across the contract and its consumers, so it is sequenced by *which test suite goes green*, not by which layer is touched.

**Tech Stack:** Python 3.13 (Pydantic v2, pytest), TypeScript on Node 24 (native type stripping, `node:vm`), Vitest for the web tests, Alembic + SQLAlchemy for storage, `uv` and `pnpm` as the runners.

**Design:** `docs/superpowers/specs/2026-07-28-function-entrypoint-design.md`

## Global Constraints

- `EntrypointSpec` is exactly `function: str` (`min_length=1`) and `params: tuple[str, ...] = ()`. There is no `class`, no `class_name`, and no `method` anywhere after Task 1.
- Harness ids stay `python-function-v1` and `typescript-function-v1`. `problem.yaml` stays at `schema_version: 2`. No new harness file, no Alembic migration.
- `content/problems/two-sum/problem.yaml` bumps `version: 2` → `version: 3`. Seeding without this bump raises `SnapshotConflictError`.
- Both harnesses bind arguments positionally, from `params`, in order.
- Missing-entrypoint messages: `no function named '<name>' was defined`; and `'<name>' is not callable` (Python) / `'<name>' is not a function` (TypeScript). The error code stays `missing_entrypoint` and the verdict stays `runtime_error`.
- Alembic migration files under `services/api/alembic/versions/` and the tests in `services/api/tests/test_migrations.py` are **historical records**. They contain `{"class": "Solution", ...}` as raw JSON strings, never validated through `EntrypointSpec`. Do not touch them.
- `docs/adr/` and `docs/superpowers/specs/2026-07-27-*` describe the previous design. Do not touch them.
- `uv run pytest` only covers `services/api/tests`, `services/dispatcher/tests` and `sandbox/local-runner/tests` (see `pyproject.toml` `testpaths`). The `packages/*/tests` suites must be named explicitly on the command line.

## Red Window

Tasks 1 and 2 split one atomic contract change. **After Task 1, `services/api/tests` and `services/dispatcher/tests` fail** — their fixtures still build `{"class": ...}` entrypoints. That is expected and Task 2 fixes it. Do not chase those failures during Task 1; verify Task 1 with the sandbox and package suites only.

---

### Task 1: Contract and both harnesses execute a function

**Files:**
- Modify: `packages/contracts/algovio_contracts/execution.py:51-62`
- Modify: `sandbox/local-runner/local_runner/harness/python_function_v1.py:178`, `:294-315`
- Modify: `sandbox/local-runner/local_runner/harness/typescript_function_v1.ts:222-226`, `:277-281`, `:312-352`
- Modify: `sandbox/local-runner/tests/conftest.py:99-106`, `:164-167`
- Modify: `content/problems/two-sum/starter.py`, `reference.py`, `starter.ts`, `reference.ts`, `problem.yaml` (amended in — see below)
- Test: `packages/contracts/tests/test_execution_contract.py:33-37`, `:50-60`
- Test: `packages/problem-schema/tests/test_loader.py` (5 entrypoint dicts, plus starter/reference source strings)
- Test: `sandbox/local-runner/tests/test_executor.py`, `test_typescript_harness.py`, `test_isolation.py`, `test_spool.py`, `test_checker_conformance.py`

> **Amended during execution.** The content rewrite and `version:` bump originally sat in Task 3. `sandbox/local-runner/tests/conftest.py:50-56` loads the real manifest through `load_problem(TWO_SUM)`, and `packages/problem-schema/tests/test_two_sum_content.py` loads it too, so neither suite can go green while the manifest still declares a class entrypoint. Task 3's Steps 3 and 4 moved here verbatim as Steps 15 and 16 below.

**Interfaces:**
- Produces: `EntrypointSpec(function: str, params: tuple[str, ...])` — consumed by Tasks 2, 3 and 4. Serialized field name is `function` (no alias); harness payloads read `payload["entrypoint"]["function"]` in Python and `payload.entrypoint.function` in TypeScript.
- Produces: the sandbox conftest factories `make_request` and `make_ts_request`, whose default entrypoints become `{"function": "two_sum" | "twoSum", "params": ["nums", "target"]}`.

- [ ] **Step 1: Write the failing contract test**

Replace `test_entrypoint_carries_ordered_params` in `packages/contracts/tests/test_execution_contract.py:33-37` and add a rejection test beside it:

```python
def test_entrypoint_carries_ordered_params() -> None:
    spec = EntrypointSpec.model_validate({"function": "twoSum", "params": ["nums", "target"]})
    assert spec.function == "twoSum"
    assert spec.params == ("nums", "target")


def test_entrypoint_no_longer_accepts_a_class() -> None:
    with pytest.raises(ValidationError):
        EntrypointSpec.model_validate(
            {"class": "Solution", "method": "twoSum", "params": ["nums", "target"]}
        )
```

`test_bundle_no_longer_accepts_entrypoint` at `:50-60` passes an entrypoint dict that must never validate at all; change its literal to `{"function": "two_sum"}` so it still tests the bundle's rejection rather than accidentally testing the entrypoint's.

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest packages/contracts/tests/test_execution_contract.py -v`
Expected: FAIL — `test_entrypoint_carries_ordered_params` errors on the missing `class` field, `test_entrypoint_no_longer_accepts_a_class` fails because the old model accepts it.

- [ ] **Step 3: Change the contract**

`packages/contracts/algovio_contracts/execution.py:51-62` becomes:

```python
class EntrypointSpec(ContractModel):
    """Which callable the harness must invoke."""

    function: str = Field(min_length=1)
    params: tuple[str, ...] = ()
    """Ordered parameter names.

    Both harnesses invoke positionally, so only the order is load-bearing at
    execution time. Content authoring is what keeps the names meaningful: the
    loader checks them against every test case's arguments.
    """
```

`Field(alias="class")` goes away with `class_name`, so nothing here needs an alias.

- [ ] **Step 4: Run the contract test to verify it passes**

Run: `uv run pytest packages/contracts/tests/test_execution_contract.py -v`
Expected: PASS.

- [ ] **Step 5: Write the failing Python harness fixture**

> **Amended during execution.** This step originally named a constant `ACCEPTED` and a test `test_accepted`; neither exists. The first Python fixture in the file is `WRONG_ANSWER`, and the accepted-path test is `test_correct_solution_is_accepted`, which draws its source from the `reference_solution` fixture — i.e. from real content, migrated in Steps 15-16.

In `sandbox/local-runner/tests/test_executor.py`, the module-level `WRONG_ANSWER` fixture at `:18-22` currently reads:

```python
WRONG_ANSWER = """
class Solution:
    def two_sum(self, nums, target):
        return [0, 1]
"""
```

Rewrite it as a bare function, which is the behaviour being introduced:

```python
WRONG_ANSWER = """
def two_sum(nums, target):
    return [0, 1]
"""
```

- [ ] **Step 6: Run it to verify it fails**

Run: `uv run pytest sandbox/local-runner/tests/test_executor.py::test_wrong_answer_reports_the_failing_case -v`
Expected: FAIL — verdict is `runtime_error` with `missing_entrypoint`, because the conftest still declares a class entrypoint and the harness still looks for one.

Note that **no** sandbox test can reach green until Steps 15-16 migrate the content: `conftest.py:50-56` builds every bundle from `load_problem(TWO_SUM)`, so a manifest still declaring a class entrypoint fails validation at collection. The red-to-green confirmation for both harnesses lands at Step 17.

- [ ] **Step 7: Rewrite the Python harness entrypoint resolution**

`sandbox/local-runner/local_runner/harness/python_function_v1.py:294-303` becomes:

```python
    function_name = entrypoint["function"]
    params = entrypoint.get("params") or ()

    entry_fn = module_globals.get(function_name)
    if entry_fn is None:
        stderr.write(f"no function named '{function_name}' was defined\n")
        return finish(VERDICT_RUNTIME_ERROR, [], error_code="missing_entrypoint")
    if not callable(entry_fn):
        stderr.write(f"'{function_name}' is not callable\n")
        return finish(VERDICT_RUNTIME_ERROR, [], error_code="missing_entrypoint")
```

The per-case invocation at `:311-314` becomes:

```python
            with _Redirect(stdout, stderr):
                actual = entry_fn(*[args[name] for name in params])
```

`instance = solution_class()` and `method = getattr(instance, method_name)` are deleted.

`_load_solution`'s docstring at `:178` says it returns "the ``Solution`` class"; it returns the module globals and always did. Correct it to:

```python
    """Compile and exec the user's module, returning its globals.
```

- [ ] **Step 8: Update the sandbox conftest factories**

The harness now reads `entrypoint["function"]` while the factories still send `{"class": ...}`, so the test cannot pass until both move. Do this before running it again.

`sandbox/local-runner/tests/conftest.py:99-106` — the Python factory's default entrypoint:

```python
                entrypoint=entrypoint
                or EntrypointSpec.model_validate(
                    {"function": default_method, "params": ["nums", "target"]}
                ),
```

Rename the local `default_method` at `:87` to `default_function` for accuracy, and update its one use above:

```python
        default_function = "two_sum" if language is Language.PYTHON else "twoSum"
```

`conftest.py:164-167` — the TypeScript factory:

```python
                entrypoint=EntrypointSpec.model_validate(
                    {"function": "twoSum", "params": ["nums", "target"]}
                ),
```

- [ ] **Step 9: Confirm the harness reads the new payload shape**

Run: `uv run pytest sandbox/local-runner/tests/test_executor.py -v`
Expected: still red, but the failures must no longer be `KeyError: 'function'` or a `ValidationError` on the entrypoint — those would mean the harness and the factories disagree. Collection-time failures from `load_problem(TWO_SUM)` are expected until Step 16.

- [ ] **Step 10: Rewrite the remaining Python solution fixtures**

Every remaining `class Solution:` / `def <name>(self, ...)` pair in the sandbox tests becomes a top-level `def <name>(...)` with `self` dropped and the body dedented by four spaces. Files and counts: `test_executor.py` (8 remaining), `test_isolation.py` (4), `test_spool.py` (1), `test_checker_conformance.py` (1, inside the `f"class Solution:\n"` source builder at `:87-90`).

Three of these are **not** mechanical — do them deliberately:

`test_executor.py:24-28` — `SYNTAX_ERROR` is a class header missing its colon. It must stay a syntax error in the new shape:

```python
SYNTAX_ERROR = """
def two_sum(nums, target)
    return [0, 1]
"""
```

`test_executor.py:51-54` — `MISSING_CLASS` is *already* a bare top-level `two_sum`, which this change makes a **valid, accepted solution**. Left alone, `test_missing_entrypoint_class_is_a_runtime_error` at `:137-143` would invert silently. Rename the constant and give it a name that does not match the entrypoint:

```python
MISSING_ENTRYPOINT = """
def twoSum(nums, target):
    return [0, 1]
"""
```

and rename the test to `test_a_missing_function_is_a_runtime_error`, passing `MISSING_ENTRYPOINT`. Its two assertions are unchanged.

`test_checker_conformance.py:86-90` — the Python source builder. `signature` there already excludes `self`:

```python
        f"def solve({signature}):\n"
        f"    return TABLE[json.dumps([{signature}], separators=(',', ':'))]\n"
```

and its entrypoint dict at `:159` becomes `{"function": "solve", "params": params}`.

- [ ] **Step 11: Check the Python fixtures for leftovers**

Run: `grep -rn "class Solution" sandbox/local-runner/tests/`
Expected: only TypeScript fixtures remain, in `test_typescript_harness.py` and the TypeScript half of `test_checker_conformance.py`. Steps 12-13 clear those.

- [ ] **Step 12: Rewrite the TypeScript harness**

`typescript_function_v1.ts:222-226` — the payload type:

```ts
interface Entrypoint {
  function: string;
  params: string[];
}
```

`:277-281` — the identifier guard:

```ts
  const functionName = payload.entrypoint.function;
  if (!IDENTIFIER.test(functionName)) {
    stderr.write(`'${functionName}' is not a valid function name\n`);
    return finish(VERDICT_RUNTIME_ERROR, 'missing_entrypoint');
  }
```

`:312-335` — resolution. The `new Script(...)` completion-value trick is unchanged in mechanism: a top-level `function` or `const` declaration is readable from the script's final expression exactly as a class was.

```ts
  let entryFn: unknown;
  try {
    // `filename` is what makes a thrown error report solution.ts:<line>. Type
    // stripping replaces types with spaces, so positions stay accurate.
    //
    // `typeof` rather than a bare reference: a solution that never declares
    // the function must reach the missing-entrypoint branch below, not a
    // ReferenceError that reads like a crash.
    entryFn = new Script(
      `${js}\n;(typeof ${functionName} === 'undefined' ? undefined : ${functionName});`,
      { filename: 'solution.ts' },
    ).runInContext(context);
  } catch (error) {
    stderr.write(`${formatError(error)}\n`);
    if (errorName(error) === 'SyntaxError') {
      return finish(VERDICT_COMPILATION_ERROR, 'syntax_error');
    }
    return finish(VERDICT_RUNTIME_ERROR, 'import_error');
  }

  if (typeof entryFn !== 'function') {
    stderr.write(`no function named '${functionName}' was defined\n`);
    return finish(VERDICT_RUNTIME_ERROR, 'missing_entrypoint');
  }
```

`:337-357` — invocation. `const { method, params } = payload.entrypoint;` becomes `const { params } = payload.entrypoint;`, and the per-case body loses the instantiation and method lookup entirely:

```ts
    try {
      // Awaited, so an `async` entrypoint works rather than returning a
      // Promise the checker would reject.
      actual = await (entryFn as (...a: unknown[]) => unknown)(
        ...params.map((name) => args[name]),
      );
    } catch (error) {
```

The `'<class>' has no method '<method>'` branch is deleted; a non-function name is already caught by the `typeof` guard above.

- [ ] **Step 13: Rewrite the TypeScript solution fixtures**

`test_typescript_harness.py` — each `class Solution { twoSum(...) {...} }` becomes `function twoSum(...) {...}`. Two need care:

`:35` — `NON_ERASABLE` must keep the `enum`, which is what makes it non-erasable:

```python
NON_ERASABLE = "enum Direction { Up } function twoSum(): number[] { return []; }"
```

`:59` — `MISSING_CLASS` is a bare `twoSum` function, which now **passes**. Same trap as Python. Replace with a differently-named function and rename the constant and its test (`test_a_missing_class_is_reported` at `:118` → `test_a_missing_function_is_reported`):

```python
MISSING_ENTRYPOINT = "function solve(nums: number[], t: number): number[] { return [0, 1]; }"
```

`test_checker_conformance.py:97-102` — the TypeScript source builder:

```python
        f"function solve({signature}): unknown {{\n"
        f"  return TABLE[JSON.stringify([{', '.join(params)}])];\n"
        f"}}\n"
```

- [ ] **Step 14: Update the problem-schema loader tests**

`packages/problem-schema/tests/test_loader.py` — five entrypoint dicts at `:34`, `:82`, `:138`, `:162`, `:189` become `{"function": "solve", "params": ["a", "b"]}`. The Python starter and reference strings at `:55` and `:58` become `"def solve(a, b): ...\n"` and `"def solve(a, b): return a + b\n"`. Every TypeScript starter/reference string of the form `class Solution { solve(a: number, b: number): number { ... } }` becomes `function solve(a: number, b: number): number { ... }`.

- [ ] **Step 15: Rewrite the four content files**

`content/problems/two-sum/starter.py`:

```python
def two_sum(nums: list[int], target: int) -> list[int]:
    # Return the indices of the two numbers that add up to `target`.
    # Exactly one valid answer exists; the order of the indices does not matter.
    ...
```

`content/problems/two-sum/reference.py`:

```python
def two_sum(nums: list[int], target: int) -> list[int]:
    seen: dict[int, int] = {}
    for index, value in enumerate(nums):
        complement = target - value
        if complement in seen:
            return [seen[complement], index]
        # Insert *after* the lookup, otherwise a value could pair with itself.
        seen[value] = index
    raise ValueError("no valid pair exists, but the problem guarantees one")
```

`content/problems/two-sum/starter.ts`:

```ts
function twoSum(nums: number[], target: number): number[] {
  // Your code here.
  return [];
}
```

`content/problems/two-sum/reference.ts`:

```ts
function twoSum(nums: number[], target: number): number[] {
  const seen = new Map<number, number>();
  for (let i = 0; i < nums.length; i++) {
    const complement = target - nums[i];
    const found = seen.get(complement);
    if (found !== undefined) return [found, i];
    seen.set(nums[i], i);
  }
  return [];
}
```

- [ ] **Step 16: Update the manifest**

`content/problems/two-sum/problem.yaml` — bump the version and rewrite both entrypoints. `version: 2` at the top becomes:

```yaml
version: 3
```

(`schema_version: 2` on the line above is a different field and does **not** change.)

Under `solutions.python`:

```yaml
    entrypoint:
      function: two_sum
      params: [nums, target]
    signature: "def two_sum(nums: list[int], target: int) -> list[int]"
```

Under `solutions.typescript`:

```yaml
    entrypoint:
      function: twoSum
      params: [nums, target]
```

The TypeScript `signature` line is already `twoSum(nums: number[], target: number): number[]` and does not change. Leave `limits` and its comment alone.

- [ ] **Step 17: Run the sandbox and package suites**

Run: `uv run pytest sandbox/local-runner/tests packages/contracts/tests packages/problem-schema/tests -v`
Expected: PASS, including `packages/problem-schema/tests/test_two_sum_content.py`, which loads the real manifest. `services/api/tests` and `services/dispatcher/tests` are red — see the Red Window section; Task 2 fixes them.

- [ ] **Step 18: Commit**

```bash
git add packages/contracts/algovio_contracts/execution.py \
        packages/contracts/tests/test_execution_contract.py \
        packages/problem-schema/tests/test_loader.py \
        sandbox/local-runner/local_runner/harness/ \
        sandbox/local-runner/tests/ \
        content/problems/two-sum
git commit -m "feat(sandbox)!: invoke a top-level function, not a Solution class"
```

---

### Task 2: API, dispatcher and web fixtures follow the contract

**Files:**
- Test: `services/api/tests/test_submissions.py:14`, `:80`, `:216`
- Test: `services/api/tests/test_health.py:23`
- Test: `services/api/tests/test_sse.py:29`
- Test: `services/api/tests/test_execution_state.py:28`
- Test: `services/api/tests/test_problems.py:91`
- Test: `services/dispatcher/tests/test_relay.py:18`
- Test: `services/dispatcher/tests/test_worker.py:33-44`
- Test: `apps/web/src/pages/problem.test.tsx:27`, `:33`
- Test: `apps/web/src/features/submissions/execution-state.test.ts`

**Interfaces:**
- Consumes: `EntrypointSpec(function, params)` from Task 1.

- [ ] **Step 1: Run the failing suites to see the scope**

Run: `uv run pytest services/api/tests services/dispatcher/tests -x -q`
Expected: FAIL — validation errors on `entrypoint`, and `runtime_error`/`missing_entrypoint` verdicts from class-shaped source fixtures.

- [ ] **Step 2: Update the Python solution source constants**

`test_submissions.py:14`, `test_health.py:23`, `test_sse.py:29`, `test_execution_state.py:28` and `test_relay.py:18` all hold the same one-line string. In each, replace:

```python
SOLUTION = "class Solution:\n    def two_sum(self, nums, target):\n        return [0, 1]\n"
```

with:

```python
SOLUTION = "def two_sum(nums, target):\n    return [0, 1]\n"
```

(`test_health.py:23` binds it to a local `solution` rather than a module constant — same replacement, same line.)

- [ ] **Step 3: Update the dispatcher worker fixtures**

`test_worker.py:33-44`:

```python
WRONG_ANSWER = """
def two_sum(nums, target):
    return [0, 1]
"""

INFINITE_LOOP = """
def two_sum(nums, target):
    while True:
        pass
"""
```

- [ ] **Step 4: Update the seeded entrypoint and the TypeScript source**

`test_submissions.py:80` — inside the seeded solution dict, `"class": "Solution",` and its sibling `"method": ...` key become a single `"function": "two_sum",`. Keep `"params"` as it is.

`test_submissions.py:216`:

```python
            "sourceCode": "function twoSum() { return []; }",
```

- [ ] **Step 5: Update the starter-code assertion**

`test_problems.py:91` asserts the seeded TypeScript starter contains a class:

```python
    assert "class Solution" in by_language["typescript"]["starterCode"]
```

The assertion's purpose is that the *TypeScript* starter came back for the TypeScript language, so key it on something TypeScript-specific that survives Task 3:

```python
    assert "function twoSum" in by_language["typescript"]["starterCode"]
```

- [ ] **Step 6: Run the backend suites**

Run: `uv run pytest -q`
Expected: PASS, except `services/api/tests/test_content_validation.py`, which is skipped outside the sandbox container (it needs the pinned Node). Task 3 covers it.

- [ ] **Step 7: Update the web fixtures**

`apps/web/src/pages/problem.test.tsx:27` and `:33`:

```ts
  starterCode: 'def two_sum(nums, target):\n    pass\n',
```

```ts
  starterCode: 'function twoSum(nums: number[], target: number): number[] {\n}\n',
```

`apps/web/src/features/submissions/execution-state.test.ts:41`:

```ts
  sourceCode: 'def two_sum(nums, target): ...',
```

The `aria-label="Solution"` occurrences in `problem.test.tsx` are the editor's accessible name, not solution source — leave every one of them alone.

- [ ] **Step 8: Run the frontend tests**

Run: `pnpm run test`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add services/api/tests services/dispatcher/tests apps/web/src
git commit -m "test: solution fixtures are functions, not classes"
```

---

### Task 3: The content-validation check

> **Amended during execution.** The content rewrite and the `version:` bump that were Steps 3 and 4 of this task moved into Task 1. `sandbox/local-runner/tests/conftest.py:50-56` loads the real `content/problems/two-sum` manifest through `load_problem(TWO_SUM)`, so the sandbox suite could not go green while the manifest still declared a class entrypoint. Task 1 owns the content; this task keeps the validation check. `packages/problem-schema/tests/test_two_sum_content.py` loads the same manifest and was likewise verified under Task 1.

**Files:**
- Modify: `services/api/tests/test_content_validation.py:95-160`

**Interfaces:**
- Consumes: `EntrypointSpec(function, params)`, the harnesses, and the migrated `content/problems/two-sum` — all from Task 1.

- [ ] **Step 1: Rewrite the content-validation structural check**

`test_content_validation.py:95-132`. The Python branch walks `ast.ClassDef` → method → args; it must find a top-level function instead. Per design D5 the exact-name check survives — it is a content-authoring standard, not an execution requirement.

```python
@pytest.mark.parametrize(("directory", "language"), CASES, ids=CASE_IDS)
def test_starter_matches_the_declared_entrypoint(directory: Path, language: Language) -> None:
    """Python checks names exactly; TypeScript checks arity.

    Both harnesses bind positionally, so names bind nothing at execution time.
    They are still checked in Python, where the AST makes it free: a starter
    whose parameter names disagree with the manifest also disagrees with the
    statement and the signature shown in the editor, which is a content bug.
    TypeScript can only be checked for arity — which is why authored
    TypeScript starters may use neither default nor rest parameters.
    """
    _requires_node(language)
    solution = load_problem(directory).solutions[language]
    entrypoint = solution.manifest.entrypoint

    if language is Language.PYTHON:
        tree = ast.parse(solution.starter_code)
        functions = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name == entrypoint.function
        ]
        assert functions, f"{directory}: no function {entrypoint.function} in the starter"
        names = [arg.arg for arg in functions[0].args.args]
        assert names == list(entrypoint.params), (
            f"{directory}: {names} != {list(entrypoint.params)}"
        )
    else:
        assert "..." not in solution.starter_code, f"{directory}: rest parameters are not allowed"
        arity = _typescript_arity(solution.starter_code, entrypoint.function)
        assert arity == len(entrypoint.params), (
            f"{directory}: starter takes {arity} parameters, entrypoint declares "
            f"{len(entrypoint.params)}"
        )
```

- [ ] **Step 2: Rewrite the arity probe**

`test_content_validation.py:134-160`. `_ARITY_SCRIPT` resolves a class and reads `C.prototype[fn].length`; it must resolve the function itself.

```python
_ARITY_SCRIPT = (
    "const m=require('node:module'),vm=require('node:vm');"
    "const [src,fn]=JSON.parse(process.argv[1]);"
    "const js=m.stripTypeScriptTypes(src,{mode:'strip'});"
    "const F=new vm.Script(js+'\\n'+fn+';',{filename:'starter.ts'})"
    ".runInContext(vm.createContext({}));"
    "process.stdout.write(String(F.length));"
)


def _typescript_arity(source: str, function: str) -> int:
    """Arity of the starter's entrypoint, via the same stripping the sandbox uses.

    `Function.length` stops at the first default or rest parameter, which is
    why authored starters may use neither.
    """
    completed = subprocess.run(
        [
            NODE or "node",
            "--disable-warning=ExperimentalWarning",
            "-e",
            _ARITY_SCRIPT,
            json.dumps([source, function]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(completed.stdout)
```

- [ ] **Step 3: Run content validation in the pinned runtimes**

Run: `make validate-content`
Expected: PASS — every reference solution executes against both bundles under Python 3.13 and Node 24, and both starters match their declared entrypoints.

- [ ] **Step 4: Commit**

```bash
git add services/api/tests/test_content_validation.py
git commit -m "test(content): validate a function starter against its entrypoint"
```

---

### Task 4: Cover the new failure and binding behaviour

**Files:**
- Test: `sandbox/local-runner/tests/test_executor.py`
- Test: `sandbox/local-runner/tests/test_typescript_harness.py`

**Interfaces:**
- Consumes: the harnesses from Task 1, and the `make_request` / `make_ts_request` factories whose defaults Task 1 updated.

- [ ] **Step 1: Write the three failing tests**

Add to `sandbox/local-runner/tests/test_executor.py`, beside the existing missing-entrypoint test:

```python
NON_CALLABLE = """
two_sum = 5
"""

RENAMED_PARAMETERS = """
def two_sum(a, b):
    return [0, 1]
"""


def test_a_non_callable_name_is_a_runtime_error(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    result = executor.execute(make_request(NON_CALLABLE))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "missing_entrypoint"


def test_parameters_bind_by_position_not_by_name(
    executor: LocalExecutor, make_request: MakeRequest
) -> None:
    """The solver owns their parameter names; only the order is load-bearing."""
    result = executor.execute(make_request(RENAMED_PARAMETERS))

    assert result.verdict is Verdict.ACCEPTED
```

Add to `sandbox/local-runner/tests/test_typescript_harness.py`:

```python
NON_CALLABLE = "const twoSum = 5;"


def test_a_non_callable_name_is_reported(
    ts_executor: LocalExecutor, make_ts_request: MakeRequest
) -> None:
    result = ts_executor.execute(make_ts_request(NON_CALLABLE))

    assert result.verdict is Verdict.RUNTIME_ERROR
    assert result.error_code == "missing_entrypoint"
```

- [ ] **Step 2: Run them**

Run: `uv run pytest sandbox/local-runner/tests/test_executor.py -k "non_callable or by_position" sandbox/local-runner/tests/test_typescript_harness.py -k non_callable -v`
Expected: PASS. These describe behaviour Task 1 already implemented — the positional test is the one that would have failed before Task 1, and the non-callable tests cover a guard that Task 1 rewrote. If any fails, the defect is in Task 1's harness code, not in the test.

- [ ] **Step 3: Run the whole backend suite**

Run: `uv run pytest -q`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add sandbox/local-runner/tests
git commit -m "test(sandbox): cover positional binding and non-callable entrypoints"
```

---

### Task 5: Documentation and end-to-end verification

**Files:**
- Modify: `docs/execution-flow.md:59`

- [ ] **Step 1: Update the execution-flow table**

`docs/execution-flow.md:59` reads:

```markdown
| `entrypoint` | `ProblemVersionSolution.entrypoint` — class, method, ordered params |
```

It becomes:

```markdown
| `entrypoint` | `ProblemVersionSolution.entrypoint` — function name and ordered params |
```

- [ ] **Step 2: Check for stragglers**

Run: `grep -rn "class Solution" --include="*.py" --include="*.ts" --include="*.tsx" --include="*.yaml" --include="*.md" . | grep -v node_modules | grep -v alembic | grep -v test_migrations | grep -v docs/adr | grep -v docs/superpowers`
Expected: no output. Any hit outside the excluded historical records is something this plan missed — fix it before committing.

- [ ] **Step 3: Run the full validation suite**

Run: `make check`
Expected: PASS — lint, typecheck, backend tests and frontend tests.

- [ ] **Step 4: Seed and verify end to end**

Run: `make seed`
Expected: succeeds and creates two-sum v3. If it raises `SnapshotConflictError`, the `version:` bump in Task 3 Step 4 did not land.

Then start the app and, for each language in the editor: submit the starter and confirm it fails; submit the reference and confirm it is accepted.

- [ ] **Step 5: Commit**

```bash
git add docs/execution-flow.md
git commit -m "docs: entrypoint is a function name and ordered params"
```
