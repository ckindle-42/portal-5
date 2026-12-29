"""
Code Execution Sandbox MCP Server
Runs Python, Node.js, and Bash code in Docker containers with isolation.

Security:
- Network disabled (network_mode: none)
- CPU and memory limits enforced
- Execution timeout (default 30s)
- No host filesystem access beyond /tmp

Requires: Docker running, SANDBOX_ENABLED=true in config
Start with: python -m mcp.execution.code_sandbox_mcp
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import os
import shutil
import subprocess
import threading
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.data_loader import load_data
from portal.platform.mcp_host.eval_scope import (
    ATTACHED_UPLOADS,
    EVAL_SCOPE,
    WORKSPACE_ID,
    bind_native_context,
)
from portal.platform.mcp_host.owui_files import publish_file_sync
from portal.platform.mcp_host.tool_support import align_native_tools
from portal.platform.mcp_host.workspace import (
    get_uploads_dir,
    get_workspace_root,
    resolve_upload_path,
)

mcp = MCPServer("code-sandbox")

# MCPServer.custom_route() has no return annotation upstream (mcp SDK), so mypy
# sees its decorator result as Any and flags every routed handler with
# untyped-decorator. Bind the concrete decorator type once so handlers keep
# their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route


@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    executor_status = _executor_status_snapshot()
    general_executor = executor_status["executors"]["general"]
    lab_executor = executor_status["executors"]["lab"]
    return JSONResponse(
        {
            "status": executor_status["status"],
            "service": "sandbox-mcp",
            "general_exec_available": general_executor["available"],
            "lab_exec_active": SANDBOX_LAB_EXEC and lab_executor["available"],
            "lab_image": SANDBOX_LAB_IMAGE or None,
            "general_network": "none",
            "lab_network": LAB_EXEC_NETWORK if lab_executor["available"] else None,
            "executors": executor_status["executors"],
        },
        status_code=200 if executor_status["status"] == "ok" else 503,
    )


# Tool manifest for discovery
TOOLS_MANIFEST = load_data("config/inference", "tools_manifest_code_sandbox_mcp")


@_route("/tools", methods=["GET"])
async def list_tools(request: Request) -> JSONResponse:
    return JSONResponse({"tools": TOOLS_MANIFEST})


logger = logging.getLogger(__name__)

SANDBOX_DIR = Path(os.getenv("SANDBOX_DIR", "data/sandbox"))
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_TIMEOUT = int(os.getenv("SANDBOX_TIMEOUT", "30"))
PYTHON_IMAGE = os.getenv("SANDBOX_DOCKER_IMAGE", "python:3.11-slim")
# DinD-side workspace root for selected WFE inputs and explicitly referenced uploads.
SANDBOX_WORKSPACE_DIR = os.getenv("SANDBOX_WORKSPACE_DIR", "/workspace-src")
NODE_IMAGE = os.getenv("SANDBOX_NODE_IMAGE", "node:20-alpine")
BASH_IMAGE = os.getenv("SANDBOX_BASH_IMAGE", "alpine:latest")
MAX_OUTPUT_BYTES = 50_000  # 50KB output cap
ORCHESTRATION_TASK_MAX_FILES = 128
ORCHESTRATION_TASK_MAX_BYTES = 16 * 1024 * 1024
ORCHESTRATION_WRITE_MAX_BYTES = 200_000
SANDBOX_ARTIFACT_MAX_FILES = int(os.getenv("SANDBOX_ARTIFACT_MAX_FILES", "8"))
SANDBOX_ARTIFACT_MAX_BYTES = int(os.getenv("SANDBOX_ARTIFACT_MAX_BYTES", str(25 * 1024 * 1024)))
SANDBOX_SESSIONS_DIR = SANDBOX_DIR / "sessions"
SANDBOX_SESSION_MAX_BYTES = int(os.getenv("SANDBOX_SESSION_MAX_BYTES", str(512 * 1024 * 1024)))
SANDBOX_PIP_INSTALL_ENABLED = os.getenv("SANDBOX_PIP_INSTALL_ENABLED", "true").lower() == "true"
SANDBOX_EXEC_USER = f"{os.getuid()}:{os.getgid()}"

# Legacy network opt-in retained so its timeout and resource settings remain compatible.
SANDBOX_ALLOW_NETWORK = os.getenv("SANDBOX_ALLOW_NETWORK", "false").lower() == "true"
SANDBOX_NET_MEMORY = os.getenv("SANDBOX_NET_MEMORY", "1g")
SANDBOX_NET_CPUS = os.getenv("SANDBOX_NET_CPUS", "1.0")
SANDBOX_NET_TIMEOUT_MAX = int(os.getenv("SANDBOX_NET_TIMEOUT_MAX", "300"))

# Lab networking is available only to calls from an explicitly named exec variant.
SANDBOX_LAB_EXEC = os.getenv("SANDBOX_LAB_EXEC", "false").lower() == "true"
# Full ids, never a suffix: an undeclared "x::y-exec" model name falls back to its base seat.
LAB_EXEC_WORKSPACES = frozenset({"auto-security::purpleteam-exec"})
# Attack-capable image for the lab lane. Must contain the tooling the *-exec
# workspaces invoke (nmap, impacket, netexec, etc.). No default that ships
# attack tooling is pulled implicitly — operator sets this explicitly.
SANDBOX_LAB_IMAGE = os.getenv("SANDBOX_LAB_IMAGE", "")
SANDBOX_LAB_MEMORY = os.getenv("SANDBOX_LAB_MEMORY", "2g")
SANDBOX_LAB_CPUS = os.getenv("SANDBOX_LAB_CPUS", "2.0")
SANDBOX_LAB_TIMEOUT_MAX = int(os.getenv("SANDBOX_LAB_TIMEOUT_MAX", "600"))
# Live SIEM collection (siem/collect.py) shells full multi-line Get-WinEvent
# Message detail out through this MCP — found live 2026-07-18: a single
# combined-event-ID query with full Message bodies produced 466KB, silently
# truncated to the default 50KB cap before collect.py's field-extraction
# regexes ever saw most events' TicketEncryptionType/ServiceName/Account
# lines, so captures shipped with EventCode-only fallback lines despite the
# real attack having landed. Widened only under the already-widened lab-exec
# lane, same pattern as SANDBOX_LAB_TIMEOUT_MAX above.
SANDBOX_LAB_OUTPUT_MAX = int(os.getenv("SANDBOX_LAB_OUTPUT_MAX", "1000000"))
# Lab target coordinates injected into the spawned container's environment.
# Mirror the LAB_TARGET_* vars consumed by docker-compose.lab.yml.
SANDBOX_LAB_TARGET_NETWORK = os.getenv("LAB_TARGET_NETWORK", "")
SANDBOX_LAB_TARGET_DC = os.getenv("LAB_TARGET_DC", "")
SANDBOX_LAB_TARGET_WS = os.getenv("LAB_TARGET_WS", "")
SANDBOX_LAB_TARGET_SRV = os.getenv("LAB_TARGET_SRV", "")
SANDBOX_LAB_TARGET_META3 = os.getenv("LAB_TARGET_META3_WIN", "")
SANDBOX_LAB_META3_USER = os.getenv("LAB_META3_USER", "vagrant")
SANDBOX_LAB_META3_PASS = os.getenv("LAB_META3_PASS", "vagrant")
LAB_EXEC_NETWORK = "portal5-labexec"
LAB_EXEC_STATUS_FILE = Path(os.getenv("SANDBOX_LAB_EXEC_STATUS", "/run/portal5/lab-network-status"))
GENERAL_EXEC_AVAILABLE = False
LAB_EXEC_AVAILABLE = False
GENERAL_EXEC_STATE = "starting"
LAB_EXEC_STATE = "starting" if SANDBOX_LAB_EXEC else "disabled"
GENERAL_EXEC_ERROR = "executor startup checks have not completed"
LAB_EXEC_ERROR = "lab execution is not enabled"
EXECUTOR_STATE_LOCK = threading.Lock()
SESSION_DIR_LOCK = threading.Lock()
EXECUTOR_IMAGE_PULL_RETRIES = 3
EXECUTOR_IMAGE_PULL_TIMEOUT = 120
EXECUTOR_RECHECK_MAX_SECONDS = 30
# vulhub's own clone ships a real, working poc.py/exploit.py alongside ~38 of
# its ~1,234 environments' READMEs (scripts/lab_setup.py clones it to
# $LAB_DIR/vulhub) -- these are the exact scripts vulhub's own documentation
# tells you to run, so mounting the clone read-only lets red models use the
# authoritative exploit instead of needing to reconstruct one from scratch or
# have it individually pre-baked into the image per-CVE. Found live 2026-07-23:
# none of this was reachable from execute_bash before -- only the image's
# baked-in tools were, so any scenario whose real exploit depends on a
# bundled vulhub script had no way to succeed even with a fully correct prompt.
#
# The actual `docker run -v <src>:/vulhub:ro` below is issued against
# DOCKER_HOST (the DinD daemon), so <src> must exist on DinD's own
# filesystem, not this container's. docker-compose.yml bind-mounts the real
# host clone into DinD at the fixed path below for exactly that reason --
# found live 2026-07-24: the host-relative path here resolved against this
# container's own (wrong, unmounted) view of $LAB_DIR and always missed.
SANDBOX_LAB_VULHUB_DIR = "/vulhub-src"

# PowerShell image — portal5-pwsh:latest is a native arm64 image built from
# Dockerfile.pwsh (ubuntu:22.04 + Microsoft pwsh apt package). Falls back to
# the amd64-only MCR Alpine image if the local build hasn't been done yet.
# Override with SANDBOX_PS_IMAGE env var.
PS_IMAGE = os.getenv("SANDBOX_PS_IMAGE", "portal5-pwsh:latest")

# DOCKER_HOST — for DinD setups, use tcp://dind:2375
# The docker CLI automatically reads this env var
DOCKER_HOST = os.environ.get("DOCKER_HOST", "")


def _get_docker_env() -> dict[str, str]:
    """Get environment for docker commands, including DOCKER_HOST if set."""
    env = os.environ.copy()
    if DOCKER_HOST:
        env["DOCKER_HOST"] = DOCKER_HOST
    return env


class ExecutorNotReadyError(RuntimeError):
    """The daemon or executor image is not ready to verify yet."""


class ExecutorIsolationError(RuntimeError):
    """An executor failed a confirmed network isolation policy check."""


def _executor_image_refs() -> tuple[str, ...]:
    images = [PYTHON_IMAGE, NODE_IMAGE, BASH_IMAGE, PS_IMAGE]
    if SANDBOX_LAB_EXEC and SANDBOX_LAB_IMAGE:
        images.append(SANDBOX_LAB_IMAGE)
    return tuple(dict.fromkeys(images))


def _set_executor_state(executor: str, state: str, error: str) -> None:
    global GENERAL_EXEC_AVAILABLE, GENERAL_EXEC_STATE, GENERAL_EXEC_ERROR
    global LAB_EXEC_AVAILABLE, LAB_EXEC_STATE, LAB_EXEC_ERROR
    with EXECUTOR_STATE_LOCK:
        if executor == "general":
            GENERAL_EXEC_STATE = state
            GENERAL_EXEC_AVAILABLE = state == "ready"
            GENERAL_EXEC_ERROR = error
        else:
            LAB_EXEC_STATE = state
            LAB_EXEC_AVAILABLE = state == "ready"
            LAB_EXEC_ERROR = error


def _executor_status_snapshot() -> dict[str, Any]:
    with EXECUTOR_STATE_LOCK:
        executors = {
            "general": {
                "state": GENERAL_EXEC_STATE,
                "available": GENERAL_EXEC_AVAILABLE,
                "error": GENERAL_EXEC_ERROR or None,
            },
            "lab": {
                "enabled": SANDBOX_LAB_EXEC,
                "state": LAB_EXEC_STATE,
                "available": SANDBOX_LAB_EXEC and LAB_EXEC_AVAILABLE,
                "error": LAB_EXEC_ERROR or None,
            },
        }
    required_states = [executors["general"]["state"]]
    if SANDBOX_LAB_EXEC:
        required_states.append(executors["lab"]["state"])
    if "disabled" in required_states:
        status = "degraded"
    elif "starting" in required_states:
        status = "starting"
    else:
        status = "ok"
    return {"status": status, "executors": executors}


def _run_docker_command(command: Sequence[str], timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["docker", *command],
            capture_output=True,
            text=True,
            check=False,
            env=_get_docker_env(),
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ExecutorNotReadyError(
            f"Docker command could not verify readiness: {command[0]}"
        ) from exc


def _provision_executor_images() -> None:
    daemon = _run_docker_command(["info"], timeout=10)
    if daemon.returncode != 0:
        raise ExecutorNotReadyError("Docker daemon is not ready")
    for image in _executor_image_refs():
        inspected = _run_docker_command(["image", "inspect", image], timeout=30)
        if inspected.returncode == 0:
            continue
        if image.startswith("portal5-"):
            raise ExecutorNotReadyError(
                f"local executor image {image} is awaiting launch provisioning"
            )
        error = inspected.stderr.strip() or f"image {image} is missing"
        for attempt in range(EXECUTOR_IMAGE_PULL_RETRIES):
            try:
                pulled = _run_docker_command(["pull", image], timeout=EXECUTOR_IMAGE_PULL_TIMEOUT)
                if pulled.returncode == 0:
                    break
                error = pulled.stderr.strip() or f"pull of {image} failed"
            except ExecutorNotReadyError as exc:
                error = str(exc)
            if attempt + 1 < EXECUTOR_IMAGE_PULL_RETRIES:
                time.sleep(2**attempt)
        else:
            raise ExecutorNotReadyError(f"executor image {image} is not ready: {error}")


def _verify_general_network_isolation() -> None:
    """Verify that the daemon honors network=none for general code."""
    container_id = ""
    try:
        created = _run_docker_command(["create", "--network", "none", PYTHON_IMAGE], timeout=30)
        if created.returncode != 0:
            raise ExecutorNotReadyError("Docker could not create the isolation check container")
        container_id = created.stdout.strip()
        if not container_id:
            raise ExecutorNotReadyError("sandbox isolation check returned no container id")
        inspected = _run_docker_command(
            ["inspect", "--format", "{{.HostConfig.NetworkMode}}", container_id], timeout=30
        )
        if inspected.returncode != 0:
            raise ExecutorNotReadyError("Docker could not inspect the isolation check container")
        if inspected.stdout.strip() != "none":
            raise ExecutorIsolationError(
                "sandbox network isolation check did not apply network=none"
            )
    finally:
        if container_id:
            try:
                subprocess.run(
                    ["docker", "rm", "--force", container_id],
                    capture_output=True,
                    text=True,
                    check=False,
                    env=_get_docker_env(),
                    timeout=30,
                )
            except OSError:
                logger.exception("could not remove sandbox isolation check container")


def _verify_lab_network_isolation() -> None:
    """Verify the lab bridge, its target CIDR, and the DinD firewall receipt."""
    try:
        target = ipaddress.ip_network(SANDBOX_LAB_TARGET_NETWORK, strict=False)
        private_ranges: tuple[ipaddress.IPv4Network, ...] = (
            ipaddress.IPv4Network("10.0.0.0/8"),
            ipaddress.IPv4Network("172.16.0.0/12"),
            ipaddress.IPv4Network("192.168.0.0/16"),
        )
        if (
            not isinstance(target, ipaddress.IPv4Network)
            or target.prefixlen < 16
            or not any(target.subnet_of(network) for network in private_ranges)
        ):
            raise ExecutorIsolationError(
                "lab network isolation check rejected a target outside RFC1918 /16-or-longer"
            )
        status = LAB_EXEC_STATUS_FILE.read_text(encoding="utf-8").splitlines()
        if status == ["daemon-unavailable"]:
            raise ExecutorNotReadyError("DinD lab network setup has not completed")
        if status == ["unavailable"]:
            raise ExecutorIsolationError("DinD could not install the lab network firewall")
        inspected = _run_docker_command(
            [
                "network",
                "inspect",
                "--format",
                '{{.Id}}|{{.Driver}}|{{.Internal}}|{{index .Labels "portal5.lab_exec"}}|'
                '{{index .Labels "portal5.lab_target_network"}}|'
                '{{index .Options "com.docker.network.bridge.enable_icc"}}|'
                "{{range .IPAM.Config}}{{.Subnet}}{{end}}",
                LAB_EXEC_NETWORK,
            ],
            timeout=30,
        )
        if inspected.returncode != 0:
            raise ExecutorNotReadyError("Docker lab network is not ready to inspect")
        network_id, driver, internal, lab_label, target_label, inter_container, subnet_text = (
            inspected.stdout.strip().split("|", maxsplit=6)
        )
        subnet = ipaddress.ip_network(subnet_text, strict=False)
        bridge = f"br-{network_id[:12]}"
        if (
            driver != "bridge"
            or internal != "false"
            or lab_label != "true"
            or target_label != str(target)
            or inter_container != "false"
            or not isinstance(subnet, ipaddress.IPv4Network)
            or subnet.overlaps(target)
            or status != ["portal5-labexec-v1", str(target), network_id, bridge]
        ):
            raise ExecutorIsolationError(
                "lab network isolation check found a mismatched bridge receipt"
            )
    except OSError as exc:
        raise ExecutorNotReadyError("DinD lab network receipt is not ready") from exc
    except ValueError as exc:
        raise ExecutorIsolationError(
            "lab network isolation check returned invalid network data"
        ) from exc


def _verify_network_isolation() -> None:
    """Provision executor images and update readiness for both network policies."""
    try:
        _provision_executor_images()
    except ExecutorNotReadyError as exc:
        _set_executor_state("general", "starting", str(exc))
        if SANDBOX_LAB_EXEC:
            _set_executor_state("lab", "starting", str(exc))
        else:
            _set_executor_state("lab", "disabled", "lab execution is not enabled")
        logger.info("Sandbox executors are starting: %s", exc)
        return

    try:
        _verify_general_network_isolation()
        _set_executor_state("general", "ready", "")
    except ExecutorNotReadyError as exc:
        _set_executor_state("general", "starting", str(exc))
        logger.info("General sandbox executor is starting: %s", exc)
    except RuntimeError as exc:
        _set_executor_state("general", "disabled", str(exc))
        logger.exception("GENERAL CODE EXECUTION DISABLED: network=none verification failed")
    if not SANDBOX_LAB_EXEC:
        _set_executor_state("lab", "disabled", "lab execution is not enabled")
        return
    try:
        _verify_lab_network_isolation()
        _set_executor_state("lab", "ready", "")
    except ExecutorNotReadyError as exc:
        _set_executor_state("lab", "starting", str(exc))
        logger.info("Lab sandbox executor is starting: %s", exc)
    except RuntimeError as exc:
        _set_executor_state("lab", "disabled", str(exc))
        logger.exception("LAB EXECUTION DISABLED: dedicated lab network verification failed")


def _executor_monitor_loop(stop_event: threading.Event | None = None) -> None:
    delay = 1
    while stop_event is None or not stop_event.is_set():
        try:
            _verify_network_isolation()
        except Exception:
            logger.exception("Sandbox executor readiness check failed unexpectedly")
            _set_executor_state("general", "starting", "executor check failed unexpectedly")
            if SANDBOX_LAB_EXEC:
                _set_executor_state("lab", "starting", "executor check failed unexpectedly")
        snapshot = _executor_status_snapshot()
        if "starting" in [
            item["state"] for item in snapshot["executors"].values() if item.get("enabled", True)
        ]:
            wait_seconds = delay
            delay = min(delay * 2, EXECUTOR_RECHECK_MAX_SECONDS)
        else:
            wait_seconds = EXECUTOR_RECHECK_MAX_SECONDS
            delay = 1
        if stop_event is None:
            time.sleep(wait_seconds)
        else:
            stop_event.wait(wait_seconds)


def _start_executor_monitor() -> None:
    thread = threading.Thread(target=_executor_monitor_loop, name="sandbox-readiness", daemon=True)
    thread.start()


def _lab_exec_requested() -> bool:
    """Return whether this call comes from an opted-in exec workspace variant."""
    return SANDBOX_LAB_EXEC and WORKSPACE_ID.get() in LAB_EXEC_WORKSPACES


def _executor_unavailable(lab_exec: bool) -> dict[str, Any] | None:
    """Return a refusal when the requested executor failed its startup check."""
    executor = "lab" if lab_exec else "general"
    snapshot = _executor_status_snapshot()["executors"][executor]
    if snapshot["available"]:
        return None
    state = snapshot["state"]
    detail = snapshot["error"] or "network isolation has not been verified"
    reason = f"{executor} executor is {state}: {detail}"
    error_type = (
        f"{executor}_executor_starting"
        if state == "starting"
        else f"{executor}_executor_unavailable"
    )
    return {
        "success": False,
        "error_type": error_type,
        "error": reason,
        "stdout": "",
        "stderr": reason,
        "exit_code": -1,
        "timed_out": False,
        "artifacts": [],
    }


def _resolve_image(default_image: str, lab_exec: bool = False) -> str:
    """Return the attack image for authorized lab calls or the caller's default."""
    if lab_exec and SANDBOX_LAB_IMAGE:
        return SANDBOX_LAB_IMAGE
    if lab_exec and not SANDBOX_LAB_IMAGE:
        logger.warning(
            "SANDBOX_LAB_EXEC call has no SANDBOX_LAB_IMAGE — using default image %s",
            default_image,
        )
    return default_image


