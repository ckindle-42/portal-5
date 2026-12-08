"""Every case a lead hands in is tested by fresh sessions; code counts the rulings that cite rows."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from . import loop
from .evidence import EvidenceSource, Window
from .loop import Complete, Record
from .render import holds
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
_DUTY_MARK = "Your first duty is "
_TIME_COLUMNS = {
    "_time",
    "timestamp",
    "first",
    "last",
    "earliest",
    "latest",
    "min(_time)",
    "max(_time)",
}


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
        "Judge the outcome separately from hostile intent: effect means the rows show a "
        "consequence such as execution, access, persistence or data movement; possible means the "
        "rows leave a plausible effect unresolved; none means the rows "
        "show the attempt failed or was blocked without effect; unknown means the rows do not "
        "settle it. Intent or an attempt alone is not an effect. Only effect or possible can support "
        "act.\n"
        "A ruling for hostile or ordinary must cite result numbers this session was shown whose "
        "rows decide it. A name that sounds dangerous or routine decides nothing. A query that "
        "returns no rows proves nothing unless it asked for what the case says happened: then it "
        "may be cited against a step, and the search text is kept. Check first that the source has "
        "events at that time and that the field is spelled as its rows show it.\n"
        f"You have {budget} queries. End with the ruling tool."
    )


def _duties(steps: int, challengers: int) -> list[list[int]]:
    """Step numbers each challenger is told first, every step owned and the counts kept even."""
    owned: list[list[int]] = [[] for _ in range(challengers)]
    if steps < 1 or challengers < 1:
        return owned
    for index in range(max(steps, challengers)):
        owned[index % challengers].append((index % steps) + 1)
    return owned


def _duty_phrase(steps: list[int]) -> str:
    shown = [str(number) for number in steps]
    if len(shown) == 1:
        return f"step {shown[0]}"
    if len(shown) == 2:
        return f"steps {shown[0]} and {shown[1]}"
    return f"steps {', '.join(shown[:-1])} and {shown[-1]}"


def duty_recorded(record: Record) -> bool:
    """Whether this record's challengers were told which step to check first."""
    needle = "not just the first. " + _DUTY_MARK
    return any(
        needle in str(session.get("opening") or "")
        for session in record.get("sessions") or []
        if session.get("role") == "challenge"
    )


def _specs(record: Record) -> list[Record]:
    """One fresh session per case and challenger, with the seat and side spread across both."""
    places = seats(record)
    count = max(1, min(int(config(record).get("challengers") or 1), _MAX_CHALLENGERS))
    budget = max(1, min(int(config(record).get("budget") or 1), 60))
    stated = record.get("_duty", True) is not False
    specs: list[Record] = []
    for index, case in enumerate(challenged(record)):
        duties = _duties(len(case.get("steps") or []), count) if stated else []
        for seat in range(count):
            specs.append(
                {
                    "case": case,
                    "seat": places[(index * count + seat) % len(places)],
                    "view": (index + seat) % len(_VIEWS),
                    "budget": budget,
                    "duty": duties[seat] if duties else [],
                }
            )
    return specs


def _rows(numbers: list[int]) -> str:
    return ", ".join(f"R{number}" for number in numbers) or "no rows"


def _step_head(duty: list[int]) -> str:
    head = "\nIts steps, in order; check each one, not just the first"
    if not duty:
        return head + ":"
    return f"{head}. {_DUTY_MARK}{_duty_phrase(duty)}:"


def _story(case: Record, rows: list[int], duty: list[int] | None = None) -> list[str]:
    """What a challenger is given: the claim, its steps in order, what is open and the rows."""
    lines = [f"The claim: {quote(case['claim'])}"]
    lines += [
        f"\n{key.title()}: {quote(case[key])}" for key in ("where", "who", "when") if key in case
    ]
    steps = case.get("steps") or []
    owed = list(duty or [])
    if steps:
        lines.append(_step_head(owed))
        first = set(owed)
        for index, step in enumerate(steps, 1):
            told = " ".join(str(step[key]) for key in ("when", "where") if step.get(key))
            what = f"{told}: {step['what']}" if told else str(step["what"])
            mark = " Your first duty." if index in first else ""
            lines.append(f"\n{index}. {quote(what)} [{_rows(step.get('results') or [])}]{mark}")
    if case.get("open"):
        lines.append(f"\nWhat is not settled, per the claimant: {quote(case['open'])}")
    lines.append(f"\nThe rows it rests on: {_rows(rows)}; more(N) reads any of them whole.")
    return lines


