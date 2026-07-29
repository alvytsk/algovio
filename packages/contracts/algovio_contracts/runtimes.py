"""Runtime identifiers and the resource floors they require.

A floor is a property of the runtime, not of the language: V8 reserves a large
virtual address space at start-up, so a Node runtime given too small a budget
hangs rather than failing. Keyed by exact runtime id so a typo or a new engine
cannot silently inherit "no floor".
"""

from typing import Final

RUNTIME_MIN_MEMORY_BYTES: Final[dict[str, int]] = {
    "python-3.13-v1": 0,
    "node-24-v1": 192 * 1024 * 1024,
}
"""Smallest memory budget each runtime can be given.

Below its floor V8 cannot reserve its address space and the process hangs, so
this is enforced when content is loaded rather than discovered as a timeout.
"""
