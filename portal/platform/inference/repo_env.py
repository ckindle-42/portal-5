"""Repo ``.env`` lookup: this checkout first, then the primary checkout of a worktree."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _primary_root() -> Path | None:
    """The checkout that owns this worktree's ``.git`` (a lane worktree carries no ``.env``)."""
    try:
        result = subprocess.run(
            ["git", "-C", str(_REPO_ROOT), "rev-parse", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    discovered = result.stdout.strip()
    if result.returncode != 0 or not discovered:
        return None
    common = Path(discovered)
    return (common if common.is_absolute() else _REPO_ROOT / common).resolve().parent


def env_files() -> list[Path]:
    """The checkout's own ``.env`` first, then the primary checkout's."""
    files = [_REPO_ROOT / ".env"]
    primary = _primary_root()
    if primary is not None and primary != _REPO_ROOT:
        files.append(primary / ".env")
    return files


def env_value(name: str, default: str = "") -> str:
    """``name`` from the environment, else from a repo ``.env``. Never printed."""
    value = os.environ.get(name)
    if value:
        return value
    for env_file in env_files():
        if not env_file.is_file():
            continue
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith(f"{name}="):
                found = line.partition("=")[2].strip().strip("\"'")
                if found:
                    return found
    return default
