"""Settings parsing.

The list-typed fields are the fragile ones: pydantic-settings decodes complex
types from the environment as JSON *before* any validator runs, so a plain
comma-separated value — the form used in `.env.example` and docker-compose.yml
— has to be opted out of that decoding explicitly.
"""

from __future__ import annotations

import pytest

from app.config import Settings


def test_cors_origins_accepts_a_comma_separated_env_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The form every deployment actually sets."""
    monkeypatch.setenv("API_CORS_ORIGINS", "http://localhost:3000,https://algov.io")

    assert Settings(_env_file=None).api_cors_origins == [
        "http://localhost:3000",
        "https://algov.io",
    ]


def test_cors_origins_accepts_a_single_env_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """One origin is not JSON either — this is the value shipped in `.env.example`."""
    monkeypatch.setenv("API_CORS_ORIGINS", "http://localhost:3000")

    assert Settings(_env_file=None).api_cors_origins == ["http://localhost:3000"]


def test_cors_origins_falls_back_to_the_default_when_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("API_CORS_ORIGINS", raising=False)

    assert Settings(_env_file=None).api_cors_origins == ["http://localhost:3000"]
