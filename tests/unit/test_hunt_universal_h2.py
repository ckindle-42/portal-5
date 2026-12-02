"""Slice H2 universal properties: probe gating, marginal joins, pattern caps, safe quoting, detections."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from portal.modules.security.core.hunt.executor import HuntExecutor
from portal.modules.security.core.hunt.jobs import HuntBudget
from portal.modules.security.core.hunt.notables.behaviours import Behaviour, _declared_accel_models
from portal.modules.security.core.hunt.notables.generators import (
    DEVIATION_PATTERN_BUDGET,
    _alert_query,
    _behaviour_deviations,
    _exact_count,
    _index_terms,
    _make,
)
from portal.modules.security.core.hunt.notables.inventory import (
    _datamodel_values,
    _Prober,
    apply_inventory,
)
from portal.modules.security.core.hunt.notables.sample import (
    ACCEL_MODELS,
    SourceFacts,
    accel_summaries,
)
from portal.modules.security.core.hunt.notables.spine import (
    DETECTION_EVENTS_FILE,
    read_detection_events,
    spine_from_store,
    write_detection_events,
)


def _budget() -> HuntBudget:
    return HuntBudget(
        {"query_seconds": 30, "job_seconds": 600, "requests": 500, "cells": 1000, "events": 50000}
    )


class _RecordingSource:
    """A Splunk-shaped source that answers every bounded post and records the queries."""

    def __init__(self, answers: list[dict[str, str]] | None = None) -> None:
        self.queries: list[str] = []
        self._answers = answers or [{"count": "10"}]

    def iter_post_bounded(
        self,
        query: str,
        start: float,
        end: float,
        *,
        timeout_seconds: float,
        max_results: int,
        cancel: object,
    ) -> list[dict[str, str]]:
        del start, end, timeout_seconds, max_results, cancel
        self.queries.append(query)
        return self._answers


def test_an_empty_accelerated_declaration_probes_no_model() -> None:
    """Zero summariesonly queries when the estate declares no accelerated model."""
    source = _RecordingSource()
    executor = HuntExecutor(source, _budget())

    found, notes = accel_summaries(executor, "i", models=())

    assert found == []
    assert notes == []
    assert source.queries == []


def test_a_named_accelerated_declaration_probes_only_those_models() -> None:
    source = _RecordingSource([{"count": "5", "first": "1.0", "last": "2.0"}])
    executor = HuntExecutor(source, _budget())

    found, _notes = accel_summaries(executor, "i", models=("Web", "Endpoint"))

    assert [item.model for item in found] == ["Web", "Endpoint"]
    assert len(source.queries) == 2
    assert all("summariesonly=true" in query for query in source.queries)
    assert any("from datamodel=Web" in query for query in source.queries)


def test_accel_summaries_without_a_declaration_keeps_the_legacy_probe() -> None:
    source = _RecordingSource([])
    executor = HuntExecutor(source, _budget())

    accel_summaries(executor, "i")

    assert len(source.queries) == len(ACCEL_MODELS)


def test_datamodel_values_never_run_without_accelerated_models() -> None:
    """inventory's accelerated attempt is gated on bool(accelerated): no summariesonly queries."""
    from portal.modules.security.core.hunt.notables.cards import SourceCard

    class _NoAccelEstate(_RecordingSource):
        def iter_post_bounded(
            self,
            query: str,
            start: float,
            end: float,
            *,
            timeout_seconds: float,
            max_results: int,
            cancel: object,
        ) -> list[dict[str, str]]:
            del start, end, timeout_seconds, max_results, cancel
            self.queries.append(query)
            if query.startswith("| rest "):
                return []
            return [{"count": "500"}]

    source = _NoAccelEstate()
    executor = HuntExecutor(source, _budget())
    prober = _Prober(executor, "i", 0.0, 100.0)
    card = SourceCard(
        index="i",
        sourcetype="st",
        kind="activity",
        roles={},
        understood=True,
        reason=None,
        fmt="kv",
        coverage=1.0,
        fields=(),
        sample={},
        facts={"events": 500},
        model={},
        cache_key="k",
    )
    assert prober.accelerated() == ()
    before = len(source.queries)

    model, _name, rows, _problem, _seconds = _datamodel_values(prober, "i", card, ("f",))

    assert model is None and rows == []
    assert len(source.queries) == before
    assert not any("summariesonly" in query for query in source.queries)


def test_declared_accel_models_read_the_inventory_receipt() -> None:
    assert _declared_accel_models(None) is None
    assert _declared_accel_models({}) is None  # no declaration: the legacy probe stands
    assert _declared_accel_models({"accelerated": []}) == ()
    assert _declared_accel_models({"accelerated": [{"model": "Web"}, "junk", 3]}) == ("Web",)


