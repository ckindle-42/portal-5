#!/usr/bin/env python3
"""Regenerate the local MITRE ATT&CK (Enterprise + ICS) and D3FEND catalogs.

Fetches official bundles from ``mitre-attack/attack-stix-data`` and
``d3fend.mitre.org`` and writes compact JSON snapshots under
``portal/modules/security/core/siem/`` with a ``_meta`` block carrying
``version`` and ``last_modified`` stamps readable by ``mitre_mcp`` and
``blue.py``.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

_ENTERPRISE_URL = (
    "https://raw.githubusercontent.com/mitre-attack/attack-stix-data/"
    "master/enterprise-attack/enterprise-attack.json"
)
_ICS_URL = (
    "https://raw.githubusercontent.com/mitre-attack/attack-stix-data/"
    "master/ics-attack/ics-attack.json"
)
_D3FEND_ONTOLOGY_URL = "https://d3fend.mitre.org/ontologies/d3fend.json"
_D3FEND_VERSION_URL = "https://d3fend.mitre.org/api/version.json"

_SIEM_DIR = (
    Path(__file__).resolve().parents[1] / "portal" / "modules" / "security" / "core" / "siem"
)
_ENTERPRISE_OUT = _SIEM_DIR / "mitre_attack_techniques.json"
_ICS_OUT = _SIEM_DIR / "mitre_ics_techniques.json"
_D3FEND_OUT = _SIEM_DIR / "mitre_d3fend_techniques.json"


def _fetch_json(url: str) -> Any:
    print(f"fetching {url}")
    with urllib.request.urlopen(url, timeout=60) as fh:  # noqa: S310
        return json.load(fh)


def _clean_desc(text: str) -> str:
    first = (text or "").split("\n")[0].strip()
    first = re.sub(r"\(Citation:[^)]*\)", "", first)
    first = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", first)
    return re.sub(r"\s+", " ", first).strip()


def _external_id(obj: dict[str, Any]) -> str:
    ext = next(
        (r for r in obj.get("external_references", []) if r.get("source_name") == "mitre-attack"),
        None,
    )
    return str(ext["external_id"]) if ext and ext.get("external_id") else ""


def _retired_map(bundle: dict[str, Any], current: set[str]) -> dict[str, list[Any]]:
    """Revoked/deprecated technique IDs mapped to current successor IDs."""
    by_stix = {o["id"]: o for o in bundle.get("objects", []) if isinstance(o, dict) and o.get("id")}
    revoked_by: dict[str, list[str]] = {}
    for obj in bundle.get("objects", []):
        if obj.get("type") != "relationship" or obj.get("relationship_type") != "revoked-by":
            continue
        if obj.get("revoked"):
            continue
        src, tgt = by_stix.get(obj.get("source_ref")), by_stix.get(obj.get("target_ref"))
        sid, tid = _external_id(src or {}), _external_id(tgt or {})
        if sid and tid:
            revoked_by.setdefault(sid, []).append(tid)
    retired: dict[str, dict[str, Any]] = {}
    for obj in bundle.get("objects", []):
        if obj.get("type") != "attack-pattern":
            continue
        if not (obj.get("revoked") or obj.get("x_mitre_deprecated")):
            continue
        eid = _external_id(obj)
        if eid:
            retired[eid] = {"name": str(obj.get("name") or eid), "next": revoked_by.get(eid, [])}

    def _resolve(tid: str, seen: set[str]) -> list[str]:
        if tid in current:
            return [tid]
        if tid in seen:
            return []
        seen.add(tid)
        out: list[str] = []
        for nxt in retired.get(tid, {}).get("next", []):
            for item in _resolve(str(nxt), seen):
                if item not in out:
                    out.append(item)
        return out

    return {eid: [info["name"], _resolve(eid, set())] for eid, info in sorted(retired.items())}


def _extract_collection_meta(bundle: dict[str, Any], matrix: str) -> tuple[str, str]:
    col: dict[str, Any] = next(
        (o for o in bundle.get("objects", []) if o.get("type") == "x-mitre-collection"),
        {},
    )
    version = str(col.get("x_mitre_version") or "")
    modified = str(col.get("modified") or "")
    if not version:
        raise RuntimeError(f"missing x_mitre_version in {matrix} bundle")
    return version, modified


def _build_enterprise(bundle: dict[str, Any]) -> dict[str, Any]:
    version, modified = _extract_collection_meta(bundle, "enterprise")
    tactics: dict[str, list[str]] = {}
    tactic_names: list[str] = []
    platforms: list[str] = []
    techs: dict[str, list[Any]] = {}

    for obj in bundle.get("objects", []):
        if obj.get("revoked") or obj.get("x_mitre_deprecated"):
            continue
        ext = next(
            (
                r
                for r in obj.get("external_references", [])
                if r.get("source_name") == "mitre-attack"
            ),
            None,
        )
        if not ext:
            continue
        eid = ext["external_id"]
        otype = obj.get("type")
        if otype == "x-mitre-tactic":
            shortname = obj.get("x_mitre_shortname", "")
            tactics[eid] = [obj["name"], shortname]
            if shortname and shortname not in tactic_names:
                tactic_names.append(shortname)
        elif otype == "attack-pattern":
            phases = [
                p["phase_name"]
                for p in obj.get("kill_chain_phases", [])
                if p.get("kill_chain_name") == "mitre-attack"
            ]
            plats = list(obj.get("x_mitre_platforms", []))
            for sn in phases:
                if sn not in tactic_names:
                    tactic_names.append(sn)
            for pl in plats:
                if pl not in platforms:
                    platforms.append(pl)
            techs[eid] = [
                obj["name"],
                [tactic_names.index(sn) for sn in phases],
                [platforms.index(pl) for pl in plats],
                _clean_desc(obj.get("description") or ""),
            ]

    return {
        "_meta": {
            "matrix": "enterprise",
            "version": version,
            "last_modified": modified,
            "tactics": {k: tactics[k] for k in sorted(tactics)},
            "tactic_names": tactic_names,
            "platforms": platforms,
        },
        "_retired": _retired_map(bundle, set(techs)),
        **{k: techs[k] for k in sorted(techs)},
    }


def _build_ics(bundle: dict[str, Any]) -> dict[str, Any]:
    version, modified = _extract_collection_meta(bundle, "ics")
    tactics: dict[str, list[str]] = {}
    techs: dict[str, dict[str, Any]] = {}

    for obj in bundle.get("objects", []):
        if obj.get("revoked") or obj.get("x_mitre_deprecated"):
            continue
        ext = next(
            (
                r
                for r in obj.get("external_references", [])
                if r.get("source_name") == "mitre-attack"
            ),
            None,
        )
        if not ext:
            continue
        eid = ext["external_id"]
        otype = obj.get("type")
        if otype == "x-mitre-tactic":
            tactics[eid] = [obj["name"], obj.get("x_mitre_shortname", "")]
        elif otype == "attack-pattern":
            phases = [
                p["phase_name"]
                for p in obj.get("kill_chain_phases", [])
                if p.get("kill_chain_name") == "mitre-ics-attack"
            ]
            entry: dict[str, Any] = {
                "name": obj["name"],
                "tactics": phases,
                "platforms": obj.get("x_mitre_platforms", []),
                "description": _clean_desc(obj.get("description") or ""),
            }
            ds = obj.get("x_mitre_data_sources") or []
            if ds:
                entry["data_sources"] = ds
            det = (obj.get("x_mitre_detection") or "").strip()
            if det:
                entry["detection"] = det
            techs[eid] = entry

    return {
        "_meta": {
            "matrix": "ics",
            "version": version,
            "last_modified": modified,
            "tactics": {k: tactics[k] for k in sorted(tactics)},
        },
        "_retired": _retired_map(bundle, set(techs)),
        **{k: techs[k] for k in sorted(techs)},
    }


def _build_d3fend(ontology: dict[str, Any], ver_info: dict[str, Any]) -> dict[str, Any]:
    techs: dict[str, str] = {}
    for node in ontology.get("@graph", []):
        did = node.get("d3f:d3fend-id")
        if not did or not isinstance(did, str):
            continue
        label = node.get("rdfs:label", "")
        if isinstance(label, dict):
            label = label.get("@value", "")
        techs[did] = str(label or did)

    return {
        "_meta": {
            "matrix": "d3fend",
            "version": str(ver_info.get("ontology_version") or ver_info.get("version") or ""),
            "last_modified": str(ver_info.get("release_date") or ""),
        },
        **{k: techs[k] for k in sorted(techs)},
    }


def _write_compact(path: Path, payload: dict[str, Any]) -> int:
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def main() -> int:
    ent = _build_enterprise(_fetch_json(_ENTERPRISE_URL))
    ent_bytes = _write_compact(_ENTERPRISE_OUT, ent)
    print(
        f"wrote {sum(1 for k in ent if not str(k).startswith('_'))} Enterprise techniques (v{ent['_meta']['version']}) "
        f"-> {_ENTERPRISE_OUT.relative_to(Path.cwd())} ({ent_bytes} B)"
    )

    ics = _build_ics(_fetch_json(_ICS_URL))
    ics_bytes = _write_compact(_ICS_OUT, ics)
    print(
        f"wrote {sum(1 for k in ics if not str(k).startswith('_'))} ICS techniques (v{ics['_meta']['version']}) "
        f"-> {_ICS_OUT.relative_to(Path.cwd())} ({ics_bytes} B)"
    )

    d3f = _build_d3fend(_fetch_json(_D3FEND_ONTOLOGY_URL), _fetch_json(_D3FEND_VERSION_URL))
    d3f_bytes = _write_compact(_D3FEND_OUT, d3f)
    print(
        f"wrote {len(d3f) - 1} D3FEND techniques (v{d3f['_meta']['version']}) "
        f"-> {_D3FEND_OUT.relative_to(Path.cwd())} ({d3f_bytes} B)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
