"""Module → service map derived from mcp_fleet plus host_jobs."""

from __future__ import annotations

import importlib.util
import os
import platform
import shlex
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path

import typer

from portal.platform.inference.config import PORTAL_YAML, PortalConfig, load_portal_config

_KIND = frozenset({"host", "compose"})


@dataclass(frozen=True)
class ServiceRef:
    kind: str
    module: str
    ident: str
    port: int | None = None
    native_service: str | None = None
    fleet_id: str | None = None


def repo_root() -> Path:
    return PORTAL_YAML.parent.parent


def compose_dir() -> Path:
    return repo_root() / "deploy" / "portal-5"


def iter_services(cfg: PortalConfig) -> tuple[ServiceRef, ...]:
    """Every launchable service. Stdio IDE servers are omitted."""
    refs: list[ServiceRef] = []
    for server in cfg.mcp_fleet:
        if server.host_native and server.launchd_label:
            refs.append(
                ServiceRef(
                    "host",
                    server.module,
                    server.launchd_label,
                    server.port,
                    server.native_service,
                    server.id,
                )
            )
        elif server.compose_service:
            refs.append(
                ServiceRef(
                    "compose",
                    server.module,
                    server.compose_service,
                    server.port,
                    None,
                    server.id,
                )
            )
    for job in cfg.host_jobs:
        refs.append(ServiceRef("host", job.module, job.label, job.port, job.service, None))
    return tuple(sorted(refs, key=lambda ref: (ref.module, ref.kind, ref.ident)))


def active_modules(enabled: list[str] | None = None) -> set[str]:
    """Enabled discipline modules plus platform, which is always on."""
    from portal.platform.modules import enabled_modules

    mods = set(enabled_modules() if enabled is None else enabled)
    mods.add("platform")
    return mods


def select_services(
    cfg: PortalConfig,
    *,
    want_enabled: bool,
    kind: str | None = None,
    modules: list[str] | None = None,
    enabled: list[str] | None = None,
) -> list[ServiceRef]:
    running = active_modules(enabled)
    chosen: list[ServiceRef] = []
    for ref in iter_services(cfg):
        if kind is not None and ref.kind != kind:
            continue
        if modules is not None and ref.module not in modules:
            continue
        is_on = ref.module in running
        if is_on == want_enabled:
            chosen.append(ref)
    return chosen


def services_for_module(cfg: PortalConfig, name: str) -> list[ServiceRef]:
    return [ref for ref in iter_services(cfg) if ref.module == name]


def native_mcp_targets(cfg: PortalConfig, *, module: str | None = None) -> list[ServiceRef]:
    """Enabled native MCPs from the fleet, plus host jobs whose label is an MCP."""
    refs: list[ServiceRef] = []
    for ref in select_services(cfg, want_enabled=True, kind="host"):
        if not ref.native_service:
            continue
        if ref.fleet_id is None and "-mcp" not in ref.ident:
            continue
        refs.append(ref)
    if module is not None:
        return [ref for ref in refs if ref.module == module]
    return refs


def format_native_mcp_target(ref: ServiceRef) -> str:
    """`launchd-label port` for the rebuild kickstart loop. No port: label only."""
    if ref.port is None:
        return ref.ident
    return f"{ref.ident} {ref.port}"


def health_targets(cfg: PortalConfig, repo: Path | None = None) -> list[ServiceRef]:
    """Enabled services the `up` gate must see answer /health: a port, and no skip
    reason (not-installed host services are expected down, not failing)."""
    return [
        ref
        for ref in select_services(cfg, want_enabled=True)
        if ref.port is not None and skip_reason(ref, repo) is None
    ]


def format_health_target(ref: ServiceRef) -> str:
    """`ident port kind` for the `up` health-gate loop."""
    return f"{ref.ident} {ref.port} {ref.kind}"


def up_plan(
    cfg: PortalConfig, enabled: list[str] | None = None
) -> tuple[list[ServiceRef], list[ServiceRef]]:
    """Services to start, then services to stop, for this enabled set."""
    start = select_services(cfg, want_enabled=True, enabled=enabled)
    stop = select_services(cfg, want_enabled=False, enabled=enabled)
    return start, stop


