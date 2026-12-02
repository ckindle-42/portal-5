"""Slice H5 universal properties: carrier preservation, judged escalation, case accounting."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from portal.modules.security.core.hunt.notables import behaviours, judge_notables, run, scoreboard
from portal.modules.security.core.hunt.notables.cards import SourceCard
from portal.modules.security.core.hunt.notables.generators import (
    _add_alert,
    _alert_notable,
)
from portal.modules.security.core.hunt.notables.misfit import generate_misfit

RAW = (
    "conn 10.1.2.3 -> evil.example.com GET /downloads/payload.exe d41d8cd98f00b204e9800998ecf8427e"
)


def _card(roles: dict[str, tuple[str, ...]] | None = None) -> SourceCard:
    return SourceCard(
        index="i",
        sourcetype="st",
        kind="alert" if roles else "activity",
        roles=roles or {},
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


def _misfit(examples: tuple[dict[str, Any], ...]) -> behaviours.MisfitShape:
    return behaviours.MisfitShape("i:st", "shape 001 *", 5, 1, 100.0, 200.0, examples)


def _misfit_notables(examples: tuple[dict[str, Any], ...]) -> list[Any]:
    stats = {"i:st": {"lines_read": 1000, "misfit_lines": 5}}
    notables, _receipt = generate_misfit([_card()], {}, [_misfit(examples)], stats)
    return notables


def test_misfit_carriers_reach_entities_and_what() -> None:
    """Every structural carrier in a misfit line pivots with the notable and names the line."""
    notables = _misfit_notables(({"raw": RAW, "earliest": 1.0, "latest": 2.0},))
    assert len(notables) == 1
    notable = notables[0]
    assert notable.entities[0] == ("shape", "shape 001 *")
    assert ("address", "10.1.2.3") in notable.entities
    assert ("hostname", "evil.example.com") in notable.entities
    assert ("file", "/downloads/payload.exe") in notable.entities
    assert ("hash", "d41d8cd98f00b204e9800998ecf8427e") in notable.entities
    assert "10.1.2.3" in notable.what and "evil.example.com" in notable.what
    assert "mentioning" in notable.what


def test_misfit_without_carriers_keeps_the_plain_statement() -> None:
    """Sentinel-only lines and empty examples keep the shape entity and the fallback what."""
    sentinels = ({"raw": "127.0.0.1 0.0.0.0 ::1 - (none) unknown n/a", "earliest": 1.0},)
    for examples in (sentinels, ()):
        notable = _misfit_notables(examples)[0]
        assert notable.entities == (("shape", "shape 001 *"),)
        assert notable.what == "a line shape that fits none of this source's card structures"


def test_misfit_carriers_are_capped_per_notable() -> None:
    """A carrier-dense line keeps a bounded carrier set, never floods the notable."""
    line = " ".join(f"10.0.0.{n}" for n in range(1, 9))
    notable = _misfit_notables(({"raw": line, "earliest": 1.0},))[0]
    assert len(notable.entities) == 7  # the shape plus the carrier cap
    assert sum(1 for role, _value in notable.entities if role == "address") == 6


def test_alert_notable_preserves_every_card_role() -> None:
    """Peer, target, object and host survive on the alert slot; the primary pair never duplicates."""
    card = _alert_card()
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    fields = {
        "user": "ada",
        "src_ip": "10.1.2.3",
        "dest_ip": "10.1.2.4",
        "file": "/tmp/x.exe",
        "action": "blocked",
    }
    row = {"_raw": "alert line", "_time": "100.0", "host": "probe-host"}
    assert _add_alert(grouped, card, row, fields) is True
    assert next(iter(grouped)) == ("i:st", "blocked", "ada")  # grouping key unchanged
    notable = _alert_notable(next(iter(grouped.values())), "blocked", "ada", {})
    assert notable.entities == (
        ("alert", "blocked"),
        ("entity", "ada"),
        ("from", "10.1.2.3"),
        ("to", "10.1.2.4"),
        ("object", "/tmp/x.exe"),
        ("host", "probe-host"),
    )
    assert notable.what == "alert blocked on ada (from 10.1.2.3)"


def test_alert_group_keeps_distinct_peers_and_skips_sentinels() -> None:
    """Rows sharing a group add their distinct peers; unset and loopback values never join."""
    card = _alert_card()
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    base = {"user": "ada", "src_ip": "10.1.2.3", "file": "/tmp/x.exe", "action": "blocked"}
    first = {"dest_ip": "10.1.2.4"}
    second = {"dest_ip": "10.9.9.9", "src_ip": "0.0.0.0"}
    for extra in (first, second):
        fields = {**base, **extra}
        row = {"_raw": "alert line", "_time": "100.0", "host": "probe-host"}
        assert _add_alert(grouped, card, row, fields) is True
    notable = _alert_notable(next(iter(grouped.values())), "blocked", "ada", {})
    peers = sorted(value for role, value in notable.entities if role == "to")
    assert peers == ["10.1.2.4", "10.9.9.9"]
    assert ("from", "0.0.0.0") not in notable.entities
    assert ("from", "10.1.2.3") in notable.entities


def test_alert_what_stays_plain_without_a_peer() -> None:
    """No peer or object on the group: the statement stays the entity-only form."""
    card = _alert_card()
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    row = {"_raw": "alert line", "_time": "100.0", "host": "probe-host"}
    assert _add_alert(grouped, card, row, {"user": "ada", "action": "blocked"}) is True
    notable = _alert_notable(next(iter(grouped.values())), "blocked", "ada", {})
    assert notable.what == "alert blocked on ada"
    assert notable.entities == (("alert", "blocked"), ("entity", "ada"), ("host", "probe-host"))


def _alert_card() -> SourceCard:
    return _card(
        {
            "actor": ("user",),
            "from": ("src_ip",),
            "to": ("dest_ip",),
            "object": ("file",),
            "action": ("action",),
        }
    )


def _case(index: int, score: float, p_yes: float | None) -> dict[str, Any]:
    return {"case_id": f"c{index}", "score": score, "p_yes": p_yes}


def test_case_order_confident_hub_sinks_below_small_real_case() -> None:
    """Low judge confidence suppresses a high-scoring benign hub below a small real case."""
    cases = [_case(0, 90.0, 0.05), _case(1, 10.0, 0.95)]
    assert judge_notables.case_order(cases) == [1, 0]


def test_case_order_saturated_p_yes_cannot_outrank_corroboration() -> None:
    """p_yes pinned near 1.0 cannot put tiny single-source noise over a corroborated campaign."""
    campaign, noise = _case(0, 60.0, 0.99), _case(1, 8.0, 0.999999)
    assert judge_notables.case_order([noise, campaign]) == [1, 0]
    suspicious, weak = _case(0, 60.0, 0.70), _case(1, 8.0, 0.999)
    assert judge_notables.case_order([weak, suspicious]) == [1, 0]


def test_case_order_unjudged_sinks_but_is_never_dropped() -> None:
    """An unjudged case ranks after every judged one and still appears in the order."""
    cases = [{"case_id": "u", "score": 99.0}, _case(1, 60.0, 0.99)]
    order = judge_notables.case_order(cases)
    assert order == [1, 0]
    assert len(order) == len(cases)


def test_case_order_tail_beyond_head_is_untouched_and_score_guard_holds() -> None:
    """Cases outside the head keep their positions; a missing or bad score degrades to p_yes."""
    tail = [_case(index, 10.0, 0.5) for index in range(6)]
    order = judge_notables.case_order(tail, head=2)
    assert order[2:] == [2, 3, 4, 5]
    missing = [{"case_id": "a", "p_yes": 0.9}, _case(1, 50.0, 0.8)]
    assert judge_notables.case_order(missing) == [1, 0]
    bad = [{"case_id": "a", "p_yes": 0.9, "score": "broken"}, _case(1, 50.0, 0.8)]
    assert judge_notables.case_order(bad) == [1, 0]


def test_scoreboard_counts_unjudged_by_p_yes_not_stale_flags() -> None:
    """A judged case is judged whatever flag it carries; only p_yes None counts as unjudged."""
    cases = [
        {"case_id": "a", "p_yes": 0.9, "unjudged": True},
        {"case_id": "b", "p_yes": 0.5},
        {"case_id": "c", "p_yes": None, "unjudged": True},
        {"case_id": "d"},
    ]
    quality = scoreboard._case_quality(cases, {}, {})
    assert quality["cases"] == 4
    assert quality["unjudged_cases"] == 2


def test_judge_run_cases_writes_flags_aligned_with_p_yes(tmp_path: Path, monkeypatch: Any) -> None:
    """cases.json carries unjudged exactly when the judge left the case without a p_yes."""
    out = tmp_path / "run"
    out.mkdir()
    cases = [
        {"case_id": "a", "score": 2.0, "unjudged": True},
        {"case_id": "b", "score": 1.0, "unjudged": True},
    ]
    (out / "cases.json").write_text(json.dumps({"receipt": {"cases": 2}, "cases": cases}))

    def fake_judge_cases(rows: list[dict[str, Any]], **_kwargs: Any) -> tuple[list[dict], dict]:
        judged = [dict(row) for row in rows]
        judged[0]["p_yes"] = 0.99
        judged[1]["p_yes"] = None
        return judged, {"cases": 2, "judged": 1, "unjudged": 1, "unjudged_reasons": {}}

    monkeypatch.setattr(run, "judge_cases", fake_judge_cases)
    run._judge_run_cases(
        out,
        client=None,
        model="fake-seat",
        deadline_seconds=600.0,
        request_budget=1,
        explain=False,
    )
    doc = json.loads((out / "cases.json").read_text())
    by_id = {case["case_id"]: case for case in doc["cases"]}
    assert by_id["a"]["unjudged"] is False
    assert by_id["b"]["unjudged"] is True
