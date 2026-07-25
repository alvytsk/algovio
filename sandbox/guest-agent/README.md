# sandbox/guest-agent — placeholder

Not implemented in milestone 1.

The guest agent is the process that will run *inside* a Firecracker microVM: it receives an
`ExecutionRequest` over vsock, writes the workspace, runs the harness under resource limits,
streams back the result, and exits with the VM.

It is a separate component from `sandbox/local-runner` because it lives on the other side of a
hardware virtualisation boundary and can assume much less: no shared filesystem with the host, no
network device at all, and a rootfs that is read-only apart from one scratch mount.

The contract it speaks is the same one the local runner already implements —
`execution-contract/v1` in [`packages/contracts`](../../packages/contracts) — which is versioned
precisely so a second implementation can appear without breaking the first.

See [ADR-0005](../../docs/adr/0005-local-sandbox-and-firecracker-roadmap.md) and
[ADR-0006](../../docs/adr/0006-sandbox-job-spool-ipc.md).
