"""Independent notable generators: existing alerts, peer-rare behaviours, deviations."""

from __future__ import annotations

import hashlib
import math
import re
import statistics
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Any

from ..executor import HuntExecutor
from .behaviours import Behaviour, BehaviourIdentity, behaviour_identity
from .cards import SourceCard, card_consumers, is_alert_event
from .parse import parse_row
from .sample import (
    BEHAVIOUR_SOURCES,
    SourceFacts,
    adaptive_span_seconds,
    read_windows,
    route_filter,
    source_windows,
    splunk_span,
)
from .spine import is_sentinel_value

NOTABLE_BUDGET = 300  # effort budget: notables kept per generator
ALERT_WINDOWS = 8  # effort budget: time slices read per alert stream
ALERT_EVENTS_PER_WINDOW = 1000  # effort budget: alert events read from one slice
ALERT_ENTITY_FIELDS = ("src", "dest", "user")  # role names a detection names its entity with
ALERT_LABEL_FIELDS = ("signature", "alert.signature")  # role names a detection labels itself with
ALERT_SLOT_ROLES = ("actor", "from", "to", "object", "action", "host")
ALERT_ROLE_VALUES = 4  # effort budget: distinct values kept per role on one alert group
ALERT_PEER_ROLES = frozenset({"from", "to", "object"})  # the other endpoint an alert names first
DEVIATION_SOURCE_BUDGET = 100  # effort budget: source-level deviations kept per ordering
DEVIATION_BEHAVIOUR_BUDGET = 100  # effort budget: behaviour-level deviations considered
DEVIATION_PATTERN_BUDGET = 8  # effort budget: representatives one structural pattern may keep
DEVIATION_BURST_ALLOWANCE = 2  # LOFO-selected: behaviour bursts admitted above the source baseline
MIN_SERIES_PERIODS = 3  # a deviation needs at least this many observed buckets
SERIES_ROWS = 40_000  # effort budget: per-period source-count rows (below the 50k result cap)
SERIES_SPAN_SECONDS = 4 * 3600  # effort budget: deviation bucket width
MAX_ENTITIES = 8  # effort budget: entities attached to one notable
EVIDENCE_CHARS = 2400  # effort budget: raw characters kept on one notable evidence line
EXACT_COUNT_BUDGET = 300  # effort budget: whole-index counts for kept peer-rare notables
EXACT_TERMS = 3  # effort budget: identity terms in one exact count

GENERATORS = ("alerts", "peer_rare", "deviation")


@dataclass(frozen=True)
class Notable:
    generator: str
    basis: str
    what: str
    entities: tuple[tuple[str, str], ...]
    source_id: str
    first_seen: float
    last_seen: float
    counts: Mapping[str, Any]
    measure_name: str
    measure_value: float
    why: str
    evidence: tuple[Mapping[str, Any], ...]
    content_key: str
    nearest_known: tuple[Mapping[str, Any], ...] = ()
    generator_reliability: float | None = None

    @property
    def notable_id(self) -> str:
        return hashlib.sha1(self.content_key.encode()).hexdigest()[:16]

    def as_dict(self) -> dict[str, Any]:
        result = {
            "notable_id": self.notable_id,
            "generator": self.generator,
            "basis": self.basis,
            "what": self.what,
            "entities": [{"role": role, "value": value} for role, value in self.entities],
            "source_id": self.source_id,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "counts": dict(self.counts),
            "measure": {"name": self.measure_name, "value": self.measure_value},
            "why": self.why,
            "evidence": [dict(item) for item in self.evidence],
            "content_key": self.content_key,
        }
        if self.nearest_known:
            result["nearest_known"] = [dict(item) for item in self.nearest_known]
        if self.generator_reliability is not None:
            result["generator_reliability"] = self.generator_reliability
        return result


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


_WHOLE_TERM = re.compile(r"^[A-Za-z0-9_:@%$#%=./\\-]+$")


def _search_term(value: str) -> str:
    """TERM() for one whole index token, a quoted phrase for anything else."""
    if value and _WHOLE_TERM.fullmatch(value):
        return f"TERM({_quote(value)})"
    return _quote(value)


def _content_key(
    generator: str, what: str, entities: Sequence[tuple[str, str]], source_id: str
) -> str:
    return f"{generator}|{source_id}|{what}|" + "|".join(
        f"{role}={value}" for role, value in entities
    )


