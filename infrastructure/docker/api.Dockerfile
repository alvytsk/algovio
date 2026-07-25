# Algovio API — the FastAPI modular monolith.
#
# Build context is the repository root: the API is a uv workspace member and
# needs the root `pyproject.toml` and `uv.lock` to install a locked environment.

FROM python:3.13-slim-bookworm

# uv is pinned; `latest` would make builds irreproducible.
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /usr/local/bin/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# curl is used by the container health check.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependency layer: only the manifests, so `docker build` reuses it whenever
# application code changes but the lockfile does not.
COPY pyproject.toml uv.lock ./
COPY packages/contracts/pyproject.toml packages/contracts/
COPY packages/problem-schema/pyproject.toml packages/problem-schema/
COPY services/api/pyproject.toml services/api/
COPY services/dispatcher/pyproject.toml services/dispatcher/
COPY sandbox/local-runner/pyproject.toml sandbox/local-runner/
RUN uv sync --frozen --no-dev --no-install-workspace --package algovio-api

COPY packages/ packages/
COPY services/api/ services/api/
COPY content/ content/
RUN uv sync --frozen --no-dev --package algovio-api

COPY infrastructure/docker/api-entrypoint.sh /usr/local/bin/api-entrypoint.sh
RUN chmod +x /usr/local/bin/api-entrypoint.sh

RUN groupadd --gid 10001 algovio \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin algovio
USER 10001:10001

# alembic.ini lives here and resolves `script_location` relative to the cwd.
WORKDIR /app/services/api

EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/api-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
