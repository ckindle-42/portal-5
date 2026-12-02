"""Slice H4 universal properties: wired case judging, prompt fidelity, flow endpoint binding."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from portal.modules.security.core.hunt.notables import judge_notables, relate, run
from portal.modules.security.core.hunt.notables.judge_notables import CaseFacts
from portal.modules.security.core.hunt.product_jobs import _case as product_case

LINE_A = "alpha evidence line carrying ada"
LINE_B = "bravo evidence line carrying bob"


class _FakeSeat:
    """A judge seat that answers yes for one anchor and no for the other, deterministically."""

    def __init__(self, yes_anchor: str) -> None:
        self.yes_anchor = yes_anchor
        self.prompts: list[str] = []
        self.calls = 0

    def complete(self, **request: Any) -> dict[str, Any]:
        self.calls += 1
        prompt = str(request["messages"][0]["content"])
        self.prompts.append(prompt)
        token = "yes" if self.yes_anchor in prompt else "no"
        mass = 0.999 if token == "yes" else 0.001
        return {
            "model": "fake-seat",
            "usage": {"prompt_tokens": 10},
            "choices": [
                {
                    "message": {"content": token},
                    "logprobs": {
                        "content": [
                            {
                                "token": token,
                                "logprob": math.log(mass),
                                "top_logprobs": [
                                    {"token": "yes", "logprob": math.log(mass)},
                                    {"token": "no", "logprob": math.log(1.0 - mass)},
                                ],
                            }
                        ]
                    },
                }
            ],
        }


def _notable_row(notable_id: str, value: str, line: str, *, what: str = "") -> dict[str, Any]:
    return {
        "notable_id": notable_id,
        "content_key": f"key-{notable_id}",
        "what": what or f"actor {value} did things to targets",
        "generator": "deviation",
        "basis": "behaviour_share",
        "source_id": "idx:st-a",
        "entities": [
            {"role": "actor", "value": value},
            {"role": "action", "value": f"opened session for {value}"},
        ],
        "evidence": [{"line": line, "query": "search index=idx | head 5"}],
        "why": "ranked by share",
        "measure": {"name": "host_share", "value": 0.5},
    }


def _case_row(case_id: str, notable_id: str, value: str, line: str) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "anchor_entity": value,
        "score": 2.0,
        "pieces": 2,
        "sources": ["idx:st-a"],
        "start": 0.0,
        "end": 10.0,
        "why": "1 sources, 1 signals",
        "members": [
            {
                "type": "signal",
                "id": f"{case_id}-m1",
                "value": value,
                "source_id": "idx:st-a",
                "host": "host-a",
                "notable_id": notable_id,
                "generator": "deviation",
                "unjudged": True,
            }
        ],
        "evidence": [{"line": line, "query": "search index=idx | head 5"}],
        "timeline": [{"type": "signal", "value": value, "start": 0.0, "end": 1.0}],
        "unjudged": True,
    }


def _write_run(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rows = [
        _notable_row("n-ada", "ada", LINE_A),
        _notable_row("n-bob", "bob", LINE_B),
    ]
    (out / "notables.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    cases = [
        _case_row("case-ada", "n-ada", "ada", LINE_A),
        _case_row("case-bob", "n-bob", "bob", LINE_B),
    ]
    (out / "cases.json").write_text(json.dumps({"receipt": {"cases": 2}, "cases": cases}))


def _facts() -> CaseFacts:
    first = (LINE_A.casefold(), "idx:st-a")
    second = (LINE_B.casefold(), "idx:st-a")
    return CaseFacts(
        raws={"ev-1": first, "ev-2": second},
        by_source={"st-a": (first, second)},
        episodes={},
    )


def test_judge_stage_judges_verified_cases_into_the_unified_file(
    tmp_path: Path, monkeypatch
) -> None:
    """judge_stage verifies and judges the run's cases first, with p_yes and a case_judge receipt."""
    out = tmp_path / "run"
    _write_run(out)
    seat = _FakeSeat(yes_anchor="ada")
    monkeypatch.setattr(judge_notables, "load_case_facts", lambda _out: _facts())

    _saved, receipt = run.judge_stage(
        out=out, client=seat, model="fake-seat", deadline_seconds=600.0
    )

    doc = json.loads((out / "cases.json").read_text())
    cases = doc["cases"]
    assert len(cases) == 2  # a negative or unjudged verdict never drops a case
    assert all(case["p_yes"] is not None for case in cases)
    by_id = {case["case_id"]: case for case in cases}
    assert by_id["case-ada"]["p_yes"] > 0.5
    assert by_id["case-bob"]["p_yes"] < 0.5
    assert by_id["case-ada"]["rank"] < by_id["case-bob"]["rank"]  # p_yes orders the head
    case_judge = doc["receipt"]["case_judge"]
    assert case_judge["cases"] == 2
    assert case_judge["verified"] == 2
    assert case_judge["judged"] == 2
    assert receipt["case_judge"] == case_judge
    assert seat.calls >= 2  # one model call per verified case really happened
    saved_rows = [
        json.loads(line) for line in (out / "notables.jsonl").read_text().splitlines() if line
    ]
    assert all(row.get("unjudged") == (row.get("p_yes") is None) for row in saved_rows)


