"""Hunt query cancellation and shared effort bounds."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx

from portal.modules.security.core.hunt.executor import (
    REQUEST_BUDGET_EXHAUSTED,
    HuntExecutor,
    Read,
)
from portal.modules.security.core.hunt.jobs import (
    HuntBudget,
    query_budget_kind,
)
from portal.modules.security.core.hunt.notables.__main__ import main as notables_main
from portal.modules.security.core.hunt.notables.behaviours import _localise_sources
from portal.modules.security.core.hunt.notables.run import behaviours_stage, merge_weights_from_env
from portal.modules.security.core.hunt.notables.sample import (
    IndexFile,
    SourceFacts,
    read_card_sample,
    read_files,
)
from portal.modules.security.core.review.window import (
    JobCancel,
    SplunkWindowSource,
)


def _response(request: httpx.Request, payload: dict[str, Any], status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload, request=request)


def test_query_budget_kinds_cover_every_owned_query_shape() -> None:
    cases = {
        # indexed aggregates: totals, ladder, series, reduced template inventory
        '| tstats count where index="i"': "discovery",
        '| tstats min(_time) as lo max(_time) as hi where index="i"': "discovery",
        '| tstats count where index="i" TERM("t") by _time span=3600s': "discovery",
        '| tstats count where index="i" by _time span=1h | stats count': "discovery",
        '| tstats count where index="i" by host source punct _time span=60s '
        "| dedup host source punct sortby +_time": "discovery",
        '| tstats count where index="i" by host source punct': "discovery",
        # evidence-location cell enumerations
        '| tstats count where index="i" TERM("h") by host source _time span=3600s': "cells",
        '| tstats count where index="i" TERM("t") by host source': "cells",
        # raw reads
        'search index="i" host="h" | eval r=random() % 1000 | sort r | head 2000 | table _raw': "events",
        'search index="i" host="h" | eval _k=md5(_raw) | sort 2000 _k _time _raw '
        "| head 2000 | table _raw punct": "events",
        'search index="i" (host="h" source="s" _time>=0 _time<1) "t" '
        "| head 501 | table _time host source punct _raw": "events",
    }
    for query, kind in cases.items():
        assert query_budget_kind(query) == kind, query
    # ranking reads are discovery effort regardless of shape
    for query in cases:
        assert query_budget_kind(query, phase="ranking") == "discovery", query


def _results_source(sid: str, rows: list[dict[str, Any]]) -> SplunkWindowSource:
    """A bounded source over a results-API-shaped payload, served in 5000-row pages."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/results"):
            offset = int(request.url.params["offset"])
            return _response(request, {"results": rows[offset : offset + 5000]})
        if request.url.path.endswith(f"/{sid}"):
            return _response(
                request, {"entry": [{"content": {"isDone": True, "dispatchState": "DONE"}}]}
            )
        if request.url.path.endswith("/services/search/jobs"):
            return _response(request, {"sid": sid})
        raise AssertionError(request.url)

    return SplunkWindowSource(
        url="http://splunk",
        user="user",
        password="password",
        transport=httpx.MockTransport(handler),
    )


def test_a_row_cap_yields_its_rows_and_is_never_a_time_bound_cut() -> None:
    """Wheeler's fatal read: the cap message says "exceeded", so text matching called a
    capped query slow. The transport now names the cut, and the executor keeps the rows."""
    source = _results_source("sid-cap", [{"i": str(index)} for index in range(4)])
    budget = HuntBudget(
        {"query_seconds": 1, "job_seconds": 5, "requests": 10, "cells": 10, "events": 10}
    )

    read = HuntExecutor(source, budget).read(
        'search index="idx" | table _raw', 0.0, 1.0, kind="sample", row_cap=3
    )

    assert [row["i"] for row in read.rows] == ["0", "1", "2"]
    assert read.censored is True
    assert read.reason == "row_cap"
    assert budget.exhausted is None