def _append(record: Record, source: EvidenceSource) -> None:
    """Create the challengers in a fixed order, so a replay re-derives the same slots."""
    window = Window(**record["window"])
    parallel = int(config(record).get("parallel") or 3)
    for spec in _specs(record):
        case: Record = spec["case"]
        slot = len(record["sessions"])
        session = new_session(
            slot,
            "challenge",
            None,
            instructions(source, window, spec["budget"], _VIEWS[spec["view"]]),
            "\n".join(_story(case, loop.case_rows(record, case), spec.get("duty") or None)),
            "ruling",
            spec["budget"],
            loop.prompt_budget(spec["seat"], parallel),
        )
        session.update(case=case["number"], seat=spec["seat"], view=spec["view"])
        session["outcome_required"] = True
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
        record.pop("_duty", None)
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
        record.pop("_duty", None)  # replay's switch; a saved record keeps the duty in its opening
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


def _holds(step: Record) -> bool:
    return bool(step["support"] > step["contradict"])


def _broken(step: Record) -> bool:
    return bool(step["contradict"] > step["support"])


def _step_votes(steps: list[Record], says: str) -> tuple[int, int]:
    """Count the evidence-backed step outcomes by the case's hostile and ordinary sides."""
    support = sum(_holds(step) for step in steps)
    contradict = sum(_broken(step) for step in steps)
    return (support, contradict) if says == "hostile" else (contradict, support)


def _row_timestamp(value: Any) -> float | None:
    """Read one structured timestamp, leaving raw event text undated."""
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        if "T" not in text and " " not in text:
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def _row_timestamps(entry: Record, row: list[Any]) -> list[float]:
    """Read timestamps from structured result columns."""
    columns = entry.get("answer", {}).get("columns") or []
    timestamps: list[float] = []
    for index, column in enumerate(columns):
        if str(column).lower() not in _TIME_COLUMNS or index >= len(row):
            continue
        if (timestamp := _row_timestamp(row[index])) is not None:
            timestamps.append(timestamp)
    return timestamps


def _row_matches(row: list[Any], names: list[str]) -> bool:
    """Whether a row names the activity its step claims."""
    cells = [str(cell) for cell in row]
    return any(holds(name, cells) for name in names)


def _historical_context(record: Record, case: Record) -> bool:
    """Whether the cited activity rows with timestamps all predate the window."""
    window = Window(**record["window"])
    results = {entry["number"]: entry for entry in record.get("results") or []}
    timestamps: list[float] = []
    for index, step in enumerate(case.get("steps") or [], 1):
        candidates: list[tuple[list[Any], list[float]]] = []
        for number in step.get("results") or []:
            entry = results.get(number)
            if not entry or entry.get("kind") != "query":
                continue
            for row in loop._shown_rows(entry):
                if row_times := _row_timestamps(entry, row):
                    candidates.append((row, row_times))
        if not candidates:
            continue
        names = loop.activity(record, case, loop._step_shape(case, index))
        timestamps.extend(
            timestamp
            for row, times in candidates
            if _row_matches(row, names)
            for timestamp in times
        )
    return bool(timestamps) and all(timestamp < window.start for timestamp in timestamps)


def _hostile_majority(says: str, steps: list[Record]) -> str:
    """A hostile claim needs half its steps held. An ordinary claim acts when any step is broken."""
    if says == "ordinary":
        return "act" if any(map(_broken, steps)) else "decide"
    if 2 * sum(map(_holds, steps)) < len(steps):
        return "decide"
    return "act"


def _where(hostile: int, ordinary: int, roster: int, steps: list[Record], says: str) -> str:
    """Count step outcomes first, but decide when their majority conflicts with the case vote."""
    if not roster:
        return "unchallenged"
    if roster < 2:
        return "decide"
    if hostile and ordinary and hostile <= roster // 2 and ordinary <= roster // 2:
        return "decide"
    step_hostile, step_ordinary = _step_votes(steps, says)
    if step_hostile > step_ordinary:
        if ordinary > roster // 2:
            return "decide"
        return _hostile_majority(says, steps)
    if step_ordinary > step_hostile:
        if hostile > roster // 2:
            return "decide"
        return "ordinary"
    if hostile > roster // 2:
        return _hostile_majority(says, steps)
    if ordinary > roster // 2:
        return "ordinary"
    return "decide"


