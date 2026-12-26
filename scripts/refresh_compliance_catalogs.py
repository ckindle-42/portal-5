#!/usr/bin/env python3
"""Refresh compliance catalogs and rebuild their sourced crosswalk."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_DATA = _ROOT / "portal/modules/compliance/data"
_SOURCE_DIR = _ROOT / "coding_task/scratch/c5_sources"
_CSF2_CONTROL_EDGE_SHA256 = "c3e7d07df4b3ed62a7bd9dd3b1ad8b04045718a78be042eb88eb6126066d0b69"
_SOURCES: dict[str, dict[str, Any]] = {
    "nerc_csf_1_1": {
        "name": "NERC CIP to CSF v1.1 OLIR",
        "source_note": "NERC's published OLIR workbook maps NIST CSF v1.1 elements to CIP requirements.",
        "url": "https://www.nerc.com/comm/RSTC_Reliability_Guidelines/NIST%20CSF%20to%20NERC%20CIP%20OLIR%20Mapping.xlsx",
        "file": "nerc-csf-olir.xlsx",
        "sha256": "f8c0b7a8da487d59dd74d7fda1c7164b6570e02153127507c20d689109d3339e",
        "sheet": "Relationships by CSF",
        "from_framework": "csf_1_1",
        "to_framework": "nerc_cip",
        "relation": "direct",
        "edge_columns": [
            "from_id",
            "to_id",
            "relationship",
            "strength_of_relationship",
            "source_row",
        ],
    },
    "nist_csf_2_0_to_1_1": {
        "name": "NIST CSF v1.1 to CSF 2.0 OLIR mapping",
        "source_note": "NIST's published OLIR mapping bridges CSF 2.0 focal elements to CSF v1.1 references.",
        "url": "https://csrc.nist.gov/csrc/media/Projects/olir/documents/submissions/CSFv1.1_to_CSFv2.0_CROSSWALK_20240220.xlsx",
        "file": "csf11-csf20-olir.xlsx",
        "sha256": "3c0f2edc9206a828f6795241af2cf6e2bf390522ca97ff01dfc5156f5d9e52a4",
        "sheet": "Relationships",
        "from_framework": "csf_2_0",
        "to_framework": "csf_1_1",
        "relation": "direct",
        "edge_columns": ["from_id", "to_id", "source_row"],
    },
    "nist_csf_2_0_800_53": {
        "name": "NIST CSF 2.0 Reference Tool informative references export",
        "source_note": "NIST's Reference Tool export is informative; its workbook labels the export user-generated and does not assign a relation type.",
        "url": "https://csrc.nist.gov/extensions/nudp/services/json/csf/download?olirids=all",
        "file": "nist-csf2-informative-references.xlsx",
        "sha256": "5896abf2c2e10cec933432ad4314a84bca091b9ea4cb6061bb6cd7f49b353e9a",
        "sheet": "CSF 2.0",
        "from_framework": "csf_2_0",
        "to_framework": "nist_800_53",
        "relation": "direct",
        "relationship": "related/intersecting",
        "relationship_note": "Implementation label; NIST publishes no relation type.",
        "edge_columns": ["from_id", "to_id", "source_row"],
    },
}


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _nist_control_pairs(payload: bytes) -> list[tuple[str, str, int]]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    sheet = workbook["CSF 2.0"]
    result: list[tuple[str, str, int]] = []
    for row_number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        if row_number < 3:
            continue
        match = re.match(r"^([A-Z]{2}\.[A-Z]{2}-\d{2}):", str(row[2] or "").strip())
        if not match:
            continue
        for reference in str(row[4] or "").splitlines():
            if not reference.startswith("SP 800-53 Rev 5.2.0:"):
                continue
            raw = reference.split(":", 1)[1].strip()
            control = re.fullmatch(r"([A-Za-z]{2})-(\d+)(?:\s*\(\s*(\d+)\s*\))?", raw)
            if control:
                result.append((match.group(1), raw, row_number))
    return result


def _nist_edge_digest(rows: list[tuple[str, str, int]]) -> str:
    pairs = sorted({(csf_id, control) for csf_id, control, _ in rows})
    canonical = "\n".join(f"{csf_id}\t{control}" for csf_id, control in pairs)
    return _sha256(canonical.encode("utf-8"))


def _download_source(key: str) -> bytes:
    source = _SOURCES[key]
    with urllib.request.urlopen(source["url"], timeout=90) as response:  # noqa: S310
        payload: bytes = response.read()
    digest = _sha256(payload)
    if key == "nist_csf_2_0_800_53":
        if _nist_edge_digest(_nist_control_pairs(payload)) != _CSF2_CONTROL_EDGE_SHA256:
            raise ValueError(
                "NIST CSF informative-reference content changed from the pinned mapping"
            )
    elif digest != source["sha256"]:
        raise ValueError(f"{key} source SHA-256 changed: {digest}")
    _SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    (_SOURCE_DIR / source["file"]).write_bytes(payload)
    return payload


def _source_bytes(key: str, fetch: bool) -> bytes:
    source = _SOURCES[key]
    path = _SOURCE_DIR / source["file"]
    payload = _download_source(key) if fetch or not path.exists() else path.read_bytes()
    digest = _sha256(payload)
    if key == "nist_csf_2_0_800_53":
        if _nist_edge_digest(_nist_control_pairs(payload)) != _CSF2_CONTROL_EDGE_SHA256:
            raise ValueError(f"{path} does not match the pinned NIST informative-reference edges")
    elif digest != source["sha256"]:
        raise ValueError(f"{path} SHA-256 mismatch: {digest}")
    return payload


def _workbook(payload: bytes) -> Any:
    from openpyxl import load_workbook

    return load_workbook(io.BytesIO(payload), read_only=True, data_only=True)


def _source_timestamp(key: str) -> str:
    source_path = _SOURCE_DIR / _SOURCES[key]["file"]
    return (
        datetime.datetime.fromtimestamp(source_path.stat().st_mtime, datetime.UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _edge_base(
    source_key: str, source_hash: str, source_row: int, retrieved_at: str
) -> dict[str, Any]:
    source = _SOURCES[source_key]
    return {
        "source": source_key,
        "source_name": source["name"],
        "source_note": source["source_note"],
        "source_url": source["url"],
        "source_sha256": source_hash,
        "source_sheet": source["sheet"],
        "source_row": source_row,
        "retrieved_at": retrieved_at,
    }


def _nerc_edges(payload: bytes, source_hash: str, retrieved_at: str) -> list[dict[str, Any]]:
    rows = _workbook(payload)[_SOURCES["nerc_csf_1_1"]["sheet"]].iter_rows(values_only=True)
    edges = []
    for row_number, row in enumerate(rows, start=1):
        if row_number == 1 or not (row[0] and row[3] and row[4] and row[9] is not None):
            continue
        cip_id = str(row[4]).strip().upper().replace("-R", " R")
        edge = {
            "from": {"framework": "csf_1_1", "id": str(row[0]).strip().upper()},
            "to": {"framework": "nerc_cip", "id": cip_id},
            "relation": "direct",
            "relationship": str(row[3]).strip(),
            "strength_of_relationship": int(row[9]),
        }
        edge.update(_edge_base("nerc_csf_1_1", source_hash, row_number, retrieved_at))
        edges.append(edge)
    if len(edges) != 324:
        raise ValueError(f"expected all 324 NERC OLIR pairs, found {len(edges)}")
    return edges


def _csf_bridge_edges(payload: bytes, source_hash: str, retrieved_at: str) -> list[dict[str, Any]]:
    rows = _workbook(payload)[_SOURCES["nist_csf_2_0_to_1_1"]["sheet"]].iter_rows(values_only=True)
    edges = []
    for row_number, row in enumerate(rows, start=1):
        if row_number == 1 or not (row[0] and row[2]):
            continue
        edge = {
            "from": {"framework": "csf_2_0", "id": str(row[0]).strip().upper()},
            "to": {"framework": "csf_1_1", "id": str(row[2]).strip().upper()},
            "relation": "direct",
            "relationship": None,
            "relationship_note": "The OLIR row publishes a mapping but no relationship type.",
        }
        edge.update(_edge_base("nist_csf_2_0_to_1_1", source_hash, row_number, retrieved_at))
        edges.append(edge)
    if len(edges) != 185:
        raise ValueError(f"expected 185 populated NIST CSF version pairs, found {len(edges)}")
    return edges


def _normalized_control(raw: str) -> str | None:
    match = re.fullmatch(r"([A-Za-z]{2})-(\d+)(?:\s*\(\s*(\d+)\s*\))?", raw)
    if not match:
        return None
    control = f"{match.group(1).upper()}-{int(match.group(2))}"
    return f"{control}.{int(match.group(3))}" if match.group(3) else control


def _nist_edges(
    payload: bytes, source_hash: str, retrieved_at: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows = _workbook(payload)[_SOURCES["nist_csf_2_0_800_53"]["sheet"]].iter_rows(values_only=True)
    edges = []
    excluded = []
    seen: set[tuple[str, str]] = set()
    for row_number, row in enumerate(rows, start=1):
        if row_number < 3:
            continue
        match = re.match(r"^([A-Z]{2}\.[A-Z]{2}-\d{2}):", str(row[2] or "").strip())
        if not match:
            continue
        for reference in str(row[4] or "").splitlines():
            if not reference.startswith("SP 800-53 Rev 5.2.0:"):
                continue
            raw = reference.split(":", 1)[1].strip()
            control = _normalized_control(raw)
            if not control:
                if re.fullmatch(r"[A-Za-z]{2}", raw):
                    excluded.append(
                        {
                            "csf_id": match.group(1),
                            "family_reference": raw,
                            "source_row": row_number,
                        }
                    )
                continue
            pair = (match.group(1), control)
            if pair in seen:
                raise ValueError(f"duplicate NIST informative-reference pair: {pair}")
            seen.add(pair)
            edge = {
                "from": {"framework": "csf_2_0", "id": pair[0]},
                "to": {"framework": "nist_800_53", "id": pair[1]},
                "relation": "direct",
                "relationship": "related/intersecting",
                "relationship_note": "Implementation label; NIST publishes no relation type.",
            }
            edge.update(_edge_base("nist_csf_2_0_800_53", source_hash, row_number, retrieved_at))
            edges.append(edge)
    if len(edges) != 737 or len(excluded) != 3:
        raise ValueError(
            f"expected 737 control edges and 3 family-only refs, found {len(edges)} and {len(excluded)}"
        )
    return edges, excluded


def _catalog_ids() -> dict[str, set[str]]:
    catalogs = {}
    for framework, filename in (("csf_2_0", "csf_2_0"), ("nist_800_53", "nist_800_53_rev5")):
        payload = json.loads((_DATA / f"{filename}.json").read_text(encoding="utf-8"))
        catalogs[framework] = {str(control).upper() for control in payload.get("controls", {})}
    register = json.loads((_DATA / "nerc_cip_register.json").read_text(encoding="utf-8"))
    catalogs["nerc_cip"] = {
        f"{node['standard']} {node['requirement']}".upper() for node in register.get("nodes", [])
    }
    return catalogs


def _validate_nist_edges(edges: list[dict[str, Any]], catalog_ids: dict[str, set[str]]) -> None:
    for edge in edges:
        for endpoint in (edge["from"], edge["to"]):
            framework = endpoint["framework"]
            if endpoint["id"] not in catalog_ids.get(framework, set()):
                raise ValueError(
                    f"NIST edge does not resolve in bundled {framework}: {endpoint['id']}"
                )


def _pack_edge_rows(edges: list[dict[str, Any]]) -> dict[str, list[list[Any]]]:
    packed: dict[str, list[list[Any]]] = {source: [] for source in _SOURCES}
    for edge in edges:
        values = {
            "from_id": edge["from"]["id"],
            "to_id": edge["to"]["id"],
            **edge,
        }
        columns = _SOURCES[edge["source"]]["edge_columns"]
        packed[edge["source"]].append([values.get(name) for name in columns])
    return packed


def build_crosswalk(fetch_sources: bool = False) -> dict[str, Any]:
    payloads = {key: _source_bytes(key, fetch_sources) for key in _SOURCES}
    hashes = {key: _sha256(payload) for key, payload in payloads.items()}
    retrieved = {key: _source_timestamp(key) for key in _SOURCES}
    edges = _nerc_edges(payloads["nerc_csf_1_1"], hashes["nerc_csf_1_1"], retrieved["nerc_csf_1_1"])
    edges += _csf_bridge_edges(
        payloads["nist_csf_2_0_to_1_1"],
        hashes["nist_csf_2_0_to_1_1"],
        retrieved["nist_csf_2_0_to_1_1"],
    )
    nist_edges, excluded = _nist_edges(
        payloads["nist_csf_2_0_800_53"],
        hashes["nist_csf_2_0_800_53"],
        retrieved["nist_csf_2_0_800_53"],
    )
    edges += nist_edges
    counts = Counter(edge["source"] for edge in edges)
    catalog_ids = _catalog_ids()
    _validate_nist_edges(nist_edges, catalog_ids)
    sources = {
        key: {
            **value,
            "sha256": hashes[key],
            "retrieved_at": retrieved[key],
            "pinned_snapshot_sha256": value["sha256"],
            **(
                {"pinned_content_sha256": _CSF2_CONTROL_EDGE_SHA256}
                if key == "nist_csf_2_0_800_53"
                else {}
            ),
        }
        for key, value in _SOURCES.items()
    }
    data = {
        "schema_version": 2,
        "coverage": "pinned published-source edges",
        "retrieved_at": max(retrieved.values()),
        "frameworks": sorted(
            {
                source[side]
                for source in sources.values()
                for side in ("from_framework", "to_framework")
            }
        ),
        "source_edge_counts": dict(sorted(counts.items())),
        "excluded_source_references": {
            "reason": "family-only NIST references are not control-level edges",
            "source": "nist_csf_2_0_800_53",
            "columns": ["csf_id", "family_reference", "source_row"],
            "count": len(excluded),
            "items": [
                [item["csf_id"], item["family_reference"], item["source_row"]] for item in excluded
            ],
        },
        "sources": sources,
        "edge_rows": _pack_edge_rows(edges),
    }
    (_DATA / "crosswalk.json").write_text(
        json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    from portal.modules.compliance.core.cip_register import Register, derive_crosswalk

    derived = derive_crosswalk(Register.load())
    return {
        "crosswalk": str(_DATA / "crosswalk.json"),
        "edge_count": len(edges),
        "source_edge_counts": dict(sorted(counts.items())),
        "excluded_family_references": len(excluded),
        "cip_register_entries": len(derived.get("requirements", {})),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--crosswalk-only",
        action="store_true",
        help="build the crosswalk without refreshing catalogs",
    )
    parser.add_argument(
        "--fetch-crosswalk-sources",
        action="store_true",
        help="download and verify pinned crosswalk workbooks",
    )
    args = parser.parse_args()
    result: dict[str, Any] = {}
    if not args.crosswalk_only:
        from portal.modules.compliance.tools.compliance_mcp import refresh_catalogs

        result["catalog_refresh"] = refresh_catalogs()
    try:
        result["crosswalk_build"] = build_crosswalk(args.fetch_crosswalk_sources)
    except Exception as error:  # noqa: BLE001
        result["crosswalk_build"] = f"BLOCKED: {error}"
    print(json.dumps(result, indent=2))
    crosswalk_result = result["crosswalk_build"]
    if isinstance(crosswalk_result, str):
        return 1
    catalog_result = result.get("catalog_refresh", {}).get("results", {})
    return 0 if all("ok" in str(value) for value in catalog_result.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
