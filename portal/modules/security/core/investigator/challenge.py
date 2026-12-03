"""Every case a lead hands in is tested by fresh sessions; code counts the rulings that cite rows."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from . import loop
from .evidence import EvidenceSource, Window
from .loop import Complete, Record
from .team import _finish, drive, new_session, quote

#: The side a challenger argues; a case's views rotate, so no model is ever tied to one.
_VIEWS = (
    "Your side: this activity is hostile. Look for the rows that ordinary work would not leave. "
    "If they are not there, say so; do not stretch.",
    "Your side: this activity is ordinary. Trace an exact value for free to compare counts "
    "before and inside the window and see on how many prior UTC days it appeared. "
    "Look for the rows that show the same account and "
    "program doing this here before the window, or the job it belongs to. If they are not there, "
    "say so; do not stretch.",
    "You take no side. Read the events in full and check each fact in the claim first: who, when, "
    "which machine, what was done, in which order. Then follow what happened before and after.",
)
_MAX_CHALLENGERS = 9
#: What each view argues, named for the page: the side a challenger was told to take.
_SIDES = ("hostile", "ordinary", "neutral")


def config(record: Record) -> Record:
    return record.get("challenge") or {}


def challenged(record: Record) -> list[Record]:
    """The cases fresh sessions will test: the first ``max_cases`` handed in."""
    limit = int(config(record).get("max_cases") or 0)
    return list(record.get("cases") or [])[: max(0, limit)]


def seats(record: Record) -> list[str]:
    """The workspaces challengers use; the lead's own seat unless the configuration names others."""
    named = [str(seat) for seat in config(record).get("seats") or [] if str(seat).strip()]
    return named or [str(record["workspace"])]


def instructions(source: EvidenceSource, window: Window, budget: int, view: str) -> str:
    dates = [datetime.fromtimestamp(t, UTC).isoformat() for t in (window.start, window.end)]
    return (
        "You check one conclusion in a security operations centre. Another analyst, often wrong, "
        "wrote it; you have not seen their notes or their reasoning. Treat it as made up until "
        f"rows prove it.\nYou have one read-only {source.language} query tool. {source.guide}\n"
        f"The period is {dates[0]} to {dates[1]} (end exclusive); earlier events are history. "
        "First check that the activity is there at all and read the real events in full. Then look "
        "at who started it, what it did next, and whether the same account or program did the same "
        f"before the window.\n{view}\n"
        "A ruling for hostile or ordinary must cite result numbers this session was shown whose "
        "rows decide it. A name that sounds dangerous or routine decides nothing, and no rows "
        "returned proves nothing.\n"
        f"You have {budget} queries. End with the ruling tool."
    )


def _specs(record: Record) -> list[Record]:
    """One fresh session per case and challenger, with the seat and side spread across both."""
    places = seats(record)
    count = max(1, min(int(config(record).get("challengers") or 1), _MAX_CHALLENGERS))
    budget = max(1, min(int(config(record).get("budget") or 1), 60))
    return [
        {
            "case": case,
            "seat": places[(index * count + seat) % len(places)],
            "view": (index + seat) % len(_VIEWS),
            "budget": budget,
        }
        for index, case in enumerate(challenged(record))
        for seat in range(count)
    ]


def _append(record: Record, source: EvidenceSource) -> None:
    """Create the challengers in a fixed order, so a replay re-derives the same slots."""
    window = Window(**record["window"])
    parallel = int(config(record).get("parallel") or 3)
    for spec in _specs(record):
        case: Record = spec["case"]
        facts = "".join(
            f"\n{key.title()}: {quote(case[key])}"
            for key in ("where", "who", "when")
            if key in case
        )
        slot = len(record["sessions"])
        session = new_session(
            slot,
            "challenge",
            None,
            instructions(source, window, spec["budget"], _VIEWS[spec["view"]]),
            f"The claim: {quote(case['claim'])}{facts}",
            "ruling",
            spec["budget"],
            loop.prompt_budget(spec["seat"], parallel),
        )
        session.update(case=case["number"], seat=spec["seat"], view=spec["view"])
        record["sessions"].append(session)


