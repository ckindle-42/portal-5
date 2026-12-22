"""Portal 5 — ICS/OT Protocol & Asset Intelligence MCP.

Passive, read-only. Dissects provided ICS traffic (PCAP or hex payloads),
inventories ICS assets from captured conversations, and correlates observed
behavior to MITRE ATT&CK for ICS. Does NOT transmit ICS frames or poll PLCs.

Port: 8936 (ICSOT_MCP_PORT or MCP_PORT env override).
"""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from collections.abc import Awaitable, Callable
from itertools import islice
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host.eval_scope import bind_native_context
from portal.platform.mcp_host.workspace import get_uploads_dir, resolve_upload_path

logger = logging.getLogger(__name__)

_port = int(os.environ.get("ICSOT_MCP_PORT") or os.environ.get("MCP_PORT", "8936"))
mcp = MCPServer(
    "icsot",
    instructions="Passive read-only ICS/OT protocol dissection (Modbus via scapy; "
    "port/header identification for DNP3/S7comm/EtherNet-IP/BACnet), ICS asset inventory "
    "from captured traffic, and MITRE ATT&CK-for-ICS correlation. Never transmits ICS frames.",
)

# MCPServer.custom_route() has no return annotation upstream (mcp SDK), so mypy
# sees its decorator result as Any and flags every routed handler with
# untyped-decorator. Bind the concrete decorator type once so handlers keep
# their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route

# Well-known ICS ports -> (protocol, dissection tier). "full" = structured
# dissector; "identify" = port/header identification with extension hook.
_ICS_PORTS = {
    502: ("Modbus/TCP", "full"),
    20000: ("DNP3", "identify"),
    102: ("S7comm (ISO-TSAP)", "identify"),
    44818: ("EtherNet/IP (explicit)", "identify"),
    2222: ("EtherNet/IP (implicit/CIP I/O)", "identify"),
    47808: ("BACnet/IP", "identify"),
    1911: ("Niagara Fox", "identify"),
    9600: ("OMRON FINS", "identify"),
}

# Behavior -> ATT&CK-for-ICS technique bridge the dissector emits so a single
# observation is already technique-tagged. IDs are the current (non-revoked)
# ATT&CK-for-ICS set; the full matrix is resolvable through mitre_mcp.
_ICS_BEHAVIOR_TTP = {
    "modbus_write_coil": ("T1692.001", "Command Message"),
    "modbus_write_register": ("T0836", "Modify Parameter"),
    "modbus_read": ("T0801", "Monitor Process State"),
    "dnp3_traffic": ("T0885", "Commonly Used Port"),
    "s7comm_traffic": ("T0869", "Standard Application Layer Protocol"),
    "point_and_click_scan": ("T0842", "Network Sniffing"),
}


def _scapy() -> tuple[Any, Any]:
    import scapy.all as s
    from scapy.contrib import modbus

    return s, modbus


def _resolve_pcap_upload(reference: str) -> Path | None:
    path = resolve_upload_path(reference)
    if path is None:
        return None
    resolved = path.resolve()
    uploads = get_uploads_dir().resolve()
    if uploads not in resolved.parents or not resolved.is_file():
        return None
    return resolved


def _modbus_ttp_for_fc(fc: int) -> tuple[str, str] | None:
    """Map a Modbus function code to its ATT&CK-for-ICS behavior tag."""
    if fc in (5, 15):
        return _ICS_BEHAVIOR_TTP["modbus_write_coil"]
    if fc in (6, 16):
        return _ICS_BEHAVIOR_TTP["modbus_write_register"]
    if fc in (1, 2, 3, 4):
        return _ICS_BEHAVIOR_TTP["modbus_read"]
    return None


@mcp.tool()
def list_ics_protocols() -> dict[str, Any]:
    """Enumerate the ICS protocols this server recognizes and the dissection tier for each."""
    return {
        "protocols": [
            {"port": p, "protocol": n, "tier": t} for p, (n, t) in sorted(_ICS_PORTS.items())
        ]
    }


@mcp.tool()
def dissect_pcap(pcap_path: str, max_packets: int = 5000) -> dict[str, Any]:
    """Passively dissect an ICS PCAP.

    Returns per-protocol packet counts, a Modbus function-code breakdown,
    top conversations, and behavior -> ATT&CK-for-ICS technique tags.

    Args:
        pcap_path: path to a .pcap/.pcapng file on the host.
        max_packets: cap on packets to read.
    """
    path = _resolve_pcap_upload(pcap_path)
    if path is None:
        return {"error": "pcap not found in uploads or path is outside uploads"}
    return _dissect_pcap_file(path, pcap_path, max_packets)