def _list_document() -> dict[str, Any]:
    return {
        "index": "i",
        "fields": [
            {
                "source_id": "i:st",
                "card_id": "c1",
                "sourcetype": "st",
                "part": None,
                "field": "user",
                "role": "actor",
                "status": "complete",
                "values": [
                    {
                        "value": "alice",
                        "events": 5,
                        "first_seen": 100.0,
                        "last_seen": 200.0,
                        "hosts": 1,
                    },
                    {
                        "value": "bob",
                        "events": 3,
                        "first_seen": 300.0,
                        "last_seen": 350.0,
                        "hosts": 1,
                    },
                ],
            },
            {
                "source_id": "i:st",
                "card_id": "c1",
                "sourcetype": "st",
                "part": None,
                "field": "key",
                "role": "object",
                "status": "capped",
                "values": [
                    {"value": "k-9", "events": 1, "first_seen": 5.0, "last_seen": 6.0, "hosts": 1}
                ],
            },
        ],
        "joints": [
            {
                "source_id": "i:st",
                "card_id": "c1",
                "sourcetype": "st",
                "part": None,
                "fields": [{"role": "actor", "field": "user"}],
                "status": "complete",
                "rows": [
                    {
                        "values": {"user": "alice"},
                        "events": 4,
                        "first_seen": 50.0,
                        "last_seen": 90.0,
                        "hosts": 1,
                    }
                ],
            }
        ],
    }


def _behaviour(**overrides: Any) -> Behaviour:
    fields: dict[str, Any] = {
        "source_id": "i:st",
        "actor_field": "",
        "actor": "",
        "action_field": "",
        "action": "",
        "object_field": "",
        "object": "",
        "actor_mode": "",
        "action_mode": "",
        "object_mode": "",
        "events": 1,
        "first_seen": 1.0,
        "last_seen": 1.0,
        "hosts": 1,
        "actors": 1,
        "example_time": 1.0,
        "example_query": "search index",
        "example_raw": "raw",
        "example_earliest": 0.0,
        "example_latest": 1.0,
    }
    fields.update(overrides)
    return Behaviour(**fields)


def test_marginal_first_seen_never_poses_as_a_conjunction() -> None:
    """No exact joint for (user=alice AND action=create): the alice list alone resolves, labelled marginal."""
    behaviours = [
        _behaviour(
            actor_field="user",
            actor="alice",
            action_field="action",
            action="create",
            actor_mode="literal",
            action_mode="literal",
        ),
        _behaviour(actor_field="user", actor="alice", actor_mode="literal"),
        _behaviour(object_field="key", object="k-9", object_mode="literal"),
    ]

    _corrected, receipt = apply_inventory(behaviours, _list_document(), {}, [])

    assert receipt["first_seen_replaced"] == 2
    assert receipt["first_seen_exact_joint"] == 1
    assert receipt["first_seen_marginal"] == 1
    # the conjunction-free resolution uses the alice list, not the joint's narrower span
    assert _corrected[0].first_seen == 100.0
    # the one-field exact joint still wins for its own behaviour
    assert _corrected[1].first_seen == 50.0


def test_capped_lists_never_resolve_a_marginal() -> None:
    behaviours = [_behaviour(object_field="key", object="k-9", object_mode="literal")]

    _corrected, receipt = apply_inventory(behaviours, _list_document(), {}, [])

    assert receipt["first_seen_marginal"] == 0
    assert _corrected[0].first_seen == 1.0


def test_dynamic_id_patterns_cannot_monopolize_deviation() -> None:
    """One action over 60 counter-suffixed IDs keeps the pattern budget, not 60 slots."""
    behaviours = [
        _behaviour(
            actor_field="user",
            actor="svc",
            action_field="action",
            action="write",
            object_field="key",
            object=f"key-{n:03d}",
            actor_mode="literal",
            action_mode="literal",
            object_mode="literal",
            first_seen=1000.0 + n,
        )
        for n in range(60)
    ]
    behaviours.extend(
        _behaviour(
            actor_field="user",
            actor="svc",
            action_field="action",
            action=action,
            object_field="target",
            object="data",
            actor_mode="literal",
            action_mode="literal",
            object_mode="literal",
            first_seen=10.0 + offset,
        )
        for offset, action in enumerate(("read", "delete", "list"))
    )

    found, detail = _behaviour_deviations(behaviours, 0.0)

    write_notables = [notable for notable in found if ("action", "write") in notable.entities]
    assert len(write_notables) == DEVIATION_PATTERN_BUDGET
    kept_actions = {
        value for notable in found for role, value in notable.entities if role == "action"
    }
    assert {"read", "delete", "list"} <= kept_actions
    assert detail["patterns"] == 4
    assert detail["pattern_capped"] == 60 - DEVIATION_PATTERN_BUDGET
    assert detail["kept"] == DEVIATION_PATTERN_BUDGET + 3


