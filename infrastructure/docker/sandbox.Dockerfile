# Algovio local sandbox runner.
#
# ⚠️  DEVELOPMENT ONLY. This image plus its Docker Compose settings
# (`network_mode: none`, `read_only: true`, `cap_drop: ALL`,
# `no-new-privileges`, a tmpfs workspace, memory/CPU/pid limits) is enough to
# keep a developer's machine usable while iterating on the platform. It is
# **not** a security boundary against hostile code, and must not be exposed to
# untrusted submissions in production. See docs/security-boundaries.md and
# ADR-0005.
#
# The image deliberately contains no application code, no database driver and
# no object-storage client: only the contracts package and the runner. It has
# no credentials, because the dispatcher inlines the test bundle into the job.

FROM python:3.13-slim-bookworm AS base

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /usr/local/bin/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Only the manifests of the other workspace members are copied: uv has to be
# able to read them, but nothing from them is installed.
COPY pyproject.toml uv.lock ./
COPY packages/problem-schema/pyproject.toml packages/problem-schema/
COPY services/api/pyproject.toml services/api/
COPY services/dispatcher/pyproject.toml services/dispatcher/
COPY packages/contracts/ packages/contracts/
COPY sandbox/local-runner/ sandbox/local-runner/
RUN uv sync --frozen --no-dev --package algovio-local-runner

# A dedicated unprivileged user. The uid matches the dispatcher's so both can
# use the shared spool volume.
RUN groupadd --gid 10001 sandbox \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin sandbox \
    && mkdir -p /spool /workspace \
    && chown 10001:10001 /spool /workspace

ENV SANDBOX_SPOOL_DIR=/spool \
    SANDBOX_WORKSPACE_DIR=/workspace \
    TMPDIR=/workspace


# --------------------------------------------------------------------------
# `--target test`: the same base plus the test suite and its dependencies.
#
# The isolation tests (no network, no host filesystem, no writes outside the
# workspace) only mean something inside a hardened container, so they are
# skipped on a developer's host. This target is how you run them where they
# count. `docker compose` never builds it — see docs/security-boundaries.md.
# --------------------------------------------------------------------------
FROM base AS test

COPY . .
RUN uv sync --frozen --all-packages

USER 10001:10001
ENV ALGOVIO_SANDBOX_CONTAINER=1
# `no:cacheprovider`: the root filesystem is read-only when this runs, which is
# the whole point, and pytest's cache would be the only thing asking to write.
CMD ["python", "-m", "pytest", "sandbox/local-runner/tests", "-q", "-p", "no:cacheprovider"]


# --------------------------------------------------------------------------
# The image Docker Compose runs. Last stage, so it is also the default target.
# --------------------------------------------------------------------------
FROM base AS runtime

USER 10001:10001
CMD ["python", "-m", "local_runner"]
