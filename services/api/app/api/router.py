"""The versioned API surface.

Everything the frontend uses lives under `/api/v1`. Version the *URL*, not
individual payloads: it is the only thing a browser cache, a proxy log and a
bug report all agree on.
"""

from fastapi import APIRouter

from app.modules.health.router import router as health_router
from app.modules.problems.router import router as problems_router
from app.modules.submissions.router import router as submissions_router

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(health_router)
api_v1.include_router(problems_router)
api_v1.include_router(submissions_router)

__all__ = ["api_v1"]
