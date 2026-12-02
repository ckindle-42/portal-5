"""Slice H6 universal properties: per-row source provenance, localized spans, identity
hygiene, fair ambient gating, set-novelty cache keys and fair multi-source reading."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import duckdb

from portal.modules.security.core.hunt.notables import (
    behaviours,
    generators,
    judge_notables,
    relate,
    run,
    sample,
    spine,
)
from portal.modules.security.core.hunt.notables.cards import SourceCard

DAY = 24 * 3600.0


# ---------------------------------------------------------------- fix 1: per-row source


def _kv_card() -> SourceCard:
    return SourceCard(
        index="i",
        sourcetype="st",
        kind="activity",
        roles={"actor": ("principal",), "action": ("act",)},
        understood=True,
        reason=None,
        fmt="kv",
        coverage=1.0,
        fields=(),
        sample={},
        facts={},
        model={},
        cache_key="k",
    )


def _facts(sources: tuple[str, ...]) -> sample.SourceFacts:
    return sample.SourceFacts(
        index="i",
        sourcetype="st",
        events=10,
        first=0.0,
        last=100.0,
        hosts=(),
        host_count=0,
        sources=sources,
        source_count=len(sources),
    )


def test_keyed_rows_carry_the_row_source_and_target_it_exactly(tmp_path: Path) -> None:
    """Each keyed row keeps its own source path; the query names it, not the top-eight."""
    windows = [(0.0, 10.0)]
    rows = [
        {
            "_raw": "principal=alice act=run",
            "_time": 5.0,
            "host": "h1",
            "source": "/data/true.log",
        }
    ]
    found, _matched, _unparsed = behaviours._extract(_kv_card(), rows, windows)
    assert len(found) == 1
    assert found[0].source == "/data/true.log"

    facts = _facts(("/data/top1.log", "/data/top2.log", "/data/true.log"))
    keyed = behaviours.keyed_rows(_kv_card(), facts, found)
    assert len(keyed) == 1 and len(keyed[0]) == 17
    assert 'source="/data/true.log"' in keyed[0][13]
    assert "OR" not in keyed[0][13]

    con = duckdb.connect(str(tmp_path / "store.duckdb"))
    behaviours.create_events(con)
    con.executemany(behaviours._INSERT, keyed)
    kept, _existed = behaviours.aggregate_events(con)
    con.close()
    assert kept[0].example_source == "/data/true.log"
    # the example window is the example row's own slice, not the group's whole span
    assert (kept[0].example_earliest, kept[0].example_latest) == (0.0, 10.0)


def test_reproduction_query_without_source_keeps_the_pooled_route() -> None:
    """No stored source: the pooled route stays, so callers never regress."""
    facts = _facts(("/a.log", "/b.log"))
    query = behaviours.reproduction_query(facts, ["alice"])
    assert 'source="/a.log"' in query and 'source="/b.log"' in query


def test_event_rows_emit_the_stored_source_without_cloning(tmp_path: Path) -> None:
    """A row with its own source emits that one source even when the query names eight."""
    con = duckdb.connect(str(tmp_path / relate.STORE_FILE))
    behaviours.create_events(con)
    query = " ".join(f'source="/s{n}.log"' for n in range(8))
    con.execute(
        "INSERT INTO events (source_id, host, ts, raw, query, earliest, latest, source)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "i:st",
            "h1",
            5.0,
            "principal=alice act=run",
            f'search index="i" {query} "alice" | head 5',
            0.0,
            10.0,
            "/data/true.log",
        ),
    )
    con.close()
    events = relate._event_rows(tmp_path, {})
    assert len(events) == 1
    stored = next(iter(events.values()))
    assert stored["source"] == "/data/true.log"
    assert stored["source_choices"] == ["/data/true.log"]
    assert relate._source_copies(stored) == [
        {key: value for key, value in stored.items() if key not in relate._EVIDENCE_DROP}
    ]


def test_event_rows_fall_back_to_query_sources_when_source_is_empty(tmp_path: Path) -> None:
    """A pre-H6 store without the source column still resolves sources from the query."""
    con = duckdb.connect(str(tmp_path / relate.STORE_FILE))
    con.execute(
        "CREATE TABLE events (source_id VARCHAR, host VARCHAR, ts DOUBLE, actor_field VARCHAR,"
        " actor VARCHAR, action_field VARCHAR, action VARCHAR, object_field VARCHAR, object VARCHAR,"
        " actor_mode VARCHAR, action_mode VARCHAR, object_mode VARCHAR,"
        " raw VARCHAR, query VARCHAR, earliest DOUBLE, latest DOUBLE)"
    )
    con.execute(
        "INSERT INTO events VALUES ('i:st', 'h1', 5.0, '', '', '', '', '', '', '', '', '',"
        ' \'principal=alice act=run\', \'search index="i" (source="/a.log" OR source="/b.log")'
        ' "alice" | head 5\', 0.0, 10.0)'
    )
    con.close()
    stored = next(iter(relate._event_rows(tmp_path, {}).values()))
    assert stored["source_choices"] == ["/a.log", "/b.log"]
    assert len(relate._source_copies(stored)) == 2


# ------------------------------------------------- fix 2: spans, identity, ambient, seeds


def test_multi_day_signal_localizes_into_one_linkable_window() -> None:
    """A three-day evidence span shrinks to one hour, so the signal joins a same-time episode."""
    row = {
        "first_seen": 1000.0,
        "last_seen": 1000.0 + 3 * DAY,
        "evidence": [{"earliest": 0.0, "latest": 3 * DAY, "line": "principal=alice act=run"}],
    }
    low, high = relate._signal_span(row)
    assert high - low <= relate.CASE_MAX_SPAN_SECONDS
    episode = relate.CaseUnit("e1", "episode", "user:alice", "alice", "i:st", "h1", 900.0, 1100.0)
    signal = relate.CaseUnit(
        "n1#user:alice",
        "signal",
        "user:alice",
        "alice",
        "i:st",
        "",
        low,
        high,
        notable_id="n1",
    )
    assert relate._span_block(signal, episode) == ""
    assert relate._nearest_episode(signal, [episode]) is episode


def test_multi_day_first_seen_span_localizes_without_evidence() -> None:
    """The first_seen..last_seen fallback localizes to one hour from first_seen."""
    row = {"first_seen": 50.0, "last_seen": 50.0 + 3 * DAY}
    low, high = relate._signal_span(row)
    assert (low, high) == (50.0, 50.0 + 3600.0)
    short = {"first_seen": 50.0, "last_seen": 50.0 + 3600.0}
    assert relate._signal_span(short) == (50.0, 50.0 + 3600.0)


def test_object_role_and_static_enums_are_not_user_kinds() -> None:
    """An object-role slot and a two-value enum never promote to a user identity."""
    roles = {("i:st", "slot"): "object"}
    assert spine._may_hold_a_user(("i:st", "slot"), roles) is False
    assert spine._may_hold_a_user(("i:st", "principal"), {("i:st", "principal"): "actor"}) is True

    def event(values: tuple[str, ...]) -> spine.SpineEvent:
        fields = {"principal": values[0], "other": values[1] if len(values) > 1 else "x"}
        return spine.SpineEvent("e1", "i:st", "", "h1", 1.0, "line", fields)

    static = [event(("on", "off")), event(("on", "off")), event(("on", "off"))]
    assert spine.field_kinds(static, {("i:st", "principal"): "actor"}) == {}
    recurring = [event(name) for name in ("anna", "anna", "bob", "bob", "cara", "cara")]
    kinds = spine.field_kinds(recurring, {("i:st", "principal"): "actor"})
    assert kinds == {("i:st", "principal"): "user"}


def _spine_store(out: Path, entities: list[tuple], episodes: list[tuple], totals: dict) -> None:
    con = duckdb.connect(str(out / relate.SPINE_FILE))
    con.execute(
        "CREATE TABLE entities (entity_kind VARCHAR, value VARCHAR, source_id VARCHAR,"
        " events INTEGER)"
    )
    con.execute(
        "CREATE TABLE episodes (episode_id VARCHAR, entity_kind VARCHAR, value VARCHAR,"
        " source_id VARCHAR, host VARCHAR, start_time DOUBLE, end_time DOUBLE,"
        " event_ids VARCHAR, events INTEGER)"
    )
    con.execute("CREATE TABLE episode_links (episode_id VARCHAR, neighbour_id VARCHAR)")
    con.executemany("INSERT INTO entities VALUES (?, ?, ?, ?)", entities)
    con.executemany("INSERT INTO episodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", episodes)
    con.close()
    (out / relate.SPINE_RECEIPT).write_text(
        json.dumps({"sources": {key: {"events": value} for key, value in totals.items()}})
    )


def test_daemon_process_drops_out_but_a_sparse_escalation_stays(tmp_path: Path) -> None:
    """A ubiquitous process drops; a sparse process, device, or named object stays."""
    out = tmp_path
    entities = [
        ("process", "svc.exe", "i:st", 60),
        ("process", "escalate.exe", "i:st", 2),
        ("device", "host-a", "i:st", 5),
        ("device", "always", "i:st", 50),
        ("object", "path=/x", "i:st", 3),
        ("object", "v1=slot", "i:st", 2),
        ("object", "none", "i:st", 2),
        ("user", "anna", "i:st", 4),
    ]
    episodes = [
        ("ep1", "process", "svc.exe", "i:st", "host-a", 0.0, 100.0, "[]", 60),
        ("ep2", "process", "escalate.exe", "i:st", "host-a", 10.0, 12.0, "[]", 2),
        ("ep3", "device", "host-a", "i:st", "host-a", 0.0, 100.0, "[]", 5),
        ("ep3b", "device", "always", "i:st", "host-a", 0.0, 100.0, "[]", 50),
        ("ep4", "object", "path=/x", "i:st", "host-a", 20.0, 21.0, "[]", 3),
        ("ep4b", "object", "v1=slot", "i:st", "host-a", 22.0, 23.0, "[]", 2),
        ("ep4c", "object", "none", "i:st", "host-a", 24.0, 25.0, "[]", 2),
        ("ep5", "user", "anna", "i:st", "host-a", 30.0, 31.0, "[]", 4),
    ]
    _spine_store(out, entities, episodes, {"i:st": 100})
    units, _paths, shares = relate._spine_units(out)
    keys = {unit.key for unit in units}
    assert keys == {"user:anna", "process:escalate.exe", "device:host-a", "object:path=/x"}
    assert shares[("process:escalate.exe", "i:st")] < relate.PROCESS_UBIQUITY
    assert shares[("process:svc.exe", "i:st")] >= relate.PROCESS_UBIQUITY


def test_signal_units_skip_static_slots_and_daemon_processes(tmp_path: Path) -> None:
    """Signals skip template slots, sentinels and ubiquitous keys, and keep sparse resources."""
    paths: dict[str, dict[str, set[str]]] = {
        "svc.exe": {"process:svc.exe": {"i:st"}},
        "escalate.exe": {"process:escalate.exe": {"i:st"}},
        "host-a": {"device:host-a": {"i:st"}},
        "path=/x": {"object:path=/x": {"i:st"}},
        "v1=slot": {"object:v1=slot": {"i:st"}},
        "none": {"object:none": {"i:st"}},
    }
    shares = {
        ("process:svc.exe", "i:st"): 0.6,
        ("process:escalate.exe", "i:st"): 0.02,
        ("device:host-a", "i:st"): 0.05,
        ("object:path=/x", "i:st"): 0.03,
        ("object:v1=slot", "i:st"): 0.01,
        ("object:none", "i:st"): 0.01,
    }
    rows = [
        {
            "notable_id": "n1",
            "generator": "alerts",
            "source_id": "i:st",
            "first_seen": 1.0,
            "last_seen": 2.0,
            "measure": {"value": 1.0},
            "entities": [
                {"role": "object", "value": "svc.exe"},
                {"role": "object", "value": "escalate.exe"},
                {"role": "object", "value": "host-a"},
                {"role": "object", "value": "path=/x"},
                {"role": "object", "value": "v1=slot"},
                {"role": "object", "value": "none"},
            ],
        }
    ]
    units = relate._signal_units(rows, paths, shares)
    assert [unit.key for unit in units] == [
        "process:escalate.exe",
        "device:host-a",
        "object:path=/x",
    ]


def test_multisource_burst_attacker_stays_non_ambient(tmp_path: Path) -> None:
    """Spread across sources with a burst footprint is a campaign; only persistent spread is ambient."""
    prevalence = relate._entity_prevalence(1, 4, "evil", 7, 10, persistent=False)
    assert prevalence.ambient is False and prevalence.distinctiveness > 0
    daemon = relate._entity_prevalence(1, 4, "svc", 7, 10, persistent=True)
    assert daemon.ambient is True
    # absent temporal evidence keeps the old semantics (the sources test alone decides)
    assert relate._entity_prevalence(1, 4, "x", 7, 10).ambient is True

    out = tmp_path
    episodes: list[tuple] = []
    entities: list[tuple] = []
    for n in range(4):  # one attacker value across four sources inside one hour
        episodes.append(
            (f"atk{n}", "user", "evil", f"i:atk{n}", "victim-host", 1000.0, 4600.0, "[]", 5)
        )
        entities.append(("user", "evil", f"i:atk{n}", 5))
    for n in range(2):  # filler sources, each with its own host
        episodes.append(
            (f"fill{n}", "user", f"calm{n}", f"i:rest{n}", f"rest-host-{n}", 100.0, 200.0, "[]", 2)
        )
        entities.append(("user", f"calm{n}", f"i:rest{n}", 2))
    for n in range(4):  # one daemon value spread across four sources for the whole run
        episodes.append(
            (f"svc{n}", "user", "svc", f"i:svc{n}", "svc-host", 0.0, 100_000.0, "[]", 4)
        )
        entities.append(("user", "svc", f"i:svc{n}", 4))
    _spine_store(out, entities, episodes, {"i:svc0": 4})
    _pairs, prevalence_map = relate._spine_graph(out)
    assert prevalence_map["user:evil"].ambient is False
    assert prevalence_map["user:svc"].ambient is True


def test_one_repetitive_identity_cannot_burn_every_seed_slot() -> None:
    """A repeated (source, identity) keeps two seeds; distinct identities fill the rest."""
    info = {
        "kind": "activity",
        "fmt": "kv",
        "actor_field": "principal",
        "roles": {"actor": ["principal"]},
    }
    identity = {"i:rep": info, "i:var": info}
    rows = []
    for n in range(relate.MAX_SEEDS):
        rows.append(
            {
                "notable_id": f"rep-{n}",
                "generator": "alerts",
                "source_id": "i:rep",
                "first_seen": 10.0,
                "last_seen": 20.0,
                "entities": [{"role": "actor", "value": "sameuser"}],
            }
        )
        rows.append(
            {
                "notable_id": f"var-{n}",
                "generator": "alerts",
                "source_id": "i:var",
                "first_seen": 10.0,
                "last_seen": 20.0,
                "entities": [{"role": "actor", "value": f"user{n:02d}"}],
            }
        )
    shares = {
        ("i:rep", "sameuser"): 0.9,
        **{("i:var", f"user{n:02d}"): 0.05 for n in range(relate.MAX_SEEDS)},
    }
    seeds = relate._seed_records(rows, 0.0, 1_000.0, identity, shares, {})
    assert len(seeds) == relate.MAX_SEEDS
    counts = Counter(str(seed["row"]["notable_id"]).split("-")[0] for seed in seeds)
    assert counts["rep"] == 2  # one repetitive identity keeps two slots, no more
    assert counts["var"] == relate.MAX_SEEDS - 2


def test_relate_notables_verify_through_the_judge_index(tmp_path: Path) -> None:
    """A relate case's member resolves: the index merges relate notables and their evidence lines."""
    out = tmp_path
    (out / "notables.jsonl").write_text(
        json.dumps({"notable_id": "head-1", "what": "head notable"}) + "\n"
    )
    relate_row = {
        "notable_id": "relate-abc",
        "generator": "relate",
        "what": "related line",
        "source_id": "idx:st",
        "first_seen": 5.0,
        "last_seen": 5.0,
        "evidence": [
            {"line": "principal=evil acted on victim-host", "earliest": 4.0, "latest": 6.0}
        ],
    }
    (out / relate.RELATE_FILE).write_text(json.dumps({"receipt": {}, "notables": [relate_row]}))

    index = judge_notables._notable_index(out)
    assert "head-1" in index and "relate-abc" in index
    assert index["head-1"]["what"] == "head notable"

    facts = judge_notables.load_case_facts(out)
    member = {
        "type": "signal",
        "value": "evil",
        "notable_id": "relate-abc",
        "source_id": "idx:st",
    }
    ok, reason = judge_notables._member_verified(member, facts, index)
    assert ok is True and reason == "notable_line"

    missing = {"type": "signal", "value": "evil", "notable_id": "gone", "source_id": "idx:st"}
    ok, reason = judge_notables._member_verified(missing, facts, index)
    assert ok is False and reason == "notable_missing"


