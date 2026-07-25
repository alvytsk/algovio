# ADR-0005: A development-only local sandbox, with Firecracker as the roadmap

- **Status:** Accepted
- **Date:** 2026-07-25

## Context

Executing user-supplied code safely is the hard problem in this product. Doing it properly means
one disposable microVM per submission: Firecracker under jailer, cgroups v2, a seccomp profile,
a guest agent over vsock, and versioned read-only runtime images. That is weeks of work and needs
KVM, which is not available on every developer machine.

Milestone 1 needs a working vertical flow *today*, and it needs the eventual architecture to
arrive without rewriting the API and the dispatcher.

## Decision

Define the boundary as a Protocol, implement exactly one backend, and be explicit about what it
is not.

```python
@runtime_checkable
class SandboxBackend(Protocol):
    async def execute(self, request: ExecutionRequest) -> ExecutionResult: ...
```

`LocalSandboxBackend` is the only implementation. `dispatcher/sandbox.py` is the only module that
names it; everything else programs against the Protocol. Adding `FirecrackerSandboxBackend` means
adding a branch to one factory function.

The local sandbox runs in its own container with:

- `network_mode: none` — no network interface at all
- `read_only: true`, tmpfs `/workspace` (`noexec,nosuid,nodev`)
- a dedicated unprivileged uid (10001), `cap_drop: ALL`, `no-new-privileges`
- `pids_limit`, `mem_limit`, `memswap_limit`, `cpus`
- per-execution POSIX rlimits (CPU, address space, file size, processes, no core dumps), a
  wall-clock timeout, a killed process group, output caps, a minimal environment and workspace
  deletion after every run

It holds no credentials of any kind, because the dispatcher inlines the test bundle into the job.

**This is a development sandbox and is not a production security boundary.** That sentence
appears in the root README, in `docs/security-boundaries.md`, in `docker-compose.yml`, in the
sandbox Dockerfile, in the executor module docstring, and in the dispatcher's start-up log. It is
repeated deliberately: the failure mode of a convincing-looking sandbox is someone trusting it.

**Firecracker is not implemented, and is not stubbed.** There is no `FirecrackerSandboxBackend`
raising `NotImplementedError`, no empty `sandbox/firecracker` module that looks like progress. A
half-finished isolation layer is worse than an honestly labelled one, because it invites the
assumption that the hard part is done.

## The gap, precisely

A container is a namespace boundary, not a hardware one. Specifically, today:

1. All submissions share one runner container and one uid, so user code can read the job spool —
   including other submissions' jobs. There is **no per-submission isolation**.
2. A kernel exploit escapes to the host.
3. There is no seccomp profile: the whole syscall surface is reachable.
4. The container is long-lived; only the execution's child process is fresh.

## Roadmap

1. `sandbox/runtime-images` — reproducible, content-addressed rootfs images per runtime id
   (`python-3.13-v1`), mounted read-only.
2. `sandbox/guest-agent` — a minimal agent inside the guest, speaking a versioned protocol over
   vsock. No network device in the VM.
3. `sandbox/firecracker` — VM lifecycle: boot from a snapshot, attach the runtime image and the
   job, run, collect, destroy. One VM per submission, never reused.
4. `services/sandbox-controller` — placement, capacity, warm pools, quotas.
5. jailer + cgroups v2 + seccomp around the VMM process.
6. `FirecrackerSandboxBackend` implementing the same Protocol; `SANDBOX_BACKEND=firecracker`
   selects it.

The API and the dispatcher do not change in any of those steps. That is the point of the
Protocol.

## Consequences

**Good**

- A complete, working vertical flow today, on any machine with Docker — no KVM required.
- The eventual boundary is already the *only* thing the dispatcher knows about execution.
- The limitations are documented rather than obscured.

**Bad**

- Algovio cannot be exposed to untrusted users until Firecracker lands. This is a hard constraint
  on the product, not a footnote.
- Two backends will need parity testing once the second exists.