def _make(
    *,
    generator: str,
    basis: str,
    what: str,
    entities: Sequence[tuple[str, str]],
    source_id: str,
    first_seen: float,
    last_seen: float,
    counts: Mapping[str, Any],
    measure_name: str,
    measure_value: float,
    why: str,
    evidence: Sequence[Mapping[str, Any]],
    nearest_known: Sequence[Mapping[str, Any]] = (),
    generator_reliability: float | None = None,
) -> Notable:
    shaped = tuple((role, value) for role, value in entities if value)[:MAX_ENTITIES]
    return Notable(
        generator,
        basis,
        what,
        shaped,
        source_id,
        first_seen,
        last_seen,
        counts,
        measure_name,
        measure_value,
        why,
        tuple(evidence),
        _content_key(generator, what, shaped, source_id),
        tuple(dict(item) for item in nearest_known),
        generator_reliability,
    )


def _first_present(fields: Mapping[str, str], names: Sequence[str]) -> str:
    for name in names:
        value = (fields.get(name) or "").strip()
        if value:
            return value
    return ""


def _alert_query(facts: SourceFacts, action: str, entity: str) -> str:
    route, _ = route_filter(facts, BEHAVIOUR_SOURCES)
    term_groups = [_search_term(value) for value in (action, entity) if value]
    terms = " ".join(term for term in term_groups if term)
    tail = f" {terms}"
    return f"search index={_quote(facts.index)} {route}{tail} | head 5"


def _remember_roles(
    slot: dict[str, Any], card: SourceCard, row: Mapping[str, Any], fields: Mapping[str, str]
) -> None:
    """Every non-empty role value this detection carried, so the notable never drops a peer."""
    held = slot["role_values"]
    for role in ALERT_SLOT_ROLES:
        value = (
            str(row.get("host") or "").strip()
            if role == "host"
            else _first_present(fields, card.role_fields(role))
        )
        if not value or is_sentinel_value(value):
            continue
        kept = held.setdefault(role, [])
        if len(kept) < ALERT_ROLE_VALUES and value.casefold() not in {
            item.casefold() for item in kept
        }:
            kept.append(value)


def _add_alert(
    grouped: dict[tuple[str, str, str], dict[str, Any]],
    card: SourceCard,
    row: Mapping[str, Any],
    fields: Mapping[str, str],
) -> bool:
    action = _first_present(fields, card.role_fields("action")) or _first_present(
        fields, card.role_fields("object")
    )
    action = action or _first_present(fields, ALERT_LABEL_FIELDS)
    entity = (
        _first_present(fields, card.role_fields("actor"))
        or _first_present(fields, card.role_fields("to"))
        or _first_present(fields, card.role_fields("from"))
        or _first_present(fields, ALERT_ENTITY_FIELDS)
        or str(row.get("host") or "").strip()
    )
    if not entity:
        return False
    key = (card.card_id, action, entity)
    slot = grouped.setdefault(
        key,
        {
            "source_id": card.source_id,
            "count": 0,
            "first": float("inf"),
            "last": 0.0,
            "hosts": set(),
            "role_values": {},
            "raw": str(row.get("_raw") or "")[:EVIDENCE_CHARS],
            "earliest": None,
            "latest": None,
        },
    )
    slot["count"] += 1
    try:
        ts = float(row.get("_time") or 0.0)
    except (TypeError, ValueError):
        ts = 0.0
    slot["first"] = min(float(slot["first"]), ts)
    slot["last"] = max(float(slot["last"]), ts)
    slot["hosts"].add(str(row.get("host") or ""))
    hour = ts - ts % 3600.0
    slot["earliest"], slot["latest"] = hour, hour + 3600.0
    _remember_roles(slot, card, row, fields)
    return True


