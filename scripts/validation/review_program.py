"""Validation for the Bully / Crogl review program's derived state."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from portal.platform.uv_tool import uv_argv

from ._shared import REPO_ROOT
from .registry import register

DATA_ROOT = Path(os.environ.get("PORTAL_DATA_ROOT", str(Path.home() / "AI_Output" / "portal-data")))


@register(
    "review_program",
    "HO. review program state is derived and current",
    order=204,
)
def check_review_program() -> tuple[str, str, list[dict[str, str]]]:
    """Require the derived review state to match the latest census and records."""
    test_dirs = [
        rel
        for rel in ("tests/security/review", "tests/security/review_eval")
        if any((REPO_ROOT / rel).glob("test_*.py"))
    ]
    command = uv_argv("run", "python", "scripts/bully_review_state.py", "--check")
    census_dir = DATA_ROOT / "reports" / "bully_review"
    has_census = any(census_dir.glob("census_*.json"))

    test_output = "retired (no test files under tests/security/review{,_eval})"
    if test_dirs:
        test_command = uv_argv("run", "pytest", *test_dirs, "-q")
        try:
            tests = subprocess.run(
                test_command,
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=600,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            detail = f"could not run {' '.join(test_command)}: {exc}"
            return (
                "FAIL",
                detail,
                [{"name": "review product and scorer tests", "status": "FAIL", "detail": detail}],
            )
        test_output = "\n".join(
            part.strip() for part in (tests.stdout, tests.stderr) if part.strip()
        )
        if tests.returncode != 0:
            detail = f"`{' '.join(test_command)}` exited {tests.returncode}"
            if test_output:
                detail = f"{detail}. Test output: {test_output}"
            return (
                "FAIL",
                detail,
                [{"name": "review product and scorer tests", "status": "FAIL", "detail": detail}],
            )

    try:
        result = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        detail = f"could not run {' '.join(command)}: {exc}"
        return (
            "FAIL",
            detail,
            [{"name": "derived review state", "status": "FAIL", "detail": detail}],
        )

    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    if result.returncode == 0:
        detail = "review product/scorer tests pass and derived review state is current"
        return (
            "PASS",
            detail,
            [
                {
                    "name": "review product and scorer tests",
                    "status": "PASS",
                    "detail": test_output,
                },
                {"name": "derived review state", "status": "PASS", "detail": output},
            ],
        )

    if not has_census:
        guidance = "no census exists; run `uv run python scripts/bully_review_defect_census.py --out ${PORTAL_DATA_ROOT}/reports/bully_review`"
    else:
        guidance = "state is absent or stale; run `uv run python scripts/bully_review_state.py --write` after the census"
    detail = f"`{' '.join(command)}` exited {result.returncode}; {guidance}"
    if output:
        detail = f"{detail}. Checker output: {output}"
    return "FAIL", detail, [{"name": "derived review state", "status": "FAIL", "detail": detail}]
