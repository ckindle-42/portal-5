"""Inline earliest= and latest= in a Splunk search: where they are live, every documented form, removal."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .spl_guard import _UnbalancedError, visible

#: Commands whose own text carries time modifiers: the base search, `search` and `tstats`.
_LIVE_COMMANDS = frozenset({"", "search", "tstats"})
_QUOTES = "\"'"
_UNIT_SECONDS = {
    "s": 1.0,
    "m": 60.0,
    "h": 3_600.0,
    "d": 86_400.0,
    "w": 604_800.0,
    "mon": 30 * 86_400.0,
    "q": 90 * 86_400.0,
    "y": 365 * 86_400.0,
}
_TOKEN = re.compile(
    r"""(?P<quote>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
    r"""|(?<![\w.])(?:_index_)?(?P<name>earliest|latest)\s*=\s*(?P<value>"[^"]*"|[^\s()\[\]|,"']+)""",
    re.IGNORECASE,
)
_RELATIVE = re.compile(
    r"^(?P<sign>[+-]?)(?P<count>\d+(?:\.\d+)?)(?P<unit>mon|m|s|h|d|w|q|y)"
    r"(?:@(?P<snap>mon|w[0-6]?|s|m|h|d|q|y))?$",
    re.IGNORECASE,
)
_SNAP = re.compile(r"^@(?P<snap>mon|w[0-6]?|s|m|h|d|q|y)$", re.IGNORECASE)
_EPOCH = re.compile(r"^\d+(?:\.\d+)?$")
_ISO = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.(\d{1,6}))?"
    r"(Z|[+-]\d{2}:?\d{2})?)?$",
    re.IGNORECASE,
)
_US = re.compile(
    r"^(\d{1,2})/(\d{1,2})/(\d{4})(?:[ T:](\d{1,2}):(\d{2})(?::(\d{2}))?(?:[.:](\d{1,3}))?)?$"
)
_EMPTY_GROUP = re.compile(r"\(\s*\)")


def _stamp(at: float) -> str:
    return datetime.fromtimestamp(at, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _after_quote(text: str, at: int, hi: int) -> int:
    """The index after the quoted region opening at ``at`` (or ``hi`` when it never closes)."""
    quote, at = text[at], at + 1
    while at < hi:
        if text[at] == "\\":
            at += 2
            continue
        if text[at] == quote:
            return at + 1
        at += 1
    return hi


def _bracket(text: str, at: int, hi: int) -> tuple[int, int, int]:
    """(start, end, after) of the subsearch opening at ``at``; ``end`` is its closing bracket."""
    depth, scan = 0, at
    while scan < hi:
        char = text[scan]
        if char in _QUOTES:
            scan = _after_quote(text, scan, hi)
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return at + 1, scan, scan + 1
        scan += 1
    return at + 1, hi, hi


def _word(text: str, at: int, hi: int) -> str:
    while at < hi and text[at].isspace():
        at += 1
    end = at
    while end < hi and (text[end].isalnum() or text[end] == "_"):
        end += 1
    return text[at:end].lower()


def _live(text: str, lo: int, hi: int) -> list[tuple[int, int]]:
    """Spans of ``text[lo:hi]`` where Splunk reads earliest=/latest= as time modifiers."""
    spans: list[tuple[int, int]] = []
    start, command, at = lo, "", lo
    while at < hi:
        char = text[at]
        if char in _QUOTES:
            at = _after_quote(text, at, hi)
            continue
        if char == "[":
            inner_start, inner_end, at = _bracket(text, at, hi)
            spans += _live(text, inner_start, inner_end)
            continue
        if char == "|":
            if command in _LIVE_COMMANDS:
                spans.append((start, at))
            start = at + 1
            command = _word(text, start, hi)
            at = start
            continue
        at += 1
    if command in _LIVE_COMMANDS:
        spans.append((start, hi))
    return spans


def _found(text: str) -> list[re.Match[str]]:
    """The time modifiers Splunk would read, in text order; a quoted literal is not one."""
    matches: list[re.Match[str]] = []
    for lo, hi in _live(text, 0, len(text)):
        matches += [match for match in _TOKEN.finditer(text, lo, hi) if match.group("name")]
    return sorted(matches, key=lambda match: match.start())


def _snapped(at: float, unit: str) -> float:
    """The start of the ``unit`` holding ``at``: Splunk's @d, @w0, @mon."""
    moment = datetime.fromtimestamp(at, tz=UTC)
    if unit == "s":
        return float(int(at))
    if unit == "m":
        return moment.replace(second=0, microsecond=0).timestamp()
    if unit == "h":
        return moment.replace(minute=0, second=0, microsecond=0).timestamp()
    if unit == "d":
        return moment.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    if unit.startswith("w"):
        day = int(unit[1:]) if len(unit) > 1 else 0
        midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
        return (midnight - timedelta(days=((midnight.weekday() + 1) % 7 - day) % 7)).timestamp()
    if unit == "mon":
        return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    if unit == "q":
        first = (moment.month - 1) // 3 * 3 + 1
        return moment.replace(
            month=first, day=1, hour=0, minute=0, second=0, microsecond=0
        ).timestamp()
    return moment.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


def _relative(text: str, now: float) -> float | None:
    snap = _SNAP.match(text)
    if snap:
        return _snapped(now, snap.group("snap").lower())
    match = _RELATIVE.match(text)
    if not match:
        return None
    sign = -1.0 if match.group("sign") == "-" else 1.0
    at = now + sign * float(match.group("count")) * _UNIT_SECONDS[match.group("unit").lower()]
    unit = match.group("snap")
    return _snapped(at, unit.lower()) if unit else at


def _stamp_parts(
    year: str,
    month: str,
    day: str,
    hour: str | None,
    minute: str | None,
    second: str | None,
    fraction: str | None,
    zone: str | None,
) -> float | None:
    micro = int(float(f"0.{fraction}") * 1_000_000) if fraction else 0
    try:
        moment = datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
            micro,
            tzinfo=UTC,
        )
    except ValueError:
        return None
    if zone and zone.upper() != "Z":
        sign = -1 if zone[0] == "-" else 1
        digits = zone[1:].replace(":", "")
        moment -= sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return moment.timestamp()


