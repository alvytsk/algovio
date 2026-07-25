"""Choosing a sandbox backend.

This module is the only place in the dispatcher that names a concrete backend.
Everything else programs against :class:`algovio_contracts.SandboxBackend`, so
adding the Firecracker backend means adding a branch here and nothing else.
"""

from __future__ import annotations

import logging

from algovio_contracts import SandboxBackend
from app.config import Settings

logger = logging.getLogger(__name__)


def build_sandbox_backend(settings: Settings) -> SandboxBackend:
    if settings.sandbox_backend == "local":
        # Imported lazily so the dispatcher does not depend on a specific
        # backend at import time.
        from local_runner.backend import LocalSandboxBackend

        logger.warning(
            "using the LOCAL sandbox backend (spool=%s). "
            "This is a development-only sandbox and is NOT a production "
            "security boundary — see docs/security-boundaries.md",
            settings.sandbox_spool_dir,
        )
        return LocalSandboxBackend(settings.sandbox_spool_dir)

    raise ValueError(f"unknown sandbox backend: {settings.sandbox_backend}")
