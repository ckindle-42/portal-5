#!/usr/bin/env python3
"""Run weekly latest-stable upgrades for Python locks, container images and host packages."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import traceback
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.check_updates import (  # noqa: E402
    _FLOATING_TAGS,
    _locked_packages,
    _pushover,
    _split_image_ref,
    latest_stable_image_tag,
    osv_query,
    vuln_fixes,
)
from scripts.engine_autoupdate import busy, log  # noqa: E402


def _git_unattended(cmd: list[str]) -> list[str]:
    """Authenticate git through gh, never through a prompt.

    git-credential-osxkeychain is ad-hoc signed, so every Homebrew git upgrade voids its
    Keychain approval and the next push waits on a dialog nobody answers at 03:17 (hung
    2026-12-20). gh reads its token through Apple's signed /usr/bin/security.
    """
    gh = shutil.which("gh")
    if cmd[0] != "git" or gh is None:
        return cmd
    helper = f"credential.helper=!{gh} auth git-credential"
    return ["git", "-c", "credential.helper=", "-c", helper, *cmd[1:]]


def _sh(
    cmd: list[str],
    cwd: Path = REPO,
    timeout: int = 900,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    import os

    cmd = _git_unattended(cmd)
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=cwd,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})},
    )


UV = shutil.which("uv") or str(Path.home() / ".local/bin/uv")


def _fetch_origin_main(
    attempts: int = 4, base_delay: float = 5.0
) -> subprocess.CompletedProcess[str]:
    """Retry git fetch with exponential backoff to ride out transient DNS/network blips."""
    last = _sh(["git", "fetch", "--quiet", "origin", "main"])
    for attempt in range(1, attempts):
        if last.returncode == 0:
            return last
        delay = base_delay * (2 ** (attempt - 1))
        log(
            f"updates: git fetch origin/main failed (attempt {attempt}/{attempts}); "
            f"retrying in {delay:.0f}s: {(last.stderr or last.stdout).strip()[-200:]}"
        )
        time.sleep(delay)
        last = _sh(["git", "fetch", "--quiet", "origin", "main"])
    return last


def _main_worktree(path: Path) -> bool:
    fetch = _fetch_origin_main()
    if fetch.returncode:
        log("updates: could not fetch origin/main: " + (fetch.stderr or fetch.stdout)[-300:])
        return False
    added = _sh(["git", "worktree", "add", "--detach", str(path), "origin/main"])
    if added.returncode:
        log("updates: could not create merge worktree: " + (added.stderr or added.stdout)[-300:])
        return False
    # The commit/push hooks run the repo's .venv; a bare worktree has none, so the hook's
    # pytest fell to another interpreter and refused the commit (first apply, 2026-12-07).
    synced = _sh(["uv", "sync", "--all-extras", "--quiet"], cwd=path, timeout=1800)
    if synced.returncode:
        log("updates: uv sync in merge worktree failed: " + (synced.stderr or synced.stdout)[-300:])
        return False
    return True


def _lock_versions(path: Path) -> dict[str, set[str]]:
    try:
        data = tomllib.loads((path / "uv.lock").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    versions: dict[str, set[str]] = {}
    for pkg in data.get("package", []):
        versions.setdefault(str(pkg["name"]), set()).add(str(pkg["version"]))
    return versions


def _lock_changes(before: dict[str, set[str]], after: dict[str, set[str]]) -> list[str]:
    changes = []
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name, set()), after.get(name, set())
        if old != new:
            changes.append(
                f"{name}: {','.join(sorted(old)) or 'absent'} -> {','.join(sorted(new)) or 'absent'}"
            )
    return changes


def _gate_failure(gate: str, packages: list[str], output: str) -> None:
    detail = next(
        (line.strip() for line in reversed(output.splitlines()) if line.strip()), "no output"
    )
    inferred = re.findall(
        r"(?i)\b(?:package\s+|depends on\s+|requires\s+)([A-Za-z][A-Za-z0-9_.-]+)",
        output,
    )
    names = (
        ", ".join(packages[:12]) or ", ".join(dict.fromkeys(inferred[:12])) or "uv.lock resolution"
    )
    message = f"{gate} failed; packages: {names}; last output: {detail[:220]}"
    log("deps: " + message)
    _pushover("Python dependency update FAILED", message, True)


def _floor_reason(work: Path, name: str) -> str:
    try:
        config = tomllib.loads((work / "pyproject.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        config = {}
    uv = config.get("tool", {}).get("uv", {})
    for key in ("constraint-dependencies", "override-dependencies"):
        for spec in uv.get(key, []):
            match = re.match(r"\s*([A-Za-z0-9_.-]+)", spec)
            if match and match.group(1).casefold().replace("_", "-") == name.casefold().replace(
                "_", "-"
            ):
                return f"pyproject.toml {key}: {spec}"
    tree = _sh(
        [UV, "tree", "--locked", "--invert", "--package", name, "--depth", "4"],
        cwd=work,
        timeout=120,
    )
    chain = [line.strip() for line in tree.stdout.splitlines() if line.strip()]
    if tree.returncode == 0 and chain:
        return "transitive dependency chain: " + " -> ".join(chain[:4])[:180]
    if not config:
        return "pyproject.toml could not be read; uv tree did not identify a parent"
    return "transitive pin or package constraint; uv tree did not identify a parent"


def _push_main(work: Path, message: str, paths: tuple[str, ...] = ("uv.lock",)) -> bool:
    added = _sh(["git", "add", "--", *paths], cwd=work)
    if added.returncode:
        log("deps: git add failed: " + (added.stderr or added.stdout)[-300:])
        return False
    committed = _sh(["git", "commit", "-m", message], cwd=work, timeout=1800)
    if committed.returncode:
        log("deps: merge-worktree commit failed: " + (committed.stderr or committed.stdout)[-400:])
        return False
    pushed = _sh(["git", "push", "origin", "HEAD:main"], cwd=work, timeout=1800)
    if pushed.returncode:
        log("deps: merge-worktree push failed: " + (pushed.stderr or pushed.stdout)[-400:])
        return False
    log(
        "deps: merge-worktree commit pushed to origin/main: "
        + _sh(["git", "rev-parse", "HEAD"], cwd=work).stdout.strip()
    )
    return True


def _fixable_forks(
    lock_dir: Path | None,
) -> dict[tuple[str, str, tuple[str, ...]], str]:
    """{(name, version, markers): fixed-in} for every locked fork OSV lists a fix for."""
    import scripts.check_updates as cu

    saved = cu.REPO_ROOT
    cu.REPO_ROOT = lock_dir or REPO
    try:
        pkgs = _locked_packages()
        fixes = vuln_fixes(osv_query(pkgs))
    finally:
        cu.REPO_ROOT = saved
    fixed = {(n, v): f for (n, v), (_, f, _) in fixes.items() if f}
    return {(n, v, mk): fixed[(n, v)] for n, v, mk in pkgs if (n, v) in fixed}


def deps(dry_run: bool) -> int:  # noqa: PLR0912 -- sequential upgrade gates each report and stop on failure.
    with tempfile.TemporaryDirectory(prefix="portal-deps-main-") as tmp:
        work = Path(tmp) / "main"
        if not _main_worktree(work):
            _pushover(
                "Python dependency update FAILED",
                "could not create origin/main merge worktree",
                True,
            )
            return 1
        try:
            before = _lock_versions(work)
            result = _sh([UV, "lock", "--upgrade"], cwd=work, timeout=1800)
            if result.returncode:
                _gate_failure("uv lock --upgrade", [], result.stdout + result.stderr)
                return 1
            changes = _lock_changes(before, _lock_versions(work))
            log(f"deps: uv lock --upgrade would change {len(changes)} package(s)")
            for change in changes:
                log("deps: " + change)
            if dry_run or not changes:
                return 0
            env = {"UV_PROJECT_ENVIRONMENT": str(Path(tmp) / "venv")}
            gates = (
                ("uv sync --all-extras --frozen", [UV, "sync", "--all-extras", "--frozen"], 3600),
                ("unit suite", [UV, "run", "--frozen", "pytest", "tests/unit/", "-q"], 3600),
                ("ruff check", [UV, "run", "--frozen", "ruff", "check", "."], 1200),
                (
                    "ruff format --check",
                    [UV, "run", "--frozen", "ruff", "format", "--check", "."],
                    1200,
                ),
            )
            for name, command, timeout in gates:
                gate = _sh(command, cwd=work, timeout=timeout, env=env)
                if gate.returncode:
                    _gate_failure(
                        name, [row.split(":", 1)[0] for row in changes], gate.stdout + gate.stderr
                    )
                    return 1
            # The commit hook checks the worktree's own .venv against uv.lock; it was
            # synced to the old lock, so bring it to the new one before committing.
            synced = _sh(
                [UV, "sync", "--all-extras", "--frozen", "--quiet"], cwd=work, timeout=3600
            )
            if synced.returncode:
                _gate_failure(
                    "worktree uv sync",
                    [row.split(":", 1)[0] for row in changes],
                    synced.stdout + synced.stderr,
                )
                return 1
            unresolved = []
            try:
                remaining = _fixable_forks(work)
            except (OSError, ValueError, KeyError) as exc:
                unresolved.append(f"OSV floor audit unavailable: {type(exc).__name__}: {exc}")
            else:
                for (name, version, _markers), fixed in sorted(remaining.items()):
                    reason = _floor_reason(work, name)
                    unresolved.append(f"{name} {version} needs {fixed}: {reason}")
            message = f"fix(deps): upgrade {len(changes)} locked packages to latest stable\n\n"
            message += "\n".join(f"- {change}" for change in changes[:80])
            if unresolved:
                message += (
                    "\n\nUnresolved vulnerability floors (kept with the rest of the upgrade):\n"
                )
                message += "\n".join(f"- {row}" for row in unresolved[:30])
            if not _push_main(work, message):
                changed = ", ".join(row.split(":", 1)[0] for row in changes[:12])
                _pushover(
                    "Python dependency update FAILED",
                    f"merge-worktree commit/push failed; packages: {changed}",
                    True,
                )
                return 1
            note = f"upgraded {len(changes)} packages through the origin/main merge worktree"
            if unresolved:
                note += "; unresolved floors: " + " | ".join(unresolved[:4])
            _pushover("Python dependencies updated", note, False)
            return 0
        finally:
            _sh(["git", "worktree", "remove", "--force", str(work)])


def _image_edit_plan(  # noqa: C901, PLR0912 -- one planner reads every pinned image ref.
    work: Path,
) -> tuple[dict[Path, dict[str, str]], list[str]]:
    plans: dict[Path, dict[str, str]] = {}
    holds: list[str] = []

    def consider(path: Path, target: str, ref: str, version_token: str | None = None) -> None:
        if "@" in ref:
            return
        repo, tag = _split_image_ref(ref)
        if tag in {"dev", "edge", "nightly", "rolling"}:
            log(f"pins: kept non-numeric tag {repo}:{tag}")
            return
        if repo.rsplit("/", 1)[-1].startswith("portal5-") or tag in _FLOATING_TAGS:
            return
        latest, reason = latest_stable_image_tag(repo, tag)
        if latest:
            updated = target.replace(version_token, latest) if version_token else f"{repo}:{latest}"
            plans.setdefault(path, {})[target] = updated
            log(f"pins: {path.relative_to(work)}: {repo}:{tag} -> {latest}")
            if reason:
                holds.append(reason)
        elif reason == "already latest LTS":
            log(f"pins: kept {repo}:{tag} on its LTS line")
        elif reason not in {"already latest stable", "existing floating tag"}:
            holds.append(f"{repo}:{tag}: {reason}")

    for path in (*work.glob("deploy/portal-5/docker-compose*.yml"),):
        text = path.read_text()
        for match in re.finditer(r"(?m)^\s*image:\s*(\S+)", text):
            ref = match.group(1)
            consider(path, ref, ref)
    files = [*work.glob("Dockerfile*")]
    files.extend((work / "deploy").rglob("Dockerfile*"))
    # Open WebUI pins stay behind image_security_update.py's data backup and rollback gates.
    files = [f for f in files if f.name != "Dockerfile.openwebui"]
    for path in files:
        lines = path.read_text().splitlines()
        args = {}
        for line in lines:
            argument = re.match(r"^ARG\s+(\w+)=([^\s]+)", line)
            if argument:
                args[argument.group(1)] = (argument.group(2), line)
        for line in lines:
            from_match = re.match(r"^FROM\s+(?:--platform=\S+\s+)?(\S+)", line)
            if not from_match:
                continue
            ref = from_match.group(1)
            variable = re.fullmatch(r"([^$]+)\$\{?(\w+)\}?", ref)
            if variable and variable.group(2) in args:
                value, argument_line = args[variable.group(2)]
                consider(path, argument_line, variable.group(1) + value, value)
            else:
                consider(path, ref, ref)

    return {path: edits for path, edits in plans.items() if edits}, list(dict.fromkeys(holds))


def _pincheck_build(work: Path, path: Path, sha: str) -> tuple[bool, str]:
    relative = path.relative_to(work).as_posix()
    name = re.sub(r"[^a-z0-9]+", "-", relative.lower()).strip("-")
    tag = f"portal5-pincheck/{name}:{sha}"
    context = "deploy/portal-5" if path.parent == work / "deploy/portal-5" else "."
    command = ["docker", "build", "--platform=linux/arm64", "-f", relative, "-t", tag, context]
    try:
        result = _sh(command, cwd=work, timeout=7200)
        output = (result.stdout or "") + (result.stderr or "")
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        build_error = (
            f"build failed (exit {result.returncode}); last error: {lines[-1][:240] if lines else 'no output'}"
            if result.returncode
            else ""
        )
    except subprocess.TimeoutExpired as exc:
        stdout = (
            exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout
        )
        stderr = (
            exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
        )
        lines = [
            line.strip() for line in ((stdout or "") + (stderr or "")).splitlines() if line.strip()
        ]
        build_error = (
            f"build timed out; last error: {lines[-1][:240]}"
            if lines
            else f"build timed out: {exc}"
        )
    except (OSError, subprocess.SubprocessError) as exc:
        build_error = f"build failed: {type(exc).__name__}: {exc}"
    if not build_error:
        _, build_error = _pincheck_runtime(work, path, tag)
    try:
        removed = _sh(["docker", "image", "rm", "--force", tag], cwd=work, timeout=120)
        cleanup_output = (removed.stdout or "") + (removed.stderr or "")
        cleanup_lines = [line.strip() for line in cleanup_output.splitlines() if line.strip()]
        cleanup_error = ""
        if removed.returncode and "no such image" not in cleanup_output.casefold():
            cleanup_error = (
                cleanup_lines[-1][:240] if cleanup_lines else f"exit {removed.returncode}"
            )
    except (OSError, subprocess.SubprocessError) as exc:
        cleanup_error = f"{type(exc).__name__}: {exc}"
    if cleanup_error:
        build_error = f"{build_error}; tag cleanup failed: {cleanup_error}".strip("; ")
    return not build_error, build_error


def _pincheck_runtime(
    work: Path, path: Path | None, tag: str, import_check: str | None = None
) -> tuple[bool, str]:
    try:
        architecture = _sh(
            ["docker", "image", "inspect", tag, "--format", "{{.Architecture}}"],
            cwd=work,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"architecture gate failed: {type(exc).__name__}: {exc}"
    if architecture.returncode or architecture.stdout.strip() != "arm64":
        detail = (architecture.stderr or architecture.stdout).strip().splitlines()
        return False, (
            f"architecture gate failed: {detail[-1][:240]}"
            if architecture.returncode and detail
            else f"architecture gate failed: {architecture.stdout.strip() or 'not arm64'}"
        )
    try:
        check = (
            import_check
            if import_check is not None
            else _pincheck_import(work, path)
            if path is not None
            else None
        )
        if check is None:
            return False, "import gate failed: no Python CMD/entrypoint import could be derived"
        if not check:
            return True, ""
        result = _sh(
            ["docker", "run", "--rm", "--entrypoint", "python", tag, "-c", check],
            cwd=work,
            timeout=1800,
        )
    except (OSError, ValueError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        return False, f"import gate failed: {type(exc).__name__}: {exc}"
    if result.returncode:
        lines = [
            line.strip()
            for line in ((result.stdout or "") + (result.stderr or "")).splitlines()
            if line.strip()
        ]
        return False, (
            f"import gate failed (exit {result.returncode}); last error: "
            f"{lines[-1][:240] if lines else 'no output'}"
        )
    return True, ""


def _pincheck_import(work: Path, path: Path) -> str | None:
    text = path.read_text()
    if not re.search(r"(?m)^FROM\s+(?:--platform=\S+\s+)?(?:\S+/)?python:", text):
        return ""
    modules, scripts = _dockerfile_imports(text)
    if path.name == "Dockerfile.pipeline":
        modules.add("portal.platform.inference")
    if path.name == "Dockerfile.mcp":
        modules.update(_mcp_pincheck_modules(work, path))
    return _python_import_check(modules, scripts)


def _python_minor_changed(old: str, new: str) -> bool:
    if _split_image_ref(old)[0].removeprefix("docker.io/") not in {"python", "library/python"}:
        return False
    old_version = re.match(r"v?(\d+)\.(\d+)", _split_image_ref(old)[1])
    new_version = re.match(r"v?(\d+)\.(\d+)", _split_image_ref(new)[1])
    return bool(old_version and new_version and old_version.groups() != new_version.groups())


def _compose_python_edits(plans: dict[Path, dict[str, str]]) -> list[tuple[Path, str, str]]:
    return [
        (path, old, new)
        for path, edits in plans.items()
        if path.name.startswith("docker-compose")
        for old, new in edits.items()
        if _python_minor_changed(old, new)
    ]


def _compose_python_service(work: Path, image: str) -> tuple[bool, str]:
    try:
        compose = yaml.safe_load((work / "deploy/portal-5/docker-compose.yml").read_text())
    except (OSError, yaml.YAMLError) as exc:
        return False, f"compose service lookup failed: {type(exc).__name__}: {exc}"
    services = [
        name
        for name, service in compose.get("services", {}).items()
        if service.get("image") == image
    ]
    if services != ["openwebui-init"]:
        return (
            False,
            f"no Python import gate is defined for Compose service(s): {', '.join(services) or 'unknown'}",
        )
    return True, ""


def _pincheck_compose_python(work: Path, image: str, sha: str) -> tuple[bool, str]:
    checked, reason = _compose_python_service(work, image)
    if not checked:
        return False, reason
    tag = f"portal5-pincheck/compose-python:{sha}"
    dockerfile = "\n".join(
        (
            f"FROM {image}",
            "RUN pip install --no-cache-dir httpx pyyaml pydantic",
            "COPY scripts/ /scripts/",
            "COPY portal/ /portal/",
            "COPY config/ /config/",
        )
    )
    error = ""
    with tempfile.TemporaryDirectory(prefix="portal-pincheck-compose-") as tmp:
        path = Path(tmp) / "Dockerfile"
        path.write_text(dockerfile + "\n")
        try:
            built = _sh(
                [
                    "docker",
                    "build",
                    "--platform=linux/arm64",
                    "-f",
                    str(path),
                    "-t",
                    tag,
                    str(work),
                ],
                cwd=work,
                timeout=7200,
            )
            if built.returncode:
                output = (built.stdout or "") + (built.stderr or "")
                lines = [line.strip() for line in output.splitlines() if line.strip()]
                error = f"build failed (exit {built.returncode}); last error: {lines[-1][:240] if lines else 'no output'}"
            if not error:
                _, error = _pincheck_runtime(
                    work,
                    None,
                    tag,
                    "import runpy; runpy.run_path('/scripts/openwebui_init.py', run_name='portal5_pincheck')",
                )
        except subprocess.TimeoutExpired as exc:
            stdout = (
                exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout
            )
            stderr = (
                exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
            )
            lines = [
                line.strip()
                for line in ((stdout or "") + (stderr or "")).splitlines()
                if line.strip()
            ]
            error = (
                f"build timed out; last error: {lines[-1][:240]}"
                if lines
                else f"build timed out: {exc}"
            )
        except (OSError, subprocess.SubprocessError) as exc:
            error = f"build failed: {type(exc).__name__}: {exc}"
        try:
            removed = _sh(["docker", "image", "rm", "--force", tag], cwd=work, timeout=120)
            output = removed.stdout + removed.stderr
            if removed.returncode and "no such image" not in output.casefold():
                lines = [line.strip() for line in output.splitlines() if line.strip()]
                error = f"{error}; tag cleanup failed: {lines[-1][:240] if lines else f'exit {removed.returncode}'}".strip(
                    "; "
                )
        except (OSError, subprocess.SubprocessError) as exc:
            error = f"{error}; tag cleanup failed: {type(exc).__name__}: {exc}".strip("; ")
    return not error, error


def _dockerfile_imports(text: str) -> tuple[set[str], set[str]]:
    modules: set[str] = set()
    scripts: set[str] = set()
    cmd = next((line[4:].strip() for line in text.splitlines() if line.startswith("CMD ")), "")
    try:
        argv = json.loads(cmd) if cmd.startswith("[") else []
    except json.JSONDecodeError:
        argv = []
    if len(argv) >= 2 and Path(str(argv[0])).name.startswith("python"):
        if argv[1] == "-m" and len(argv) >= 3:
            modules.add(str(argv[2]))
        elif str(argv[1]).endswith(".py"):
            scripts.add(str(argv[1]))
    return modules, scripts


def _mcp_pincheck_modules(work: Path, path: Path) -> set[str]:
    compose = yaml.safe_load((work / "deploy/portal-5/docker-compose.yml").read_text())
    modules = set()
    for service in compose.get("services", {}).values():
        build = service.get("build") or {}
        command = service.get("command")
        if (
            isinstance(build, dict)
            and Path(str(build.get("dockerfile", ""))).name == path.name
            and isinstance(command, list)
            and len(command) >= 3
            and command[0] in {"python", "python3"}
            and command[1] == "-m"
        ):
            modules.add(str(command[2]))
    return modules


def _python_import_check(modules: set[str], scripts: set[str]) -> str | None:
    if modules:
        imports = "; ".join(f"importlib.import_module({module!r})" for module in sorted(modules))
        return f"import importlib; {imports}"
    if scripts:
        script = sorted(scripts)[0]
        return f"import runpy; runpy.run_path({script!r}, run_name='portal5_pincheck')"
    return None


def _apply_pin_edits(
    work: Path, plans: dict[Path, dict[str, str]], holds: list[str]
) -> dict[Path, str]:
    originals = {path: path.read_text() for path in plans}
    for path, edits in plans.items():
        text = originals[path]
        for old, new in edits.items():
            if text.count(old) == 0:
                holds.append(f"{path.relative_to(work)}: source anchor disappeared for {old}")
                continue
            text = text.replace(old, new)
        path.write_text(text)
    return originals


def _gate_pin_builds(
    work: Path,
    plans: dict[Path, dict[str, str]],
    originals: dict[Path, str],
    holds: list[str],
) -> dict[Path, dict[str, str]]:
    dockerfiles = [
        path for path in plans if path.name == "Dockerfile" or path.name.startswith("Dockerfile.")
    ]
    compose_python = _compose_python_edits(plans)
    if not dockerfiles and not compose_python:
        return plans
    revision = _sh(["git", "rev-parse", "--short=12", "HEAD"], cwd=work)
    if revision.returncode:
        detail_lines = (revision.stderr or revision.stdout).strip().splitlines()
        reason = detail_lines[-1] if detail_lines else "could not identify main revision"
        for path in dockerfiles:
            holds.append(f"{path.relative_to(work)}: build gate held: {reason}")
            path.write_text(originals[path])
            plans.pop(path, None)
        for path, old, new in compose_python:
            _hold_compose_python_pin(work, plans, holds, path, old, new, reason)
        return plans
    sha = revision.stdout.strip()
    for path in dockerfiles:
        passed, detail = _pincheck_build(work, path, sha)
        if passed:
            log(f"pins: build gate passed: {path.relative_to(work)}")
            continue
        holds.append(f"{path.relative_to(work)}: {detail}")
        log(f"pins: held: {path.relative_to(work)}: {detail}")
        path.write_text(originals[path])
        plans.pop(path, None)
    return _gate_compose_python_pins(work, plans, holds, compose_python, sha)


def _hold_compose_python_pin(
    work: Path,
    plans: dict[Path, dict[str, str]],
    holds: list[str],
    path: Path,
    old: str,
    new: str,
    reason: str,
) -> None:
    pattern = rf"(?m)^(\s*image:\s*){re.escape(new)}(\s*(?:#.*)?)$"
    text, count = re.subn(
        pattern, lambda match: match.group(1) + old + match.group(2), path.read_text()
    )
    if count:
        path.write_text(text)
    else:
        reason += "; compose image pin anchor disappeared"
    holds.append(f"{path.relative_to(work)}: {old} -> {new} held: {reason}")
    plans.get(path, {}).pop(old, None)
    if path in plans and not plans[path]:
        plans.pop(path)


def _gate_compose_python_pins(
    work: Path,
    plans: dict[Path, dict[str, str]],
    holds: list[str],
    edits: list[tuple[Path, str, str]],
    sha: str,
) -> dict[Path, dict[str, str]]:
    for path, old, new in edits:
        passed, detail = _pincheck_compose_python(work, new, sha)
        if passed:
            log(f"pins: build and import gates passed: {path.relative_to(work)} {new}")
            continue
        log(f"pins: held: {path.relative_to(work)} {old} -> {new}: {detail}")
        _hold_compose_python_pin(work, plans, holds, path, old, new, detail)
    return plans


def _publish_pin_plan(work: Path, plans: dict[Path, dict[str, str]], holds: list[str]) -> int:
    changed = [str(path.relative_to(work)) for path in plans]
    detail = "\n".join(
        f"- {path.relative_to(work)}: {', '.join(f'{old} -> {new}' for old, new in edits.items())}"
        for path, edits in plans.items()
    )
    if not _push_main(
        work,
        "fix(images): move pinned images to stable arm64 tags\n\n" + detail,
        tuple(changed),
    ):
        _pushover("Image update FAILED", "merge-worktree commit or push failed", True)
        return 1
    note = f"updated {sum(len(edits) for edits in plans.values())} image pins through origin/main"
    if holds:
        note += "; held: " + " | ".join(holds[:6])
    urgent = any(not hold.startswith("python ") for hold in holds)
    _pushover("Image pins updated", note, urgent)
    return 0


def pins(dry_run: bool) -> int:
    with tempfile.TemporaryDirectory(prefix="portal-images-main-") as tmp:
        work = Path(tmp) / "main"
        if not _main_worktree(work):
            _pushover("Image update FAILED", "could not create origin/main merge worktree", True)
            return 1
        try:
            plans, holds = _image_edit_plan(work)
            for hold in holds:
                log("pins: held: " + hold)
            dockerfiles = [
                path
                for path in plans
                if path.name == "Dockerfile" or path.name.startswith("Dockerfile.")
            ]
            compose_python = _compose_python_edits(plans)
            log(
                "pins: scratch-build changed Dockerfiles for linux/arm64 and import their runtime "
                "entrypoints; other compose-only images use the checked linux/arm64 manifest"
            )
            if not plans:
                log("pins: no stable arm64 image tag changes available")
                if holds and not dry_run:
                    _pushover("Image pins held", " | ".join(holds[:8]), False)
                return 0
            if dry_run:
                log("pins: dry run; no source files changed")
                for path in dockerfiles:
                    log(f"pins: build gate would run docker build for {path.relative_to(work)}")
                for path, old, new in compose_python:
                    log(
                        f"pins: Python minor gate would scratch-build and import-check "
                        f"{path.relative_to(work)} {old} -> {new}"
                    )
                return 0
            originals = _apply_pin_edits(work, plans, holds)
            plans = _gate_pin_builds(work, plans, originals, holds)
            if not plans:
                log("pins: no image edits passed the build gate; nothing committed")
                if holds:
                    _pushover("Image pins held", " | ".join(holds[:8]), True)
                return 0
            return _publish_pin_plan(work, plans, holds)
        finally:
            _sh(["git", "worktree", "remove", "--force", str(work)])


_ENGINE_BREW_SKIP = {"ollama", "omlx"}


def brew_upgrade(dry_run: bool) -> int:  # noqa: PLR0912 -- each Homebrew phase reports its own failure.
    brew = shutil.which("brew")
    if not brew:
        log("brew: Homebrew is unavailable; skipping host package updates")
        return 0
    if not dry_run:
        refreshed = _sh([brew, "update"], timeout=900)
        if refreshed.returncode:
            lines = [
                line.strip()
                for line in (refreshed.stderr + refreshed.stdout).splitlines()
                if line.strip()
            ]
            message = "brew update failed: " + (lines[-1] if lines else "no output")
            log("brew: " + message)
            _pushover("Homebrew update FAILED", message, True)
            return 1
    result = _sh([brew, "outdated", "--json=v2"], timeout=300)
    if result.returncode:
        message = "brew outdated failed: " + (result.stderr or result.stdout).strip()[-300:]
        log("brew: " + message)
        _pushover("Homebrew update FAILED", message, True)
        return 1
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        message = f"brew outdated returned invalid JSON: {exc}"
        log("brew: " + message)
        _pushover("Homebrew update FAILED", message, True)
        return 1
    available: list[str] = []
    skipped: list[str] = []
    for kind in ("formulae", "casks"):
        for package in data.get(kind, []):
            name = str(package.get("name") or package.get("token") or "")
            if not name:
                continue
            (
                skipped if name.rsplit("/", 1)[-1].casefold() in _ENGINE_BREW_SKIP else available
            ).append(name)
    available = sorted(set(available))
    skipped = sorted(set(skipped) | _ENGINE_BREW_SKIP)
    log("brew: skipped engine-managed packages: " + ", ".join(skipped))
    if not available:
        note = "no non-engine Homebrew packages behind; skipped: " + ", ".join(skipped)
        log("brew: " + note)
        if not dry_run:
            _pushover("Homebrew weekly update", note, False)
        return 0
    command = [brew, "upgrade", *(["--dry-run"] if dry_run else []), *available]
    upgraded = _sh(command, timeout=7200)
    output = (upgraded.stdout or "") + (upgraded.stderr or "")
    log("brew: " + (output.strip() or " ".join(command)))
    if upgraded.returncode:
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        detail = lines[-1] if lines else f"exit {upgraded.returncode}"
        message = f"brew upgrade failed for {', '.join(available[:12])}; last error: {detail[:240]}"
        log("brew: " + message)
        if not dry_run:
            _pushover("Homebrew update FAILED", message, True)
        return 1
    if not dry_run:
        _pushover(
            "Homebrew weekly update",
            f"upgraded: {', '.join(available[:20]) or 'none'}; skipped engine-managed: {', '.join(skipped)}",
            False,
        )
    return 0


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    which = [a for a in argv if not a.startswith("-")] or ["deps", "pins", "brew"]
    if (who := busy()) is not None:
        log(f"deferring: a sweep is running ({who})")
        return 0
    # The steps are independent: one failing or raising must not skip the others.
    worst = 0
    for w in which:
        try:
            status = {"deps": deps, "pins": pins, "brew": brew_upgrade}[w](dry_run)
        except Exception as exc:  # noqa: BLE001 -- report it and run the remaining steps
            traceback.print_exc()
            message = f"{w} step raised {type(exc).__name__}: {str(exc)[:240]}"
            log(message)
            if not dry_run:
                _pushover("Weekly update step FAILED", message, True)
            status = 1
        worst = max(worst, status)
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
