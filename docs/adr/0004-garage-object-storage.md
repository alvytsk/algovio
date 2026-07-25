# ADR-0004: Garage for object storage

- **Status:** Accepted
- **Date:** 2026-07-25

## Context

Test bundles are content, not schema. The hidden suite for a problem is a JSON document that must
be:

- versioned with the problem version, never mutated in place,
- readable by the dispatcher and by nothing else,
- absent from the frontend bundle and from every API response,
- comfortable at sizes (thousands of cases, megabytes) that do not belong in a database row.

The same store will later hold execution artifacts, large logs, exports and attachments.

## Decision

Use **Garage**, a self-hosted S3-compatible object store, with a single bucket
(`algovio-content`) and immutable, content-versioned keys:

```
problems/<slug>/v<version>/tests.public.json
problems/<slug>/v<version>/tests.hidden.json
```

The application talks S3 through boto3 with path-style addressing. Nothing depends on Garage
specifically — swapping in AWS S3, Cloudflare R2 or Backblaze B2 is an endpoint and a credential.

`make seed` creates the bucket if it is missing and uploads both bundles. It is idempotent by
construction: the keys are derived from the problem version, so re-running overwrites identical
content.

Only the dispatcher reads bundles at execution time, and it caches them by key — safe precisely
because keys are immutable.

## Why Garage specifically

- Small, single-binary, no JVM, no external metadata store. A one-node cluster fits in a laptop's
  Docker Compose file.
- Genuinely S3-compatible for the operations we use (`CreateBucket`, `PutObject`, `GetObject`).
- Designed for self-hosting across cheap, geographically distributed nodes, which matches where
  this project would deploy.
- Free software (AGPL) with no open-core carve-outs.

**MinIO is explicitly not used.**

Garage has **no web administration interface**. Cluster operations — assigning a layout,
importing a key, creating a bucket — go through the `garage` CLI or the HTTP admin API on port
3903. `infrastructure/garage/init.sh` does exactly this once, at start-up, idempotently. We have
not invented an administration UI that does not exist.

## Consequences

**Good**

- Test bundles never touch the frontend or the REST API. Hiding them is a deployment property,
  not a filtering rule someone can forget.
- Large content stays out of PostgreSQL.
- One S3 client covers every future artifact need.

**Bad**

- Another service in Compose, with a cluster-layout step before it accepts writes — the reason
  `garage-init` exists.
- Local development needs Garage running before `make seed` works. The API and dispatcher
  themselves start fine without it and only fail when a bundle is actually needed.
- Single node with `replication_factor = 1`. Development sizing; a real deployment needs at least
  three nodes.

## Alternatives considered

**A `bytea`/`jsonb` column in PostgreSQL.** Simplest for today's one problem, but it puts
megabyte blobs in the row store, in backups, and in every incautious `SELECT *`, and it gives no
home for future artifacts.

**A mounted host directory.** No versioning, no access control, and it re-introduces the host
filesystem into a design that deliberately keeps it out of the execution path.
