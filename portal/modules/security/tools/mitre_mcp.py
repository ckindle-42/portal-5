"""Portal 5 — MITRE ATT&CK MCP Tool Server.

Deterministic tool layer for MITRE ATT&CK, D3FEND, and CWE.
Not RAG — structured, versioned, queryable tools.

Port: 8929 (configurable via MITRE_MCP_PORT env var)
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host.eval_scope import bind_native_context

logger = logging.getLogger(__name__)


class _TypedMCPServer(MCPServer):
    def custom_route(
        self,
        path: str,
        methods: list[str],
        name: str | None = None,
        include_in_schema: bool = True,
    ) -> Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]]:
        return cast(
            Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
            super().custom_route(path, methods, name=name, include_in_schema=include_in_schema),
        )


# ── MCP Server Setup ─────────────────────────────────────────────────────────
_port = int(os.environ.get("MITRE_MCP_PORT") or os.environ.get("MCP_PORT", "8929"))

mcp = _TypedMCPServer(
    "Portal MITRE ATT&CK Tools",
    instructions="Deterministic MITRE ATT&CK, D3FEND, and CWE lookup tools. "
    "Structured data, not RAG — query by technique ID, get precise results.",
)

# ── ATT&CK Data Store ────────────────────────────────────────────────────────
# Loaded from the official ATT&CK STIX bundle (Enterprise + ICS).
# For now, use the local spl_detections.yaml + embedded technique metadata
# as the backing store. Full STIX bundle loading is a follow-up.

_TECHNIQUE_DB: dict[str, dict[str, Any]] = {}
_DATA_SOURCES: dict[str, list[str]] = {}
_MITIGATIONS: dict[str, list[dict[str, Any]]] = {}
_CATALOG_META: dict[str, dict[str, str]] = {}
_TACTICS: dict[str, dict[str, Any]] = {}
_RETIRED: dict[str, dict[str, Any]] = {}
_LOADED = False


def _load_retired(raw: dict[str, Any], matrix: str) -> None:
    block = raw.get("_retired")
    if not isinstance(block, dict):
        return
    for tid, val in block.items():
        if not isinstance(tid, str) or not isinstance(val, list) or len(val) < 2:
            continue
        succs = [str(item) for item in val[1]] if isinstance(val[1], list) else []
        _RETIRED[tid] = {"name": str(val[0]), "successors": succs, "matrix": matrix}


def _record_meta(matrix: str, meta: dict[str, Any]) -> None:
    _CATALOG_META[matrix] = {
        "version": str(meta.get("version") or ""),
        "last_modified": str(meta.get("last_modified") or ""),
    }
    for tid, info in meta.get("tactics", {}).items():
        if isinstance(info, list) and len(info) >= 2:
            name, shortname = str(info[0]), str(info[1])
        elif isinstance(info, dict):
            name, shortname = str(info.get("name", tid)), str(info.get("shortname", ""))
        else:
            continue
        _TACTICS[tid.upper()] = {
            "tactic_id": tid.upper(),
            "name": name,
            "shortname": shortname,
            "matrix": matrix,
        }


def _merge_technique(tid: str, entry: dict[str, Any]) -> None:
    existing = _TECHNIQUE_DB.get(tid)
    if existing:
        entry.setdefault("has_detection", existing.get("has_detection", False))
        entry.setdefault("spl", existing.get("spl", ""))
        if existing.get("expected_signal"):
            entry.setdefault("expected_signal", existing["expected_signal"])
        existing.update(entry)
    else:
        entry.setdefault("has_detection", False)
        entry.setdefault("spl", "")
        _TECHNIQUE_DB[tid] = entry


def _load_enterprise_catalog(siem_dir: Path) -> None:
    try:
        raw = json.loads((siem_dir / "mitre_attack_techniques.json").read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        logger.warning("Failed to load ATT&CK Enterprise catalog: %s", e)
        return
    meta = raw.get("_meta", {})
    if isinstance(meta, dict):
        _record_meta("enterprise", meta)
    _load_retired(raw, "enterprise")
    tactic_names: list[str] = list(meta.get("tactic_names", [])) if isinstance(meta, dict) else []
    plat_names: list[str] = list(meta.get("platforms", [])) if isinstance(meta, dict) else []
    for tid, val in raw.items():
        if tid.startswith("_"):
            continue
        if isinstance(val, list) and len(val) >= 4:
            tactics = [tactic_names[i] for i in val[1] if 0 <= i < len(tactic_names)]
            plats = [plat_names[i] for i in val[2] if 0 <= i < len(plat_names)]
            _merge_technique(
                tid,
                {
                    "technique_id": tid,
                    "name": str(val[0]),
                    "tactic": tactics[0] if tactics else "unknown",
                    "tactics": tactics,
                    "platforms": plats,
                    "description": str(val[3]),
                    "matrix": "enterprise",
                },
            )
        elif isinstance(val, str):
            name, _, desc = val.partition(" — ")
            _merge_technique(
                tid,
                {
                    "technique_id": tid,
                    "name": name or tid,
                    "description": desc or val,
                    "matrix": "enterprise",
                },
            )


def _load_ics_catalog(siem_dir: Path) -> None:
    try:
        ics_data = json.loads((siem_dir / "mitre_ics_techniques.json").read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        logger.warning("Failed to load ATT&CK-for-ICS catalog: %s", e)
        return
    meta = ics_data.get("_meta", {})
    if isinstance(meta, dict):
        _record_meta("ics", meta)
    _load_retired(ics_data, "ics")
    for tid, val in ics_data.items():
        if tid.startswith("_") or not isinstance(val, dict):
            continue
        tactics = list(val.get("tactics", []))
        tactic = val.get("tactic") or (tactics[0] if tactics else "unknown")
        _merge_technique(
            tid,
            {
                "technique_id": tid,
                "name": val.get("name", tid),
                "tactic": tactic,
                "tactics": tactics or ([tactic] if tactic != "unknown" else []),
                "platforms": val.get("platforms", []),
                "data_sources": val.get("data_sources", []),
                "detection": val.get("detection", ""),
                "description": val.get("description", ""),
                "matrix": "ics",
            },
        )


def _load_d3fend_catalog(siem_dir: Path) -> None:
    path = siem_dir / "mitre_d3fend_techniques.json"
    if not path.is_file():
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        logger.warning("Failed to load D3FEND catalog: %s", e)
        return
    meta = raw.get("_meta", {})
    if isinstance(meta, dict):
        _record_meta("d3fend", meta)
    for did, label in raw.items():
        if did.startswith("_") or not isinstance(label, str):
            continue
        _merge_technique(
            did,
            {
                "technique_id": did,
                "name": label,
                "tactic": "d3fend",
                "tactics": ["d3fend"],
                "platforms": [],
                "description": label,
                "matrix": "d3fend",
            },
        )


def _ensure_loaded() -> None:
    """Lazy-load technique database from available sources."""
    global _LOADED, _TECHNIQUE_DB, _DATA_SOURCES, _MITIGATIONS
    if _LOADED:
        return

    # Load from spl_detections.yaml (our local detection library)
    try:
        import sys

        bench_path = str(
            Path(__file__).resolve().parent.parent.parent.parent.parent / "tests" / "benchmarks"
        )
        if bench_path not in sys.path:
            sys.path.insert(0, bench_path)
        from portal.modules.security.core.siem.spl_detections import spl_for, technique_reference

        ref = technique_reference()
        for tid, desc in ref.items():
            spl = spl_for(tid)
            _TECHNIQUE_DB[tid] = {
                "technique_id": tid,
                "name": desc,
                "description": desc,
                "spl": spl or "",
                "has_detection": spl is not None,
            }
    except Exception as e:
        logger.warning("Failed to load spl_detections: %s", e)

    # Embedded ATT&CK technique metadata (subset for key techniques)
    # Full STIX bundle loading deferred to follow-up
    embedded = {
        "T1190": {
            "name": "Exploit Public-Facing Application",
            "tactic": "initial-access",
            "platforms": ["Linux", "Windows", "Network"],
        },
        "T1059": {
            "name": "Command and Scripting Interpreter",
            "tactic": "execution",
            "platforms": ["Linux", "Windows", "macOS"],
        },
        "T1059.004": {"name": "Unix Shell", "tactic": "execution", "platforms": ["Linux", "macOS"]},
        "T1505.003": {
            "name": "Web Shell",
            "tactic": "persistence",
            "platforms": ["Linux", "Windows"],
        },
        "T1003": {
            "name": "OS Credential Dumping",
            "tactic": "credential-access",
            "platforms": ["Linux", "Windows"],
        },
        "T1003.001": {
            "name": "LSASS Memory",
            "tactic": "credential-access",
            "platforms": ["Windows"],
        },
        "T1003.003": {"name": "NTDS", "tactic": "credential-access", "platforms": ["Windows"]},
        "T1003.006": {"name": "DCSync", "tactic": "credential-access", "platforms": ["Windows"]},
        "T1558.003": {
            "name": "Kerberoasting",
            "tactic": "credential-access",
            "platforms": ["Windows"],
        },
        "T1558.004": {
            "name": "AS-REP Roasting",
            "tactic": "credential-access",
            "platforms": ["Windows"],
        },
        "T1078": {
            "name": "Valid Accounts",
            "tactic": "persistence",
            "platforms": ["Linux", "Windows", "macOS", "SaaS"],
        },
        "T1078.004": {
            "name": "Cloud Accounts",
            "tactic": "persistence",
            "platforms": ["Azure AD", "GCP", "AWS"],
        },
        "T1557": {
            "name": "Adversary-in-the-Middle",
            "tactic": "credential-access",
            "platforms": ["Linux", "Windows"],
        },
        "T1557.001": {
            "name": "LLMNR/NBT-NS Poisoning",
            "tactic": "credential-access",
            "platforms": ["Windows"],
        },
        "T1550.002": {
            "name": "Pass the Hash",
            "tactic": "lateral-movement",
            "platforms": ["Windows"],
        },
        "T1021.002": {
            "name": "SMB/Windows Admin Shares",
            "tactic": "lateral-movement",
            "platforms": ["Windows"],
        },
        "T1210": {
            "name": "Exploitation of Remote Services",
            "tactic": "lateral-movement",
            "platforms": ["Linux", "Windows"],
        },
        "T1053.005": {"name": "Scheduled Task", "tactic": "persistence", "platforms": ["Windows"]},
        "T1548.001": {
            "name": "Setuid and Setgid",
            "tactic": "privilege-escalation",
            "platforms": ["Linux"],
        },
        "T1068": {
            "name": "Exploitation for Privilege Escalation",
            "tactic": "privilege-escalation",
            "platforms": ["Linux", "Windows"],
        },
        "T1047": {
            "name": "Windows Management Instrumentation",
            "tactic": "execution",
            "platforms": ["Windows"],
        },
        "T1552": {
            "name": "Unsecured Credentials",
            "tactic": "credential-access",
            "platforms": ["Linux", "Windows"],
        },
        "T1552.005": {
            "name": "Cloud Instance Metadata API",
            "tactic": "credential-access",
            "platforms": ["IaaS"],
        },
        "T1537": {
            "name": "Transfer Data to Cloud Account",
            "tactic": "exfiltration",
            "platforms": ["IaaS"],
        },
        "T1110": {
            "name": "Brute Force",
            "tactic": "credential-access",
            "platforms": ["Linux", "Windows"],
        },
        "T1110.003": {
            "name": "Password Spraying",
            "tactic": "credential-access",
            "platforms": ["Linux", "Windows"],
        },
        "T1083": {
            "name": "File and Directory Discovery",
            "tactic": "discovery",
            "platforms": ["Linux", "Windows"],
        },
        "T1189": {
            "name": "Drive-by Compromise",
            "tactic": "initial-access",
            "platforms": ["Linux", "Windows"],
        },
        "T1203": {
            "name": "Exploitation for Client Execution",
            "tactic": "execution",
            "platforms": ["Linux", "Windows"],
        },
        "T1592": {
            "name": "Gather Victim Host Information",
            "tactic": "reconnaissance",
            "platforms": ["Linux", "Windows"],
        },
        "T1595": {
            "name": "Active Scanning",
            "tactic": "reconnaissance",
            "platforms": ["Linux", "Windows"],
        },
        "T1610": {"name": "Deploy Container", "tactic": "execution", "platforms": ["Containers"]},
        "T1611": {
            "name": "Escape to Host",
            "tactic": "privilege-escalation",
            "platforms": ["Containers"],
        },
    }

    for tid, meta in embedded.items():
        if tid in _TECHNIQUE_DB:
            _TECHNIQUE_DB[tid].update(meta)
        else:
            _TECHNIQUE_DB[tid] = {"technique_id": tid, "has_detection": False, **meta}

    # Everything loaded so far is ATT&CK for Enterprise (bench SPL library +
    # embedded subset).
    for entry in _TECHNIQUE_DB.values():
        entry.setdefault("matrix", "enterprise")

    # Load refreshed ATT&CK Enterprise, ATT&CK for ICS, and D3FEND snapshots.
    siem_dir = Path(__file__).resolve().parent.parent / "core" / "siem"
    _load_enterprise_catalog(siem_dir)
    _load_ics_catalog(siem_dir)
    _load_d3fend_catalog(siem_dir)

    _LOADED = True


# ── Tool Manifest ────────────────────────────────────────────────────────────

# ── HTTP Routes ──────────────────────────────────────────────────────────────


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "mitre-mcp", "port": _port})


# ── Tool Implementations ─────────────────────────────────────────────────────


@mcp.tool()
def mitre_technique_lookup(technique_id: str) -> dict[str, Any]:
    """Look up a MITRE ATT&CK technique by ID.

    Returns name, tactic, platforms, detection availability, and local SPL
    if a detection exists.

    Args:
        technique_id: ATT&CK technique ID (e.g. T1190, T1558.003)

    Returns:
        dict with technique metadata, or error if not found.
    """
    _ensure_loaded()
    tid = technique_id.strip().upper()
    entry = _TECHNIQUE_DB.get(tid)
    if not entry:
        tactic_entry = _TACTICS.get(tid)
        if tactic_entry:
            matrix = tactic_entry["matrix"]
            meta = _CATALOG_META.get(matrix, {})
            return {
                "technique_id": tactic_entry["tactic_id"],
                "type": "tactic",
                "name": tactic_entry["name"],
                "shortname": tactic_entry["shortname"],
                "tactic": tactic_entry["shortname"],
                "matrix": matrix,
                "catalog_version": meta.get("version", ""),
                "catalog_last_modified": meta.get("last_modified", ""),
            }
        retired = _RETIRED.get(tid)
        if retired:
            matrix = str(retired.get("matrix") or "enterprise")
            meta = _CATALOG_META.get(matrix, {})
            succs = list(retired.get("successors") or [])
            return {
                "technique_id": tid,
                "status": "retired",
                "name": retired.get("name", tid),
                "successors": succs,
                "matrix": matrix,
                "catalog_version": meta.get("version", ""),
                "catalog_last_modified": meta.get("last_modified", ""),
                "error": f"Technique {tid} is retired",
            }
        return {"error": f"Technique {tid} unknown", "technique_id": tid, "status": "unknown"}
    matrix = entry.get("matrix", "enterprise")
    meta = _CATALOG_META.get(matrix, {})
    return {
        "technique_id": tid,
        "name": entry.get("name", entry.get("description", tid)),
        "tactic": entry.get("tactic", "unknown"),
        "tactics": entry.get("tactics", [entry.get("tactic", "unknown")]),
        "matrix": matrix,
        "platforms": entry.get("platforms", []),
        "has_detection": entry.get("has_detection", False),
        "spl": entry.get("spl", ""),
        "description": entry.get("description", ""),
        "catalog_version": meta.get("version", ""),
        "catalog_last_modified": meta.get("last_modified", ""),
    }


@mcp.tool()
def mitre_data_sources_for_technique(technique_id: str) -> dict[str, Any]:
    """List data sources needed to detect a technique.

    Maps technique → required telemetry sources (Event IDs, log types, etc.)

    Args:
        technique_id: ATT&CK technique ID

    Returns:
        dict with data sources list.
    """
    _ensure_loaded()
    tid = technique_id.strip().upper()

    # Map techniques to their data sources
    data_source_map = {
        "T1190": ["web:access", "web:server"],
        "T1059": ["process:creation", "command:execution"],
        "T1059.004": ["process:creation", "linux:auditd"],
        "T1505.003": ["web:access", "file:creation"],
        "T1003": ["process:access", "windows:security"],
        "T1003.001": ["process:access", "windows:security"],
        "T1003.003": ["windows:security", "file:access"],
        "T1003.006": ["windows:security", "network:connection"],
        "T1558.003": ["windows:security", "network:connection"],
        "T1558.004": ["windows:security"],
        "T1078": ["authentication:login"],
        "T1078.004": ["cloud:audit"],
        "T1557": ["network:connection", "windows:security"],
        "T1557.001": ["network:connection"],
        "T1550.002": ["windows:security", "network:connection"],
        "T1021.002": ["windows:security", "network:connection"],
        "T1210": ["network:connection", "process:creation"],
        "T1053.005": ["windows:security", "scheduled_task"],
        "T1548.001": ["process:creation", "linux:auditd"],
        "T1068": ["process:creation"],
        "T1047": ["wmi:operation", "process:creation"],
        "T1552": ["file:access"],
        "T1552.005": ["cloud:api"],
        "T1537": ["cloud:storage"],
        "T1110.003": ["authentication:login"],
        "T1083": ["file:access", "process:creation"],
        "T1189": ["web:access", "process:creation"],
        "T1203": ["process:creation"],
        "T1592": ["network:connection"],
        "T1595": ["network:connection"],
        "T1610": ["container:creation"],
        "T1611": ["container:execution", "process:creation"],
    }

    entry = _TECHNIQUE_DB.get(tid, {})
    # Enterprise techniques use the curated Event-ID map above; ICS techniques
    # carry their data sources straight from the STIX bundle.
    sources = data_source_map.get(tid) or entry.get("data_sources", [])
    return {
        "technique_id": tid,
        "matrix": entry.get("matrix", "enterprise"),
        "data_sources": sources,
        "has_local_detection": entry.get("has_detection", False),
    }


@mcp.tool()
def mitre_detections_for_technique(technique_id: str) -> dict[str, Any]:
    """List local SPL detections for a technique.

    Joins ATT&CK technique ID to our local detection library
    (siem/spl_detections.yaml).

    Args:
        technique_id: ATT&CK technique ID

    Returns:
        dict with detection info (SPL, description, expected signal).
    """
    _ensure_loaded()
    tid = technique_id.strip().upper()
    entry = _TECHNIQUE_DB.get(tid, {})

    if not entry.get("has_detection"):
        return {
            "technique_id": tid,
            "has_detection": False,
            "message": f"No local SPL detection for {tid}",
        }

    return {
        "technique_id": tid,
        "has_detection": True,
        "spl": entry.get("spl", ""),
        "description": entry.get("description", ""),
        "expected_signal": entry.get("expected_signal", ""),
    }


@mcp.tool()
def mitre_techniques_list(tactic: str = "") -> dict[str, Any]:
    """List all known ATT&CK techniques with their metadata.

    Args:
        tactic: Optional tactic filter (e.g. "initial-access", "credential-access")

    Returns:
        dict with list of techniques.
    """
    _ensure_loaded()
    tactic_key = tactic.strip()
    if tactic_key and tactic_key.upper() in _TACTICS:
        tactic_key = _TACTICS[tactic_key.upper()]["shortname"]
    techniques: list[dict[str, Any]] = []
    for tid, entry in sorted(_TECHNIQUE_DB.items()):
        if tactic_key and tactic_key not in (
            {entry.get("tactic", "")} | set(entry.get("tactics", []))
        ):
            continue
        techniques.append(
            {
                "technique_id": tid,
                "name": entry.get("name", entry.get("description", tid)),
                "tactic": entry.get("tactic", "unknown"),
                "matrix": entry.get("matrix", "enterprise"),
                "has_detection": entry.get("has_detection", False),
            }
        )

    return {
        "count": len(techniques),
        "tactic_filter": tactic_key or "all",
        "catalog_versions": dict(_CATALOG_META),
        "techniques": techniques,
    }


# ── Serve ────────────────────────────────────────────────────────────────────

bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
