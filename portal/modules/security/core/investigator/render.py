"""How one answer is shown to the model: whole rows, numbered, and framed by the loop alone."""

from __future__ import annotations

import re
from typing import Any

Record = dict[str, Any]
_SLICE = 9_000
_ROW_LIMIT = 16_000
_REF = re.compile(r"\[R(\d+)\]")
_NUMBER = re.compile(r"\[R(\d+)")
_VALUE = re.compile(
    r"`([^`\n]+)`|(?<!\w)(\d+(?:(?:[.:/-])\d+)*|[\w-]+(?:[.\\/][\w-]+)+|[a-zA-Z]+-\w*\d\w*)(?!\w)"
)


def values_in(report: str) -> list[str]:
    """The literals a report asks the check to find in shown rows."""
    return list(dict.fromkeys(m[1] or m[2] for m in _VALUE.finditer(_REF.sub("", report))))


def check_values(report: str, results: list[Record]) -> dict[str, list[Record]]:
    """Map report literals to the numbered rows the model was shown, and whose rows they are."""
    checks: dict[str, list[Record]] = {}
    for value in values_in(report):
        pattern = re.compile(r"(?<!\w)" + re.escape(value) + r"(?!\w)", re.I)
        checks[value] = [
            {"number": r["number"], "session": r.get("session")}
            for r in results
            if any(
                pattern.search(str(cell))
                for row in r["answer"]["rows"][: r.get("shown", len(r["answer"]["rows"]))]
                for cell in row
            )
        ]
    return checks


def _row_lines(row: tuple[str, ...] | list[str]) -> list[str]:
    """One row, with every line prefixed so event text can never start loop framing."""
    return ["| " + line for line in " | ".join(row).split("\n")]


def _clip(lines: list[str], budget: int) -> list[str]:
    kept: list[str] = []
    used = 0
    for line in lines:
        room = budget - used
        if room <= 1:
            break
        kept.append(line[:room])
        used += min(len(line), room) + 1
    kept[-1] += " …[row cut to fit one reply; ask for a shorter field or fewer columns]"
    return kept


def _page(rows: list[tuple[str, ...]], begin: int) -> tuple[int, list[str]]:
    """Whole rows up to one reply's slice; one longer event is shown whole up to the row limit."""
    lines: list[str] = []
    size = 0
    end = begin
    while end < len(rows):
        chunk = _row_lines(rows[end])
        used = sum(len(line) + 1 for line in chunk)
        if lines and size + used > _SLICE:
            break
        if not lines and used > _SLICE:
            if used > _ROW_LIMIT:
                chunk = _clip(chunk, _ROW_LIMIT)
            used = sum(len(line) + 1 for line in chunk)
        lines.extend(chunk)
        size += used
        end += 1
        if size >= _SLICE:
            break
    return end, lines


def render(entry: Record, start: int | None) -> str:
    """A numbered answer with a header, whole rows, and a trailer that says what is left."""
    number = str(entry["number"])
    answer = entry["answer"]
    rows = answer["rows"]
    problem = answer.get("error")
    if problem and not rows:
        return f"[R{number}] query failed: {' '.join(str(problem).split())}"
    shown = int(entry.get("shown", 0))
    begin = shown if start is None else max(0, min(start - 1, len(rows)))
    end, lines = _page(rows, begin)
    if begin <= shown:
        entry["shown"] = max(shown, end)
    facts = [f"{len(rows)} rows returned"]
    if entry.get("total") is not None:
        facts.append(f"{entry['total']} rows match without your LIMIT")
    facts.append(f"{answer['seconds']:.1f}s")
    where = f" continued from row {begin + 1}" if begin else ""
    lines_out = [f"[R{number}{where}] " + "; ".join(facts) + "."]
    if problem:
        lines_out.append(f"[R{number}] note: {' '.join(str(problem).split())}")
    if answer["columns"]:
        lines_out.extend(_row_lines([" | ".join(answer["columns"])]))
    lines_out.extend(lines)
    entry["page"] = [begin, end]
    stopped = "the answer stopped here, more match; " if answer.get("truncated") else ""
    if int(entry["shown"]) < len(rows):
        lines_out.append(
            f"[R{number}: {entry['shown']} of {len(rows)} rows shown; {stopped}"
            f"more({number}) continues for free]"
        )
    elif stopped:
        lines_out.append(
            f"[R{number}: all {len(rows)} returned rows shown; {stopped.rstrip('; ')}]"
        )
    else:
        lines_out.append(f"[R{number}: all {len(rows)} returned rows shown]")
    return "\n".join(lines_out)


