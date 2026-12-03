"""The investigator on Splunk: one team run over a scripted server, a bad index, a cut answer, resume, replay."""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from portal.modules.security.core.investigator import jobs
from portal.modules.security.core.investigator.evidence import Window
from portal.modules.security.core.investigator.evidence_splunk import SplunkEvidence
from portal.modules.security.core.investigator.replay import replay

START, END = 1_500_000_000.0, 1_500_086_400.0
WINDOW = Window(START, END)
EVENT = {
    "_time": "2017-07-14T02:40:00.000Z",
    "index": "main",
    "sourcetype": "win",
    "host": "h1",
    "_raw": "An account logged on",
}
CENSUS_TYPES = [
    {"index": "main", "sourcetype": "win", "count": "10"},
    {"index": "main", "sourcetype": "linux", "count": "5"},
]
PARTS = [
    {"host": "h1", "sourcetype": "win", "count": "6"},
    {"host": "h2", "sourcetype": "linux", "count": "4"},
]


def _form(request: httpx.Request) -> dict[str, str]:
    return {
        key: values[0] for key, values in urllib.parse.parse_qs(request.content.decode()).items()
    }


class FakeSplunk:
    """A search server that answers census, parts and raw events, and holds one job open until finalize."""

    def __init__(self) -> None:
        self.searches: dict[str, str] = {}
        self.finalized: set[str] = set()
        self.submitted = 0

    def rows(self, search: str) -> list[dict[str, Any]]:
        if "metadata" in search:
            return [{"sourcetype": "win", "totalCount": "10"}]
        if "tstats" in search:
            if "by host sourcetype" in search:
                return PARTS
            if "by index sourcetype" in search:
                return CENSUS_TYPES
            if "by index host" in search:
                return [{"index": "main", "host": "h1", "count": "6"}]
            return [{"index": "main", "count": "10"}]
        host = re.search(r"host=(\w+)", search)
        return [{**EVENT, "host": host.group(1) if host else "h1"}]

    def _sid(self, request: httpx.Request) -> str:
        parts = request.url.path.strip("/").split("/")
        return parts[parts.index("jobs") + 1]

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/services/search/jobs":
            self.submitted += 1
            sid = f"job.{self.submitted}"
            self.searches[sid] = _form(request)["search"]
            return httpx.Response(200, json={"sid": sid}, request=request)
        if request.method == "DELETE":
            return httpx.Response(200, json={}, request=request)
        if path.endswith("/control"):
            if _form(request).get("action") == "finalize":
                self.finalized.add(self._sid(request))
            return httpx.Response(200, json={}, request=request)
        if path.endswith("/results"):
            return httpx.Response(
                200, json={"results": self.rows(self.searches[self._sid(request)])}, request=request
            )
        sid = self._sid(request)
        search = self.searches[sid]
        if "slow" in search and sid not in self.finalized:
            content: dict[str, Any] = {"dispatchState": "RUNNING", "isDone": 0}
            return httpx.Response(200, json={"entry": [{"content": content}]}, request=request)
        content = {
            "dispatchState": "DONE",
            "isDone": 1,
            "resultCount": len(self.rows(search)),
            "scanCount": "120",
        }
        if sid in self.finalized:
            content["isFinalized"] = 1
        return httpx.Response(200, json={"entry": [{"content": content}]}, request=request)


def _call(name: str, text: str, key: str = "query") -> dict[str, Any]:
    return {
        "id": f"call-{name}-{text[:8]}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps({key: text})},
    }


def _response(calls: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "model": "security-investigator",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": "next",
                    "tool_calls": calls,
                },
            }
        ],
    }


def _number(messages: list[dict[str, Any]]) -> str:
    reply = [message for message in messages if message["role"] == "tool"][-1]["content"]
    return re.search(r"\[R(\d+)\]", reply).group(1)


def _script(crash: bool = False):
    def model(messages: list[dict[str, Any]], tools: list[dict[str, Any]], slot: int = 0):
        replies = [message for message in messages if message["role"] == "tool"]
        if slot in (0, 1):
            if crash and slot == 1 and replies:
                raise KeyboardInterrupt
            if not replies:
                host = "h1" if slot == 0 else "h2"
                slow = " slow" if slot == 1 else ""
                return _response([_call("query", f"index=main host={host}{slow} | head 2")])
            number = _number(messages)
            return _response([_call("handoff", f"read [R{number}].", "text")])
        opening = messages[1]["content"]
        cited = re.findall(r"\[R(\d+)\]", opening)
        return _response(
            [
                _call(
                    "report",
                    f"`h1` was seen [R{cited[0]}]; `h2` was seen [R{cited[1]}].",
                    "text",
                )
            ]
        )

    return model