def _absolute(text: str) -> float | None:
    """A written date, with no zone read as UTC: 2018-08-20T10:00:00-07:00, 08/20/2018:10:00:00."""
    iso = _ISO.match(text)
    if iso:
        return _stamp_parts(*iso.groups())
    us = _US.match(text)
    if us:
        month, day, year, hour, minute, second, millis = us.groups()
        return _stamp_parts(year, month, day, hour, minute, second, millis, None)
    return None


def parse(value: str, now: float) -> float | None:
    """One documented time-modifier value in epoch seconds, or ``None`` when it is not one."""
    text = value.strip().strip("\"'").strip()
    lowered = text.lower()
    if lowered in {"now", "rt"}:
        return now
    if lowered.startswith("rt"):
        return _relative(lowered[2:], now)
    if _EPOCH.match(text):
        return float(text)
    relative = _relative(lowered, now)
    return relative if relative is not None else _absolute(text)


@dataclass(frozen=True)
class Range:
    """The time range one search asks for, epoch seconds; ``None`` is a side it left to the source."""

    earliest: float | None = None
    latest: float | None = None
    unreadable: tuple[str, ...] = ()
    problem: str | None = None

    def clamped(self, floor: float, ceiling: float) -> tuple[float, float]:
        """What the search may read: the range it asked for, held inside ``floor .. ceiling``."""
        start = floor if self.earliest is None else min(max(self.earliest, floor), ceiling)
        end = ceiling if self.latest is None else max(min(self.latest, ceiling), floor)
        return start, end

    def narrowing(self, floor: float, ceiling: float) -> str | None:
        """What the model is told when its range could not be used as written."""
        if self.unreadable:
            return (
                f"{', '.join(self.unreadable)} could not be read as a time; the search read "
                f"{_stamp(floor)} .. {_stamp(ceiling)}."
            )
        if self.earliest is not None and self.latest is not None and self.earliest >= self.latest:
            return (
                f"The time range you asked for is empty; the search read "
                f"{_stamp(floor)} .. {_stamp(ceiling)}."
            )
        outside = (self.earliest is not None and self.earliest >= ceiling) or (
            self.latest is not None and self.latest <= floor
        )
        if outside:
            return (
                f"The time range you asked for lies outside this estate's events; the search read "
                f"{_stamp(floor)} .. {_stamp(ceiling)} instead."
            )
        asked: list[str] = []
        if self.earliest is not None and self.earliest < floor:
            asked.append(f"start {_stamp(self.earliest)} -> {_stamp(floor)}")
        if self.latest is not None and self.latest > ceiling:
            asked.append(f"end {_stamp(self.latest)} -> {_stamp(ceiling)}")
        if not asked:
            return None
        return (
            f"The time range was narrowed ({'; '.join(asked)}): this source reads "
            f"{_stamp(floor)} .. {_stamp(ceiling)}."
        )


def split(text: str, now: float) -> tuple[str, Range]:
    """The search with its inline time modifiers blanked out, and the range they ask for."""
    found = _found(text)
    if not found:
        return text, Range()
    out = list(text)
    earliest: float | None = None
    latest: float | None = None
    unreadable: list[str] = []
    for match in found:
        out[match.start() : match.end()] = " " * (match.end() - match.start())
        name, value = match.group("name").lower(), match.group("value").strip("\"'").strip()
        epoch = parse(value, now)
        if epoch is None:
            unreadable.append(f"{name}={value}")
        elif name == "earliest":
            earliest = epoch if earliest is None else max(earliest, epoch)
        else:
            latest = epoch if latest is None else min(latest, epoch)
    search = "".join(out)
    return search, Range(earliest, latest, tuple(unreadable), _grouped(search))


def _grouped(search: str) -> str | None:
    """Refuse an empty `()` left by a grouped time modifier, not a quoted literal."""
    try:
        shown = visible(search)
    except _UnbalancedError:
        return None
    if not _EMPTY_GROUP.search(shown):
        return None
    return (
        "time ranges grouped in parentheses are not supported: this source holds one range, "
        "so ask for one time range and filter `_time` for more"
    )
