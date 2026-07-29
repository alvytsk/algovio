# Execution flow

What happens between clicking **Submit** and seeing a verdict.

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as API (FastAPI)
    participant P as PostgreSQL
    participant R as Redis (Celery)
    participant D as Dispatcher worker
    participant G as Garage
    participant S as Sandbox runner

    B->>A: POST /problems/two-sum/submit {sourceCode}
    A->>P: BEGIN · Submission + Execution + outbox event · COMMIT
    A-->>B: 202 {submissionId, executionId, status: pending}
    B->>A: GET /submissions/{id}/events (SSE)

    loop outbox relay
        A-->>P: (nothing further)
        D->>P: SELECT unpublished FOR UPDATE SKIP LOCKED
        D->>R: publish algovio.execute
        D->>P: mark published · execution → queued
    end

    R->>D: deliver job
    D->>P: conditional UPDATE → leased (idempotency guard)
    D->>G: GET test bundle
    D->>P: execution → running
    D->>S: write job file to the shared spool
    S->>S: run the harness in a child process under rlimits
    S->>D: write result file
    D->>P: execution → completed (verdict, cases, timings)
    P-->>A: (read on the next SSE tick)
    A-->>B: event: execution.completed
    A-->>B: close stream
```

## 1. The API writes one transaction

`SubmissionService.create` writes three rows in a single transaction:

- the `Submission` (what the user submitted),
- the `Execution` (attempt 1 of running it),
- an `ExecutionOutboxEvent` carrying the full execution manifest.

Either all three exist or none do. There is no window where a submission exists but will never
run, and none where a job is queued for a submission that was rolled back.
See [ADR-0002](adr/0002-transactional-outbox.md).

The manifest is built **entirely server-side** from the published problem version:

| Field | Source |
| --- | --- |
| `runtimeId` | `ProblemVersionSolution.runtime_id` (`python-3.13-v1`, `node-24-v1`, never `latest`) |
| `harnessVersion` | `ProblemVersionSolution.harness_version` |
| `entrypoint` | `ProblemVersionSolution.entrypoint` — function name and ordered params |
| `testBundleRef` | public bundle for `run`, hidden bundle for `submit` |
| `limits` | `ProblemVersion.limits` with the solution's `limits_override` merged over it |
| `sourceCode`, `language` | the request body |

Everything language-specific comes from the solution row for the submitted language. A request
for a language the problem version does not declare is rejected with `422`.

**The entrypoint travels on the manifest, not in the bundle.** A `TestBundle` is a checker and a
list of cases — nothing about *how* code runs — so one bundle serves every language of a problem
version, and adding a language adds no test data. See
[ADR-0007](adr/0007-multi-language-execution.md).

The request body accepts `sourceCode` and `language` and rejects everything else with `422`. A
client cannot supply a shell command, an executable path, a Docker image, environment variables,
a test bundle reference or resource limits. The manifest is declarative: it names a runtime and a
harness by identifier, and the sandbox resolves what those mean.

## 2. The relay publishes

The relay polls for unpublished outbox events, claims a batch with `FOR UPDATE SKIP LOCKED`,
publishes each to Celery, and marks it published. A publish failure leaves the event unpublished
with an incremented attempt count and a recorded error, so the next tick retries it. After
`OUTBOX_MAX_ATTEMPTS` the event is abandoned rather than retried forever.

Publishing marks the execution `queued`, which is also the first status the browser sees change.

## 3. The worker leases

Celery delivers at least once. Redelivery is handled by a conditional update:

```sql
UPDATE executions
   SET status = 'leased', started_at = now()
 WHERE id = :execution_id
   AND attempt_number = :attempt_number
   AND status IN ('pending', 'queued')
```

Exactly one caller gets `rowcount = 1`. Everyone else gets `None` and drops the message. The
idempotency key is `execution_id + attempt_number`; at-least-once *delivery* never becomes
at-least-once *execution*.

## 4. The sandbox executes

The worker fetches the test bundle from Garage and hands a complete `ExecutionRequest` — manifest
plus inlined bundle — to a `SandboxBackend`:

```python
class SandboxBackend(Protocol):
    async def execute(self, request: ExecutionRequest) -> ExecutionResult: ...
```

`LocalSandboxBackend` writes the request as a job file into a volume shared with the sandbox
container and waits for a result file. The runner claims the job with an atomic rename, unpacks
it into a tmpfs workspace, copies in the standalone harness, and runs it as a child process with
POSIX resource limits, in its own process group, with a minimal environment. The workspace is
deleted afterwards. See [ADR-0006](adr/0006-sandbox-job-spool-ipc.md).

Because the bundle is inlined, the sandbox needs no S3 credentials, no database URL and no
network. That is what allows `network_mode: none`.

**User code runs in exactly one place: the harness child process inside the sandbox container.**
Not in FastAPI, not in the Celery worker, not through `eval` or `exec` in application code, not
on the host, and never through the Docker socket.

## 5. Verdicts

The harness returns structured JSON. The executor maps how the process ended onto a verdict:

| Outcome | Verdict | `errorCode` |
| --- | --- | --- |
| All cases pass | `accepted` | — |
| A case fails the checker | `wrong_answer` | — |
| The module does not parse | `compilation_error` | `syntax_error` |
| User code raises | `runtime_error` | `exception` |
| Wall-clock timeout | `time_limit_exceeded` | `wall_timeout` |
| `SIGXCPU` | `time_limit_exceeded` | `cpu_timeout` |
| `SIGKILL` (memory) | `memory_limit_exceeded` | — |
| Output over the cap | `output_limit_exceeded` | — |
| Anything else | `sandbox_error` | varies |

An output-limit violation outranks a correctness verdict: a solution that prints 100 MB has a
problem worth reporting even if its return values happen to be right.

A failing verdict is still a **completed** execution — the platform did its job. Only platform
failures (`sandbox_error`, an unreadable bundle, a contract mismatch) move an execution to
`failed`.

For hidden tests the harness withholds `args`, `expected` and `actual` from every case result.
The user learns *which* case failed and why, never what was in it.

## 6. Status reaches the browser

Every transition publishes the submission id on a Redis channel. The SSE stream treats that
purely as a **wake-up signal** and re-reads PostgreSQL to build the event, so a dropped
notification costs one poll interval instead of stranding the client on "running" forever. With
no Redis configured, the stream degrades to polling and still works.

The stream emits `submission.created`, `execution.queued`, `execution.running`, then one of
`execution.completed` / `execution.failed`, plus `heartbeat` frames while nothing happens. On a
terminal event it closes; the client closes its `EventSource` and invalidates the submission
history.

## Statuses

```
pending ──> queued ──> leased ──> preparing ──> running ──> completed
   │           │          │           │            │
   └───────────┴──────────┴───────────┴────────────┴──────> failed / cancelled
```

Transitions are validated centrally in `algovio_contracts.state`; an invalid transition raises
rather than silently corrupting a submission's history.