# ------------------------------------------------------------ fix 3: set-novelty keys


def test_novelty_rows_carry_a_non_empty_unique_content_key() -> None:
    """Two different candidates never share a cache key, and no key is ever empty."""
    rows = [
        (1.0, "i:st", 'search index="i"', "unit=a.service ran"),
        (2.0, "i:st", 'search index="i"', "unit=a.service ran"),
    ]
    first = relate._novelty_row("i", "h1", "unit", "a.service", rows)
    second = relate._novelty_row("i", "h1", "unit", "b.service", rows)
    third = relate._novelty_row("i", "h2", "unit", "a.service", rows)
    keys = {first["content_key"], second["content_key"], third["content_key"]}
    assert len(keys) == 3
    assert all(key.startswith("set_novelty:") for key in keys)


def test_novelty_candidates_from_the_store_never_poison_the_cache(tmp_path: Path) -> None:
    """Every store-derived set-novelty row carries its own content key; queries keep the path."""
    con = duckdb.connect(str(tmp_path / relate.STORE_FILE))
    behaviours.create_events(con)
    lines = [
        ("i:st", "h1", 1.0, "unit=a.service started"),
        ("i:st", "h1", 2.0, "unit=b.service started"),
        ("i:st", "h1", 3.0, "unit=c.service started"),
        ("i:st", "h1", 4.0, "unit=evil.service started"),
        ("i:st", "h1", 5.0, "GET /tools/payload.exe?ver=2 ok"),
    ]
    con.executemany(
        "INSERT INTO events (source_id, host, ts, raw, query) VALUES (?, ?, ?, ?, ?)",
        [
            ("i:st", host, ts, raw, 'search index="i" source="/st.log" | head 5')
            for _sid, host, ts, raw in lines
        ],
    )
    con.close()
    found = relate._novelty_rows(tmp_path, "i")
    keys = [str(row.get("content_key") or "") for row in found]
    assert keys and all(keys)
    assert len(set(keys)) == len(keys)
    by_key = {row["content_key"]: row for row in found}
    assert "set_novelty:h1:unit:evil.service" in by_key
    stripped = [key for key in keys if key.startswith("set_novelty:h1:.exe:")]
    assert stripped == ["set_novelty:h1:.exe:/tools/payload.exe"]


