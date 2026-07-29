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

# ---------------------------------------------------------------------------
# Node 24, for the TypeScript harness.
#
# Only the `node` binary is installed: no npm, no corepack, no node_modules.
# The harness has no dependencies, so the image keeps its "no application
# code, no credentials" property.
#
# Tarballs and checksums are architecture-specific; a single pinned URL would
# hand an ARM developer the wrong binary. Bumping NODE_VERSION means replacing
# both checksums from that release's SHASUMS256.txt — `sha256sum -c -` fails
# the build loudly if they do not match, which is the intended behaviour.
# ---------------------------------------------------------------------------
ARG TARGETARCH
ARG NODE_VERSION=24.18.0
ARG NODE_SHA256_AMD64=55aa7153f9d88f28d765fcdad5ae6945b5c0f98a36881703817e4c450fa76742
ARG NODE_SHA256_ARM64=58c9520501f6ae2b52d5b210444e24b9d0c029a58c5011b797bc1fe7105886f6

RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64) NODE_ARCH=x64; NODE_SHA256="${NODE_SHA256_AMD64}" ;; \
      arm64) NODE_ARCH=arm64; NODE_SHA256="${NODE_SHA256_ARM64}" ;; \
      *) echo "unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    apt-get update && apt-get install -y --no-install-recommends curl xz-utils; \
    curl -fsSLO "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz"; \
    echo "${NODE_SHA256}  node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz" | sha256sum -c -; \
    tar -xJf "node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz" \
        --strip-components=2 -C /usr/local/bin \
        "node-v${NODE_VERSION}-linux-${NODE_ARCH}/bin/node"; \
    rm -f "node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz"; \
    apt-get purge -y curl xz-utils && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*; \
    node --version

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
