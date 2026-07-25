"""Liveness and readiness."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from algovio_contracts import ContractModel
from app.api.dependencies import SessionDep
from app.modules.executions.repository import OutboxRepository

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


class HealthResponse(ContractModel):
    status: Literal["ok", "degraded"]
    service: str = "algovio-api"
    database: Literal["ok", "unreachable"]
    outbox_pending: int | None = None
    """Undelivered outbox events. A number that keeps climbing means the
    dispatcher's relay is not running — submissions will be accepted and never
    executed. Null when the database is unreachable."""


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health",
    responses={503: {"description": "A required dependency is unreachable"}},
)
async def health(session: SessionDep, response: Response) -> HealthResponse:
    """Report whether the API can serve traffic.

    The database check is not cosmetic: compose gates the dispatcher on this
    endpoint, and an API that cannot reach PostgreSQL cannot accept a
    submission.
    """
    try:
        await session.execute(text("SELECT 1"))
        database: Literal["ok", "unreachable"] = "ok"
    except Exception:  # any driver error means "not ready"
        logger.warning("health check could not reach the database", exc_info=True)
        database = "unreachable"

    if database != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="degraded", database=database)

    return HealthResponse(
        status="ok",
        database=database,
        outbox_pending=await OutboxRepository(session).count_unpublished(),
    )