def stop_argv(ref: ServiceRef, *, uid: int | None = None) -> list[list[str]]:
    """Reversible stop. Host jobs are bootout, never plist deletion."""
    if ref.kind == "compose":
        return [["docker", "compose", "stop", ref.ident]]
    user = os.getuid() if uid is None else uid
    return [["launchctl", "bootout", f"gui/{user}/{ref.ident}"]]


def start_argv(
    ref: ServiceRef, *, uid: int | None = None, plist: Path | None = None
) -> list[list[str]]:
    if ref.kind == "compose":
        return [["docker", "compose", "up", "-d", "--no-deps", ref.ident]]
    user = os.getuid() if uid is None else uid
    domain = f"gui/{user}"
    cmds: list[list[str]] = []
    if plist is not None:
        cmds.append(["launchctl", "bootstrap", domain, str(plist)])
    cmds.append(["launchctl", "kickstart", "-k", f"{domain}/{ref.ident}"])
    return cmds


def _plist(ref: ServiceRef) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{ref.ident}.plist"


def _healthy(port: int | None) -> bool:
    if port is None:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as resp:
            return int(resp.status) < 500
    except (OSError, urllib.error.URLError, TimeoutError):
        return False


def _installed(name: str) -> bool:
    """Whether an optional module resolves; a broken install raises from find_spec."""
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:  # noqa: BLE001 - a raising optional import is not usable
        return False


def _vl_ready() -> bool:
    names = ("mlx_embeddings.models.qwen3_vl", "torchvision", "fastapi", "uvicorn")
    return all(_installed(name) for name in names)


def skip_reason(ref: ServiceRef, repo: Path | None = None) -> str | None:
    """Why an enabled host service should not be started on this machine."""
    root = repo if repo is not None else repo_root()
    service = ref.native_service or ""
    if service == "mlx-speech":
        ready = platform.machine() == "arm64" and _installed("mlx_audio")
        if not ready or not (root / "scripts" / "mlx-speech.py").is_file():
            return "mlx-speech runtime not installed"
    elif service == "mlx-transcribe":
        if platform.machine() != "arm64" or not (root / "scripts" / "mlx-transcribe.py").is_file():
            return "mlx-transcribe not installed"
    elif service == "vl-retrieval" and not _vl_ready():
        return "VL retrieval deps missing"
    elif service == "eg2-embedding":
        eg2 = Path(os.environ.get("EG2_VENV", Path.home() / ".portal5" / "eg2-venv"))
        if not (eg2 / "bin" / "python3").is_file():
            return "EG2 venv missing"
    elif (
        service == "unifi-mcp" and not (Path.home() / "mcp" / "unifi-network" / "run.sh").is_file()
    ):
        return "unifi launcher not installed (~/mcp/unifi-network/run.sh)"
    elif ref.kind == "host" and not service and not _plist(ref).is_file():
        return "not installed"
    return None


def _run(argv: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=cwd, check=False, capture_output=True, text=True)


def _ensure_plist(ref: ServiceRef) -> str:
    root = repo_root()
    service = ref.native_service or ""
    port = "" if ref.port is None else str(ref.port)
    script = "\n".join(
        [
            f"export PORTAL_ROOT={shlex.quote(str(root))}",
            'source "$PORTAL_ROOT/scripts/lib/util.sh"',
            "_ensure_native_mcp_service "
            f"{shlex.quote(service)} {shlex.quote(ref.ident)} "
            f"{shlex.quote(port)} {shlex.quote(service)}",
        ]
    )
    proc = subprocess.run(
        ["bash", "-c", script], cwd=root, check=False, capture_output=True, text=True
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "launchd registration failed").strip().splitlines()
        return f"{ref.ident}: {tail[-1]}"
    return f"{ref.ident}: started (launchd supervision enabled)"


def _launchd_state(ref: ServiceRef) -> str | None:
    """launchd's state for the job (``running``, ``SIGTERMed``, …); None when not loaded."""
    proc = _run(["launchctl", "print", f"gui/{os.getuid()}/{ref.ident}"])
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        key, _, value = line.strip().partition(" = ")
        if key == "state":
            return value
    return ""


