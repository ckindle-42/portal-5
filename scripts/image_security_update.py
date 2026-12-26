#!/usr/bin/env python3
"""Keep compose images current — Open WebUI follows the latest stable release.

Open WebUI runs the locally built ``portal5-open-webui:<release>-hardened`` image
(``deploy/portal-5/Dockerfile.openwebui``: the pinned upstream release plus patched
wheels) and is pinned by the ``OPENWEBUI_VERSION`` build arg in
``deploy/portal-5/docker-compose.yml``. This module is the ONLY route that moves
it: compose sets ``pull_policy: never`` and ``launch.sh up`` / ``weekly_rebuild.py``
leave it out of their pulls and call :func:`owui_update` instead. The daily run
adopts the newest stable upstream release through the same gated path as
``--bump [TAG]``; after a healthy swap it lands both pins through origin/main:

  1. rebuild the image from the new upstream base; tag the running image
     ``:rollback`` (survives ``image prune``) and abort without touching the
     container if that tag fails; otherwise stop Open WebUI and tar ``webui.db``
     + ``vector_db`` to ``~/.portal5/backups`` — its DB migrations are one-way,
     so the data must be restorable too;
  2. recreate on the new build, wait for health, and settle a real async chat turn through
     the QAT client;
  3. on either gate failure restore the data and the previous compose pin, re-tag
     ``:rollback`` onto the previous image name, and stop the container if any
     rollback step fails. Record the rejected revision and alert. On success,
     update the main checkout pin only after both gates pass.

2026-10-11: an unguarded pull of v0.12.0 crash-looped on a migration against a
legacy column default in our DB; nothing could roll it back.

SearXNG (floating ``:latest``) is re-pulled when ``check_updates.check_images``
finds an advisory newer than the local build. Pinned infra images (Grafana,
Prometheus) are ``security_autoupdate``'s.

Runs daily from launchd; ``--dry-run`` reports without touching containers, ``--chat-gate``
checks the live async chat path without swapping the image, and WFE/UAT/bench runs defer.
State: ~/.portal5/image_update.json.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.check_updates import _pushover, check_images  # noqa: E402
from scripts.engine_autoupdate import busy, log  # noqa: E402
from scripts.security_autoupdate import _main_worktree, _sh  # noqa: E402

COMPOSE = REPO / "deploy" / "portal-5" / "docker-compose.yml"
DOCKER = shutil.which("docker") or "/usr/local/bin/docker"
SERVICES = {"searxng/searxng": "searxng"}  # re-pulled when an advisory is newer than the build
OWUI_IMAGE_PREFIX = "portal5-open-webui"  # locally built from Dockerfile.openwebui
OWUI_RELEASE = "v0.14.0"  # fallback if the compose pin cannot be read
OWUI_IMAGE = f"{OWUI_IMAGE_PREFIX}:{OWUI_RELEASE}-hardened"
OWUI_ROLLBACK = f"{OWUI_IMAGE_PREFIX}:rollback"
OWUI_RELEASES = "https://api.github.com/repos/open-webui/open-webui/releases/latest"
OWUI_SVC = "open-webui"
OWUI_CONTAINER = "portal5-open-webui"
OWUI_DATA = "/app/backend/data"
BACKUPS = Path.home() / ".portal5" / "backups"
STATE = Path.home() / ".portal5" / "image_update.json"
KEEP_BACKUPS = 3


def _docker(*args: str, timeout: int = 900) -> subprocess.CompletedProcess[str]:
    return subprocess.run([DOCKER, *args], capture_output=True, text=True, timeout=timeout)


def _compose(*args: str, timeout: int = 900) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [DOCKER, "compose", "-f", str(COMPOSE), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=COMPOSE.parent,
    )


def _healthy(service: str) -> bool:
    """Running and, where the service has a healthcheck, healthy — a crash-looping
    container (e.g. a failed DB migration) is briefly "running" between restarts."""
    r = _compose("ps", "--format", "json", service, timeout=60)
    try:
        st = json.loads(r.stdout.strip().splitlines()[0])
    except (IndexError, ValueError):
        return False
    return st.get("State") == "running" and st.get("Health") in ("healthy", "")


def _wait_healthy(service: str, timeout_s: int) -> bool:
    deadline = time.monotonic() + timeout_s
    while not (ok := _healthy(service)) and time.monotonic() < deadline:
        time.sleep(5)
    return ok


def _async_chat_gate() -> tuple[bool, str]:
    try:
        from live.qat.config import Settings
        from live.qat.owui_client import OWUIClient

        receipt = OWUIClient(Settings.load()).run_update_chat_gate()
    except Exception as exc:
        return False, f"async chat gate failed: {type(exc).__name__}: {exc}"
    return True, f"async chat gate passed: {json.dumps(receipt, sort_keys=True)}"


def _load() -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}
    return data


def _save(state: dict[str, Any]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1))


# ── SearXNG: advisory-driven re-pull ─────────────────────────────────────────
def floating(dry_run: bool) -> None:
    rep = check_images()
    stale = [SERVICES[r] for r in rep.stale_images if r in SERVICES]
    if not stale:
        log("searxng: no advisory newer than the local build")
    for svc in stale:
        if dry_run:
            log(f"[dry-run] would pull + recreate {svc}")
            continue
        log(f"{svc}: advisory newer than local build — pulling and recreating")
        pull = _compose("pull", svc)
        up = _compose("up", "-d", "--no-deps", svc) if pull.returncode == 0 else pull
        ok = up.returncode == 0 and _wait_healthy(svc, 300)
        msg = f"{svc} updated for security advisory" if ok else f"{svc} update FAILED"
        log(msg + ("" if ok else f"\n{pull.stderr[-400:]}{up.stderr[-400:]}"))
        _pushover("Image security update", msg, high=not ok)


# ── Open WebUI: pinned release behind backup + health gate + rollback ────────
def _compose_text() -> str:
    try:
        return COMPOSE.read_text()
    except OSError:
        return ""


def _service_block(text: str) -> re.Match[str] | None:
    return re.search(r"^  open-webui:\n(.*?)(?=^  \S)", text, re.MULTILINE | re.DOTALL)


def _service_field(text: str, pattern: str, default: str) -> str:
    block = _service_block(text)
    hit = re.search(pattern, block.group(1), re.MULTILINE) if block else None
    return hit.group(1) if hit else default


def _pinned_release(text: str | None = None) -> str:
    """Upstream release pinned by the OPENWEBUI_VERSION build arg."""
    return _service_field(
        _compose_text() if text is None else text,
        r"^\s+OPENWEBUI_VERSION:\s*(\S+)",
        OWUI_RELEASE,
    )


def _pinned_image(text: str | None = None) -> str:
    """Hardened image ref pinned in compose (OWUI_IMAGE when unreadable)."""
    return _service_field(
        _compose_text() if text is None else text, r"^\s+image:\s*(\S+)", OWUI_IMAGE
    )


def _image_ref(release: str) -> str:
    return f"{OWUI_IMAGE_PREFIX}:{release}-hardened"


def _set_pinned(release: str, compose: Path = COMPOSE) -> bool:
    """Rewrite the image tag and the OPENWEBUI_VERSION arg; False when either is absent."""
    try:
        text = compose.read_text()
    except OSError:
        return False
    block = _service_block(text)
    if block is None:
        return False
    if len(re.findall(r"^\s+image:\s*\S+", block.group(1), re.MULTILINE)) != 1:
        return False
    if len(re.findall(r"^\s+OPENWEBUI_VERSION:\s*\S+", block.group(1), re.MULTILINE)) != 1:
        return False
    body, img = re.subn(
        r"^(\s+image:\s*)\S+",
        lambda m: m.group(1) + _image_ref(release),
        block.group(1),
        count=1,
        flags=re.MULTILINE,
    )
    body, arg = re.subn(
        r"^(\s+OPENWEBUI_VERSION:\s*)\S+",
        lambda m: m.group(1) + release,
        body,
        count=1,
        flags=re.MULTILINE,
    )
    if not (img and arg):
        return False
    compose.write_text(text[: block.start(1)] + body + text[block.end(1) :])
    return True


def _set_dockerfile_release(release: str, dockerfile: Path) -> bool:
    try:
        text = dockerfile.read_text()
    except OSError:
        return False
    pattern = r"(?m)^(ARG OPENWEBUI_VERSION=)\S+"
    if len(re.findall(pattern, text)) != 1:
        return False
    updated, count = re.subn(
        pattern,
        lambda match: match.group(1) + release,
        text,
        count=1,
    )
    if count != 1:
        return False
    dockerfile.write_text(updated)
    return True


def _commit_release_pin(work: Path, release: str) -> tuple[bool, str, bool]:
    compose = work / "deploy/portal-5/docker-compose.yml"
    dockerfile = work / "deploy/portal-5/Dockerfile.openwebui"
    if not _set_pinned(release, compose) or not _set_dockerfile_release(release, dockerfile):
        return False, "origin/main Open WebUI release pin anchors were not found", False
    paths = ("deploy/portal-5/docker-compose.yml", "deploy/portal-5/Dockerfile.openwebui")
    added = _sh(["git", "add", "--", *paths], cwd=work)
    if added.returncode:
        return False, "could not stage the Open WebUI release pins", False
    changed = _sh(["git", "diff", "--cached", "--quiet"], cwd=work)
    if changed.returncode == 0:
        return True, "already on origin/main", False
    if changed.returncode != 1:
        return False, "could not inspect staged Open WebUI release pins", False
    committed = _sh(
        ["git", "commit", "-m", f"fix(updates): advance Open WebUI to {release}"],
        cwd=work,
        timeout=1800,
    )
    if committed.returncode:
        detail = (committed.stderr or committed.stdout).strip().splitlines()
        return (
            False,
            "Open WebUI release pin commit failed: "
            + (detail[-1][:240] if detail else "no output"),
            False,
        )
    pushed = _sh(["git", "push", "origin", "HEAD:main"], cwd=work, timeout=1800)
    if pushed.returncode:
        detail = (pushed.stderr or pushed.stdout).strip().splitlines()
        return (
            False,
            "Open WebUI release pin push failed: " + (detail[-1][:240] if detail else "no output"),
            False,
        )
    commit = _sh(["git", "rev-parse", "HEAD"], cwd=work).stdout.strip()
    return True, commit, True


def _land_release(release: str) -> tuple[bool, str, bool]:
    """Commit the successful release pin on origin/main and fast-forward the live checkout."""
    status = _sh(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO)
    branch = _sh(["git", "branch", "--show-current"], cwd=REPO)
    if status.returncode or status.stdout.strip() or branch.stdout.strip() != "main":
        return False, "live checkout is dirty or is not on main; pin was not published", False

    with tempfile.TemporaryDirectory(prefix="portal-openwebui-main-") as tmp:
        work = Path(tmp) / "main"
        if not _main_worktree(work):
            _sh(["git", "worktree", "remove", "--force", str(work)], cwd=REPO)
            return False, "could not create and sync the origin/main merge worktree", False
        published = False
        try:
            ancestor = _sh(["git", "merge-base", "--is-ancestor", "HEAD", "origin/main"], cwd=REPO)
            if ancestor.returncode:
                return False, "live main is not a fast-forward ancestor of origin/main", False
            landed, commit, published = _commit_release_pin(work, release)
            if not landed:
                return False, commit, False
        finally:
            removed = _sh(["git", "worktree", "remove", "--force", str(work)], cwd=REPO)
            if removed.returncode:
                log("open-webui: merge worktree cleanup failed: " + removed.stderr.strip()[-240:])

    pulled = _sh(["git", "pull", "--ff-only", "origin", "main"], cwd=REPO, timeout=1800)
    if pulled.returncode:
        detail = (pulled.stderr or pulled.stdout).strip().splitlines()
        return (
            False,
            "origin/main pin "
            + ("was published" if published else "is ready")
            + "; live checkout fast-forward failed: "
            + (detail[-1][:240] if detail else "no output"),
            published,
        )
    return True, f"release pin synchronized through origin/main ({commit})", published


def _tag_key(tag: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", tag)[:3])


def _latest_release(timeout: int = 10) -> str:
    try:
        req = urllib.request.Request(
            OWUI_RELEASES,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "portal5-image-update"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            release = json.loads(resp.read())
            if release.get("draft") or release.get("prerelease"):
                return ""
            return _release_tag(str(release.get("tag_name") or ""))
    except (OSError, ValueError):
        return ""


def _bump_arg(argv: list[str]) -> str | None:
    """Tag from ``--bump [TAG]``; "" means newest, None means absent."""
    if "--bump" not in argv:
        return None
    nxt = argv[argv.index("--bump") + 1 :] or [""]
    return "" if nxt[0].startswith("-") else nxt[0]


def _release_tag(tag: str) -> str:
    target = tag if tag.startswith("v") else f"v{tag}"
    return target if re.fullmatch(r"v\d+\.\d+\.\d+", target) else ""


def _image_id(ref: str) -> str:
    r = _docker("image", "inspect", ref, "--format", "{{.Id}}", timeout=60)
    return r.stdout.strip() if r.returncode == 0 else ""


def _revision(ref: str) -> str:
    r = _docker(
        "image",
        "inspect",
        ref,
        "--format",
        '{{index .Config.Labels "org.opencontainers.image.revision"}}',
        timeout=60,
    )
    return r.stdout.strip()[:12] if r.returncode == 0 else ""


def _wheels(ref: str) -> str:
    """The image's installed Python packages. Same upstream revision with different
    wheels is a hardening change (Dockerfile.openwebui patches) and must still swap —
    12-07: authlib 1.9.1 sat unapplied because only the revision was compared."""
    r = _docker("run", "--rm", "--entrypoint", "pip", ref, "list", "--format=freeze", timeout=300)
    return r.stdout if r.returncode == 0 else ""


def _data_shell(script: str) -> bool:
    """Run `script` in a throwaway container sharing Open WebUI's volumes (works
    while it is stopped), with the backup dir at /b."""
    BACKUPS.mkdir(parents=True, exist_ok=True)
    r = _docker(
        "run",
        "--rm",
        "--volumes-from",
        OWUI_CONTAINER,
        "-v",
        f"{BACKUPS}:/b",
        "alpine",
        "sh",
        "-c",
        script,
        timeout=1800,
    )
    if r.returncode:
        log(f"  data step failed: {r.stderr[-400:]}")
    return r.returncode == 0


def _backup(name: str) -> bool:
    ok = _data_shell(f"cd {OWUI_DATA} && tar cf /b/{name} webui.db* vector_db")
    for old in sorted(BACKUPS.glob("owui-*.tar"), key=lambda f: f.stat().st_mtime)[:-KEEP_BACKUPS]:
        old.unlink()
    return ok


def _restore(name: str) -> bool:
    return _data_shell(
        f"cd {OWUI_DATA} && rm -rf vector_db webui.db webui.db-wal webui.db-shm && tar xf /b/{name}"
    )


def _revert(previous: str, image: str) -> bool:
    """Put the previous compose pin back and point it at the :rollback image."""
    COMPOSE.write_text(previous)
    return _docker("tag", OWUI_ROLLBACK, image, timeout=60).returncode == 0


def _start_previous(previous: str, image: str) -> str:
    """Re-tag :rollback onto the previous pin and start it. Failed step, or ""."""
    if not _revert(previous, image):
        return "retag"
    if _compose("up", "-d", "--no-deps", OWUI_SVC).returncode != 0:
        return "compose up"
    if not _wait_healthy(OWUI_SVC, 900):
        return "health"
    return ""


def _rollback(
    old_rev: str,
    bad: str,
    name: str,
    state: dict[str, Any],
    previous: str,
    image: str,
    reason: str = "did not come up healthy",
) -> tuple[bool, str]:
    """Restore the data and :rollback image after a gated upgrade fails."""
    tail = _docker("logs", "--tail", "15", OWUI_CONTAINER, timeout=60)
    log(f"open-webui: {bad} {reason} — rolling back\n{tail.stderr[-1200:]}")
    _compose("stop", OWUI_SVC)
    failed = "restore" if not _restore(name) else _start_previous(previous, image)
    state.setdefault("rejected", {}).setdefault("open-webui", []).append(bad)
    _save(state)
    if failed:
        _compose("stop", OWUI_SVC)
        outcome = f"BUT ROLLBACK FAILED at {failed} (backup {BACKUPS / name})"
    else:
        outcome = "(healthy)"
    return False, (
        f"open-webui: build {bad} {reason} — rolled back to {old_rev} {outcome}; "
        f"skipped until the pin changes (or clear it from {STATE})"
    )


def _tag_rollback(old_id: str, previous: str) -> bool:
    """Tag the running image as :rollback; if it is already gone, the previous pin's image."""
    if _docker("tag", old_id, OWUI_ROLLBACK, timeout=60).returncode == 0:
        return True
    prev_image = _pinned_image(previous)
    return (
        bool(prev_image) and _docker("tag", prev_image, OWUI_ROLLBACK, timeout=60).returncode == 0
    )


