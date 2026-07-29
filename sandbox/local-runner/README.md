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
| Process    | `RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`, `RLIMIT_CORE=0`, new session (so the whole process group can be killed), plus the runtime's memory policy below |
| Executor   | Wall-clock timeout, minimal environment (nothing inherited), workspace removed after every run |
| Harness    | Bounded stdout/stderr buffers, every exception caught, structured JSON result |

## Runtimes

`local_runner/runtimes.py` maps `(runtime_id, harness_version)` to a harness
file, the language it serves, its memory policy and its argv. A manifest whose
language does not match the entry is refused rather than executed.

| Runtime | Harness | Memory policy | `RLIMIT_NPROC` |
| --- | --- | --- | --- |
| `python-3.13-v1` | `python-function-v1` | `RLIMIT_AS` at `memory_bytes` | the authored `processes` |
| `node-24-v1` | `typescript-function-v1` | `--max-old-space-size` at `memory_bytes − 64MiB` | raised to 64 tasks |

`RLIMIT_NPROC` counts tasks per uid and threads are tasks, so Node's floor
covers the V8 and libuv pools it creates before user code runs. The authored
value is a fork-bomb ceiling, and it is only ever raised.

**`RLIMIT_AS` is never applied to a Node process.** V8 reserves a large virtual
address space at start-up; under `RLIMIT_AS` Node hangs indefinitely at small
budgets and aborts at moderate ones, so the user would see
`TIME_LIMIT_EXCEEDED` for code that never ran. The Node ceiling is therefore
approximate — old space is not RSS — with the container cgroup as the hard
backstop. See [ADR-0007](../../docs/adr/0007-multi-language-execution.md).

The runner is given no database, no Redis, no object storage and no
credentials. The dispatcher resolves the test bundle and inlines it into the
job, so there is nothing for the runner to authenticate to.

## Known limitations

- Executions are **not isolated from each other**. One job runs at a time, but
  user code can read the shared `/spool` directory.
- A kernel exploit escapes to the host. Only a VM boundary fixes that.
- `RLIMIT_NPROC` is counted per uid, so it is only meaningful because the
  container has a dedicated user.
- The TypeScript harness evaluates user code in a fresh `node:vm` context. That
  is **harness integrity** — a solution cannot corrupt the checker that judges
  it — and explicitly not a sandbox: `vm` escapes are known and documented.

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
