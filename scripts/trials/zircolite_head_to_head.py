#!/usr/bin/env python3
"""Bootstrap Zircolite v4.10.2 and run head-to-head Sigma diffs against Portal risk_hunt."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from portal.platform.uv_tool import find_uv, uv_argv

REPO_ROOT = Path(__file__).resolve().parents[2]
ZIRCOLITE_REPO_URL = "https://github.com/wagga40/Zircolite.git"
DEFAULT_ZIRCOLITE_TAG = "v4.10.2"
DEFAULT_ZIRCOLITE_DIR = REPO_ROOT / "data" / "trials" / "Zircolite"
DEFAULT_OUT_DIR = REPO_ROOT / "results" / "trials" / "zircolite_head_to_head"
DEFAULT_START = "2017-08-24T00:00:00Z"
DEFAULT_END = "2017-08-25T00:00:00Z"
DEFAULT_INDEXES = ("botsv2",)
_SOURCETYPE_CHANNELS = {
    "wineventlog:application": "Application",
    "wineventlog:directory-service": "Directory Service",
    "wineventlog:security": "Security",
    "wineventlog:system": "System",
    "xmlwineventlog:microsoft-windows-sysmon/operational": "Microsoft-Windows-Sysmon/Operational",
}


def _default_sigma_rules_dir() -> Path:
    ai_out = Path(os.environ.get("AI_OUTPUT_DIR", os.path.expanduser("~/AI_Output"))).expanduser()
    return (ai_out / "review" / "sigmahq" / "rules").resolve()


def _target_python_spec() -> str:
    # Zircolite v4.10.2 pyproject requires >=3.12 and README supports 3.12-3.14 (not 3.15).
    if sys.version_info[:2] in {(3, 12), (3, 13), (3, 14)}:
        return f"{sys.version_info[0]}.{sys.version_info[1]}"
    return "3.13"


def _verify_lgpl3_license(zdir: Path) -> str:
    license_path = zdir / "LICENSE"
    if not license_path.is_file():
        raise FileNotFoundError(f"Missing LICENSE file in {zdir}")
    text = license_path.read_text(encoding="utf-8", errors="replace")
    if "GNU LESSER GENERAL PUBLIC LICENSE" not in text or "Version 3" not in text:
        raise ValueError(f"Unexpected Zircolite LICENSE contents in {license_path}")
    return "LGPL-3.0-or-later"


def _run_checked(cmd: list[str], cwd: Path | None = None) -> None:
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Command exited {proc.returncode}: {' '.join(cmd)}")


def cmd_bootstrap(args: argparse.Namespace) -> int:
    zdir = Path(args.zircolite_dir).expanduser().resolve()
    py_spec = args.python or _target_python_spec()
    clone_cmd = [
        "git",
        "clone",
        "--depth",
        "1",
        "--branch",
        args.tag,
        ZIRCOLITE_REPO_URL,
        str(zdir),
    ]
    sync_cmd = uv_argv("sync", "--python", py_spec)
    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "arch": platform.machine(),
                    "zircolite_dir": str(zdir),
                    "tag": args.tag,
                    "clone_cmd": shlex.join(clone_cmd) if not zdir.exists() else None,
                    "sync_cmd": f"(cd {shlex.quote(str(zdir))} && {shlex.join(sync_cmd)})",
                },
                indent=2,
            )
        )
        return 0

    if find_uv() is None:
        raise RuntimeError("uv must be installed to bootstrap Zircolite")
    if not zdir.exists():
        zdir.parent.mkdir(parents=True, exist_ok=True)
        _run_checked(clone_cmd)
    license_id = _verify_lgpl3_license(zdir)
    _run_checked(sync_cmd, cwd=zdir)
    venv_python = zdir / ".venv" / "bin" / "python"
    if not venv_python.is_file():
        raise RuntimeError(f"Expected venv interpreter at {venv_python}")
    rules_dir = zdir / "rules"
    summary = {
        "status": "ready",
        "arch": platform.machine(),
        "zircolite_dir": str(zdir),
        "tag": args.tag,
        "license": license_id,
        "venv_python": str(venv_python),
        "default_ruleset": str(rules_dir / "rules_windows_merged.json")
        if (rules_dir / "rules_windows_merged.json").is_file()
        else None,
    }
    print(json.dumps(summary, indent=2))
    return 0


def _parse_windows_xml_fields(raw_text: str) -> dict[str, Any]:
    from portal.modules.security.core.investigator.risk_hunt import _defused_xml

    fromstring, defused_error = _defused_xml()
    try:
        root = fromstring(raw_text)
    except (ET.ParseError, defused_error):
        return {}
    fields: dict[str, Any] = {}
    for node in root.iter():
        name = node.tag.rsplit("}", 1)[-1]
        if name == "Data" and node.attrib.get("Name") and node.text is not None:
            fields.setdefault(node.attrib["Name"], node.text)
        elif name in {"EventID", "Computer", "Channel"} and node.text is not None:
            fields.setdefault(name, node.text)
        elif name == "TimeCreated" and node.attrib.get("SystemTime"):
            fields.setdefault("SystemTime", node.attrib["SystemTime"])
        elif name == "Provider" and node.attrib.get("Name"):
            fields.setdefault("Provider_Name", node.attrib["Name"])
    return fields


def _merge_raw_fields(event: dict[str, Any], raw_text: str) -> None:
    from portal.modules.security.core.investigator.risk_hunt import _flatten

    try:
        parsed = json.loads(raw_text)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        for key, value in _flatten(parsed).items():
            event.setdefault(key, value)
        return
    if raw_text.lstrip().startswith("<"):
        for key, value in _parse_windows_xml_fields(raw_text).items():
            event.setdefault(key, value)


def _fill_windows_aliases(event: dict[str, Any]) -> None:
    if "EventID" not in event and "EventCode" in event:
        event["EventID"] = event["EventCode"]
    if "Channel" not in event:
        st = str(event.get("sourcetype") or "").casefold()
        channel = event.get("LogName") or _SOURCETYPE_CHANNELS.get(st)
        if channel:
            event["Channel"] = channel
    if "Computer" not in event:
        computer = event.get("ComputerName") or event.get("host")
        if computer:
            event["Computer"] = computer
    if "SystemTime" not in event and event.get("_time") is not None:
        event["SystemTime"] = event["_time"]


def _flatten_splunk_row_for_zircolite(source_row: Mapping[str, Any]) -> dict[str, Any]:
    event = {str(k): v for k, v in source_row.items() if v not in (None, "")}
    raw_text = str(event.get("event_raw") or event.get("_raw") or "")
    if raw_text:
        _merge_raw_fields(event, raw_text)
    _fill_windows_aliases(event)
    return event


def _load_specs_for_export(rules_dir: Path) -> list[dict[str, Any]]:
    from portal.modules.security.core.investigator import risk_hunt as rh

    version_file = rules_dir.parent / "SIGMA_VERSION.txt"
    if version_file.is_file():
        commit = version_file.read_text(encoding="utf-8").strip()
        cached = rh._load_compiled_cache(commit, "sql")
        if cached is not None:
            return cached[0]
    specs, _unsupported, _failures, _ids = rh._rule_specs(rules_dir, None, "sql")
    return specs


_SAFE_SPL_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")
_MAX_EXPORT_FIELDS = 512
_MAX_EXPORT_FIELD_CHARS = 32_768


def _export_fields(specs: list[dict[str, Any]]) -> list[str]:
    from portal.modules.security.core.investigator import risk_hunt as rh

    fields = {field for spec in specs for field in spec.get("fields", ())}
    fields.update(name for names in rh._ENTITY_FIELDS.values() for name in names)
    fields.update(rh._MAPPING_HOST_FIELDS + rh._MAPPING_IP_FIELDS)
    fields.update(rh._SOURCE_IP_FIELDS + rh._DESTINATION_IP_FIELDS)
    fields.update(("eventName", "eventSource", "readOnly", "errorCode"))
    return sorted(fields, key=str.casefold)


def _event_export_query(window: Any, sources: Sequence[str], fields: Sequence[str]) -> str:
    """The bounded raw-event export query the Zircolite comparison scans (kept with this trial)."""
    from portal.modules.security.core.investigator import risk_hunt as rh

    selected: list[str] = []
    seen: set[str] = set()
    field_chars = 0
    for field in fields:
        if field in seen:
            continue
        if not _SAFE_SPL_FIELD.fullmatch(field):
            selected = ["*"]
            break
        field_chars += len(field) + 1
        if len(selected) >= _MAX_EXPORT_FIELDS or field_chars > _MAX_EXPORT_FIELD_CHARS:
            selected = ["*"]
            break
        seen.add(field)
        selected.append(field)
    if not selected:
        selected = ["*"]
    return (
        f"search earliest={window.start:.6f} latest={window.end:.6f} "
        f"{rh._source_clause(sources)} | spath input=_raw "
        "| rename _raw as event_raw | fields " + " ".join(selected)
    )


def _export_splunk_window_to_jsonl(
    *,
    indexes: tuple[str, ...],
    start: str,
    end: str,
    rules_dir: Path,
    jsonl_path: Path,
    insecure: bool,
) -> dict[str, Any]:
    from portal.modules.security.core.investigator import risk_hunt as rh
    from portal.modules.security.core.investigator.evidence_splunk import SplunkEvidence
    from portal.modules.security.core.investigator.jobs import window_of

    window = window_of(start, end)
    specs = _load_specs_for_export(rules_dir)
    source = SplunkEvidence(
        indexes=indexes,
        max_seconds=rh._MAX_SEARCH_SECONDS,
        max_rows=rh._MAX_EXPORT_ROWS,
        max_chars=rh._MAX_EXPORT_CHARS,
        max_cell_chars=rh._MAX_EXPORT_CELL,
        verify=False if insecure else None,
    )
    record: dict[str, Any] = {"source": {"kind": "splunk", "indexes": list(indexes)}}
    t0 = time.monotonic()
    sourcetypes, sources, _net, _cloud = rh._event_export_selection(source, record, specs, window)
    if not sources:
        raise RuntimeError(f"No eligible Splunk event sources in {indexes} for [{start}, {end}]")
    fields = [
        "_time",
        "index",
        "sourcetype",
        "source",
        "host",
        "event_raw",
        "EventCode",
        "LogName",
        "ComputerName",
        *_export_fields(specs),
    ]
    query = _event_export_query(window, sources, fields)
    rows_exported = 0
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("w", encoding="utf-8") as handle:

        def consume(page: Sequence[Mapping[str, Any]]) -> None:
            nonlocal rows_exported
            for row in page:
                flat = _flatten_splunk_row_for_zircolite(row)
                handle.write(json.dumps(flat, ensure_ascii=False) + "\n")
                rows_exported += 1

        result = source.query_pages(query, window, consume)
    export_seconds = round(time.monotonic() - t0, 3)
    if result.error or result.truncated:
        raise RuntimeError(
            f"Splunk export failed/truncated: {result.error or 'configured bound exceeded'}"
        )
    return {
        "export_seconds": export_seconds,
        "rows_exported": rows_exported,
        "sourcetypes": sourcetypes,
        "sources": sources,
        "jsonl_path": str(jsonl_path),
    }


def _run_zircolite_arm(
    *,
    target: Path,
    ruleset: Path,
    pipelines: list[str] | None,
    json_input: bool,
    after: str | None = None,
    before: str | None = None,
) -> dict[str, Any]:
    from portal.modules.detection.tools.detection_mcp import (
        _execute_zircolite,
        _resolve_zircolite_command,
    )

    resolved = _resolve_zircolite_command()
    if resolved is None:
        raise RuntimeError(
            "Zircolite CLI not found; run `bootstrap` or set ZIRCOLITE_BIN / ZIRCOLITE_DIR"
        )
    cmd, zdir = resolved
    return _execute_zircolite(
        cmd,
        zdir,
        target,
        ruleset,
        pipelines=pipelines,
        after=after,
        before=before,
        min_level=None,
        json_input=json_input,
        max_rules=100_000,
        max_matches_per_rule=3,
    )


def _poll_risk_hunt(run_id: str, timeout_seconds: float) -> dict[str, Any]:
    from portal.modules.security.core.investigator import risk_hunt as rh

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        st = rh.status(run_id)
        if st["status"] not in {"queued", "running"}:
            return rh._load(run_id)
        time.sleep(2.0)
    raise TimeoutError(f"risk_hunt {run_id} did not settle within {timeout_seconds}s")


def _parse_iso_seconds(start_iso: str | None, end_iso: str | None) -> float | None:
    if not start_iso or not end_iso:
        return None
    try:
        t0 = datetime.fromisoformat(start_iso)
        t1 = datetime.fromisoformat(end_iso)
        return round(max(0.0, (t1 - t0).total_seconds()), 3)
    except ValueError:
        return None


def _summarize_risk_hunt_record(record: dict[str, Any]) -> dict[str, Any]:
    matched: dict[str, dict[str, Any]] = {}
    for entity in record.get("entities") or ():
        for det in (entity.get("detections") or {}).values():
            rid = str(det.get("rule_id") or "")
            title = str(det.get("title") or "")
            key = rid or title
            entry = matched.setdefault(
                key,
                {
                    "id": rid,
                    "title": title,
                    "level": det.get("level", "unknown"),
                    "event_ids": set(),
                },
            )
            entry["event_ids"].update(det.get("event_ids") or ())
    rules = [
        {
            "id": val["id"],
            "title": val["title"],
            "level": val["level"],
            "count": len(val["event_ids"]),
        }
        for val in matched.values()
    ]
    cov = record.get("coverage") or {}
    return {
        "engine": "risk_hunt",
        "run_id": record.get("id"),
        "status": record.get("status"),
        "error": record.get("error"),
        "wall_seconds": _parse_iso_seconds(record.get("started_at"), record.get("finished_at")),
        "rules_compiled": cov.get("rules_compiled"),
        "exported_events": cov.get("exported_events"),
        "rules_evaluated": (cov.get("scoring") or {}).get("rules_evaluated"),
        "rules_matched": len(rules),
        "entity_count": len(record.get("entities") or ()),
        "flagged_count": sum(bool(e.get("flagged")) for e in record.get("entities") or ()),
        "rules": sorted(rules, key=lambda r: (str(r["title"]), str(r["id"]))),
    }


def _diff_detection_sets(
    zircolite_rules: list[dict[str, Any]], risk_hunt_rules: list[dict[str, Any]]
) -> dict[str, Any]:
    z_by_id = {
        str(r["id"]).strip().lower(): str(r.get("title") or "")
        for r in zircolite_rules
        if r.get("id")
    }
    r_by_id = {
        str(r["id"]).strip().lower(): str(r.get("title") or "")
        for r in risk_hunt_rules
        if r.get("id")
    }
    z_ids, r_ids = set(z_by_id), set(r_by_id)
    id_union = z_ids | r_ids

    z_titles = {str(r.get("title") or "").strip() for r in zircolite_rules if r.get("title")}
    r_titles = {str(r.get("title") or "").strip() for r in risk_hunt_rules if r.get("title")}
    title_union = z_titles | r_titles

    return {
        "by_rule_id": {
            "zircolite_count": len(z_ids),
            "risk_hunt_count": len(r_ids),
            "shared_count": len(z_ids & r_ids),
            "zircolite_only_count": len(z_ids - r_ids),
            "risk_hunt_only_count": len(r_ids - z_ids),
            "jaccard": round(len(z_ids & r_ids) / len(id_union), 4) if id_union else 1.0,
            "shared": sorted(z_ids & r_ids),
            "zircolite_only": [{"id": rid, "title": z_by_id[rid]} for rid in sorted(z_ids - r_ids)],
            "risk_hunt_only": [{"id": rid, "title": r_by_id[rid]} for rid in sorted(r_ids - z_ids)],
        },
        "by_title": {
            "zircolite_count": len(z_titles),
            "risk_hunt_count": len(r_titles),
            "shared_count": len(z_titles & r_titles),
            "zircolite_only": sorted(z_titles - r_titles),
            "risk_hunt_only": sorted(r_titles - z_titles),
            "jaccard": round(len(z_titles & r_titles) / len(title_union), 4)
            if title_union
            else 1.0,
        },
    }


def _configure_zircolite_env(zircolite_dir: str | None) -> None:
    if zircolite_dir:
        os.environ["ZIRCOLITE_DIR"] = str(Path(zircolite_dir).expanduser().resolve())


def _run_window_risk_hunt(
    args: argparse.Namespace, indexes: tuple[str, ...], z_rules: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if args.skip_risk_hunt:
        return None, None
    from portal.modules.security.core.investigator import risk_hunt as rh

    if args.risk_hunt_run_id:
        record = rh._load(args.risk_hunt_run_id)
    else:
        started = rh.start(args.start, args.end, indexes=list(indexes))
        record = _poll_risk_hunt(started["run_id"], args.timeout)
    rh_summary = _summarize_risk_hunt_record(record)
    return rh_summary, _diff_detection_sets(z_rules, rh_summary["rules"])


def _write_comparison_report(
    out_dir: Path,
    report: dict[str, Any],
    z_result: dict[str, Any],
    rh_summary: dict[str, Any] | None,
    diff: dict[str, Any] | None,
) -> None:
    out_file = out_dir / "comparison.json"
    out_file.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {
        "comparison_file": str(out_file),
        "zircolite_wall_seconds": z_result["wall_seconds"],
        "zircolite_total_arm_seconds": report.get("zircolite", {}).get("total_arm_seconds"),
        "zircolite_rules_matched": z_result["rules_matched"],
        "zircolite_matched_events": z_result["total_matched_events"],
        "risk_hunt_run_id": rh_summary["run_id"] if rh_summary else None,
        "risk_hunt_status": rh_summary["status"] if rh_summary else None,
        "risk_hunt_wall_seconds": rh_summary["wall_seconds"] if rh_summary else None,
        "risk_hunt_rules_matched": rh_summary["rules_matched"] if rh_summary else None,
        "diff_summary": diff["by_rule_id"] if diff else None,
    }
    print(json.dumps(summary, indent=2))


def cmd_run_window(args: argparse.Namespace) -> int:
    _configure_zircolite_env(args.zircolite_dir)
    out_dir = Path(args.out_dir).expanduser().resolve()
    rules_dir = Path(args.rules_dir).expanduser().resolve()
    indexes = tuple(args.indexes or DEFAULT_INDEXES)
    pipelines = list(args.pipelines) if args.pipelines else ["sysmon", "windows-logsources"]
    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "mode": "run-window",
                    "indexes": list(indexes),
                    "start": args.start,
                    "end": args.end,
                    "rules_dir": str(rules_dir),
                    "pipelines": pipelines,
                    "out_dir": str(out_dir),
                    "risk_hunt_run_id": args.risk_hunt_run_id,
                    "skip_risk_hunt": args.skip_risk_hunt,
                },
                indent=2,
            )
        )
        return 0
    if not rules_dir.exists():
        raise FileNotFoundError(f"Sigma ruleset not found: {rules_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = Path(args.jsonl).expanduser().resolve() if args.jsonl else out_dir / "events.jsonl"
    export_meta: dict[str, Any] = {"jsonl_path": str(jsonl_path), "export_seconds": 0.0}
    if not args.jsonl:
        export_meta = _export_splunk_window_to_jsonl(
            indexes=indexes,
            start=args.start,
            end=args.end,
            rules_dir=rules_dir,
            jsonl_path=jsonl_path,
            insecure=args.insecure,
        )
    z_result = _run_zircolite_arm(
        target=jsonl_path, ruleset=rules_dir, pipelines=pipelines, json_input=True
    )
    if "error" in z_result:
        raise RuntimeError(f"Zircolite arm failed: {z_result['error']}")
    rh_summary, diff = _run_window_risk_hunt(args, indexes, z_result["rules"])
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "window": {"start": args.start, "end": args.end},
        "indexes": list(indexes),
        "ruleset": str(rules_dir),
        "pipelines": pipelines,
        "export": export_meta,
        "zircolite": {
            **z_result,
            "total_arm_seconds": round(
                float(export_meta["export_seconds"]) + float(z_result["wall_seconds"]), 3
            ),
        },
        "risk_hunt": rh_summary,
        "diff": diff,
    }
    _write_comparison_report(out_dir, report, z_result, rh_summary, diff)
    return 0


def _build_duckdb_estate_from_evtx(evtx_path: Path, estate_path: Path) -> tuple[float, float, int]:
    from portal.modules.detection.tools.detection_mcp import _resolve_zircolite_command

    resolved = _resolve_zircolite_command()
    if resolved is None or resolved[1] is None:
        raise RuntimeError("Zircolite venv is required to decode .evtx into DuckDB estate")
    zdir = resolved[1]
    zpy = zdir / ".venv" / "bin" / "python"
    py_exe = str(zpy) if zpy.is_file() else sys.executable
    decoder = (
        "import json, pathlib, sys; from evtx import PyEvtxParser; "
        "p = pathlib.Path(sys.argv[1]); "
        "files = sorted(p.rglob('*.evtx')) if p.is_dir() else [p]; "
        "out = open(sys.argv[2], 'w', encoding='utf-8'); "
        "[out.write(json.dumps({'source': f.name, 'rec': r}) + '\\n') "
        "for f in files for r in PyEvtxParser(str(f)).records_json()]; "
        "out.close()"
    )
    jsonl_tmp = estate_path.with_suffix(".jsonl")
    _run_checked([py_exe, "-c", decoder, str(evtx_path), str(jsonl_tmp)])

    import duckdb

    estate_path.unlink(missing_ok=True)
    min_ts: float | None = None
    max_ts: float | None = None
    count = 0
    with duckdb.connect(str(estate_path)) as db:
        db.execute("CREATE TABLE events (t TIMESTAMP, host VARCHAR, source VARCHAR, raw VARCHAR)")
        batch: list[tuple[datetime, str, str, str]] = []
        with jsonl_tmp.open("r", encoding="utf-8") as handle:
            for line in handle:
                item = json.loads(line)
                rec = item["rec"]
                data = json.loads(rec["data"]) if isinstance(rec.get("data"), str) else rec["data"]
                sys_block = (data.get("Event") or {}).get("System") or {}
                ts_raw = (sys_block.get("TimeCreated") or {}).get("#attributes", {}).get(
                    "SystemTime"
                ) or rec.get("timestamp")
                if not ts_raw:
                    continue
                dt = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                epoch = dt.timestamp()
                min_ts = epoch if min_ts is None else min(min_ts, epoch)
                max_ts = epoch if max_ts is None else max(max_ts, epoch)
                host = str(sys_block.get("Computer") or "evtx-host")
                channel = str(sys_block.get("Channel") or item["source"])
                source = (
                    f"WinEventLog:{channel}" if not channel.startswith("WinEventLog") else channel
                )
                batch.append((dt.replace(tzinfo=None), host, source, json.dumps(data)))
                count += 1
                if len(batch) >= 1000:
                    db.executemany("INSERT INTO events VALUES (?, ?, ?, ?)", batch)
                    batch.clear()
        if batch:
            db.executemany("INSERT INTO events VALUES (?, ?, ?, ?)", batch)
    jsonl_tmp.unlink(missing_ok=True)
    if min_ts is None or max_ts is None:
        raise RuntimeError(f"No timestamped EVTX records decoded from {evtx_path}")
    return min_ts, max_ts + 1.0, count


def _run_evtx_risk_hunt(
    args: argparse.Namespace, evtx_path: Path, out_dir: Path, z_rules: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not args.compare_risk_hunt:
        return None, None
    from portal.modules.security.core.investigator import risk_hunt as rh

    estate_path = (
        Path(args.estate).expanduser().resolve() if args.estate else out_dir / "evtx_estate.duckdb"
    )
    start_ts: float | str
    end_ts: float | str
    if args.estate and args.after and args.before:
        start_ts, end_ts = args.after, args.before
    else:
        start_ts, end_ts, _cnt = _build_duckdb_estate_from_evtx(evtx_path, estate_path)
        start_ts = args.after or start_ts
        end_ts = args.before or end_ts
    started = rh.start(start_ts, end_ts, estate=str(estate_path))
    record = _poll_risk_hunt(started["run_id"], args.timeout)
    rh_summary = _summarize_risk_hunt_record(record)
    return rh_summary, _diff_detection_sets(z_rules, rh_summary["rules"])


def cmd_run_evtx(args: argparse.Namespace) -> int:
    _configure_zircolite_env(args.zircolite_dir)
    evtx_path = Path(args.evtx).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    pipelines = list(args.pipelines) if args.pipelines else ["sysmon", "windows-logsources"]
    ruleset = Path(args.rules_dir).expanduser().resolve() if args.rules_dir else None
    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "mode": "run-evtx",
                    "evtx": str(evtx_path),
                    "ruleset": str(ruleset) if ruleset else "default",
                    "pipelines": pipelines,
                    "compare_risk_hunt": args.compare_risk_hunt,
                    "out_dir": str(out_dir),
                },
                indent=2,
            )
        )
        return 0
    if not evtx_path.exists():
        raise FileNotFoundError(f"EVTX target not found: {evtx_path}")
    from portal.modules.detection.tools.detection_mcp import (
        _resolve_zircolite_command,
        _resolve_zircolite_ruleset,
    )

    resolved = _resolve_zircolite_command()
    if resolved is None:
        raise RuntimeError("Zircolite CLI not found; run `bootstrap` first")
    resolved_ruleset = _resolve_zircolite_ruleset(
        str(ruleset) if ruleset else None, evtx_path.parent, resolved[1]
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    z_result = _run_zircolite_arm(
        target=evtx_path,
        ruleset=resolved_ruleset,
        pipelines=pipelines,
        json_input=False,
        after=args.after,
        before=args.before,
    )
    if "error" in z_result:
        raise RuntimeError(f"Zircolite arm failed: {z_result['error']}")
    rh_summary, diff = _run_evtx_risk_hunt(args, evtx_path, out_dir, z_result["rules"])
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "evtx": str(evtx_path),
        "ruleset": str(resolved_ruleset),
        "pipelines": pipelines,
        "zircolite": z_result,
        "risk_hunt": rh_summary,
        "diff": diff,
    }
    _write_comparison_report(out_dir, report, z_result, rh_summary, diff)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Bootstrap Zircolite v4.10.2 and run head-to-head Sigma diffs vs risk_hunt."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    boot = sub.add_parser("bootstrap", help="Clone Zircolite, verify LGPL-3.0, and uv sync")
    boot.add_argument("--zircolite-dir", default=str(DEFAULT_ZIRCOLITE_DIR))
    boot.add_argument("--tag", default=DEFAULT_ZIRCOLITE_TAG)
    boot.add_argument("--python", default=None)
    boot.add_argument("--dry-run", action="store_true")
    boot.set_defaults(func=cmd_bootstrap)

    win = sub.add_parser("run-window", help="Head-to-head Splunk window diff vs risk_hunt")
    win.add_argument("--zircolite-dir", default=str(DEFAULT_ZIRCOLITE_DIR))
    win.add_argument("--indexes", nargs="+", default=list(DEFAULT_INDEXES))
    win.add_argument("--start", default=DEFAULT_START)
    win.add_argument("--end", default=DEFAULT_END)
    win.add_argument("--rules-dir", default=str(_default_sigma_rules_dir()))
    win.add_argument("--pipelines", nargs="+", default=None)
    win.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    win.add_argument("--jsonl", default=None, help="Existing JSONL export (skip Splunk export)")
    win.add_argument("--risk-hunt-run-id", default=None, help="Existing risk_hunt run_id")
    win.add_argument("--skip-risk-hunt", action="store_true")
    win.add_argument("--timeout", type=float, default=900.0)
    win.add_argument("--insecure", action="store_true")
    win.add_argument("--dry-run", action="store_true")
    win.set_defaults(func=cmd_run_window)

    evtx = sub.add_parser(
        "run-evtx", help="Run Zircolite on raw .evtx and optionally diff vs risk_hunt"
    )
    evtx.add_argument("--evtx", required=True, help="Path to .evtx file or directory")
    evtx.add_argument("--zircolite-dir", default=str(DEFAULT_ZIRCOLITE_DIR))
    evtx.add_argument("--rules-dir", default=None, help="Rules JSON or Sigma YAML directory")
    evtx.add_argument("--pipelines", nargs="+", default=None)
    evtx.add_argument("--after", default=None)
    evtx.add_argument("--before", default=None)
    evtx.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    evtx.add_argument("--compare-risk-hunt", action="store_true")
    evtx.add_argument("--estate", default=None, help="Existing DuckDB estate matching --evtx")
    evtx.add_argument("--timeout", type=float, default=900.0)
    evtx.add_argument("--dry-run", action="store_true")
    evtx.set_defaults(func=cmd_run_evtx)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