def test_class_values_strip_query_and_fragment_tokens() -> None:
    """A URL query and fragment never split a class value; empty and truncated tokens are skipped."""
    raw = "GET /a/one.exe?x=1 /p/two.exe#frag /b/three.dll... /four plain"
    assert relate._class_values(raw) == {(".exe", "/a/one.exe"), (".exe", "/p/two.exe")}
    assert relate._class_values("unit=keep.me unit=bad?value") == {
        ("unit", "keep.me"),
    }


# ----------------------------------------------- fix 4: fair sampling and fair reading


def test_sample_source_keeps_probe_rows_out_of_the_baseline(monkeypatch: Any) -> None:
    """The baseline sample is never skewed: alert probe rows come back as a separate list."""
    baseline = sample.RowSet(rows=[{"_raw": '{"dst_ip": "10.1.1.1", "event_type": "flow"}'}])
    probe_rows = sample.RowSet(
        rows=[
            {"_raw": '{"event_type": "alert", "signature": "s1"}'},
            {"_raw": '{"dst_ip": "10.1.1.1", "event_type": "flow"}'},  # duplicate of the baseline
        ]
    )
    probed: list[bool] = []

    def fake_sample(_executor: Any, _facts: Any, kind: str) -> sample.RowSet:
        assert kind == "source_sample"
        return baseline

    def fake_alerts(_executor: Any, _facts: Any) -> sample.RowSet:
        probed.append(True)
        return probe_rows

    monkeypatch.setattr(run, "read_card_sample", fake_sample)
    monkeypatch.setattr(run, "read_alert_rows", fake_alerts)
    facts = _facts(("/a.log",))
    _facts_out, read, alerts = run._sample_source(SimpleNamespace(), facts)
    assert probed == [True]
    assert len(read.rows) == 1  # the baseline keeps exactly its own rows
    assert [row["_raw"] for row in alerts] == ['{"event_type": "alert", "signature": "s1"}']

    # a sample that already carries enough alerts probes nothing and injects nothing
    baseline_alerts = sample.RowSet(
        rows=[{"_raw": '{"event_type": "alert", "signature": "s"}'} for _ in range(4)]
    )
    monkeypatch.setattr(run, "read_card_sample", lambda *_a, **_k: baseline_alerts)
    monkeypatch.setattr(run, "read_alert_rows", fake_alerts)
    _out, read, alerts = run._sample_source(SimpleNamespace(), facts)
    assert probed == [True]  # no second probe
    assert alerts == [] and len(read.rows) == 4