def test_a_cancel_requested_before_the_job_binds_still_cancels_it() -> None:
    token = JobCancel()
    fired: list[str] = []

    token.cancel()
    token.bind(lambda: fired.append("first"))
    token.bind(lambda: fired.append("second"))

    assert fired == ["first", "second"]


def test_a_cancel_after_release_does_nothing() -> None:
    token = JobCancel()
    fired: list[str] = []

    token.bind(lambda: fired.append("late"))
    token.release()
    token.cancel()

    assert fired == []


def _budget() -> HuntBudget:
    return HuntBudget(
        {"query_seconds": 1, "job_seconds": 5, "requests": 100, "cells": 100, "events": 100}
    )


def test_a_notables_run_after_an_expired_stage_starts_its_own_clock(tmp_path: Path) -> None:
    """`--stage all`: the stage before ran past its job clock and left `job_deadline_exceeded`
    sticky, so every notables read — alerts, exact counts, the deviation series — was refused."""
    search = SimpleNamespace(executor=HuntExecutor(_results_source("sid-clock", []), _budget()))
    out = tmp_path / "run"
    out.mkdir()
    (out / "sources.json").write_text(json.dumps({"index": "i", "cards": []}), "utf-8")
    behaviours_stage(out=out, search=search)
    budget = search.executor.budget
    budget.exhausted = "job_deadline_exceeded"
    budget.started -= budget.limits["job_seconds"]

    code = notables_main(
        ["--index", "i", "--out", str(out), "--stage", "notables", "--generators", "deviation"],
        search=search,
    )

    ledger = [json.loads(line) for line in (out / "ledger.jsonl").read_text().splitlines()]
    reasons = [row["reason"] for row in ledger if row["stage"] == "notables"]
    assert code == 0
    assert reasons and set(reasons) == {None}
    assert budget.exhausted is None


def test_per_file_reads_stream_the_newest_rows_without_a_leading_sort() -> None:
    """A `sort` before `head` scans the whole window first: on a wide window of a
    high-volume source the read is censored with no rows, where `head` streams."""
    executor = HuntExecutor(
        _results_source("sid-head", [{"count": "1000", "_time": "5.0", "host": "h", "_raw": "x"}]),
        _budget(),
    )
    queries: list[str] = []
    executor.read_observer = lambda query, *_args: queries.append(query)
    files = tuple(
        IndexFile(path=path, events=1000, hosts=("h",), first=0.0, last=100.0)
        for path in ("a", "b")
    )
    facts = SourceFacts(
        index="i",
        sourcetype="s",
        events=1000,
        first=0.0,
        last=100.0,
        hosts=("h",),
        host_count=1,
        sources=("a", "b"),
        source_count=2,
        files=files,
    )

    read_files(executor, facts, [(0.0, 100.0)], per_window=400, kind="behavior_events")
    read_card_sample(executor, facts, kind="sample")

    raw = [query for query in queries if query.startswith("search ")]
    assert len(raw) >= 4
    assert all(re.fullmatch(r'search index="i" source="[ab]" \| head \d+', query) for query in raw)


def test_read_many_censors_remaining_requests_on_request_budget_exhaustion() -> None:
    """Budget exhaustion mid-read_many censors remaining reads into the ledger without raising."""
    budget = HuntBudget(
        {"query_seconds": 1, "job_seconds": 5, "requests": 2, "cells": 100, "events": 100},
        concurrency=2,
    )
    executor = HuntExecutor(_results_source("sid-many", [{"_raw": "x"}]), budget)
    observed: list[tuple[str, bool, str | None]] = []
    executor.read_observer = lambda query, _s, _e, read, _src, _part: observed.append(
        (query, read.censored, read.reason)
    )
    requests = [
        (f'search index="i" TERM("k{idx}") | head 5', 0.0, 1.0, "relate", 5) for idx in range(5)
    ]

    outcomes = executor.read_many(requests)

    assert len(outcomes) == 5
    succeeded = [read for read in outcomes if not read.censored]
    censored = [read for read in outcomes if read.censored]
    assert len(succeeded) == 2
    assert len(censored) == 3
    assert all(read.rows == [] and read.reason == REQUEST_BUDGET_EXHAUSTED for read in censored)
    assert budget.queries == 2
    assert budget.exhausted == REQUEST_BUDGET_EXHAUSTED
    assert len(observed) == 5
    assert (
        sum(1 for _q, is_c, reason in observed if is_c and reason == REQUEST_BUDGET_EXHAUSTED) == 3
    )