def continue_answer(entry: Record, start: int | None) -> str:
    rows = entry["answer"]["rows"]
    number = entry["number"]
    if not rows:
        return f"[R{number}] that answer holds no rows."
    if start is not None and not 1 <= start <= len(rows):
        return f"[R{number}] that answer holds {len(rows)} rows; from must be 1 to {len(rows)}."
    return render(entry, start)


_PAGE_CASES = 12
_PAGE_LINES = 20


def _plain(text: Any) -> str:
    """One short written value on one line, so it cannot start a line of its own."""
    return " ".join(str(text).split())


def _fenced(text: Any, indent: str = "") -> str:
    """A written field: its first line inline, every later line prefixed so it cannot start framing."""
    lines = str(text).splitlines() or [""]
    return lines[0] + "".join(f"\n{indent}| {line}" for line in lines[1:])


def _rows(numbers: list[int]) -> str:
    return ", ".join(f"R{number}" for number in numbers) or "no rows"


def _who_judged(ruling: Record) -> str:
    """One ruling's provenance: the seat, the model that answered, and the side it was told to argue."""
    found = [
        f"seat {_plain(ruling['seat'])}" if ruling.get("seat") else "",
        f"model {_plain(ruling['model'])}" if ruling.get("model") else "",
        f"{_plain(ruling['side'])} side" if ruling.get("side") else "",
    ]
    found = [piece for piece in found if piece]
    return "; " + ", ".join(found) if found else ""


def _same_model_line(record: Record) -> str:
    """One plain line when every challenger answered as the investigator's own model."""
    challengers = [
        session for session in record.get("sessions") or [] if session.get("role") == "challenge"
    ]
    model = record.get("model")
    if not challengers or not model or {s.get("model") for s in challengers} != {model}:
        return ""
    count = len(challengers)
    if count == 1:
        return (
            f"The only challenger answered as {_plain(model)}, the investigator's own model: "
            "one model's reading, not an independent check."
        )
    return (
        f"All {count} challengers answered as {_plain(model)}, the investigator's own model: "
        f"one model's reading, checked {count} times."
    )


def _case_head(verdict: Record) -> str:
    """How the challengers landed, counted; never a score and never the lead's view."""
    if verdict["where"] == "act":
        counted = (
            f"{verdict['hostile']} of {verdict['challengers']} challengers cited rows for hostile"
        )
    elif verdict["where"] == "ordinary":
        counted = (
            f"{verdict['ordinary']} of {verdict['challengers']} challengers cited rows for ordinary"
        )
    elif verdict["where"] == "unchallenged":
        return f"not challenged ({verdict.get('why') or 'the stage is off'})"
    elif verdict["challengers"] < 2:
        counted = "one challenger cannot settle a case; a person must"
    elif verdict["hostile"] and verdict["ordinary"]:
        counted = (
            f"challengers disagree: {verdict['hostile']} hostile, {verdict['ordinary']} ordinary"
        )
    else:
        counted = (
            f"too little proof: {verdict['hostile']} hostile, {verdict['ordinary']} ordinary, "
            f"{verdict['cited_nothing']} undecided or citing no rows; {verdict['required']} would decide"
        )
    head = ("the lead called this ordinary; " if verdict.get("promoted") else "") + counted
    if verdict.get("unfinished"):
        head += (
            f"; the stage stopped after {verdict['finished']} of {verdict['challengers']} "
            "challengers finished"
        )
    return head