def _safe_session_id(session_id: str) -> str:
    """Return a fixed-length filesystem-safe key for a session identifier."""
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()


def _session_dir(session_id: str) -> Path:
    root = SANDBOX_SESSIONS_DIR / "v2"
    key = _safe_session_id(session_id)
    d = root / key
    owner_file = root / f"{key}.owner"
    with SESSION_DIR_LOCK:
        d.mkdir(parents=True, exist_ok=True)
        d.chmod(0o700)
        if not owner_file.exists():
            temp_file = root / f".{key}.{uuid.uuid4().hex}.tmp"
            temp_file.write_text(session_id, encoding="utf-8")
            try:
                os.link(temp_file, owner_file)
            except FileExistsError:
                pass
            finally:
                temp_file.unlink(missing_ok=True)
        if owner_file.read_text(encoding="utf-8") != session_id:
            raise RuntimeError("session identifier key collision")
    return d


def _directory_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _publish_artifacts(out_dir: Path) -> list[dict[str, Any]]:
    """Publish files sandboxed code wrote to /out."""
    if not out_dir.is_dir():
        return []
    files = sorted(f for f in out_dir.rglob("*") if f.is_file())
    artifacts: list[dict[str, Any]] = []
    for artifact in files[:SANDBOX_ARTIFACT_MAX_FILES]:
        relative_name = str(artifact.relative_to(out_dir))
        try:
            if artifact.stat().st_size > SANDBOX_ARTIFACT_MAX_BYTES:
                artifacts.append({"name": relative_name, "error": "exceeds artifact size cap"})
                continue
            published = publish_file_sync(artifact)
            if published.get("url"):
                artifacts.append({"name": relative_name, "url": published["url"]})
            else:
                artifacts.append(
                    {"name": relative_name, "error": published.get("error", "publish failed")}
                )
        except Exception as exc:  # noqa: BLE001
            artifacts.append({"name": relative_name, "error": str(exc)[:200]})
    if len(files) > SANDBOX_ARTIFACT_MAX_FILES:
        artifacts.append(
            {
                "name": f"(+{len(files) - SANDBOX_ARTIFACT_MAX_FILES} more)",
                "error": "count cap",
            }
        )
    return artifacts


