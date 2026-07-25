# Local sandbox runner

> ⚠️ **DEVELOPMENT ONLY.** This runner is not a production security boundary.
> It shares a kernel with the host, and user code runs as the same unprivileged
> user as the runner process. It is good enough to keep a developer's machine
> usable while iterating; it is not good enough to execute code submitted by
> the public internet. See [`docs/security-boundaries.md`](../../docs/security-boundaries.md)
> and [ADR-0005](../../docs/adr/0005-local-sandbox-and-firecracker-roadmap.md).

## What it does

Claims execution jobs from a shared spool directory, runs the requested test
harness in a throwaway workspace under resource limits, and writes a structured
result back to the spool.

```text
dispatcher ──write job──▶ /spool/jobs ──claim──▶ runner ──▶ child process
                                                    │        (harness + user code)
     ◀──read result─────── /spool/results ◀─────────┘
```

## Why a file spool and not HTTP

Because it lets the container run with **`network_mode: none`**. A runner with
an HTTP server needs a network interface, and then "the sandbox cannot reach
the network" becomes a firewall rule rather than a fact. With no network stack
at all, an attempted `socket.create_connection` simply cannot succeed.
Full reasoning in [ADR-0006](../../docs/adr/0006-sandbox-job-spool-ipc.md).

## Layers of restriction

| Layer      | Mechanism                                                            |
| ---------- | -------------------------------------------------------------------- |
| Container  | `network_mode: none`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, dedicated unprivileged user, `pids_limit`, memory and CPU limits, tmpfs `/workspace` |
| Process    | `RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`, `RLIMIT_CORE=0`, new session (so the whole process group can be killed) |
| Executor   | Wall-clock timeout, minimal environment (nothing inherited), workspace removed after every run |
| Harness    | Bounded stdout/stderr buffers, every exception caught, structured JSON result |

The runner is given no database, no Redis, no object storage and no
credentials. The dispatcher resolves the test bundle and inlines it into the
job, so there is nothing for the runner to authenticate to.

## Known limitations

- Executions are **not isolated from each other**. One job runs at a time, but
  user code can read the shared `/spool` directory.
- A kernel exploit escapes to the host. Only a VM boundary fixes that.
- `RLIMIT_NPROC` is counted per uid, so it is only meaningful because the
  container has a dedicated user.

## Running the tests

```bash
uv run pytest sandbox/local-runner/tests
```

Tests that depend on the *container's* isolation (no network, read-only root)
are skipped on a developer's host — asserting them there would pass for the
wrong reason. Run them inside the container:

```bash
docker compose run --rm -e ALGOVIO_SANDBOX_CONTAINER=1 sandbox-local \
  python -m pytest /app/sandbox/local-runner/tests
```
