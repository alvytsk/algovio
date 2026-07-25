#!/usr/bin/env bash
# Apply migrations, then start whatever was asked for.
#
# Migrating on start-up is a *local development* convenience: it makes
# `docker compose up` a single command. A real deployment runs migrations as a
# separate, ordered step (see `make migrate`) so that two replicas starting at
# once cannot race, and so a bad migration fails the deploy rather than a pod.
set -euo pipefail

if [[ "${RUN_MIGRATIONS:-1}" == "1" ]]; then
  echo "[api] applying database migrations"
  alembic upgrade head
fi

exec "$@"