def test_judge_stage_marks_cases_unjudged_when_the_budget_is_zero(
    tmp_path: Path, monkeypatch
) -> None:
    """An explicit zero budget judges nothing, drops nothing, and marks every case unjudged."""
    out = tmp_path / "run"
    _write_run(out)
    seat = _FakeSeat(yes_anchor="ada")
    monkeypatch.setattr(judge_notables, "load_case_facts", lambda _out: _facts())

    _saved, receipt = run.judge_stage(
        out=out, client=seat, model="fake-seat", deadline_seconds=600.0, request_budget=0
    )

    assert seat.calls == 0
    doc = json.loads((out / "cases.json").read_text())
    assert len(doc["cases"]) == 2
    assert all(case["p_yes"] is None for case in doc["cases"])
    case_judge = doc["receipt"]["case_judge"]
    assert case_judge["unjudged"] == 2
    assert "case_budget_exhausted" in case_judge["unjudged_reasons"]
    assert receipt["case_judge"]["unjudged_reasons"]["case_budget_exhausted"] == 2


def test_judge_stage_without_a_case_file_still_judges_notables(tmp_path: Path) -> None:
    """No cases.json and no relate.json: the stage keeps its notable-only behaviour."""
    out = tmp_path / "run"
    out.mkdir()
    (out / "notables.jsonl").write_text(json.dumps(_notable_row("n-ada", "ada", LINE_A)) + "\n")
    seat = _FakeSeat(yes_anchor="ada")

    _saved, receipt = run.judge_stage(
        out=out, client=seat, model="fake-seat", deadline_seconds=600.0
    )

    assert "case_judge" not in receipt
    assert receipt["judged"] == 1
    assert not (out / "cases.json").exists()


def test_judge_stage_judges_legacy_relate_cases_into_cases_json(
    tmp_path: Path, monkeypatch
) -> None:
    """A pre-S3 run with only relate.json gets its judged, ordered cases written to cases.json."""
    out = tmp_path / "run"
    out.mkdir()
    (out / "notables.jsonl").write_text(json.dumps(_notable_row("n-ada", "ada", LINE_A)) + "\n")
    (out / "relate.json").write_text(
        json.dumps(
            {
                "receipt": {"cases": 1},
                "cases": [_case_row("case-ada", "n-ada", "ada", LINE_A)],
            }
        )
    )
    seat = _FakeSeat(yes_anchor="ada")
    monkeypatch.setattr(judge_notables, "load_case_facts", lambda _out: _facts())

    run.judge_stage(out=out, client=seat, model="fake-seat", deadline_seconds=600.0)

    doc = json.loads((out / "cases.json").read_text())
    assert len(doc["cases"]) == 1
    assert doc["cases"][0]["p_yes"] is not None
    assert doc["receipt"]["case_judge"]["judged"] == 1


def test_notable_prompt_keeps_action_context_and_drops_reliability() -> None:
    """The judge prompt shows the stripped action and never the generator reliability float."""
    row = _notable_row("n-ada", "ada", LINE_A, what="program sudo")
    row["generator_reliability"] = 0.5891347
    prompt = judge_notables.notable_prompt(row)
    assert "0.589" not in prompt
    assert "reliability" not in prompt.casefold()
    assert "action: opened session for ada" in prompt
    contained = _notable_row("n-ada", "ada", LINE_A, what="actor ada opened session for ada")
    assert "action:" not in judge_notables.notable_body(contained)


