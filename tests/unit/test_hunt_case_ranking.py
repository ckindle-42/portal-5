"""Slice H3: case score, neighbour bounds, independent evidence, alert quality, seeds."""

from __future__ import annotations

from typing import Any

from portal.modules.security.core.hunt.notables import relate

LINE_A = "alpha observation evidence line"
LINE_B = "bravo observation evidence line"
LINE_C = "charlie observation evidence line"
SAME = "duplicate observation evidence line"


def _unit(**overrides: Any) -> relate.CaseUnit:
    base: dict[str, Any] = {
        "unit_id": "unit",
        "kind": "signal",
        "key": "user:ada",
        "value": "ada",
        "source_id": "src-a",
        "host": "host-a",
        "start": 1_000.0,
        "end": 1_600.0,
    }
    base.update(overrides)
    return relate.CaseUnit(**base)


def _line(
    text: str, *, query: str = "", earliest: float = 1_000.0, latest: float = 1_600.0
) -> dict:
    return {"line": text, "query": query, "earliest": earliest, "latest": latest}


def _case(
    members: list[relate.CaseUnit],
    events: dict[str, dict[str, Any]] | None = None,
    pairs: frozenset[tuple[str, str]] = frozenset(),
    prevalence: dict[str, relate.EntityPrevalence] | None = None,
) -> dict[str, Any] | None:
    return relate._case_from_members(
        members,
        events or {},
        set(),
        pairs,
        prevalence or {},
        {},
    )


def _expected_score(case: dict[str, Any]) -> float:
    terms = case["score_terms"]
    names = (
        "independent_sources",
        "independent_signals",
        "anchor_strength",
        "distinctiveness",
        "coherence",
    )
    total = sum(
        weight * float(terms[name]) for weight, name in zip(relate.CASE_WEIGHTS, names, strict=True)
    )
    return round(total - float(terms["hub_penalty"]), 8)


def _prevalence(hosts: int, sources: int, raw: float, ambient: bool) -> relate.EntityPrevalence:
    return relate.EntityPrevalence(hosts, sources, raw, ambient)


