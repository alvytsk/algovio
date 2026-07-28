# Security boundaries

> [!WARNING]
> **The local sandbox is for development only. It is not a production security boundary.**
> Do not expose it to untrusted submissions from the public internet.

This document states plainly what the current design protects against, what it does not, and what
would have to be true before Algovio could execute code from strangers.

## The threat

A user submits arbitrary code — Python today, TypeScript executed by Node — and we run it. Assume
the submission is hostile: it will try to read secrets, reach the network, exhaust CPU and
memory, escape its directory, interfere with other submissions, and stay resident after its
verdict.

Both runtimes are in scope for every control below. Where a control differs by runtime, it says
so; nothing here is Python-specific by accident.

## What is enforced today

### The blast radius is one container

User code runs only in the harness child process inside the `sandbox-local` container. It does
not run in the API process, in the Celery worker, on the host, or through the Docker socket —
which is never mounted anywhere in this repository.

### The sandbox has nothing worth stealing

| Not present in the sandbox container | Why it is absent |
| --- | --- |
| Database credentials | The runner never touches PostgreSQL |
| Redis URL | Jobs arrive as files, not queue messages |
| S3 credentials | The dispatcher inlines the test bundle into the job |
| Application source | The image installs only `algovio-contracts` and the runner |
| Any network interface | `network_mode: none` |

A full compromise of the sandbox yields the code the attacker already wrote, the test cases of
the problem they are solving, and nothing else.

### Container settings (`docker-compose.yml`)

| Setting | Effect |
| --- | --- |
| `network_mode: none` | No loopback to the API, no DNS, no internet |
| `read_only: true` | The root filesystem cannot be modified |
| `tmpfs: /workspace` (`noexec,nosuid,nodev`) | The only writable path; wiped between runs |
| `user: 10001:10001` | A dedicated unprivileged user; never root |
| `cap_drop: [ALL]` | No Linux capabilities |
| `security_opt: no-new-privileges` | setuid binaries cannot escalate |
| `pids_limit: 128` | Fork bombs hit a ceiling |
| `mem_limit` / `memswap_limit` | A memory hog is killed, the host stays responsive |
| `cpus: 1.0` | One core at most |

### Per-execution limits (`local_runner/executor.py`)

Applied to the child process before `exec`, for **every** runtime:

- `RLIMIT_CPU` — CPU seconds, delivering `SIGXCPU` on breach
- `RLIMIT_FSIZE` — maximum file size
- `RLIMIT_NPROC` — task count (per uid, which is correct in the container),
  raised to the runtime's own floor where it needs one: threads are tasks, and
  V8's thread pools exist before user code runs. It is a fork-bomb ceiling, and
  the container's `pids_limit` is the outer bound regardless.
- `RLIMIT_CORE` — no core dumps
- `umask 0o077`

Plus a wall-clock timeout enforced by the parent, `start_new_session=True` so the whole process
group can be killed, stdout/stderr capped at the problem's `output_bytes`, a minimal environment
(no inherited configuration), and workspace deletion after every execution.

#### Memory is enforced per runtime

`RLIMIT_AS` is **Python-only**. V8 reserves a large virtual address space at start-up, so under
`RLIMIT_AS` Node hangs indefinitely at small budgets and aborts at moderate ones — see ADR-0007
for the measurements. Applying it to Node would report `TIME_LIMIT_EXCEEDED` for code that never
ran.

| Runtime | Mechanism | Exactness |
| --- | --- | --- |
| `python-3.13-v1` | `RLIMIT_AS` at the problem's `memory_bytes` | Exact |
| `node-24-v1` | `--max-old-space-size` at `memory_bytes − 64 MiB` | **Approximate** |

Old space is not RSS, so a Node solution can exceed its declared budget in total footprint
without V8 noticing. The container's `mem_limit` cgroup is the hard backstop; an exact
per-execution boundary is deferred to the Firecracker work in ADR-0005. Content validation
refuses a Node runtime below 192 MiB so the hang case cannot be authored.

