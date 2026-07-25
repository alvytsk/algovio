"""Test harnesses.

Each harness is a **standalone stdlib-only script** that the executor copies
into the sandbox workspace. They are deliberately not importable modules of
this package: the sandbox has no access to ``local_runner`` and must not need
it.
"""