def _list_sessions() -> list[dict[str, Any]]:
    root = SANDBOX_SESSIONS_DIR / "v2"
    if not root.is_dir():
        return []
    sessions = []
    for directory in sorted(root.iterdir()):
        if not directory.is_dir():
            continue
        owner_file = root / f"{directory.name}.owner"
        try:
            session_id = owner_file.read_text(encoding="utf-8")
        except OSError:
            continue
        sessions.append({"session_id": session_id, "bytes": _directory_size(directory)})
    return sessions


def _reset_session(session_id: str) -> dict[str, Any]:
    safe = _safe_session_id(session_id)
    root = SANDBOX_SESSIONS_DIR / "v2"
    d = root / safe
    owner_file = root / f"{safe}.owner"
    with SESSION_DIR_LOCK:
        if d.is_dir():
            if not owner_file.is_file() or owner_file.read_text(encoding="utf-8") != session_id:
                raise RuntimeError("session identifier key collision")
            shutil.rmtree(d)
            owner_file.unlink()
    return {"session_id": session_id, "reset": True}


async def _install_packages(
    sess: Path, image: str, kind: str, packages: list[str]
) -> dict[str, Any]:
    """Install validated packages into a persistent session directory."""
    if not SANDBOX_PIP_INSTALL_ENABLED:
        return {"error": "Persistent package installation is disabled"}
    safe = [p for p in packages if p and all(c.isalnum() or c in "-_.=<>[]~!" for c in p)][:20]
    if len(safe) != len(packages[:20]):
        return {"error": "One or more package names contain unsupported characters"}
    if kind == "python":
        cmd = ["pip", "install", "--target", "/session/.pylibs", "--no-cache-dir", *safe]
    else:
        cmd = ["npm", "install", "--prefix", "/session", "--ignore-scripts", *safe]
    docker_cmd = [
        "docker",
        "run",
        "--rm",
        "--user",
        SANDBOX_EXEC_USER,
        "--network",
        "none",
        "--cpus",
        "1.0",
        "--memory",
        "1g",
        "--pids-limit",
        "128",
        "--security-opt",
        "no-new-privileges",
        "--cap-drop",
        "ALL",
        "--env",
        "HOME=/tmp",
        "-v",
        f"{sess.absolute()}:/session",
        "--workdir",
        "/session",
        image,
        *cmd,
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *docker_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_get_docker_env(),
        )
    except FileNotFoundError:
        return {"error": "Docker not found; package installation is unavailable"}
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=180)
    except TimeoutError:
        proc.kill()
        await proc.communicate()
        return {"error": "package install timed out"}
    if proc.returncode != 0:
        return {"error": (err or b"").decode("utf-8", "replace")[-500:]}
    return {"installed": safe, "log": (out or b"").decode("utf-8", "replace")[-800:]}


