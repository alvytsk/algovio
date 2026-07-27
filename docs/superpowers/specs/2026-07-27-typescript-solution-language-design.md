# TypeScript as a second solution language

**Status:** approved design, ready for implementation planning
**Date:** 2026-07-27

## Summary

Algovio executes Python only. This design adds TypeScript as a second solution language and, in
doing so, generalises the content model from "a problem has a language" to "a problem has a set of
solutions, one per language".

The generalisation is the load-bearing part. Three planned pieces of work — TypeScript, Russian
localisation, and bulk content seeding — all collide on the same singular fields in
`problem.yaml` and `ProblemVersion`. Doing TypeScript first means the schema is generalised once,
before a large body of content is authored against the old shape.

## Scope

**In scope.** A `typescript` language executed by Node 24 via native type stripping; a
`typescript-function-v1` harness; per-language solution configuration in content, contract,
database and REST API; a language switcher in the editor; per-language resource-limit overrides;
content validation that actually executes reference solutions.

**Out of scope.** Russian localisation (a later sub-project that builds on this schema), bulk
content ingestion, user accounts, and Firecracker. This design touches no authentication and does
not change the sandbox IPC protocol.

**Non-goals.** Type *checking* at execution time. Node strips types without checking them, and
this design deliberately keeps it that way — type feedback is an editor concern (see D5).

## Decisions

### D1 — One language slot: `typescript`

A single `Language.TYPESCRIPT`, run by Node 24's native type stripping. No `tsc`, no bundler, no
build step in the sandbox.

Plain JavaScript is valid TypeScript, so a user who wants to write untyped JS does so in the same
editor with the same starter. This avoids a second `Language` member whose only effect would be to
double the per-problem authoring burden — a cost every future problem would pay forever.

**Consequence.** Type stripping does not typecheck — type errors are simply *ignored* at execution
time. Such code may run correctly, fail at runtime, or return a wrong answer; there is no verdict
that corresponds to "your types were wrong". See D5 for where type errors surface instead.

### D2 — TypeScript mirrors Python's `Solution` class, invoked positionally

The TypeScript entrypoint keeps the `Solution` class shape rather than adopting a bare exported
function. `EntrypointSpec` gains an ordered `params` tuple so an unordered `args` dict can be
turned into a positional call.

This keeps one `EntrypointSpec` shape serving both languages, so the manifest carries a single
entrypoint type rather than a discriminated union. Bundle language-independence itself comes from
moving entrypoint data *out of the bundle and into the manifest* (S1), not from the shape being
shared; a per-language discriminated entrypoint would still have worked, at the cost of a
discriminator every consumer must handle.

### D3 — Node lives in the existing sandbox container

Node 24 is installed alongside Python in the existing sandbox image. The spool protocol, the
Compose topology and ADR-0006 are untouched.

A second container with per-runtime spool lanes would prefigure the Firecracker end-state of one
runtime image per language, but it would buy isolation the local backend explicitly does not claim
to provide (all submissions already share one container and one uid — a documented limitation) at
the cost of changing the documented IPC protocol.

### D4 — Language support is optional per problem

A problem declares whichever languages it has authored; at least one is required.
`ProblemDetail.languages` starts telling the truth instead of defaulting to `["python"]`.

This makes migrating `two-sum` additive, and it means bulk content seeding can land Python-only
problems and backfill TypeScript later rather than blocking on a hand-written TypeScript reference
solution for every problem.

**Consequence.** A user can reach a problem with no TypeScript solution, so the editor needs a real
single-language state rather than a broken switcher.

### D5 — Type errors surface in the editor, not at submit time

Monaco's TypeScript worker provides live diagnostics as the user types. The sandbox strips types
and runs; `COMPILATION_ERROR` fires only for genuinely unparseable or non-erasable code.

Running `tsc --noEmit` in the sandbox would produce a truer `COMPILATION_ERROR` verdict but costs
~25 MB in the image and roughly a second of compiler start-up charged against every TypeScript
execution, to re-derive what the editor already showed. The worker is lazily fetched only when a
TypeScript model exists, so Python-only users never download it.

Monaco cannot exactly mirror runtime acceptance: Node performs no type checking at all, while
`strict` adds editor-only diagnostics that the runtime does not care about. The options that *do*
align are `erasableSyntaxOnly` (TypeScript 5.8, added specifically for Node-style stripping) and
`verbatimModuleSyntax`. See S4 for the full option set.

### D6 — Per-language configuration lives in a child table

`problem_version_solutions`, one row per `(problem_version_id, language)`.

