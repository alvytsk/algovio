# algovio-problem-schema

Defines and validates Algovio problem content.

A problem is a directory of plain files under version control:

```text
content/problems/two-sum/
  problem.yaml         # manifest — validated by ProblemManifest
  statement.md         # markdown statement
  tests.public.json    # visible test cases
  tests.hidden.json    # hidden test cases — never served over the REST API
  starter.py           # code the editor opens with, per language
  reference.py         # known-correct solution, per language
  starter.ts
  reference.ts
```

The statement and both test files are shared by every language. `problem.yaml`
carries a `solutions:` map keyed by language, each entry naming its runtime,
harness, entrypoint, signature, starter, reference and an optional limits
override merged over the problem's baseline.

Both test files are plain JSON arrays of cases. The checker comes from
`problem.yaml`, so it cannot drift between the public and hidden sets:

```json
[{ "id": "public-1", "args": { "nums": [2, 7, 11, 15], "target": 9 }, "expected": [0, 1] }]
```

## Why the manifest is declarative

`problem.yaml` cannot specify a command, an executable, a container image or an
environment variable. It names a pinned runtime (`python-3.13-v1`), a harness
version and a checker by identifier. Content is data; adding a problem can never
become a way to run something new inside the sandbox.

## Usage

```python
from pathlib import Path
from algovio_problem_schema import load_problem

problem = load_problem(Path("content/problems/two-sum"))
print(problem.manifest.title, problem.bundle_ref(ExecutionMode.SUBMIT))
```

`load_problem` raises `ProblemContentError` with a file-scoped message for any
missing file, malformed YAML/JSON, duplicate case id or schema violation.
