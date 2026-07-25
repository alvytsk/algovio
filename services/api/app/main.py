"""FastAPI application factory.

Algovio's backend is a **modular monolith**: one process, one database, one
deployment, with hard module boundaries inside it. The dispatcher is a second
entrypoint into the same codebase, not a separate service. See ADR-0001.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import register_error_handlers
from app.api.router import api_v1
from app.config import Settings, get_settings
from app.infrastructure.database.session import dispose_engine
from app.infrastructure.redis.events import ExecutionEventBus, InMemoryEventBus, RedisEventBus
from app.infrastructure.storage.s3 import ObjectStorage, TestBundleStore

logger = logging.getLogger(__name__)

DESCRIPTION = """
Algovio — practise algorithmic interview problems with a real execution
pipeline.

**Master patterns. Explain solutions. Pass interviews.**

User code never runs inside this process. A submission is written to
PostgreSQL together with a transactional outbox event; the dispatcher relays it
to a sandbox, and the result comes back over SSE.
"""


def build_event_bus(settings: Settings) -> ExecutionEventBus:
    """Redis when configured, otherwise poll-only.

    The SSE stream treats the bus purely as a wake-up signal, so running
    without Redis is a latency choice, not a correctness one — which is what
    makes the test suite able to skip it.
    """
    if not settings.redis_url:
        logger.warning("no redis_url configured; SSE streams will poll the database")
        return InMemoryEventBus()
    return RedisEventBus(settings.redis_url)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)-7s [api] %(name)s: %(message)s",
    )
    app.state.settings = settings
    app.state.event_bus = build_event_bus(settings)
    app.state.bundle_store = TestBundleStore(ObjectStorage(settings))
    logger.info("algovio api starting (environment=%s)", settings.environment)
    try:
        yield
    finally:
        await app.state.event_bus.close()
        await dispose_engine()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Algovio API",
        version="0.1.0",
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    if settings.api_cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.api_cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )

    register_error_handlers(app)
    app.include_router(api_v1)
    return app


app = create_app()
