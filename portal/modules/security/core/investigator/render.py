"""How one answer is shown to the model: whole rows, numbered, and framed by the loop alone."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

Record = dict[str, Any]
_SLICE = 9_000
_ROW_LIMIT = 16_000
_REF = re.compile(r"\[R(\d+)\]")
_NUMBER = re.compile(r"\[R(\d+)")
_VALUE = re.compile(
    r"`([^`\n]+)`|(?<!\w)(\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|\d+(?:(?:[.:/-])\d+)*|[\w-]+(?:[.\\/][\w-]+)+|[a-zA-Z]+-\w*\d\w*)(?!\w)"
)
_GROUP_COMMA = re.compile(r"(?<=\d),(?=\d)")
_DATE_T = re.compile(r"(?<=\d)T(?=\d)")
_PIECE = re.compile(r"[^A-Za-z0-9_.:]+")
_COLON = re.compile(r"[^A-Za-z0-9_.]+")


def _plain_cell(text: object) -> str:
    """One cell as compared: lowercase, thousands commas gone, an ISO date's T a space."""
    return _GROUP_COMMA.sub("", _DATE_T.sub(" ", str(text))).lower()


def _pieces(value: str, pattern: re.Pattern[str] = _PIECE) -> list[str]:
    """The value's parts a row could show in different cells; empty when a part proves nothing."""
    parts = list(dict.fromkeys(part.strip("._-:") for part in pattern.split(value)))
    parts = [part for part in parts if len(part) > 1]
    if len(parts) < 2 or not any(not part.isdigit() for part in parts):
        return []
    return parts


@lru_cache(maxsize=4096)
def _pattern(token: str) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)" + re.escape(token) + r"(?!\w)")


def _shown_in(whole: str, cells: list[str]) -> bool:
    """Whether a plain value is one plain cell or every part of it is across that row's cells."""
    if any(_pattern(whole).search(cell) for cell in cells):
        return True
    for pattern in (_PIECE, _COLON):
        parts = _pieces(whole, pattern)
        if parts and all(any(_pattern(part).search(cell) for cell in cells) for part in parts):
            return True
    return False


def holds(value: str, texts: list[str]) -> bool:
    """Whether one row (its cells) or one query shows this literal: whole, or every part together."""
    return _shown_in(_plain_cell(value), [_plain_cell(text) for text in texts])


def values_in(report: str) -> list[str]:
    """The literals a report asks the check to find in shown rows."""
    return list(dict.fromkeys(m[1] or m[2] for m in _VALUE.finditer(_REF.sub("", report))))


def check_values(report: str, results: list[Record]) -> dict[str, list[Record]]:
    """Map report literals to the numbered rows the model was shown, and whose rows they are."""
    rows: list[tuple[Record, list[list[str]], str]] = []
    for r in results:
        shown = r["answer"]["rows"][: r.get("shown", len(r["answer"]["rows"]))]
        cells = [[_plain_cell(cell) for cell in row] for row in shown]
        rows.append((r, cells, "\x00".join(cell for row in cells for cell in row)))

    def shows(whole: str, shown: list[list[str]], text: str) -> bool:
        if _pattern(whole).search(text):
            return True
        parts = [part for pattern in (_PIECE, _COLON) for part in _pieces(whole, pattern)]
        if not parts or not all(_pattern(part).search(text) for part in parts):
            return False
        return any(_shown_in(whole, row) for row in shown)

    checks: dict[str, list[Record]] = {}
    for value in values_in(report):
        whole = _plain_cell(value)
        checks[value] = sorted(
            (
                {"number": r["number"], "session": r.get("session")}
                for r, shown, text in rows
                if shows(whole, shown, text)
            ),
            key=lambda found: (found["number"], found.get("session") or 0),
        )
    return checks


