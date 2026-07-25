# ADR-0006: A file spool as the dispatcher ↔ sandbox channel

- **Status:** Accepted
- **Date:** 2026-07-25

## Context

The dispatcher must hand a job to the sandbox and get a result back. The obvious choice is HTTP:
the runner exposes `POST /execute`, the dispatcher calls it.

But the strongest single control this sandbox has is `network_mode: none`. With no network
interface, an attempted `socket.create_connection` cannot succeed — not because a firewall rule
says no, but because there is nothing to connect through. An HTTP channel would require giving
the sandbox a network interface and then relying on network policy to constrain it.

That trade — the strongest available isolation control against a more familiar transport — is
what this decision is about.

## Decision

Keep the sandbox on no network. Exchange jobs through files on a Docker volume mounted by both
containers.

```
/spool/
  jobs/      <execution_id>-<attempt>.json   written by the dispatcher
  claimed/   <execution_id>-<attempt>.json   claimed by the runner
  results/   <execution_id>-<attempt>.json   written by the runner
```

The contract is `algovio_contracts.ExecutionRequest` → `ExecutionResult`, versioned as
`execution-contract/v1` and carried in every job as `contractVersion`. A runner or worker that
sees a version it does not understand refuses the job instead of guessing.

Mechanics:

- **Atomic writes.** Serialise to `<name>.tmp` in the same directory, then `os.replace`. A reader
  never sees a partial file.
- **Atomic claiming.** The runner claims a job with `os.rename` from `jobs/` to `claimed/`. Rename
  within a filesystem is atomic, so exactly one claimant wins even with several runners.
- **Redelivery guard.** A job whose key already has a result file is skipped.
- **Inlined bundle.** The job carries the test cases, so the sandbox needs no S3 credentials and
  no network to fetch them.
- **Sweeping.** Files older than a threshold are removed, so a crashed runner does not leak the
  spool.

Both containers run as uid 10001 so the shared volume is writable by each. Docker seeds a new
named volume with the ownership of the first image directory mounted onto it, which is why
`/spool` exists in both images.

## Consequences

**Good**

- `network_mode: none` is possible, which is the whole point. Network isolation stops being a
  policy and becomes a physical property.
- No credentials, no service discovery, no retry/backoff logic, no HTTP server inside the sandbox
  — less code in the most sensitive component.
- Trivially inspectable: `ls /spool/jobs` shows the queue, and a job file is a readable JSON
  document.

**Bad**

- Polling, so there is a small latency floor (10–50 ms). Irrelevant next to interpreter start-up.
- The volume is a shared surface: user code runs as the same uid as the runner and can read
  `/spool`, including other submissions' jobs. This is recorded as a known limitation in
  `docs/security-boundaries.md` and is one of the things per-submission microVMs fix.
- Backpressure is implicit — the jobs directory just grows. Acceptable while Celery is the real
  queue and the spool is the last hop.
- It only works when both containers are on one host. That constraint disappears with
  `FirecrackerSandboxBackend`, which will use vsock.

## Alternatives considered

**HTTP on an internal network.** Familiar and debuggable, but it requires giving the sandbox a
network interface. Rejected for that reason alone.

**A Unix domain socket on a shared volume.** Keeps `network_mode: none` and removes the polling
latency, but needs a server loop, a framing protocol and connection handling inside the sandbox —
more code in the component where less code is the goal. Worth revisiting if latency ever matters,
which it does not while Python takes ~80 ms to boot.

**Redis as the last hop.** Would give the sandbox a credential and a network path to shared
infrastructure. Exactly what this design is trying to avoid.
