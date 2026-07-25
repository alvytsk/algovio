# services/sandbox-controller — placeholder

Not implemented in milestone 1.

When execution moves to Firecracker microVMs, something has to own the fleet: warm pools of
booted VMs, placement across hosts, capacity and concurrency limits, per-user quotas, and
reclaiming VMs whose execution died.

Today none of that exists because there is no fleet — one long-lived `sandbox-local` container
executes one submission at a time on the developer's machine, and the dispatcher talks to it
through a file spool ([ADR-0006](../../docs/adr/0006-sandbox-job-spool-ipc.md)).

The dispatcher already programs against `algovio_contracts.SandboxBackend`, so a controller can
be introduced behind that Protocol without touching the API or the worker. See
[ADR-0005](../../docs/adr/0005-local-sandbox-and-firecracker-roadmap.md).
