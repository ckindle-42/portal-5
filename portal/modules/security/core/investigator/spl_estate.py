"""The estate counted and divided: census text that fits one message, and hosts grouped into parts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol

from .evidence import Window
from .grouping import Part, group_hosts

DAY = 86_400.0
#: The most a census may spend of the first message, on any estate.
CENSUS_CHARS = 12_000
CENSUS_INDEX_CHARS = 2_600
CENSUS_HISTORY_CHARS = 1_300
CENSUS_ROWS = 20_000
PART_HOSTS = 200
PART_SOURCES = 60
_CLIP_NOTE = (
    "The census reached its {budget:,}-character budget; list one index in full with "
    "`| tstats count where index=X by sourcetype` (or `by host`)."
)


class Answer(Protocol):
    """What a census reads of one answer: the rows, and why it is not the whole answer."""

    @property
    def rows(self) -> Sequence[Mapping[str, Any]]: ...

    @property
    def problem(self) -> str | None: ...


def _stamp(at: float) -> str:
    return datetime.fromtimestamp(at, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def count(value: Any) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _tally(answer: Answer) -> dict[tuple[str, str], int]:
    """(index, sourcetype or host) -> events, from a `| tstats count ... by index <name>` answer."""
    out: dict[tuple[str, str], int] = {}
    for row in answer.rows:
        key = (str(row.get("index", "")), str(row.get("sourcetype", row.get("host", ""))))
        if all(key):
            out[key] = out.get(key, 0) + (count(row.get("count")) or 0)
    return out


def _sums(tally: Mapping[tuple[str, str], int]) -> dict[str, int]:
    out: dict[str, int] = {}
    for (index, _name), events in tally.items():
        out[index] = out.get(index, 0) + events
    return out


def _head(window: Window, earliest: float) -> str:
    days = (window.start - earliest) / DAY
    return (
        f"Estate census. Raw-event lookback floor in force: {days:.1f} days before the window. "
        f"Searchable range {_stamp(earliest)} .. {_stamp(window.end)} = the window "
        f"{_stamp(window.start)} .. {_stamp(window.end)} plus {days:.1f} days of history before it "
        f"(epoch {earliest:.0f} .. {window.end:.0f}). Later events are not visible."
    )


def _index_lines(before: Mapping[str, int], inside: Mapping[str, int]) -> list[str]:
    lines = ["Events per index: in the window | during the prior lookback"]
    order = before.keys() | inside.keys()
    lines += [
        f"  {index:<36} {inside.get(index, 0):>16,} | {before.get(index, 0):>13,}"
        for index in sorted(order, key=lambda name: (inside.get(name, 0), name))
    ]
    return lines


def _window_names(
    title: str,
    inside: Mapping[tuple[str, str], int],
) -> list[str]:
    """Name every value present in the window, with the least frequent names first."""
    groups: dict[str, list[tuple[str, int]]] = {}
    for (index, name), events in inside.items():
        groups.setdefault(index, []).append((name, events))
    lines = [f"{title} in the window, rarest first by event count:"]
    lines += [
        f"  {index}: "
        + ", ".join(name for name, _events in sorted(rows, key=lambda row: (row[1], row[0])))
        for index, rows in sorted(groups.items())
    ]
    return lines


def _history_lines(
    title: str,
    field: str,
    before: Mapping[tuple[str, str], int],
    inside: Mapping[tuple[str, str], int],
) -> list[str]:
    """One line per index for names only seen before the window, with the command that lists them."""
    rest: dict[str, list[int]] = {}
    for (index, name), events in before.items():
        if (index, name) not in inside:
            entry = rest.setdefault(index, [0, 0])
            entry[0] += 1
            entry[1] += events
    if not rest:
        return []
    lines = [
        f"{title} only seen before the window (list one index with "
        f"`| tstats count where index=X by {field}`):"
    ]
    lines += [
        f"  {index}: {names:,} name(s), {events:,} events before the window"
        for index, (names, events) in sorted(rest.items(), key=lambda item: (-item[1][1], item[0]))
    ]
    return lines


def _search_names(answer: Answer, tstats_names: set[str]) -> list[str]:
    """Sourcetype names the event path uses in the window that tstats does not report."""
    totals: dict[str, int] = {}
    for row in answer.rows:
        name = str(row.get("sourcetype", ""))
        if name and name not in tstats_names:
            events = count(row.get("count", row.get("totalCount", row.get("totalcount")))) or 0
            totals[name] = totals.get(name, 0) + events
    if not totals:
        return []
    return [
        "Sourcetype names used by the event search but absent from tstats, in the window, "
        "rarest first: "
        + ", ".join(
            name for name, _events in sorted(totals.items(), key=lambda row: (row[1], row[0]))
        )
    ]


def _take(lines: Sequence[str], budget: int) -> tuple[list[str], int]:
    """The leading lines that fit ``budget`` characters (at least the first), and the count left out."""
    kept: list[str] = []
    used = 0
    for line in lines:
        size = len(line) + 1
        if kept and used + size > budget:
            break
        kept.append(line)
        used += size
    return kept, len(lines) - len(kept)


def _fit(body: Sequence[str], tail: Sequence[str]) -> str:
    """The body in order up to the budget, then the notes that must never be cut."""
    note = _CLIP_NOTE.format(budget=CENSUS_CHARS)
    room = CENSUS_CHARS - sum(len(line) + 1 for line in tail) - len(note) - 2
    kept: list[str] = []
    used = 0
    for line in body:
        if kept and used + len(line) + 1 > room:
            break
        kept.append(line)
        used += len(line) + 1
    if len(kept) < len(body):
        kept.append(note)
    return "\n".join([*kept, *tail])


def census_text(window: Window, earliest: float, answers: Mapping[str, Answer]) -> str:
    """The bounded estate census contains only names and counts available by the window end."""
    types = {name: _tally(answers[name]) for name in ("types_before", "types_inside")}
    hosts = {name: _tally(answers[name]) for name in ("hosts_before", "hosts_inside")}
    before, inside = _sums(types["types_before"]), _sums(types["types_inside"])
    body = [
        _head(window, earliest),
        *_window_names("Sourcetypes", types["types_inside"]),
    ]
    names = answers.get("search_names")
    if names is not None:
        body += _search_names(names, {name for _index, name in types["types_inside"]})
    body += _window_names("Hosts", hosts["hosts_inside"])
    table, left_out = _take(_index_lines(before, inside), CENSUS_INDEX_CHARS)
    body += table
    if left_out:
        body.append(f"  ({left_out} more index line(s) did not fit)")
    for title, field, names_inside, names_before in (
        ("Sourcetypes", "sourcetype", types["types_inside"], types["types_before"]),
        ("Hosts", "host", hosts["hosts_inside"], hosts["hosts_before"]),
    ):
        history, left_out = _take(
            _history_lines(title, field, names_before, names_inside), CENSUS_HISTORY_CHARS
        )
        body += history
        if left_out:
            body.append(f"  ({left_out} more index line(s) did not fit)")
    tail = [
        f"  unavailable: {name}: {answer.problem}"
        for name, answer in answers.items()
        if answer.problem
    ]
    if any(len(answer.rows) >= CENSUS_ROWS for answer in answers.values()):
        tail.append(f"  a list reached the {CENSUS_ROWS:,}-row limit and is not complete")
    return _fit(body, tail)


def _profile(answer: Answer) -> dict[str, dict[str, int]]:
    """host -> sourcetype -> events in the window, from one ``| tstats ... by host sourcetype`` answer."""
    profile: dict[str, dict[str, int]] = {}
    for row in answer.rows:
        host, source = str(row.get("host", "")), str(row.get("sourcetype", ""))
        if host:
            counts = profile.setdefault(host, {})
            counts[source] = counts.get(source, 0) + (count(row.get("count")) or 0)
    return profile


def _part_text(group: Part, profile: Mapping[str, Mapping[str, int]], rank: int) -> str:
    totals: dict[str, int] = {}
    for host in group.hosts:
        for source, events in profile[host].items():
            totals[source] = totals.get(source, 0) + events
    shown = ", ".join(group.hosts[:PART_HOSTS])
    if len(group.hosts) > PART_HOSTS:
        shown += f" and {len(group.hosts) - PART_HOSTS} more"
    sources = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    hosts_word = "host" if len(group.hosts) == 1 else "hosts"
    lines = [
        f"Part {rank}: {len(group.hosts)} {hosts_word}, {group.events:,} events in the window",
        f"  hosts: {shown}",
        "  sourcetypes and events:",
        *(
            f"    {source or '(none)':<40} {events:>12,}"
            for source, events in sources[:PART_SOURCES]
        ),
    ]
    if len(sources) > PART_SOURCES:
        lines.append(f"    and {len(sources) - PART_SOURCES} more sourcetypes")
    return "\n".join(lines)


def parts(answer: Answer, most: int) -> tuple[str, ...]:
    """Hosts that log alike, at most ``most`` parts, each described in full with counts."""
    profile = _profile(answer)
    if not profile:
        return ("No host had an event in the window.",)
    groups = group_hosts(profile, most)
    described = [_part_text(group, profile, rank) for rank, group in enumerate(groups, 1)]
    if len(answer.rows) >= CENSUS_ROWS:
        described[-1] += (
            f"\nThe host/sourcetype list reached the {CENSUS_ROWS:,}-row limit; these parts cover "
            "what was listed."
        )
    return tuple(described)