def _row_time(row: Mapping[str, Any]) -> float:
    try:
        return float(row.get("_time") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _detection_event(
    card: SourceCard, row: Mapping[str, Any], fields: Mapping[str, str]
) -> dict[str, Any]:
    """One parsed detection the alerts generator already read, ready for the spine."""
    return {
        "source_id": card.source_id,
        "part": str(card.part_value or ""),
        "host": str(row.get("host") or ""),
        "ts": _row_time(row),
        "raw": str(row.get("_raw") or ""),
        "fields": dict(fields),
    }


def _alert_rows(
    executor: HuntExecutor, cards: Sequence[SourceCard], facts_by_source: Mapping[str, SourceFacts]
) -> tuple[
    dict[tuple[str, str, str], dict[str, Any]],
    list[dict[str, Any]],
    list[str],
    list[dict[str, Any]],
]:
    """Distinct (alert, entity) in each alert stream, over a declared slice."""
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    receipts: list[dict[str, Any]] = []
    notes: list[str] = []
    detections: list[dict[str, Any]] = []
    sources: dict[str, list[SourceCard]] = {}
    for card in cards:
        if "alerts" in card_consumers(card) or card.kind_facts.get("alert_lines"):
            sources.setdefault(card.source_id, []).append(card)
    scheduled: list[
        tuple[str, list[SourceCard], SourceFacts, float, list[tuple[float, float]]]
    ] = []
    for source_id, group in sources.items():
        facts = facts_by_source.get(source_id)
        if facts is None:
            receipts.extend({"card_id": card.card_id, "reason": "no_index_facts"} for card in group)
            continue
        started = time.monotonic()
        windows = source_windows(facts, ALERT_WINDOWS)
        scheduled.append((source_id, group, facts, started, windows))
    concurrency = getattr(getattr(executor, "budget", None), "concurrency", 1)
    with ThreadPoolExecutor(max_workers=min(len(scheduled) or 1, concurrency)) as pool:
        futures = [
            pool.submit(
                read_windows,
                executor,
                facts,
                windows,
                per_window=ALERT_EVENTS_PER_WINDOW,
                kind="alert_events",
                max_sources=BEHAVIOUR_SOURCES,
            )
            for _source_id, _group, facts, _started, windows in scheduled
        ]
        reads = [future.result() for future in futures]
    for (_source_id, group, facts, started, _windows), read in zip(scheduled, reads, strict=True):
        for card in group:
            missing = 0
            seen = 0
            for row in read.rows:
                if card.kind_facts.get("alert_lines") and not is_alert_event(row):
                    continue
                fields = _alert_fields(card, str(row.get("_raw") or ""))
                if not card.in_part(fields):
                    continue
                seen += 1
                detections.append(_detection_event(card, row, fields))
                if not _add_alert(grouped, card, row, fields):
                    missing += 1
            receipts.append(
                {
                    "card_id": card.card_id,
                    "source_id": card.source_id,
                    "part": {"field": card.part_field, "value": card.part_value}
                    if card.part_field
                    else None,
                    "events_available": facts.events,
                    "events_read": seen,
                    "events_without_entity": missing,
                    "windows": read.windows,
                    "share_of_source": round(len(read.rows) / facts.events, 6)
                    if facts.events
                    else None,
                    "seconds": round(time.monotonic() - started, 3),
                }
            )
        notes.extend(read.notes)
    return grouped, receipts, notes, detections


def _alert_fields(card: SourceCard, raw: str) -> Mapping[str, str]:
    return parse_row(raw, card.fmt, card.columns, card.template_model).fields


def _alert_entities(
    slot: Mapping[str, Any], action: str, entity: str
) -> tuple[tuple[str, str], ...]:
    """The other role values the grouped rows carried, primary pair excluded, bounded."""
    taken = {action.casefold(), entity.casefold()}
    extras: list[tuple[str, str]] = []
    for role in ALERT_SLOT_ROLES:
        for value in slot["role_values"].get(role) or ():
            if value.casefold() in taken:
                continue
            taken.add(value.casefold())
            extras.append((role, value))
    return tuple(extras[: MAX_ENTITIES - 2])


def _alert_notable(
    slot: Mapping[str, Any], action: str, entity: str, facts_by_source: Mapping[str, SourceFacts]
) -> Notable:
    source_id = str(slot["source_id"])
    card_facts = facts_by_source.get(source_id)
    query = _alert_query(card_facts, action, entity) if card_facts else ""
    extras = _alert_entities(slot, action, entity)
    peer = next((item for item in extras if item[0] in ALERT_PEER_ROLES), None)
    label = f"alert {action}" if action else "alert"
    what = f"{label} on {entity}" + (f" ({peer[0]} {peer[1]})" if peer else "")
    return _make(
        generator="alerts",
        basis="alert_on_entity",
        what=what,
        entities=(("alert", action), ("entity", entity), *extras),
        source_id=source_id,
        first_seen=float(slot["first"]) if slot["first"] != float("inf") else 0.0,
        last_seen=float(slot["last"]),
        counts={
            "occurrences": slot["count"],
            "hosts": len(slot["hosts"]),
        },
        measure_name="occurrences",
        measure_value=float(slot["count"]),
        why=f"{slot['count']} occurrences on {len(slot['hosts'])} hosts in the covered slice",
        evidence=(
            {
                "line": slot["raw"],
                "query": query,
                "earliest": slot["earliest"],
                "latest": slot["latest"],
            },
        ),
    )


def alerts(
    executor: HuntExecutor, cards: Sequence[SourceCard], facts_by_source: Mapping[str, SourceFacts]
) -> tuple[list[Notable], dict[str, Any]]:
    grouped, receipts, notes, detections = _alert_rows(executor, cards, facts_by_source)
    ordered = sorted(grouped.items(), key=lambda item: (-item[1]["count"], item[0]))
    notables = [
        _alert_notable(slot, action, entity, facts_by_source)
        for (_card_id, action, entity), slot in ordered[:NOTABLE_BUDGET]
    ]
    return notables, {
        "existed": len(grouped),
        "kept": len(notables),
        "sources": receipts,
        "notes": notes,
        # popped by run.notables_stage before any receipt is written; never a receipt payload
        "detection_events": detections,
    }


def rarity(behaviour: Behaviour, stats: Mapping[str, Any]) -> tuple[float, str]:
    """Rarity over the denominators that exist; a role the behaviour lacks is unknown, not rare."""
    hosts_possible = int(stats.get("hosts_possible") or 0)
    actors_possible = int(stats.get("actors_possible") or 0)
    factors: list[float] = []
    clauses: list[str] = []
    if hosts_possible and behaviour.hosts:
        factors.append(behaviour.hosts / hosts_possible)
        clauses.append(f"on {behaviour.hosts}/{hosts_possible} hosts")
    if not behaviour.hosts:
        clauses.append("host not present in this behaviour")
    if behaviour.actors and actors_possible:
        factors.append(behaviour.actors / actors_possible)
        clauses.append(f"{behaviour.actors}/{actors_possible} actors")
    if not behaviour.actors:
        clauses.append("actor not present in this behaviour")
    if not factors:
        return 1.0, "no host or actor denominator for this source"
    measure = 1.0
    for factor in factors:
        measure *= factor
    return round(measure, 10), " and ".join(clauses)


def _specificity(behaviour: Behaviour) -> int:
    """How many of actor, action and object the behaviour actually names."""
    return sum(1 for part in (behaviour.actor, behaviour.action, behaviour.object) if part)


def peer_rare(
    behaviours: Sequence[Behaviour], source_stats: Mapping[str, Mapping[str, Any]]
) -> tuple[list[Notable], dict[str, Any]]:
    """Behaviours shared by few hosts and actors, relative to how many could share them."""
    ranked: list[tuple[float, int, int, str, Behaviour, str]] = []
    for behaviour in behaviours:
        if not behaviour.actor and not behaviour.object:
            continue
        measure, why = rarity(behaviour, source_stats.get(behaviour.source_id, {}))
        ranked.append(
            (
                measure,
                -_specificity(behaviour),
                -behaviour.events,
                behaviour.source_id,
                behaviour,
                why,
            )
        )
    ranked.sort(
        key=lambda item: (
            item[0],
            item[1],
            item[2],
            item[3],
            item[4].actor,
            item[4].action,
            item[4].object,
        )
    )
    cut = ranked[NOTABLE_BUDGET - 1][0] if len(ranked) > NOTABLE_BUDGET else None
    tied_at_cut = sum(1 for item in ranked if item[0] == cut) if cut is not None else 0
    notables: list[Notable] = []
    for measure, _specificity_value, _events, source_id, behaviour, why in ranked[:NOTABLE_BUDGET]:
        notables.append(
            _make(
                generator="peer_rare",
                basis="behaviour_share",
                what=_behaviour_words(behaviour),
                entities=(
                    ("actor", behaviour.actor),
                    ("action", behaviour.action),
                    ("object", behaviour.object),
                ),
                source_id=source_id,
                first_seen=behaviour.first_seen,
                last_seen=behaviour.last_seen,
                counts={
                    "events": behaviour.events,
                    "hosts": behaviour.hosts,
                    "actors": behaviour.actors,
                },
                measure_name="host_share_x_actor_share",
                measure_value=measure,
                why=why,
                evidence=(
                    {
                        "line": behaviour.example_raw,
                        "query": behaviour.example_query,
                        "earliest": behaviour.example_earliest,
                        "latest": behaviour.example_latest,
                    },
                ),
            )
        )
    return notables, {
        "existed": len(ranked),
        "kept": len(notables),
        "tied_at_cut": tied_at_cut,
        "tie_break": ["measure", "specificity", "events", "lexical"],
    }


def _index_terms(notable: Notable) -> list[str]:
    """Values eligible for exact identity counts; the query renders TERM() or phrase per value."""
    return [
        value.strip()
        for role, value in notable.entities
        if role in ("actor", "object") and value.strip()
    ][:EXACT_TERMS]


def _exact_count(
    executor: HuntExecutor, index: str, start: float, end: float, notable: Notable
) -> tuple[int | None, str | None]:
    """Whole-index event count for one notable's identity terms, or why it was not counted."""
    terms = _index_terms(notable)
    if not terms:
        return None, "no_index_terms"
    query = f"| tstats count where index={_quote(index)} " + " ".join(
        _search_term(value) for value in terms
    )
    try:
        read = executor.read(query, start, end, kind="exact_count", row_cap=1)
    except Exception as exc:  # noqa: BLE001 -- an exact count that cannot run is declared
        return None, f"read_failed:{type(exc).__name__}"
    if not read.rows:
        return None, "no_count_row"
    value = read.rows[0].get("count")
    if value is None:
        return None, "bad_count"
    try:
        count = int(float(value))
    except (TypeError, ValueError):
        return None, "bad_count"
    sampled = int(notable.counts.get("events") or 0)
    if count == 0:
        return None, "no_index_match"
    if count < sampled:
        return None, "below_sample"
    return count, None


def exact_counts(
    executor: HuntExecutor,
    index: str,
    start: float,
    end: float,
    notables: Sequence[Notable],
    *,
    budget: int = EXACT_COUNT_BUDGET,
) -> tuple[list[Notable], dict[str, Any]]:
    """Replace sampled events with exact whole-index counts where the identity terms allow it."""
    began = time.monotonic()
    chosen = list(notables[: max(0, budget)])
    updated = list(notables)
    concurrency = getattr(getattr(executor, "budget", None), "concurrency", 1)
    with ThreadPoolExecutor(max_workers=min(len(chosen) or 1, concurrency)) as pool:
        futures = [
            pool.submit(_exact_count, executor, index, start, end, notable) for notable in chosen
        ]
        results = [future.result() for future in futures]
    reasons: dict[str, int] = {}
    by_source: dict[str, int] = {}
    counted = 0
    for position, (count, reason) in enumerate(results):
        if count is None:
            key = reason or "unknown"
            reasons[key] = reasons.get(key, 0) + 1
            continue
        notable = chosen[position]
        counts = dict(notable.counts)
        counts["sampled_events"] = counts.get("events")
        counts["events"] = count
        counts["counted_from"] = "index_terms"
        updated[position] = replace(notable, counts=counts)
        counted += 1
        by_source[notable.source_id] = by_source.get(notable.source_id, 0) + 1
    return updated, {
        "candidates": len(notables),
        "budget": min(max(0, budget), len(notables)),
        "counted": counted,
        "queries": len(chosen),
        "reasons": reasons,
        "by_source": by_source,
        "seconds": round(time.monotonic() - began, 3),
    }


def behaviour_words(actor: str, action: str, object_value: str) -> str:
    return normalized_behaviour_words(actor, action, object_value)


def normalized_behaviour_words(
    actor: str,
    action: str,
    object_value: str,
    *,
    actor_field: str = "",
    action_field: str = "",
) -> str:
    """Format the shared run and manifest embedding statement for one behaviour."""
    parts = []
    if actor:
        role = "program" if actor_field.casefold() == "program" else "actor"
        parts.append(f"{role} {actor}")
    if action and action_field.casefold() != "template":
        parts.append(f"did {action}")
    if object_value:
        parts.append(f"to {object_value}")
    return " ".join(parts) or "an unnamed behaviour"


def _behaviour_words(behaviour: Behaviour) -> str:
    return normalized_behaviour_words(
        behaviour.actor,
        behaviour.action,
        behaviour.object,
        actor_field=behaviour.actor_field,
        action_field=behaviour.action_field,
    )


def _robust_z(counts: Sequence[int]) -> tuple[float, int]:
    """The hour most unlike this source's own history, by median/MAD over log counts."""
    logs = [math.log1p(float(value)) for value in counts]
    median = statistics.median(logs)
    mad = statistics.median(abs(value - median) for value in logs)
    scores = [(value - median) / (mad + 0.5) for value in logs]
    peak = max(range(len(scores)), key=lambda index: (scores[index], -index))
    return round(scores[peak], 3), peak


def hourly_series(
    executor: HuntExecutor, index: str, start: float, end: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Per-source event counts by hour, read from indexed terms only."""
    began = time.monotonic()
    query = (
        "| tstats count where index="
        f"{_quote(index)} by sourcetype _time span={splunk_span(adaptive_span_seconds(start, end))}"
    )
    try:
        result = executor.read(query, start, end, kind="deviation_series", row_cap=SERIES_ROWS)
    except Exception as exc:  # noqa: BLE001 -- a failed series read is declared coverage
        return [], {"error": f"{type(exc).__name__}", "seconds": round(time.monotonic() - began, 3)}
    return [dict(row) for row in result.rows], {
        "requests": 1,
        "rows": len(result.rows),
        "censored": result.reason,
        "seconds": round(time.monotonic() - began, 3),
    }


def _hour(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _series_by_source(rows: Sequence[Mapping[str, Any]]) -> dict[str, list[tuple[float, int]]]:
    grouped: dict[str, list[tuple[float, int]]] = {}
    for row in rows:
        name = str(row.get("sourcetype") or "")
        if not name:
            continue
        try:
            count = int(float(row.get("count") or 0))
        except (TypeError, ValueError):
            count = 0
        grouped.setdefault(name, []).append((_hour(row.get("_time")), count))
    for series in grouped.values():
        series.sort()
    return grouped


def _bucket_shifts(
    grouped: Mapping[str, Sequence[tuple[float, int]]],
) -> tuple[dict[str, list[tuple[float, float, int]]], dict[float, float]]:
    """Per-source robust z series and fleet-wide common-mode positive shift per bucket."""
    per_source: dict[str, list[tuple[float, float, int]]] = {}
    by_bucket: dict[float, list[float]] = {}
    for name, series in grouped.items():
        if len(series) < MIN_SERIES_PERIODS:
            continue
        logs = [math.log1p(float(count)) for _hour, count in series]
        median = statistics.median(logs)
        mad = statistics.median(abs(value - median) for value in logs)
        scored = [((math.log1p(float(c)) - median) / (mad + 0.5), h, c) for h, c in series]
        per_source[name] = scored
        for z_val, hour, _count in scored:
            by_bucket.setdefault(hour, []).append(z_val)
    shifts = {
        hour: max(0.0, statistics.median(vals)) if len(vals) >= MIN_SERIES_PERIODS else 0.0
        for hour, vals in by_bucket.items()
    }
    return per_source, shifts


def _source_deviations(
    grouped: Mapping[str, Sequence[tuple[float, int]]],
    index: str,
    index_start: float,
    *,
    eligible_sources: set[str] | frozenset[str] | None = None,
    span_seconds: int = SERIES_SPAN_SECONDS,
) -> tuple[list[Notable], list[Notable], dict[str, Any]]:
    per_source, shifts = _bucket_shifts(grouped)
    bursts: list[tuple[float, str, float, int, float]] = []
    firsts: list[tuple[float, str, float]] = []
    for name, series in grouped.items():
        if eligible_sources and name not in eligible_sources:
            continue
        if name in per_source:
            raw_z, hour, count = max(
                per_source[name],
                key=lambda item: (item[0] - shifts[item[1]], -item[1]),
            )
            adj = round(raw_z - shifts[hour], 3)
            bursts.append((adj, name, hour, count, round(raw_z, 3)))
        firsts.append((series[0][0] - index_start, name, series[0][0]))
    bursts.sort(key=lambda item: (-item[0], item[1]))
    firsts.sort(key=lambda item: (-item[0], item[1]))
    series_query = f"| tstats count where index={_quote(index)} by sourcetype _time span={splunk_span(span_seconds)}"
    width = "four hours" if span_seconds == SERIES_SPAN_SECONDS else splunk_span(span_seconds)
    bucket = "four-hour" if span_seconds == SERIES_SPAN_SECONDS else splunk_span(span_seconds)
    burst_notables = [
        _make(
            generator="deviation",
            basis="source_burst",
            what=f"source {name} burst to {count} events in {width}",
            entities=(("source", name),),
            source_id=f"{index}:{name}",
            first_seen=hour,
            last_seen=hour + span_seconds,
            counts={"events": count},
            measure_name="robust_z",
            measure_value=adj,
            why=f"log count {raw_z} robust deviations above its median ({adj} above fleet shift)",
            evidence=(
                {
                    "line": f"sourcetype={name} at={hour:.0f} count={count} z={raw_z} adj={adj}",
                    "query": series_query,
                    "earliest": hour,
                    "latest": hour + span_seconds,
                },
            ),
        )
        for adj, name, hour, count, raw_z in bursts[:DEVIATION_SOURCE_BUDGET]
    ]
    first_notables = [
        _make(
            generator="deviation",
            basis="source_first_seen",
            what=f"source {name} first appeared {late / 86400.0:.1f} days into the index",
            entities=(("source", name),),
            source_id=f"{index}:{name}",
            first_seen=hour,
            last_seen=hour + span_seconds,
            counts={},
            measure_name="seconds_after_index_start",
            measure_value=round(late, 3),
            why=f"first {bucket} bucket this source was observed in, relative to the index start",
            evidence=(
                {
                    "line": f"sourcetype={name} first_at={hour:.0f}",
                    "query": series_query,
                    "earliest": hour,
                    "latest": hour + span_seconds,
                },
            ),
        )
        for late, name, hour in firsts[:DEVIATION_SOURCE_BUDGET]
    ]
    return (
        burst_notables,
        first_notables,
        {
            "sources": len(grouped),
            "bursts": len(bursts),
            "first_seen": len(firsts),
        },
    )


def _behaviour_first_notable(behaviour: Behaviour, index_start: float) -> Notable:
    late = behaviour.first_seen - index_start
    return _make(
        generator="deviation",
        basis="behaviour_first_seen",
        what=_behaviour_words(behaviour) + f" first appeared {late / 86400.0:.1f} days in",
        entities=(
            ("actor", behaviour.actor),
            ("action", behaviour.action),
            ("object", behaviour.object),
        ),
        source_id=behaviour.source_id,
        first_seen=behaviour.first_seen,
        last_seen=behaviour.last_seen,
        counts={"events": behaviour.events},
        measure_name="seconds_after_index_start",
        measure_value=round(late, 3),
        why="first hour this behaviour was observed, relative to the index start",
        evidence=(
            {
                "line": behaviour.example_raw,
                "query": behaviour.example_query,
                "earliest": behaviour.example_earliest,
                "latest": behaviour.example_latest,
            },
        ),
    )


def _value_shape(value: str) -> str:
    """A derived value shape, one class per character: digit and letter runs collapse."""
    return "".join(
        "#" if char.isdigit() else "a" if char.isalpha() else char for char in value.casefold()
    )[:80]


def _deviation_pattern(behaviour: Behaviour) -> tuple[str, ...]:
    """Structurally isomorphic behaviours: same fields and shapes, whatever the dynamic IDs are."""
    return (
        behaviour.source_id,
        behaviour.actor_field,
        _value_shape(behaviour.actor),
        behaviour.action_field,
        behaviour.action,
        behaviour.object_field,
        _value_shape(behaviour.object),
    )


def _pattern_representatives(items: Sequence[Behaviour]) -> list[Behaviour]:
    """Newest reps per structural pattern, interleaved so randomized IDs cannot crowd others out."""
    patterns: dict[tuple[str, ...], list[Behaviour]] = defaultdict(list)
    for item in items:
        patterns[_deviation_pattern(item)].append(item)
    groups = [group[:DEVIATION_PATTERN_BUDGET] for group in patterns.values()]
    return _interleave(groups, DEVIATION_BEHAVIOUR_BUDGET)


def _behaviour_deviations(
    behaviours: Sequence[Behaviour], index_start: float
) -> tuple[list[Notable], dict[str, Any]]:
    by_source: dict[str, list[Behaviour]] = {}
    for behaviour in behaviours:
        by_source.setdefault(behaviour.source_id, []).append(behaviour)
    groups: list[list[Notable]] = []
    representatives_total = 0
    for items in by_source.values():
        items.sort(key=lambda item: (-item.first_seen, item.actor, item.action, item.object))
        representatives = _pattern_representatives(items)
        representatives_total += len(representatives)
        groups.append([_behaviour_first_notable(item, index_start) for item in representatives])
    groups.sort(key=lambda group: (-group[0].measure_value, group[0].source_id))
    found = _interleave(groups, DEVIATION_BEHAVIOUR_BUDGET)
    patterns = len({_deviation_pattern(item) for item in behaviours})
    return found, {
        "existed": len(behaviours),
        "kept": len(found),
        "patterns": patterns,
        "pattern_capped": len(behaviours) - representatives_total,
    }


def _behaviour_bursts(
    behaviours: Sequence[Behaviour],
    peaks: Mapping[BehaviourIdentity, tuple[int, float]],
) -> tuple[list[Notable], dict[str, Any]]:
    """Rank four-hour behaviour peaks against the other behaviours in their source."""
    by_source: dict[str, list[Behaviour]] = {}
    for behaviour in behaviours:
        by_source.setdefault(behaviour.source_id, []).append(behaviour)
    ranked: list[tuple[float, int, Behaviour, int, float]] = []
    for rows in by_source.values():
        values = []
        windows = []
        for behaviour in rows:
            peak, window = peaks.get(behaviour_identity(behaviour), (0, 0.0))
            values.append(peak)
            windows.append(window)
        logs = [math.log1p(value) for value in values]
        median = statistics.median(logs)
        mad = statistics.median(abs(value - median) for value in logs)
        source_events = sum(behaviour.events for behaviour in rows)
        for behaviour, peak, window in zip(rows, values, windows, strict=True):
            score = (math.log1p(peak) - median) / (mad + 0.5)
            ranked.append((score, peak, behaviour, source_events, window))
    ranked.sort(
        key=lambda item: (
            -item[0],
            -item[1],
            item[2].source_id,
            item[2].actor,
            item[2].action,
            item[2].object,
        )
    )
    found = [
        _make(
            generator="deviation",
            basis="behaviour_burst",
            what=_behaviour_words(behaviour) + f" burst to {peak} events in one four-hour bucket",
            entities=(
                ("actor", behaviour.actor),
                ("action", behaviour.action),
                ("object", behaviour.object),
            ),
            source_id=behaviour.source_id,
            first_seen=behaviour.first_seen,
            last_seen=behaviour.last_seen,
            counts={
                "events": behaviour.events,
                "peak_bucket_events": peak,
                "source_events": source_events,
            },
            measure_name="robust_z",
            measure_value=score,
            why=f"{peak} of {behaviour.events} sampled events occurred in one four-hour bucket",
            evidence=(
                {
                    "line": behaviour.example_raw,
                    "query": behaviour.example_query,
                    "earliest": window,
                    "latest": window + SERIES_SPAN_SECONDS,
                },
            ),
        )
        for score, peak, behaviour, _source_events, window in ranked[:DEVIATION_BEHAVIOUR_BUDGET]
    ]
    return found, {"existed": len(ranked), "kept": len(found)}


def _unified_bursts(
    source_bursts: Sequence[Notable], behaviour_bursts: Sequence[Notable]
) -> tuple[list[Notable], dict[str, Any]]:
    """Let exceptional behaviour peaks compete inside the source-burst allocation."""
    baseline = max((notable.measure_value for notable in source_bursts), default=0.0)
    admitted = [notable for notable in behaviour_bursts if notable.measure_value > baseline][
        :DEVIATION_BURST_ALLOWANCE
    ]
    unified = sorted(
        [*source_bursts, *admitted],
        key=lambda notable: (-notable.measure_value, notable.source_id, notable.what),
    )[: len(source_bursts)]
    return unified, {
        "candidates": len(behaviour_bursts),
        "admitted": len(admitted),
        "source_baseline": baseline,
    }


def _interleave[T](groups: Sequence[Sequence[T]], limit: int) -> list[T]:
    kept: list[T] = []
    index = 0
    while len(kept) < limit and any(index < len(group) for group in groups):
        for group in groups:
            if index < len(group) and len(kept) < limit:
                kept.append(group[index])
        index += 1
    return kept


def generate(
    executor: HuntExecutor,
    index: str,
    start: float,
    end: float,
    cards: Sequence[SourceCard],
    facts_by_source: Mapping[str, SourceFacts],
    behaviours: Sequence[Behaviour],
    source_stats: Mapping[str, Mapping[str, Any]],
    enabled: Sequence[str],
    behaviour_peaks: Mapping[BehaviourIdentity, tuple[int, float]] | None = None,
) -> tuple[list[Notable], dict[str, Any]]:
    """Run each enabled generator on its own and keep a bounded, ordered slice of each."""
    began = time.monotonic()
    notables: list[Notable] = []
    receipt: dict[str, Any] = {"enabled": list(enabled), "seconds": {}}
    if "alerts" in enabled:
        started = time.monotonic()
        found, detail = alerts(executor, cards, facts_by_source)
        notables.extend(found)
        receipt["alerts"] = detail
        receipt["seconds"]["alerts"] = round(time.monotonic() - started, 3)
    if "peer_rare" in enabled:
        found, detail = peer_rare(behaviours, source_stats)
        if found:
            found, detail["exact_counts"] = exact_counts(executor, index, start, end, found)
        notables.extend(found)
        receipt["peer_rare"] = detail
    if "deviation" in enabled:
        started = time.monotonic()
        rows, series_receipt = hourly_series(executor, index, start, end)
        grouped = _series_by_source(rows)
        origin = (
            start
            if start > 0
            else min((series[0][0] for series in grouped.values() if series), default=start)
        )
        eligible = {card.sourcetype for card in cards if "behaviours" in card_consumers(card)}
        span_seconds = adaptive_span_seconds(start, end)
        bursts, firsts, detail = _source_deviations(
            grouped, index, origin, eligible_sources=eligible or None, span_seconds=span_seconds
        )
        behaviour_bursts, burst_detail = _behaviour_bursts(behaviours, behaviour_peaks or {})
        bursts, unified_detail = _unified_bursts(bursts, behaviour_bursts)
        behaviour_firsts, behaviour_detail = _behaviour_deviations(behaviours, origin)
        found = _interleave([bursts, firsts, behaviour_firsts], NOTABLE_BUDGET)
        notables.extend(found)
        receipt["deviation"] = {
            **detail,
            **behaviour_detail,
            "behaviour_bursts": {**burst_detail, **unified_detail},
            "series": series_receipt,
            "kept": len(found),
            "existed": detail["bursts"]
            + detail["first_seen"]
            + behaviour_detail["existed"]
            + unified_detail["admitted"],
        }
        receipt["seconds"]["deviation"] = round(time.monotonic() - started, 3)
    receipt["total"] = len(notables)
    receipt["seconds"]["total"] = round(time.monotonic() - began, 3)
    return notables, receipt