def _bind(source: Path, target: str, mode: str = "", *, visible: Path | None = None) -> list[str]:
    """Skip a bind whose source is missing; Docker mkdirs it and a read-only mount then fails."""
    if not (visible if visible is not None else source).exists():
        return []
    spec = f"{source}:{target}"
    if mode:
        spec = f"{spec}:{mode}"
    return ["-v", spec]


def _row_input_bind(scope: dict[str, Any]) -> list[str]:
    """Bind the row `in/` only when this process can see it; a missing path is not created."""
    if not SANDBOX_WORKSPACE_DIR:
        return []
    relative = Path("wfe") / str(scope["campaign"]) / str(scope["run"]) / "in"
    visible = get_workspace_root() / relative
    if not visible.is_dir():
        return []
    return _bind(
        Path(SANDBOX_WORKSPACE_DIR) / relative, "/workspace/uploads", "ro", visible=visible
    )


def _workspace_mount_args(
    work_dir: Path, scope: dict[str, Any] | None, upload_refs: Sequence[str]
) -> list[str]:
    workspace = work_dir / "workspace"
    # Writable per-run /workspace; row inputs are a separate read-only mount at /workspace/uploads.
    # Two read-only mounts of one source nested there made runc fail every eval run (10-30).
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    workspace.chmod(0o700)
    (workspace / "uploads").mkdir(mode=0o700, exist_ok=True)
    mounts = _bind(workspace.absolute(), "/workspace", "rw")
    if scope is not None:
        return mounts + _row_input_bind(scope)
    if not SANDBOX_WORKSPACE_DIR or not upload_refs:
        return mounts

    uploads_root = get_uploads_dir().resolve()
    mounted: set[Path] = set()
    for reference in upload_refs:
        resolved = resolve_upload_path(reference)
        if resolved is None:
            continue
        upload = Path(resolved).resolve()
        try:
            relative = upload.relative_to(uploads_root)
        except ValueError:
            continue
        if not upload.is_file() or relative in mounted or ":" in relative.as_posix():
            continue
        mounted.add(relative)
        source = Path(SANDBOX_WORKSPACE_DIR) / "uploads" / relative
        target = Path("/workspace/uploads") / relative
        mounts.extend(_bind(source, target.as_posix(), "ro", visible=upload))
    return mounts


