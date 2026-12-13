"""Dependency drift + currency gates (TASK_VL_RUNTIME_LANDING_V4 P7.3 / P7.4).

P7.3 — venv-vs-lock drift: the check that would have caught the situation this
task exists to fix (a hand-patched VL-capable venv the committed lock did not
describe, one `uv sync` away from destruction). More important than currency.

P7.4 — no upper bound in pyproject without a receipt comment.

Both are offline: `uv sync --check --frozen` resolves nothing (the lock is
frozen), it only diffs the lock against the installed environment.
"""

from __future__ import annotations

import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not on PATH")
@pytest.mark.skipif(
    not (_ROOT / ".venv").is_dir(), reason="no project .venv (CI installs with pip)"
)
def test_venv_matches_lock():
    r = subprocess.run(
        ["uv", "sync", "--all-extras", "--frozen", "--check"],
        capture_output=True,
        text=True,
        cwd=_ROOT,
        timeout=180,
    )
    assert r.returncode == 0, (
        "project venv diverges from uv.lock — run `uv sync --all-extras` "
        f"after reviewing the diff:\n{r.stdout}\n{r.stderr}"
    )


def test_no_upper_bound_without_a_receipt():
    """Every `<`/`<=`/`==` constraint in pyproject needs a receipt: a comment on
    the same or an immediately preceding line explaining why (a linked issue, a
    reproducing failure, or -- for `==` -- a hard coupling)."""
    lines = (_ROOT / "pyproject.toml").read_text().splitlines()
    data = tomllib.loads((_ROOT / "pyproject.toml").read_text())
    specs: list[str] = list(data["project"].get("dependencies", []))
    for group in data["project"].get("optional-dependencies", {}).values():
        specs.extend(group)

    capped = [s for s in specs if ("<" in s or "==" in s)]
    offenders = []
    for spec in capped:
        name = spec.split(">")[0].split("<")[0].split("==")[0].strip().strip('"')
        # find the line the spec sits on, check it + the 6 lines above for a comment
        idx = next(
            (
                i
                for i, ln in enumerate(lines)
                if name in ln and (">" in ln or "<" in ln or "==" in ln)
            ),
            None,
        )
        if idx is None:
            continue
        window = lines[max(0, idx - 6) : idx + 1]
        if not any(ln.lstrip().startswith("#") for ln in window):
            offenders.append(spec)
    assert not offenders, f"capped/pinned deps without a receipt comment: {offenders}"


def test_standalone_installers_require_safe_starlette():
    paths = (
        "Dockerfile.cad",
        "Dockerfile.mcp",
        "deploy/browser-mcp/Dockerfile",
        "scripts/engine_install_plan.py",
    )
    combined = "\n".join((_ROOT / path).read_text(encoding="utf-8") for path in paths)
    assert "starlette>=0.35.0" not in combined
    assert combined.count("starlette>=1.3.0") == 3
    assert combined.count("starlette>=1.3.1") == 2


def test_cad_image_takes_openscad_from_official_base():
    """Dockerfile.cad takes OpenSCAD from the official openscad/openscad:dev
    arm64 base image, not the openSUSE OBS openscad-nightly apt repo whose
    mirror sync errors repeatedly failed Docker builds."""
    text = (_ROOT / "Dockerfile.cad").read_text(encoding="utf-8")
    assert "FROM openscad/openscad:dev" in text
    assert "download.opensuse.org" not in text
    assert "ENV OPENSCAD_BIN=openscad CAD_OPENSCAD_BACKEND=manifold" in text


def test_lock_pillow_fork_retired_and_floor_holds():
    """The py<3.11 resolution fork is retired: pillow 12.3.0 resolved only for it and
    the fix (13.0.0, 2026-11-19 CRITICAL batch) needs 3.11+, so no fork could ever
    reach the fix. Every locked pillow entry must satisfy the override floor."""
    import re

    def _key(version: str) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", version))

    pyproject = (_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    lock = tomllib.loads((_ROOT / "uv.lock").read_text(encoding="utf-8"))

    assert 'requires-python = ">=3.11.5"' in pyproject
    assert lock["requires-python"] == ">=3.11.5"
    pillows = [pkg for pkg in lock["package"] if pkg["name"] == "pillow"]
    assert pillows, "no pillow entry in uv.lock"
    offending = [pkg["version"] for pkg in pillows if _key(pkg["version"]) < (13, 0, 0)]
    assert not offending, f"locked pillow below the >=13.0.0 override floor: {offending}"
