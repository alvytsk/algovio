# @algovio/contracts / algovio-contracts

Shared data shapes that cross a process boundary in Algovio.

Two parallel implementations of the same contracts:

| Language   | Location                            | Used by                            |
| ---------- | ----------------------------------- | ---------------------------------- |
| Python     | `algovio_contracts/` (Pydantic 2)   | `services/api`, `services/dispatcher`, `sandbox/local-runner` |
| TypeScript | `src/` (Zod 4)                      | `apps/web`                         |

## Versioning

Two independent contracts live here:

- **REST API** — versioned by URL prefix (`/api/v1`) and described by the
  generated OpenAPI document. The frontend treats OpenAPI as the source of
  truth; the Zod schemas exist to *validate* responses at the boundary, not to
  replace the spec.
- **Execution contract** — `execution-contract/v1`, the dispatcher ↔ sandbox
  job and result format. It is versioned separately because sandbox runners are
  deployed independently of the API and must be able to reject a job format they
  were not built for. The constant lives in
  `algovio_contracts/version.py` and `src/execution.ts`.

## Why no code generation

Generating Python and TypeScript from one schema is worth doing once contracts
change often and by several people. Today they change rarely and the duplication
is about 200 lines. A generation pipeline would cost more than it saves, so the
two sides are kept in sync manually and checked by tests.

## Rules

1. The wire format is **camelCase**. Python models use `ContractModel`, which
   applies a camelCase alias generator; serialise with `by_alias=True`.
2. Nothing in `problems.py` or `submissions.py` may carry hidden test data —
   those models are serialised straight into HTTP responses.
3. The execution manifest is declarative. It never carries a shell command, an
   executable path, an image reference or environment variables.
