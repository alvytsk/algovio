# sandbox/runtime-images — placeholder

Not implemented in milestone 1.

A runtime image is the filesystem a submission executes against, identified by the `runtime_id`
on the problem version — today `python-3.13-v1`, **never** `latest`. The id is part of the
execution manifest so that re-running an old submission reproduces its original environment.

What belongs here eventually:

- reproducible rootfs builds per runtime id, containing an interpreter and nothing else useful to
  an attacker
- content addressing and signatures, so a runtime id maps to exactly one verified image
- a manifest of what each image contains, for auditing
- images mounted **read-only** into the microVM

Today the "runtime" is the Python interpreter inside the `sandbox-local` container image, and the
runtime id is carried through the manifest and recorded, but not yet resolved to a distinct
image.

See [ADR-0005](../../docs/adr/0005-local-sandbox-and-firecracker-roadmap.md).