def test_burst_windows_run_even_when_a_source_is_anchored(monkeypatch: Any, tmp_path: Path) -> None:
    """Anchors on one source no longer blank the burst plan for every other source."""
    calls: dict[str, Any] = {}
    monkeypatch.setattr(
        behaviours,
        "_localise_sources",
        lambda _executor, _scheduled, _per_window, _models: ({"i:st": sample.Localisation()}, {}),
    )
    monkeypatch.setattr(
        behaviours,
        "_burst_windows_by_source",
        lambda _executor, _scheduled, _per_window: calls.setdefault(
            "ran", {"st": [(0.0, 14400.0)]}
        ),
    )
    monkeypatch.setattr(
        behaviours,
        "_execute_priced_sources",
        lambda _con, _executor, _scheduled, _per_window, _spans, _anchors, burst_plan, *rest: (
            calls.update(passed=burst_plan)
        ),
    )
    executor = SimpleNamespace(budget=SimpleNamespace(concurrency=1, request_reserve=0, queries=0))
    localisation = behaviours._process_behaviour_sources(
        con=None,
        executor=executor,  # type: ignore[arg-type]
        scheduled=[("i:st", [_kv_card()], _facts(("/a.log",)), 0.0)],
        per_window=10,
        value_spans={},
        checkpoint_path=tmp_path / "cp.json",
        expected=["i:st"],
        completed=set(),
        results={},
        prior_localisation={},
        measurement_cards=frozenset(),
        cards=(),
    )
    assert calls["ran"] == {"st": [(0.0, 14400.0)]}
    assert localisation["plan"]["trimmed_sources"] == 0