def _valid_absence(record: Record, number: int, slot: int) -> bool:
    """The source's absent marker records a clean empty answer despite its user-facing note."""
    entry = next(
        (item for item in record.get("results") or [] if item.get("number") == number), None
    )
    if not entry or entry.get("session") != slot or entry.get("kind") != "query":
        return False
    answer = entry.get("answer") or {}
    return answer.get("absent") is True and not answer.get("rows") and not answer.get("truncated")


def _step_absences(
    record: Record, case: Record, slot: int, ruling: Record, index: int, entry: Record
) -> list[Record]:
    """Map a ruling's valid empty searches to a step only when its query names that activity."""
    references = {
        item["number"]: item
        for item in [*(ruling.get("absent") or []), *(entry.get("absent") or [])]
    }
    if not references:
        return []
    names = loop.activity(record, case, loop._step_shape(case, index))
    found = loop.absence(record, slot, list(references), names)
    valid = {result["number"] for result in found if _valid_absence(record, result["number"], slot)}
    return [item for number, item in references.items() if number in valid]


def _step_tally(record: Record, case: Record, roster: list[Record]) -> list[Record]:
    """Per step, how many challengers' rows support it, contradict it, leave it open or say nothing."""
    told = [
        (session, entry)
        for session in roster
        if (ruling := session.get("ruling"))
        for entry in ruling.get("steps") or []
    ]
    finished = [session for session in roster if session.get("ruling")]
    tally: list[Record] = []
    for index, step in enumerate(case.get("steps") or [], 1):
        mine = [(session, entry) for session, entry in told if entry.get("step") == index]
        said = {session["slot"] for session, _ in mine}
        ordinary_corrections = [
            entry
            for session, entry in mine
            if case.get("says") == "ordinary"
            and (session.get("ruling") or {}).get("finding") == "ordinary"
            and entry.get("says") == "contradict"
        ]
        tally.append(
            {
                "step": index,
                "when": step.get("when", ""),
                "where": step.get("where", ""),
                "what": step["what"],
                "results": step.get("results") or [],
                "support": sum(1 for _, entry in mine if entry.get("says") == "support")
                + len(ordinary_corrections),
                "contradict": sum(1 for _, entry in mine if entry.get("says") == "contradict")
                - len(ordinary_corrections),
                "open": sum(1 for _, entry in mine if entry.get("says") == "open"),
                "untouched": max(0, len(finished) - len(said)),
                "because": [entry["because"] for _, entry in mine if entry.get("because")][:3],
                "why": [entry["why"] for _, entry in mine if entry.get("why")][:3],
            }
        )
        absent = [
            item
            for session, entry in mine
            for item in _step_absences(
                record, case, session["slot"], session["ruling"], index, entry
            )
        ][:3]
        if absent:
            tally[-1]["absent"] = absent
    return tally


def _counted(record: Record, case: Record, roster: list[Record]) -> list[Record]:
    """The rulings that decide: their own query rows show the activity. An empty search is shown and
    can contradict a step, but files nothing as ordinary: a mistyped field returns no rows too."""
    counted: list[Record] = []
    for session in roster:
        ruling = session.get("ruling")
        if not ruling or ruling["case"] != case["number"]:
            continue
        if ruling["session"] != session["slot"] or ruling["finding"] == "cannot_tell":
            continue
        grounded = loop.grounded(record, session["slot"], ruling["evidence"])
        if grounded and loop.bears(
            record,
            case,
            ruling["evidence"],
            loop.bearing_names(record, case, ruling.get("steps") or []),
        ):
            counted.append(ruling)
    return counted


def _ordinary_blocks(record: Record, case: Record, counted: list[Record]) -> list[int]:
    """Uncovered steps bar ordinary, except recorded absence; hostile contradictions still bar it."""
    blocks: list[int] = []
    for index in range(1, len(case.get("steps") or []) + 1):
        says = {
            "support"
            if ruling["finding"] == "ordinary" and entry.get("says") == "contradict"
            else entry.get("says")
            for ruling in counted
            for entry in ruling.get("steps") or []
            if entry.get("step") == index and entry.get("says") in loop._STEP_SAYS
        }
        absence = any(
            _step_absences(record, case, ruling["session"], ruling, index, step)
            for ruling in counted
            for step in ruling.get("steps") or []
            if step.get("step") == index
        )
        if ("support" not in says and not absence) or "contradict" in says:
            blocks.append(index)
    return blocks


