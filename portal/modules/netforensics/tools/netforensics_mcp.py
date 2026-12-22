"""Portal 5 — Network Forensics MCP.

Passive PCAP analysis via tshark (+ optional Zeek), plus a gated, lab-scoped
structured recon surface. Analysis is file-based and read-only; active recon is
refused outside the authorized lab CIDR and is off by default.

Port: 8941 (NETFORENSICS_MCP_PORT or MCP_PORT env override).
"""

from __future__ import annotations

import ipaddress
import logging
import os
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host.eval_scope import TOOL_TIMEOUT_META_KEY, bind_native_context
from portal.platform.mcp_host.workspace import get_uploads_dir, resolve_upload_path

logger = logging.getLogger(__name__)
_port = int(os.environ.get("NETFORENSICS_MCP_PORT") or os.environ.get("MCP_PORT", "8941"))
mcp = MCPServer(
    "netforensics",
    instructions="Passive PCAP analysis via tshark (protocol hierarchy, conversations, "
    "field extraction) with an ICS hand-off to the icsot module, plus a gated, "
    "lab-CIDR-restricted structured nmap recon surface that is off by default.",
)

# MCPServer.custom_route() has no return annotation upstream (mcp SDK), so mypy
# sees its decorator result as Any and flags every routed handler with
# untyped-decorator. Bind the concrete decorator type once so handlers keep
# their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route

_RECON_ENABLED = os.environ.get("NETFORENSICS_RECON_ENABLED", "0") == "1"
_ICS_PORTS = {502, 20000, 102, 44818, 2222, 47808, 1911, 9600}
_TIMEOUT = int(os.environ.get("NETFORENSICS_TSHARK_TIMEOUT", "120"))


def _lab_cidr() -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    # single source of truth for the lab invariant — the security module's guard
    override = os.environ.get("PORTAL_LAB_CIDR")
    if override:
        return ipaddress.ip_network(override)
    from portal.modules.security.core.perception import LAB_CIDR

    return LAB_CIDR


def _resolve(path: str) -> Path:
    p = resolve_upload_path(path)
    if p is None:
        raise FileNotFoundError(f"no uploaded file matches reference: {path}")
    resolved = p.resolve()
    uploads = get_uploads_dir().resolve()
    if uploads not in resolved.parents or not resolved.is_file():
        raise ValueError(f"path does not resolve to a file under uploads: {path}")
    return resolved


def _tshark() -> str:
    exe = shutil.which("tshark")
    if not exe:
        raise RuntimeError("tshark not installed (./launch.sh install-netforensics)")
    return exe


def _target_in_lab(target: str, cidr: ipaddress.IPv4Network | ipaddress.IPv6Network) -> str | None:
    """Return a refusal reason if any token in `target` is outside `cidr`, else None."""
    for host in target.replace(",", " ").split():
        try:
            addr = ipaddress.ip_address(host)
            if addr not in cidr:
                return f"{host} outside authorized lab {cidr}"
        except ValueError:
            try:
                net = ipaddress.ip_network(host, strict=False)
            except ValueError:
                return f"unparseable target: {host!r}"
            if isinstance(cidr, ipaddress.IPv4Network):
                if not (isinstance(net, ipaddress.IPv4Network) and net.subnet_of(cidr)):
                    return f"{host} outside authorized lab {cidr}"
            else:
                if not (isinstance(net, ipaddress.IPv6Network) and net.subnet_of(cidr)):
                    return f"{host} outside authorized lab {cidr}"
    return None


@mcp.tool(meta={TOOL_TIMEOUT_META_KEY: 2 * _TIMEOUT + 5})
def protocol_hierarchy(pcap_path: str) -> dict[str, Any]:
    """tshark protocol hierarchy (-qz io,phs) for a PCAP; flags ICS ports for icsot."""
    try:
        p = _resolve(pcap_path)
        phs = subprocess.run(
            [_tshark(), "-r", str(p), "-qz", "io,phs"],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
        )
        ports = subprocess.run(
            [_tshark(), "-r", str(p), "-T", "fields", "-e", "tcp.dstport", "-e", "udp.dstport"],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
        )
        seen = {
            int(tok) for line in ports.stdout.splitlines() for tok in line.split() if tok.isdigit()
        }
        ics = sorted(seen & _ICS_PORTS)
        return {
            "pcap": str(p),
            "hierarchy": phs.stdout,
            "ics_ports_present": ics,
            "hint": (
                "ICS ports present — hand this PCAP to icsot.dissect_pcap for protocol-level analysis"
                if ics
                else ""
            ),
        }
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


@mcp.tool(meta={TOOL_TIMEOUT_META_KEY: _TIMEOUT + 5})
def extract_fields(pcap_path: str, display_filter: str, fields: list[str]) -> dict[str, Any]:
    """Extract chosen tshark fields under a display filter (e.g. dns.qry.name, http.host)."""
    try:
        p = _resolve(pcap_path)
        cmd = [_tshark(), "-r", str(p), "-Y", display_filter, "-T", "fields"]
        for f in fields:
            cmd += ["-e", str(f)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=_TIMEOUT)
        rows = [line.split("\t") for line in r.stdout.splitlines() if line.strip()][:1000]
        return {
            "pcap": str(p),
            "filter": display_filter,
            "fields": fields,
            "row_count": len(rows),
            "rows": rows,
        }
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


@mcp.tool(meta={TOOL_TIMEOUT_META_KEY: _TIMEOUT + 5})
def conversations(pcap_path: str, kind: str = "tcp") -> dict[str, Any]:
    """tshark conversation statistics (-qz conv,<kind>) — top talkers."""
    try:
        if kind not in ("tcp", "udp", "ip", "eth"):
            return {"error": f"unsupported kind {kind!r}; use tcp|udp|ip|eth"}
        p = _resolve(pcap_path)
        r = subprocess.run(
            [_tshark(), "-r", str(p), "-qz", f"conv,{kind}"],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
        )
        return {"pcap": str(p), "kind": kind, "conversations": r.stdout}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


@mcp.tool(meta={TOOL_TIMEOUT_META_KEY: 605})
def recon_scan(target: str, ports: str = "top-1000") -> dict[str, Any]:
    """[GATED] Structured nmap scan. Refused unless recon is enabled AND target is in the lab CIDR."""
    try:
        if not _RECON_ENABLED:
            return {
                "refused": True,
                "reason": "active recon disabled (set NETFORENSICS_RECON_ENABLED=1 to enable)",
            }
        cidr = _lab_cidr()
        # lab-scope invariant — runs first, always
        reason = _target_in_lab(target, cidr)
        if reason:
            return {"refused": True, "reason": reason}
        exe = shutil.which("nmap")
        if not exe:
            return {"error": "nmap not installed"}
        args = [exe, "-oX", "-", "-Pn"]
        args += ["--top-ports", "1000"] if ports == "top-1000" else ["-p", ports]
        args += target.split()
        r = subprocess.run(args, capture_output=True, text=True, timeout=600)
        return {
            "target": target,
            "xml": r.stdout[:20000],
            "note": "nmap XML; parse client-side",
        }
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "netforensics-mcp", "port": _port})


@_route("/ready", methods=["GET"])
async def ready(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "port": _port,
            "tshark": bool(shutil.which("tshark")),
            "recon_enabled": _RECON_ENABLED,
            "lab_cidr": str(_lab_cidr()),
        }
    )


bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