def _wait_for_exit(ref: ServiceRef) -> bool:
    """Let a booted-out job finish; True when one was still shutting down.

    ``launchctl bootout`` returns at once while the process drains connections. Until
    it exits, /health still answers, ``bootstrap`` fails with EIO and ``kickstart``
    with 37, and the job then vanishes (compliance-mcp, weekly rebuild 2026-12-27).
    launchd SIGKILLs after ExitTimeOut (5 s by default), so the wait is bounded.
    """
    waited = False
    for _ in range(120):
        if not (_launchd_state(ref) or "").startswith("SIG"):
            break
        waited = True
        time.sleep(0.25)
    return waited


def _kickstart(ref: ServiceRef) -> str:
    if _wait_for_exit(ref):
        return _restart(ref, "was shutting down")
    if _healthy(ref.port):
        reason = _stale_reason(ref)
        if reason is None:
            return f"{ref.ident}: kept (unchanged)"
        return _restart(ref, reason)
    return _restart(ref, "unhealthy")


def _restart(ref: ServiceRef, reason: str) -> str:
    plist = _plist(ref)
    load = plist if plist.is_file() and _launchd_state(ref) is None else None
    for argv in start_argv(ref, plist=load):
        proc = _run(argv)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip().splitlines() or ["no output"]
            return f"{ref.ident}: FAILED to start — launchctl {argv[1]}: {detail[0]}"
    return f"{ref.ident}: restarted ({reason})"


@cache
def _newest_mtime(path: Path) -> int | None:
    """Newest file mtime (epoch seconds) under `path`, or None if it is absent."""
    if not path.exists():
        return None
    if path.is_file():
        return int(path.stat().st_mtime)
    newest = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                newest = max(newest, int((Path(root) / name).stat().st_mtime))
            except OSError:
                continue
    return newest or None


