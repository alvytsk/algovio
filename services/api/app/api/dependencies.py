"""FastAPI dependencies.

Wiring only: each dependency assembles a service from a session and the
application-scoped singletons. No business logic lives here.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.infrastructure.database.session import session_scope
from app.infrastructure.redis.events import ExecutionEventBus
from app.infrastructure.storage.s3 import TestBundleStore
from app.modules.executions.repository import ExecutionRepository, OutboxRepository
from app.modules.problems.repository import ProblemRepository
from app.modules.problems.service import ProblemService
from app.modules.submissions.repository import SubmissionRepository
from app.modules.submissions.service import SubmissionService


async def get_session() -> AsyncIterator[AsyncSession]:
    """One transaction per request, committed if the handler returns."""
    async with session_scope() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_app_settings() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_event_bus(request: Request) -> ExecutionEventBus:
    bus: ExecutionEventBus = request.app.state.event_bus
    return bus


EventBusDep = Annotated[ExecutionEventBus, Depends(get_event_bus)]


def get_bundle_store(request: Request) -> TestBundleStore:
    store: TestBundleStore = request.app.state.bundle_store
    return store


BundleStoreDep = Annotated[TestBundleStore, Depends(get_bundle_store)]


def get_problem_service(session: SessionDep) -> ProblemService:
    return ProblemService(ProblemRepository(session))


ProblemServiceDep = Annotated[ProblemService, Depends(get_problem_service)]


def get_submission_service(session: SessionDep) -> SubmissionService:
    return SubmissionService(
        session,
        SubmissionRepository(session),
        ProblemRepository(session),
        ExecutionRepository(session),
        OutboxRepository(session),
    )


SubmissionServiceDep = Annotated[SubmissionService, Depends(get_submission_service)]