def _swap(
    old_id: str, previous: str, rev: str, state: dict[str, Any], pinned: str
) -> tuple[bool, str]:
    """Back up data, gate the new build, and roll back if either gate fails."""
    prev_image, prev_release = _pinned_image(previous), _pinned_release(previous)
    old_rev = _revision(old_id) or _revision(OWUI_ROLLBACK) or prev_release
    log(f"open-webui: moving {old_rev} -> {rev} ({pinned})")
    name = f"owui-{old_rev}-{dt.datetime.now():%Y%m%dT%H%M%S}.tar"
    _compose("stop", OWUI_SVC)
    if not _backup(name):
        failed = _start_previous(previous, prev_image)
        if failed:
            _compose("stop", OWUI_SVC)
            return False, f"open-webui: data backup failed — rollback failed at {failed}"
        return True, "open-webui: update held; data backup failed, stayed on the current build"

    if _compose("up", "-d", "--no-deps", OWUI_SVC).returncode == 0 and _wait_healthy(OWUI_SVC, 900):
        passed, detail = _async_chat_gate()
        if passed:
            return True, f"open-webui: updated to {rev} (data backup {name}); {detail}"
        return _rollback(old_rev, rev, name, state, previous, prev_image, detail)

    return _rollback(old_rev, rev, name, state, previous, prev_image)