def test_inventory_source_probe_prefers_observed_search_sourcetype_on_raw_path() -> None:
    """Raw | head 1 name probe tries card-observed search sourcetypes before the tsidx name."""
    from portal.modules.security.core.hunt.notables.cards import SourceCard
    from portal.modules.security.core.hunt.notables.inventory import _Prober

    queries: list[str] = []

    class _RenamedSource:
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
            queries.append(query)
            if query.startswith("| tstats ") and 'sourcetype="idx_st"' in query:
                return [{"count": "500"}]
            if query.startswith("search ") and 'sourcetype="search_st"' in query:
                return [{"_raw": "ok"}]
            return []

    executor = HuntExecutor(_RenamedSource(), _budget())  # type: ignore[arg-type]
    card = SourceCard(
        index="i",
        sourcetype="idx_st",
        kind="activity",
        roles={},
        understood=True,
        reason=None,
        fmt="kv",
        coverage=1.0,
        fields=(),
        sample={"search_sourcetypes": ["search_st"]},
        facts={"events": 500},
        model={},
        cache_key="k1",
    )

    paths = _Prober(executor, "i", 0.0, 100.0).source(card)

    assert paths.tstats_name == "idx_st"
    assert paths.search_name == "search_st"
    assert paths.two_names is True
    assert paths.failed is False
    raw_probes = [q for q in queries if q.startswith("search ")]
    assert raw_probes == ['search index="i" sourcetype="search_st" | head 1']


class _OwnTrafficAggregate:
    """A rung-2 aggregate that answers only a query naming one source's indexed name.

    An unscoped query (the old index-wide shape) answers with the index's busiest host,
    which belongs to another source — exactly the traffic the old cache shared out.
    """

    def __init__(self) -> None:
        self.queries: list[str] = []

    def read(self, query: str, start: float, end: float, **_options: Any) -> Read:
        del start, end
        if "summariesonly=true count min(_time)" in query:
            return Read([])  # no accelerated summary covers this index
        self.queries.append(query)
        for name, host in (("st_a", "host_a"), ("st_b", "host_b")):
            if f'sourcetype="{name}"' not in query:
                continue
            buckets = ((0.0, "1"), (300.0, "1"), (600.0, "1"), (900.0, "400"))
            return Read(
                [
                    {"host": host, "_time": str(1000.0 + offset), "count": count}
                    for offset, count in buckets
                ]
            )
        return Read([{"host": "host_a", "_time": "1900.0", "count": "400"}])


def test_rung2_localisation_scopes_the_aggregate_to_the_source_s_own_traffic() -> None:
    """N3 (D1 residual): a source's anchored windows come from its own traffic.

    The localise aggregate names the source's indexed sourcetype and each wide source
    fetches its own buckets, so two sources in one width group never inherit the index's
    busiest host — the host_mismatch declines the ledgers showed (189-273 per run)."""
    stub = _OwnTrafficAggregate()
    facts = {
        "idx:st_a": SourceFacts(
            index="idx",
            sourcetype="st_a",
            events=20_000_000,
            first=0.0,
            last=86_400.0,
            hosts=("host_a",),
            host_count=1,
            sources=("/a.log",),
            source_count=1,
        ),
        "idx:st_b": SourceFacts(
            index="idx",
            sourcetype="st_b",
            events=20_000_000,
            first=0.0,
            last=86_400.0,
            hosts=("host_b",),
            host_count=1,
            sources=("/b.log",),
            source_count=1,
        ),
    }
    scheduled = [(source_id, [], fact, 0.0) for source_id, fact in facts.items()]

    anchors, receipt = _localise_sources(stub, scheduled, 2500)  # type: ignore[arg-type]

    assert set(anchors) == {"idx:st_a", "idx:st_b"}
    for source_id, fact in facts.items():
        assert {window.host for window in anchors[source_id].windows} <= set(fact.hosts)
    assert [window.host for window in anchors["idx:st_a"].windows] == ["host_a"]
    assert [window.host for window in anchors["idx:st_b"].windows] == ["host_b"]
    scoped = [query for query in stub.queries if query.startswith("| tstats count")]
    assert len(scoped) == 2  # one own-traffic fetch per source, never one shared index fetch
    assert any('sourcetype="st_a"' in query for query in scoped)
    assert any('sourcetype="st_b"' in query for query in scoped)
    assert receipt["windows"] == 2 and receipt["events"] == 800


