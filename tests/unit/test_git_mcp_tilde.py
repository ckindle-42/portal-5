"""git-mcp '~' resolution: tilde paths expand, placeholder homes get the verbatim hint.

Regression for the 2026-12-01 QAT full run (results/qat/release_full_cf02c975b_20261201,
row s5-platform-introspection-and-git): the model substituted '/home/user' for '~' in
git_status/git_log and the bare git error gave no clue that '~' was expected.
"""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from portal.modules.orchestration.mcp import git_mcp


@pytest.fixture(autouse=True)
def _scratch_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """'~' must expand into a scratch home; ALLOW_ROOT must not narrow it."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GIT_MCP_ALLOW_ROOT", raising=False)


def _repo(tmp_path: Path) -> Path:
    """Throwaway git checkout under the scratch home, reachable as '~/repos/scratch'."""
    repo = tmp_path / "home" / "repos" / "scratch"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    return repo


def test_tilde_repo_path_expands_to_the_scratch_home(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    assert git_mcp._resolve_repo("~/repos/scratch") == repo.resolve()


def test_git_status_accepts_a_tilde_path(tmp_path: Path) -> None:
    _repo(tmp_path)
    result = asyncio.run(git_mcp.git_status("~/repos/scratch"))
    assert result["success"] is True
    assert result["data"].startswith("##")


def test_missing_placeholder_home_returns_the_verbatim_hint() -> None:
    for parts in (
        ("/", "home", "user", "AI_Output", "qat_scratch_repo"),
        ("/", "root", "AI_Output", "qat_scratch_repo"),
    ):
        missing = str(Path(*parts))
        with pytest.raises(ValueError, match="pass it verbatim") as excinfo:
            git_mcp._resolve_repo(missing)
        assert "do not substitute" in str(excinfo.value)


def test_git_status_reports_the_hint_for_a_placeholder_path() -> None:
    missing = str(Path("/", "home", "user", "AI_Output", "qat_scratch_repo"))
    result = asyncio.run(git_mcp.git_status(missing))
    assert result["success"] is False
    assert "pass it verbatim" in result["error"]
    assert "do not substitute" in result["error"]


def test_missing_non_placeholder_path_still_resolves(tmp_path: Path) -> None:
    missing = tmp_path / "elsewhere" / "missing"
    assert git_mcp._resolve_repo(str(missing)) == missing.resolve()


def test_unreadable_placeholder_home_still_returns_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    """Linux CI has /root mode 0700, so Path.exists() raises PermissionError."""

    def _deny(_self: Path) -> bool:
        raise PermissionError(13, "Permission denied", str(_self))

    monkeypatch.setattr(Path, "exists", _deny)
    missing = str(Path("/", "root", "AI_Output", "qat_scratch_repo"))
    with pytest.raises(ValueError, match="pass it verbatim") as excinfo:
        git_mcp._resolve_repo(missing)
    assert "do not substitute" in str(excinfo.value)