async def _run_in_docker(
    image: str,
    command: list[str],
    code: str,
    timeout: int,
    extra_args: list[str] | None = None,
    session_id: str | None = None,
    workspace_upload_refs: Sequence[str] = (),
    lab_exec: bool = False,
) -> dict[str, Any]:
    """Run code in a Docker container with isolation constraints."""
    unavailable = _executor_unavailable(lab_exec)
    if unavailable is not None:
        return unavailable
    run_id = uuid.uuid4().hex[:8]
    work_dir = SANDBOX_DIR / run_id
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir = work_dir / "out"
    out_dir.mkdir(mode=0o700)
    out_dir.chmod(0o700)
    sess = _session_dir(session_id) if session_id else None
    if sess and _directory_size(sess) > SANDBOX_SESSION_MAX_BYTES:
        shutil.rmtree(work_dir, ignore_errors=True)
        return {
            "success": False,
            "error_type": "session_size_limit",
            "stderr": f"Session exceeds {SANDBOX_SESSION_MAX_BYTES} byte limit; reset it first.",
            "stdout": "",
            "exit_code": -1,
            "timed_out": False,
            "artifacts": [],
        }

    # Write code to temp file
    code_file = work_dir / "code"
    code_file.write_text(code, encoding="utf-8")

    _network_envelope = lab_exec
    network = LAB_EXEC_NETWORK if lab_exec else "none"
    if lab_exec:
        _cpus, _mem = SANDBOX_LAB_CPUS, SANDBOX_LAB_MEMORY
    elif SANDBOX_ALLOW_NETWORK:
        _cpus, _mem = SANDBOX_NET_CPUS, SANDBOX_NET_MEMORY
    else:
        _cpus, _mem = "0.5", "256m"
    docker_cmd = (
        [
            "docker",
            "run",
            "--rm",
            "--user",
            SANDBOX_EXEC_USER,
            "--network",
            network,
            "--cpus",
            _cpus,  # 0.5 default; SANDBOX_NET_CPUS when network-enabled
            "--memory",
            _mem,  # 256m default; SANDBOX_NET_MEMORY when network-enabled
            "--pids-limit",
            "64",  # Max 64 processes
        ]
        + (
            # Default + ALLOW_NETWORK: block privilege escalation via setuid/file-caps.
            # Lab-exec: omit — Kali tools (nmap, responder) rely on cap_net_raw+eip file
            # capabilities which no-new-privileges blocks even after --cap-add NET_RAW.
            [] if lab_exec else ["--security-opt", "no-new-privileges"]
        )
        + [
            "--cap-drop",
            "ALL",  # Drop all Linux capabilities
            "--env",
            "HOME=/tmp",
        ]
        + (
            # Lab-exec: restore NET_RAW + NET_ADMIN for raw-socket attack tools.
            # NET_BIND_SERVICE is also required: portal5-attack's nmap binary has
            # file capabilities cap_net_bind_service,cap_net_admin,cap_net_raw=eip
            # set (getcap /usr/lib/nmap/nmap) — the kernel refuses the exec with
            # "Operation not permitted" unless ALL of a binary's file capabilities
            # are present in the process's capability bounding set, not just the
            # ones the tool actually uses at runtime. Found live: every -sV nmap
            # scan through execute_bash failed until this was added (P5-AUTOSEC-
            # RESELECT mission_* scenario backfill, 2026-07-17).
            # SYS_TIME allows ntpdate/rdate to sync container clock with the DC —
            # required for Kerberos attacks (KRB_AP_ERR_SKEW if >5min drift).
            # Inject DC FQDN via --add-host so tools requiring hostname (bloodhound-ce-python,
            # certipy) can resolve it — container /etc/hosts is read-only under --read-only.
            [
                "--cap-add",
                "NET_RAW",
                "--cap-add",
                "NET_ADMIN",
                "--cap-add",
                "NET_BIND_SERVICE",
                "--cap-add",
                "SYS_TIME",
            ]
            + (
                [
                    f"--add-host=lab-dc01.portal.lab:{SANDBOX_LAB_TARGET_DC}",
                    f"--add-host=lab-dc01:{SANDBOX_LAB_TARGET_DC}",
                ]
                if SANDBOX_LAB_TARGET_DC
                else []
            )
            if lab_exec
            else []
        )
        + [
            "--read-only",  # Read-only root filesystem
            "--tmpfs",
            "/tmp:size=64m",  # 64MB /tmp
        ]
        + (
            # Provide a writable user-site path for locally available Python packages.
            # PYTHONPATH set so user-installed packages are importable immediately
            # (user site isn't in sys.path at startup when the dir doesn't exist yet).
            [
                "--tmpfs",
                "/root:size=256m,exec",  # exec needed for C-extension .so files
                "--env",
                "PYTHONPATH=/root/.local/lib/python3.11/site-packages",
            ]
            if _network_envelope
            else []
        )
        + (
            # Lab-exec: inject target coordinates so model-emitted commands and
            # scripts can reference the lab without hardcoding. Empty values are
            # skipped so a partial config doesn't pass blank envs.
            [
                arg
                for k, v in (
                    ("LAB_TARGET_NETWORK", SANDBOX_LAB_TARGET_NETWORK),
                    ("LAB_TARGET_DC", SANDBOX_LAB_TARGET_DC),
                    ("LAB_TARGET_WS", SANDBOX_LAB_TARGET_WS),
                    ("LAB_TARGET_SRV", SANDBOX_LAB_TARGET_SRV),
                    ("LAB_TARGET_META3_WIN", SANDBOX_LAB_TARGET_META3),
                    ("LAB_META3_USER", SANDBOX_LAB_META3_USER),
                    ("LAB_META3_PASS", SANDBOX_LAB_META3_PASS),
                )
                if v
                for arg in ("--env", f"{k}={v}")
            ]
            if lab_exec
            else []
        )
        + (
            # Read-only vulhub clone -- gives execute_bash access to each
            # environment's own bundled poc.py/exploit.py (see
            # SANDBOX_LAB_VULHUB_DIR above for why this exists). Existence is
            # docker-compose's job (bind-mounted into DinD, not this
            # container), so no local os.path.isdir check here -- this
            # container can't see DinD's filesystem to check it.
            ["-v", f"{SANDBOX_LAB_VULHUB_DIR}:/vulhub:ro"] if lab_exec else []
        )
        + _workspace_mount_args(
            work_dir, EVAL_SCOPE.get(), workspace_upload_refs or ATTACHED_UPLOADS.get()
        )
        + (extra_args or [])
        + (["-v", f"{sess.absolute()}:/session", "--workdir", "/session"] if sess else [])
        + (["--env", "PYTHONPATH=/session/.pylibs"] if sess else [])
        + _bind(out_dir.absolute(), "/out")
        + _bind(code_file.absolute(), "/code", "ro")
        + [image]
        + command
    )

    try:
        proc = await asyncio.create_subprocess_exec(
            *docker_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_get_docker_env(),
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except TimeoutError:
            proc.kill()
            await proc.communicate()
            return {
                "success": False,
                "stdout": "",
                "stderr": f"Execution timed out after {timeout} seconds",
                "exit_code": -1,
                "timed_out": True,
                "error_type": "timeout",
                "artifacts": _publish_artifacts(out_dir),
            }

        _output_cap = SANDBOX_LAB_OUTPUT_MAX if lab_exec else MAX_OUTPUT_BYTES
        stdout_text = stdout[:_output_cap].decode("utf-8", errors="replace")
        stderr_text = stderr[:_output_cap].decode("utf-8", errors="replace")
        result = {
            "success": proc.returncode == 0,
            "stdout": stdout_text,
            "stderr": stderr_text,
            "exit_code": proc.returncode,
            "timed_out": False,
            "artifacts": _publish_artifacts(out_dir),
        }
        if proc.returncode != 0:
            result["error_type"] = "nonzero_exit"
        return result
    except FileNotFoundError:
        return {
            "success": False,
            "stdout": "",
            "stderr": "Docker not found. Ensure Docker is installed and running.",
            "exit_code": -1,
            "timed_out": False,
            "error_type": "docker_unavailable",
            "artifacts": [],
        }
    finally:
        # Clean up temp files
        try:
            shutil.rmtree(work_dir)
        except OSError:
            pass


_PYTEST_RUNNER = r"""
import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

config = json.loads(Path("/runner-config.json").read_text(encoding="utf-8"))
if os.getuid() != 65534 or os.getgid() != 65534:
    raise RuntimeError("pytest runner must start as uid/gid 65534")
for source in Path("/input").rglob("*"):
    target = Path("/work") / source.relative_to("/input")
    if source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
Path("/tmp/pytest-home").mkdir(mode=0o700, exist_ok=True)
command = [
    sys.executable,
    "-m",
    "pytest",
    "-c",
    "/dev/null",
    "--rootdir",
    "/work",
    "--confcutdir",
    "/work",
    "-q",
    "-p",
    "no:cacheprovider",
    "--import-mode=importlib",
    *config["selectors"],
]
environment = {
    "HOME": "/tmp/pytest-home",
    "LANG": "C.UTF-8",
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
    "TMPDIR": "/tmp",
}
# importlib mode leaves sys.path alone; mirror pytest's default (prepend) mode by putting every
# test file's directory on it, otherwise tests cannot import their sibling modules.
test_dirs = sorted(
    {str(path.parent) for pattern in ("test_*.py", "*_test.py") for path in Path("/work").rglob(pattern)}
)
if test_dirs:
    environment["PYTHONPATH"] = ":".join(test_dirs)

timed_out = False
with Path("/tmp/pytest-output").open("wb") as output:
    try:
        completed = subprocess.run(
            command,
            cwd="/work",
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=config["timeout"],
            check=False,
        )
        exit_code = completed.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        exit_code = -1
output = Path("/tmp/pytest-output").read_bytes()[:8000].decode("utf-8", "replace")
files = {}
errors = []
total = 0
for relative in config["write_paths"]:
    path = Path("/work") / relative
    if path.is_symlink() or not path.is_file():
        continue
    content = path.read_bytes()
    total += len(content)
    if len(content) > 200000 or total > 16777216:
        errors.append(f"copy-back limit exceeded: {relative}")
        continue
    files[relative] = base64.b64encode(content).decode("ascii")
print(json.dumps({
    "exit_code": exit_code,
    "stdout": output,
    "stderr": "\n".join(errors),
    "timed_out": timed_out,
    "files": files,
}))
"""


def _stage_orchestration_task(work_dir: Path, files: Any) -> Path:
    if not isinstance(files, dict) or len(files) > ORCHESTRATION_TASK_MAX_FILES:
        raise ValueError("invalid orchestration task file map")
    input_dir = work_dir / "input"
    input_dir.mkdir()
    total = 0
    for relative, encoded in files.items():
        if not isinstance(relative, str) or not isinstance(encoded, str):
            raise ValueError("invalid orchestration task file entry")
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts or path == Path("."):
            raise ValueError("orchestration task path escapes its data root")
        content = base64.b64decode(encoded, validate=True)
        total += len(content)
        if total > ORCHESTRATION_TASK_MAX_BYTES:
            raise ValueError("orchestration task exceeds byte limit")
        target = input_dir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return input_dir


def _orchestration_write_paths(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > ORCHESTRATION_TASK_MAX_FILES:
        raise ValueError("invalid orchestration write path list")
    paths: list[str] = []
    for raw in value:
        path = Path(raw) if isinstance(raw, str) else Path("..")
        if path.is_absolute() or ".." in path.parts or path == Path("."):
            raise ValueError("orchestration write path escapes its data root")
        paths.append(path.as_posix())
    return paths


async def _run_orchestration_pytest(payload: dict[str, Any]) -> dict[str, Any]:
    selectors = payload.get("selectors")
    if not isinstance(selectors, list) or not all(isinstance(item, str) for item in selectors):
        raise ValueError("invalid pytest selectors")
    timeout = min(max(int(payload.get("timeout", DEFAULT_TIMEOUT)), 1), 180)
    write_paths = _orchestration_write_paths(payload.get("write_paths", []))
    run_id = uuid.uuid4().hex
    container_name = f"portal5-arm-pytest-{run_id[:12]}"
    work_dir = SANDBOX_DIR / f"arm-{run_id}"
    work_dir.mkdir(parents=True)
    try:
        input_dir = _stage_orchestration_task(work_dir, payload.get("files"))
        runner = work_dir / "pytest_runner.py"
        runner.write_text(_PYTEST_RUNNER, encoding="utf-8")
        config = work_dir / "runner_config.json"
        config.write_text(
            json.dumps({"selectors": selectors, "write_paths": write_paths, "timeout": timeout}),
            encoding="utf-8",
        )
        command = [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--init",
            "--user",
            "65534:65534",
            "--network",
            "none",
            "--cpus",
            "0.5",
            "--memory",
            "256m",
            "--pids-limit",
            "64",
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "ALL",
            "--read-only",
            "--tmpfs",
            "/work:size=64m,exec,mode=1777",
            "--tmpfs",
            "/tmp:size=64m,exec,mode=1777",
            "-v",
            f"{input_dir.absolute()}:/input:ro",
            "-v",
            f"{runner.absolute()}:/pytest_runner.py:ro",
            "-v",
            f"{config.absolute()}:/runner-config.json:ro",
            _resolve_image(PYTHON_IMAGE),
            "python3",
            "/pytest_runner.py",
        ]
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_get_docker_env(),
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout + 5)
        except TimeoutError:
            process.kill()
            await process.communicate()
            cleanup = await asyncio.create_subprocess_exec(
                "docker",
                "rm",
                "-f",
                container_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                env=_get_docker_env(),
            )
            await cleanup.wait()
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Execution timed out after {timeout} seconds",
                "timed_out": True,
                "files": {},
            }
        if process.returncode != 0:
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": stderr[:8000].decode("utf-8", "replace"),
                "timed_out": False,
                "files": {},
            }
        result = json.loads(stdout)
        if not isinstance(result, dict):
            raise ValueError("pytest sandbox returned a non-object result")
        return result
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@mcp.tool()
async def execute_python(
    code: str,
    timeout: int = DEFAULT_TIMEOUT,
    session_id: str | None = None,
    packages: list[str] | None = None,
) -> dict[str, Any]:
    """
    Execute Python code in an isolated Docker sandbox. To run an existing file,
    call runpy.run_path(path) or exec(open(path).read()); /workspace is readable.

    Security constraints: no network, 256MB RAM, 0.5 CPU,
    30s timeout, read-only filesystem, no Linux capabilities, no privilege
    escalation, Python standard library only.

    Args:
        code: Python code to execute
        timeout: Execution timeout in seconds (default 30, max 120)

    Returns:
        dict with success, stdout, stderr, exit_code, timed_out
    """
    lab_exec = _lab_exec_requested()
    unavailable = _executor_unavailable(lab_exec)
    if unavailable is not None:
        return unavailable
    _cap = (
        SANDBOX_LAB_TIMEOUT_MAX
        if lab_exec
        else (SANDBOX_NET_TIMEOUT_MAX if SANDBOX_ALLOW_NETWORK else 120)
    )
    timeout = min(timeout, _cap)
    # Use file-based execution to avoid shell escaping issues
    image = _resolve_image(PYTHON_IMAGE, lab_exec)
    if packages and not session_id:
        return {
            "success": False,
            "error_type": "session_required",
            "error": "packages requires session_id",
        }
    install: dict[str, Any] | None = None
    if packages:
        if install_unavailable := _executor_unavailable(False):
            return install_unavailable
        install = await _install_packages(_session_dir(session_id or ""), image, "python", packages)
        if install.get("error"):
            return {"success": False, "error_type": "package_install", "error": install["error"]}
    result = await _run_in_docker(
        image=image,
        command=["python3", "/code"],
        code=code,
        timeout=timeout,
        session_id=session_id,
        lab_exec=lab_exec,
    )
    if install is not None:
        result.update(installed=install["installed"], install_log=install["log"])
    return result