def test_measured_merge_weights_lofo_build_families_only(monkeypatch: Any, tmp_path: Path) -> None:
    from portal.modules.security.core.hunt.notables.scoreboard import (
        _weights_block,
        _write_weights_out,
    )

    evidence = [
        {
            "family": family,
            "marginal_generators": {
                "alerts": {"candidates": 0, "marginal@50": 0},
                "deviation": {"candidates": 1, "marginal@50": marginal},
            },
        }
        for family, marginal in (
            ("botsv2", 80),
            ("kyoushi", 100),
            ("russell", 4),
            ("santos", 0),
        )
    ]
    weights_path = tmp_path / "weights.json"
    _write_weights_out(weights_path, _weights_block(evidence))
    monkeypatch.setenv("PORTAL_HUNT_MERGE_WEIGHTS", str(weights_path))

    # kyoushi fold trains on the other two build families only.
    assert merge_weights_from_env("kyoushi") == (
        {"alerts": 1, "deviation": 2, "misfit": 1, "peer_rare": 1, "similar_to_known": 1},
        "measured",
        {"held_out": "kyoushi", "training_families": ["russell", "santos"]},
    )
    # botsv2 runs on weights trained on all three build families.
    assert merge_weights_from_env("botsv2")[2] == {
        "held_out": None,
        "training_families": ["kyoushi", "russell", "santos"],
    }
    # refusal: a training set that names botsv2 is rejected.
    import json

    tampered = json.loads(weights_path.read_text(encoding="utf-8"))
    tampered["folds"][0]["training_families"] = ["botsv2", "kyoushi", "russell", "santos"]
    weights_path.write_text(json.dumps(tampered), encoding="utf-8")
    try:
        merge_weights_from_env("botsv2")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for non-build training family")