def quote(text: str) -> str:
    """Prefix every line, so no model prose or event value can start a line of its own."""
    return "\n".join("| " + line for line in str(text).splitlines()) or "| "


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
    state = str(answer.get("state") or "")
    if problem and not rows:
        text = " ".join(str(problem).split())
        label = text if state else f"query failed: {text}"
        return f"[R{number}] {label}"
    shown = int(entry.get("shown", 0))
    begin = shown if start is None else max(0, min(start - 1, len(rows)))
    end, lines = _page(rows, begin)
    if begin <= shown:
        entry["shown"] = max(shown, end)
    facts: list[str] = []
    if state:
        facts.append(f"state={state}")
    if answer.get("control_count") is not None:
        facts.append(f"control={answer['control_count']}")
    facts.append(f"{len(rows)} rows returned")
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


_PAGE_LINES = 20
_PAGE_UNCHALLENGED = 60  # a case beyond the limit must stay visible by finding
_PAGE_ROWS = 24


def _rests(numbers: list[int]) -> str:
    """The rows a case rests on, with the count when a case's union runs long."""
    if len(numbers) <= _PAGE_ROWS:
        return _rows(numbers)
    return f"{_rows(numbers[:_PAGE_ROWS])} and {len(numbers) - _PAGE_ROWS} more"


def _plain(text: Any) -> str:
    """One short written value on one line, so it cannot start a line of its own."""
    return " ".join(str(text).split())


def _fenced(text: Any, indent: str = "") -> str:
    """A written field: its first line inline, every later line prefixed so it cannot start framing."""
    lines = str(text).splitlines() or [""]
    return lines[0] + "".join(f"\n{indent}| {line}" for line in lines[1:])


def _rows(numbers: list[int]) -> str:
    return ", ".join(f"R{number}" for number in numbers) or "no rows"


def _numbers(numbers: list[int]) -> str:
    return ", ".join(str(number) for number in numbers) or "none"


def _story_lines(verdict: Record) -> list[str]:
    """Each step of a case's story, and what the challengers found of it."""
    lines: list[str] = []
    for step in verdict.get("steps") or []:
        told = " ".join(str(step[key]) for key in ("when", "where") if step.get(key))
        what = f"{told}: {step['what']}" if told else str(step["what"])
        lines.append(
            f"   Step {step['step']}: {_plain(what)} — "
            f"{step['support']} support, {step['contradict']} contradict, {step['open']} open, "
            f"{step['untouched']} unchecked; rows {_rows(step.get('results') or [])}."
        )
    return lines


def _same_model_line(record: Record) -> str:
    """One plain line as soon as an answering challenger was the investigator's own model."""
    challengers = [
        session for session in record.get("sessions") or [] if session.get("role") == "challenge"
    ]
    model = record.get("model")
    answered = [session for session in challengers if session.get("model")]
    same = [session for session in answered if session["model"] == model]
    if not model or not same:
        return ""
    if len(same) == len(challengers):
        if len(challengers) == 1:
            return (
                f"The only challenger answered as {_plain(model)}, the investigator's own model: "
                "one model's reading, not an independent check."
            )
        return (
            f"All {len(challengers)} challengers answered as {_plain(model)}, the investigator's "
            f"own model: one model's reading, checked {len(challengers)} times."
        )
    return (
        f"{len(same)} of {len(answered)} answering challengers answered as {_plain(model)}, the "
        "investigator's own model: that part of the check is one model's reading."
    )


def _receipt_line(record: Record) -> str:
    if not any(key in record for key in ("code", "engine", "seat_settings")):
        return ""
    code = record.get("code") or "not recorded"
    engine = record.get("engine") or "unknown"
    settings = json.dumps(record.get("seat_settings") or {}, sort_keys=True, separators=(",", ":"))
    return f"Run receipt: code {code}; engine {engine}; seat settings {settings}."


def _broken_steps(verdict: Record) -> list[int]:
    """Steps of an ordinary claim where counted rows contradict more than they support."""
    return [
        int(step["step"])
        for step in verdict.get("steps") or []
        if step["contradict"] > step["support"]
    ]


