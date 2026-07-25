# ADR-0002: A transactional outbox between the API and the queue

- **Status:** Accepted
- **Date:** 2026-07-25

## Context

Creating a submission means two effects: a row in PostgreSQL and a job on the queue. Doing them
naively gives two failure modes, both of which users notice:

- **Commit, then publish.** The publish fails (Redis restarting, network blip) and the submission
  sits at `pending` forever. The user sees a spinner that never resolves.
- **Publish, then commit.** The commit fails and a worker picks up a job for a submission that
  does not exist.

A distributed transaction across PostgreSQL and Redis is not available, and would be the wrong
tool if it were.

## Decision

Write the intent to the database in the same transaction as the data, and let a separate relay
publish it.

`SubmissionService.create` writes three rows in one transaction:

1. `Submission`
2. `Execution` (attempt 1)
3. `ExecutionOutboxEvent` carrying the full execution manifest as JSON

`OutboxRelay` (in the dispatcher process) polls for unpublished events:

```sql
SELECT * FROM execution_outbox_events
 WHERE published_at IS NULL AND attempts < :max_attempts
 ORDER BY created_at
 FOR UPDATE SKIP LOCKED
 LIMIT :batch_size
```

For each event it publishes to Celery, marks it published and moves the execution to `queued`. A
publish failure records the error, increments `attempts` and leaves the event unpublished for the
next tick. After `OUTBOX_MAX_ATTEMPTS` the event is abandoned rather than retried forever.

This is **at-least-once delivery**. Exactly-once is achieved at the consumer instead: the worker
leases the execution with a conditional update, and `execution_id + attempt_number` is the
idempotency key.

```sql
UPDATE executions SET status = 'leased'
 WHERE id = :id AND attempt_number = :n AND status IN ('pending', 'queued')
```

Exactly one caller sees `rowcount = 1`; everyone else drops the message.

## Consequences

**Good**

- A submission that was accepted will eventually run, even if Redis was down when it was created.
- A rolled-back transaction publishes nothing.
- Redelivery is boring: it is a normal, logged, non-error outcome.
- `FOR UPDATE SKIP LOCKED` means multiple relay instances can run without coordination.

**Bad**

- Publishing latency is bounded by the poll interval (200 ms by default), not zero.
- The outbox table grows and will eventually need pruning.
- `SKIP LOCKED` is PostgreSQL-specific. The test suite runs on SQLite, so the query is applied
  only when the dialect supports it — the lock is a throughput optimisation, not a correctness
  requirement, because the idempotency guard is downstream.

## Alternatives considered

**Publish from an `after_commit` hook.** Still loses the job if the process dies between commit
and publish. The outbox survives a crash because the intent is *in* the committed transaction.

**Poll the executions table directly instead of an outbox.** Workable for one event type, but it
conflates "what is the state of this execution" with "what has been dispatched", and gives no
place to record delivery attempts and errors.