def _host_process_start_epoch(port: int) -> int | None:
    """Epoch the process bound to `port` started, or None if it cannot be found."""
    try:
        lsof = subprocess.run(
            ["lsof", "-ti", f":{port}"], capture_output=True, text=True, timeout=3, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    pids = [p for p in lsof.stdout.split() if p.strip().isdigit()]
    if not pids:
        return None
    try:
        ps = subprocess.run(
            ["ps", "-ww", "-p", pids[0], "-o", "lstart="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        return int(datetime.strptime(ps.stdout.strip(), "%a %b %d %H:%M:%S %Y").timestamp())
    except ValueError:
        return None


def _source_dirs(ref: ServiceRef) -> tuple[Path, ...]:
    """Directories whose change requires restarting this host job.

    ``scripts/`` (the launcher + shared shell libs) and ``portal/platform/mcp_host``
    (shared workspace/build-info helpers) are imported by every host service. The
    service's own code lives under its module dir (or ``portal_wiki``).
    """
    root = repo_root()
    dirs = [root / "scripts", root / "portal" / "platform" / "mcp_host"]
    service = ref.native_service or ""
    if service == "wiki-mcp":
        dirs.append(root / "portal_wiki")
    elif ref.module == "platform":
        dirs.append(root / "portal" / "platform")
    else:
        dirs.append(root / "portal" / "modules" / ref.module)
    return tuple(dirs)


def _stale_reason(ref: ServiceRef, repo: Path | None = None) -> str | None:
    """Why a healthy host job must restart, or None if it serves current code.

    Compares the process start time against the newest mtime of what it runs from:
    its source dirs (code) and its plist + config/portal.yaml + .env (config). A
    checkout pulled or edited after the process started means it holds old code —
    the exact defect ``up`` previously let through (2026-11-16 up-health gate).
    """
    if ref.port is None:
        return None
    root = repo if repo is not None else repo_root()
    start = _host_process_start_epoch(ref.port)
    if start is None:
        return None  # can't prove staleness — leave alone rather than churn
    source = max(
        (m for m in (_newest_mtime(d) for d in _source_dirs(ref)) if m is not None),
        default=None,
    )
    config = max(
        (
            m
            for m in (
                _newest_mtime(_plist(ref)),
                _newest_mtime(root / "config" / "portal.yaml"),
                _newest_mtime(root / ".env"),
            )
            if m is not None
        ),
        default=None,
    )
    if source is not None and source > start:
        return "code changed"
    if config is not None and config > start:
        return "config changed"
    return None


def apply_one(ref: ServiceRef, *, start: bool) -> str:
    if not start:
        argv = stop_argv(ref)[0]
        cwd = compose_dir() if ref.kind == "compose" else None
        _run(argv, cwd=cwd)
        verb = "stopped" if ref.kind == "compose" else "bootout"
        return f"{ref.ident}: {verb}"
    reason = skip_reason(ref)
    if reason:
        return f"{ref.ident}: {reason}"
    if ref.kind == "compose":
        proc = _run(start_argv(ref)[0], cwd=compose_dir())
        if proc.returncode != 0:
            detail = ((proc.stderr or proc.stdout or "no output").strip().splitlines()) or [
                "no output"
            ]
            return f"{ref.ident}: FAILED to start — docker compose: {detail[0]}"
        return f"{ref.ident}: started"
    if ref.native_service and not _plist(ref).is_file():
        return _ensure_plist(ref)
    return _kickstart(ref)


def apply_module(name: str, *, start: bool) -> list[str]:
    cfg = load_portal_config(_force_reload=True)
    return [apply_one(ref, start=start) for ref in services_for_module(cfg, name)]


def status_rows(cfg: PortalConfig, runtime: dict[str, str] | None = None) -> list[str]:
    running = active_modules()
    lines: list[str] = []
    for ref in iter_services(cfg):
        state = "enabled" if ref.module in running else "disabled"
        if runtime is None:
            seen = "up" if _healthy(ref.port) else "down"
            if ref.port is None:
                seen = "n/a"
        else:
            seen = runtime.get(ref.ident, "down")
        port = f":{ref.port}" if ref.port is not None else ""
        lines.append(
            f"{ref.module:<14} {state:<10} {seen:<6} {ref.kind:<8} {ref.ident} {port}".rstrip()
        )
    return lines


def _checked_kind(kind: str | None) -> str | None:
    if kind is not None and kind not in _KIND:
        typer.echo("--kind is host or compose", err=True)
        raise typer.Exit(code=2)
    return kind


def _print_selected(
    cfg: PortalConfig, *, want_enabled: bool, kind: str | None, module: str | None
) -> None:
    modules = [module] if module else None
    for ref in select_services(cfg, want_enabled=want_enabled, kind=kind, modules=modules):
        typer.echo(ref.ident)


def _print_native_mcp_targets(cfg: PortalConfig, module: str | None) -> None:
    for ref in native_mcp_targets(cfg, module=module):
        typer.echo(format_native_mcp_target(ref))


def _print_health_targets(cfg: PortalConfig) -> None:
    for ref in health_targets(cfg):
        typer.echo(format_health_target(ref))


def _apply_selected(
    cfg: PortalConfig, *, kind: str | None, module: str | None, stop_only: bool
) -> None:
    modules = [module] if module else None
    if not stop_only:
        for ref in select_services(cfg, want_enabled=True, kind=kind, modules=modules):
            typer.echo(apply_one(ref, start=True))
    for ref in select_services(cfg, want_enabled=False, kind=kind, modules=modules):
        typer.echo(apply_one(ref, start=False))


def run_services_cli(
    *,
    enabled: bool,
    disabled: bool,
    kind: str | None,
    module: str | None,
    apply: bool,
    stop_only: bool,
    status: bool,
    native_mcp: bool = False,
    health_roster: bool = False,
) -> None:
    kind = _checked_kind(kind)
    cfg = load_portal_config(_force_reload=True)
    if native_mcp:
        _print_native_mcp_targets(cfg, module)
        return
    if health_roster:
        _print_health_targets(cfg)
        return
    if status:
        for line in status_rows(cfg):
            typer.echo(line)
        return
    if enabled and disabled:
        typer.echo("pass only one of --enabled and --disabled", err=True)
        raise typer.Exit(code=2)
    if apply:
        _apply_selected(cfg, kind=kind, module=module, stop_only=stop_only)
        return
    if not enabled and not disabled:
        typer.echo("pass --enabled, --disabled, --status, --native-mcp, or --apply", err=True)
        raise typer.Exit(code=2)
    _print_selected(cfg, want_enabled=enabled, kind=kind, module=module)
