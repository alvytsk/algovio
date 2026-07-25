# infrastructure/monitoring — placeholder

Not implemented in milestone 1.

What Algovio will need to observe, in roughly the order it will need it:

- **Execution health** — queue depth, time from `pending` to `queued` to `running`, execution
  duration by verdict, and the rate of `sandbox_error`, which is the one verdict that means *we*
  are broken.
- **Outbox lag** — unpublished events and their age. `OutboxRepository.count_unpublished` already
  exists for exactly this and is reported by the health endpoint.
- **Sandbox saturation** — executions in flight, spool depth, workspace cleanup failures.
- **The usual** — request rate and latency per endpoint, database pool usage, SSE connections
  open.

Today `GET /api/v1/health` reports database reachability and the number of undelivered outbox
events, and the services log to stdout in a readable format. That is the right amount of
observability for one developer on one machine; a metrics stack before there is a deployment to
watch would be scaffolding, not insight.