def _ordinary_act(verdict: Record) -> str:
    """Why a hostile majority acts on an ordinary claim: name each step the rows broke."""
    vote = f"{verdict['hostile']} of {verdict['challengers']} challengers cited rows for hostile"
    broken = _broken_steps(verdict)
    if not broken:
        return vote
    names = f"steps {', '.join(map(str, broken))}" if len(broken) > 1 else f"step {broken[0]}"
    which = "them" if len(broken) > 1 else "it"
    return (
        f"{vote}, and {names} of this ordinary claim broke: counted rows contradict {which} "
        f"more than they support {which}"
    )


def _ordinary_unbroken(verdict: Record) -> str:
    """Why a hostile majority on an ordinary claim still goes to a person: no step broke."""
    return (
        f"{verdict['hostile']} of {verdict['challengers']} challengers cited rows for hostile "
        "on an ordinary claim, but no step broke: counted rows do not contradict any step "
        "more than they support it, so a person must decide"
    )


def _blocked_count(verdict: Record) -> str:
    """Why a majority still goes to a person, naming the steps that blocked it."""
    listed = [int(step) for step in verdict["blocked"]]
    names = f"steps {', '.join(map(str, listed))}" if len(listed) > 1 else f"step {listed[0]}"
    if verdict["ordinary"] > verdict["challengers"] // 2:
        return (
            f"{verdict['ordinary']} of {verdict['challengers']} challengers cited rows for ordinary, "
            f"but {names} blocked it: no counted challenger supported each listed step, or "
            f"counted rows contradict one, so a person must decide"
        )
    which = f"{names} are" if len(listed) > 1 else f"{names} is"
    return (
        f"{verdict['hostile']} of {verdict['challengers']} challengers cited rows for hostile, "
        f"but {which} contradicted or left unsupported, which is more than half of the "
        "story, so a person must decide"
    )


def _case_head(verdict: Record) -> str:
    """How the challengers landed, counted; never a score and never the lead's view."""
    if verdict["where"] == "act":
        counted = (
            _ordinary_act(verdict)
            if verdict.get("says") == "ordinary"
            else (
                f"{verdict['hostile']} of {verdict['challengers']} challengers cited rows for hostile"
            )
        )
    elif verdict["where"] == "ordinary":
        counted = (
            f"{verdict['ordinary']} of {verdict['challengers']} challengers cited rows for ordinary"
        )
    elif verdict["where"] == "unchallenged":
        return f"not challenged ({verdict.get('why') or 'the stage is off'})"
    elif verdict["where"] == "context":
        return "claimed activity predates this window; retained as context"
    elif verdict.get("blocked"):
        counted = _blocked_count(verdict)
    elif verdict["challengers"] < 2:
        counted = "one challenger cannot settle a case; a person must"
    elif verdict["hostile"] and verdict["ordinary"]:
        counted = (
            f"challengers disagree: {verdict['hostile']} hostile, {verdict['ordinary']} ordinary"
        )
    elif (
        verdict.get("says") == "ordinary"
        and verdict["hostile"] > verdict["challengers"] // 2
        and not verdict["ordinary"]
    ):
        counted = _ordinary_unbroken(verdict)
    else:
        counted = (
            f"too little proof: {verdict['hostile']} hostile, {verdict['ordinary']} ordinary, "
            f"{verdict['cited_nothing']} undecided, citing no rows, or citing rows about "
            f"something else; {verdict['required']} would decide"
        )
    head = ("the lead called this ordinary; " if verdict.get("promoted") else "") + counted
    if verdict.get("unfinished"):
        head += (
            f"; the stage stopped after {verdict['finished']} of {verdict['challengers']} "
            "challengers finished"
        )
    return head


def _named_lines(verdict: Record, findings: dict[int, Record]) -> list[str]:
    """One short line for every finding a case names, so naming one cannot hide it."""
    lines: list[str] = []
    thin = set(verdict.get("thin") or [])
    for number in verdict.get("covers") or []:
        finding = findings.get(number)
        if finding is None:
            lines.append(f"Names finding {number}, which is not on the record.")
            continue
        flag = "; its own rows do not show its activity" if number in thin else ""
        lines.append(
            f"Names finding {number} ({_plain(finding.get('says'))}){flag}: "
            f"{_plain(finding.get('claim'))}"
        )
    return lines


