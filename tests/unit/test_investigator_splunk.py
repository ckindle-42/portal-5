"""The investigator's Splunk source at its seams: a bad query, a cut answer, a lost connection, an over-long result."""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

import httpx
import pytest

from portal.modules.security.core.investigator.evidence import Window
from portal.modules.security.core.investigator.evidence_splunk import SplunkEvidence
from portal.modules.security.core.investigator.spl_estate import CENSUS_CHARS

START, END = 1_500_000_000.0, 1_500_086_400.0  # one day
WINDOW = Window(START, END)
DONE = {"dispatchState": "DONE", "isDone": 1, "resultCount": 1, "scanCount": "1234"}
EVENT = {
    "_time": "2017-07-14T02:40:00.000Z",
    "index": "main",
    "sourcetype": "a",
    "host": "h1",
    "_raw": "x" * 50,
}


def _form(request: httpx.Request) -> dict[str, str]:
    return {
        key: values[0] for key, values in urllib.parse.parse_qs(request.content.decode()).items()
    }


def _splunk(
    job: dict[str, Any],
    pages: list[list[dict[str, Any]]],
    *,
    broken: str = "",
    indexes: tuple[str, ...] | None = ("main",),
    **limits: Any,
) -> tuple[SplunkEvidence, list[httpx.Request]]:
    """A search server answering scripted jobs (the last results page repeats) and recording every request."""
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        path = request.url.path
        if broken and path.endswith(broken):
            raise httpx.ConnectError("connection reset", request=request)
        if path == "/services/search/jobs":
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/results"):
            page = pages.pop(0) if len(pages) > 1 else pages[0]
            return httpx.Response(200, json={"results": page}, request=request)
        if path.endswith("/control"):
            return httpx.Response(200, json={}, request=request)
        return httpx.Response(200, json={"entry": [{"content": job}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=indexes,
        transport=httpx.MockTransport(handler),
        **limits,
    )
    return source, sent


def test_the_source_is_the_seam_and_rejects_a_window_that_ends_before_it_starts():
    source = _splunk(DONE, [[EVENT]])[
        0
    ]  # typed as EvidenceSource by the explicit subclass (mypy --strict)
    assert {"language", "guide", "census", "trace", "parts", "query"} <= set(dir(source))
    with pytest.raises(ValueError):
        _splunk(DONE, [[EVENT]])[0].query("index=main", Window(END, START))


def test_a_bad_query_is_refused_before_the_server_is_called():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index=main | collect index=summary", WINDOW)
    assert (result.rows, result.truncated) == ((), False)
    assert (
        result.error is not None
        and result.error.startswith("Not run:")
        and "'collect'" in result.error
    )
    assert sent == []


def test_a_query_the_server_rejects_comes_back_as_its_own_error_text():
    job = {
        "dispatchState": "FAILED",
        "isFailed": 1,
        "messages": [{"type": "ERROR", "text": "Error in 'eval' command: x"}],
    }
    result = _splunk(job, [[]])[0].query("index=main | eval x=(", WINDOW)
    assert (result.rows, result.truncated) == ((), False)
    assert (
        result.error is not None
        and "Splunk rejected the search: Error in 'eval' command: x" in result.error
    )


def test_a_search_at_its_time_limit_is_finalized_and_keeps_what_it_made_final():
    actions: list[str] = []
    finalized = {"done": False}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/control"):
            action = _form(request)["action"]
            actions.append(action)
            finalized["done"] = action == "finalize"
            return httpx.Response(200, json={}, request=request)
        if path.endswith("/results"):
            return httpx.Response(200, json={"results": [EVENT]}, request=request)
        content: dict[str, Any] = (
            {"dispatchState": "DONE", "isDone": 1, "isFinalized": 1, "scanCount": "987654"}
            if finalized["done"]
            else {"dispatchState": "RUNNING", "isDone": 0}
        )
        return httpx.Response(200, json={"entry": [{"content": content}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=("main",),
        transport=httpx.MockTransport(handler),
        max_seconds=0.05,
    )
    result = source.query("index=main | stats count by host", WINDOW)
    assert len(result.rows) == 1 and result.truncated and result.seconds < 2
    assert result.error is not None
    assert "the job was finalized after reading 987,654 events" in result.error
    assert "lower bound" in result.error
    assert actions == ["finalize"]


def test_a_job_that_cannot_be_finalized_is_cancelled_and_says_so():
    actions: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/control"):
            action = _form(request)["action"]
            actions.append(action)
            return httpx.Response(500 if action == "finalize" else 200, json={}, request=request)
        if path.endswith("/results"):
            return httpx.Response(200, json={"results": []}, request=request)
        content = {"dispatchState": "RUNNING", "isDone": 0, "scanCount": "42"}
        return httpx.Response(200, json={"entry": [{"content": content}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=("main",),
        transport=httpx.MockTransport(handler),
        max_seconds=0.05,
    )
    result = source.query("index=main | stats count by host", WINDOW)
    assert actions == ["finalize", "cancel"]
    assert result.truncated and result.error is not None
    assert "could not be finalized (finalize failed (HTTP 500))" in result.error
    assert "lower bound" in result.error


def test_a_job_that_finished_while_finalize_was_refused_is_a_whole_answer():
    actions: list[str] = []
    finished = {"now": False}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/control"):
            actions.append(_form(request)["action"])
            finished["now"] = True
            return httpx.Response(400, json={}, request=request)
        if path.endswith("/results"):
            return httpx.Response(200, json={"results": [EVENT]}, request=request)
        content: dict[str, Any] = (
            {"dispatchState": "DONE", "isDone": 1, "resultCount": 1}
            if finished["now"]
            else {"dispatchState": "RUNNING", "isDone": 0}
        )
        return httpx.Response(200, json={"entry": [{"content": content}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=("main",),
        transport=httpx.MockTransport(handler),
        max_seconds=0.05,
    )
    result = source.query("index=main | stats count by host", WINDOW)
    assert actions == ["finalize"] and len(result.rows) == 1
    assert not result.truncated and result.error is None


def test_a_search_that_was_only_a_time_range_reads_events_in_it():
    posted: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            posted.append(_form(request))
            if "by index" in posted[-1]["search"]:  # this estate cannot list its indexes
                return httpx.Response(400, json={}, request=request)
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/results"):
            return httpx.Response(200, json={"results": [EVENT]}, request=request)
        return httpx.Response(200, json={"entry": [{"content": DONE}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk", user="u", password="p", transport=httpx.MockTransport(handler)
    )
    source.query("earliest=1500020000", WINDOW)
    assert (posted[-1]["search"], posted[-1]["earliest_time"]) == ("search *", "1500020000")


def test_a_job_is_removed_once_its_rows_are_read():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("index=main | head 1", WINDOW)
    assert [r.url.path for r in sent if r.method == "DELETE"] == ["/services/search/jobs/job1"]


def test_a_job_the_server_finalized_is_returned_as_partial():
    job = {"dispatchState": "DONE", "isDone": "1", "isFinalized": "1", "scanCount": "50000"}
    result = _splunk(job, [[EVENT]])[0].query("index=main | stats count", WINDOW)
    assert len(result.rows) == 1 and result.truncated
    assert result.error is not None and "stopped the search before it finished" in result.error


def test_a_subsearch_cut_reported_at_info_level_is_not_passed_off_as_whole():
    job = {"dispatchState": "DONE", "isDone": True}
    job["messages"] = [
        {"type": "INFO", "text": "[subsearch]: produced 221180 results, truncating to maxout 50000"}
    ]
    result = _splunk(job, [[EVENT]])[0].query(
        "index=main [search index=main | head 1] | stats count", WINDOW
    )
    assert (
        result.truncated
        and result.error is not None
        and "truncating to maxout 50000" in result.error
    )


def test_an_over_long_result_keeps_the_first_rows_and_says_how_many_exist():
    rows = [{"n": str(i)} for i in range(6)]
    result = _splunk(DONE | {"resultCount": "4321"}, [rows], max_rows=4)[0].query(
        "index=main | head 6", WINDOW
    )
    assert [row[0] for row in result.rows] == ["0", "1", "2", "3"] and result.truncated
    assert result.error is not None and "first 4 of 4,321 rows" in result.error


def test_a_result_over_the_size_limit_stops_at_whole_rows():
    rows = [{"_raw": "x" * 100} for _ in range(5)]
    result = _splunk(DONE, [rows], max_chars=250)[0].query("index=main", WINDOW)
    assert len(result.rows) == 2 and result.truncated and "…" not in result.rows[0][0]
    assert result.error is not None and "3 more row(s) were not read" in result.error


def test_one_oversized_value_is_cut_with_a_marker_and_a_multivalue_is_kept_whole():
    rows = [{"message": "y" * 30, "users": ["a", "b"], "note": ""}]
    result = _splunk(DONE, [rows], max_cell_chars=10)[0].query(
        "index=main | stats values(user)", WINDOW
    )
    assert result.rows[0] == ("yyyyyyyyyy…[+20 chars cut]", '["a", "b"]', "")
    assert result.truncated and result.error is not None
    assert (
        "1 value(s) longer than 10 characters were cut" in result.error
        and "Empty in every row: note" in result.error
    )


def test_a_lost_connection_is_an_answer_and_the_job_is_still_cancelled():
    source, sent = _splunk(DONE, [[EVENT]], broken="/results")
    result = source.query("index=main | stats count", WINDOW)
    assert (result.rows, result.truncated) == ((), False)
    assert (
        result.error is not None
        and "did not run" in result.error
        and "ConnectError" in result.error
    )
    assert any(r.url.path.endswith("/control") for r in sent)
    assert [r.url.path for r in sent if r.method == "DELETE"] == ["/services/search/jobs/job1"]


def test_the_time_range_on_the_wire_is_the_window_plus_its_history():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("index=main sourcetype=a | stats count", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert (form["earliest_time"], form["latest_time"]) == ("1499913600", "1500086400")
    assert (form["adhoc_search_level"], form["enable_lookups"]) == ("smart", "false")
    assert form["ttl"] == "300"
    assert "rf" not in form and form["search"] == (
        'search (index="main") (index=main sourcetype=a) | stats count'
    )


def test_an_empty_answer_names_the_fields_already_seen_on_that_source():
    source, _sent = _splunk(DONE, [[EVENT], []])
    source.query("index=main sourcetype=a | head 1", WINDOW)
    result = source.query('index=main sourcetype=a | where Account_Name="x"', WINDOW)
    assert (result.rows, result.truncated) == ((), False)
    assert result.error is not None and "No rows matched" in result.error
    assert "_time, host, index, sourcetype" in result.error


def test_the_census_counts_each_side_of_the_window_and_keeps_to_the_largest_names():
    posted: list[dict[str, str]] = []
    state: dict[str, dict[str, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            state["job"] = _form(request)
            posted.append(state["job"])
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/results"):
            return httpx.Response(
                200, json={"results": _census_rows(state["job"])}, request=request
            )
        return httpx.Response(200, json={"entry": [{"content": DONE}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=("main",),
        transport=httpx.MockTransport(handler),
    )
    text = source.census(WINDOW)
    assert len(posted) == 6 and "in the window | before it | after it" in text
    assert all('index="main"' in form["search"] for form in posted)
    assert all("index=*" not in form["search"] for form in posted)
    line = next(
        line for line in text.splitlines() if line.strip().startswith("main ") and "|" in line
    )
    assert [int(cell) for cell in re.findall(r"[\d,]+", line)] == [5, 12, 3]
    assert "Sourcetypes in the window, largest first" in text
    assert text.count("main / n") == 2
    assert text.count("main: 11 name(s), 11 events before the window") == 2
    assert "ST0 (13)" in text
    assert len(text) < 2500


def _census_rows(job: dict[str, str]) -> list[dict[str, str]]:
    if "metadata" in job["search"]:
        return [{"sourcetype": "ST0", "totalCount": "13"}]
    name = "host" if "by index host" in job["search"] else "sourcetype"
    rows = [{"index": "main", name: f"n{i:02d}", "count": "1"} for i in range(12)]
    if job["latest_time"] == "1500000000":  # everything before the window
        return rows
    if job["earliest_time"] == "1500000000":  # the window itself
        return [{"index": "main", name: "n00", "count": "5"}]
    return rows + [{"index": "main", name: "n00", "count": "8"}]  # all time: 5 inside and 3 after


def test_a_census_the_server_cannot_answer_is_text_not_an_exception():
    source, _sent = _splunk(DONE, [[]], broken="/services/search/jobs")
    assert source.census(WINDOW).startswith("Census unavailable:")


def test_a_search_that_names_no_index_is_confined_to_the_given_indexes():
    source, sent = _splunk(DONE, [[EVENT]], indexes=("main", "web"))
    source.query("error | stats count", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert form["search"] == 'search (index="main" OR index="web") (error) | stats count'


def test_index_star_stays_beside_the_scope_and_a_quoted_star_is_left_alone():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query('index=* "index=*" | stats count', WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert form["search"] == 'search (index="main") (index=* "index=*") | stats count'


def test_an_index_outside_a_restricted_source_runs_confined_and_names_the_indexes_read():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index=secret | head 1", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert form["search"] == 'search (index="main") (index=secret) | head 1'
    assert result.error is not None and "reads only main" in result.error
    assert "secret is not one of them" in result.error


def test_a_quoted_index_outside_the_source_is_confined_and_named():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query('index="secret" | head 1', WINDOW)
    assert _submitted(sent) == 'search (index="main") (index="secret") | head 1'
    assert result.error is not None and "secret is not one of them" in result.error


def test_a_restricted_tstats_is_scoped_inside_its_parentheses():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("| tstats count where index=* by index", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert form["search"] == '| tstats count where (index="main") (index=*) by index'


def test_an_or_beside_an_index_stays_inside_the_intersection():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query(
        '| tstats count where index=* host="a" OR host="b" earliest=1500020000 by host',
        WINDOW,
    )
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert form["search"].startswith(
        '| tstats count where (index="main") (index=* host="a" OR host="b")'
    )
    assert form["search"].endswith("by host")
    assert form["earliest_time"] == "1500020000"


def _submitted(source_requests: list[httpx.Request]) -> str:
    form = _form(next(r for r in source_requests if r.url.path == "/services/search/jobs"))
    return form["search"]


def test_a_subsearch_is_confined_at_its_own_depth():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("index=main | append [ search sourcetype=a | head 1 ]", WINDOW)
    assert _submitted(sent) == (
        'search (index="main") (index=main) | append [ search (index="main") (sourcetype=a) | head 1 ]'
    )


def test_a_bracket_that_reads_events_without_a_command_is_confined():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("index=main | append [ | tstats count by index ]", WINDOW)
    assert _submitted(sent) == (
        'search (index="main") (index=main) | append [ | tstats count where (index="main") by index ]'
    )


def test_every_bracket_depth_is_confined():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("index=main | append [ search a | append [ search b | head 1 ] ]", WINDOW)
    assert _submitted(sent) == (
        'search (index="main") (index=main) | append [ search (index="main") (a) | append '
        '[ search (index="main") (b) | head 1 ] ]'
    )


def test_a_foreach_template_is_part_of_its_pipeline_and_is_not_scoped():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query(
        'index=main | foreach *_ip [ eval <<FIELD>>=cidrmatch("10.0.0.0/8",<<FIELD>>) ]', WINDOW
    )
    assert _submitted(sent) == (
        'search (index="main") (index=main) | foreach *_ip '
        '[ eval <<FIELD>>=cidrmatch("10.0.0.0/8",<<FIELD>>) ]'
    )


def test_a_subsearch_that_reads_another_index_stays_confined_and_names_the_indexes():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index=main [ search index=secret | head 1 ] | stats count", WINDOW)
    assert _submitted(sent) == (
        'search (index="main") (index=main [ search (index="main") (index=secret) | head 1 ]) '
        "| stats count"
    )
    assert result.error is not None and "secret is not one of them" in result.error


def test_index_in_a_second_index_stays_confined():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index IN (main, secret) | stats count", WINDOW)
    assert _submitted(sent) == 'search (index="main") (index IN (main, secret)) | stats count'
    assert result.error is not None and "secret is not one of them" in result.error


def test_a_comma_separated_index_list_is_kept_inside_the_intersection():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index=main,secret | stats count", WINDOW)
    assert _submitted(sent) == 'search (index="main") (index=main,secret) | stats count'
    assert result.error is not None and "secret is not one of them" in result.error


def test_an_excluded_or_negated_index_is_kept_inside_the_intersection():
    source, sent = _splunk(DONE, [[EVENT]])
    expected = {
        "index!=main | stats count": 'search (index="main") (index!=main) | stats count',
        "NOT index=main | stats count": 'search (index="main") (NOT index=main) | stats count',
    }
    for search, submitted in expected.items():
        source, sent = _splunk(DONE, [[EVENT]])
        source.query(search, WINDOW)
        assert _submitted(sent) == submitted, search


def test_an_or_beside_an_index_cannot_escape_the_intersection():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("foo=bar OR index=main | stats count", WINDOW)
    assert _submitted(sent) == 'search (index="main") (foo=bar OR index=main) | stats count'
    grouped, sent = _splunk(DONE, [[EVENT]])
    grouped.query("(foo=bar OR baz=1) index=main | stats count", WINDOW)
    assert _submitted(sent) == (
        'search (index="main") ((foo=bar OR baz=1) index=main) | stats count'
    )


def test_an_unbalanced_filter_cannot_break_out_of_the_intersection():
    source, sent = _splunk(DONE, [[EVENT]])
    for search in (
        "index=main) OR (index=secret | stats count",
        "| tstats count where index=main) OR (index=secret by host",
    ):
        result = source.query(search, WINDOW)
        assert result.error is not None and "not balanced" in result.error, search
    assert sent == []


def test_a_wildcard_index_is_kept_inside_the_intersection():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("index=ma* | stats count", WINDOW)
    assert _submitted(sent) == 'search (index="main") (index=ma*) | stats count'


def test_an_argument_style_reader_gets_the_one_index_beside_it():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("| metadata type=sourcetypes", WINDOW)
    assert _submitted(sent) == '| metadata type=sourcetypes index="main"'
    eventcount, sent = _splunk(DONE, [[EVENT]])
    eventcount.query("| eventcount", WINDOW)
    assert _submitted(sent) == '| eventcount index="main"'


def test_an_argument_style_reader_over_more_than_one_index_is_refused():
    source, sent = _splunk(DONE, [[EVENT]], indexes=("main", "web"))
    for search in ("| metadata type=sourcetypes", "| eventcount"):
        result = source.query(search, WINDOW)
        assert result.error is not None and "write `index=main`" in result.error, search
    assert sent == []


def test_a_rest_endpoint_and_a_lookup_function_are_refused_before_the_server_is_called():
    source, sent = _splunk(DONE, [[EVENT]])
    bracket = source.query("index=main [ rest /services/authorization/roles | head 1 ]", WINDOW)
    assert bracket.error is not None and "'rest'" in bracket.error
    lookup = source.query('index=main | where lookup("assets", "owner", host)="admin"', WINDOW)
    assert lookup.error is not None and "lookup()" in lookup.error
    assert sent == []


def test_the_connection_checks_the_certificate_unless_the_lab_turns_it_off(monkeypatch):
    seen: dict[str, Any] = {}
    real = httpx.Client

    def client(**kwargs: Any) -> httpx.Client:
        seen.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    source, _sent = _splunk(DONE, [[EVENT]])
    source.query("index=main | head 1", WINDOW)
    assert seen["verify"] is True
    monkeypatch.setenv("LAB_SPLUNK_VERIFY", "false")
    lab = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=("main",),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
    )
    assert lab.verify is False


def test_the_check_script_follows_the_documented_verify_setting(monkeypatch):
    import importlib
    from pathlib import Path
    from types import SimpleNamespace

    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    script = importlib.import_module("investigator_splunk_check")
    built: list[dict[str, Any]] = []

    def fake(**kwargs: Any) -> object:
        built.append(kwargs)
        return object()

    monkeypatch.setattr(script, "SplunkEvidence", fake)
    script._source(SimpleNamespace(max_seconds=20.0, insecure=False))
    script._source(SimpleNamespace(max_seconds=20.0, insecure=True))
    assert built[0]["verify"] is None  # None means: read LAB_SPLUNK_VERIFY
    assert built[1]["verify"] is False  # --insecure still overrides


def test_an_inline_time_range_inside_the_searchable_range_is_applied_exactly():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index=main earliest=1500020000 latest=1500050000 | stats count", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert (form["earliest_time"], form["latest_time"]) == ("1500020000", "1500050000")
    assert "earliest" not in form["search"] and result.error is None


def test_a_time_range_past_the_window_is_narrowed_and_the_answer_says_so():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index=main earliest=1499000000 latest=now | stats count", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert (form["earliest_time"], form["latest_time"]) == ("1499913600", "1500086400")
    assert result.error is not None and "The time range was narrowed" in result.error
    assert "2017-07-13T02:40:00Z" in result.error and "2017-07-15T02:40:00Z" in result.error


def test_a_range_outside_the_estate_reads_its_events_and_says_the_range_is_not_here():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query('index=main earliest="08/20/2018:10:00:00" | stats count', WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert (form["earliest_time"], form["latest_time"]) == ("1499913600", "1500086400")
    assert result.error is not None and "lies outside this estate's events" in result.error


def test_a_time_range_that_cannot_be_read_runs_over_the_searchable_range_and_says_so():
    source, sent = _splunk(DONE, [[EVENT]])
    result = source.query("index=main earliest=soon | stats count", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert (form["earliest_time"], form["latest_time"]) == ("1499913600", "1500086400")
    assert result.error is not None and "earliest=soon could not be read as a time" in result.error


def test_a_quoted_earliest_is_a_literal_and_stays_in_the_search():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query('index=main "earliest=-30d" | stats count', WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert form["search"] == 'search (index="main") (index=main "earliest=-30d") | stats count'
    assert form["earliest_time"] == "1499913600"


def test_a_field_named_latest_after_eval_is_not_a_time_modifier():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query("index=main | eval latest=-1d | table latest", WINDOW)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert "eval latest=-1d" in form["search"] and form["earliest_time"] == "1499913600"


def test_a_time_modifier_in_a_subsearch_and_in_tstats_where_is_applied_and_removed():
    source, sent = _splunk(DONE, [[EVENT]])
    source.query(
        "index=main [search index=main earliest=1500020000 | head 1] | stats count", WINDOW
    )
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert "earliest=" not in form["search"] and form["earliest_time"] == "1500020000"
    tstats, sent = _splunk(DONE, [[EVENT]])
    tstats.query(
        "| tstats count where index=main earliest=1500020000 latest=1500050000 by host", WINDOW
    )
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert (form["earliest_time"], form["latest_time"]) == ("1500020000", "1500050000")
    assert "earliest=" not in form["search"]


def test_grouped_time_ranges_are_refused_rather_than_half_applied():
    source, sent = _splunk(DONE, [[EVENT]])
    search = "| tstats count where index=main (earliest=-5s latest=-4s) (earliest=-3s latest=-1s)"
    result = source.query(search, WINDOW)
    assert result.error is not None and result.error.startswith("Not run:")
    assert "grouped in parentheses" in result.error
    assert sent == []


def test_a_source_given_no_indexes_discovers_them_and_scopes_the_search():
    posted: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            posted.append(_form(request))
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/results"):
            if "tstats count where index=* by index" in posted[-1]["search"]:
                rows = [{"index": "main", "count": "5"}, {"index": "web", "count": "3"}]
            else:
                rows = [EVENT]
            return httpx.Response(200, json={"results": rows}, request=request)
        return httpx.Response(200, json={"entry": [{"content": DONE}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk", user="u", password="p", transport=httpx.MockTransport(handler)
    )
    source.query("error | stats count", WINDOW)
    assert posted[0]["search"] == "| tstats count where index=* by index"
    assert posted[1]["search"] == 'search (index="main" OR index="web") (error) | stats count'


def test_trace_reports_both_sides_of_the_window_and_the_times():
    row = {
        "host": "h1",
        "index": "main",
        "sourcetype": "a",
        "before": "3",
        "inside": "5",
        "before_days": "2",
        "first": "2017-07-13 10:00:00",
        "last": "2017-07-14 02:40:00",
    }
    source, sent = _splunk(DONE, [[row]])
    result = source.trace('10.1.2.3"x', WINDOW)
    assert result.columns == (
        "host",
        "index",
        "sourcetype",
        "before",
        "inside",
        "before_days",
        "first",
        "last",
    )
    assert result.rows == (("h1", "main", "a", "3", "5", "2", row["first"], row["last"]),)
    form = _form(next(r for r in sent if r.url.path == "/services/search/jobs"))
    assert float(form["earliest_time"]) == WINDOW.start - 30 * 86_400
    assert float(form["latest_time"]) == WINDOW.end
    assert "dc(history_day) as before_days" in form["search"]
    assert form["search"].startswith("search ")
    assert '"10.1.2.3\\"x"' in form["search"]
    assert "stats count as all" in form["search"] and "sort - inside" in form["search"]


def test_trace_of_a_value_that_is_nowhere_says_so():
    source, _sent = _splunk({"dispatchState": "DONE", "isDone": 1, "resultCount": 0}, [[]])
    result = source.trace("nowhere-value", WINDOW)
    assert (result.rows, result.truncated) == ((), False)
    assert result.error is not None and "appears in no event" in result.error


PART_ROWS = [
    {"host": "h1", "sourcetype": "win", "count": "10"},
    {"host": "h2", "sourcetype": "win", "count": "20"},
    {"host": "h3", "sourcetype": "linux", "count": "5"},
]


def test_parts_group_hosts_that_log_alike_and_never_exceed_most():
    source, _sent = _splunk(DONE | {"resultCount": 3}, [PART_ROWS])
    parts = source.parts(WINDOW, 2)
    assert len(parts) == 2
    assert parts[0].startswith("Part 1: 2 hosts, 30 events") and "h1, h2" in parts[0]
    assert parts[1].startswith("Part 2: 1 host, 5 events") and "h3" in parts[1]
    merged = source.parts(WINDOW, 1)
    assert len(merged) == 1 and all(host in merged[0] for host in ("h1", "h2", "h3"))
    with pytest.raises(ValueError):
        source.parts(WINDOW, 0)


def test_a_raw_event_answer_keeps_the_event_columns_and_drops_the_servers_own():
    row = {**EVENT, "_bkt": "main~0~1", "_cd": "0:1", "_serial": "0", "_indextime": "1500003600"}
    result = _splunk(DONE, [[row]])[0].query("index=main sourcetype=a", WINDOW)
    assert result.columns == ("_time", "index", "sourcetype", "host", "_raw")
    assert result.rows[0] == (EVENT["_time"], "main", "a", "h1", EVENT["_raw"])


def test_a_computed_answer_keeps_its_own_columns():
    result = _splunk(DONE, [[{"host": "h1", "n": "2"}]])[0].query(
        "index=main | stats count as n by host", WINDOW
    )
    assert result.columns == ("host", "n")


def test_a_lookup_warning_from_an_app_is_not_attached_to_the_answer():
    job = {
        "dispatchState": "DONE",
        "isDone": 1,
        "resultCount": 1,
        "messages": [{"type": "WARN", "text": "Could not load lookup 'identity' from app"}],
    }
    result = _splunk(job, [[EVENT]])[0].query("index=main | head 1", WINDOW)
    assert len(result.rows) == 1 and not result.truncated and result.error is None


def test_a_long_event_is_kept_whole_under_the_default_cell_limit():
    rows = [{"_raw": "x" * 30_000}]
    result = _splunk(DONE, [rows])[0].query("index=main | head 1", WINDOW)
    assert len(result.rows) == 1 and len(result.rows[0][0]) == 30_000
    assert not result.truncated and result.error is None


def test_the_census_stays_inside_its_budget_on_a_large_estate():
    indexes = [f"idx{n:03d}" for n in range(60)]
    names = [f"sourcetype_number_{n:02d}" for n in range(40)]
    state: dict[str, dict[str, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            state["job"] = _form(request)
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if path.endswith("/results"):
            rows = _estate_rows(state["job"], indexes, names)
            return httpx.Response(200, json={"results": rows}, request=request)
        return httpx.Response(200, json={"entry": [{"content": DONE}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=tuple(indexes),
        transport=httpx.MockTransport(handler),
    )
    text = source.census(WINDOW)
    assert len(text) <= CENSUS_CHARS
    assert text.startswith("Estate census") and "Events per index" in text
    assert text.index("Sourcetypes in the window") < text.index("only seen before the window")
    assert "did not fit" in text and "| tstats count where index=X by sourcetype" in text


def _estate_rows(job: dict[str, str], indexes: list[str], names: list[str]) -> list[dict[str, str]]:
    kind = "host" if "by index host" in job["search"] else "sourcetype"
    before = job["latest_time"] == "1500000000"
    inside = job["earliest_time"] == "1500000000"
    events = "2" if before else "5" if inside else "7"
    rows = [
        {"index": index, kind: f"h-{name}" if kind == "host" else name, "count": events}
        for index in indexes
        for name in names
    ]
    if before:  # one name per index that the window never sees
        rows.append({"index": indexes[0], kind: "long_gone_type", "count": "9"})
    return rows
