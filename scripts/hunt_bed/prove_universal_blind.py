#!/usr/bin/env python3
"""Run and score the held-out Universal Hunt proof corpora."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
if TYPE_CHECKING:
    from scripts.hunt_bed.score_cases import _digest, _stage
else:
    from score_cases import _digest, _stage  # noqa: E402

from portal.modules.security.core.hunt.notables import __main__ as hunt_cli  # noqa: E402
from portal.modules.security.core.hunt.notables.knowledge import (  # noqa: E402
    PROOF_INDEXES as KNOWLEDGE_PROOF_INDEXES,
)
from portal.modules.security.core.hunt.notables.run import (  # noqa: E402
    DEFAULT_GENERATORS,
    default_search,
    reset_ledger,
)
from portal.modules.security.core.hunt.notables.similar import SIMILAR_GENERATOR  # noqa: E402
from portal.modules.security.core.hunt.notables.verdicts import (
    stage4_verdicts_enabled,  # noqa: E402
)

KEY_PATHS = {
    "hb_flaws_aws": ("flaws_manifest/keys.jsonl", "flaws_aws_key.jsonl"),
    "hb_ait_wardbeck": ("ait_wardbeck_key.json",),
    "hb_ait_wilson": ("ait_wilson_key.json",),
    "hb_uwf_zeek24": ("UWF-ZeekData24_key.json",),
    "hb_lmd_2023": ("LMD-2023_key.json",),
    "hb_ics_pcap": ("ICS-pcap_key.json",),
}
PROOF_INDEXES = tuple(sorted(KNOWLEDGE_PROOF_INDEXES))
HUNT_STAGES = ("cards", "behaviours", "notables", "relate")
TOP_K = (10, 25, 50, 100)
WINDOW_SLACK_SECONDS = 60.0
EVIDENCE_EXCERPT_CHARS = 400  # the hunt's retained evidence prefix; full raws come from the store
CAUSE_CUT = 50  # the audit's findings cut: surfaced-below vs missed
TRACE_CUT = 50  # the audit's first-50 slice for trace counts
STORE_HEAD_CHARS = 64  # store prefix bucket resolving excerpt references
_SOURCE_IN_QUERY = re.compile(r'source="([^"]+)"')
CAUSE_RULE = (
    "per labelled step or attack at the @50 cut (rank = position in the side's delivered list): "
    "surfaced_below_cut = first credited rank sits above the cut (first_rank kept); "
    "read_not_surfaced = the store holds a matching event but no delivered row credits it; "
    "read_cut_short = no store match and a ledger read of its source was capped or declined; "
    "never_read = no store match and no such read. Surfacing credit: a row is credited when its "
    "own evidence resolves to a stored event that carries a labelled unit, from one of the row's "
    "own sources (any member's, for a case) and inside the row's window ±60s — notables and cases alike, every key shape — so a "
    "row's credit here can differ from the score's digest-based credit."
)
TRACE_RULE = (
    "a delivered row is traced when at least one evidence reference (raw_sha256, or a raw/line "
    "prefix) resolves to a store event whose source equals the row's anchor source and whose "
    "time sits inside the row's window ±60s — so untraced means the row shows no evidence from "
    "its own anchor. Anchor: notable source_id; case anchor-episode member, else first episode "
    "member, else first member source. Row reasons: no_reference, no_anchor, "
    "reference_not_in_store (no reference resolves), foreign_source (references resolve but "
    "none from the anchor's source), outside_window; reference_failures counts every reference."
)


@dataclass(frozen=True)
class AttackWindow:
    """One attack step's source interval. Host and path constrain only when known."""

    unit: str
    host: str
    log_path: str
    start: float
    end: float


@dataclass
class KeyData:
    """Out-of-band truth projected into reusable scorer inputs."""

    unit_kind: str
    scoring_method: str
    units: dict[str, str] = field(default_factory=dict)
    unit_hosts: dict[str, str] = field(default_factory=dict)
    unit_sources: dict[str, set[str]] = field(default_factory=dict)
    intervals: list[AttackWindow] = field(default_factory=list)
    digest_units: dict[str, set[str]] = field(default_factory=dict)


def canonical_index(index: str) -> str:
    """Return a canonical Universal Hunt proof-index name."""
    clean = index.strip().casefold()
    if clean not in KNOWLEDGE_PROOF_INDEXES:
        raise ValueError(f"{index!r} is not a Universal Hunt proof index")
    return clean


def resolve_key_path(index: str, keys_dir: Path) -> Path | None:
    """Resolve an index's out-of-band key file, or None when it has none yet."""
    canonical = canonical_index(index)
    for name in KEY_PATHS.get(canonical, ()):
        candidate = keys_dir / name
        if candidate.is_file():
            return candidate
    return None


def _flag(value: str | None) -> bool:
    return (value or "").strip().casefold() in {"1", "true", "yes", "on"}