def test_trim_plan_logs_only_actually_dropped_sources(tmp_path: Path) -> None:
    """Sources the plan keeps are never logged as request_plan_trimmed."""
    scheduled = [(f"i:src{n}", [_kv_card()], _facts(("/a.log",)), 0.0) for n in range(2)]
    prices = {f"i:src{n}": (1, 1.0) for n in range(2)}
    executor = SimpleNamespace(
        budget=SimpleNamespace(
            remaining_requests=lambda: 100, remaining=lambda: 1_000.0, concurrency=1
        )
    )
    localisation: dict[str, Any] = {}
    monkey_wave = lambda *_args, **_kw: (1, 0.5, 1, 0.5)  # noqa: E731
    original = behaviours._run_priced_wave
    behaviours._run_priced_wave = monkey_wave  # type: ignore[assignment]
    try:
        behaviours._execute_priced_sources(
            None,  # type: ignore[arg-type]
            executor,  # type: ignore[arg-type]
            scheduled,
            10,
            {},
            {},  # anchors
            {},  # burst plan
            tmp_path / "cp.json",
            ["i:src0", "i:src1"],
            set(),
            {},
            localisation,
            frozenset(),
            prices,
        )
    finally:
        behaviours._run_priced_wave = original  # type: ignore[assignment]
    assert localisation["plan"]["trimmed_sources"] == 0
    assert localisation["trimmed"] == []


