# apps/admin — placeholder

Not implemented in milestone 1.

The admin application will be where problems are authored and published: editing `problem.yaml`
and the statement, adding test cases, running a reference solution against them, and promoting a
new `ProblemVersion`.

Today that job is done by editing files under `content/problems/` and running `make seed`, which
is fine for one author and one problem.

**Prerequisite:** authentication and roles, which do not exist yet — see the roadmap in the root
[README](../../README.md).