def validate_blind_mode(
    *,
    knowledge_store: Path | None = None,
    enabled: Sequence[str] = DEFAULT_GENERATORS,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Reject any configuration that can attach known-answer material to the hunt."""
    env = os.environ if environ is None else environ
    if knowledge_store is not None:
        raise ValueError("blind proof refuses a knowledge_store argument")
    if SIMILAR_GENERATOR in enabled:
        raise ValueError("blind proof refuses the similar_to_known generator")
    if (env.get("PORTAL_HUNT_KNOWLEDGE_STORE") or "").strip():
        raise ValueError("blind proof refuses PORTAL_HUNT_KNOWLEDGE_STORE")
    if (env.get("PORTAL_HUNT_KNOWLEDGE_FAMILIES") or "").strip():
        raise ValueError("blind proof refuses PORTAL_HUNT_KNOWLEDGE_FAMILIES")
    stage4 = _flag(env.get("PORTAL_HUNT_STAGE4_VERDICTS"))
    if stage4:
        raise ValueError(
            "blind proof refuses Stage 4 verdicts: relate requires PORTAL_HUNT_KNOWLEDGE_STORE"
        )
    return stage4


def run_hunt(
    index: str,
    out: Path,
    search: Any,
    *,
    start: float = 0.0,
    end: float | None = None,
    knowledge_store: Path | None = None,
    stage_runner: Any = None,
) -> None:
    """Run the supported discovery-first stages without judge or knowledge feedback."""
    canonical = canonical_index(index)
    validate_blind_mode(knowledge_store=knowledge_store, enabled=DEFAULT_GENERATORS)
    end_time = time.time() + 1.0 if end is None else end
    runner = hunt_cli.main if stage_runner is None else stage_runner
    args = [
        "--index",
        canonical,
        "--out",
        str(out),
        "--start",
        str(start),
        "--end",
        str(end_time),
        "--generators",
        ",".join(DEFAULT_GENERATORS),
    ]
    for stage in HUNT_STAGES:
        stage_args = [*args, "--stage", stage]
        if stage == "relate":
            stage_args.append("--allow-proof")
        if runner(stage_args, search=search) != 0:
            raise RuntimeError(f"hunt stage {stage} failed for {canonical}")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _epoch(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        text = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.timestamp()


def _step_window(step: Mapping[str, Any], source: Mapping[str, Any]) -> tuple[float, float] | None:
    window = source.get("time_window") or step.get("time_window") or {}
    if not isinstance(window, Mapping):
        return None
    start = _epoch(window.get("start_epoch"))
    end = _epoch(window.get("end_epoch"))
    if start is None:
        start = _epoch(window.get("start"))
    if end is None:
        end = _epoch(window.get("end"))
    if start is None or end is None:
        return None
    return min(start, end), max(start, end)


def _host_known(host: str) -> bool:
    text = host.strip()
    return bool(text) and text.casefold() != "unknown"


def _host_matches(evidence_host: str, key_host: str) -> bool:
    if not _host_known(key_host):
        return True
    return evidence_host.replace("-", "_").casefold() == key_host.replace("-", "_").casefold()


def _path_matches(evidence_source: str, log_path: str) -> bool:
    """True when log_path is absent, or either path is a suffix of the other."""
    key = log_path.replace("\\", "/").strip().casefold().rstrip("/")
    if not key:
        return True
    evidence = evidence_source.replace("\\", "/").strip().casefold().rstrip("/")
    if not evidence:
        return False
    if evidence.endswith(key) or key.endswith(evidence):
        return True
    tail = key.rsplit("/", 1)[-1]
    return bool(tail) and (evidence.endswith("/" + tail) or evidence == tail)


def _overlaps(row: tuple[float, float], window: AttackWindow) -> bool:
    return row[0] <= window.end + WINDOW_SLACK_SECONDS and row[1] >= (
        window.start - WINDOW_SLACK_SECONDS
    )


def _load_json_key(path: Path) -> KeyData:
    payload = json.loads(path.read_text(encoding="utf-8"))
    result = KeyData(
        unit_kind="attack_windows",
        scoring_method=(
            "attack-step overlap of start_epoch..end_epoch ±60s; "
            "host when known; log_path suffix when present"
        ),
    )
    for step_no, step in enumerate(payload.get("attack_steps") or ()):
        if not isinstance(step, Mapping):
            continue
        name = str(step.get("step") or f"step-{step_no + 1}")
        sources = step.get("sources") or ()
        if not sources:
            sources = [{"host": host} for host in step.get("affected_hosts") or ()]
        for source_no, source in enumerate(sources):
            if not isinstance(source, Mapping):
                continue
            host = str(source.get("host") or "")
            source_name = str(source.get("log_path") or source.get("source") or "")
            unit = f"{name}|{host}|{source_name}|{source_no}"
            result.units[unit] = name
            result.unit_hosts[unit] = host
            result.unit_sources[unit] = {source_name}
            bounds = _step_window(step, source)
            if bounds is not None:
                result.intervals.append(AttackWindow(unit, host, source_name, bounds[0], bounds[1]))
    return result


def _load_flaws_key(path: Path, *, labels_fallback: bool = False) -> KeyData:
    result = KeyData(
        unit_kind="keyed_events",
        scoring_method="retained-line digest via score_cases._digest; excerpts can miss long rows",
    )
    for row in _read_jsonl(path):
        digest = str(row.get("digest") or "")
        scenario = str(row.get("scenario") or "")
        if not scenario and labels_fallback:
            labels = [str(label) for label in row.get("labels") or () if label]
            scenario = _stage(labels)
        if not digest or not scenario:
            continue
        unit = f"{digest}|{scenario}"
        result.units[unit] = scenario
        result.unit_hosts[unit] = str(row.get("host") or "")
        result.unit_sources[unit] = {str(row.get("source") or "")}
        result.digest_units.setdefault(digest, set()).add(unit)
    return result


def _load_zeek_manifest_key(path: Path, payload: Mapping[str, Any]) -> KeyData | None:
    """Exact line keys from the ingest manifest: digest -> tactic, Benign lines excluded."""
    manifest = path.parent / "uwf_zeek24_manifest" / "digests.jsonl"
    if not manifest.is_file():
        return None
    tactics = {
        str(name).replace("\\", "/").split("/")[0] for name in payload.get("label_files") or ()
    }
    result = KeyData(
        unit_kind="keyed_lines",
        scoring_method=(
            "exact ingest-manifest line digest (uwf_zeek24_manifest/digests.jsonl); "
            "full raws resolved from the run store; tactic from the label directory"
        ),
    )
    for raw in manifest.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        row = json.loads(raw)
        if not isinstance(row, list) or len(row) < 5:
            continue
        host, _source, _line, digest, label_path = row
        tactic = Path(str(label_path)).parent.name
        if tactic not in tactics:
            continue
        step = tactic.replace("_", " ")
        unit = f"{digest}|{step}"
        result.units[unit] = step
        result.unit_hosts[unit] = str(host)
        result.unit_sources[unit] = {str(_source)}
        result.digest_units.setdefault(str(digest), set()).add(unit)
    return result if result.units else None


def load_key(index: str, path: Path) -> KeyData:
    """Load FLAWS JSONL or AIT/next-wave JSON truth without exposing it to hunt code."""
    canonical = canonical_index(index)
    if canonical == "hb_flaws_aws":
        return _load_flaws_key(path)
    if canonical == "hb_uwf_zeek24":
        payload = json.loads(path.read_text(encoding="utf-8"))
        keyed = _load_zeek_manifest_key(path, payload)
        if keyed is not None:
            return keyed
    return _load_json_key(path)


def load_score_key(index: str, path: Path) -> KeyData:
    """Key for a saved-run score: proof routing, else sniff keyed-events vs window shape."""
    try:
        return load_key(index, path)
    except ValueError:
        with path.open(encoding="utf-8") as stream:
            head = stream.readline()
        row = json.loads(head) if head.strip() else {}
        if isinstance(row, Mapping) and row.get("digest"):
            return _load_flaws_key(path, labels_fallback=True)
        return _load_json_key(path)


def _named_index(index: str) -> str:
    """The proof-canonical index name, or the casefolded name for build-family scores."""
    try:
        return canonical_index(index)
    except ValueError:
        return index.strip().casefold()


def _record_signature(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("event_id") or ""),
        str(row.get("host") or ""),
        str(row.get("source") or ""),
        str(row.get("time") or row.get("earliest") or row.get("line") or ""),
    )


def evidence_records(payload: Any) -> list[Mapping[str, Any]]:
    """Collect distinct event references from a notable or case payload."""
    found: list[Mapping[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    pending = [payload]
    while pending:
        current = pending.pop()
        if isinstance(current, Mapping):
            if (
                current.get("host")
                and current.get("source")
                and any(
                    current.get(key) is not None
                    for key in ("line", "raw", "_raw", "time", "earliest")
                )
            ):
                signature = _record_signature(current)
                if signature not in seen:
                    seen.add(signature)
                    found.append(current)
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)
    return found


def _line_records(payload: Any) -> list[Mapping[str, Any]]:
    """Every mapping carrying an event line or digest, even without host/source metadata."""
    found: list[Mapping[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    pending = [payload]
    while pending:
        current = pending.pop()
        if isinstance(current, Mapping):
            if any(current.get(key) is not None for key in ("line", "raw", "_raw", "raw_sha256")):
                signature = (
                    str(current.get("raw_sha256") or ""),
                    str(current.get("line") or current.get("raw") or current.get("_raw") or ""),
                )
                if signature not in seen:
                    seen.add(signature)
                    found.append(current)
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)
    return found


def _record_interval(row: Mapping[str, Any]) -> tuple[float, float] | None:
    start = next(
        (
            _epoch(row.get(key))
            for key in ("earliest", "first_seen", "time", "hour", "start")
            if _epoch(row.get(key)) is not None
        ),
        None,
    )
    end = next(
        (
            _epoch(row.get(key))
            for key in ("latest", "last_seen", "time", "hour", "end")
            if _epoch(row.get(key)) is not None
        ),
        start,
    )
    if start is None:
        return None
    last = start if end is None else end
    return min(start, last), max(start, last)


def _row_hits(
    row: Mapping[str, Any],
    key: KeyData,
    line_units: Mapping[str, set[str]] | None = None,
) -> set[str]:
    if key.unit_kind == "keyed_lines" and line_units is not None:
        hits: set[str] = set()
        for event in _line_records(row):
            sha = str(event.get("raw_sha256") or "")
            units = line_units.get(sha) if sha else None
            if not units:
                raw = event.get("raw") or event.get("_raw") or event.get("line")
                if raw is not None:
                    units = line_units.get(str(raw)[:EVIDENCE_EXCERPT_CHARS])
            if units:
                hits.update(units)
        return hits
    events = evidence_records(row)
    hits = set()
    if key.unit_kind == "keyed_events":
        for event in events:
            raw = event.get("raw") or event.get("_raw") or event.get("line")
            if raw is None:
                continue
            digest = _digest(str(event.get("host") or ""), str(event.get("source") or ""), str(raw))
            hits.update(key.digest_units.get(digest, set()))
        return hits
    for event in events:
        bounds = _record_interval(event)
        if bounds is None:
            continue
        host = str(event.get("host") or "")
        source = str(event.get("source") or "")
        for window in key.intervals:
            if (
                _host_matches(host, window.host)
                and _path_matches(source, window.log_path)
                and _overlaps(bounds, window)
            ):
                hits.add(window.unit)
    return hits


def _ratio(hits: int, total: int) -> float | None:
    return round(hits / total, 6) if total else None


def score_rows(
    rows: Sequence[Mapping[str, Any]],
    key: KeyData,
    line_units: Mapping[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Score ranked hunt rows with the existing digest and time-window hit primitives."""
    row_hits = [_row_hits(row, key, line_units) for row in rows]
    total_units = len(key.units)
    total_steps = len(set(key.units.values()))
    total_entities = len({host for host in key.unit_hosts.values() if host})

    def summary(limit: int) -> dict[str, Any]:
        units = set().union(*row_hits[:limit]) if row_hits[:limit] else set()
        steps = {key.units[unit] for unit in units}
        entities = {key.unit_hosts[unit] for unit in units if key.unit_hosts.get(unit)}
        return {
            "keyed_unit_recall": _ratio(len(units), total_units),
            "attack_step_recall": _ratio(len(steps), total_steps),
            "entity_recall": _ratio(len(entities), total_entities),
            "row_precision": _ratio(sum(1 for hits in row_hits[:limit] if hits), limit),
        }

    all_units = set().union(*row_hits) if row_hits else set()
    all_steps = {key.units[unit] for unit in all_units}
    all_entities = {key.unit_hosts[unit] for unit in all_units if key.unit_hosts.get(unit)}
    return {
        "rows_scored": len(rows),
        "evidence_events": sum(len(evidence_records(row)) for row in rows),
        "row_precision": _ratio(sum(1 for hits in row_hits if hits), len(rows)),
        "keyed_units": {
            "kind": key.unit_kind,
            "detected": len(all_units),
            "total": total_units,
            "recall": _ratio(len(all_units), total_units),
        },
        "attack_steps": {
            "detected": len(all_steps),
            "total": total_steps,
            "recall": _ratio(len(all_steps), total_steps),
        },
        "entities": {
            "detected": len(all_entities),
            "total": total_entities,
            "recall": _ratio(len(all_entities), total_entities),
        },
        "top_k_recall": {str(k): summary(k) for k in TOP_K},
    }


def _event_count(run_dir: Path) -> int:
    store = run_dir / "behaviours.duckdb"
    if not store.is_file():
        raise FileNotFoundError(f"hunt behaviour store missing: {store}")
    connection = duckdb.connect(str(store), read_only=True)
    try:
        row = connection.execute("SELECT COUNT(*) FROM events").fetchone()
    finally:
        connection.close()
    return int(row[0] if row else 0)


@dataclass
class StoreIndex:
    """Store lookup tables for trace resolution plus the keyed units the run read."""

    by_sha: dict[str, list[tuple[str, float, str]]] = field(default_factory=dict)
    by_head: dict[str, list[tuple[str, float, str]]] = field(default_factory=dict)
    read_units: set[str] = field(default_factory=set)
    event_units: dict[str, set[str]] = field(default_factory=dict)


def _store_read_units(
    text: str, host: str, source_path: str, ts: float | None, key: KeyData
) -> set[str]:
    """Keyed units whose labelled line the row holds, or attack windows the row overlaps."""
    if key.unit_kind == "attack_windows":
        hit: set[str] = set()
        if ts is None:
            return hit
        for window in key.intervals:
            if (
                _host_matches(host, window.host)
                and _path_matches(source_path, window.log_path)
                and window.start - WINDOW_SLACK_SECONDS <= ts <= window.end + WINDOW_SLACK_SECONDS
            ):
                hit.add(window.unit)
        return hit
    if not text:
        return set()
    return set(key.digest_units.get(_digest(host, source_path, text)) or ())


def _store_index(run_dir: Path, key: KeyData) -> tuple[StoreIndex, dict[str, set[str]] | None]:
    """One read-only store pass: trace tables, read units, and the keyed-lines unit map."""
    store = run_dir / "behaviours.duckdb"
    if not store.is_file():
        raise FileNotFoundError(f"hunt behaviour store missing: {store}")
    index = StoreIndex()
    line_units: dict[str, set[str]] | None = {} if key.unit_kind == "keyed_lines" else None
    connection = duckdb.connect(str(store), read_only=True)
    try:
        rows = connection.execute("SELECT source_id, host, ts, raw, query FROM events").fetchall()
    finally:
        connection.close()
    for source_id, host, ts, raw, query in rows:
        text = str(raw or "")
        found = _SOURCE_IN_QUERY.search(str(query or ""))
        source_path = found.group(1) if found else ""
        units = _store_read_units(text, str(host or ""), source_path, ts, key)
        sha = hashlib.sha256(text.encode()).hexdigest()
        if units:
            index.read_units.update(units)
            index.event_units.setdefault(sha, set()).update(units)
            if line_units is not None:
                line_units.setdefault(sha, set()).update(units)
                line_units.setdefault(text[:EVIDENCE_EXCERPT_CHARS], set()).update(units)
        if not text:
            continue
        entry = (str(source_id or ""), float(ts) if ts is not None else 0.0, text)
        index.by_sha.setdefault(sha, []).append(entry)
        index.by_head.setdefault(text[:STORE_HEAD_CHARS], []).append(entry)
    return index, line_units


def _ledger_cut_paths(run_dir: Path) -> frozenset[str]:
    """Source paths named by capped or declined ledger reads, empty when no ledger exists."""
    path = run_dir / "ledger.jsonl"
    if not path.is_file():
        return frozenset()
    named: set[str] = set()
    for row in _read_jsonl(path):
        if row.get("capped") or row.get("reason"):
            named.update(_SOURCE_IN_QUERY.findall(str(row.get("query") or "")))
    return frozenset(named)


def _unit_capped(sources: set[str], cut_paths: frozenset[str], cache: dict[str, bool]) -> bool:
    for source in sorted(sources):
        hit = cache.get(source)
        if hit is None:
            hit = any(_path_matches(source, named) for named in cut_paths)
            cache[source] = hit
        if hit:
            return True
    return False


def _step_cause(record: Mapping[str, Any]) -> str:
    rank = record["first_rank"]
    if rank is not None:
        return "covered" if rank <= CAUSE_CUT else "surfaced_below_cut"
    if record["read"]:
        return "read_not_surfaced"
    return "read_cut_short" if record["capped"] else "never_read"


def _loss_causes(
    rows: Sequence[Mapping[str, Any]],
    key: KeyData,
    store: StoreIndex,
    cut_paths: frozenset[str],
) -> dict[str, Any]:
    """Why each labelled step or attack missed the cut: surfaced, read and cut causes."""
    first_rank: dict[str, int] = {}
    for rank, row in enumerate(rows, 1):
        for unit in _row_surface_units(row, store):
            first_rank.setdefault(unit, rank)
    steps: dict[str, dict[str, Any]] = {}
    capped_cache: dict[str, bool] = {}
    for unit, step in key.units.items():
        record = steps.setdefault(step, {"read": False, "capped": False, "first_rank": None})
        if unit in store.read_units:
            record["read"] = True
        if _unit_capped(key.unit_sources.get(unit, set()), cut_paths, capped_cache):
            record["capped"] = True
        seen = first_rank.get(unit)
        if seen is not None and (record["first_rank"] is None or seen < record["first_rank"]):
            record["first_rank"] = seen
    counts = dict.fromkeys(
        ("covered", "surfaced_below_cut", "read_not_surfaced", "read_cut_short", "never_read"), 0
    )
    per_step = []
    for step in sorted(steps):
        record = steps[step]
        cause = _step_cause(record)
        counts[cause] += 1
        per_step.append(
            {
                "step": step,
                "cause": cause,
                "first_rank": record["first_rank"],
                "read": record["read"],
                "read_cut_short": record["capped"],
            }
        )
    return {
        "rule": CAUSE_RULE,
        "cut": CAUSE_CUT,
        "steps": len(steps),
        "counts": counts,
        "per_step": per_step,
    }


def _row_anchor(row: Mapping[str, Any]) -> tuple[str, Any, Any]:
    """The row's anchor source and time window: source_id for notables, episode member for cases."""
    start = row.get("start")
    if start is None:
        start = row.get("first_seen")
    end = row.get("end")
    if end is None:
        end = row.get("last_seen")
    source = str(row.get("source_id") or "")
    if not source:
        members = [m for m in row.get("members") or () if isinstance(m, Mapping)]
        anchor = row.get("anchor_episode")
        pick = next((m for m in members if m.get("id") == anchor and m.get("source_id")), None)
        if pick is None:
            pick = next(
                (m for m in members if m.get("type") == "episode" and m.get("source_id")), None
            )
        if pick is None:
            pick = next((m for m in members if m.get("source_id")), None)
        source = str((pick or {}).get("source_id") or "")
    if not source:
        for item in row.get("sources") or ():
            source = str(item)
            break
    return source, start, end


def _ref_candidates(ref: Mapping[str, Any], store: StoreIndex) -> list[tuple[str, float, str]]:
    """Store events a reference may denote: by raw_sha256, else excerpt prefix match."""
    sha = str(ref.get("raw_sha256") or "")
    text = ref.get("raw") or ref.get("_raw") or ref.get("line")
    if sha:
        return list(store.by_sha.get(sha, ()))
    if text is None:
        return []
    excerpt = str(text)
    if len(excerpt) <= STORE_HEAD_CHARS:
        return list(store.by_sha.get(hashlib.sha256(excerpt.encode()).hexdigest(), ()))
    return [
        entry
        for entry in store.by_head.get(excerpt[:STORE_HEAD_CHARS], ())
        if entry[2].startswith(excerpt)
    ]


def _ref_outcome(
    ref: Mapping[str, Any], store: StoreIndex, source: str, start: Any, end: Any
) -> tuple[bool, str]:
    """(traced, failure): traced when the reference resolves to an anchor-source event in window."""
    candidates = _ref_candidates(ref, store)
    if not candidates:
        return False, "reference_not_in_store"
    anchor = source.casefold()
    source_hit = False
    for event_source, ts, _raw in candidates:
        if event_source.casefold() != anchor:
            continue
        source_hit = True
        if start is None or end is None:
            return True, ""
        if start - WINDOW_SLACK_SECONDS <= ts <= end + WINDOW_SLACK_SECONDS:
            return True, ""
    return False, ("outside_window" if source_hit else "foreign_source")


def _row_surface_units(row: Mapping[str, Any], store: StoreIndex) -> set[str]:
    """Labelled units the row's evidence surfaces: store events of its own sources, in window.

    A case joins several sources, so any member's source counts here; the trace check stays
    on the anchor.
    """
    source, start, end = _row_anchor(row)
    members = [m for m in row.get("members") or () if isinstance(m, Mapping)]
    own = {
        name.casefold()
        for name in (source, *(str(m.get("source_id") or "") for m in members))
        if name
    }
    hits: set[str] = set()
    for ref in _line_records(row):
        for event_source, ts, text in _ref_candidates(ref, store):
            if event_source.casefold() not in own:
                continue
            if (
                start is not None
                and end is not None
                and not start - WINDOW_SLACK_SECONDS <= ts <= end + WINDOW_SLACK_SECONDS
            ):
                continue
            hits.update(store.event_units.get(hashlib.sha256(text.encode()).hexdigest(), set()))
    return hits


def _row_failure_reason(outcomes: Sequence[tuple[bool, str]]) -> str:
    if all(fail == "reference_not_in_store" for _ok, fail in outcomes):
        return "reference_not_in_store"
    if not any(fail in ("", "outside_window") for _ok, fail in outcomes):
        return "foreign_source"
    return "outside_window"


def _trace_rows(rows: Sequence[Mapping[str, Any]], store: StoreIndex) -> dict[str, Any]:
    """Trace each delivered row: does it show evidence from its own anchor's source and window."""
    traced = untraced = traced_cut = untraced_cut = 0
    reasons: dict[str, int] = {}
    ref_failures: dict[str, int] = {}
    untraced_rows: list[dict[str, Any]] = []
    for rank, row in enumerate(rows, 1):
        source, start, end = _row_anchor(row)
        refs = _line_records(row)
        outcomes = [_ref_outcome(ref, store, source, start, end) for ref in refs]
        reason = ""
        if not refs:
            reason = "no_reference"
        elif not source:
            reason = "no_anchor"
        elif not any(ok for ok, _fail in outcomes):
            reason = _row_failure_reason(outcomes)
        if not reason:
            traced += 1
            if rank <= TRACE_CUT:
                traced_cut += 1
            continue
        untraced += 1
        reasons[reason] = reasons.get(reason, 0) + 1
        if rank <= TRACE_CUT:
            untraced_cut += 1
        failures: dict[str, int] = {}
        for _ok, fail in outcomes:
            if fail:
                failures[fail] = failures.get(fail, 0) + 1
                ref_failures[fail] = ref_failures.get(fail, 0) + 1
        untraced_rows.append(
            {
                "rank": rank,
                "id": str(row.get("notable_id") or row.get("case_id") or ""),
                "reason": reason,
                "anchor": source,
                "references": len(refs),
                "reference_failures": failures,
            }
        )
    return {
        "rule": TRACE_RULE,
        "cut": TRACE_CUT,
        "rows": len(rows),
        "traced": traced,
        "untraced": untraced,
        "traced_at_cut": traced_cut,
        "untraced_at_cut": untraced_cut,
        "reasons": dict(sorted(reasons.items())),
        "reference_failures": dict(sorted(ref_failures.items())),
        "untraced_rows": untraced_rows,
    }


def _score_side(
    rows: list[dict[str, Any]],
    key: KeyData,
    line_units: Mapping[str, set[str]] | None,
    store: StoreIndex,
    cut_paths: frozenset[str],
) -> dict[str, Any]:
    """One side's score with the loss-cause and trace breakdowns added beside it."""
    score = score_rows(rows, key, line_units)
    score["loss_causes"] = _loss_causes(rows, key, store, cut_paths)
    score["trace"] = _trace_rows(rows, store)
    return score


def score_corpus(
    index: str, key_path: Path | None, run_dir: Path, elapsed: float, *, loose: bool = False
) -> dict[str, Any]:
    """Score one completed hunt directory; an absent key leaves recall unmeasurable (None)."""
    key = (
        (load_score_key(index, key_path) if loose else load_key(index, key_path))
        if key_path is not None
        else KeyData(unit_kind="unkeyed", scoring_method="no out-of-band key file; recall is None")
    )
    store, line_units = _store_index(run_dir, key)
    cut_paths = _ledger_cut_paths(run_dir)
    notables = _read_jsonl(run_dir / "notables.jsonl")
    cases_path = run_dir / "cases.json"
    if cases_path.is_file():
        cases = json.loads(cases_path.read_text(encoding="utf-8")).get("cases") or []
    else:
        cases = []
    return {
        "index": _named_index(index),
        "key_file": str(key_path),
        "run_dir": str(run_dir),
        "events": _event_count(run_dir),
        "events_basis": "row count from behaviours.duckdb events table",
        "notables": len(notables),
        "cases": len(cases),
        "scoring_method": key.scoring_method,
        "notables_score": _score_side(notables, key, line_units, store, cut_paths),
        "cases_score": _score_side(cases, key, line_units, store, cut_paths),
        "zero_knowledge": True,
        "zero_labels_in_splunk": True,
        "zero_labels_in_splunk_basis": (
            "key data stays out of hunt inputs; live index label absence requires operator verification"
        ),
        "stage4_verdicts_enabled": stage4_verdicts_enabled(),
        "elapsed_seconds": round(elapsed, 3),
    }


def build_receipt(
    corpora: Sequence[Mapping[str, Any]], *, status: str = "completed"
) -> dict[str, Any]:
    """Build the machine-readable consolidated receipt."""
    return {
        "schema_version": 1,
        "status": status,
        "created_at_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "zero_knowledge": True,
        "knowledge_store": None,
        "similar_to_known_enabled": False,
        "zero_labels_in_splunk": True,
        "zero_labels_in_splunk_basis": (
            "key data stays out of hunt inputs; live index label absence requires operator verification"
        ),
        "stage4_verdicts_enabled": stage4_verdicts_enabled(),
        "corpora": [dict(row) for row in corpora],
    }


def _step_recall(row: Mapping[str, Any], side: str, cut: str | None) -> Any:
    score = row.get(side) if isinstance(row.get(side), Mapping) else {}
    if cut is None:
        steps = score.get("attack_steps") if isinstance(score, Mapping) else {}
        return steps.get("recall") if isinstance(steps, Mapping) else None
    top = score.get("top_k_recall") if isinstance(score, Mapping) else {}
    bucket = top.get(cut) if isinstance(top, Mapping) else {}
    return bucket.get("attack_step_recall") if isinstance(bucket, Mapping) else None


def _row_precision(row: Mapping[str, Any], side: str) -> Any:
    score = row.get(side) if isinstance(row.get(side), Mapping) else {}
    return score.get("row_precision") if isinstance(score, Mapping) else None


def render_markdown(receipt: Mapping[str, Any]) -> str:
    """Render the short operator-facing proof receipt."""
    lines = [
        "# Universal Hunt zero-knowledge proof receipt",
        "",
        f"- Status: `{receipt.get('status')}`",
        f"- Created: `{receipt.get('created_at_utc')}`",
        f"- Zero knowledge: `{receipt.get('zero_knowledge')}`",
        f"- `knowledge_store`: `{receipt.get('knowledge_store')}`",
        f"- `similar_to_known_enabled`: `{receipt.get('similar_to_known_enabled')}`",
        f"- Stage 4 verdicts enabled: `{receipt.get('stage4_verdicts_enabled')}`",
        f"- Zero labels in Splunk: `{receipt.get('zero_labels_in_splunk')}`",
        f"- Label basis: {receipt.get('zero_labels_in_splunk_basis')}",
        "- Scoring: FLAWS hashes retained excerpts; JSON keys use start_epoch..end_epoch ±60s, host when known, and log_path suffix when present; hb_uwf_zeek24 uses exact ingest-manifest line digests when the manifest is present.",
        "- Loss-cause surfacing credit: a row is credited when its own evidence resolves to a stored event carrying a labelled unit from one of the row's own sources and inside its window — so a row's credit in the breakdown can differ from the digest-based score.",
        "",
        "| Corpus | Events read | Notables | Cases | Notable top-10 step | Notable top-25 step | Notable all-step | Case top-10 step | Case top-25 step | Case all-step | Notable precision | Case precision | Seconds |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in receipt.get("corpora", []):
        lines.append(
            "| {index} | {events} | {notables} | {cases} | {n10} | {n25} | {nall} | {c10} | {c25} | {call} | {nprec} | {cprec} | {elapsed} |".format(
                index=row.get("index"),
                events=row.get("events"),
                notables=row.get("notables"),
                cases=row.get("cases"),
                n10=_step_recall(row, "notables_score", "10"),
                n25=_step_recall(row, "notables_score", "25"),
                nall=_step_recall(row, "notables_score", None),
                c10=_step_recall(row, "cases_score", "10"),
                c25=_step_recall(row, "cases_score", "25"),
                call=_step_recall(row, "cases_score", None),
                nprec=_row_precision(row, "notables_score"),
                cprec=_row_precision(row, "cases_score"),
                elapsed=row.get("elapsed_seconds"),
            )
        )
        lines.extend(_breakdown_lines(row))
    lines.extend(
        ("", "Live index label absence and the served hunt path require operator verification.", "")
    )
    return "\n".join(lines)


_CAUSE_NAMES = (
    "covered",
    "surfaced_below_cut",
    "read_not_surfaced",
    "read_cut_short",
    "never_read",
)


def _breakdown_lines(row: Mapping[str, Any]) -> list[str]:
    """Per-side loss-cause and trace bullets for the receipt markdown."""
    out: list[str] = []
    for side, label in (("notables_score", "notables"), ("cases_score", "cases")):
        score = row.get(side)
        if not isinstance(score, Mapping):
            continue
        causes = score.get("loss_causes")
        if isinstance(causes, Mapping):
            counts = causes.get("counts")
            if not isinstance(counts, Mapping):
                counts = {}
            out.append(
                f"- Loss causes @{causes.get('cut', CAUSE_CUT)} ({label}): "
                + " ".join(f"{name}={counts.get(name, 0)}" for name in _CAUSE_NAMES)
                + f" of {causes.get('steps', 0)} steps"
            )
        trace = score.get("trace")
        if isinstance(trace, Mapping):
            reasons = trace.get("reasons")
            failures = trace.get("reference_failures")
            out.append(
                f"- Trace ({label}): traced={trace.get('traced', 0)}/{trace.get('rows', 0)} "
                f"(@{trace.get('cut', TRACE_CUT)}: {trace.get('traced_at_cut', 0)}), "
                f"untraced={trace.get('untraced', 0)} reasons {reasons or '{}'} "
                f"reference_failures {failures or '{}'}"
            )
    return out


def write_receipt(out_dir: Path, receipt: Mapping[str, Any]) -> None:
    """Write both consolidated receipt formats."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "proof_receipt.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (out_dir / "PROOF_RECEIPT.md").write_text(render_markdown(receipt), encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--index", action="append", help="proof index to hunt (choices enforced for hunts)"
    )
    selection.add_argument("--all-proof", action="store_true")
    parser.add_argument(
        "--score-run",
        type=Path,
        metavar="RUN_DIR",
        help="score an existing run directory only: no hunt, no Splunk, no model",
    )
    parser.add_argument(
        "--key", type=Path, help="key file for --score-run; else keys-dir resolution"
    )
    parser.add_argument("--keys-dir", type=Path, default=Path("/Volumes/data01/hunt_keys"))
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def _default_out_dir() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return Path("results/hunt_proofs") / stamp


def _score_saved_run(args: argparse.Namespace) -> int:
    """Score a saved run directory only: no hunt, no Splunk; unkeyed unless --key is passed."""
    if not args.score_run.is_dir():
        print(f"score-run preflight: run directory missing: {args.score_run}", file=sys.stderr)
        return 2
    index = args.index[0] if args.index else args.score_run.name
    key_path: Path | None = args.key
    out_dir = args.out_dir or (
        Path("results/hunt_proofs") / f"score_{_named_index(index)}_{_default_out_dir().name}"
    )
    started = time.monotonic()
    try:
        row = score_corpus(index, key_path, args.score_run, time.monotonic() - started, loose=True)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as error:
        print(f"score-run preflight: {error}", file=sys.stderr)
        return 2
    write_receipt(out_dir, build_receipt([row]))
    print(f"proof receipt: {out_dir / 'PROOF_RECEIPT.md'}")
    print(f"proof receipt: {out_dir / 'proof_receipt.json'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.score_run:
        return _score_saved_run(args)
    if not (args.index or args.all_proof):
        parser.error("one of --index, --all-proof or --score-run is required")
    indexes = PROOF_INDEXES if args.all_proof else tuple(args.index or ())
    unknown = [name for name in indexes if name not in PROOF_INDEXES]
    if unknown:
        parser.error(
            f"--index must name proof indexes (got {unknown}; choices: {sorted(PROOF_INDEXES)})"
        )
    try:
        validate_blind_mode()
        resolved = {index: resolve_key_path(index, args.keys_dir) for index in indexes}
    except (FileNotFoundError, ValueError) as error:
        print(f"proof preflight: {error}", file=sys.stderr)
        return 2
    out_dir = args.out_dir or _default_out_dir()
    if args.dry_run:
        print(
            json.dumps(
                {
                    "status": "dry_run_ok",
                    "indexes": list(indexes),
                    "keys": {
                        name: (str(path) if path is not None else None)
                        for name, path in resolved.items()
                    },
                    "knowledge_store": None,
                    "similar_to_known_enabled": False,
                    "stage4_verdicts_enabled": False,
                    "out_dir": str(out_dir),
                    "splunk_contacted": False,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    out_dir.mkdir(parents=True, exist_ok=True)
    receipt: dict[str, Any] = build_receipt([], status="running")
    write_receipt(out_dir, receipt)
    corpora: list[dict[str, Any]] = []
    for index in indexes:
        run_dir = out_dir / index
        reset_ledger(run_dir)
        search = default_search()
        started = time.monotonic()
        try:
            run_hunt(index, run_dir, search)
            row = score_corpus(index, resolved[index], run_dir, time.monotonic() - started)
        except Exception as error:
            receipt["status"] = "failed"
            receipt["error"] = f"{type(error).__name__}: {error}"
            receipt["corpora"] = corpora
            write_receipt(out_dir, receipt)
            print(receipt["error"], file=sys.stderr)
            return 1
        corpora.append(row)
        receipt = build_receipt(corpora, status="running")
        write_receipt(out_dir, receipt)
    receipt = build_receipt(corpora)
    write_receipt(out_dir, receipt)
    print(f"proof receipt: {out_dir / 'PROOF_RECEIPT.md'}")
    print(f"proof receipt: {out_dir / 'proof_receipt.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
