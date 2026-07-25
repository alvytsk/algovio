# Algovio dispatcher — outbox relay + execution worker.
#
# The dispatcher never runs user code. It reads the outbox, publishes jobs to
# Celery, fetches test bundles from Garage and hands an ExecutionRequest to a
# SandboxBackend. See docs/execution-flow.md.

FROM python:3.13-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /usr/local/bin/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY packages/contracts/pyproject.toml packages/contracts/
COPY packages/problem-schema/pyproject.toml packages/problem-schema/
COPY services/api/pyproject.toml services/api/
COPY services/dispatcher/pyproject.toml services/dispatcher/
COPY sandbox/local-runner/pyproject.toml sandbox/local-runner/
RUN uv sync --frozen --no-dev --no-install-workspace --package algovio-dispatcher

COPY packages/ packages/
COPY services/ services/
COPY sandbox/local-runner/ sandbox/local-runner/
RUN uv sync --frozen --no-dev --package algovio-dispatcher

# The same numeric uid as the sandbox container, because both write to the
# shared spool volume. Docker seeds a new named volume with the ownership of
# the first image directory mounted onto it, so /spool must exist here.
RUN groupadd --gid 10001 algovio \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin algovio \
    && mkdir -p /spool \
    && chown 10001:10001 /spool
USER 10001:10001

CMD ["python", "-m", "dispatcher"]
