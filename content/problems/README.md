# Problem content

One directory per problem, named exactly like its slug. The schema and loader
live in [`packages/problem-schema`](../../packages/problem-schema/README.md).

```text
content/problems/<slug>/
  problem.yaml         # manifest (validated by ProblemManifest)
  statement.md         # markdown statement
  tests.public.json    # visible cases — returned to the client
  tests.hidden.json    # hidden cases — uploaded to Garage, never served
  starter.py           # what the editor opens with, per language
  reference.py         # known-correct solution, per language
  starter.ts
  reference.ts
```

The statement and both test files are shared by every language. Each language
adds a starter and a reference, named by its entry in `solutions:`:

```yaml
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
      memory_bytes: 268435456 # Node cannot start below 192MiB
```

## Adding a problem

1. Create the directory, the four shared files, and a starter/reference pair per
   language.
2. Run `make validate-content`. It executes every reference solution against
   both bundles in the pinned sandbox runtimes, and checks each starter against
   its declared entrypoint.
3. Run `make seed`. The seed command is idempotent: it validates the content,
   uploads both bundles to object storage, and upserts the problem, its version
   and one solution row per language in PostgreSQL.

`make seed` fails loudly on malformed content rather than importing half of it.

## Rules

- **Hidden tests never leave the server.** They are stored in Garage, read only
  by the dispatcher, and the per-case results of a `submit` execution carry no
  inputs or expected values.
- **Bump `version` in `problem.yaml`** when you change tests, limits, or
  anything under `solutions:` — including adding or removing a language. Bundles
  are stored under `problems/<slug>/v<version>/`, so an in-flight execution
  never sees its bundle change underneath it, and seeding refuses to mutate a
  published version in place.
- **Test cases are data.** A case is `{id, args, expected}`; `args` maps a
  parameter name to a value. The Python harness binds them by keyword, the
  TypeScript harness positionally using `entrypoint.params` — which is why the
  loader rejects params that do not match every case's argument keys exactly.
  Checkers are referenced by identifier (`checker:` in the manifest) and
  implemented in the harness — content never ships executable checker code.
- **Authored TypeScript uses erasable syntax only.** No enums, no namespaces, no
  constructor parameter properties: Node strips types rather than compiling
  them, and refuses anything it cannot erase. Starters may not use default or
  rest parameters either, because arity is what the starter check verifies.