@mcp.tool()
async def execute_nodejs(
    code: str,
    timeout: int = DEFAULT_TIMEOUT,
    session_id: str | None = None,
    packages: list[str] | None = None,
) -> dict[str, Any]:
    """
    Execute JavaScript/Node.js code in an isolated Docker sandbox.

    Security constraints: no network, 256MB RAM, 0.5 CPU, 30s timeout,
    read-only filesystem, no Linux capabilities, no privilege escalation.
    Node.js standard libraries available; persistent npm installs require session_id.

    Args:
        code: JavaScript code to execute
        timeout: Execution timeout in seconds (default 30, max 120)

    Returns:
        dict with success, stdout, stderr, exit_code, timed_out
    """
    timeout = min(timeout, SANDBOX_NET_TIMEOUT_MAX if SANDBOX_ALLOW_NETWORK else 120)
    # Use file-based execution to avoid shell escaping issues
    if packages and not session_id:
        return {
            "success": False,
            "error_type": "session_required",
            "error": "packages requires session_id",
        }
    install: dict[str, Any] | None = None
    if packages:
        install = await _install_packages(
            _session_dir(session_id or ""), NODE_IMAGE, "node", packages
        )
        if install.get("error"):
            return {"success": False, "error_type": "package_install", "error": install["error"]}
    result = await _run_in_docker(
        image=NODE_IMAGE,
        command=["node", "/code"],
        code=code,
        timeout=timeout,
        session_id=session_id,
    )
    if install is not None:
        result.update(installed=install["installed"], install_log=install["log"])
    return result