def _dissect_pcap_file(path: Path, pcap_path: str, max_packets: int) -> dict[str, Any]:
    try:
        s, modbus = _scapy()
    except Exception as e:  # noqa: BLE001
        return {"error": f"scapy unavailable ({e}); install the icsot module dependencies"}
    proto_counts: defaultdict[str, int] = defaultdict(int)
    modbus_funcs: defaultdict[int, int] = defaultdict(int)
    endpoints: defaultdict[str, int] = defaultdict(int)
    ttps: set[tuple[str, str]] = set()
    n = 0
    try:
        with s.PcapReader(str(path)) as pkts:
            for pkt in islice(pkts, max(0, max_packets)):
                n += 1
                if not pkt.haslayer(s.TCP) and not pkt.haslayer(s.UDP):
                    continue
                l4 = pkt[s.TCP] if pkt.haslayer(s.TCP) else pkt[s.UDP]
                dport, sport = int(l4.dport), int(l4.sport)
                hit = _ICS_PORTS.get(dport) or _ICS_PORTS.get(sport)
                if not hit:
                    continue
                name, _tier = hit
                proto_counts[name] += 1
                if pkt.haslayer(s.IP):
                    endpoints[f"{pkt[s.IP].src}->{pkt[s.IP].dst}"] += 1
                if name.startswith("Modbus") and pkt.haslayer(modbus.ModbusADURequest):
                    fc = int(getattr(pkt[modbus.ModbusADURequest], "funcCode", 0))
                    modbus_funcs[fc] += 1
                    ttp = _modbus_ttp_for_fc(fc)
                    if ttp:
                        ttps.add(ttp)
                elif name == "DNP3":
                    ttps.add(_ICS_BEHAVIOR_TTP["dnp3_traffic"])
                elif name.startswith("S7"):
                    ttps.add(_ICS_BEHAVIOR_TTP["s7comm_traffic"])
    except FileNotFoundError:
        return {"error": f"pcap not found: {pcap_path}"}
    except Exception as e:  # noqa: BLE001
        return {"error": f"scapy read failed: {e}"}
    return {
        "pcap": pcap_path,
        "packets_read": n,
        "protocols": dict(proto_counts),
        "modbus_function_codes": {str(k): v for k, v in modbus_funcs.items()},
        "top_conversations": sorted(endpoints.items(), key=lambda kv: -kv[1])[:15],
        "attack_ics_ttps": [{"id": t[0], "name": t[1]} for t in sorted(ttps)],
        "note": (
            "Passive dissection only. Non-'full'-tier protocols are identified by port; "
            "structured payload parsing for DNP3/S7comm/EtherNet-IP is an extension hook."
        ),
    }


@mcp.tool()
def asset_inventory(pcap_path: str, max_packets: int = 5000) -> dict[str, Any]:
    """Derive an ICS asset inventory (hosts, roles, protocols seen) from a PCAP.

    Heuristic role inference: a host that answers on an ICS port is a likely
    device/PLC endpoint; a host that initiates reads/writes is a likely HMI/EWS.
    """
    path = _resolve_pcap_upload(pcap_path)
    if path is None:
        return {"error": "pcap not found in uploads or path is outside uploads"}
    try:
        s, _ = _scapy()
    except Exception as e:  # noqa: BLE001
        return {"error": f"scapy unavailable ({e}); install the icsot module dependencies"}
    assets: defaultdict[str, dict[str, set[str]]] = defaultdict(
        lambda: {"protocols": set(), "role_hints": set()}
    )
    n = 0
    try:
        with s.PcapReader(str(path)) as pkts:
            for pkt in islice(pkts, max(0, max_packets)):
                n += 1
                if not pkt.haslayer(s.IP) or not (pkt.haslayer(s.TCP) or pkt.haslayer(s.UDP)):
                    continue
                l4 = pkt[s.TCP] if pkt.haslayer(s.TCP) else pkt[s.UDP]
                for host, port, initiating in (
                    (pkt[s.IP].dst, int(l4.dport), True),
                    (pkt[s.IP].src, int(l4.sport), False),
                ):
                    hit = _ICS_PORTS.get(port)
                    if not hit:
                        continue
                    assets[host]["protocols"].add(hit[0])
                    assets[host]["role_hints"].add(
                        "HMI/EWS (initiator)" if initiating else "device/PLC (responder)"
                    )
    except FileNotFoundError:
        return {"error": f"pcap not found: {pcap_path}"}
    except Exception as e:  # noqa: BLE001
        return {"error": f"scapy read failed: {e}"}
    return {
        "pcap": pcap_path,
        "asset_count": len(assets),
        "assets": [
            {
                "host": h,
                "protocols": sorted(v["protocols"]),
                "role_hints": sorted(v["role_hints"]),
            }
            for h, v in sorted(assets.items())
        ],
    }


@mcp.tool()
def correlate_advisories(vendor: str, days: int = 90) -> dict[str, Any]:
    """Cross-reference an observed ICS vendor to recent CISA ICS advisories (via vulnintel)."""
    try:
        from portal.modules.vulnintel.tools.vulnintel_mcp import ics_advisories  # T1 dependency

        return ics_advisories(vendor=vendor, days=days)
    except Exception as e:  # noqa: BLE001
        return {"error": f"vulnintel unavailable ({e}); ensure T1 landed and running"}


@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "icsot-mcp", "port": _port})


@_route("/ready", methods=["GET"])
async def ready(request: Request) -> JSONResponse:
    ok = True
    try:
        _scapy()
    except Exception:  # noqa: BLE001
        ok = False
    return JSONResponse({"port": _port, "scapy_available": ok})


bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
