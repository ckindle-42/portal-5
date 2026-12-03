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