#### The TypeScript `vm` context is not a sandbox

The TypeScript harness evaluates user code in a fresh `node:vm` context with its own intrinsics,
a frozen bounded `console`, no `process`, no `require`, no timers and code generation disabled.
That is **harness integrity**, not isolation: `vm` escapes are known and Node documents the API
as unsuitable for untrusted code. It stops a solution from corrupting the checker that judges it.
The security boundary remains the container, and in production a Firecracker microVM.

### Limits are server-controlled

The client sends a source string and a language. Runtime, harness, checker, test bundle and every
resource limit come from the published `ProblemVersion`. A request that tries to supply a
command, image, entrypoint path, environment or limits is rejected with `422`.

### Hidden tests stay hidden

Hidden bundles live in Garage and are read only by the dispatcher. They are never in the frontend
bundle, never in a REST response, and never in an SSE payload. For hidden cases the harness
strips `args`, `expected` and `actual` from every result.

## What is *not* protected — known limitations

1. **No per-submission isolation.** Every submission runs in the same container as the same uid.
   User code can read `/spool` and therefore other submissions' job and result files. This is not
   asserted in tests, because it is not true — it is a limitation, not a feature.
2. **A container is not a VM.** A kernel exploit escapes to the host. Untrusted code needs a
   hardware-virtualised boundary.
3. **No seccomp profile.** The full syscall surface of the kernel is reachable.
4. **No cgroup v2 tuning beyond Compose's limits.** No IO throttling, no per-execution accounting.
5. **The runner is long-lived.** State left in the interpreter's process (a `sitecustomize`
   trick, a poisoned import cache) is not a concern today because each execution is a fresh child
   process, but the *container* is not recreated between submissions.
6. **No egress filtering anywhere else.** `network_mode: none` is the whole network policy.
7. **No authentication or rate limiting on the API.** Anyone who can reach the API can queue
   executions. This is acceptable on `localhost` and nowhere else.

## What production requires

Before Algovio executes code from the public internet, all of this must exist — none of it is
implemented today, and none of it is stubbed out to look implemented:

1. **One disposable Firecracker microVM per submission**, destroyed afterwards. A hardware
   virtualisation boundary, not a namespace boundary.
2. **jailer** for the VMM process: chroot, uid/gid, cgroup and namespace setup.
3. **cgroups v2** limits on the VMM: CPU quota, memory, IO weight, pids.
4. **A seccomp profile** for the VMM.
5. **A guest agent** (`sandbox/guest-agent`) speaking a minimal vsock protocol — no network device
   in the guest at all.
6. **Versioned, reproducible runtime images** (`sandbox/runtime-images`), content-addressed and
   signed, mounted read-only.
7. **Quotas and abuse controls**: per-user execution rate limits, concurrency caps, queue
   fairness.
8. **Auditing**: who ran what, when, with which runtime, retained independently of the database.

See [ADR-0005](adr/0005-local-sandbox-and-firecracker-roadmap.md) for the roadmap and the
reasoning behind not shipping a partial Firecracker integration.

## Testing the boundary

`sandbox/local-runner/tests/test_isolation.py` asserts the properties that come from the
*container* — no network, no host filesystem reads, no writes outside the workspace. Those tests
are **skipped on a developer's host**, where they would pass or fail for reasons unrelated to the
isolation being claimed. Run them where they mean something — the `test` target of the sandbox
image, started with the same hardening Compose applies:

```bash
docker build -f infrastructure/docker/sandbox.Dockerfile --target test -t algovio-sandbox-test .

docker run --rm \
  --network none \
  --read-only \
  --tmpfs /workspace:rw,noexec,nosuid,nodev,size=64m \
  --cap-drop ALL \
  --security-opt no-new-privileges \
  --pids-limit 128 \
  --memory 512m \
  algovio-sandbox-test
```

The runtime image that Compose starts does **not** contain pytest or the rest of the workspace;
the `test` target exists solely for this.

A test that passes on the host would be worse than no test: it would create a false sense of
security about a sandbox this document exists to warn you about.