def _withdrawn_line(verdict: Record) -> str:
    """What an amendment took back, named on the page."""
    parts: list[str] = []
    for item in verdict.get("withdrawn") or []:
        if "finding" in item:
            parts.append(f"finding {item['finding']}")
        elif "result" in item:
            parts.append(f"R{item['result']}")
        elif "step" in item:
            parts.append(f"step {item['step']}")
    return f"Taken back in an amendment: {', '.join(parts)}." if parts else ""


def _case_summary(verdict: Record) -> str:
    """One short first-page line in the case's own opening words, place and time."""
    statement = _plain(verdict.get("statement") or verdict.get("claim") or "")
    opening = statement[:177].rstrip() + ("…" if len(statement) > 177 else "")
    facts = verdict.get("facts") or {}
    where = _plain(facts.get("where") or "place not stated")
    when = _plain(facts.get("when") or "time not stated")
    return f"- Case {verdict['case']}: {opening} — {where}; {when}."


def _claim_lines(verdict: Record) -> list[str]:
    """Keep a case's opening statement first, followed by every complete correction."""
    statement = verdict.get("statement") or verdict.get("claim") or ""
    lines = [f"   Original statement: {_fenced(statement, '     ')}"]
    lines.extend(
        f"   Correction: {_fenced(correction, '     ')}"
        for correction in verdict.get("corrections") or []
    )
    if verdict.get("claim_cut"):
        lines.append("   The original statement was shortened when it was recorded.")
    if verdict.get("corrections_cut"):
        lines.append(
            f"   The {verdict['corrections_cut']} oldest correction(s) were omitted from this view."
        )
    return lines


def _wanted(verdict: Record, findings: dict[int, Record]) -> list[str]:
    """The detail below an act or decision line, in the order an analyst needs it."""
    rests = verdict.get("rests") or verdict["results"]
    lines = _claim_lines(verdict)
    lines.append(f"   Review: {_case_head(verdict)}.")
    lines += _story_lines(verdict)
    if verdict.get("open"):
        lines.append(f"   Not settled: {_fenced(verdict['open'], '     ')}")
    if verdict.get("covers"):
        lines.append(f"   Covers findings {_numbers(verdict['covers'])}.")
        lines.extend(f"   {line}" for line in _named_lines(verdict, findings))
    if line := _withdrawn_line(verdict):
        lines.append(f"   {line}")
    if verdict.get("thin"):
        lines.append(
            f"   Names findings {_numbers(verdict['thin'])} that its rows share nothing evidenced with."
        )
    if verdict.get("buried"):
        lines.append(f"   Calls hostile findings {_numbers(verdict['buried'])} ordinary.")
    if verdict.get("unsupported"):
        missed = ", ".join(f"`{_plain(value)}`" for value in verdict["unsupported"][:5])
        lines.append(f"   Not found in the rows shown so far: {missed}.")
    if verdict.get("unshown"):
        missed = ", ".join(f"`{_plain(value)}`" for value in verdict["unshown"][:5])
        lines.append(f"   Its own rows do not show: {missed}.")
    lines.append(f"   Rows: {_rests(rests)}.")
    return lines


def _case_details(title: str, chosen: list[Record], by_number: dict[int, Record]) -> list[str]:
    """Full case details after the compact action and decision lists."""
    sections = [f"# {title} ({len(chosen)})"]
    for verdict in chosen:
        sections.append(f"## Case {verdict['case']}")
        sections.extend(_wanted(verdict, by_number))
    return sections


def _step_words(steps: list[Record]) -> str:
    """One line of per-step counts, for the cases the page does not give a block."""
    return "; ".join(
        f"step {step['step']} {step['support']} support, {step['contradict']} contradict, "
        f"{step['open']} open"
        for step in steps
    )


