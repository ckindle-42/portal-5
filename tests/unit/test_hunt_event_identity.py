"""Slice H1 structural regression tests: event identity, open-world partitions,
sourcetype case, counter telemetry, rare misfit shapes, bounded bisection."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import duckdb

from portal.modules.security.core.hunt.notables import behaviours, relate
from portal.modules.security.core.hunt.notables.behaviours import (
    _key_source,
    _read_priority,
    _read_whole_span,
    create_events,
    read_behaviour_source,
)
from portal.modules.security.core.hunt.notables.cards import (
    SourceCard,
    counter_telemetry,
    reconcile_kind,
)
from portal.modules.security.core.hunt.notables.misfit import (
    MISFIT_NOVEL_KEEP,
    generate_misfit,
)
from portal.modules.security.core.hunt.notables.parse import Parsed, choose_partition
from portal.modules.security.core.hunt.notables.sample import (
    RowSet,
    SourceFacts,
    inclusive_end,
    index_facts,
)

SHARED_LINE = "level=alert user=alice action=read object=/etc/shadow path=/etc/shadow " * 4


def _activity_card(
    kind_facts: dict[str, Any], cache_key: str, kind: str = "activity"
) -> SourceCard:
    return SourceCard(
        index="i",
        sourcetype="st",
        kind=kind,
        roles={"actor": ("user",), "action": ("action",)},
        understood=True,
        reason=None,
        fmt="kv",
        coverage=1.0,
        fields=(),
        sample={},
        facts={},
        model={},
        cache_key=cache_key,
        kind_facts=kind_facts,
    )


def test_line_prefix_never_verifies_across_sources_or_outside_the_span(tmp_path: Path) -> None:
    """A stored line resolves only within its own source, host and time window."""
    con = duckdb.connect(str(tmp_path / relate.STORE_FILE))
    create_events(con)
    con.executemany(
        "INSERT INTO events (source_id, host, ts, raw, query) VALUES (?, ?, ?, ?, ?)",
        [
            ("idx:src_a", "host-a", 150.0, SHARED_LINE, 'search index="i" source="/a" | head 5'),
            ("idx:src_b", "host-b", 150.0, SHARED_LINE, 'search index="i" source="/b" | head 5'),
        ],
    )
    con.close()
    events = relate._event_rows(tmp_path, {})
    line_index = relate._stored_line_index(events)
    assert len(line_index[relate._line_key(SHARED_LINE)]) == 2

    unit = relate.CaseUnit(
        "n1#user:alice",
        "signal",
        "user:alice",
        "alice",
        "idx:src_a",
        "",
        100.0,
        200.0,
        lines=({"line": SHARED_LINE, "query": "q", "earliest": 149.0, "latest": 151.0},),
        notable_id="n1",
    )
    matches = relate._stored_matches(unit, line_index)
    assert [row["source_id"] for row in matches] == ["idx:src_a"]
    assert relate._unit_verified(unit, events, line_index) is True

    other_source = relate.CaseUnit(
        unit.unit_id,
        unit.kind,
        unit.key,
        unit.value,
        "idx:src_b",
        "",
        unit.start,
        unit.end,
        lines=unit.lines,
        notable_id="n1",
    )
    other_matches = relate._stored_matches(other_source, line_index)
    assert [row["source_id"] for row in other_matches] == ["idx:src_b"]
    assert relate._unit_verified(other_source, events, line_index) is True

    other_host = relate.CaseUnit(
        unit.unit_id,
        unit.kind,
        unit.key,
        unit.value,
        "idx:src_a",
        "host-b",
        unit.start,
        unit.end,
        lines=unit.lines,
        notable_id="n1",
    )
    assert relate._unit_verified(other_host, events, line_index) is False

    outside = relate.CaseUnit(
        unit.unit_id,
        unit.kind,
        unit.key,
        unit.value,
        "idx:src_a",
        "",
        1000.0,
        1100.0,
        lines=unit.lines,
        notable_id="n1",
    )
    assert relate._unit_verified(outside, events, line_index) is False


def test_index_facts_merges_case_only_duplicate_sourcetypes() -> None:
    """Case-only duplicate sourcetypes merge into one source, keeping volumes and names."""
    volume = [
        {"sourcetype": "SrcA", "count": "10", "first": "100.0", "last": "200.0"},
        {"sourcetype": "srca", "count": "5", "first": "120.0", "last": "180.0"},
        {"sourcetype": "SrcB", "count": "3", "first": "100.0", "last": "150.0"},
    ]
    sources = [
        {
            "sourcetype": "SrcA",
            "source": "/p/a",
            "host": "h1",
            "count": "6",
            "first": "100.0",
            "last": "200.0",
        },
        {
            "sourcetype": "srca",
            "source": "/p/a",
            "host": "h2",
            "count": "4",
            "first": "120.0",
            "last": "180.0",
        },
        {
            "sourcetype": "srca",
            "source": "/p/b",
            "host": "h2",
            "count": "1",
            "first": "150.0",
            "last": "180.0",
        },
        {
            "sourcetype": "SrcB",
            "source": "/p/c",
            "host": "h3",
            "count": "3",
            "first": "100.0",
            "last": "150.0",
        },
    ]
    hosts = [
        {"sourcetype": "SrcA", "host": "h1", "count": "6"},
        {"sourcetype": "srca", "host": "h2", "count": "5"},
        {"sourcetype": "SrcB", "host": "h3", "count": "3"},
    ]
    cadence = [
        {"sourcetype": "SrcA", "_time": "86400.0", "count": "7"},
        {"sourcetype": "srca", "_time": "86400.0", "count": "3"},
        {"sourcetype": "srca", "_time": "172800.0", "count": "5"},
        {"sourcetype": "SrcB", "_time": "86400.0", "count": "3"},
    ]

    def read(query: str, start: float, end: float, **options: Any) -> Any:
        del start, end, options
        if "by sourcetype _time" in query:
            return SimpleNamespace(rows=cadence, reason=None)
        if "by sourcetype source host" in query:
            return SimpleNamespace(rows=sources, reason=None)
        if "by sourcetype host" in query:
            return SimpleNamespace(rows=hosts, reason=None)
        if "by sourcetype" in query:
            return SimpleNamespace(rows=volume, reason=None)
        return SimpleNamespace(rows=[], reason=None)

    executor = SimpleNamespace(read=read)
    facts, notes = index_facts(executor, "i", 0.0, 1000.0)  # type: ignore[arg-type]

    assert len(facts) == 2
    merged = facts[0]
    assert merged.sourcetype == "SrcA"
    assert merged.events == 15
    assert merged.first == 100.0 and merged.last == 200.0
    assert merged.hosts == ("h1", "h2") and merged.host_count == 2
    assert merged.sources == ("/p/a", "/p/b") and merged.source_count == 2
    assert merged.active_periods == 2 and merged.periods == 2
    assert any(note.startswith("sourcetype_case_merged:") and "SrcA" in note for note in notes)
    assert facts[1].sourcetype == "SrcB" and facts[1].events == 3


def test_choose_partition_rejects_numeric_instance_fields() -> None:
    """A field whose values are all numeric identifiers never becomes a partition key."""
    parsed: list[Parsed] = []
    for index in range(4):
        parsed.append(Parsed("kv", {"code": "200", "path": f"/a/{index}", "user": "u"}))
        parsed.append(Parsed("kv", {"code": "404", "path": f"/b/{index}", "missing": "m"}))
    assert choose_partition(parsed) is None


def test_choose_partition_keeps_categorical_keys() -> None:
    """A low-cardinality categorical field with distinct schemas still partitions."""
    parsed: list[Parsed] = []
    for index in range(4):
        parsed.append(Parsed("kv", {"level": "auth", "user": f"u{index}", "action": "login"}))
        parsed.append(Parsed("kv", {"level": "net", "src": f"10.0.0.{index}", "dst": "x"}))
    partition = choose_partition(parsed)
    assert partition is not None and partition.field == "level"


def test_parseable_out_of_partition_events_are_extracted_not_discarded(tmp_path: Path) -> None:
    """Residual events parse and key under the card structure; only junk stays a misfit."""
    con = duckdb.connect(":memory:")
    create_events(con)
    facts = SourceFacts(
        index="i",
        sourcetype="st",
        events=5,
        first=100.0,
        last=200.0,
        hosts=("h",),
        host_count=1,
        sources=("/p",),
        source_count=1,
    )
    card = SourceCard(
        index="i",
        sourcetype="st",
        kind="activity",
        roles={"actor": ("user",), "action": ("action",)},
        understood=True,
        reason=None,
        fmt="kv",
        coverage=1.0,
        fields=(),
        sample={},
        facts={},
        model={},
        cache_key="k",
        part_field="level",
        part_value="a",
    )
    rows = [
        {"_raw": "level=a user=alice action=read", "_time": "110.0", "host": "h"},
        {"_raw": "level=a user=carol action=write", "_time": "120.0", "host": "h"},
        {"_raw": "level=b user=bob action=read", "_time": "130.0", "host": "h"},
        {"_raw": "level=b user=dave action=write", "_time": "140.0", "host": "h"},
        {"_raw": "not parseable at all !!!", "_time": "150.0", "host": "h"},
    ]
    receipts, total, _overrides, misfits, stats, _files = _key_source(
        con,
        [card],
        facts,
        100,
        None,
        0.0,
        read=RowSet(rows=list(rows)),  # type: ignore[arg-type]
    )
    stored = con.execute("SELECT host, ts, raw FROM events ORDER BY ts").fetchall()
    con.close()
    assert len(stored) == 4 and total == 4
    assert [row[2] for row in stored] == [
        "level=a user=alice action=read",
        "level=a user=carol action=write",
        "level=b user=bob action=read",
        "level=b user=dave action=write",
    ]
    assert receipts[0]["events_residual"] == 2
    assert stats["misfit_lines"] == 1 and stats["shapes"] == 1
    assert len(misfits) == 1


def test_novel_source_keeps_bounded_rarest_shapes() -> None:
    """A high-misfit-share source keeps its rarest shapes, bounded, not a single one."""
    shapes = [
        behaviours.MisfitShape("i:st", f"shape {n:03d} *", 5, 1, 100.0 + n, 100.0 + n, ())
        for n in range(20)
    ]
    cards = [
        SourceCard(
            index="i",
            sourcetype="st",
            kind="activity",
            roles={},
            understood=True,
            reason=None,
            fmt="kv",
            coverage=0.95,
            fields=(),
            sample={},
            facts={},
            model={},
            cache_key="k",
        )
    ]
    stats = {"i:st": {"lines_read": 1000, "misfit_lines": 500}}
    notables, receipt = generate_misfit(cards, {}, shapes, stats)
    assert len(notables) == MISFIT_NOVEL_KEEP
    assert receipt["skipped"]["novel_source_trimmed"] == 20 - MISFIT_NOVEL_KEEP


def test_counter_telemetry_is_reclassified_measurement() -> None:
    """Fixed-cadence counter streams are measurement, structurally, by no field name."""
    counter = {
        "numeric_share": 0.93,
        "identity_share": 0.02,
        "periods": 10,
        "active_share": 1.0,
        "count_cv": 0.1,
    }
    assert counter_telemetry(counter) is True
    kind, note = reconcile_kind("activity", counter)
    assert kind == "measurement"
    assert note is not None and note.startswith("structural_override:counter_cadence")


def test_activity_streams_are_never_reclassified_measurement() -> None:
    """Bursty, identity-bearing activity stays activity; unsupported measurement falls back."""
    live = {
        "numeric_share": 0.6,
        "identity_share": 0.4,
        "periods": 10,
        "active_share": 0.8,
        "count_cv": 3.0,
    }
    assert counter_telemetry(live) is False
    kind, note = reconcile_kind("activity", live)
    assert kind == "activity" and note is not None and note.startswith("kind_conflict")
    kind, _note = reconcile_kind("measurement", {"numeric_share": 0.2})
    assert kind == "activity"


def test_counter_telemetry_loses_read_priority() -> None:
    """Counter streams rank behind entity-bearing sources when the read plan is trimmed."""
    counter = {
        "numeric_share": 0.93,
        "identity_share": 0.02,
        "periods": 10,
        "active_share": 1.0,
        "count_cv": 0.1,
    }
    live = {
        "numeric_share": 0.6,
        "identity_share": 0.4,
        "periods": 10,
        "active_share": 0.8,
        "count_cv": 3.0,
    }
    facts = SourceFacts(
        index="i",
        sourcetype="st",
        events=100,
        first=1.0,
        last=2.0,
        hosts=(),
        host_count=0,
        sources=(),
        source_count=0,
    )
    counter_item = ("i:counter", [_activity_card(counter, "c")], facts, 0.0)
    live_item = ("i:live", [_activity_card(live, "l")], facts, 0.0)
    assert _read_priority(counter_item) > _read_priority(live_item)


def test_whole_read_bisection_shares_the_slot_budget_and_stays_in_bounds(
    monkeypatch: Any,
) -> None:
    """Both halves share the declared slots exactly, and never bisect outside the span."""
    monkeypatch.setattr(behaviours, "_WHOLE_WINDOW_CEILING", 4)
    queries: list[tuple[float, float]] = []

    def read(query: str, start: float, end: float, **options: Any) -> Any:
        del query, options
        queries.append((start, end))
        return SimpleNamespace(
            rows=[{"_time": str(start + index), "_raw": f"e{index}"} for index in range(4)],
            reason=None,
        )

    executor = SimpleNamespace(read=read, budget=SimpleNamespace(concurrency=1))
    facts = SourceFacts(
        index="i",
        sourcetype="st",
        events=100,
        first=1000.0,
        last=1100.0,
        hosts=(),
        host_count=0,
        sources=("/p",),
        source_count=1,
    )

    parts, slots = _read_whole_span(executor, facts, 0.0, 10**9, 0, 4)  # type: ignore[arg-type]

    assert len(queries) == 4 and slots == 0
    assert all(facts.first <= start and end <= inclusive_end(facts.last) for start, end in queries)
    assert sum(len(part.rows) for part in parts) == 8
    assert sum(1 for part in parts if "capped" in part.notes) >= 1


def test_a_mismatched_whole_read_is_not_labeled_whole(monkeypatch: Any) -> None:
    """A whole read returning fewer rows than the source holds is declared censored."""
    monkeypatch.setattr(behaviours, "_WHOLE_WINDOW_CEILING", 8)
    facts = SourceFacts(
        index="i",
        sourcetype="st",
        events=5,
        first=1000.0,
        last=1010.0,
        hosts=(),
        host_count=0,
        sources=("/p",),
        source_count=1,
    )

    def read(query: str, start: float, end: float, **options: Any) -> Any:
        del query, start, end, options
        return SimpleNamespace(
            rows=[{"_time": str(1000.0 + index), "_raw": "x"} for index in range(5)],
            reason=None,
        )

    executor = SimpleNamespace(read=read, budget=SimpleNamespace(concurrency=1))
    found = read_behaviour_source(executor, facts, 100)  # type: ignore[arg-type]
    assert found.read_mode == "whole" and found.coverage == "whole"
    assert not any(note.startswith("source_count_mismatch:") for note in found.notes)

    def read_short(query: str, start: float, end: float, **options: Any) -> Any:
        del query, start, end, options
        return SimpleNamespace(
            rows=[{"_time": str(1000.0 + index), "_raw": "x"} for index in range(2)],
            reason=None,
        )

    short = SimpleNamespace(read=read_short, budget=SimpleNamespace(concurrency=1))
    censored = read_behaviour_source(short, facts, 100)  # type: ignore[arg-type]
    assert censored.read_mode == "whole_censored" and censored.coverage == "partial"
    assert any(note.startswith("source_count_mismatch:") for note in censored.notes)