def test_high_volume_file_reads_across_more_than_three_windows() -> None:
    """A per-read cap, not the whole per-window cap, decides how many windows a file needs."""
    item = sample.IndexFile(
        path="/data/big.log", events=100_000, hosts=("h1",), first=0.0, last=80_000.0
    )
    facts = _facts(("/data/big.log",))
    reads = sample._file_reads(facts, item, [(0.0, 80_000.0)], per_window=400, per_read=100)
    assert len(reads) == 4  # ceil(400 / 100); the old code capped this at 3
    assert all(cap == 400 for _start, _end, cap, _probe in reads)


def test_plan_files_round_robin_keeps_small_hosts_in_the_read() -> None:
    """The file cap is spent round-robin by host, so one host's giant files cannot starve another's."""
    files = (
        sample.IndexFile(path="/h1/a-1.log", events=9_000, hosts=("h1",), first=1.0, last=2.0),
        sample.IndexFile(path="/h1/a-2.log", events=8_000, hosts=("h1",), first=1.0, last=2.0),
        sample.IndexFile(path="/h2/b-1.log", events=100, hosts=("h2",), first=1.0, last=2.0),
    )
    facts = sample.SourceFacts(
        index="i",
        sourcetype="st",
        events=17_100,
        first=1.0,
        last=2.0,
        hosts=("h1", "h2"),
        host_count=2,
        sources=("/h1/a-1.log",),
        source_count=1,
        files=files,
    )
    planned, skipped = sample._plan_files(
        SimpleNamespace(), facts, [(1.0, 2.0)], 10_000, 10_000, "", 2, "i:st"
    )
    planned_paths = [item.path for item, _host, _reads in planned]
    assert planned_paths == ["/h1/a-1.log", "/h2/b-1.log"]
    assert [skip.reason for skip in skipped] == ["read_files_cap"]
    assert skipped[0].path == "/h1/a-2.log"