@pytest.fixture
def splunk(monkeypatch, tmp_path):
    server = FakeSplunk()

    def build(indexes: tuple[str, ...] | None = None) -> SplunkEvidence:
        return SplunkEvidence(
            url="http://splunk",
            user="u",
            password="p",
            indexes=indexes,
            max_seconds=0.4,
            max_rows=20,
            transport=httpx.MockTransport(server.handle),
        )

    monkeypatch.setattr(jobs, "splunk_source", build)
    monkeypatch.setenv("PORTAL_INVESTIGATOR_DIR", str(tmp_path / "runs"))
    return server


def test_a_team_investigates_live_shaped_splunk_and_replays(splunk):
    run_id = jobs.create(None, WINDOW, budget=3, parts=2, parallel=2, indexes=["main"])
    record = jobs.load(run_id)
    assert record["source"] == {"kind": "splunk", "indexes": ["main"]}
    jobs.resume(run_id, complete=_script())
    record = jobs.load(run_id)
    assert record["status"] == "complete", record.get("error")
    assert [session["role"] for session in record["sessions"]] == [
        "investigate",
        "investigate",
        "connect",
    ]
    assert all(
        entry["answer"]["columns"] == ["_time", "index", "sourcetype", "host", "_raw"]
        for entry in record["results"]
    )
    cut = next(entry for entry in record["results"] if "slow" in entry["question"])
    assert cut["answer"]["truncated"]
    assert "finalized" in cut["answer"]["error"]
    coverage = json.loads(jobs.read(run_id)["text"])["coverage"]
    assert coverage["sessions"][0]["opened"] == [{"host": "h1", "sources": ["win"], "events": 1}]
    assert coverage["sessions"][1]["opened"] == [{"host": "h2", "sources": ["win"], "events": 1}]
    assert coverage["sessions"][0]["confirmed"] is True
    assert coverage["hosts_in_estate"] == 2
    assert record["checks"]["h1"] and record["checks"]["h2"]
    assert replay(record)["replay"] == "re-derived consistently"


def test_a_crashed_splunk_run_resumes_from_its_record(splunk):
    run_id = jobs.create(None, WINDOW, budget=3, parts=2, parallel=2, indexes=["main"])
    with pytest.raises(KeyboardInterrupt):
        jobs.resume(run_id, complete=_script(crash=True))
    partial = jobs.load(run_id)
    assert partial["status"] == "running" and 1 <= len(partial["results"]) < 3
    jobs.resume(run_id, complete=_script())
    record = jobs.load(run_id)
    assert record["status"] == "complete", record.get("error")
    assert replay(record)["replay"] == "re-derived consistently"


def test_an_index_that_does_not_exist_is_an_answer_not_a_job(splunk):
    with pytest.raises(ValueError, match="ghost"):
        jobs.create(None, WINDOW, budget=3, indexes=["ghost"])
    assert splunk.submitted >= 1  # the listing was asked for; no investigation was created


def test_a_window_in_plain_dates_and_epoch_is_the_same_period(splunk):
    assert jobs.epoch("2026-08-20") == datetime(2026, 8, 20, tzinfo=UTC).timestamp()
    assert jobs.epoch(str(int(START))) == START
    assert jobs.window_of("2026-08-20", "2026-08-21") == Window(
        datetime(2026, 8, 20, tzinfo=UTC).timestamp(),
        datetime(2026, 8, 21, tzinfo=UTC).timestamp(),
    )
    with pytest.raises(ValueError, match="end must be after"):
        jobs.window_of("2026-08-21", "2026-08-20")
    with pytest.raises(ValueError, match="not a time"):
        jobs.epoch("last tuesday")


def test_a_held_run_survives_pruning(splunk, monkeypatch):
    monkeypatch.setattr(jobs, "_KEEP_RUNS", 1)
    kept = jobs.create(None, WINDOW, budget=3, indexes=["main"])
    for run_id in (kept, jobs.create(None, WINDOW, budget=3, indexes=["main"])):
        record = jobs.load(run_id)
        record["status"] = "complete"
        jobs._save(jobs.directory(run_id), record)
    jobs.hold(kept)
    jobs.create(None, WINDOW, budget=3, indexes=["main"])
    assert jobs.directory(kept).exists()


def test_mcp_investigation_start_passes_indexes_and_estate(monkeypatch):
    from portal.modules.security.tools import review_mcp

    seen: dict[str, Any] = {}

    def fake_start(
        start,
        end,
        budget=45,
        model=None,
        parts=6,
        parallel=3,
        lead_budget=None,
        indexes=None,
        estate=None,
    ):
        seen.update(start=start, end=end, indexes=indexes, estate=estate)
        return {"id": "abc", "status": "queued"}

    monkeypatch.setattr(review_mcp.investigations, "start", fake_start)
    result = review_mcp.investigation_start("2026-08-20", "2026-08-21", indexes=["main"])
    assert result == {"id": "abc", "status": "queued"}
    assert seen == {"start": "2026-08-20", "end": "2026-08-21", "indexes": ["main"], "estate": None}