def test_inventory_bounds_probing_and_enumerates_under_sub_budget() -> None:
    """N2: planning probes cannot starve enumeration on a wide untuned estate,
    renamed sourcetypes probe observed names first, and searches stay non-negative."""
    from portal.modules.security.core.hunt.notables.cards import SourceCard
    from portal.modules.security.core.hunt.notables.inventory import collect_inventory
    from portal.modules.security.core.hunt.notables.parse import FieldStat

    clock = [100.0]
    queries: list[str] = []

    class _WideEstate:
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
            queries.append(query)
            if "configs/conf-fields" in query or "admin/summarization" in query:
                return []
            if query.startswith("| tstats ") and " by " not in query:
                return [{"count": "500"}]
            if query.startswith("| tstats ") and " by " in query:
                return []
            if "| head 1000 | stats " in query:
                clock[0] += 25.0  # slow presence probes burn planning time
                return [{"sampled": "10", "p0": "10"}]
            if "| head 1" in query:
                if 'sourcetype="raw_ren"' in query or 'sourcetype="st_slow' in query:
                    return [{"_raw": "ok"}]
                return []
            if "| stats count min(_time)" in query:
                return [{"u": "alice", "count": "7", "first": "10", "last": "20", "hosts": "1"}]
            return []

    budget = HuntBudget(
        {"query_seconds": 30, "job_seconds": 720, "requests": 100, "cells": 1000, "events": 50000}
    )
    budget._budget_now = lambda: clock[0]  # type: ignore[method-assign]
    budget.started = clock[0]
    executor = HuntExecutor(_WideEstate(), budget)  # type: ignore[arg-type]

    def _card(
        st: str, *, events: int, distinct: int, observed: list[str] | None = None
    ) -> SourceCard:
        return SourceCard(
            index="i",
            sourcetype=st,
            kind="activity",
            roles={"actor": ("u",)},
            understood=True,
            reason=None,
            fmt="kv",
            coverage=1.0,
            fields=(FieldStat("u", distinct, 10, ("alice",), 0),),
            sample={"search_sourcetypes": observed or [st]},
            facts={"events": events, "first": 10.0, "last": 20.0},
            model={},
            cache_key=f"k-{st}",
        )

    cards = [
        _card("st_huge", events=5_000_000, distinct=1),
        _card("idx_ren", events=500, distinct=2, observed=["raw_ren"]),
        *(_card(f"st_slow_{n}", events=500, distinct=3 + n) for n in range(6)),
    ]

    with budget.capped_deadline(100.0):
        doc = collect_inventory(executor, cards, "i", 0.0, 100.0)

    assert doc["probe_budget_exhausted"] is True
    assert doc["probe_budget_seconds"] > 0
    assert doc["searches"] > 0
    assert doc["probe_queries"] > 0
    complete = [f for f in doc["fields"] if f["status"] == "complete" and f["values"]]
    assert any(f["sourcetype"] == "idx_ren" and f["name_used"] == "raw_ren" for f in complete)
    assert not any('sourcetype="idx_ren" | head 1' in q for q in queries)
    assert not any('sourcetype="st_huge"' in q for q in queries)


