"""Slice H7 universal properties: structured entities, relate evidence, alert anchors, cadence."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import duckdb

from portal.modules.security.core.hunt.notables import (
    behaviours,
    generators,
    judge_notables,
    misfit,
    relate,
    sample,
    spine,
)
from portal.modules.security.core.hunt.notables.cards import SourceCard


def _card(fmt: str, coverage: float) -> SourceCard:
    return SourceCard(
        index="i",
        sourcetype="st",
        kind="activity",
        roles={"object": ("resource",)},
        understood=True,
        reason=None,
        fmt=fmt,
        coverage=coverage,
        fields=(),
        sample={},
        facts={},
        model={},
        cache_key="k",
    )


def _events(names: tuple[str, ...]) -> list[spine.SpineEvent]:
    return [
        spine.SpineEvent(f"e{index}", "i:st", "", "h1", 1.0, "line", {"resource": name})
        for index, name in enumerate(names)
    ]


class _Executor:
    def __init__(self) -> None:
        self.query = ""

    def read(
        self, query: str, start: float, end: float, kind: str = "", row_cap: int = 0
    ) -> object:
        self.query = query
        return SimpleNamespace(rows=[], reason="")


def test_dotted_leaf_and_user_name_parent_keep_their_kind() -> None:
    assert spine._field_kind("payload.user_name") == spine.USER
    assert spine._field_kind("user.name") == spine.USER
    assert spine._field_kind("file.name") == spine.FILE
    assert spine._field_kind("user_name") == spine.USER


def test_user_field_keeps_the_local_part_of_an_email() -> None:
    kept = spine.classify("user_name", "alice@corp.com")
    assert kept is not None and kept.kind == spine.USER and kept.value == "alice@corp.com"
    domain = spine.classify("note", "alice@corp.com")
    assert domain is not None and domain.value == "corp.com"
    pairs = dict(spine._scan_tokens("user_name=alice@corp.com extra"))
    assert pairs["user_name"] == "alice@corp.com"


def test_arn_and_extensionless_api_path_are_recognized() -> None:
    arn = "arn:partition:service:region:account:resource/name"
    hit = spine.classify("", arn)
    assert hit is not None and hit.kind == spine.USER and hit.value == arn
    path = spine.classify("", "/api/v1/eval")
    assert path is not None and path.kind == spine.FILE and path.value == "/api/v1/eval"
    assert spine.classify("", "/actuator/env") is not None
    assert spine._shape_kind("/v1") is None
    assert spine._shape_kind("/2024/01/02") is None
    assert spine._shape_kind("2024-01-02") is None
    assert spine._user_shaped(arn) is True
    assert spine._file_shape("/api/v1/eval") is True


def test_structured_object_field_is_kept_and_template_slot_is_not() -> None:
    roles = {("i:st", "resource"): "object"}
    structured = {("i:st", "resource"): "json"}
    names = ("alpha", "alpha", "beta", "beta")
    assert spine._may_hold_a_user(("i:st", "resource"), roles, structured) is True
    assert spine._may_hold_a_user(("i:st", "resource"), roles) is False
    assert spine._may_hold_a_user(("i:st", "slot"), {("i:st", "slot"): "object"}) is False
    assert spine.field_kinds(_events(names), roles, structured) == {
        ("i:st", "resource"): spine.USER
    }
    assert spine.field_kinds(_events(names), roles, {("i:st", "resource"): "template"}) == {}
    for fmt in ("kv", "delimited"):
        assert spine.field_kinds(_events(names), roles, {("i:st", "resource"): fmt})


def test_whole_censored_survives_a_full_range_selection() -> None:
    receipt = {"read_mode": "whole_censored", "selection": "full source range of the source"}
    assert spine.read_mode(receipt) == "whole_censored"
    assert spine.read_mode({"selection": "full source range of the source"}) == "whole"


def test_sparse_object_and_device_are_admitted_until_they_are_ubiquitous() -> None:
    assert relate._unit_admitted("object:path=/x", 0.03) is True
    assert relate._unit_admitted("device:host-a", 0.05) is True
    assert relate._unit_admitted("object:v1=slot", 0.01) is False
    assert relate._unit_admitted("object:none", 0.01) is False
    assert relate._unit_admitted("device:always", 0.5) is False
    assert relate._unit_admitted("process:svc", 0.5) is False
    assert relate._unit_admitted("process:tool", 0.02) is True
    assert relate._unit_admitted("user:anna", 0.9) is True


def test_related_rows_carry_a_non_empty_content_key() -> None:
    def candidate(host: str, moment: float) -> dict[str, object]:
        return {
            "row": {
                "_raw": f"hello {host}",
                "host": host,
                "source": "/a.log",
                "_time": moment,
                "sourcetype": "st",
            },
            "time": moment,
            "supports": {
                "s": {
                    "seed_id": "s",
                    "seed_rank": 0,
                    "original_rank": 1,
                    "entities": {host: host},
                    "weight": 0.2,
                    "query": "search index=idx",
                }
            },
        }

    found = relate._related_rows(
        "idx",
        {
            ("h1", "/a.log", 1.0, "one"): candidate("h1", 1.0),
            ("h2", "/a.log", 2.0, "two"): candidate("h2", 2.0),
        },
    )
    keys = [str(row["content_key"]) for row in found]
    assert len(found) == 2
    assert all(key.startswith("relate:idx:st:") and key != "relate:idx:st:" for key in keys)
    assert len(set(keys)) == 2


def test_event_rows_keep_a_long_line_past_the_preview_budget(tmp_path: Path) -> None:
    raw = "{" + ("k" * 500) + "}"
    longer = "{" + ("k" * 2500) + "}"
    con = duckdb.connect(str(tmp_path / relate.STORE_FILE))
    behaviours.create_events(con)
    con.executemany(
        "INSERT INTO events (source_id, host, ts, raw, query, earliest, latest, source)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("i:st", "h1", 5.0, raw, "search index=i", 0.0, 10.0, "/a.log"),
            ("i:st", "h1", 6.0, longer, "search index=i", 0.0, 10.0, "/a.log"),
        ],
    )
    con.close()
    stored = {row["line"] for row in relate._event_rows(tmp_path, {}).values()}
    assert raw in stored
    assert longer[: behaviours.EXAMPLE_CHARS] in stored
    assert all(len(line) > relate.EVIDENCE_CHARS for line in stored)


def test_alert_events_let_an_anchored_case_verify(tmp_path: Path) -> None:
    source_id, host, ts = "idx:st", "h1", 10.0
    raw = "principal alice ran tool"
    identifier = spine.event_id(source_id, host, ts, raw)
    con = duckdb.connect(str(tmp_path / spine.SPINE_FILE))
    con.execute("CREATE TABLE episodes (episode_id VARCHAR, event_ids VARCHAR)")
    con.execute("INSERT INTO episodes VALUES (?, ?)", ["ep1", json.dumps([identifier])])
    con.close()
    bare = judge_notables.load_case_facts(tmp_path)
    missing = judge_notables.verify_case(
        {"members": [{"type": "episode", "id": "ep1", "value": "alice"}]}, bare, {}
    )
    assert missing["verified"] is False and missing["verify_reason"] == "no_resolved_event"
    (tmp_path / spine.DETECTION_EVENTS_FILE).write_text(
        json.dumps(
            {"source_id": source_id, "host": host, "ts": ts, "raw": raw, "fields": {}},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    facts = judge_notables.load_case_facts(tmp_path)
    assert facts.raws[identifier][0] == raw.casefold()
    checked = judge_notables.verify_case(
        {"case_id": "c1", "members": [{"type": "episode", "id": "ep1", "value": "alice"}]},
        facts,
        {},
    )
    assert checked["verified"] is True and checked["verification"] == "verified"
    signal = judge_notables.verify_case(
        {
            "members": [
                {
                    "type": "signal",
                    "value": "alice",
                    "notable_id": "n1",
                    "source_id": source_id,
                }
            ]
        },
        facts,
        {"n1": {"what": "saw alice", "evidence": [{"line": raw}]}},
    )
    assert signal["verified"] is True


def test_adaptive_span_follows_the_capture_duration() -> None:
    assert sample.adaptive_span_seconds(0, 7199) == 300
    assert sample.adaptive_span_seconds(0, 7200) == 900
    assert sample.adaptive_span_seconds(0, 21599) == 900
    assert sample.adaptive_span_seconds(0, 21600) == 3600
    assert sample.adaptive_span_seconds(0, 86399) == 3600
    assert sample.adaptive_span_seconds(0, 86400) == 14400
    assert sample.splunk_span(300) == "5m"
    assert sample.splunk_span(900) == "15m"
    assert sample.splunk_span(3600) == "1h"
    assert sample.splunk_span(14400) == "4h"


def test_short_capture_series_uses_a_five_minute_bucket() -> None:
    executor = _Executor()
    generators.hourly_series(executor, "i", 0.0, 1000.0)
    assert "span=5m" in executor.query
    generators.hourly_series(executor, "i", 0.0, 100_000.0)
    assert "span=4h" in executor.query
    short, _, _ = generators._source_deviations(
        {"st": [(0.0, 1), (300.0, 1), (600.0, 40)]}, "i", 0.0, span_seconds=300
    )
    assert short and short[0].evidence[0]["latest"] - short[0].evidence[0]["earliest"] == 300
    assert "span=5m" in short[0].evidence[0]["query"]
    long, _, _ = generators._source_deviations(
        {"st": [(0.0, 1), (14400.0, 1), (28800.0, 40)]}, "i", 0.0
    )
    assert "four hours" in long[0].what
    assert "span=4h" in long[0].evidence[0]["query"]
    assert long[0].evidence[0]["latest"] - long[0].evidence[0]["earliest"] == 14400


def test_burst_windows_follow_the_capture_span() -> None:
    def facts(last: float) -> sample.SourceFacts:
        return sample.SourceFacts(
            index="i",
            sourcetype="st",
            events=0,
            first=10.0,
            last=last,
            hosts=(),
            host_count=0,
            sources=("/a.log",),
            source_count=1,
        )

    executor = _Executor()
    behaviours._burst_windows_by_source(executor, [("i:st", [], facts(70.0), 0.0)], 1)
    assert "span=5m" in executor.query
    behaviours._burst_windows_by_source(executor, [("i:st", [], facts(10.0 + 100_000.0), 0.0)], 1)
    assert "span=4h" in executor.query


def test_misfit_admits_a_rare_shape_at_partial_coverage() -> None:
    shape = behaviours.MisfitShape(
        "i:st",
        "shape-a",
        1,
        1,
        1.0,
        2.0,
        ({"raw": "trace line", "earliest": 1.0, "latest": 2.0},),
    )
    stats = {"i:st": {"lines_read": 1000, "misfit_lines": 5}}
    notables, receipt = misfit.generate_misfit([_card("json", 0.65)], {}, [shape], stats)
    assert len(notables) == 1
    assert notables[0].measure_value <= misfit.MISFIT_MAX_SHARE
    assert "0.65" in notables[0].why
    assert receipt["min_coverage"] == 0.5
    assert receipt["max_share"] == 0.01
    dropped, skipped = misfit.generate_misfit([_card("json", 0.49)], {}, [shape], stats)
    assert dropped == [] and skipped["skipped"]["low_coverage"] == 1