def _land_already_running(previous: str, release: str, revision: str) -> tuple[bool, str]:
    COMPOSE.write_text(previous)
    if release == _pinned_release(previous):
        return True, f"open-webui: current ({revision})"
    if not _healthy(OWUI_SVC):
        return False, f"open-webui: {release} is tagged but the running service is not healthy"
    landed, detail, _ = _land_release(release)
    if landed:
        return True, f"open-webui: {release} is already running; {detail}"
    return False, f"open-webui: {release} is already running; pin landing incomplete: {detail}"


def _apply_pinned(previous: str, dry_run: bool) -> tuple[bool, str]:
    pinned, release = _pinned_image(), _pinned_release()
    running = _docker("inspect", OWUI_CONTAINER, "--format", "{{.Image}}", timeout=60)
    old_id = running.stdout.strip() if running.returncode == 0 else _image_id(pinned)
    if not old_id:
        COMPOSE.write_text(previous)
        return False, "open-webui: no running container or local image to update from"
    if dry_run:
        return True, f"[dry-run] would build {release} and apply it behind the health gate"
    # Take the rollback tag BEFORE building: with Docker's containerd image store the build
    # drops the untagged running image, and tagging it afterwards fails (10-30 "No such image").
    if not _tag_rollback(old_id, previous):
        COMPOSE.write_text(previous)
        return False, (
            f"open-webui: could not tag the running image as {OWUI_ROLLBACK} — "
            "leaving the container untouched"
        )
    if _compose("build", OWUI_SVC, timeout=3600).returncode != 0:
        COMPOSE.write_text(previous)
        return True, f"open-webui: {release} held; build failed, staying on the current build"
    new_id = _image_id(pinned)
    # Inherited from the upstream base; a derived build without it is tracked by release.
    old_rev = _revision(old_id)
    rev = _revision(pinned) or release
    if new_id == old_id or (old_rev and old_rev == rev and _wheels(old_id) == _wheels(new_id)):
        return _land_already_running(previous, release, rev)

    state = _load()
    if rev in state.get("rejected", {}).get("open-webui", []):
        COMPOSE.write_text(previous)
        return True, f"open-webui: {release} held; build {rev} was rejected earlier"

    ok, msg = _swap(old_id, previous, rev, state, pinned)
    COMPOSE.write_text(previous)
    if not ok or "updated to" not in msg:
        return ok, msg

    landed, detail, published = _land_release(release)
    if landed:
        return True, f"{msg}; {detail}"
    if published:
        return False, f"{msg}; pin landing incomplete: {detail}"
    backup = re.search(r"data backup ([^\s);]+)", msg)
    if backup:
        previous_image = _pinned_image(previous)
        rolled_back = _rollback(
            _revision(old_id) or _revision(OWUI_ROLLBACK) or _pinned_release(previous),
            rev,
            backup.group(1),
            _load(),
            previous,
            previous_image,
            f"pin landing failed: {detail}",
        )
        state = _load()
        rejected = state.get("rejected", {}).get("open-webui", [])
        state.setdefault("rejected", {})["open-webui"] = [item for item in rejected if item != rev]
        _save(state)
        return rolled_back[0], f"{rolled_back[1]}; pin landing failed: {detail}"
    return False, f"{msg}; pin landing failed and the data backup could not be identified: {detail}"


