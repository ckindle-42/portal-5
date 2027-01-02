"""Resolve the `uv` executable by path, never by name.

`uv` installs to `~/.local/bin`, which is on an interactive shell's PATH and absent
from a launchd agent's. A subprocess spawned with a bare ``"uv"`` therefore works
every time it is run by hand and dies with ``FileNotFoundError: 'uv'`` the first
time a host job runs it unattended — which is how `com.portal5.image-update` failed
on 2027-01-01 (`image_security_update.py` -> `security_autoupdate._main_worktree`).

Call :func:`uv_path` wherever a command is built, and pass the result as argv[0].
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

__all__ = ["find_uv", "uv_path", "uv_argv"]

# Where uv puts itself, in the order uv's own installer prefers.
_FALLBACKS = (
    Path.home() / ".local" / "bin" / "uv",
    Path.home() / ".cargo" / "bin" / "uv",
    Path("/opt/homebrew/bin/uv"),
    Path("/usr/local/bin/uv"),
)


def find_uv() -> str | None:
    """Absolute path to `uv`, or None when this host genuinely has none.

    PATH first, so an operator's chosen uv wins; then the standard install
    locations, so an unattended job still finds one. Use this where the caller
    must tell "no uv installed" from "uv not on PATH" — a bare `shutil.which`
    cannot, and reports a perfectly good uv as missing under launchd.
    """
    found = shutil.which("uv")
    if found:
        return found
    env_home = os.environ.get("HOME")
    candidates = list(_FALLBACKS)
    if env_home:
        candidates.insert(0, Path(env_home) / ".local" / "bin" / "uv")
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def uv_path() -> str:
    """Absolute path to `uv`, or the bare name when the host has none.

    The bare-name fallback keeps the resulting error about the missing tool
    rather than about this resolver.
    """
    return find_uv() or "uv"


def uv_argv(*args: str) -> list[str]:
    """`[uv_path(), *args]` — for the common `uv_argv("run", "python", ...)` case."""
    return [uv_path(), *args]
