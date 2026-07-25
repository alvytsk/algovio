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
set -eu

GARAGE="garage --config /etc/garage.toml --rpc-host ${GARAGE_RPC_HOST:-garage:3901}"

: "${S3_ACCESS_KEY_ID:?S3_ACCESS_KEY_ID is required}"
: "${S3_SECRET_ACCESS_KEY:?S3_SECRET_ACCESS_KEY is required}"
: "${S3_BUCKET:?S3_BUCKET is required}"

echo "[garage-init] waiting for the garage node to accept RPC"
attempt=0
until $GARAGE status >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 60 ]; then
    echo "[garage-init] garage did not become reachable in time" >&2
    $GARAGE status || true
    exit 1
  fi
  sleep 1
done

NODE_ID=$($GARAGE node id -q | cut -d@ -f1)
echo "[garage-init] node ${NODE_ID}"

# --- cluster layout --------------------------------------------------------
# A node without a layout role stores nothing, so this must happen before the
# first bucket is created.
if $GARAGE layout show | grep -q "$NODE_ID"; then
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