def test_multi_source_campaign_outranks_singleton_and_set_novelty() -> None:
    """Inverse host*source distinctiveness must not put a singleton or an unindexed set ahead."""
    campaign_prev = {
        "user:campaign": _prevalence(4, 3, 0.05, False),
        "user:other": _prevalence(4, 3, 0.05, False),
    }
    campaign = _case(
        [
            _unit(
                unit_id="sig-a",
                key="user:campaign",
                value="campaign",
                source_id="src-a",
                notable_id="n-a",
                generator="deviation",
                rank=40,
                event_ids=("event-a",),
                lines=(_line(LINE_A),),
            ),
            _unit(
                unit_id="sig-b",
                key="user:other",
                value="other",
                source_id="src-b",
                notable_id="n-b",
                generator="peer_rare",
                rank=41,
                event_ids=("event-b",),
                lines=(_line(LINE_B),),
            ),
            _unit(
                unit_id="ep-a",
                kind="episode",
                key="user:campaign",
                value="campaign",
                source_id="src-a",
                host="host-a",
            ),
            _unit(
                unit_id="ep-b",
                kind="episode",
                key="user:other",
                value="other",
                source_id="src-b",
                host="host-a",
                start=1_200.0,
                end=1_600.0,
            ),
            _unit(
                unit_id="flow-1",
                kind="flow",
                key="flow:handoff",
                value="handoff",
                source_id="",
                host="",
                measure=2.0,
                endpoints=("src-a", "src-b"),
            ),
        ],
        events={"event-a": {}, "event-b": {}},
        pairs=frozenset({("ep-a", "ep-b")}),
        prevalence=campaign_prev,
    )
    singleton = _case(
        [
            _unit(
                unit_id="s-1",
                key="user:solo",
                value="solo",
                source_id="src-solo",
                notable_id="solo-1",
                generator="deviation",
                rank=0,
                event_ids=("event-s1",),
                lines=(_line(LINE_A),),
            ),
            _unit(
                unit_id="s-2",
                key="user:solo",
                value="solo",
                source_id="src-solo",
                notable_id="solo-2",
                generator="peer_rare",
                rank=1,
                event_ids=("event-s2",),
                lines=(_line(LINE_B),),
            ),
        ],
        events={"event-s1": {}, "event-s2": {}},
        prevalence={"user:solo": _prevalence(1, 1, 1.0, False)},
    )
    novelty = _case(
        [
            _unit(
                unit_id="nov-1",
                key="value:unindexed",
                value="unindexed",
                source_id="src-nov",
                host="host-n",
                notable_id="set-novelty-1",
                generator="set_novelty",
                rank=0,
                lines=(_line("novelty evidence line"),),
            )
        ]
    )
    wide = _case(
        [
            _unit(
                unit_id=f"wide-{index}",
                key=f"user:wide-{index}",
                value=f"wide-{index}",
                source_id=f"src-w{index}",
                notable_id=f"wide-n-{index}",
                generator="deviation",
                rank=80 + index,
                lines=(_line(f"wide evidence line {index}"),),
            )
            for index in range(3)
        ],
        prevalence={f"user:wide-{index}": _prevalence(2, 2, 0.25, False) for index in range(3)},
    )
    built = [campaign, wide, singleton, novelty]
    assert all(item is not None for item in built)
    cases = [item for item in built if item is not None]
    for case in cases:
        assert case["score"] == _expected_score(case)
        assert case["distinctiveness"] == case["score_terms"]["distinctiveness"]
    relate._rank_cases(cases)
    scores = [float(case["score"]) for case in cases]
    assert scores == sorted(scores, reverse=True)
    for earlier, later in zip(cases, cases[1:], strict=False):
        assert earlier["score"] > later["score"]
    assert cases[0]["anchor_quality"] == 3
    assert cases[0]["neighbour_transitions"] == 1
    assert cases[0]["score_terms"]["distinctiveness"] == 1.0
    assert cases[0]["score_terms"]["hub_penalty"] == 0.0
    assert any(case["set_novelty"] for case in cases)
    novelty_case = next(case for case in cases if case["set_novelty"])
    assert novelty_case["entity_prevalence"]["anchor_hosts"] == 0
    assert novelty_case["entity_prevalence"]["anchor_sources"] == 0
    assert novelty_case["score_terms"]["distinctiveness"] == 0.0
    assert cases.index(novelty_case) > cases.index(cases[0])
    assert cases.index(singleton) > 0
    # A wide unverified case is diagnostic and still follows score, ahead of the singleton.
    wide_case = next(case for case in cases if case["diagnostic"] and not case["set_novelty"])
    assert cases.index(wide_case) < cases.index(singleton)


def test_duplicate_observation_is_one_piece() -> None:
    """Two notable ids on one observation are not two independent pieces."""
    shared = _line(SAME)
    first = _unit(
        unit_id="dup-a",
        notable_id="dup-a",
        generator="deviation",
        lines=(shared,),
    )
    second = _unit(
        unit_id="dup-b",
        notable_id="dup-b",
        generator="peer_rare",
        rank=1,
        lines=(shared,),
    )
    assert _case([first, second]) is None

    left = _unit(
        unit_id="nov-a",
        notable_id="nov-a",
        generator="set_novelty",
        lines=(shared,),
    )
    right = _unit(
        unit_id="nov-b",
        notable_id="nov-b",
        generator="set_novelty",
        rank=1,
        lines=(shared,),
    )
    folded = _case([left, right])
    assert folded is not None
    assert folded["pieces"] == 2
    assert len({member["notable_id"] for member in folded["members"]}) == 2

    distinct = _case(
        [
            _unit(unit_id="p-1", notable_id="p-1", generator="deviation", lines=(_line(LINE_A),)),
            _unit(
                unit_id="p-2",
                notable_id="p-2",
                generator="peer_rare",
                rank=1,
                lines=(_line(LINE_B),),
            ),
        ]
    )
    assert distinct is not None
    assert distinct["pieces"] == 3