def test_smaller_role_bearing_source_outranks_a_giant_in_its_class() -> None:
    """Within one evidence class the smaller source reads first, so trimming cannot starve it."""
    giant = (
        "i:big",
        [_kv_card()],
        sample.SourceFacts(
            index="i",
            sourcetype="big",
            events=10_000_000,
            first=1.0,
            last=2.0,
            hosts=(),
            host_count=0,
            sources=("/big",),
            source_count=1,
        ),
        0.0,
    )
    small = (
        "i:small",
        [_kv_card()],
        sample.SourceFacts(
            index="i",
            sourcetype="small",
            events=500,
            first=1.0,
            last=2.0,
            hosts=(),
            host_count=0,
            sources=("/small",),
            source_count=1,
        ),
        0.0,
    )
    assert behaviours._read_priority(small) < behaviours._read_priority(giant)


def test_behaviour_bursts_localize_evidence_to_the_peak_bucket(tmp_path: Path) -> None:
    """A burst notable's evidence names the peak four-hour bucket, not the multi-day span."""
    card = _kv_card()
    con = duckdb.connect(str(tmp_path / "store.duckdb"))
    behaviours.create_events(con)
    events = []
    for bucket in range(6):
        ts = bucket * generators.SERIES_SPAN_SECONDS + 10.0
        events.append(
            behaviours.ExampleEvent(
                "i:st",
                "h1",
                ts,
                "principal=alice act=run",
                {"principal": "alice", "act": "run"},
                ts - 5.0,
                ts + 5.0,
                "/data/a.log",
            )
        )
        if bucket == 3:
            events.extend(
                behaviours.ExampleEvent(
                    "i:st",
                    "h1",
                    ts + n,
                    "principal=alice act=run",
                    {"principal": "alice", "act": "run"},
                    ts,
                    ts + 10.0,
                    "/data/a.log",
                )
                for n in range(1, 9)
            )
    plan = behaviours.identity_plan(card, events)
    rows = behaviours.keyed_rows(card, _facts(("/data/a.log",)), events, plan)
    con.executemany(behaviours._INSERT, rows)
    found, _existed = behaviours.aggregate_events(con)
    con.close()
    peaks = behaviours.load_behaviour_peaks(
        tmp_path / "store.duckdb", generators.SERIES_SPAN_SECONDS
    )
    notables, _detail = generators._behaviour_bursts(found, peaks)
    assert notables, "the spike bucket must outrank its peers"
    evidence = notables[0].evidence[0]
    peak_start = evidence["earliest"]
    assert peak_start % generators.SERIES_SPAN_SECONDS == 0
    assert evidence["latest"] == peak_start + generators.SERIES_SPAN_SECONDS
    assert evidence["latest"] - evidence["earliest"] == generators.SERIES_SPAN_SECONDS
