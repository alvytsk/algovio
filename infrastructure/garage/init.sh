#!/bin/sh
# Bootstrap the single-node Garage cluster for local development.
#
# Runs to completion and exits; the API and dispatcher wait for it with
# `depends_on: {garage-init: {condition: service_completed_successfully}}`.
# Every step is idempotent, so `docker compose up` on an existing stack is a
# no-op rather than an error.
#
# Garage has no web administration interface — cluster setup is done with the
# `garage` CLI over its RPC port, which is exactly what this script does.
#
# Addressing the node takes two steps. `--rpc-host` accepts only the full
# `<node id>@<host>:<port>` form — a bare `garage:3901` is rejected — and the
# node id is the public half of the key the server generates on first boot.
# So the id is read from the metadata directory (mounted read-only from the
# garage container's volume), and `garage node id` prints it already joined to
# the `rpc_public_addr` from garage.toml.
set -eu

GARAGE="garage --config /etc/garage.toml"

: "${S3_ACCESS_KEY_ID:?S3_ACCESS_KEY_ID is required}"
: "${S3_SECRET_ACCESS_KEY:?S3_SECRET_ACCESS_KEY is required}"
: "${S3_BUCKET:?S3_BUCKET is required}"

# Both halves can fail while the server is still starting: the key file may not
# exist yet, and the RPC port may not be listening yet. One loop covers both.
echo "[garage-init] waiting for the garage node to accept RPC"
attempt=0
until RPC_HOST=$($GARAGE node id -q 2>/dev/null) &&
  $GARAGE --rpc-host "$RPC_HOST" status >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 60 ]; then
    echo "[garage-init] garage did not become reachable in time" >&2
    # Re-run both steps unmuted, so the logs name the one that is failing.
    if RPC_HOST=$($GARAGE node id -q); then
      $GARAGE --rpc-host "$RPC_HOST" status || true
    fi
    exit 1
  fi
  sleep 1
done

GARAGE="$GARAGE --rpc-host $RPC_HOST"
NODE_ID=${RPC_HOST%%@*}
echo "[garage-init] node ${NODE_ID}"

# --- cluster layout --------------------------------------------------------
# A node without a layout role stores nothing, so this must happen before the
# first bucket is created.
#
# The condition is read off the CURRENT layout, not `garage status` and not the
# node id: status reports `pending...` rather than `NO ROLE ASSIGNED` whenever a
# previous run staged a role without applying it, and every layout listing
# abbreviates node ids to 16 characters, which never match the full id above.
if ! $GARAGE layout show | grep -q 'No nodes currently have a role'; then
  echo "[garage-init] layout already assigned"
else
  echo "[garage-init] assigning layout (zone dc1, capacity 1G)"
  $GARAGE layout assign -z dc1 -c 1G "$NODE_ID"
  VERSION=$($GARAGE layout show | sed -n 's/.*--version \([0-9][0-9]*\).*/\1/p' | tail -1)
  $GARAGE layout apply --version "${VERSION:-1}"
fi

# --- access key ------------------------------------------------------------
# Imported rather than generated, so the credentials in .env are the ones the
# API and dispatcher actually use.
if $GARAGE key info "$S3_ACCESS_KEY_ID" >/dev/null 2>&1; then
  echo "[garage-init] key ${S3_ACCESS_KEY_ID} already exists"
else
  echo "[garage-init] importing key ${S3_ACCESS_KEY_ID}"
  $GARAGE key import "$S3_ACCESS_KEY_ID" "$S3_SECRET_ACCESS_KEY" -n algovio-local --yes
fi

# --- bucket ----------------------------------------------------------------
if $GARAGE bucket info "$S3_BUCKET" >/dev/null 2>&1; then
  echo "[garage-init] bucket ${S3_BUCKET} already exists"
else
  echo "[garage-init] creating bucket ${S3_BUCKET}"
  $GARAGE bucket create "$S3_BUCKET"
fi

echo "[garage-init] granting access to ${S3_BUCKET}"
$GARAGE bucket allow --read --write --owner "$S3_BUCKET" --key "$S3_ACCESS_KEY_ID"

echo "[garage-init] done"