def test_direct_neighbours_attach_without_chaining() -> None:
    """A signal star gains one complementary neighbour and does not walk that neighbour onward."""
    signal = _unit(
        unit_id="sig",
        key="user:ada",
        value="ada",
        source_id="src-exec",
        host="host-a",
        notable_id="n-sig",
        generator="deviation",
        lines=(_line(LINE_A),),
    )
    origin = _unit(
        unit_id="ep-a",
        kind="episode",
        key="user:ada",
        value="ada",
        source_id="src-exec",
        host="host-a",
    )
    neighbour = _unit(
        unit_id="ep-b",
        kind="episode",
        key="addr:peer",
        value="peer",
        source_id="src-net",
        host="host-a",
        start=1_700.0,
        end=1_900.0,
    )
    chained = _unit(
        unit_id="ep-c",
        kind="episode",
        key="file:later",
        value="later",
        source_id="src-file",
        host="host-a",
        start=2_000.0,
        end=2_200.0,
    )
    same_role = _unit(
        unit_id="ep-d",
        kind="episode",
        key="user:other",
        value="other",
        source_id="src-exec-2",
        host="host-a",
        start=1_100.0,
        end=1_300.0,
    )
    identity = {
        "src-exec": {"roles": {"actor": ["user"]}},
        "src-exec-2": {"roles": {"actor": ["user"]}},
        "src-net": {"roles": {"from": ["src"]}},
        "src-file": {"roles": {"to": ["dest"]}},
    }
    groups, counters = relate._case_groups(
        [signal, origin, neighbour, chained, same_role],
        frozenset({("ep-a", "ep-b"), ("ep-b", "ep-c"), ("ep-a", "ep-d")}),
        {},
        identity,
    )
    star = next(group for group in groups if any(unit.unit_id == "sig" for unit in group))
    ids = {unit.unit_id for unit in star}
    assert "ep-b" in ids
    assert "ep-c" not in ids
    assert "ep-d" not in ids
    assert counters["neighbour_attached"] == 1
    assert len(star) <= 3


def test_alert_evidence_keeps_verified_anchor_quality() -> None:
    """Detection-reader alerts stay verified when the behaviour store has no matching row."""
    alert = _unit(
        unit_id="alert-1",
        notable_id="alert-1",
        generator="alerts",
        rank=3,
        lines=(_line(LINE_C, query="search index=estate | head 5"),),
    )
    other = _unit(
        unit_id="dev-1",
        notable_id="dev-1",
        generator="deviation",
        rank=4,
        lines=(_line(LINE_A, query="search index=estate | head 5"),),
    )
    assert relate._unit_verified(alert, {}, {}) is True
    assert relate._unit_verified(other, {}, {}) is False
    case = _case([alert, other])
    assert case is not None
    assert case["anchor_quality"] == 3
    assert case["diagnostic"] is False


def test_measurement_streams_do_not_fill_the_seed_budget() -> None:
    """Role-bearing activity seeds are chosen before measurement and zero-role streams."""
    identity = {
        "src-measure": {
            "kind": "measurement",
            "fmt": "kv",
            "actor_field": "host",
            "roles": {"actor": ["host"]},
        },
        "src-zero": {"kind": "activity", "fmt": "kv", "actor_field": "", "roles": {}},
        "src-activity": {
            "kind": "activity",
            "fmt": "kv",
            "actor_field": "user",
            "roles": {"actor": ["user"], "action": ["action"]},
        },
    }
    rows: list[dict[str, Any]] = []
    shares: dict[tuple[str, str], float] = {}
    for index in range(relate.MAX_SEEDS):
        value = f"measure{index:02d}"
        rows.append(
            {
                "notable_id": f"measure-{index}",
                "generator": "similar_to_known",
                "source_id": "src-measure",
                "first_seen": 10.0,
                "last_seen": 20.0,
                "entities": [{"role": "actor", "value": value}],
            }
        )
        shares[("src-measure", value.casefold())] = 0.99
    rows.append(
        {
            "notable_id": "zero-role",
            "generator": "similar_to_known",
            "source_id": "src-zero",
            "first_seen": 10.0,
            "last_seen": 20.0,
            "entities": [{"role": "object", "value": "zerorole"}],
        }
    )
    shares[("src-zero", "zerorole")] = 0.99
    rows.append(
        {
            "notable_id": "activity-0",
            "generator": "deviation",
            "source_id": "src-activity",
            "first_seen": 10.0,
            "last_seen": 20.0,
            "entities": [{"role": "actor", "value": "actor"}],
        }
    )
    shares[("src-activity", "actor")] = 0.01
    seeds = relate._seed_records(rows, 0.0, 1_000.0, identity, shares, {})
    chosen = [str(seed["row"]["notable_id"]) for seed in seeds]
    assert len(seeds) == relate.MAX_SEEDS
    assert chosen[0] == "activity-0"
    assert "zero-role" not in chosen
    assert "measure-0" in chosen
    assert f"measure-{relate.MAX_SEEDS - 1}" not in chosen