def _wanted(verdict: Record) -> list[str]:
    """The lines under one act-now case or one decision: what it rests on, and what would settle it."""
    lines = [f"{_case_head(verdict)}; the lead's rows are {_rows(verdict['results'])}."]
    facts = verdict.get("facts") or {}
    named = [
        f"{key.title()}: {_plain(facts[key])}" for key in ("where", "who", "when") if key in facts
    ]
    if named:
        lines.append(". ".join(named))
    if verdict.get("unsupported"):
        missed = ", ".join(f"`{_plain(value)}`" for value in verdict["unsupported"][:5])
        lines.append(f"Not in the rows shown so far: {missed}.")
    if verdict["where"] == "decide":
        needed = dict.fromkeys(r["needed"] for r in verdict["rulings"] if r.get("needed"))
        lines.append(
            "What would settle it: "
            + (
                " ".join(_plain(text) for text in needed)
                if needed
                else "no deciding observation was specified."
            )
        )
    return lines


def _one_line(verdict: Record) -> str:
    return (
        f"- {_fenced(verdict['claim'], '  ')} — {_case_head(verdict)}; "
        f"the lead's rows are {_rows(verdict['results'])}."
    )


def _not_looked_at(view: Record) -> list[str]:
    lines = []
    for session in view.get("sessions") or []:
        if session["role"] not in ("investigate", "connect"):
            continue
        part = f"part {session['part']}" if session.get("part") else "the lead"
        unconfirmed = "" if session.get("confirmed", True) else " (not confirmed by the estate)"
        lines.append(
            f"- {part}: {session['opened_hosts']} of {session['hosts'] or session['opened_hosts']} "
            f"hosts opened, {session['not_opened_hosts']} not opened{unconfirmed}."
        )
        missing = session.get("not_opened") or []
        if missing:
            lines.append(
                "  Unopened hosts: "
                + ", ".join(_plain(host) for host in missing[:8])
                + (" …" if len(missing) > 8 else "")
            )
    if view.get("hosts_in_estate") is not None:
        hosts = view["hosts_in_estate"]
        parts = sum(s["part"] is not None for s in view["sessions"])
        lines.append(
            f"- The estate lists {hosts} host{'' if hosts == 1 else 's'} in "
            f"{parts} part{'' if parts == 1 else 's'}."
        )
    return lines


def front_page(record: Record, view: Record | None = None) -> str:
    """What the analyst reads first; the lead's full report and its rows stay behind it."""
    verdicts = record.get("verdicts") or []
    sections: list[str] = []
    if line := _same_model_line(record):
        sections.extend([line, ""])
    for where, title in (
        ("act", "Cases to act on"),
        ("decide", "Decisions wanted"),
        ("ordinary", "Examined and ordinary"),
        ("unchallenged", "Not challenged"),
    ):
        chosen = [verdict for verdict in verdicts if verdict["where"] == where]
        if not chosen:
            continue
        sections.append(f"# {title} ({len(chosen)})")
        if where in ("act", "decide"):
            for number, verdict in enumerate(chosen[:_PAGE_CASES], 1):
                sections.append(f"{number}. {_fenced(verdict['claim'], '   ')}")
                sections.extend(f"   {line}" for line in _wanted(verdict))
                for ruling in verdict["rulings"]:
                    rows = _rows(ruling["evidence"]) if ruling["evidence"] else "no rows"
                    sections.append(
                        f"   - {ruling['finding']} (session {ruling['session']}, {rows}"
                        f"{_who_judged(ruling)}): {_fenced(ruling['because'], '     ')}"
                    )
            if len(chosen) > _PAGE_CASES:
                sections.append(f"- and {len(chosen) - _PAGE_CASES} more of this kind.")
        else:
            sections.extend(_one_line(verdict) for verdict in chosen[:_PAGE_LINES])
            if len(chosen) > _PAGE_LINES:
                sections.append(f"- and {len(chosen) - _PAGE_LINES} more of this kind.")
        sections.append("")
    if not verdicts:
        sections.append(
            "# No cases" if not record.get("cases") else "# Cases handed in, not tested"
        )
        sections.append(
            "The lead handed in no cases of its own."
            if not record.get("cases")
            else "The lead's cases have not been tested yet; nothing here is a finding."
        )
        sections.append("")
    sections.append("# Not looked at")
    sections.extend(_not_looked_at(view or {}))
    if record.get("unknown_references"):
        sections.append(
            f"- The report cites result numbers that do not exist: "
            f"{_rows(sorted(record['unknown_references']))}."
        )
    return "\n".join(sections).strip() + "\n"
