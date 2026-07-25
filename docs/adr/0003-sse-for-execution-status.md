# ADR-0003: Server-sent events for execution status

- **Status:** Accepted
- **Date:** 2026-07-25

## Context

After submitting, the browser must learn that the execution was queued, started, and finished —
typically within a few seconds, occasionally after a timeout. The traffic is entirely one
directional: the server has news, the client listens. There is no client → server message during
an execution.

## Decision

Use **server-sent events** on `GET /api/v1/submissions/{id}/events`.

The stream emits `submission.created`, `execution.queued`, `execution.running` and then exactly
one of `execution.completed` / `execution.failed`, with `heartbeat` frames in between so proxies
do not drop an idle connection. Terminal events embed the full submission, so the client can
render the verdict without a follow-up request. After a terminal event the server closes the
stream and the client closes its `EventSource`.

**PostgreSQL is the source of truth; Redis is only a doorbell.** Each status change publishes the
submission id on a Redis channel carrying no payload. The stream waits on that channel *or* a
poll interval, whichever comes first, then re-reads the database and emits what it finds.

The consequence matters: a dropped Redis message costs one poll interval of latency, not a lost
update. With no Redis configured at all the stream degrades to polling and still works — which is
also how the test suite runs.

## Consequences

**Good**

- SSE is plain HTTP: it works through proxies, respects auth headers and cookies, and the browser
  reconnects on its own using the `retry:` hint.
- No connection registry, no sticky sessions, no fan-out bookkeeping. Any API instance can serve
  any stream because it reads the database.
- Missing a notification is a latency bug, not a correctness bug.

**Bad**

- One HTTP connection per open submission; browsers cap concurrent connections per origin (much
  higher over HTTP/2, which is the deployment assumption).
- Each tick issues a small query. Bounded by `SSE_POLL_INTERVAL_MS` and by
  `SSE_MAX_DURATION_SECONDS`, after which the client reconnects.
- No client → server channel. If interactive features ever need one (a collaborative session, a
  live interviewer), this decision gets revisited — for *that* feature.

## Alternatives considered

**WebSocket.** Rejected: it buys bidirectionality we do not use and costs a different protocol,
its own auth handling, and proxy configuration. Revisit when there is a genuine client → server
stream.

**Client polling `GET /submissions/{id}`.** Simple, but either wasteful (every second for every
open tab) or laggy (every five seconds). SSE gives sub-second updates at a fraction of the
requests.

**Pushing the payload through Redis pub/sub.** Rejected. It makes the message the source of
truth, so a dropped message means a client permanently stuck on "running", and it forces every
publisher to construct a fully rendered event.
