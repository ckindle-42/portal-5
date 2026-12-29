"""The date a compliance question is about, read from the user's own words."""

from __future__ import annotations

import calendar
import re
from datetime import UTC, date, datetime

_MONTHS = {
    name.lower(): number
    for table in (calendar.month_name, calendar.month_abbr)
    for number, name in enumerate(table)
    if name
} | {"sept": 9}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_AS_OF = re.compile(
    r"\b(?:as of|in (?:force|effect) (?:on|in|as of)|back in)\s+(?:the end of\s+)?(?:"
    r"(?P<iso>\d{4}-\d{1,2}-\d{1,2})"
    r"|(?P<us>\d{1,2}/\d{1,2}/\d{4})"
    rf"|(?P<month>{_MONTH})\b\.?(?:\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b)?,?\s+(?:of\s+)?(?P<year>\d{{4}})"
    r"|(?P<only>(?:19|20)\d{2})"
    r")(?![\w/-])",
    re.IGNORECASE,
)


def _span(match: re.Match[str]) -> tuple[date, date]:
    """First and last day the phrase names; ValueError when it is not a real date."""
    if match["iso"]:
        year, month, day = (int(part) for part in match["iso"].split("-"))
    elif match["us"]:
        month, day, year = (int(part) for part in match["us"].split("/"))
    elif match["only"]:
        year = int(match["only"])
        return date(year, 1, 1), date(year, 12, 31)
    else:
        year, month = int(match["year"]), _MONTHS[match["month"].lower()]
        if not match["day"]:
            return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
        day = int(match["day"])
    named = date(year, month, day)
    return named, named


def question_date(question: str) -> str:
    """``YYYY-MM-DD`` when the question names one date it is about, else ``""``.

    A month means its last day and a year its last. A phrase that includes today,
    an impossible date, or two different dates sends nothing: the ordinary
    present-day read is the safe answer to an unclear date.
    """
    today = datetime.now(UTC).date()
    found: set[str] = set()
    for match in _AS_OF.finditer(question):
        try:
            first, last = _span(match)
        except ValueError:
            return ""
        if first <= today <= last:
            return ""
        found.add(last.isoformat())
    return found.pop() if len(found) == 1 else ""


def not_in_force(result: object, valid_at: str, ref: str) -> str:
    """The plain answer when the reader found no text in force on the date, else ``""``."""
    error = str(result.get("error") or "") if isinstance(result, dict) else ""
    if not valid_at or not error.startswith("no text in force at "):
        return ""
    reason = error.partition(": ")[2]
    return f"As of {valid_at}, {ref} was not in force: {reason}."


def dated_answer(answer: str, valid_at: str) -> str:
    """An answer read for a date says so first."""
    return f"Read as of {valid_at}.\n\n{answer}" if valid_at and answer else answer
