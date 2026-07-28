# ADR-0007: Multi-language execution through a runtime capability registry

- **Status:** Accepted
- **Date:** 2026-07-28

## Context

Algovio ran one language. Adding TypeScript surfaced three assumptions that only held while
Python was the only runtime.

The first is that a test bundle describes how to run code. `TestBundle` carried `entrypoint` and
the version carried `harness_version`, so a problem had exactly one way to be executed. A second
language would need a second bundle for the same cases.

The second is that a memory limit is a memory limit. The executor applied `RLIMIT_AS` to every
child. That is correct for CPython and actively wrong for V8, which reserves a large virtual
address space before it does anything else.

The third is that the language can be inferred. `_supported_languages` parsed the runtime id
string (`"python-3.13-v1".split("-")[0]`), which happens to work and would keep happening to
work right up until a runtime id whose prefix is not a language.

### Evidence: `RLIMIT_AS` and V8

Measured on Node 24, harness-shaped module, one child process per run:

| `RLIMIT_AS` | Outcome |
| --- | --- |
| 128 MiB | **Hangs indefinitely.** No output, no exit; killed by the wall clock. |
| 512 MiB | Aborts with `SegmentedTable::InitializeTable` on stderr, `SIGABRT`. |
| unset | Starts normally; ~40 MiB RSS bare, ~57 MiB with the harness loaded. |

`--max-old-space-size` does not rescue the 128 MiB case: the reservation that fails precedes heap
sizing, so V8 never gets far enough for the old-space bound to matter.

The hang is the dangerous outcome, not the abort. A hang reaches the user as
`TIME_LIMIT_EXCEEDED` for code that never ran — a verdict that is not merely wrong but
actively misleading, because it points the user at their algorithm.

## Decision

**Execution capability is a property of the `(runtime, harness)` pair, recorded in a registry.**

`local_runner.runtimes` maps `(runtime_id, harness_version)` to a `HarnessSpec`: the harness
file, the language it serves, its memory policy, and how to build its argv. A manifest whose
language does not match the spec's is refused rather than executed.

Keyed on both, not on harness alone: a harness revision that is safe under `python-3.13-v1` must
not silently begin serving a future `python-3.14-v1` whose behaviour has not been checked. The
language is validated too, so a manifest claiming `typescript` against the Python harness is a
rejection rather than a confusing runtime error.

**POSIX limits that a runtime cannot satisfy are capabilities too.**

Two of them turned out to be runtime-specific rather than universal:

| Limit | Python | Node |
| --- | --- | --- |
| `RLIMIT_AS` | applied at `memory_bytes` | **never applied** — see below |
| `RLIMIT_NPROC` | the authored `processes` | raised to a floor of 64 tasks |

`RLIMIT_NPROC` counts *tasks* per uid, and threads are tasks. V8's platform
pool and libuv's thread pool are created before user code runs, so `two-sum`'s
authored `processes: 16` aborts Node at start-up with a failed
`uv_thread_create`. Measured in the sandbox image: a bare `node -e` aborts at
16 and starts from 32. `--v8-pool-size=0` does not help — at 32 it makes Node
hang instead.

The authored value is a fork-bomb ceiling, not a budget for the runtime's own
threads, so the floor is raised in the runtime layer rather than pushed onto
content authors. It is only ever raised, never lowered.

**Memory enforcement is the other.**

```
python-3.13-v1 / python-function-v1   → MemoryPolicy.RLIMIT_AS
node-24-v1     / typescript-function-v1 → MemoryPolicy.V8_OLD_SPACE
```

`RLIMIT_AS` is never applied to a Node process. Its ceiling comes from
`--max-old-space-size=(memory_bytes − 64 MiB)`, the 64 MiB being measured headroom for Node
itself before user data.

This makes the Node limit **approximate**: old space is not RSS, so a solution can exceed
`memory_bytes` in total footprint without V8 noticing. The container cgroup (`mem_limit`) is the
hard backstop, and an exact per-execution boundary is deferred to the Firecracker work in
ADR-0005, where a microVM's memory size is the limit by construction. Content validation refuses
a Node runtime below 192 MiB, so the hang case cannot be authored in the first place.

**The entrypoint moves from the bundle to the manifest.**

`TestBundle` is now a checker and a list of cases — nothing about *how* code runs. `entrypoint`
and `harness_version` live on `ExecutionManifest`. One bundle therefore serves every language of
a problem version, and adding a language adds no test data.

This is a breaking change to the dispatcher ↔ sandbox contract, so it bumps to
`execution-contract/v2`, and `problem.yaml` to `schema_version: 2`. Both are declared as
`Literal`, not defaulted: a runner that receives a version it does not understand must refuse it,
and a default would let it silently accept. The version is checked *before* the model validates,
because a `Literal` mismatch would otherwise surface as an unreadable field error rather than
"this runner does not speak v1".

**The TypeScript harness evaluates user code in a fresh `vm` context.**

`node:module`'s `stripTypeScriptTypes` removes types, and `vm.Script(...).runInContext` evaluates
the result in a context with its own intrinsics, a frozen bounded `console`, no `process`, no
`require`, no timers, and code generation (`eval`, `new Function`) disabled.

**This is not a security boundary.** A `vm` context is not a sandbox: escapes are known and Node
documents it as such. It exists so user code cannot corrupt the harness — replacing
`Array.prototype.map` must not change what the checker computes. The security boundary is the
container today and a Firecracker microVM in production, exactly as ADR-0005 says.

**One sandbox container, both runtimes.**

ADR-0006's spool protocol is unchanged: same directories, same atomic claim, same inlined bundle.
The alternative — a container per runtime, with a lane per language in the spool — was rejected
because it doubles the operational surface (two images, two health checks, two sets of limits)
to solve a problem the local sandbox does not have. The runtime is chosen by the registry inside
one process instead. Node is installed as the `node` binary only: no npm, no corepack, no
`node_modules`, so the image keeps its "no application code, no credentials" property.

## Consequences

**Good**

- Adding a language is a registry entry, a harness and content — no executor changes, no new
  bundles, no new container.
- The Node hang is unreachable by construction: the policy is attached to the runtime, and
  content validation rejects a budget below the floor.
- A bundle is language-independent, so the same cases judge every language identically. A shared
  conformance fixture drives both harnesses through the real executor, so a checker that
  disagrees between them fails a test rather than a user.
- Every authored reference solution is executed in the pinned runtimes by
  `make validate-content`; previously they were loaded and never run.

**Bad**

- The Node memory limit is approximate. A solution can exceed its declared budget in RSS while
  staying inside old space, and only the cgroup will stop it.
- Two harnesses means two implementations of every checker, which is a duplication the
  conformance fixture contains but does not remove.
- `0002` drops columns, so v1 application code cannot run after the migration. The cutover is
  offline, and rollback is supported only before the first TypeScript submission.

**Rejected alternatives**

- **Keying the registry on harness alone.** Simpler, but a harness would silently serve any
  runtime, including one it has never been tested against.
- **Transpiling TypeScript to JavaScript ahead of execution.** Requires a build step and a
  toolchain in the sandbox image; type stripping is a Node builtin and needs neither.
- **`runInThisContext` instead of a fresh context.** Cheaper, but user code would share the
  harness's intrinsics, so a solution could change what its own checker computes.
- **A container per runtime.** Cleaner isolation between languages, at the cost of doubling the
  operational surface for a development-only sandbox.