def _one_line(verdict: Record, findings: dict[int, Record]) -> str:
    missed = verdict.get("unshown") or []
    note = (
        "; its own rows do not show " + ", ".join(f"`{_plain(value)}`" for value in missed[:5])
        if missed
        else ""
    )
    if verdict.get("covers"):
        note += f"; covers findings {_numbers(verdict['covers'])}"
    if verdict.get("steps"):
        note += f"; {_step_words(verdict['steps'])}"
    if verdict.get("thin"):
        note += (
            f"; names findings {_numbers(verdict['thin'])} whose activity its own rows do not show"
        )
    if verdict.get("buried"):
        note += f"; calls hostile findings {_numbers(verdict['buried'])} ordinary"
    rests = verdict.get("rests") or verdict["results"]
    under = [f"\n   {line}" for line in _named_lines(verdict, findings)]
    if line := _withdrawn_line(verdict):
        under.append(f"\n   {line}")
    return (
        f"{_case_summary(verdict)} — {_case_head(verdict)}; "
        f"the case rests on {_rests(rests)}{note}." + "".join(under)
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
        if session.get("no_notes"):
            lines.append(
                f"  {part} ended without notes: the lead had only the list of its questions, so "
                "what it saw may be missing above."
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


def _no_finding_sessions(record: Record) -> list[str]:
    """Hunters and follow-ups that finished without handing in a finding."""
    made = {finding.get("session") for finding in record.get("findings") or []}
    lines: list[str] = []
    for session in record.get("sessions") or []:
        if session.get("role") not in ("investigate", "follow"):
            continue
        if session.get("terminal") != "handoff" or session.get("status") != "done":
            continue
        if session["slot"] in made:
            continue
        if session["role"] == "investigate":
            label = f"part {session['part']}" if session.get("part") else "the hunter"
        else:
            label = f"follow-up {session['slot']}"
        what = (
            "ended without notes and handed in no finding"
            if session.get("no_notes")
            else "handed in no finding"
        )
        lines.append(
            f"- {label} (session {session['slot']}) {what}: only what its notes say could be "
            "followed up."
        )
    return lines


def _notes_followed(record: Record) -> list[str]:
    """Parts followed from their unproven notes rather than from a finding."""
    return [
        f"- part {session.get('part')}: follow-up session {session['slot']} was given that "
        "part's unproven notes."
        for session in record.get("sessions") or []
        if session.get("role") == "follow" and session.get("notes_from") is not None
    ]


def _in_words(finding: Record, why: list[str]) -> list[str]:
    """One finding on the first page: what it says, and why it is listed."""
    part = f"part {finding['part']}" if finding.get("part") else "the lead"
    return [
        f"{finding['number']}. {_fenced(finding['claim'], '   ')}",
        f"   Handed in as {_plain(finding['says'])} by {part}; rests on "
        f"{_rows(finding.get('results') or [])}; {'; '.join(why)}.",
    ]


def _findings_page(record: Record) -> list[str]:
    """Every finding no case covers, and every follow-up a limit skipped: what a person decides."""
    from . import loop  # noqa: PLC0415 -- loop imports this module

    findings = record.get("findings") or []
    owed, called_findings = loop.uncovered(record)
    open_numbers = {finding["number"] for finding in owed}
    ordinary_open = {finding["number"] for finding in called_findings}
    ordinary_cases = {
        number: case.get("number", case.get("case"))
        for case in [*(record.get("cases") or []), *(record.get("verdicts") or [])]
        if case.get("says") == "ordinary"
        for number in case.get("buried") or []
    }
    covered = {
        number for case in record.get("cases") or [] for number in case.get("findings") or []
    }
    lines: list[str] = []
    for finding in findings:
        if finding.get("number") in ordinary_open:
            why = ["called ordinary; no case covers it"]
        elif finding.get("number") in ordinary_cases:
            why = [
                f"hostile finding covered by case {ordinary_cases[finding['number']]}, "
                "which calls it ordinary"
            ]
        elif finding.get("number") in open_numbers:
            why = ["no case covers it"]
        else:
            continue
        if finding.get("not_followed"):
            why.append(_plain(finding["not_followed"]))
        lines += _in_words(finding, why)
    skipped = sum(
        bool(finding.get("not_followed")) and finding.get("number") in covered
        for finding in findings
    )
    named = _no_finding_sessions(record)
    followed_notes = _notes_followed(record)
    if not lines and not named and not followed_notes and not skipped:
        return []
    page: list[str] = []
    if followed_notes:
        page += [f"# Parts followed from notes ({len(followed_notes)})", *followed_notes, ""]
    if lines:
        page += [f"# Findings a person must decide ({len(lines) // 2})", *lines, ""]
    if skipped:
        page.append(f"- Follow-up was skipped for {skipped} findings already covered by a case.")
    if named:
        page += [f"# Sessions that handed in no finding ({len(named)})", *named, ""]
    return page


def _verdict_section(
    where: str, title: str, chosen: list[Record], by_number: dict[int, Record]
) -> list[str]:
    """One heading's cases, with every named finding still visible."""
    sections = [f"# {title} ({len(chosen)})"]
    kept = chosen[: _PAGE_UNCHALLENGED if where == "unchallenged" else _PAGE_LINES]
    sections.extend(_one_line(verdict, by_number) for verdict in kept)
    if len(chosen) > len(kept):
        sections.append(f"- and {len(chosen) - len(kept)} more of this kind.")
        for verdict in chosen[len(kept) :]:
            sections.append(f"- case {verdict['case']} (not shown in full above) names:")
            sections.extend(f"   {line}" for line in _named_lines(verdict, by_number))
    return sections


def _nothing_section(record: Record, by_number: dict[int, Record]) -> list[str]:
    """The page when no verdicts and no findings exist: the cases, and what each names."""
    sections = [
        "# No cases" if not record.get("cases") else "# Cases handed in, not tested",
        (
            "The lead handed in no cases of its own."
            if not record.get("cases")
            else "The lead's cases have not been tested yet; nothing here is a finding."
        ),
    ]
    for case in record.get("cases") or []:
        sections.extend(
            f"   {line}" for line in _named_lines({"covers": case.get("findings") or []}, by_number)
        )
    sections.append("")
    return sections


_PERSON_CLAIM = 240
_PERSON_SHOWN = 6


def _clip_claim(text: object, limit: int = _PERSON_CLAIM) -> str:
    plain = _plain(text)
    if len(plain) <= limit:
        return plain
    return plain[: limit - 1].rstrip() + "…"


def _finding_unshown(finding: Record) -> list[str]:
    checks = finding.get("checks") or {}
    if not isinstance(checks, dict):
        return []
    missing = [str(value) for value, found in checks.items() if not found]
    missing.sort(key=lambda value: (not any(ch.isdigit() for ch in value), -len(value)))
    return missing[:3]


def _open_steps(verdict: Record) -> str:
    opened = [step for step in verdict.get("steps") or [] if int(step.get("open") or 0) > 0]
    if not opened:
        return ""
    return f"{len(opened)} step{'s' if len(opened) != 1 else ''} left open."


def _unshown_note(values: list[Any]) -> str:
    if not values:
        return ""
    named = ", ".join(f"`{_plain(value)}`" for value in values[:3])
    return f" The write-up names {named}, which its own rows do not show."


def _sure_case(verdict: Record) -> str:
    line = f"Case {verdict['case']}: {_case_head(verdict)}."
    if extra := _open_steps(verdict):
        line += f" {extra}"
    line += _unshown_note(list(verdict.get("unshown") or [])[:3])
    if verdict.get("open"):
        line += f" Not settled: {_clip_claim(verdict['open'], 180)}"
    return line


def _person_case(verdict: Record, limit: int = _PERSON_CLAIM) -> list[str]:
    statement = verdict.get("statement") or verdict.get("claim") or ""
    facts = verdict.get("facts") or {}
    where = _plain(facts.get("where") or verdict.get("where") or "place not stated")
    when = _plain(facts.get("when") or verdict.get("when") or "time not stated")
    number = verdict.get("case", verdict.get("number"))
    return [
        f"- Case {number}: {_clip_claim(statement, limit)}",
        f"  {where}; {when}.",
    ]


def _person_finding(finding: Record, limit: int = _PERSON_CLAIM) -> list[str]:
    lines = [
        f"- Finding {finding['number']}, called {_plain(finding.get('says'))}: "
        f"{_clip_claim(finding.get('claim'), limit)}"
    ]
    if note := _unshown_note(_finding_unshown(finding)):
        lines.append(f"  {note.strip()}")
    return lines


def _person_next(
    action: list[Record], decisions: list[Record], uncovered: list[Record], pending: bool
) -> str:
    if pending:
        return "This run has not finished its review. Ask to continue it, or ask about a finding."
    if action:
        return (
            "These cases were marked to act on. You still decide. "
            "Ask for a case number to see the rows behind it."
        )
    if decisions or uncovered:
        return (
            "A person still needs to decide the items above. "
            "Ask about one of them, or ask to see the rows."
        )
    return (
        "Nothing was marked to act on. Ask to see the rows behind this, "
        "or ask about anything left unsettled."
    )


def _person_found(
    record: Record, shown_cases: list[Record], ordinary: list[Record], uncovered: list[Record]
) -> list[str]:
    lines = ["What was found"]
    pending_cases = [] if record.get("verdicts") else list(record.get("cases") or [])
    listed = shown_cases or ordinary or pending_cases
    case_limit = 900 if len(listed) == 1 else _PERSON_CLAIM
    for item in listed[:_PERSON_SHOWN]:
        lines.extend(_person_case(item, case_limit))
    if len(listed) > _PERSON_SHOWN:
        lines.append(f"- and {len(listed) - _PERSON_SHOWN} more cases.")
    findings = uncovered
    if not record.get("verdicts"):
        rank = {"hostile": 0, "unsettled": 1, "ordinary": 2}
        findings = sorted(
            record.get("findings") or [],
            key=lambda finding: (rank.get(str(finding.get("says")), 3), finding.get("number") or 0),
        )
    if findings:
        lines.append("Findings:" if not record.get("verdicts") else "Findings no case covers:")
        finding_limit = 700 if len(findings) == 1 else _PERSON_CLAIM
        for finding in findings[:_PERSON_SHOWN]:
            lines.extend(_person_finding(finding, finding_limit))
        if len(findings) > _PERSON_SHOWN:
            lines.append(f"- and {len(findings) - _PERSON_SHOWN} more findings.")
    if not listed and not findings:
        lines.append("No case and no finding was handed in.")
    return lines


def _person_coverage(record: Record, view: Record | None) -> list[str]:
    lines = ["What was not looked at"]
    looked = _not_looked_at(view or {})
    lines.extend(looked[:8] or ["- Coverage was not recorded."])
    if len(looked) > 8:
        lines.append(f"- and {len(looked) - 8} more coverage lines.")
    if record.get("unknown_references"):
        lines.append(
            "- The report cites result numbers that do not exist: "
            f"{_rows(sorted(record['unknown_references']))}."
        )
    return lines


def person_page(record: Record, view: Record | None = None) -> str:
    """What the person who asked reads: what was found, how sure, gaps, and what to ask."""
    from . import loop  # noqa: PLC0415 -- loop imports this module

    verdicts = record.get("verdicts") or []
    action = [verdict for verdict in verdicts if verdict["where"] == "act"]
    ordinary = [verdict for verdict in verdicts if verdict["where"] == "ordinary"]
    context = [verdict for verdict in verdicts if verdict["where"] == "context"]
    settled = ("act", "ordinary", "context")
    # An unreviewed case, or a placement this page does not know, is a person's to decide.
    decisions = [verdict for verdict in verdicts if verdict["where"] not in settled]
    owed, called = loop.uncovered(record)
    numbers = {number for verdict in verdicts for number in verdict.get("buried") or []}
    buried = [item for item in record.get("findings") or [] if item.get("number") in numbers]
    open_findings = len(owed) + len(buried)
    uncovered = [*owed, *called]
    shown_cases = [*action, *decisions]
    pending = not verdicts and bool(record.get("cases") or record.get("findings"))
    if pending:
        headline = (
            f"Cases handed in: {len(record.get('cases') or [])}. "
            f"Findings handed in: {len(record.get('findings') or [])}. "
            "None has been reviewed yet."
        )
    else:
        headline = (
            f"{len(action)} case{'s' if len(action) != 1 else ''} to act on, "
            f"{len(decisions)} decision{'s' if len(decisions) != 1 else ''} wanted, "
            f"{len(ordinary)} examined as ordinary"
            + (f", {len(context)} kept as historical context" if context else "")
            + "."
            + (f" Findings a person must settle: {open_findings}." if open_findings else "")
        )
    sections = [
        headline,
        "",
        *_person_found(record, shown_cases, ordinary or context, uncovered),
        *(
            [
                "Called hostile when found, then ordinary in a case; a person must decide:",
                *(line for finding in buried for line in _person_finding(finding)),
            ]
            if buried
            else []
        ),
        "",
        "How sure",
    ]
    if line := _same_model_line(record):
        sections.append(line)
    sure_for = shown_cases or ordinary or context
    sections.extend(_sure_case(verdict) for verdict in sure_for[:_PERSON_SHOWN])
    if pending:
        sections.append("These cases and findings have not been challenged yet.")
    elif not sure_for:
        sections.append("There is no challenged case to measure certainty against.")
    sections.extend(["", *_person_coverage(record, view), "", "What to ask next"])
    sections.append(
        _person_next(
            action, decisions, buried or uncovered or record.get("findings") or [], pending
        )
    )
    sections.extend(
        [
            "",
            "To check",
            "The receipt, model settings, and numbered rows stay on the stored run. "
            "Ask for a cited row by number to check a claim.",
        ]
    )
    return "\n".join(sections).strip() + "\n"


def front_page(record: Record, view: Record | None = None) -> str:
    """What the analyst reads first; the lead's full report and its rows stay behind it."""
    verdicts = record.get("verdicts") or []
    findings = _findings_page(record)
    by_number = {finding["number"]: finding for finding in record.get("findings") or []}
    sections: list[str] = []
    action = [verdict for verdict in verdicts if verdict["where"] == "act"]
    decisions = [verdict for verdict in verdicts if verdict["where"] == "decide"]
    if action:
        sections.extend([f"# Cases to act on ({len(action)})", *map(_case_summary, action), ""])
    if decisions:
        sections.extend(
            [f"# Decisions wanted ({len(decisions)})", *map(_case_summary, decisions), ""]
        )
    if action:
        sections.extend(_case_details("Case details: act", action, by_number))
        sections.append("")
    if decisions:
        sections.extend(_case_details("Case details: decide", decisions, by_number))
        sections.append("")
    if findings:
        sections.extend(findings)
        sections.append("")
    for where, title in (
        ("context", "Historical context only"),
        ("ordinary", "Examined and ordinary"),
        ("unchallenged", "Not challenged"),
    ):
        chosen = [verdict for verdict in verdicts if verdict["where"] == where]
        if chosen:
            sections.extend(_verdict_section(where, title, chosen, by_number))
            sections.append("")
    if not verdicts and not findings:
        sections.extend(_nothing_section(record, by_number))
    sections.append("# Not looked at")
    sections.extend(_not_looked_at(view or {}))
    if record.get("unknown_references"):
        sections.append(
            f"- The report cites result numbers that do not exist: "
            f"{_rows(sorted(record['unknown_references']))}."
        )
    if line := _same_model_line(record):
        sections.extend(["", line])
    if line := _receipt_line(record):
        sections.extend(["", line])
    return "\n".join(sections).strip() + "\n"