Rejected: a JSON `solutions` column on `ProblemVersion` (leaves `runtime_id`/`harness_version` as
dead columns and makes language availability unqueryable without a JSONB operator); and making
`ProblemVersion` itself language-scoped (duplicates the language-agnostic bundle refs across
language rows and leaves `Problem.current_version_id`, a single FK, without one answer).

## Evidence

These measurements were taken on the host (Linux, Node v25.5.0, Python 3.13) and drive several
decisions below. They must be re-confirmed against the pinned `node:24` image during
implementation — see R1.

### Node is incompatible with the current memory-limit mechanism

The executor applies `RLIMIT_AS = limits.memory_bytes`. Against Node:

| `RLIMIT_AS` | Result |
| --- | --- |
| 128 MiB (`two-sum`'s current limit) | **Hangs indefinitely.** Node never starts and never exits |
| 512 MiB | `Fatal process out of memory: SegmentedTable::InitializeTable`, SIGTRAP |
| 2048 MiB | works |

`--max-old-space-size` does not rescue the 128 MiB case: the failure is in V8's virtual
address-space reservation, before heap sizing applies. `ExecutionLimits.memory_bytes` is bounded
`le=2 * 1024**3`, so even the maximum legal value sits at the edge where Node barely starts.

The hang is the dangerous failure mode: the wall-clock timeout would eventually fire and the user
would be told `TIME_LIMIT_EXCEEDED` for a solution that never executed a line.

`--max-old-space-size` does produce a clean, detectable OOM: SIGABRT, ~2.5 s, with
`<--- Last few GCs --->` and `JavaScript heap out of memory` on stderr.

### Baseline footprint and start-up

| Measurement | Python | Node |
| --- | --- | --- |
| Peak RSS, trivial program | 10 MiB | 40 MiB |
| Peak RSS, harness-shaped `.ts` with stripping | — | 57 MiB |
| Start-up, trivial | ~15 ms | ~18 ms |
| Start-up, running a stripped `.ts` file | — | ~54 ms |

Start-up is a non-issue: the existing `_STARTUP_ALLOWANCE_MS = 1500` absorbs ~35 ms of stripping
comfortably. Memory is not: `two-sum`'s 128 MiB budget leaves a Python solution ~118 MiB of
headroom and a TypeScript one ~71 MiB. Per-language limit overrides are required on day one, not
speculative.

### The evaluation mechanism

`module.stripTypeScriptTypes(source, { mode: 'strip' })` throws `SyntaxError` for unparseable
source *and* for non-erasable constructs (`TypeScript enum is not supported in strip-only mode`) —
both map cleanly onto `COMPILATION_ERROR`.

Stripping replaces types with spaces, preserving source positions. Combined with `vm` this yields
accurate stack locations:

```
vm.Script(js, {filename: 'solution.ts'})   ->  at Solution.twoSum (solution.ts:3:11)
new Function(js + '; return Solution;')    ->  at Solution.twoSum (eval at <anonymous> ([eval]:7:12), <anonymous>:5:11)
```

`vm` reports the user's real filename and their *original* line number. `new Function` does not.
This matters because the existing harness treats error quality as a design value — "A user should
see their own stack, not ours."

`stripTypeScriptTypes` emits an `ExperimentalWarning` on stderr, which must be suppressed or it
lands in every user's stderr preview.

---

## S1 — Execution contract and content model

### Contract changes

All breaking. `EXECUTION_CONTRACT_VERSION` becomes `execution-contract/v2` and
`TestBundle.bundle_version` becomes `2`. Both are declared as enforceable literals, not defaults,
so a runner genuinely refuses versions it does not understand:

```python
# packages/contracts/algovio_contracts/enums.py
class Language(StrEnum):
    PYTHON = "python"
    TYPESCRIPT = "typescript"

# packages/contracts/algovio_contracts/version.py
EXECUTION_CONTRACT_VERSION: Final = "execution-contract/v2"
HARNESS_TYPESCRIPT_FUNCTION_V1: Final = "typescript-function-v1"
RUNTIME_NODE_24_V1: Final = "node-24-v1"

# packages/contracts/algovio_contracts/execution.py
class EntrypointSpec(ContractModel):
    class_name: str = Field(alias="class", min_length=1)
    method: str = Field(min_length=1)
    params: tuple[str, ...] = ()
    """Ordered parameter names. Required by harnesses that invoke positionally;
    the Python harness invokes with keyword arguments and tolerates an empty
    tuple, which is what migrated v1 rows carry."""

class ExecutionLimitsOverride(ContractModel):
    """Partial limits merged over a problem version's baseline.

    Every field optional, carrying the same bounds as ExecutionLimits. The
    merged result is validated as a complete ExecutionLimits.
    """
    cpu_time_ms: int | None = Field(default=None, gt=0, le=60_000)
    wall_time_ms: int | None = Field(default=None, gt=0, le=120_000)
    memory_bytes: int | None = Field(default=None, gt=0, le=2 * 1024**3)
    output_bytes: int | None = Field(default=None, gt=0, le=8 * 1024**2)
    processes: int | None = Field(default=None, gt=0, le=256)

class TestBundle(ContractModel):
    bundle_version: Literal[2] = 2
    checker: CheckerId
    cases: tuple[TestCase, ...] = Field(min_length=1)
    # entrypoint and harness_version removed

class ExecutionManifest(ContractModel):
    contract_version: Literal["execution-contract/v2"] = EXECUTION_CONTRACT_VERSION
    ...
    entrypoint: EntrypointSpec   # moved here from TestBundle
```

`entrypoint` and `harness_version` leave the bundle. Both describe *how* code runs, not what data
it runs against; `harness_version` was already duplicated on the manifest. What remains in a bundle
— a checker and a list of cases — is genuinely language-independent, which is what allows one
bundle to serve every language of a problem version.

`TestCase.args`'s docstring must stop describing the values as keyword arguments; they are named
arguments, bound positionally or by keyword depending on the harness.

**TypeScript contract mirror.** Three files, not one:

- `packages/contracts/src/enums.ts` — `'typescript'` added to `languageSchema`;
- `packages/contracts/src/execution.ts:34` — `EXECUTION_CONTRACT_VERSION` is still
  `'execution-contract/v1'` and must move to `v2` in lockstep with the Python constant;
- `packages/contracts/src/problems.ts` — mirrors the response changes in S2.

**Executor payload.** The harness payload is built as `{sourceCode, testBundle, limits}` and gains
an `entrypoint` key taken from the manifest. Both harnesses read `payload["entrypoint"]` rather
than `bundle["entrypoint"]`.

### `problem.yaml` v2

`schema_version` becomes `Literal[2]` on `ProblemManifest` — enforced, not merely defaulted, so a
future schema version cannot be accidentally accepted by a loader that predates it. Per-language
configuration moves under `solutions:`; `checker`, `limits`, `examples` and `constraints` remain
top-level because they are language-agnostic.

```yaml
schema_version: 2
slug: two-sum
title: Two Sum
difficulty: easy
status: published
version: 2                      # bumped; see "Version bump" below

patterns: [hash-map-lookup, complement-search]
topics: [array, hash-table]

checker: two_sum_indices

limits:                         # baseline inherited by every solution
  cpu_time_ms: 1000
  wall_time_ms: 2000
  memory_bytes: 134217728
  output_bytes: 65536
  processes: 16

solutions:
  python:
    runtime: python-3.13-v1
    harness: python-function-v1
    entrypoint: { class: Solution, method: two_sum, params: [nums, target] }
    signature: "def two_sum(self, nums: list[int], target: int) -> list[int]"
    starter: starter.py
    reference: reference.py

  typescript:
    runtime: node-24-v1
    harness: typescript-function-v1
    entrypoint: { class: Solution, method: twoSum, params: [nums, target] }
    signature: "twoSum(nums: number[], target: number): number[]"
    starter: starter.ts
    reference: reference.ts
    limits:
      memory_bytes: 268435456   # Node's floor is 40 MiB RSS; the 128 MiB
                                # baseline is below NODE_MIN_MEMORY_BYTES

examples: [...]
constraints: [...]

files:                          # starter/reference moved into solutions
  statement: statement.md
  public_tests: tests.public.json
  hidden_tests: tests.hidden.json
```

**Version bump.** Bundle keys are `problems/<slug>/v<version>/tests.<kind>.json`. Re-seeding at
`version: 1` would overwrite a v1-shaped bundle in place with a v2-shaped one, and an execution in
flight would read a bundle whose shape its harness does not expect. Bumping writes to a new key —
the rule the seed CLI's docstring already states, applied to a schema change rather than a test
change.

The v1 objects are **not** orphaned by this: the retained v1 `ProblemVersion` row and any
historical submissions still identify them. Any future cleanup must be reference-aware.

### Loader validation

`load_problem` gains rules that turn silent breakage into authoring-time errors:

1. **At least one solution**, and every declared language is a member of `Language`.
2. **`params` names are unique and compare exactly against every test case's `args` keys**, in both
   bundles. `params` is the only thing binding an unordered dict to a positional call; getting it
   wrong produces a wrong answer rather than an error.
3. **Per-language `starter` and `reference` files exist.**
4. **Merged limits validate** as a complete `ExecutionLimits`, and satisfy any runtime minimum
   (see S3, `NODE_MIN_MEMORY_BYTES`).

`LoadedProblem` gains `solutions: Mapping[Language, LoadedSolution]`, each carrying its manifest
entry plus loaded starter and reference source. `bundle_for` / `bundle_ref` are unchanged: one
bundle pair per problem version, shared across languages.

Reference solutions are still not persisted. They are content fixtures, and S5 makes them
meaningful by executing them.

---

## S2 — Persistence, seeding, and the REST API

### New table

```python
class ProblemVersionSolution(Base):
    """Everything about executing one language for one problem version."""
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
    entrypoint: Mapped[dict[str, Any]] = mapped_column(JsonColumn)   # class, method, params
    signature: Mapped[str] = mapped_column(String(400))
    starter_code: Mapped[str] = mapped_column(Text)
    limits_override: Mapped[dict[str, Any] | None] = mapped_column(JsonColumn, nullable=True)
```

`ProblemVersion` loses `entrypoint`, `signature`, `starter_code`, `runtime_id` and
`harness_version`; it keeps `checker`, `limits`, both bundle refs and `public_test_count`.

The relationship is `lazy="selectin"` with `order_by=ProblemVersionSolution.language` — `selectin`
to avoid N+1 on list endpoints, explicit ordering so responses are deterministic.

### Migration `0002`

A data migration, not a reset: v1 rows must survive for historical submissions.

**Up.**
1. Create `problem_version_solutions`.
2. Insert one `python` row per existing `problem_versions` row, carrying the five columns across.
   Normalise `entrypoint` through Python to add `params: []` — a PostgreSQL-specific JSON
   expression would break the existing SQLite migration tests.
3. Drop the five columns from `problem_versions`.

**Down.**
1. **Abort if any `submissions` row has `language = 'typescript'`.** See the rollback policy below.
2. Re-add the five columns as nullable.
3. Backfill strictly from each version's `python` row.
4. **Abort with a clear error if any version has no Python row.** A TypeScript-only v2 version
   cannot be represented losslessly in the v1 schema; silently picking its first solution would be
   worse than refusing.
5. Set the columns non-null.
6. Drop the child table.

**Rollback policy: the downgrade is supported only before the first TypeScript submission.**

Reversing the schema is not by itself an application rollback. Once v2 has taken traffic, v1 code
cannot run against the downgraded database for two independent reasons:

- v1's `Language` enum knows only `python`, so it cannot deserialise a `submissions` row with
  `language = 'typescript'`;
- `Problem.current_version_id` still points at a v2 problem version whose bundle in object storage
  is v2-shaped, which the v1 harness cannot consume.

The step-1 abort makes the first condition an explicit, early failure instead of a deserialisation
error at runtime. The second is not fixable by a migration at all: a genuine rollback must also run
the **v1 seed artifact** to repoint each problem's `current_version_id` at its retained v1 version
and v1 bundle.

So there are exactly two supported paths, and the plan must pick one per deployment:

- **Rollback before any TypeScript submission** — run the downgrade, then the v1 seed artifact to
  repoint current versions. This is the expected path for a failed cutover.
- **Rollback after TypeScript traffic exists** — requires a compatibility release that understands
  both shapes. Not delivered by this design; if it is needed, it is its own piece of work.

Migrated rows carry `entrypoint.params = []`, which is harmless: the Python harness invokes with
keyword arguments. The loader requires `params` for all `schema_version: 2` content, so the empty
case only ever exists on migrated historical rows.

### Seeding

**The whole version is an immutable snapshot**, not just its solution rows. Everything below is
execution-affecting and therefore covered by the comparison:

- the baseline `limits` and `checker` on `ProblemVersion`;
- both bundle **contents** and their **refs**;
- `public_test_count`;
- the exact set of solution languages, and every field of every solution row.

**All comparisons complete before any object upload or database mutation.** A partially applied
change that then hits a conflict would leave a version snapshot that is neither the old one nor the
new one — the failure mode the immutability rule exists to prevent.

Seeding therefore:

- no-ops when the loaded snapshot is identical to the stored one;
- **refuses** any changed, added or removed solution for an existing `ProblemVersion`, directing the
  author to bump `version:`;
- allows `--force` only when `settings.environment == "local"`.

The same check covers bundle objects, comparing them as validated `TestBundle` values rather than
raw JSON bytes so that harmless serialisation differences do not read as conflicts:

```python
existing = await store.get_if_exists(ref)
if existing is not None and TestBundle.model_validate_json(existing) != new_bundle:
    raise ProblemContentError(
        f"{ref} already exists with different content. Bump `version:` in problem.yaml "
        f"instead of mutating a published version, or pass --force (local only)."
    )
```

This closes a real gap: today the CLI's docstring promises versioned immutability but nothing
enforces it, and the promise would otherwise cover bundles while leaving equally consequential
execution configuration mutable.

### REST API

```python
class ProblemSolution(ContractModel):
    language: Language
    signature: str
    starter_code: str

class ProblemSummary(ContractModel):
    ...
    languages: tuple[Language, ...]   # required — no default, in Pydantic and Zod alike

class ProblemDetail(ProblemSummary):
    ...
    solutions: tuple[ProblemSolution, ...] = Field(min_length=1)
    # flat `signature` and `starter_code` removed
```

`languages` and `solutions` are derived from the same loaded rows so the duplicated information
cannot drift.

`languages` carries **no default** in either Pydantic or Zod. A default would silently mask a
backend that forgot to populate it — the same class of bug as the old hardcoded `["python"]`. A
problem with no published version may explicitly serialise an empty tuple; that is a real state,
distinct from an omitted field.

`GET /api/v1/problems` gains an optional `?language=` parameter backed by an `EXISTS` filter in
`ProblemRepository` — exposing `languages` alone does not make the endpoint filterable, and the
`(language, problem_version_id)` index is what keeps it cheap once bulk content lands.

In `SubmissionService.create`, `_supported_languages(version)` stops parsing the runtime id string
and becomes a lookup of the solution row. The manifest is built from that row's `runtime_id`,
`harness_version`, `entrypoint` and merged limits. A request naming an undeclared language still
raises `UnprocessableError`.

---

## S3 — Sandbox execution

### Runtime registry with capability-based policies

Memory enforcement is attached to runtime capabilities, not to a language conditional, so future
runtimes do not each add a branch:

```python
class MemoryPolicy(StrEnum):
    RLIMIT_AS = "rlimit_as"        # POSIX address-space cap
    V8_OLD_SPACE = "v8_old_space"  # --max-old-space-size; RLIMIT_AS must NOT be set

@dataclass(frozen=True, slots=True)
class HarnessSpec:
    filename: str
    language: Language
    memory_policy: MemoryPolicy
    build_argv: Callable[[ExecutionLimits], list[str]]

_SPECS: dict[tuple[str, str], HarnessSpec] = {   # (runtime_id, harness_version)
    ("python-3.13-v1", "python-function-v1"): HarnessSpec(
        "python_function_v1.py", Language.PYTHON, MemoryPolicy.RLIMIT_AS, _python_argv),
    ("node-24-v1", "typescript-function-v1"): HarnessSpec(
        "typescript_function_v1.ts", Language.TYPESCRIPT, MemoryPolicy.V8_OLD_SPACE, _node_argv),
}
```

The registry is keyed by `(runtime_id, harness_version)` and the spec's `language` is validated
against the manifest, so all three manifest values must agree. Keying by harness alone would let
one harness revision silently serve a future `node-26-v1` and would not catch a mismatched
language.

An unknown key remains `SANDBOX_ERROR` / `unknown_harness`, as today.

`_rlimit_setter` continues to apply `RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_NPROC` and `RLIMIT_CORE`
to every runtime. Only `RLIMIT_AS` becomes conditional on the policy.

Node argv:

```
node --disable-warning=ExperimentalWarning --max-old-space-size=<mb> harness.ts payload.json
```

`--disable-warning` is required, not cosmetic — see Evidence.

**Old-space derivation.** `old_space_mb = memory_bytes // MiB - NODE_RSS_FLOOR_MB`, with
`NODE_RSS_FLOOR_MB = 64` (measured 40 MiB bare, 57 MiB for a harness-shaped module, rounded up).

`NODE_MIN_MEMORY_BYTES = 192 MiB` (`201326592`) — the smallest budget that leaves a usable
128 MiB of old space above the floor. Budgets below it are **rejected at content-validation time**,
not silently clamped; a clamp would quietly grant more than the problem declared. This is why
`two-sum`'s TypeScript solution must override the 128 MiB baseline rather than merely benefiting
from doing so.

This is documented as approximate: `--max-old-space-size` bounds V8's old space, not total RSS.
`memory_bytes` remains the intended total budget; the container cgroup is the hard development
backstop, and an exact boundary is a production/Firecracker responsibility per ADR-0005.

### Process outcome outranks `result.json`

The current executor trusts `result.json` whenever it exists, even after killing the child:

```python
harness_result = _read_result(workspace / "result.json")
if harness_result is not None:
    return _from_harness(request, harness_result, wall_time_ms)   # wins even when timed_out
```

A solution that writes a result and *then* hangs or exhausts memory receives the earlier verdict.
This is a pre-existing defect affecting Python today; Node makes it far likelier to bite, because
V8 can abort after a partial result. The order becomes:

| Condition | Outcome |
| --- | --- |
| timed out | `TIME_LIMIT_EXCEEDED` / `wall_timeout` |
| non-zero exit or signal | classify termination (below) |
| exit 0 and `result.json` present | harness result |
| exit 0 and no `result.json` | `SANDBOX_ERROR` |

**Termination classification**, with the SIGABRT rules scoped to the Node policy so Python's
mapping is untouched:

| Condition | Verdict | `error_code` |
| --- | --- | --- |
| SIGXCPU | `TIME_LIMIT_EXCEEDED` | `cpu_timeout` |
| SIGXFSZ | `OUTPUT_LIMIT_EXCEEDED` | `file_size_limit` |
| SIGKILL | `MEMORY_LIMIT_EXCEEDED` | `killed` |
| SIGABRT **and** V8 OOM diagnostic | `MEMORY_LIMIT_EXCEEDED` | `v8_oom` |
| SIGABRT **without** that diagnostic | `RUNTIME_ERROR` | `aborted` |
| otherwise | `SANDBOX_ERROR` | `exit_<rc>` |

The diagnostic match (`JavaScript heap out of memory`, `Fatal process out of memory`) runs against
a **separately capped tail of raw stderr**, not the user-facing preview: fatal diagnostics appear
at the end and must stay detectable after a solution has produced earlier output.

### The `typescript-function-v1` harness

A single self-contained `.ts` file importing nothing outside `node:` builtins — no `package.json`,
no `node_modules` — mirroring the Python harness's standalone contract.

```ts
const js = stripTypeScriptTypes(payload.sourceCode, { mode: 'strip' });  // SyntaxError -> COMPILATION_ERROR
const script = new vm.Script(js + '\nSolution;', { filename: 'solution.ts' });  // SyntaxError -> COMPILATION_ERROR
const Solution = script.runInContext(context);
const actual = await instance[method](...params.map((p) => args[p]));
```

**A fresh `vm.createContext` per execution**, not `runInThisContext`. Node documents that
`runInThisContext` shares the current global context and lets code alter it; a context provides
separate intrinsics and globals. This is defence against *harness corruption* — a solution
overwriting `Array.prototype.map` should not be able to corrupt the checker — and explicitly not a
security boundary, which ADR-0005 owns.

The context is deliberately minimal:

- context-local `Array`, `Object`, `Promise` and other intrinsics;
- a frozen, bounded `console`;
- no `process`, `require`, timers or Node modules;
- `codeGeneration: { strings: false, wasm: false }` — algorithm solutions need neither `eval` nor
  `new Function`;
- imports and exports disallowed by the `vm.Script` surface.

**Value normalisation.** Returned values are converted to plain harness-realm data using
harness-realm operations only (`Array.isArray`, `Object.keys`, index access) before any checker
runs. User-controlled methods such as `actual.map()` or `actual.sort()` are never called.

Also:

- **The result is awaited**, so an `async` method works instead of failing with
  `expected [0, 1], got Promise`.
- **Stack traces are cleaned** as `_format_exception` does — harness frames dropped,
  `solution.ts:<line>` preserved.
- **Output is bounded** by a `BoundedWriter` equivalent intercepting the context's `console`, so
  `output_limit_exceeded` semantics match Python's.

### Checker parity

Three checkers gain a second implementation, which is a drift risk. The mitigation is a shared
conformance fixture, `packages/contracts/checker-conformance.json` — a list of
`{checker, args, expected, actual, shouldPass}` — executed by **both** harness test suites through
the real harness entrypoint, not a separately importable copy of the checker code.

**Batching must respect the harness's short-circuit.** The harness returns on the first failing
case (`python_function_v1.py`: `if not passed: return finish(VERDICT_WRONG_ANSWER, cases)`), and
the TypeScript harness mirrors that behaviour. Batching every fixture row into one bundle would
therefore leave every `shouldPass: false` row after the first one entirely untested — the run would
stop before reaching them, and the assertion would still pass.

The rule is:

- **Positive cases** (`shouldPass: true`) are batched per `(checker, language)` into a single
  bundle. They do not short-circuit, so one spawn covers all of them and the expected result is
  `ACCEPTED` with `tests_passed == tests_total`.
- **Negative cases** (`shouldPass: false`) run **one per bundle**, each asserting
  `WRONG_ANSWER` and that the single reported case carries the expected failure. One spawn each.

The alternative — a dedicated non-short-circuiting conformance driver — would batch negatives too,
but at the cost of testing a code path that is not the one production uses. The extra spawns are
cheap (~60 ms each) and buy fidelity to the real entrypoint.

Two divergences are documented rather than papered over: Python's arbitrary-precision integers
versus JavaScript doubles beyond 2^53, and Python's `int`/`float` distinction which JavaScript
lacks. Both are content constraints — `two-sum`'s stated bounds sit well inside safe-integer range
— and the fixture is where the boundary is pinned.

### Image

`sandbox.Dockerfile` installs Node 24 from the official tarball with a checksum, extracting **only
the `node` binary** — no npm, no corepack. The harness has no dependencies, so the image keeps its
"no application code, no credentials" property.

The binary is large: ~123 MB extracted (the ~50 MB figure often quoted is the compressed tarball).
Dropping npm and corepack is what keeps this to one file rather than a full Node distribution.

**Architecture.** Node tarballs and their checksums are architecture-specific, so a single pinned
URL would hand an ARM developer either a build failure or the wrong binary. The Dockerfile selects
per-`TARGETARCH` artifacts and checksums for `amd64` and `arm64`, and fails explicitly on any other
value. (The narrower alternative — declaring the sandbox image amd64-only — is viable but would
break Apple Silicon and ARM Linux developers, so it is not chosen.)

Node is installed in the **`base`** stage so both `test` and `runtime` have it. Content validation
runs in the `test` target, which already copies the repository and installs pytest; the `runtime`
stage stays minimal.

---

## S4 — Frontend

**Language switcher.** Populated from `problemDetail.solutions`. Selecting a language swaps the
starter, the signature line above the editor and the Monaco model. It is **disabled while an
execution is active**, so one language's source is never displayed beside another language's
pending result.

**`use-execution.ts` and `lib/api.ts` change.** Language must reach the submission POST:
`start(mode, sourceCode, language)` sending `{ sourceCode, language }`. The SSE transport and the
`execution-state.ts` reducer are untouched — language never reaches them.

**Per-language Monaco models.** Each language gets its own model at a stable path
(`/problems/two-sum/solution.py`, `/problems/two-sum/solution.ts`), keyed by slug and language.
Mutating one model's `value` and language instead would leak undo history across languages — Ctrl-Z
after switching could restore Python source into the TypeScript editor.

**Monaco options.** `erasableSyntaxOnly` (TypeScript 5.8, added specifically for Node-style
stripping) is the option that actually aligns the editor with the runtime, rejecting the enums and
parameter properties that `strict`/`target`/`noEmit` happily accept but that
`stripTypeScriptTypes` refuses. Plus `verbatimModuleSyntax`.

**This is a requirement, not a nice-to-have.** D5 makes the editor the *only* place a user learns
that a construct is non-erasable — without it they discover it as a `COMPILATION_ERROR` at submit
time, which is exactly the feedback loop D5 exists to avoid. Monaco must therefore bundle
TypeScript 5.8+; if the pinned version predates it, **upgrade Monaco** rather than documenting the
gap.

With `lib: ["ES2023"]` alone Monaco does not know `console`, so a small custom declaration for the
bounded console is added rather than pulling in the full DOM library, which would advertise APIs
the vm context does not provide.

**Draft storage.** `editor-store.ts` keys drafts by `slug`, which would hand a user their Python
draft when they switch to TypeScript. The key becomes `${slug}:${language}`, with zustand `persist`
`version: 2` and a `migrate` that re-keys existing entries as `${slug}:python` — existing drafts are
Python by construction. The migration treats the persisted value as untrusted input and preserves
only string drafts.

**Single-language state.** A problem declaring only Python renders a single-option switcher, not a
broken editor.

**Labels.** Submission history rows and the standalone submission detail page both label the source
language.

---

## S5 — Testing

**Executor.** The `test_executor.py` pattern extends to the Node harness: accepted, wrong answer,
compilation error (both unparseable source and non-erasable `enum`), runtime error with a clean
`solution.ts:<line>` frame, TLE, OLE, `v8_oom` → `MEMORY_LIMIT_EXCEEDED`, and an `async` solution.

Because the minimal vm context has no `process`, user code cannot call `process.abort()`, so the
SIGABRT path cannot be integration-tested from a solution. The termination classifier is
**unit-tested** with a synthetic SIGABRT and stderr; real V8 OOM remains an integration test.

A regression test for the process-outcome ordering fix is written against **Python**, since that is
where the defect exists today.

**Conformance.** The shared fixture through both real harnesses.

**Content validation** (`make validate-content`, in the Docker test target, so the pinned Python
3.13 and Node 24 are what execute — not whatever the host happens to have):

- every problem × language reference solution executed through its declared runtime and harness
  against **both** bundles, asserting `ACCEPTED` and `tests_passed == tests_total`;
- a structural check of the starter against `entrypoint.params`, which differs by language because
  the invocation differs:

  **Python — exact names, via `ast`.** The Python harness invokes with keyword arguments, so the
  method's parameter names must equal `params` exactly (ignoring `self`). Anything less would let a
  renamed parameter fail at execution instead of at authoring time.

  **TypeScript — arity only, via `Function.length` on the stripped class.** Invocation is
  positional, so starter parameter *names* are free and need not match the test argument keys; only
  the count is load-bearing. To keep `Function.length` trustworthy, **authored TypeScript starters
  may not use default or rest parameters** — both distort it — and content validation rejects them.

  This deliberately avoids pulling a TypeScript parser or a hand-rolled lexer into content
  validation to recover names that positional invocation never consults.

Neither check validates the human-readable `signature` string against the starter; that remains
unverified and is not claimed.

**Migration.** `0002` up and down against SQLite following `test_migrations.py`, including the
"abort when a version has no Python row" path, **plus one up/down run against PostgreSQL 17**. This
migration moves real data and uses JSONB, constraints and column removal; the production dialect
deserves direct coverage.

**Manifest handling.** `payload["contractVersion"]` is preflighted **before** full
`ExecutionManifest` validation, so a v1 payload produces the documented contract-mismatch error
rather than an opaque validation failure. Malformed manifests fail their execution cleanly whenever
an execution id can be recovered.

**API.** `?language=` filtering, per-language detail, and `422` for an undeclared language.

**Frontend.** Persisted-store migration; independent drafts and undo models per language; switching
starter/signature/language; `language` present in POST bodies; the single-language state; and
history/detail labels.

---

## Rollout

Dropping columns makes running v1 application code after the migration unsafe, so this is a
coordinated **offline cutover**, not a rolling deploy:

1. Stop accepting submissions.
2. Drain unpublished outbox events, broker jobs, spool files and all non-terminal executions.
3. Stop the v1 application services.
4. Build the v2 artifact.
5. Apply `0002` and seed `version: 2` **using that artifact**, while the API remains unavailable.
6. Start the v2 services.

Draining is required independently of the column drop: a v1 manifest has no `entrypoint`, and the
v2 model rejects it at validation.

**Rollback** is the reverse of steps 4–6, and is supported only before the first TypeScript
submission — it requires running the downgrade *and* the v1 seed artifact to repoint problems at
their retained v1 versions and bundles. See "Rollback policy" in S2 for why a later rollback needs
a compatibility release instead. The cutover window is therefore also the window in which backing
out is cheap.

## Documentation

- **New ADR-0007**, multi-language execution: the `(runtime, harness)` registry, capability-based
  memory policies, and the bundle/manifest split.
- **`docs/security-boundaries.md`** and the sandbox README: `RLIMIT_AS` is no longer universal, and
  the threat description is no longer Python-only.
- **`docs/execution-flow.md`**: the manifest now carries the entrypoint; the bundle is
  language-independent.
- **README**: the "One language" limitation is removed; "One problem" is unchanged.
- **`content/problems/README.md`** (the directory tree at line 6) and
  **`packages/problem-schema/README.md`** (line 5): both document the v1 single-language layout
  with `starter.py` / `reference.py` at the top level, which `solutions:` replaces.
- **`packages/contracts/README.md`** (the Versioning section, line 12): records the execution
  contract moving to v2 and the bundle to v2.
- **ADR-0006 is untouched** — the payoff from keeping one container and one spool.

## Risks and open items

**R1 — Node 24 not yet verified.** All Node measurements were taken on the host's Node v25.5.0;
Docker was unavailable in this environment. `stripTypeScriptTypes` landed in Node 22.13, so 24 has
it, but it is an experimental API whose *output may vary across Node versions*. Confirm on the
pinned image before implementing the harness, and keep the exact build and checksum pinned.

**R2 — `erasableSyntaxOnly` availability.** Requires TypeScript 5.8+ in Monaco's bundle. Verify
early: if the pinned Monaco predates it, the resolution is a Monaco upgrade, which is a scoped task
rather than an accepted degradation (see S4). This is a prerequisite, not a fallback.

**R3 — Approximate Node memory enforcement.** V8 old-space is not RSS. Accepted for the local
sandbox with the cgroup as backstop; an exact boundary is a Firecracker deliverable.

**R4 — Checker drift.** Mitigated by the conformance fixture, not eliminated. Every new checker
must add fixture rows in the same change.

**R5 — `two_sum_indices` is a problem-specific checker.** Each such checker now costs two
implementations. Not addressed here, but it will matter for bulk content seeding and may warrant a
more general checker vocabulary before that work.
