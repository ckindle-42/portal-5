#!/usr/bin/env python3
"""Weekly full rebuild: fresh base images, every Portal image rebuilt, stack down/up.

The daily image job only re-pulls Open WebUI / SearXNG when an advisory names
them, and ``./launch.sh rebuild`` reuses cached layers, so
OS-package fixes in the python/debian base images never land on their own. This
closes that gap once a week, after the Sunday security-update job has committed
any pinned-image/dependency bumps:

1. Empty the build cache, then ``compose build --pull`` one service at a time, fresh bases.
2. ``compose pull --ignore-buildable`` — refresh pulled images (pinned tags are
   a no-op; floating tags move) — except Open WebUI, see 4.
3. ``./launch.sh down`` + ``./launch.sh up`` — only if 1 and 2 succeeded, so a
   failed build never takes the running stack down.
4. Open WebUI's pinned release, if not yet running, via
   ``image_security_update.owui_update`` (data backup + health gate + rollback) —
   never by the bulk pull/up.
5. Rebuild the DinD sandbox images (pwsh, data) and load them, as ``rebuild`` does.
6. Health-gate the pipeline, prune dangling images (only on success, so a
   broken upgrade can be rolled back), push a summary.

Runs from launchd (``deploy/launchd/com.portal5.weekly-rebuild.plist``).
``--dry-run`` prints the plan. Defers while a WFE/UAT/bench run is in flight.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.check_updates import _pushover  # noqa: E402
from scripts.engine_autoupdate import busy, log  # noqa: E402
from scripts.image_security_update import owui_update  # noqa: E402

COMPOSE = REPO / "deploy" / "portal-5" / "docker-compose.yml"
DOCKER = shutil.which("docker") or "/usr/local/bin/docker"
PIPELINE_HEALTH = "http://localhost:9099/health"
#: Free space each image build must start with.
MIN_FREE_GB = 40


def _failure_tail(output: str, max_chars: int = 8000) -> str:
    """Keep enough build output to include the failing step's stderr before BuildKit's footer."""
    text = output.strip()
    if len(text) <= max_chars:
        return text
    return text[-max_chars:]


def _run(
    cmd: list[str], timeout: int, input_: str | None = None
) -> subprocess.CompletedProcess[str]:
    log("$ " + " ".join(cmd))
    r = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=REPO,
        input=input_ if input_ is not None else "",  # EOF for launch.sh prompts
    )
    if r.returncode != 0:
        log(f"  rc={r.returncode}\n{_failure_tail((r.stdout or '') + (r.stderr or ''))}")
    return r


def _compose(*args: str, timeout: int = 900) -> subprocess.CompletedProcess[str]:
    return _run([DOCKER, "compose", "-f", str(COMPOSE), *args], timeout)


def _is_buildkit_wrapper(line: str) -> bool:
    return bool(
        re.match(
            r"^(?:target\s+\S+:\s+failed to solve:|View build details:|-{4,}|^\d+\s*\|)",
            line,
            re.I,
        )
    )


def _failure_details(result: subprocess.CompletedProcess[str], fallback: str) -> str:
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [
        line
        for line in lines
        if re.search(
            r"error|failed|denied|invalid|not found|requires .* which is not installed|has requirement .* but you have",
            line,
            re.I,
        )
    ]
    target = fallback
    for line in errors:
        match = re.search(
            r"\b(?:ERROR\s+\[|target\s+)([a-z0-9][a-z0-9_-]*)(?:\s+(?:internal|stage|[0-9])|:)",
            line,
            re.I,
        )
        if match:
            target = match.group(1)
    if target == fallback and errors:
        last_error = lines.index(errors[-1])
        for line in reversed(lines[: last_error + 1]):
            match = re.search(r"\[([a-z0-9][a-z0-9_-]*)\s+(?:internal|stage|[0-9])", line, re.I)
            if match:
                target = match.group(1)
                break
    real_errors = [line for line in errors if not _is_buildkit_wrapper(line)]
    tail_lines = real_errors[-4:] if real_errors else (errors[-2:] if errors else lines[-3:])
    detail = " | ".join(tail_lines) if tail_lines else f"exit {result.returncode} without output"
    return f"target {target}; error: {detail[:500]}"


def _build_args() -> list[str]:
    """The provenance args ``./launch.sh rebuild`` passes. Without them every image reports
    build_sha "unknown" and the WFE harness refuses to trust the deployed build (2026-10-18:
    this job ran mid-program and blanked every service's /health build_sha)."""
    sha = _run(["git", "-C", str(REPO), "rev-parse", "HEAD"], 30).stdout.strip() or "unknown"
    dirty = _run(["git", "-C", str(REPO), "status", "--porcelain", "--", "portal"], 30).stdout
    n = len([ln for ln in dirty.splitlines() if ln.strip()])
    return ["--build-arg", f"PORTAL_BUILD_SHA={sha}", "--build-arg", f"PORTAL_BUILD_DIRTY={n}"]


def _build_images() -> subprocess.CompletedProcess[str]:
    """Fresh images, one at a time. Built together, the MCP images each unpack a private copy
    of their shared ~8 GB base, which filled the drive on 2026-12-18. The cache is emptied
    first, so nothing stale is reused and the images still share their new layers."""
    config = _compose("config", "--format", "json", timeout=120)
    if config.returncode != 0:
        return config
    services = [n for n, spec in json.loads(config.stdout)["services"].items() if "build" in spec]
    result = _run([DOCKER, "builder", "prune", "-af"], 1800)
    for service in sorted(services):
        if result.returncode != 0:
            break
        if (free := shutil.disk_usage(Path.home()).free / 2**30) < MIN_FREE_GB:
            return subprocess.CompletedProcess(
                ["build", service],
                1,
                "",
                f"error: {free:.0f} GB free, {MIN_FREE_GB} GB needed to build {service}",
            )
        result = _compose(
            "build", "--progress=plain", "--pull", *_build_args(), service, timeout=7200
        )
    return result


def _pull_services() -> list[str]:
    """Every active-profile service except Open WebUI (updated by ``owui_update``)."""
    r = _compose("config", "--services", timeout=120)
    # An empty list would make `compose pull` take every service, Open WebUI included.
    return [s for s in r.stdout.split() if s != "open-webui"] if r.returncode == 0 else []


def _backends_checked() -> bool:
    try:
        with urllib.request.urlopen(PIPELINE_HEALTH, timeout=5) as resp:  # noqa: S310 - localhost
            if resp.status != 200:
                return False
            body = json.loads(resp.read().decode())
    except Exception:  # noqa: BLE001 - still starting
        return False
    return bool(body.get("backends_checked"))


def _pipeline_healthy(timeout_s: int = 600) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if _backends_checked():
            return True
        time.sleep(10)
    return False


def _sandbox_images() -> bool:
    """Same images ``./launch.sh rebuild`` builds and loads into DinD."""
    ok = (
        _run(
            [
                DOCKER,
                "build",
                "--pull",
                "--no-cache",  # a cached apt layer hides new security updates
                "-t",
                "portal5-pwsh:latest",
                "-f",
                str(REPO / "Dockerfile.pwsh"),
                str(REPO),
            ],
            3600,
        ).returncode
        == 0
    )
    data = (
        "FROM python:3.11-slim\n"
        "RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*\n"
        "RUN pip install --no-cache-dir --upgrade pip setuptools wheel \\\n"
        "    && pip install --no-cache-dir pandas openpyxl pytest\n"
    )
    ok &= (
        _run(
            [DOCKER, "build", "--pull", "--no-cache", "-t", "portal5-sandbox-data:latest", "-"],
            1800,
            data,
        ).returncode
        == 0
    )
    for img in ("portal5-pwsh:latest", "portal5-sandbox-data:latest"):
        save = subprocess.Popen([DOCKER, "save", img], stdout=subprocess.PIPE)
        load = subprocess.run(
            [DOCKER, "exec", "-i", "portal5-dind", "docker", "load"],
            stdin=save.stdout,
            capture_output=True,
            text=True,
            timeout=1800,
        )
        save.wait()
        if load.returncode != 0 or save.returncode != 0:
            log(f"  dind load {img} failed: {load.stderr[-400:]}")
            ok = False
    return ok


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    if (who := busy()) is not None:
        log(f"deferring: a sweep is running ({who})")
        _pushover("Weekly rebuild", f"deferred — {who} in flight", high=False)
        return 0
    if dry_run:
        log(
            "[dry-run] builder prune; compose build --pull per service; compose pull --ignore-buildable (minus open-webui); "
            "launch.sh down; launch.sh up; guarded open-webui update; DinD sandbox images; "
            "health gate; image prune"
        )
        return 0

    t0 = time.monotonic()
    build = _build_images()
    if build.returncode != 0:
        detail = _failure_details(build, "compose build")
        _pushover(
            "Weekly rebuild FAILED", f"image build failed — {detail}; stack left running", high=True
        )
        return 1
    services = _pull_services()
    pull = _compose("pull", "--ignore-buildable", *services, timeout=3600) if services else None
    if pull is None or pull.returncode:
        detail = (
            _failure_details(pull, "compose pull")
            if pull
            else "target compose pull; no services resolved"
        )
        _pushover(
            "Weekly rebuild FAILED", f"image pull failed — {detail}; stack left running", high=True
        )
        return 1

    _run(["bash", "./launch.sh", "down"], 900)
    up = _run(["bash", "./launch.sh", "up"], 3600)
    healthy = _pipeline_healthy()
    owui_ok, owui_msg = owui_update() if healthy else (False, "open-webui: skipped")
    log(owui_msg)
    sandbox = _sandbox_images() if healthy else False
    ok = up.returncode == 0 and healthy and sandbox and owui_ok
    if ok:  # a failed up keeps the previous (now dangling) images for rollback
        _run([DOCKER, "image", "prune", "-f"], 600)

    mins = (time.monotonic() - t0) / 60
    msg = (
        f"{'OK' if ok else 'PROBLEM'} in {mins:.0f} min — up rc={up.returncode}, "
        f"pipeline {'healthy' if healthy else 'NOT healthy'}, sandbox images {'ok' if sandbox else 'FAILED'}; "
        + owui_msg
    )
    log(msg)
    _pushover("Weekly rebuild" + ("" if ok else " NEEDS ATTENTION"), msg, high=not ok)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