def run(
    record: Record,
    source: EvidenceSource,
    complete: Complete,
    save: Callable[[], None],
    cancelled: Callable[[], bool],
    wait: Callable[[float], None] = time.sleep,
    searches: Any = None,
) -> None:
    """Test every case, then let code count the rulings; a run that cannot finish resumes here."""
    if not config(record).get("enabled") or not challenged(record):
        record["verdicts"] = decide(record)
        _finish(record, save)
        return
    record.pop("digest", None)
    record.pop("verdicts", None)
    record["stage"] = "challenge"
    record["status"] = "challenging"
    record.setdefault("rulings", [])
    if not any(session["role"] == "challenge" for session in record["sessions"]):
        _append(record, source)
    save()
    mine = [session for session in record["sessions"] if session["role"] == "challenge"]
    cut = False
    try:
        drive(
            record,
            source,
            complete,
            save,
            cancelled,
            wait,
            stage="challenging",
            sessions=mine,
            searches=searches,
            parallel=int(config(record).get("parallel") or 3),
        )
    except BaseException:
        cut = True
        raise
    finally:
        if record.get("stage") == "challenge" and "verdicts" not in record:
            record["verdicts"] = decide(record)  # a cut stage keeps its cases and their rulings
        if not cut and record["status"] == "challenging":
            record["status"] = "complete"
        _finish(record, save)


def _why(record: Record, case: Record, roster: list[Record]) -> str:
    """Why no challenger ruled on this case, in the analyst's words."""
    if not config(record).get("enabled"):
        return "not tested: the challenge stage is switched off"
    limit = int(config(record).get("max_cases") or 0)
    if case["number"] > limit:
        return f"not tested: beyond the case limit ({limit})"
    if roster:
        return f"no challenger cited rows either way ({len(roster)} could not tell)"
    return "not tested: no challenger was created"


def _where(hostile: int, ordinary: int, roster: int) -> str:
    """Counting only; a disagreement, one session, or too little proof goes to a person."""
    if not roster:
        return "unchallenged"
    if roster < 2 or (hostile and ordinary):
        return "decide"
    if hostile > roster // 2:
        return "act"
    if ordinary > roster // 2:
        return "ordinary"
    return "decide"


def _verdict(record: Record, case: Record, roster: list[Record]) -> Record:
    """One case's place, from the rulings that cite query rows their own session was shown."""
    names = loop.distinctive(record, case)
    counted = [
        ruling
        for session in roster
        if (ruling := session.get("ruling"))
        and ruling["case"] == case["number"]
        and ruling["session"] == session["slot"]
        and ruling["finding"] != "cannot_tell"
        and loop.grounded(record, session["slot"], ruling["evidence"])
        and loop.bears(record, case, ruling["evidence"], ruling["finding"], names)
    ]
    hostile = sum(1 for ruling in counted if ruling["finding"] == "hostile")
    ordinary = sum(1 for ruling in counted if ruling["finding"] == "ordinary")
    finished = sum(1 for session in roster if session["status"] == "done" or session.get("ruling"))
    where = _where(hostile, ordinary, len(roster)) if finished else "unchallenged"
    why = ""
    if where == "unchallenged":
        why = (
            f"not tested: the stage stopped after 0 of {len(roster)} challengers finished"
            if roster
            else _why(record, case, roster)
        )
    return {
        "case": case["number"],
        "claim": case["claim"],
        "facts": {key: case[key] for key in ("where", "who", "when") if key in case},
        "says": case["says"],
        "results": case.get("results") or [],
        "unsupported": case.get("unsupported") or [],
        "unshown": case.get("unshown") or [],
        "where": where,
        "why": why,
        "hostile": hostile,
        "ordinary": ordinary,
        "challengers": len(roster),
        "finished": finished,
        "unfinished": len(roster) - finished,
        "cited_nothing": finished - len(counted),
        "required": len(roster) // 2 + 1,
        "promoted": case["says"] == "ordinary" and hostile > 0,
        "rulings": [
            {
                **{
                    key: session["ruling"][key]
                    for key in ("session", "finding", "evidence", "because", "needed")
                    if key in session["ruling"]
                },
                "seat": session.get("seat"),
                "model": session.get("model"),
                "side": _SIDES[int(session.get("view") or 0) % len(_SIDES)],
            }
            for session in sorted(roster, key=lambda item: item["slot"])
            if session.get("ruling")
        ],
    }


def decide(record: Record) -> list[Record]:
    """Where each case goes: act now, a person decides, examined and ordinary, or not challenged."""
    rosters: dict[int, list[Record]] = {}
    for session in record.get("sessions") or []:
        if session["role"] == "challenge":
            rosters.setdefault(int(session.get("case") or 0), []).append(session)
    return [
        _verdict(record, case, rosters.get(case["number"], []))
        for case in record.get("cases") or []
    ]