def test_remine_generic_keying_credit_split_and_wall_plan(tmp_path: Path) -> None:
    """In-run template re-mining, generic unparsed keying, reached-vs-keyed split, wall planning."""
    import duckdb

    from portal.modules.security.core.hunt.executor import plan_within_wall_seconds
    from portal.modules.security.core.hunt.notables.behaviours import (
        _key_source,
        _read_priority,
        create_events,
        create_misfits,
    )
    from portal.modules.security.core.hunt.notables.cards import SourceCard
    from portal.modules.security.core.hunt.notables.parse import learn_templates
    from portal.modules.security.core.hunt.notables.sample import RowSet
    from portal.modules.security.core.hunt.notables.scoreboard import (
        KeyLine,
        Step,
        _ceiling_lines,
        _line_ceiling,
    )

    # 1 & 2: in-run re-mining of top-k misfit clusters + generic keying of remaining unparsed lines
    initial = learn_templates([f"h1 app: ok user u{i}" for i in range(4)])
    assert initial is not None
    card = SourceCard(
        index="i",
        sourcetype="s1",
        kind="activity",
        roles={"actor": ("program",), "action": ("template",), "object": ("v1",)},
        understood=True,
        reason=None,
        fmt="template",
        coverage=1.0,
        fields=(),
        sample={},
        facts={"events": 10, "first": 10.0, "last": 20.0},
        model={},
        cache_key="k-s1",
        template_model=initial,
    )
    facts = SourceFacts(
        index="i",
        sourcetype="s1",
        events=10,
        first=10.0,
        last=20.0,
        hosts=("h1",),
        host_count=1,
        sources=("/a.log",),
        source_count=1,
    )
    raw_rows = [
        {"_time": "11", "host": "h1", "source": "/a.log", "_raw": "h1 app: ok user u1"},
        *[
            {
                "_time": str(12 + n),
                "host": "h1",
                "source": "/a.log",
                "_raw": f"h1 app: probe path /p{n} status 404",
            }
            for n in range(4)
        ],
        {"_time": "19", "host": "h1", "source": "/a.log", "_raw": "odd_singleton_raw_line"},
    ]
    con = duckdb.connect(str(tmp_path / "behaviours.duckdb"))
    create_events(con)
    create_misfits(con)
    budget = HuntBudget(
        {"query_seconds": 30, "job_seconds": 720, "requests": 10, "cells": 10, "events": 10}
    )
    executor = HuntExecutor(SimpleNamespace(), budget)  # type: ignore[arg-type]
    receipts, total, _ov, misfits, _mstats, _files = _key_source(
        con, [card], facts, 100, executor, 0.0, read=RowSet(rows=raw_rows, windows=1)
    )
    stored_raws = [r[0] for r in con.execute("SELECT raw FROM events").fetchall()]
    con.close()
    assert receipts[0]["templates_remined"] >= 1
    assert receipts[0]["events_remined"] == 4
    assert receipts[0]["events_generic_keyed"] == 1
    assert total == 6
    assert "odd_singleton_raw_line" in stored_raws
    assert len(misfits) == 1

    # 3: scoreboard reached (ledger) vs keyed (store) split printed per step
    logs = tmp_path / "logs"
    log_file = logs / "h1" / "logs" / "a.log"
    log_file.parent.mkdir(parents=True)
    log_file.write_text("h1 app: ok user u1\nonly_in_ledger_line\n", encoding="utf-8")
    (tmp_path / "ledger.jsonl").write_text(
        json.dumps(
            {
                "stage": "behaviours",
                "source_id": "i:s1",
                "query": 'search index="i"',
                "rows": 2,
                "capped": False,
                "reason": None,
                "values_extracted": ["h1 app: ok user u1", "only_in_ledger_line"],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    keys = [
        KeyLine("h1", "/a.log", 1, ("st_keyed",)),
        KeyLine("h1", "/a.log", 2, ("st_reached_only",)),
    ]
    steps = {
        "st_keyed": Step("st_keyed", lines=1),
        "st_reached_only": Step("st_reached_only", lines=1),
    }
    ceiling = _line_ceiling(tmp_path, keys, steps, logs)
    by_step = {row["step"]: row for row in ceiling["per_step"]}
    assert by_step["st_keyed"]["reached"] is True and by_step["st_keyed"]["keyed"] is True
    assert (
        by_step["st_reached_only"]["reached"] is True
        and by_step["st_reached_only"]["keyed"] is False
    )
    rendered = "\n".join(
        _ceiling_lines(
            {
                "mode": "line",
                "ceiling": ceiling,
                "recall": {"steps": 2, "overall": {"50": 0, "100": 0, "None": 0}},
            }
        )
    )
    assert "C0 credit (reached/keyed)" in rendered
    assert "st_reached_only:yes/no" in rendered

    # 4: wall-second planning trims lowest-value sources first + non-sticky stage exhaustion
    rich_item = (
        "i:wide",
        [card],
        SourceFacts("i", "wide", 100_000, 1.0, 2.0, ("h1",), 1, ("/w.log",), 1, count_cv=0.2),
        0.0,
    )
    poor_card = SourceCard(
        index="i",
        sourcetype="tiny",
        kind="activity",
        roles={},
        understood=True,
        reason=None,
        fmt="kv",
        coverage=1.0,
        fields=(),
        sample={},
        facts={},
        model={},
        cache_key="k-t",
    )
    poor_item = (
        "i:tiny",
        [poor_card],
        SourceFacts("i", "tiny", 50, 1.0, 2.0, ("h1",), 1, ("/t.log",), 1, count_cv=5.0),
        0.0,
    )
    kept, trimmed = plan_within_wall_seconds(
        [poor_item, rich_item], 10.0, priority=_read_priority, cost_seconds=lambda _x: 8.0
    )
    assert [item[0] for item in kept] == ["i:wide"]
    assert [item[0] for item in trimmed] == ["i:tiny"]
    budget.exhausted = REQUEST_BUDGET_EXHAUSTED
    budget.restart_clock()
    assert budget.exhausted is None
