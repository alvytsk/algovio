# sandbox/firecracker — placeholder

Not implemented in milestone 1, **and deliberately not stubbed**.

There is no `FirecrackerSandboxBackend` raising `NotImplementedError` here, and no scaffolding
that makes the microVM boundary look closer than it is. A half-finished isolation layer is worse
than an honestly labelled missing one, because it invites the assumption that the hard part is
done. It is not.

What belongs here eventually:

- microVM lifecycle: boot from a snapshot, attach a read-only runtime image and the job, run,
  collect the result, destroy. **One VM per submission, never reused.**
- [jailer](https://github.com/firecracker-microvm/firecracker/blob/main/docs/jailer.md) around
  the VMM: chroot, uid/gid, namespaces, cgroup placement
- cgroups v2 limits on the VMM process (CPU quota, memory, IO weight, pids)
- a seccomp profile for the VMM
- vsock plumbing to [`sandbox/guest-agent`](../guest-agent/README.md)

Until it exists, Algovio must not execute code from untrusted users. See
[docs/security-boundaries.md](../../docs/security-boundaries.md) and
[ADR-0005](../../docs/adr/0005-local-sandbox-and-firecracker-roadmap.md).
