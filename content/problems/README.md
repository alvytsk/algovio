# Problem content

One directory per problem, named exactly like its slug. The schema and loader
live in [`packages/problem-schema`](../../packages/problem-schema/README.md).

```text
content/problems/<slug>/
  problem.yaml         # manifest (validated by ProblemManifest)
  statement.md         # markdown statement
  starter.py           # what the editor opens with
  reference.py         # known-correct solution
  tests.public.json    # visible cases — returned to the client
  tests.hidden.json    # hidden cases — uploaded to Garage, never served
```

## Adding a problem

1. Create the directory and the six files above.
2. Run `make seed`. The seed command is idempotent: it validates the content,
   uploads both bundles to object storage, and upserts the problem and its
   version in PostgreSQL.

`make seed` fails loudly on malformed content rather than importing half of it.

## Rules

- **Hidden tests never leave the server.** They are stored in Garage, read only
  by the dispatcher, and the per-case results of a `submit` execution carry no
  inputs or expected values.
- **Bump `version` in `problem.yaml`** when you change tests or limits. Bundles
  are stored under `problems/<slug>/v<version>/`, so an in-flight execution
  never sees its bundle change underneath it.
- **Test cases are data.** A case is `{id, args, expected}`; `args` are keyword
  arguments for the entrypoint method. Checkers are referenced by identifier
  (`checker:` in the manifest) and implemented in the harness — content never
  ships executable checker code.