def owui_update(dry_run: bool = False, bump: str | None = None) -> tuple[bool, str]:
    """Apply the pinned release; ``bump`` rewrites the hardened pin first ("" = newest)."""
    previous = _compose_text()
    if not previous:
        return False, f"open-webui: cannot read {COMPOSE}"
    release = _pinned_release(previous)
    if bump is None:
        target = _release_tag(_latest_release())
        if not target:
            return False, "open-webui: could not resolve the newest stable release"
        if _tag_key(target) < _tag_key(release):
            target = release
    else:
        target = _release_tag(bump) if bump else _release_tag(_latest_release())
        if not target:
            return (
                False,
                f"open-webui: could not resolve a stable release tag ({bump or 'upstream'})",
            )
    if target != release:
        if dry_run:
            return (
                True,
                f"[dry-run] would adopt stable release {target} behind backup, health and rollback gates",
            )
        if not _set_pinned(target):
            return False, f"open-webui: no OPENWEBUI_VERSION/image pin for open-webui in {COMPOSE}"
        log(f"open-webui: preparing stable release {target} behind the health gate")
    return _apply_pinned(previous, dry_run)


def _unknown_args(argv: list[str]) -> list[str]:
    """Anything but --dry-run / --bump [TAG]. Unknown flags must not fall through to a live run
    (10-30: `--help` was ignored and recreated Open WebUI)."""
    bump = _bump_arg(argv)
    known = {"--dry-run", "--bump", bump or "--bump", "--chat-gate"}
    return [a for a in argv if a not in known]


def main(argv: list[str]) -> int:
    if unknown := _unknown_args(argv):
        print(
            "usage: image_security_update.py [--dry-run] [--bump [vX.Y.Z]] [--chat-gate] "
            f"(unknown: {unknown})"
        )
        return 2
    dry_run = "--dry-run" in argv
    bump = _bump_arg(argv)
    if "--chat-gate" in argv:
        if dry_run or bump is not None:
            print("usage: image_security_update.py --chat-gate (without --dry-run or --bump)")
            return 2
        if (who := busy()) is not None:
            log(f"deferring chat gate: a sweep is running ({who})")
            return 0
        ok, msg = _async_chat_gate()
        log(msg)
        if not ok:
            _pushover("Open WebUI chat gate FAILED", msg, high=True)
        return 0 if ok else 1
    if (who := busy()) is not None:
        log(f"deferring: a sweep is running ({who})")
        return 0
    floating(dry_run)
    ok, msg = owui_update(dry_run, bump)
    log(msg)
    if not dry_run and (
        not ok
        or "updated to" in msg
        or "already running;" in msg
        or "update held" in msg
        or "held;" in msg
    ):
        _pushover("Open WebUI update" + ("" if ok else " FAILED"), msg, high=not ok)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