def test_exact_counts_quote_terms_the_index_can_answer() -> None:
    notable = _make(
        generator="peer_rare",
        basis="behaviour_share",
        what="actor alice did create to evil.dll/x",
        entities=(
            ("actor", "alice"),
            ("action", "create"),
            ("object", "evil.dll/x"),
        ),
        source_id="i:st",
        first_seen=1.0,
        last_seen=2.0,
        counts={"events": 4},
        measure_name="share",
        measure_value=0.1,
        why="rare",
        evidence=(),
    )

    terms = _index_terms(notable)
    assert terms == ["alice", "evil.dll/x"]

    source = _RecordingSource([{"count": "10"}])
    executor = HuntExecutor(source, _budget())
    count, reason = _exact_count(executor, "i", 0.0, 100.0, notable)

    assert (count, reason) == (10, None)
    assert source.queries == ['| tstats count where index="i" TERM("alice") TERM("evil.dll/x")']


def test_spaced_values_fall_back_to_quoted_phrases_not_dropped_terms() -> None:
    notable = _make(
        generator="peer_rare",
        basis="behaviour_share",
        what="actor bob did run to two words",
        entities=(("actor", "bob"), ("object", "two words")),
        source_id="i:st",
        first_seen=1.0,
        last_seen=2.0,
        counts={},
        measure_name="share",
        measure_value=0.1,
        why="rare",
        evidence=(),
    )

    assert _index_terms(notable) == ["bob", "two words"]

    source = _RecordingSource([{"count": "3"}])
    count, reason = _exact_count(HuntExecutor(source, _budget()), "i", 0.0, 100.0, notable)

    assert (count, reason) == (3, None)
    assert source.queries == ['| tstats count where index="i" TERM("bob") "two words"']


def test_alert_queries_carry_the_extracted_entity_term() -> None:
    facts = SourceFacts("i", "st", 0, 0.0, 0.0, (), 0, (), 0)

    query = _alert_query(facts, "", "10.1.2.3")

    assert 'TERM("10.1.2.3")' in query

    spaced = _alert_query(facts, "create file", "host-7.example.org")

    assert '"create file"' in spaced
    assert 'TERM("host-7.example.org")' in spaced


def test_detection_events_join_the_spine_episodes(tmp_path: Path) -> None:
    out = tmp_path / "run"
    out.mkdir()
    (out / "sources.json").write_text(
        json.dumps(
            {
                "index": "i",
                "cards": [
                    {
                        "index": "i",
                        "sourcetype": "act_st",
                        "kind": "activity",
                        "roles": {"actor": ("user",)},
                        "understood": True,
                        "fmt": "kv",
                        "cache_key": "k1",
                    },
                    {
                        "index": "i",
                        "sourcetype": "alert_st",
                        "kind": "alert",
                        "roles": {"actor": ("src",)},
                        "understood": True,
                        "fmt": "kv",
                        "cache_key": "k2",
                    },
                ],
            }
        ),
        "utf-8",
    )
    store = out / "behaviours.duckdb"
    con = duckdb.connect(str(store))
    con.execute("CREATE TABLE events (source_id VARCHAR, host VARCHAR, ts DOUBLE, raw VARCHAR)")
    con.execute(
        "INSERT INTO events VALUES ('i:act_st', 'h1', 1000.0, 'user=alice action=run path=/x.bin')"
    )
    con.close()
    detections = [
        {
            "source_id": "i:alert_st",
            "part": "",
            "host": "h1",
            "ts": 1100.0,
            "raw": "src=10.1.2.3 signature='thing happened'",
            "fields": {"src": "10.1.2.3", "signature": "thing happened"},
        },
        {
            "source_id": "i:alert_st",
            "part": "",
            "host": "h1",
            "ts": 1200.0,
            "raw": "src=10.1.2.3 signature='thing happened'",
            "fields": {"src": "10.1.2.3"},
        },
        # the store already holds this activity event: a duplicate, not a second row
        {
            "source_id": "i:act_st",
            "part": "",
            "host": "h1",
            "ts": 1000.0,
            "raw": "user=alice action=run path=/x.bin",
            "fields": {"user": "alice"},
        },
    ]
    assert write_detection_events(out / DETECTION_EVENTS_FILE, detections) == 3
    assert len(read_detection_events(out)) == 3

    receipt = spine_from_store(out)

    assert receipt["detections"] == {
        "file": DETECTION_EVENTS_FILE,
        "events": 2,
        "duplicates": 1,
        "sources": 1,
    }
    episode_con = duckdb.connect(str(out / "entities.duckdb"), read_only=True)
    try:
        episodes = episode_con.execute(
            "SELECT entity_kind, value, source_id FROM episodes WHERE source_id = 'i:alert_st'"
        ).fetchall()
        stored = episode_con.execute(
            "SELECT entity_kind, value, source_id FROM entities WHERE source_id = 'i:alert_st'"
        ).fetchall()
    finally:
        episode_con.close()
    assert ("address", "10.1.2.3", "i:alert_st") in stored
    assert any(kind == "address" and value == "10.1.2.3" for kind, value, _source in episodes)
    # a run with no detection file rebuilds the same spine without the detections block
    (out / DETECTION_EVENTS_FILE).unlink()
    plain = spine_from_store(out)
    assert "detections" not in plain