@mcp.tool()
async def execute_bash(
    code: str | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    session_id: str | None = None,
    command: str | None = None,
) -> dict[str, Any]:
    """
    Execute a Bash script in an isolated Docker sandbox.

    Security constraints: no network, 256MB RAM, 0.5 CPU,
    30s timeout, read-only filesystem, no Linux capabilities, no privilege
    escalation, common Unix utilities (Alpine-based), no sudo.

    Args:
        code: Bash script to execute (legacy REST / internal alias for ``command``)
        timeout: Execution timeout in seconds (default 30, max 60)
        session_id: Optional persistent session identifier
        command: Bash script to execute (advertised native MCP parameter)

    Returns:
        dict with success, stdout, stderr, exit_code, timed_out
    """
    script = code if code is not None else command
    if not script:
        return {
            "success": False,
            "error_type": "invalid_arguments",
            "stdout": "",
            "stderr": "command or code is required",
            "exit_code": -1,
            "timed_out": False,
            "artifacts": [],
        }
    lab_exec = _lab_exec_requested()
    unavailable = _executor_unavailable(lab_exec)
    if unavailable is not None:
        return unavailable
    _cap = SANDBOX_LAB_TIMEOUT_MAX if lab_exec else 60
    timeout = min(timeout, _cap)  # shell stays tight unless lab-exec widens it
    # Lab-exec attack images are commonly Debian/Kali-based; use bash when
    # available since sh (dash) lacks /dev/tcp which lab probes rely on.
    _shell = "bash" if lab_exec else "sh"
    return await _run_in_docker(
        image=_resolve_image(BASH_IMAGE, lab_exec),
        command=[_shell, "/code"],
        code=script,
        timeout=timeout,
        session_id=session_id,
        lab_exec=lab_exec,
    )


@mcp.tool()
def list_sessions() -> list[dict[str, Any]]:
    """List persistent code-interpreter sessions and their disk usage."""
    return _list_sessions()