def test_case_prompt_shows_member_statements_and_flow_endpoints() -> None:
    """Signal members carry their notable's statement; flow members name their endpoints."""
    notables = {"n-ada": _notable_row("n-ada", "ada", LINE_A)}
    case = {
        "case_id": "c1",
        "anchor_entity": "ada",
        "why": "w",
        "start": 0.0,
        "end": 10.0,
        "pieces": 2,
        "sources": ["idx:st-a"],
        "evidence": [{"line": LINE_A}],
        "members": [
            {"type": "signal", "value": "ada", "notable_id": "n-ada", "source_id": "idx:st-a"},
            {
                "type": "flow",
                "value": "handoff",
                "id": "flow-1",
                "source_id": "",
                "endpoints": ["idx:st-a", "idx:st-b"],
            },
            {"type": "episode", "value": "ada", "id": "ep-1", "source_id": "idx:st-a"},
        ],
        "timeline": [{"type": "flow", "value": "handoff", "start": 0.0, "end": 1.0}],
    }
    verified = judge_notables.verify_case(case, CaseFacts({}, {}, {}), notables)
    body = judge_notables.case_body(verified)
    assert f"- signal ada [idx:st-a] | {notables['n-ada']['what']}" in body
    assert "- flow handoff idx:st-a -> idx:st-b" in body
    assert "- episode ada" in body


def test_flow_verification_binds_endpoints_and_never_scans_everything() -> None:
    """A flow without resolvable endpoints is unverified; a bound flow needs its value at each."""
    facts = _facts()
    notables: dict[str, dict[str, Any]] = {}
    bound = judge_notables._member_verified(
        {"type": "flow", "value": "ada", "endpoints": ["idx:st-a"]}, facts, notables
    )
    assert bound == (True, "flow_value_in_raw")
    absent = judge_notables._member_verified(
        {"type": "flow", "value": "missing", "endpoints": ["idx:st-a"]}, facts, notables
    )
    assert absent == (False, "flow_value_absent")
    unbound = judge_notables._member_verified({"type": "flow", "value": "ada"}, facts, notables)
    assert unbound == (False, "flow_endpoints_unresolved")
    unknown = judge_notables._member_verified(
        {"type": "flow", "value": "ada", "endpoints": ["idx:nowhere"]}, facts, notables
    )
    assert unknown == (False, "flow_endpoints_unresolved")


def test_case_members_carry_flow_endpoints() -> None:
    """The case payload keeps a flow's endpoints so verification can bind them later."""
    flow = relate.CaseUnit(
        "flow-1",
        "flow",
        "value:handoff",
        "handoff",
        "",
        "",
        0.0,
        1.0,
        measure=2.0,
        endpoints=("src-a", "src-b"),
    )
    signal = relate.CaseUnit("sig-1", "signal", "user:ada", "ada", "src-a", "host", 0.0, 1.0)
    assert relate._case_member(flow)["endpoints"] == ["src-a", "src-b"]
    assert "endpoints" not in relate._case_member(signal)


def test_product_case_reader_reads_cases_json_not_stale_relate(tmp_path: Path) -> None:
    """Product delivery reads the unified cases.json; a stale relate.json never answers."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    unified = _case_row("case-unified", "n-ada", "ada", LINE_A)
    stale = _case_row("case-stale", "n-bob", "bob", LINE_B)
    (run_dir / "cases.json").write_text(json.dumps({"receipt": {}, "cases": [unified]}))
    (run_dir / "relate.json").write_text(json.dumps({"receipt": {}, "cases": [stale]}))
    job = {"job_id": "hunt-r2-x", "run_dir": str(run_dir)}

    case, failure = product_case(job, 1)

    assert failure is None
    assert case["case_id"] == "case-unified"
    empty = tmp_path / "empty"
    empty.mkdir()
    _case2, failure2 = product_case({"job_id": "hunt-r2-x", "run_dir": str(empty)}, 1)
    assert failure2 is not None
    assert "cases.json" in str(failure2.get("error"))