def _cover(
    record: Record, where: str, blocked: list[int], case: Record, counted: list[Record]
) -> tuple[str, list[int]]:
    """Ordinary stands when every step is supported or has a recorded absence, with no hostile contradiction."""
    if where != "ordinary":
        return where, blocked
    blocks = _ordinary_blocks(record, case, counted)
    if blocks:
        return "decide", blocks
    return where, blocked


def _outcome_gate(
    where: str, case: Record, counted: list[Record], roster: int, required: bool
) -> tuple[str, str]:
    """Gate act on cited outcomes, with stepful legacy records retaining their prior evidence."""
    if where != "act":
        return where, ""
    outcomes = [ruling.get("outcome") for ruling in counted]
    assessed = [value for value in outcomes if value in loop._RULING_OUTCOMES]
    effect = sum(value in {"effect", "possible"} for value in assessed)
    none = sum(value == "none" for value in assessed)
    if assessed and none > roster // 2:
        return "ordinary", "challenger evidence establishes no effect"
    blocked = (assessed and effect <= roster // 2) or (
        not assessed and (required or not case.get("steps"))
    )
    if blocked:
        return (
            "decide",
            "challenger evidence does not establish an effect or an unresolved possibility",
        )
    return where, ""


def _verdict(record: Record, case: Record, roster: list[Record]) -> Record:
    """One case's place, from the rulings that cite query rows their own session was shown."""
    counted = _counted(record, case, roster)
    hostile = sum(1 for ruling in counted if ruling["finding"] == "hostile")
    ordinary = sum(1 for ruling in counted if ruling["finding"] == "ordinary")
    finished = sum(1 for session in roster if session["status"] == "done" or session.get("ruling"))
    steps = _step_tally(record, case, roster)
    says = str(case["says"])
    where = _where(hostile, ordinary, len(roster), steps, says) if finished else "unchallenged"
    vote = _where(hostile, ordinary, len(roster), [], says)
    required = any(session.get("outcome_required") for session in roster)
    where, why = _outcome_gate(where, case, counted, len(roster), required)
    blocked = (
        [step["step"] for step in steps if not _holds(step)]
        if where == "decide" and vote == "act"
        else []
    )
    where, blocked = _cover(record, where, blocked, case, counted)
    if where == "unchallenged":
        why = (
            f"not tested: the stage stopped after 0 of {len(roster)} challengers finished"
            if roster
            else _why(record, case, roster)
        )
    if _historical_context(record, case):
        where, blocked = "context", []
        why = "claimed activity predates this window; retained as context"
    return {
        "case": case["number"],
        "claim": case["claim"],
        "statement": case.get("statement", case["claim"]),
        "corrections": case.get("corrections") or [],
        "corrections_cut": case.get("corrections_cut", 0),
        "open": case.get("open"),
        "facts": {key: case[key] for key in ("where", "who", "when") if key in case},
        "says": case["says"],
        "results": case.get("results") or [],
        "rests": loop.case_rows(record, case),
        "covers": case.get("findings") or [],
        "thin": case.get("thin") or [],
        "buried": case.get("buried") or [],
        "steps": steps,
        "blocked": blocked,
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
        **({"withdrawn": case["withdrawn"]} if case.get("withdrawn") else {}),
        "rulings": [
            {
                **{
                    key: session["ruling"][key]
                    for key in (
                        "session",
                        "finding",
                        "outcome",
                        "evidence",
                        "because",
                        "needed",
                        "steps",
                        "absent",
                    )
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
    """Where each case goes: act, decide, ordinary, unchallenged, or retained as context."""
    rosters: dict[int, list[Record]] = {}
    for session in record.get("sessions") or []:
        if session["role"] == "challenge":
            rosters.setdefault(int(session.get("case") or 0), []).append(session)
    return [
        _verdict(record, case, rosters.get(case["number"], []))
        for case in record.get("cases") or []
    ]