@mcp.tool()
def reset_session(session_id: str) -> dict[str, Any]:
    """Delete one persistent code-interpreter session."""
    return _reset_session(session_id)


@mcp.tool()
async def execute_powershell(
    code: str,
    timeout: int = 60,
) -> dict[str, Any]:
    """
    Execute a PowerShell script in an isolated Docker sandbox (pwsh on Ubuntu arm64).

    Uses portal5-pwsh:latest — a native arm64 image built from Dockerfile.pwsh
    (pwsh 7.4 LTS on Ubuntu 22.04). No Windows-specific subsystems (WMI, COM,
    registry) — cross-platform PS Core only. Same security constraints as
    execute_python: no network by default, 256MB RAM.

    Args:
        code: PowerShell script to execute
        timeout: Execution timeout in seconds (default 60, max 120)

    Returns:
        dict with success, stdout, stderr, exit_code, timed_out
    """
    timeout = min(timeout, SANDBOX_NET_TIMEOUT_MAX if SANDBOX_ALLOW_NETWORK else 120)
    return await _run_in_docker(
        image=PS_IMAGE,
        command=["pwsh", "-NonInteractive", "-File", "/code"],
        code=code,
        timeout=timeout,
        # pwsh writes cache/config to ~/.cache and ~/.config on startup;
        # these don't exist in a read-only root filesystem, so provide a
        # writable tmpfs for /root to prevent TypeInitializationException.
        extra_args=["--tmpfs", "/root:size=64m"],
    )


@mcp.tool()
async def sandbox_status() -> dict[str, Any]:
    """Check sandbox availability (Docker daemon and image availability)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "info",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_get_docker_env(),
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5)
        docker_available = proc.returncode == 0
    except (FileNotFoundError, TimeoutError):
        docker_available = False

    executor_status = _executor_status_snapshot()
    general_executor = executor_status["executors"]["general"]
    lab_executor = executor_status["executors"]["lab"]
    return {
        "status": executor_status["status"],
        "executors": executor_status["executors"],
        "docker_available": docker_available,
        "docker_host": DOCKER_HOST or "unix:///var/run/docker.sock",
        "sandbox_enabled": os.getenv("SANDBOX_ENABLED", "false").lower() == "true",
        "general_exec_available": general_executor["available"],
        "lab_exec_active": SANDBOX_LAB_EXEC and lab_executor["available"],
        "general_network": "none",
        "lab_network": LAB_EXEC_NETWORK if lab_executor["available"] else None,
        "lab_image": SANDBOX_LAB_IMAGE or None,
        "python_image": PYTHON_IMAGE,
        "node_image": NODE_IMAGE,
        "bash_image": BASH_IMAGE,
        "ps_image": PS_IMAGE,
        "timeout_seconds": DEFAULT_TIMEOUT,
        "constraints": {
            "network": "disabled",
            "memory_mb": 256,
            "cpu_fraction": 0.5,
            "pids_limit": 64,
            "security_opt": "no-new-privileges",
            "cap_drop": "ALL",
        },
    }


# ---------------------------------------------------------------------------
# REST dispatch endpoints — called by portal-pipeline tool_registry.py via
# POST /tools/<tool_name> with body {"arguments": {...}, "request_id": "..."}
# ---------------------------------------------------------------------------


@_route("/internal/orchestration/pytest", methods=["POST"])
async def orchestration_pytest_endpoint(request: Request) -> JSONResponse:
    body = await request.body()
    if len(body) > 24 * 1024 * 1024:
        return JSONResponse({"error": "task payload exceeds request limit"}, status_code=413)
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("request body must be an object")
        return JSONResponse(await _run_orchestration_pytest(payload))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@_route("/tools/execute_python", methods=["POST"])
async def execute_python_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    code = args.get("code", "")
    if not code:
        return JSONResponse({"error": "code is required"}, status_code=400)
    timeout = min(int(args.get("timeout", DEFAULT_TIMEOUT)), 120)
    result = await execute_python(
        code=code,
        timeout=timeout,
        session_id=args.get("session_id"),
        packages=args.get("packages"),
    )
    return JSONResponse(result)


@_route("/tools/execute_nodejs", methods=["POST"])
async def execute_nodejs_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    code = args.get("code", "")
    if not code:
        return JSONResponse({"error": "code is required"}, status_code=400)
    timeout = min(int(args.get("timeout", DEFAULT_TIMEOUT)), 120)
    result = await execute_nodejs(
        code=code,
        timeout=timeout,
        session_id=args.get("session_id"),
        packages=args.get("packages"),
    )
    return JSONResponse(result)


@_route("/tools/execute_bash", methods=["POST"])
async def execute_bash_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    # Accept the MCP schema and the legacy GLM argument name.
    code = args.get("code") or args.get("command", "")
    if not code:
        return JSONResponse({"error": "code is required"}, status_code=400)
    timeout = min(int(args.get("timeout", DEFAULT_TIMEOUT)), 60)
    # If the script is invoking Python directly, route to execute_python for
    # guaranteed Python availability (Alpine bash image lacks python3).
    stripped = code.strip()
    if stripped.startswith("python3 -c ") or stripped.startswith("python -c "):
        # Extract the inline code from the python3 -c "..." invocation
        import shlex

        try:
            parts = shlex.split(stripped)
            py_code = parts[2] if len(parts) >= 3 else ""
        except Exception:
            py_code = ""
        if py_code:
            result = await execute_python(
                code=py_code,
                timeout=min(timeout, SANDBOX_NET_TIMEOUT_MAX if SANDBOX_ALLOW_NETWORK else 120),
                session_id=args.get("session_id"),
            )
            return JSONResponse(result)
    result = await execute_bash(code=code, timeout=timeout, session_id=args.get("session_id"))
    return JSONResponse(result)


@_route("/tools/execute_powershell", methods=["POST"])
async def execute_powershell_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    code = args.get("code", "")
    if not code:
        return JSONResponse({"error": "code is required"}, status_code=400)
    timeout = min(int(args.get("timeout", 60)), 120)
    result = await execute_powershell(code=code, timeout=timeout)
    return JSONResponse(result)


@_route("/tools/sandbox_status", methods=["POST"])
async def sandbox_status_endpoint(request: Request) -> JSONResponse:
    result = await sandbox_status()
    return JSONResponse(result)


@_route("/tools/list_sessions", methods=["POST"])
async def list_sessions_endpoint(request: Request) -> JSONResponse:
    return JSONResponse(list_sessions())


@_route("/tools/reset_session", methods=["POST"])
async def reset_session_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    if not args.get("session_id"):
        return JSONResponse({"error": "session_id is required"}, status_code=400)
    return JSONResponse(reset_session(args["session_id"]))


bind_native_context(mcp)
align_native_tools(mcp, TOOLS_MANIFEST)

if __name__ == "__main__":
    port = int(os.getenv("SANDBOX_MCP_PORT", "8914"))
    _start_executor_monitor()
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
