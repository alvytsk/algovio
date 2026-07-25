"""HTTP schemas for the submissions module."""

from __future__ import annotations

from pydantic import Field

from algovio_contracts import Language, SubmissionAccepted, SubmissionDetail, SubmissionSummary
from algovio_contracts._base import ContractModel

MAX_SOURCE_CODE_BYTES = 64 * 1024


class SubmissionRequest(ContractModel):
    """Everything a client is allowed to send.

    Note what is *absent*: no shell command, no executable path, no image, no
    environment, no test bundle reference and no resource limits. All of those
    are derived server-side from the published problem version — a client that
    could name its own limits could also grant itself unlimited ones.
    """

    source_code: str = Field(min_length=1, max_length=MAX_SOURCE_CODE_BYTES)
    language: Language = Language.PYTHON


__all__ = [
    "MAX_SOURCE_CODE_BYTES",
    "Language",
    "SubmissionAccepted",
    "SubmissionDetail",
    "SubmissionRequest",
    "SubmissionSummary",
]
