"""The investigator's guarantees: what stops harm, what cannot be seen live, where a case goes."""

from __future__ import annotations

import copy
import json
import re

import duckdb
import pytest

from portal.modules.security.core.investigator import jobs
from portal.modules.security.core.investigator.evidence import Window
from portal.modules.security.core.investigator.evidence_duckdb import DuckDBEvidence
from portal.modules.security.core.investigator.grouping import group_hosts
from portal.modules.security.core.investigator.render import check_values
from portal.modules.security.core.investigator.replay import replay
from portal.modules.security.core.investigator.team import investigate


@pytest.fixture
def estate(tmp_path):
    path = tmp_path / "estate.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute(
            'create table events(t timestamp, host varchar, source varchar, raw varchar, "index" varchar)'
        )
        db.execute("""insert into events values
            (epoch_ms(1000), 'before', 'a', 'old', 'one'),
            (epoch_ms(2000), 'node-17', 'b', repeat('x',3000), 'two'),
            (epoch_ms(3000), 'later', 'c', 'future', 'three')""")
        db.execute("create table private_labels(label varchar)")
    return path


def test_only_bounded_estate_is_queryable(estate, tmp_path):
    window = Window(2, 3)
    with DuckDBEvidence(estate, window, tmp_path / "slice.duckdb") as src:
        assert src.query("select host from events order by t", window).rows == (
            ("before",),
            ("node-17",),
        )
        for q in (
            "delete from events",
            "select * from private_labels",
            "select 1; select 2",
            "select * from read_text('/no/file')",
            "bad query",
        ):
            assert src.query(q, window).error
        result = src.query("select raw from events where host='node-17'", window)
        assert not result.truncated and result.rows[0][0] == "x" * 3000
        huge = src.query("select repeat('y', 70000) as big", window)
        assert huge.rows[0][0].startswith("y" * 65536)
        assert "cut: longer than 65536 characters" in huge.rows[0][0]
        many = src.query("select i from range(250) t(i)", window)
        assert many.truncated and len(many.rows) == 200
        assert src.count_without_limit("select host from events order by t limit 1", window) == 2
        assert src.count_without_limit("select host from events order by t", window) is None
        census = src.census(window)
        assert "one" in census and "two" in census and "three" not in census


def call(name, arg, key="query"):
    return {
        "id": "one",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps({key: arg})},
    }


def response(calls, finish="tool_calls", reasoning="next question"):
    return {
        "choices": [
            {
                "finish_reason": finish,
                "message": {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": reasoning,
                    "tool_calls": calls,
                },
            }
        ]
    }


def test_replay_rejects_a_consistent_edit(estate, tmp_path):
    window = Window(2, 3)
    record = jobs.new_record(estate, window, 5)
    steps = iter(
        [
            response([call("sql", "select host from events order by t")]),
            response([call("report", "`node-17` seen [R1].", "text")]),
        ]
    )
    with DuckDBEvidence(estate, window, tmp_path / "slice.duckdb") as source:
        investigate(
            record, source, lambda messages, tools, slot=0: next(steps), lambda: None, lambda: False
        )
    assert replay(record)["replay"] == "re-derived consistently"
    forged = "`node-17` is an active relay [R1]."
    record["report"] = forged
    record["checks"] = check_values(forged, record["results"])
    record["sessions"][0]["turns"][-1]["actions"] = [("report", {"text": forged})]
    message = record["sessions"][0]["turns"][-1]["response"]["choices"][0]["message"]
    message["tool_calls"][0]["function"]["arguments"] = json.dumps({"text": forged})
    with pytest.raises(RuntimeError, match="completion digest"):
        replay(record)
    edited = copy.deepcopy(record)
    edited["window"] = {"start": 1.0, "end": 2.0}
    with pytest.raises(RuntimeError, match="completion digest"):
        replay(edited)


def _team_estate(tmp_path):
    path = tmp_path / "team.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute("create table events(t timestamp, host varchar, source varchar, raw varchar)")
        rows = []
        for index, (host, source, count) in enumerate(
            [("g1a", "alpha", 3), ("g1b", "alpha", 2), ("g2a", "beta", 2), ("g3a", "gamma", 1)]
        ):
            rows += [
                (1000 + index * 10 + i, host, source, f"{host} event {i}") for i in range(count)
            ]
        db.executemany("insert into events values (epoch_ms(?), ?, ?, ?)", rows)
    return path


def _team_script(record, seen=None):
    hosts = ["g1a", "g2a", "g3a"]
    cited = {}

    def model(messages, tools, slot=0):
        if seen is not None:
            seen.append((slot, len(record["results"])))
        replies = [m for m in messages if m["role"] == "tool"]
        if slot < 3:
            if not replies:
                return response(
                    [
                        call(
                            "sql",
                            f"select host, source, raw from events where host='{hosts[slot]}'",
                        )
                    ]
                )
            number = re.search(r"\[R(\d+)\]", replies[0]["content"]).group(1)
            return response(
                [
                    call(
                        "handoff",
                        f"`{hosts[slot]}` did something worth a look [R{number}].",
                        "text",
                    )
                ]
            )
        if "A colleague looked at this estate" in messages[0]["content"]:
            return response([call("handoff", "Nothing further to add.", "text")])
        if not replies:
            opening = messages[1]["content"]
            for host in ("g1a", "g2a"):
                cited[host] = re.search(rf"`{host}` did something worth a look \[R(\d+)\]", opening)
            return response([_more(int(cited["g2a"].group(1)), 1)])
        if len(replies) == 1:
            return response([call("sql", "select count(*) as n from events")])
        first, second = (cited[host].group(1) for host in ("g1a", "g2a"))
        return response(
            [call("report", f"`g2a` was active [R{second}]; `g1a` [R{first}]; total [R4].", "text")]
        )

    return model


def test_a_team_survives_a_crash_and_resumes(tmp_path):
    estate = _team_estate(tmp_path)
    window = Window(1, 5000)
    record = jobs.new_record(estate, window, 3, None, 6, 3, 2)
    script = _team_script(record)

    def crash(messages, tools, slot=0):
        if slot == 1 and [m for m in messages if m["role"] == "tool"]:
            raise KeyboardInterrupt
        return script(messages, tools, slot)

    saves = []
    with DuckDBEvidence(estate, window, tmp_path / "slice.duckdb") as source:
        with pytest.raises(KeyboardInterrupt):
            investigate(
                record, source, crash, lambda: saves.append(json.dumps(record)), lambda: False
            )
        restored = json.loads(saves[-1])
        assert 1 <= len(restored["results"]) <= 3 and not restored.get("report")
        investigate(restored, source, _team_script(restored), lambda: None, lambda: False)
    assert restored["status"] == "complete" and len(restored["results"]) == 4
    assert replay(restored)["replay"] == "re-derived consistently"


def _more(number: int, start: int) -> dict:
    args = json.dumps({"q": number, "from": start})
    return {"id": "jump", "type": "function", "function": {"name": "more", "arguments": args}}


def test_the_smallest_part_merges_into_the_part_with_the_least_to_look_at():
    profile = {
        "h1": {"s1": 5},
        "h2": {"s1": 5},
        "h3": {"s2": 2},
        "h4": {"s3": 1, "s4": 1, "s5": 1},
        "h5": {"s3": 1, "s4": 1, "s5": 1},
        "h6": {"s3": 1, "s4": 1, "s5": 1},
    }
    parts = group_hosts(profile, 2)
    assert [part.hosts for part in parts] == [["h1", "h2"], ["h4", "h5", "h6", "h3"]]
