"""Application settings.

One settings object for the whole modular monolith, including the dispatcher —
they are the same deployment unit with two entrypoints, so a second settings
class would only be a way for them to disagree.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


def _split_csv(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return value
    return [item.strip() for item in value.split(",") if item.strip()]


# `NoDecode` is what makes the comma-separated form work. Without it
# pydantic-settings JSON-decodes environment values for every complex type
# before validation runs, so `API_CORS_ORIGINS=http://localhost:3000` fails to
# parse and `_split_csv` is never reached.
CsvList = Annotated[list[str], NoDecode, BeforeValidator(_split_csv)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"

    # --- database ----------------------------------------------------------
    database_url: str = "postgresql+asyncpg://algovio:algovio@localhost:5432/algovio"
    database_sync_url: str = "postgresql+psycopg://algovio:algovio@localhost:5432/algovio"
    database_echo: bool = False

    # --- redis / queue -----------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # --- object storage (Garage, S3-compatible) ----------------------------
    s3_endpoint_url: str = "http://localhost:3900"
    s3_region: str = "garage"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_bucket: str = "algovio-content"

    # --- http --------------------------------------------------------------
    api_cors_origins: CsvList = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- sandbox -----------------------------------------------------------
    sandbox_backend: Literal["local"] = "local"
    """Which :class:`SandboxBackend` implementation the dispatcher uses. The
    only value today; ``firecracker`` will join it without any caller change."""

    sandbox_spool_dir: Path = Path("/spool")
    sandbox_runtime_id: str = "python-3.13-v1"

    # --- outbox relay ------------------------------------------------------
    outbox_poll_interval_ms: int = 200
    outbox_batch_size: int = 50
    outbox_max_attempts: int = 5

    # --- sse ---------------------------------------------------------------
    sse_heartbeat_seconds: float = 15.0
    sse_poll_interval_ms: int = 250
    """The stream is woken by Redis pub/sub but also re-reads the database at
    this interval, so a dropped message delays an update instead of losing it."""

    sse_max_duration_seconds: float = 300.0

    # --- content -----------------------------------------------------------
    content_dir: Path = REPO_ROOT / "content" / "problems"


@lru_cache
def get_settings() -> Settings:
    return Settings()
