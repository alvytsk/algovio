# Local development

## Prerequisites

- Docker with Compose v2
- [uv](https://docs.astral.sh/uv/) 0.11+ (Python workspace)
- Node.js 20+ and pnpm 11+ (frontend workspace)
- GNU Make

## First run

```bash
make env       # copy .env.example to .env
make up        # docker compose up --build -d
make seed      # load content/problems into PostgreSQL and Garage
```

Then open <http://localhost:3000>. The API docs are at <http://localhost:8000/docs>.

`make up` starts eight services:

| Service | Port | Notes |
| --- | --- | --- |
| `web` | 3000 | nginx serving the built bundle |
| `api` | 8000 | uvicorn; applies migrations on start-up |
| `dispatcher` | — | outbox relay + Celery worker, no ports |
| `sandbox-local` | — | no network at all |
| `postgres` | 5432 | |
| `redis` | 6379 | |
| `garage` | 3900, 3903 | S3 API and admin API |
| `garage-init` | — | one-shot: layout, key, bucket. Exits 0 |

Garage has **no web administration interface**. Cluster operations go through the `garage` CLI
(which `garage-init` uses) or the HTTP admin API on port 3903.

## Working on the backend

Everything runs without Docker. The test suite uses SQLite and an in-process event bus, so no
services are required:

```bash
uv sync --all-packages
uv run pytest -q                     # everything
uv run pytest services/api/tests -q  # just the API
uv run ruff format . && uv run ruff check --fix .
uv run mypy .
```

To run the API against the containerised datastores:

```bash
docker compose up -d postgres redis garage garage-init
uv run uvicorn app.main:app --reload --app-dir services/api
```

`Settings` reads `.env`, so `DATABASE_URL` and friends point at `localhost` only if you override
them; the compose defaults use service names. Set them in your shell when running outside Docker:

```bash
DATABASE_URL=postgresql+asyncpg://algovio:algovio@localhost:5432/algovio \
S3_ENDPOINT_URL=http://localhost:3900 \
uv run python -m app.cli.seed
```

### Migrations

Alembic lives in `services/api` and resolves paths relative to it:

```bash
make migrate                      # inside the container
make migration m="add streaks"    # autogenerate

cd services/api && uv run alembic upgrade head   # on the host
```

`services/api/tests/test_migrations.py` applies the migration to an empty SQLite database and
compares the result with `Base.metadata`, so a model added without a migration fails the suite.

## Working on the frontend

```bash
pnpm install
pnpm dev            # http://localhost:5173 by default, port 3000 here
```

The dev server proxies `/api` to `http://localhost:8000`, so requests are same-origin and there
is no CORS setup. Point it elsewhere with `VITE_API_PROXY`.

```bash
pnpm --filter @algovio/web test        # vitest
pnpm --filter @algovio/web typecheck   # tsc --noEmit
pnpm exec biome check --write .        # format + lint
pnpm --filter @algovio/web build       # production bundle
```

Monaco is bundled from the local `monaco-editor` package (never a CDN) and loaded lazily, so the
catalogue and landing page do not download it.

## Adding a problem

A problem is a directory under `content/problems/<slug>`:

```
problem.yaml        metadata, entrypoint, limits, examples, constraints
statement.md        the prose
starter.py          what the user starts from
reference.py        a correct solution (never shipped to the client)
tests.public.json   examples the user can see
tests.hidden.json   the suite that decides the verdict
```

Then re-seed. `make seed` is idempotent: it creates the bucket if missing, uploads both bundles,
and inserts or updates the problem and its version.

```bash
make seed
```

Exit codes: `2` means the content failed validation, `3` means object storage was unreachable.

## Inspecting the execution path

```bash
make logs                                # everything
docker compose logs -f dispatcher        # relay + worker
docker compose logs -f sandbox-local     # one line per execution
docker compose exec postgres psql -U algovio -c \
  'select status, verdict, tests_passed, tests_total from executions order by created_at desc limit 5'
```

The end-to-end check:

```bash
make smoke
```

It lists problems, runs a correct solution against the public tests, submits it against the
hidden ones, submits a wrong solution, and asserts the verdicts and the history.

## Git hooks

`pnpm install` runs `lefthook install`. Hooks are defined in `lefthook.yml`:

- **pre-commit** — biome on staged JS/TS/JSON/CSS, ruff format and ruff check on staged Python,
  and a large-file guard.
- **pre-push** — mypy and `tsc --noEmit`.

Skip them deliberately with `LEFTHOOK=0 git commit …` when you know what you are doing.

## Resetting

```bash
make down     # stop, keep data
make reset    # stop and delete every volume, including the database and Garage
```

After `make reset` you need `make up && make seed` again.

## Troubleshooting

**`make seed` fails with a storage error.** Garage is not ready or the bucket does not exist.
Check `docker compose logs garage-init`; it is safe to re-run with
`docker compose up garage-init`.

**Submissions stay `queued`.** The dispatcher is not consuming. Check
`docker compose logs dispatcher` — the relay and worker run as two child processes, and the
container exits if either dies.

**Submissions stay `running`.** The sandbox is not producing results. Check
`docker compose logs sandbox-local` and that the `spool` volume is mounted in both containers.

**The frontend shows "Could not load problems".** The API is not reachable at
`VITE_API_BASE_URL`. In the container image that value is baked in at build time — rebuild with
`docker compose build web` after changing it.
