"""Read-only, bounded Splunk evidence: one search job per query; a cut answer is returned, never hidden."""

from __future__ import annotations

import contextlib
import fnmatch
import json
import os
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import httpx

from ..siem.cim_scope import coverage_gap
from ..siem.spl_backend import SplunkBackend, splunk_verify
from . import spl_estate, spl_guard, spl_time
from .evidence import EvidenceSource, QueryResult, SourceDownError, Window
from .spl_estate import count
from .spl_guard import READ_ONLY, check

DAY = 86_400.0
MIN_HISTORY_SECONDS = 7 * DAY
MAX_HISTORY_SECONDS = 30 * DAY
POLL_SECONDS = 0.25
CALL_SECONDS = 10.0
PAGE_ROWS = 10_000
STREAM_PAGE_ROWS = 1_000
CANCEL_SECONDS = 5.0
#: A raw-event answer shows these and nothing else, so Splunk's own bookkeeping fields stay out.
RAW_COLUMNS = ("_time", "index", "sourcetype", "host", "_raw")
#: How long a job gets to make its rows final once the limit is reached.
FINALIZE_SECONDS = 5.0
JOB_TTL_SECONDS = 300
RETRY_ATTEMPTS = 3
FIELD_CACHE_PER_SOURCE = 400
FIELD_HINT_LIMIT = 60
#: Job states that no longer change (Splunk "View search job properties").
_SETTLED_STATES = frozenset(
    {"DONE", "FAILED", "INTERNAL_CANCEL", "USER_CANCEL", "BAD_INPUT_CANCEL", "QUIT"}
)
#: Splunk message words meaning work was cut (review/window.py's markers, read at every level).
_CUT_MARKERS = (
    "truncat",
    "maxout",
    "maxtime",
    "partial result",
    "finaliz",
    "auto-cancel",
    "subsearch produced",
    "limit of",
)
_NARROW = (
    "narrow the time range (`_time`), name one index, sourcetype or host, "
    "or aggregate (`| stats count by <field>`)"
)
_INCOMPLETE = (
    "The rows returned are real but incomplete: a count or sum is a lower bound, "
    "and a missing value proves nothing."
)
_TERM = {
    "index": re.compile(r"(?<![\w.])index\s*=\s*(?:\"([^\"]+)\"|([^\s()\[\]|\"']+))"),
    "sourcetype": re.compile(r"(?<![\w.])sourcetype\s*=\s*(?:\"([^\"]+)\"|([^\s()\[\]|\"']+))"),
}
#: One index constraint as the model wrote it: `=`, `!=`, `::` or an `IN` list.
_INDEX_IS = re.compile(r"(?<![\w.])index\s*=\s*(\"[^\"]*\"|[^\s()\[\]|\"']*)", re.IGNORECASE)
_INDEX_NOT = re.compile(r"(?<![\w.])index\s*!=\s*(\"[^\"]*\"|[^\s()\[\]|\"']*)", re.IGNORECASE)
_INDEX_NAMESPACE = re.compile(r"(?<![\w.])index\s*::\s*(\"[^\"]*\"|[\w.*$,]+)", re.IGNORECASE)
_INDEX_IN = re.compile(r"(?<![\w.])index\s+IN\s*(\([^()]*\))", re.IGNORECASE)
_WHERE = re.compile(r"(?<![\w.=])where(?![\w.=])", re.IGNORECASE)
_BY = re.compile(r"(?<![\w.=])by(?![\w.=])", re.IGNORECASE)
_GUIDE = r"""SPL on this source. The census lists the indexes, sourcetypes, hosts and volumes, and states the time range in force.
- A free trace counts matches in the window and over the raw-event lookback (the window length with a {history_min}-day minimum and {history_max}-day cap). before_days counts distinct earlier UTC days with matches.
- The time range is set for you: the window plus the history before it, and every search is held inside it. An inline `earliest=`/`latest=` is accepted (one range per search; relative, `now`, epoch, or a written date, with no zone read as UTC) and held inside that range; within it, narrower is `| where _time>=...`. The answer says when a request was narrowed.
- A search without a leading command reads raw events and extracts their fields; results come newest first and `_raw` is the whole event. Learn a source's field names by reading a few events: `index=X sourcetype=Y | head 5`. The columns are the field names.
- `| tstats` is far faster than `| stats` because it reads the index only, so it sees only index-time fields (index, host, source, sourcetype, _time unless the estate indexed more). A field it cannot see gives 0 rows and no error. Use tstats to find where and when, then a search to read.
- Every answer names one state: ROWS, NO_ROWS, FIELD_NOT_EXTRACTED, NO_SOURCETYPE, TRUNCATED, PARSE_FAILED, REFUSED or ERROR. Only NO_ROWS means the events are absent. FIELD_NOT_EXTRACTED carries the raw-term control count; a filter result of 0 is not absence.
- A sourcetype can answer to one name on `tstats` and another on `search`; the census lists both where they differ. Names starting with an underscore are the search server's own.
- The census names every sourcetype and host with events in the window, with the quietest names first.
- Every search is confined to the indexes this source may read, at every depth: a subsearch or a `tstats` counts, not just the search's first words. The source adds its own index clause and puts your filter beside it, so both must match: `index=*`, a wildcard, `index!=`, `NOT` and `OR` are all safe, and a search that names an index this source does not have returns nothing from it and the answer says which indexes it read.
- Each search runs at most {seconds} s and returns at most {rows} rows and {chars} characters. A cut answer says so and why. To get a whole answer: narrow the time range, name one index, sourcetype or host, keep fewer columns (`| table`), or aggregate (`| stats count by <field>`, `| timechart span=1h count`).
- Subsearches `[ ... ]` are allowed, but a subsearch is a search of its own: its commands are checked and it is confined to the same indexes. Splunk cuts them at its own limits (60 seconds and a row cap by default) and the answer then says it was cut. Prefer `| stats ... by <field>` over `| join`.
- Read-only commands only: {commands}. Anything else is refused: commands that write, send mail or alerts, run a program or another search, read server files or lookups, the `lookup()` function, and macros or backtick comments.
- Put values with spaces, pipes or brackets in double quotes; write a quote inside them as \" and a backslash as \\."""


class _DownError(SourceDownError):
    """The search server could not be reached or says it is unwell."""


class _QueryError(Exception):
    """The server answered about this one query: an ordinary error the model can act on."""


class _TimeoutError(_DownError):
    """The query's own time limit passed."""

    def __init__(self) -> None:
        super().__init__("its time limit passed before all the rows were read")


class _OutOfScopeError(Exception):
    """The search asks for an index this source may not read."""


class _ConsumerError(Exception):
    def __init__(self, error: Exception) -> None:
        self.error = error


@dataclass
class _Answer:
    """What one job gave back: rows read, its final properties, and why (if) it is not the whole answer."""

    rows: list[Mapping[str, Any]]
    content: Mapping[str, Any] = field(default_factory=dict)
    problem: str | None = None
    cut: bool = False
    warnings: tuple[str, ...] = ()


def _count_value(rows: list[Mapping[str, Any]]) -> int | None:
    """The number from a one-row `stats count` or `tstats count`."""
    if len(rows) != 1:
        return None
    row = {str(key).lower(): value for key, value in rows[0].items()}
    for key in ("count", "count(*)"):
        if key in row and (value := _whole(row[key])) is not None:
            return value
    if len(row) == 1 and (value := _whole(next(iter(row.values())))) is not None:
        return value
    return None


def _whole(value: Any) -> int | None:
    if isinstance(value, bool | list):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    try:
        number = float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    if number < 0 or not number.is_integer():
        return None
    return int(number)


def _epoch(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _flag(value: Any) -> bool:
    """Splunk JSON booleans arrive as bools or as 0/1 strings."""
    if isinstance(value, bool | int | float):
        return value == 1
    return value is not None and str(value).strip().lower() in {"1", "true", "yes"}


def _job_messages(content: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(level, text) of a job's messages: this search's own, without DEBUG noise or app lookups.

    The source refuses `lookup` and `inputlookup`, so a message about a lookup can only come from
    an app's automatic lookup and says nothing about the search that was run.
    """
    messages = content.get("messages")
    if not isinstance(messages, list):
        return []
    pairs = (
        (str(message.get("type", "")).upper(), str(message.get("text", "")))
        for message in messages
        if isinstance(message, Mapping)
    )
    return [
        (level, text) for level, text in pairs if level != "DEBUG" and "lookup" not in text.lower()
    ]


def _messages(content: Mapping[str, Any], kinds: tuple[str, ...]) -> list[str]:
    return [text for level, text in _job_messages(content) if level in kinds]


def _cut_messages(content: Mapping[str, Any]) -> list[str]:
    """Messages saying work was cut: subsearch limits are reported at INFO, not WARN."""
    return [
        text
        for level, text in _job_messages(content)
        if any(marker in text.lower() for marker in _CUT_MARKERS)
        or (level in {"WARN", "ERROR"} and "subsearch" in text.lower())
    ]


def _retryable(response: httpx.Response) -> bool:
    """Splunk asking to come back later: back-pressure on the search quota."""
    if response.status_code in {429, 503}:
        return True
    return any(
        marker in response.text.lower()
        for marker in ("quota", "concurrent search limit", "search limit exceeded")
    )


def _unwell(response: httpx.Response) -> bool:
    """The server says it is unwell: back-pressure or its own failure, not an answer about a query."""
    return response.status_code == 429 or response.status_code >= 500


def _json(response: httpx.Response) -> Any:
    """The body as JSON, reading bytes that are not UTF-8 as replacement characters."""
    return json.loads(response.text)


def _http_problem(response: httpx.Response) -> str:
    try:
        texts = [text for _level, text in _job_messages(_json(response))]
    except ValueError:
        texts = []
    return f"the search server answered HTTP {response.status_code}: {'; '.join(texts) or response.text[:300]}"


def _job_content(payload: Any) -> dict[str, Any]:
    entries = payload.get("entry") if isinstance(payload, Mapping) else None
    if isinstance(entries, list) and entries and isinstance(entries[0], Mapping):
        content = entries[0].get("content")
        if isinstance(content, dict):
            return content
    return {}


def _search_text(text: str) -> str:
    """Splunk needs the `search` keyword unless the pipeline opens with a generating command."""
    stripped = text.strip()
    if not stripped:  # a search that was only a time range
        return "search *"
    first = stripped.split(None, 1)[0].lower()
    if stripped.startswith("|") or first in spl_guard.GENERATING:
        return stripped
    return f"search {stripped}"


def _history(window: Window) -> float:
    """Raw-event lookback uses the window length, with a seven-day minimum and thirty-day cap."""
    return min(max(window.end - window.start, MIN_HISTORY_SECONDS), MAX_HISTORY_SECONDS)


def _check_window(window: Window) -> None:
    if not window.end > window.start:
        raise ValueError("window end must be after its start")


def _trim(value: Any, limit: int) -> tuple[str, bool]:
    """One cell as text; a multivalue arrives as a list and is kept whole, as JSON."""
    if value is None:
        return "", False
    text = json.dumps(value, ensure_ascii=False) if isinstance(value, list) else str(value)
    if len(text) <= limit:
        return text, False
    return f"{text[:limit]}…[+{len(text) - limit} chars cut]", True


def _total(content: Mapping[str, Any], shown: int) -> str:
    """How many rows the search produced, as text; Splunk keeps PAGE_ROWS of them by default."""
    total = count(content.get("resultCount"))
    if total is None:
        return f"at least {shown + 1:,}"
    return f"at least {total:,}" if total >= PAGE_ROWS else f"{total:,}"


def _result(
    columns: tuple[str, ...],
    rows: tuple[tuple[str, ...], ...],
    began: float,
    error: str | None,
    state: str,
    truncated: bool = False,
) -> QueryResult:
    return _stated(columns, rows, truncated, round(time.monotonic() - began, 3), error, state)


def _with_note(result: QueryResult, note: str | None) -> QueryResult:
    """The answer with one more note in front of whatever it already says."""
    if not note:
        return result
    text = f"{note} {result.error}" if result.error else note
    return replace(result, error=text)


def _stated(
    columns: tuple[str, ...],
    rows: tuple[tuple[str, ...], ...],
    truncated: bool,
    seconds: float,
    error: str | None,
    state: str,
    control_count: int | None = None,
    control_spl: str | None = None,
) -> QueryResult:
    """One result whose text names its state. Only NO_ROWS is absence."""
    text = error
    if state != "ROWS":
        if state != "NO_ROWS":
            text = _strip_empty(text)
        line = _state_line(state, control_count, control_spl)
        text = f"{line} {text}".strip() if text else line
    return QueryResult(
        columns,
        rows,
        truncated or state == "TRUNCATED",
        seconds,
        text,
        state == "NO_ROWS",
        state,
        control_count,
        control_spl,
    )


def _state_line(state: str, control_count: int | None, control_spl: str | None) -> str:
    parts = [f"state={state}"]
    if control_count is not None:
        parts.append(f"control={control_count}")
    if control_spl:
        parts.append("control_spl=" + " ".join(control_spl.split()))
    return " ".join(parts) + "."


def _strip_empty(error: str | None) -> str | None:
    """Drop the empty-answer sentence so an unverified 0 is not read as absence."""
    if not error or "No rows matched." not in error:
        return error
    head, _, _tail = error.partition("No rows matched.")
    head = head.strip()
    return head or None


def _failure_kind(problem: str, cut: bool) -> str | None:
    if "could not be read" in problem:
        return "PARSE_FAILED"
    if cut:
        return "TRUNCATED"
    if problem:
        return "ERROR"
    return None


def _numeric_zero(cell: str) -> bool:
    try:
        return float(cell.strip().replace(",", "")) == 0.0
    except ValueError:
        return False


def _count_zero(text: str, columns: tuple[str, ...], rows: tuple[tuple[str, ...], ...]) -> bool:
    """True when the answer is empty or a single count of 0, which is not yet absence."""
    if not rows:
        return True
    if len(rows) != 1 or not _all_numeric_zero(rows[0]):
        return False
    names = {column.strip().lower() for column in columns}
    if names and names <= {"count", "count(*)"}:
        return True
    return len(columns) == 1 and _count_command(text)


def _all_numeric_zero(row: tuple[str, ...]) -> bool:
    filled = [cell.strip() for cell in row if cell.strip()]
    return bool(filled) and all(_numeric_zero(cell) for cell in filled)


def _count_command(text: str) -> bool:
    command = _last_command(text)
    if command is None or command[0] not in _AGGREGATE:
        return False
    return _COUNT_WORD.search(command[1]) is not None


def _last_command(text: str) -> tuple[str, str] | None:
    try:
        masked = spl_guard.visible(text)
        pipelines = spl_guard.structure(masked)
    except spl_guard._UnbalancedError:
        return None
    top = [item for item in pipelines if item.depth == 0 and item.commands and not item.literal]
    if not top:
        return None
    command = top[-1].commands[-1]
    return command.name, masked[command.body : command.end]


_AGGREGATE = frozenset(
    {
        "stats",
        "tstats",
        "sistats",
        "eventstats",
        "streamstats",
        "timechart",
        "chart",
        "mstats",
    }
)
_COUNT_WORD = re.compile(r"(?<![\w.])count(?![\w.])", re.IGNORECASE)
_FIELD_EQ = re.compile(r"(?<![\w.])([A-Za-z_][\w.]*)\s*=")
_NOT_FIELD = frozenset({"index", "sourcetype", "earliest", "latest", "_time"})
_UNREAD = "The filter form could not be read; absence is not established."
_COUNT_FAILED = "The sourcetype count did not finish; absence is not established."
_INEXACT = "A field filter returned nothing and its value is not an exact term; absence is not established."
_CONTROL_FAILED = "The raw-term control did not finish; absence is not established."
_WILDCARD = "A wildcard filter was not checked; absence is not established."


@dataclass(frozen=True)
class _Term:
    value: str
    start: int
    end: int
    wild: bool


def _filter_spans(text: str) -> list[tuple[int, int]] | None:
    """Search, where and tstats bodies. None when the quotes cannot be read."""
    try:
        pipelines = spl_guard.structure(spl_guard.visible(text))
    except spl_guard._UnbalancedError:
        return None
    return [
        (command.body, command.end)
        for pipeline in pipelines
        if not pipeline.literal
        for command in pipeline.commands
        if command.name in {"search", "where", "tstats", "mstats"}
    ]


def _value_at(text: str, at: int) -> tuple[str, int] | None:
    while at < len(text) and text[at] in " \t\r\n":
        at += 1
    if at >= len(text):
        return None
    if text[at] in "\"'":
        return _quoted(text, at)
    match = re.match(r"[^\s|()\[\]]+", text[at:])
    if not match:
        return None
    return match.group(0), at + match.end()


def _quoted(text: str, at: int) -> tuple[str, int] | None:
    quote = text[at]
    chars: list[str] = []
    at += 1
    while at < len(text):
        if text[at] == "\\" and at + 1 < len(text):
            chars.append(text[at + 1])
            at += 2
            continue
        if text[at] == quote:
            return "".join(chars), at + 1
        chars.append(text[at])
        at += 1
    return None


def _named_values(text: str, spans: list[tuple[int, int]], field: str) -> list[str]:
    try:
        masked = spl_guard.visible(text)
    except spl_guard._UnbalancedError:
        return []
    pattern = re.compile(rf"(?<![\w.]){re.escape(field)}\s*=", re.IGNORECASE)
    names: list[str] = []
    for start, end in spans:
        for match in pattern.finditer(masked, start, end):
            if spl_guard.negated(masked, match.start()):
                continue
            read = _value_at(text, match.end())
            if read is None:
                continue
            value, _stop = read
            if value and "*" not in value and value not in names:
                names.append(value)
    return names


def _field_terms(text: str, spans: list[tuple[int, int]]) -> list[_Term]:
    try:
        masked = spl_guard.visible(text)
    except spl_guard._UnbalancedError:
        return []
    found: list[_Term] = []
    for start, end in spans:
        found.extend(_terms_in(text, masked, start, end))
    return found


def _terms_in(text: str, masked: str, start: int, end: int) -> list[_Term]:
    found: list[_Term] = []
    for match in _FIELD_EQ.finditer(masked, start, end):
        if match.group(1).lower() in _NOT_FIELD or spl_guard.negated(masked, match.start()):
            continue
        read = _value_at(text, match.end())
        if read is None or not read[0]:
            continue
        value, stop = read
        found.append(_Term(value, match.start(), stop, "*" in value))
    return found


def _sourcetype_count_spl(names: list[str], tstats: bool) -> str:
    parts = [f"sourcetype={_quote_index(name)}" for name in names]
    body = parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")"
    if tstats:
        return f"| tstats count where {body}"
    return f"{body} | stats count"


def _control_spl(text: str, spans: list[tuple[int, int]], exact: list[_Term]) -> str:
    quoted = " ".join(_quote_index(term.value) for term in exact)
    base = _search_base(text)
    if base is None:
        meta = " ".join(
            [f"index={_quote_index(name)}" for name in _named_values(text, spans, "index")]
            + [
                f"sourcetype={_quote_index(name)}"
                for name in _named_values(text, spans, "sourcetype")
            ]
        )
        return " ".join(part for part in (meta, quoted, "| stats count") if part)
    start, end = base
    body = _excise(
        text[start:end],
        [
            (term.start - start, term.end - start)
            for term in exact
            if start <= term.start <= term.end <= end
        ],
    )
    return " ".join(part for part in (_drop_orphan_or(body), quoted, "| stats count") if part)


_EMPTY_GROUP = re.compile(r"\(\s*(?:OR\s*)*\)")
_LEADING_OR = re.compile(r"\(\s*OR\s+")
_TRAILING_OR = re.compile(r"\s+OR\s*\)")
_DOUBLE_OR = re.compile(r"\bOR\s+(?=OR\b)")


def _drop_orphan_or(body: str) -> str:
    """Remove the OR operators and empty groups left after exact terms are excised."""
    previous = None
    while previous != body:
        previous = body
        body = _EMPTY_GROUP.sub(" ", body)
        body = _LEADING_OR.sub("(", body)
        body = _TRAILING_OR.sub(")", body)
        body = _DOUBLE_OR.sub("", body)
    return body


def _search_base(text: str) -> tuple[int, int] | None:
    try:
        pipelines = spl_guard.structure(spl_guard.visible(text))
    except spl_guard._UnbalancedError:
        return None
    for pipeline in pipelines:
        if pipeline.depth != 0 or pipeline.literal or not pipeline.commands:
            continue
        command = pipeline.commands[0]
        if command.name in {"search", "metasearch"}:
            return command.body, command.end
        return None
    return None


def _excise(text: str, spans: list[tuple[int, int]]) -> str:
    kept = text
    for start, end in sorted(spans, reverse=True):
        if 0 <= start <= end <= len(kept):
            kept = f"{kept[:start]} {kept[end:]}"
    return " ".join(kept.split())


def _from_zero(
    result: QueryResult,
    began: float,
    state: str,
    *,
    control_count: int | None = None,
    control_spl: str | None = None,
    note: str | None = None,
) -> QueryResult:
    error = f"{note} {result.error}" if note and result.error else note or result.error
    seconds = round(result.seconds + (time.monotonic() - began), 3)
    return _stated(
        result.columns,
        result.rows,
        result.truncated,
        seconds,
        error,
        state,
        control_count,
        control_spl,
    )


def _server_cut(content: Mapping[str, Any], state: str) -> str | None:
    cuts = _cut_messages(content)
    if not (_flag(content.get("isFinalized")) or cuts or state != "DONE"):
        return None
    reason = f" ({'; '.join(cuts)})" if cuts else ""
    return f"Splunk stopped the search before it finished{reason}. {_INCOMPLETE}"


def _events_read(content: Mapping[str, Any]) -> str:
    """How much the job had read when it stopped, when the server says."""
    scanned = count(content.get("scanCount"))
    return f" after reading {scanned:,} events" if scanned is not None else ""


def _terms(text: str, name: str) -> list[str]:
    return list(dict.fromkeys(a or b for a, b in _TERM[name].findall(text)))


def _quote_index(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _scope_clause(indexes: tuple[str, ...]) -> str:
    return "(" + " OR ".join(f"index={_quote_index(name)}" for name in indexes) + ")"


@dataclass(frozen=True)
class _Form:
    """One index constraint in a search: how it is written, where, and its name or list."""

    kind: str
    start: int
    end: int
    value: str


def _names(value: str) -> list[str]:
    """The index names in one `=` value or `IN (...)` list, quoted names unquoted."""
    text = value.strip().strip("()")
    return [entry.strip().strip("\"'") for entry in text.split(",") if entry.strip()]


def _index_forms(body: str) -> list[_Form]:
    """Every index constraint in one command's own text, in text order."""
    found: list[_Form] = []
    for kind, pattern in (
        ("!=", _INDEX_NOT),
        ("IN", _INDEX_IN),
        ("::", _INDEX_NAMESPACE),
        ("=", _INDEX_IS),
    ):
        found += [
            _Form(kind, match.start(), match.end(), match.group(1))
            for match in pattern.finditer(body)
        ]
    return sorted(found, key=lambda form: form.start)


def _outside(universe: tuple[str, ...], names: list[str]) -> str:
    return (
        f"this source reads only these indexes: {', '.join(universe)} "
        f"(not {', '.join(sorted(set(names)))}); write `index={universe[0]}` or `index IN (...)` "
        "with the indexes you may read"
    )


def _negative(universe: tuple[str, ...], form: _Form) -> str:
    return (
        f"`index{form.kind}{form.value}` reads every other index; this source reads only "
        f"{', '.join(universe)}. Write `index={universe[0]}` or `index IN (...)` with the "
        "indexes you want"
    )


def _wildcard(universe: tuple[str, ...], name: str) -> str:
    return (
        f"`index={name}` cannot be confined with certainty; name the index exactly "
        f"(`index={universe[0]}`, or `index IN (...)`)"
    )


def _beside(universe: tuple[str, ...]) -> str:
    return (
        "an `OR` or `NOT` beside an index can read an index this source may not; write the "
        f"indexes you want as `index={universe[0]}` or `index IN (...)`"
    )


def _unnamed(name: str, universe: tuple[str, ...]) -> str:
    return (
        f"`{name}` reads events and names no index this source can use; write "
        f"`index={universe[0]}` in it ({', '.join(universe)})"
    )


def _form_problem(form: _Form, universe: tuple[str, ...]) -> str | None:
    """Why one constraint may not be used on this source, or None when it may."""
    if form.kind == "!=":
        return _negative(universe, form)
    names = _names(form.value)
    if "*" in names:
        return None  # the whole form is replaced by the scope clause
    wild = [name for name in names if "*" in name]
    if wild:
        return _wildcard(universe, wild[0])
    outside = [name for name in names if name not in universe]
    return _outside(universe, outside) if outside else None


def _binding_problem(body: str, forms: list[_Form], universe: tuple[str, ...]) -> str | None:
    """Why nothing in this pipeline confines it, or why a binding constraint may not be used."""
    binding = [form for form in forms if not spl_guard.unbound(body, form.start)]
    if not binding:
        if not forms:
            return None
        negative = next(
            (form for form in forms if form.kind == "!=" or spl_guard.negated(body, form.start)),
            None,
        )
        return _negative(universe, negative) if negative else _beside(universe)
    for form in binding:
        problem = _form_problem(form, universe)
        if problem:
            return problem
    return None


def _star_edit(
    form: _Form, search_like: bool, universe: tuple[str, ...], clause: str
) -> tuple[int, int, str] | None:
    """Replace a `*` constraint: a predicate where a predicate fits, else the one index's name."""
    if "*" not in _names(form.value):
        return None
    return (form.start, form.end, clause if search_like else f"index={universe[0]}")


#: Commands that read events through an `index=` argument rather than a filter expression.
_INDEX_ARGUMENT = frozenset({"metadata", "eventcount", "dbinspect", "walklex"})


def _span(text: str, base: int) -> tuple[int, int]:
    """The absolute span of the non-space text in ``text``, which starts at ``base``."""
    return base + len(text) - len(text.lstrip()), base + len(text.rstrip())


_UNBALANCED = (
    "the parentheses in the search are not balanced, so it cannot be confined to this source; "
    "balance them and try again"
)


def _balanced(text: str) -> bool:
    """Whether parentheses nest and close, so wrapping the filter cannot be broken out of."""
    depth = 0
    for char in text:
        depth += 1 if char == "(" else -1 if char == ")" else 0
        if depth < 0:
            return False
    return depth == 0


def _beside_edit(
    raw: str, masked: str, first: spl_guard.Command, clause: str, edits: list[tuple[int, int, str]]
) -> str | None:
    """Put the clause beside one filter, wrapped so a top-level `OR` cannot escape the intersection."""
    lo, hi = _span(raw[first.body : first.end], first.body)
    lead = "" if lo == 0 or raw[lo - 1].isspace() else " "
    terms = masked[lo:hi]
    if hi > lo and terms != "*" and not _balanced(terms):
        return _UNBALANCED
    if hi <= lo or terms == "*":
        edits.append((lo, lo, f"{lead}{clause} "))
    else:
        edits.append((lo, lo, f"{lead}{clause} ("))
        edits.append((hi, hi, ")"))
    return None


def _where_edit(
    raw: str,
    masked: str,
    own: str,
    first: spl_guard.Command,
    clause: str,
    edits: list[tuple[int, int, str]],
) -> str | None:
    """Put the clause at the front of a `tstats`/`mstats` `where`, wrapping what is already there."""
    body = own[first.body : first.end]
    where = _WHERE.search(body)
    by = _BY.search(body)
    if where is None:
        at = first.body + (by.start() if by else len(body))
        lead = "where " if by else " where "
        edits.append((at, at, f"{lead}{clause} "))
        return None
    stop = by.start() if by and by.start() > where.end() else len(body)
    lo, hi = _span(raw[first.body + where.end() : first.body + stop], first.body + where.end())
    terms = masked[lo:hi]
    if hi > lo and terms != "*" and not _balanced(terms):
        return _UNBALANCED
    if hi <= lo or terms == "*":
        edits.append((lo, lo, f"{clause} "))
    else:
        edits.append((lo, lo, f"{clause} ("))
        edits.append((hi, hi, ")"))
    return None


def _named_indexes(text: str) -> list[str]:
    """Every index an event-reading pipeline names to read, with a quoted value kept."""
    masked = spl_guard.visible(text)
    pipelines = spl_guard.structure(masked)
    names: list[str] = []
    for pipeline in pipelines:
        if not pipeline.subsearch or not pipeline.commands:
            continue
        first = pipeline.commands[0]
        if first.name not in spl_guard.READS_EVENTS:
            continue
        seen = _own(masked, pipeline, pipelines)[first.body : first.end]
        raw = _own(text, pipeline, pipelines)[first.body : first.end]
        for pattern in (_INDEX_IN, _INDEX_NAMESPACE, _INDEX_IS):
            for match in pattern.finditer(raw):
                if not seen[match.start()].isspace():  # not an `index=` inside a quoted term
                    names += _names(match.group(1))
    return names


def _outside_note(text: str, universe: tuple[str, ...]) -> str | None:
    """Say which indexes are read when the search names one this source does not have."""
    if not universe:
        return None
    missing: list[str] = []
    for name in _named_indexes(text):
        if not name or name == "*":
            continue
        matches = any(fnmatch.fnmatchcase(index, name) for index in universe)
        if not matches:
            missing.append(name)
    if not missing:
        return None
    return (
        f"This source reads only {', '.join(universe)}; {', '.join(sorted(set(missing)))} is "
        "not one of them, so the search returns nothing from it."
    )


def _own(
    text: str, pipeline: spl_guard.Pipeline, all_pipelines: Sequence[spl_guard.Pipeline]
) -> str:
    """One pipeline's visible text, with any bracket inside it blanked (a child is its own search)."""
    inside = [
        other
        for other in all_pipelines
        if other.depth > pipeline.depth
        and pipeline.start <= other.start
        and other.end <= pipeline.end
    ]
    if not inside:
        return text
    out = list(text)
    for child in inside:
        for at in range(child.start, min(child.end + 1, len(out))):
            out[at] = " "
    return "".join(out)


def _source_keys(text: str, seen: Mapping[tuple[str, str], list[str]]) -> list[tuple[str, str]]:
    """Cache keys for one plainly named `index=` and optional `sourcetype=` in the search."""
    indexes, types = _terms(text, "index"), _terms(text, "sourcetype")
    if len(indexes) != 1 or len(types) > 1 or any("*" in term for term in indexes + types):
        return []
    if types:
        return [(indexes[0], types[0])] if (indexes[0], types[0]) in seen else []
    return [key for key in seen if key[0] == indexes[0]]


class SplunkEvidence(EvidenceSource):
    """Evidence over the Splunk search-job API: read-only commands only, bounded in time and size."""

    language = "spl"

    def __init__(
        self,
        *,
        url: str | None = None,
        user: str | None = None,
        password: str | None = None,
        indexes: tuple[str, ...] | None = None,
        max_seconds: float = 60.0,
        max_rows: int = 100,
        max_chars: int = 80_000,
        max_cell_chars: int | None = None,
        preserve_projected_fields: bool = False,
        transport: httpx.BaseTransport | None = None,
        verify: bool | None = None,
    ) -> None:
        if url is None or user is None or password is None:
            backend = SplunkBackend()  # the environment, then the repo's .env, then the lab default
            url, user = url or backend.url, user if user is not None else backend.user
            password = (
                password
                if password is not None
                else os.environ.get("LAB_SPLUNK_PASSWORD", backend.pw)
            )
        if (
            max_cell_chars is None
        ):  # a cell is cut only when it is the whole budget, so rows stay whole
            max_cell_chars = max_chars
        if min(max_seconds, max_rows, max_chars, max_cell_chars) <= 0:
            raise ValueError("the limits must be positive")
        if indexes is not None:
            indexes = tuple(dict.fromkeys(name.strip() for name in indexes if name.strip()))
            if not indexes:
                raise ValueError("indexes must name at least one index, or be None")
        self.url, self.user, self.password = url.rstrip("/"), user, password
        self.indexes = indexes
        self._readable: dict[tuple[float, float], tuple[str, ...]] = {}
        self.max_seconds, self.max_rows, self.max_chars = max_seconds, max_rows, max_chars
        self.max_cell_chars, self.transport = max_cell_chars, transport
        self.verify = splunk_verify() if verify is None else bool(verify)
        self.preserve_projected_fields = preserve_projected_fields
        self.guide = _GUIDE.format(
            seconds=f"{max_seconds:g}",
            rows=max_rows,
            chars=f"{max_chars:,}",
            commands=" ".join(sorted(READ_ONLY)),
            history_min=f"{MIN_HISTORY_SECONDS / DAY:g}",
            history_max=f"{MAX_HISTORY_SECONDS / DAY:g}",
        )
        self._seen: dict[tuple[str, str], list[str]] = {}
        self._part_hosts: set[str] | None = None
        self._part_hosts_complete = False
        #: What data-model searches could not cover, in words an analyst can read.
        self.coverage_gaps: list[str] = []

    def query(self, text: str, window: Window) -> QueryResult:
        _check_window(window)
        began = time.monotonic()
        refused = check(text)
        if refused:
            return _result((), (), began, f"Not run: {refused}.", "REFUSED")
        search, asked = spl_time.split(text, window.end)
        if asked.problem:
            return _result((), (), began, f"Not run: {asked.problem}.", "REFUSED")
        try:
            scoped = self._scope(search, window)
        except _OutOfScopeError as exc:
            return _result((), (), began, f"Not run: {exc}.", "REFUSED")
        floor, ceiling = window.start - _history(window), window.end
        start, end = asked.clamped(floor, ceiling)
        if start >= end:  # nothing the search asked for is here: answer over what is
            start, end = floor, ceiling
        try:
            answer = self._run(_search_text(scoped), start, end, self.max_rows + 1, None)
        except _TimeoutError as exc:  # the search's own limit, not an outage
            return _result(
                (),
                (),
                began,
                f"The search did not run: {exc}. Try again, or narrow the search.",
                "TRUNCATED",
                True,
            )
        except SourceDownError:
            raise
        except Exception as exc:  # the source answers; it never raises for a query
            return _result(
                (),
                (),
                began,
                f"The search did not run: {exc}. Try again, or narrow the search.",
                "ERROR",
            )
        shaped = self._covered(
            scoped,
            self._typed(search, answer, self._shape(search, answer, began), start, end, window),
        )
        notes = [
            note
            for note in (
                asked.narrowing(floor, ceiling),
                _outside_note(text, self._universe(window)),
            )
            if note
        ]
        return _with_note(shaped, " ".join(notes) or None)

    def query_pages(
        self,
        text: str,
        window: Window,
        consume: Callable[[Sequence[Mapping[str, Any]]], None],
    ) -> QueryResult:
        """Read a bounded search a page at a time without retaining its rows."""
        _check_window(window)
        began = time.monotonic()
        refused = check(text)
        if refused:
            return _result((), (), began, f"Not run: {refused}.", "REFUSED")
        search, asked = spl_time.split(text, window.end)
        if asked.problem:
            return _result((), (), began, f"Not run: {asked.problem}.", "REFUSED")
        try:
            scoped = self._scope(search, window)
        except _OutOfScopeError as exc:
            return _result((), (), began, f"Not run: {exc}.", "REFUSED")
        floor, ceiling = window.start - _history(window), window.end
        start, end = asked.clamped(floor, ceiling)
        if start >= end:
            start, end = floor, ceiling

        def consume_page(page: Sequence[Mapping[str, Any]]) -> None:
            try:
                consume(page)
            except Exception as exc:
                raise _ConsumerError(exc) from exc

        try:
            answer = self._run_pages(
                _search_text(scoped), start, end, self.max_rows + 1, consume_page
            )
        except _ConsumerError as exc:
            raise exc.error from None
        except _TimeoutError as exc:
            return _result(
                (),
                (),
                began,
                f"The search did not run: {exc}. Try again, or narrow the search.",
                "TRUNCATED",
                True,
            )
        except SourceDownError:
            raise
        except Exception as exc:
            return _result(
                (),
                (),
                began,
                f"The search did not run: {exc}. Try again, or narrow the search.",
                "ERROR",
            )
        notes = [
            note
            for note in (
                asked.narrowing(floor, ceiling),
                _outside_note(text, self._universe(window)),
            )
            if note
        ]
        return self._covered(
            scoped, self._pages_result(search, answer, notes, began, start, end, window)
        )

    def _covered(self, search: str, result: QueryResult) -> QueryResult:
        """The same answer, or an incomplete one when its data model left out part of the index."""
        gap = coverage_gap(
            search,
            self.url,
            (self.user, self.password),
            verify=self.verify,
            transport=self.transport,
        )
        if gap is None:
            return result
        if gap not in self.coverage_gaps:
            self.coverage_gaps.append(gap)
        text = f"{gap} {_strip_empty(result.error) or ''}".strip()
        return _stated(result.columns, result.rows, True, result.seconds, text, "TRUNCATED")

    def census(self, window: Window) -> str:
        _check_window(window)
        start = window.start
        history_start = max(0.0, start - _history(window))
        where = self._where(window)
        plan: list[tuple[str, str, float, float]] = [
            (
                "types_before",
                f"| tstats count where {where} by index sourcetype",
                history_start,
                start,
            ),
            (
                "types_inside",
                f"| tstats count where {where} by index sourcetype",
                start,
                window.end,
            ),
            ("hosts_before", f"| tstats count where {where} by index host", history_start, start),
            ("hosts_inside", f"| tstats count where {where} by index host", start, window.end),
            (
                "search_names",
                f"search {where} | stats count as count by sourcetype",
                start,
                window.end,
            ),
        ]
        answers: dict[str, _Answer] = {}
        for name, search, query_start, latest in plan:
            try:
                answers[name] = self._run(
                    search, query_start, latest, spl_estate.CENSUS_ROWS, spl_estate.CENSUS_ROWS
                )
            except _TimeoutError as exc:  # the search's own limit, not an outage
                return f"Census unavailable: {exc}."
            except SourceDownError:
                raise
            except Exception as exc:  # the source answers; it never raises for a census
                return f"Census unavailable: {exc}."
        return spl_estate.census_text(window, history_start, answers)

    def trace(self, value: str, window: Window) -> QueryResult:
        _check_window(window)
        began = time.monotonic()
        exact = str(value or "").strip().strip('"')
        if len(exact) < 3:
            return _result(
                (), (), began, "Not run: give a value of at least three characters.", "REFUSED"
            )
        escaped = exact.replace("\\", "\\\\").replace('"', '\\"')
        search = (
            f'{self._where(window)} "{escaped}" '
            f"| eval w=if(_time>={_epoch(window.start)},1,0) "
            "| eval history_day=if(w=0,floor(_time/86400),null()) "
            "| stats count as all sum(w) as inside min(_time) as first max(_time) as last dc(history_day) as before_days "
            "by host index sourcetype "
            "| eval before=all-inside "
            '| eval first=strftime(first,"%F %T"), last=strftime(last,"%F %T") '
            "| table host index sourcetype before inside first last before_days | sort - inside"
        )
        refused = check(search)
        if refused:
            return _result((), (), began, f"Not run: {refused}.", "REFUSED")
        start = max(0.0, window.start - MAX_HISTORY_SECONDS)
        try:
            answer = self._run(
                _search_text(search),
                start,
                window.end,
                self.max_rows + 1,
                None,
            )
        except _TimeoutError as exc:  # the search's own limit, not an outage
            return _result(
                (), (), began, f"The trace did not run: {exc}. Try again.", "TRUNCATED", True
            )
        except SourceDownError:
            raise
        except Exception as exc:  # the source answers; it never raises for a trace
            return _result((), (), began, f"The trace did not run: {exc}. Try again.", "ERROR")
        result = self._typed(
            search, answer, self._shape(search, answer, began), start, window.end, window
        )
        if result.state == "NO_ROWS":
            return _stated(
                result.columns,
                (),
                False,
                result.seconds,
                f'"{exact}" appears in no event in the trace lookback or the window.',
                "NO_ROWS",
            )
        return result

    def parts(self, window: Window, most: int) -> tuple[str, ...]:
        _check_window(window)
        if most <= 0:
            raise ValueError("most must be positive")
        try:
            answer = self._run(
                f"| tstats count where {self._where(window)} by host sourcetype",
                window.start,
                window.end,
                spl_estate.CENSUS_ROWS,
                spl_estate.CENSUS_ROWS,
            )
        except _TimeoutError as exc:  # the search's own limit, not an outage
            return (f"Parts unavailable: {exc}.",)
        except SourceDownError:
            raise
        except Exception as exc:  # the source answers; it never raises for parts
            return (f"Parts unavailable: {exc}.",)
        self._part_hosts = {str(row.get("host", "")) for row in answer.rows if row.get("host")}
        self._part_hosts_complete = len(answer.rows) < spl_estate.CENSUS_ROWS and not answer.problem
        return spl_estate.parts(answer, most)

    def confirm_hosts(self, hosts: Sequence[str], window: Window) -> set[str] | None:
        """Which of ``hosts`` the estate itself lists for the window; None when it cannot say."""
        if self._part_hosts is None:
            return None
        named = {str(host) for host in hosts}
        if named <= self._part_hosts:
            return named
        if not self._part_hosts_complete:
            return None
        return named & self._part_hosts

    def estate_hosts(self, window: Window) -> int | None:
        """How many hosts the estate lists for the window, or None when its listing was capped."""
        return len(self._part_hosts) if self._part_hosts_complete and self._part_hosts else None

    def _universe(self, window: Window) -> tuple[str, ...]:
        """Indexes allowed for this source, discovered only through the requested window end."""
        if self.indexes is not None:
            return self.indexes
        key = (max(0.0, window.start - _history(window)), window.end)
        if key not in self._readable:
            self._readable[key] = self._discover(window)
        return self._readable[key]

    def _discover(self, window: Window) -> tuple[str, ...]:
        """List indexes with events in the lookback and window."""
        earliest = max(0.0, window.start - _history(window))
        try:
            answer = self._run(
                "| tstats count where index=* by index",
                earliest,
                window.end,
                spl_estate.CENSUS_ROWS,
                spl_estate.CENSUS_ROWS,
            )
        except Exception:  # a source that cannot list its indexes stays unscoped, never broken
            return ()
        return tuple(sorted({str(row.get("index", "")) for row in answer.rows if row.get("index")}))

    def available_indexes(self, window: Window) -> tuple[str, ...]:
        """Indexes with events in the requested lookback and window."""
        return self._discover(window)

    def _where(self, window: Window) -> str:
        universe = self._universe(window)
        return _scope_clause(universe) if universe else "index=*"

    def _scope(self, text: str, window: Window) -> str:
        """Confine every search in ``text`` to this source's indexes, and refuse one it cannot confine."""
        universe = self._universe(window)
        if not universe:
            return text
        clause = _scope_clause(universe)
        masked = spl_guard.visible(text)
        pipelines = spl_guard.structure(masked)
        edits: list[tuple[int, int, str]] = []
        for pipeline in pipelines:
            if not pipeline.subsearch or not pipeline.commands:
                continue  # a `foreach` template or a character class is not a search of its own
            first = pipeline.commands[0]
            if (
                first.piped
                and (
                    first.name not in spl_guard.GENERATING or first.name in ("search", "metasearch")
                )
                and not masked[pipeline.start : first.pipe_at].strip()
            ):  # a base search blanked by quoting or by `spl_time.split` still needs its scope up front
                edits.append((pipeline.start, pipeline.start, f"{clause} "))
                continue
            problem = self._confine(
                text,
                masked,
                _own(masked, pipeline, pipelines),
                first,
                universe,
                clause,
                edits,
            )
            if problem:
                raise _OutOfScopeError(problem)
        out = text
        for start, end, replacement in sorted(edits, key=lambda edit: edit[:2], reverse=True):
            out = out[:start] + replacement + out[end:]
        return out

    def _confine(
        self,
        raw: str,
        masked: str,
        own: str,
        first: spl_guard.Command,
        universe: tuple[str, ...],
        clause: str,
        edits: list[tuple[int, int, str]],
    ) -> str | None:
        """Why one pipeline cannot be confined to this source, or None once what it needs is added."""
        if first.name not in spl_guard.READS_EVENTS:
            return None
        if first.name in ("search", "metasearch"):
            return _beside_edit(raw, masked, first, clause, edits)
        if first.name in ("tstats", "mstats"):
            return _where_edit(raw, masked, own, first, clause, edits)
        return self._confine_argument(raw, own, first, universe, clause, edits)

    def _confine_argument(
        self,
        raw: str,
        own: str,
        first: spl_guard.Command,
        universe: tuple[str, ...],
        clause: str,
        edits: list[tuple[int, int, str]],
    ) -> str | None:
        """Confine an argument-style reader: there is no predicate position, only an `index=` option."""
        body = own[first.body : first.end]
        forms = _index_forms(raw[first.body : first.end])
        if self.indexes is not None:
            problem = _binding_problem(body, forms, universe)
            if problem:
                return problem
        starred = [form for form in forms if "*" in _names(form.value)]
        if starred and len(universe) > 1:
            if self.indexes is not None:
                return _unnamed(first.name, universe)  # one name fits its argument, not a list
            return None  # this source may read every index, so `index=*` may stand as written
        for form in forms:
            edit = _star_edit(form, False, universe, clause)
            if edit:
                edits.append((first.body + edit[0], first.body + edit[1], edit[2]))
        if not forms:
            if first.name in _INDEX_ARGUMENT and len(universe) == 1:
                edits.append((first.end, first.end, f" index={_quote_index(universe[0])} "))
                return None
            return _unnamed(first.name, universe)
        return None

    def _run(
        self, search: str, earliest: float, latest: float, cap: int, store: int | None
    ) -> _Answer:
        """One job: submit, wait to the time limit, finalize what did not finish, read, then remove it."""
        deadline = time.monotonic() + self.max_seconds
        with httpx.Client(
            verify=self.verify,
            auth=(self.user, self.password),
            transport=self.transport,
            timeout=httpx.Timeout(self.max_seconds, connect=min(CALL_SECONDS, self.max_seconds)),
        ) as client:
            sid = ""
            try:
                sid = self._submit(client, search, earliest, latest, store, deadline)
                return self._collect(client, sid, cap, deadline)
            except _QueryError as exc:  # the server answered about this query
                if sid:
                    self._cancel(client, sid)
                return _Answer([], {}, str(exc))
            except httpx.HTTPStatusError as exc:
                if sid:
                    self._cancel(client, sid)
                if _unwell(exc.response) or _retryable(exc.response):
                    raise _DownError(_http_problem(exc.response)) from exc
                return _Answer([], {}, _http_problem(exc.response))
            except httpx.TransportError as exc:
                if sid:
                    self._cancel(client, sid)
                raise _DownError(
                    f"the connection to the search server failed ({type(exc).__name__})"
                ) from exc
            except ValueError as exc:  # its answer could not be read as text and JSON
                if sid:
                    self._cancel(client, sid)
                return _Answer(
                    [],
                    {},
                    f"the answer from the search server could not be read ({type(exc).__name__})",
                )
            finally:
                if sid:
                    self._remove(client, sid)  # a job left behind holds a search slot until its TTL

    def _run_pages(
        self,
        search: str,
        earliest: float,
        latest: float,
        cap: int,
        consume: Callable[[Sequence[Mapping[str, Any]]], None],
    ) -> _Answer:
        """Submit one search and hand each finalized result page to its consumer."""
        deadline = time.monotonic() + self.max_seconds
        with httpx.Client(
            verify=self.verify,
            auth=(self.user, self.password),
            transport=self.transport,
            timeout=httpx.Timeout(self.max_seconds, connect=min(CALL_SECONDS, self.max_seconds)),
        ) as client:
            sid = ""
            try:
                sid = self._submit(client, search, earliest, latest, None, deadline)
                return self._collect_pages(client, sid, cap, deadline, consume)
            except _QueryError as exc:
                if sid:
                    self._cancel(client, sid)
                return _Answer([], {}, str(exc))
            except httpx.HTTPStatusError as exc:
                if sid:
                    self._cancel(client, sid)
                if _unwell(exc.response) or _retryable(exc.response):
                    raise _DownError(_http_problem(exc.response)) from exc
                return _Answer([], {}, _http_problem(exc.response))
            except httpx.TransportError as exc:
                if sid:
                    self._cancel(client, sid)
                raise _DownError(
                    f"the connection to the search server failed ({type(exc).__name__})"
                ) from exc
            except ValueError as exc:
                if sid:
                    self._cancel(client, sid)
                return _Answer(
                    [],
                    {},
                    f"the answer from the search server could not be read ({type(exc).__name__})",
                )
            finally:
                if sid:
                    self._remove(client, sid)

    def _collect_pages(
        self,
        client: httpx.Client,
        sid: str,
        cap: int,
        deadline: float,
        consume: Callable[[Sequence[Mapping[str, Any]]], None],
    ) -> _Answer:
        """Wait for one job, consuming result pages before requesting the next."""
        content, stopped = self._settled(client, sid, deadline)
        state = str(content.get("dispatchState", "")).upper()
        if _flag(content.get("isFailed")) or state == "FAILED":
            reason = "; ".join(_messages(content, ("ERROR",)) or _messages(content, ("WARN",)))
            return _Answer(
                [],
                content,
                f"Splunk rejected the search: {reason or 'no reason given'}. Fix the search and try again.",
            )
        until = (
            deadline
            if deadline > time.monotonic() and not stopped
            else time.monotonic() + CALL_SECONDS
        )
        try:
            for page in self._result_pages(client, sid, cap, until, STREAM_PAGE_ROWS):
                consume(page)
        except (_DownError, _QueryError):
            if not stopped:
                raise
        cut_note = stopped or _server_cut(content, state)
        return _Answer(
            [], content, cut_note, cut_note is not None, tuple(_messages(content, ("WARN",)))
        )

    def _submit(
        self,
        client: httpx.Client,
        search: str,
        earliest: float,
        latest: float,
        store: int | None,
        deadline: float,
    ) -> str:
        form = {
            "search": search,
            "earliest_time": _epoch(earliest),
            "latest_time": _epoch(latest),
            "output_mode": "json",
            "max_time": max(1, int(self.max_seconds)),
            "adhoc_search_level": "smart",
            "enable_lookups": "false",
            "timeout": JOB_TTL_SECONDS,
            "ttl": JOB_TTL_SECONDS,
        }
        if store is not None:
            form["max_count"] = store
        attempt = 0
        while True:
            attempt += 1
            try:
                response = client.post(
                    f"{self.url}/services/search/jobs",
                    data=form,
                    timeout=max(0.1, min(CALL_SECONDS, deadline - time.monotonic())),
                )
                response.raise_for_status()
                body = _json(response)
                sid = str(body.get("sid") or "") if isinstance(body, Mapping) else ""
            except httpx.HTTPStatusError as exc:
                retry = _retryable(exc.response)
                if retry and attempt < RETRY_ATTEMPTS:
                    pass  # the server asks to come back later: sleep and try again
                elif retry or _unwell(exc.response):
                    raise _DownError(_http_problem(exc.response)) from exc
                else:
                    raise _QueryError(_http_problem(exc.response)) from exc
            except httpx.TransportError as exc:
                raise _DownError(
                    f"the search server could not be reached ({type(exc).__name__})"
                ) from exc
            except ValueError as exc:  # it answered, but not JSON that can be read
                raise _QueryError(
                    f"the answer from the search server could not be read ({type(exc).__name__})"
                ) from exc
            else:
                if sid:
                    return sid
                raise _QueryError("the search server returned no search id")
            time.sleep(0.2 * attempt)

    def _collect(self, client: httpx.Client, sid: str, cap: int, deadline: float) -> _Answer:
        content, stopped = self._settled(client, sid, deadline)
        state = str(content.get("dispatchState", "")).upper()
        if _flag(content.get("isFailed")) or state == "FAILED":
            reason = "; ".join(_messages(content, ("ERROR",)) or _messages(content, ("WARN",)))
            problem = f"Splunk rejected the search: {reason or 'no reason given'}. Fix the search and try again."
            return _Answer([], content, problem)
        until = (
            deadline
            if deadline > time.monotonic() and not stopped
            else time.monotonic() + CALL_SECONDS
        )
        try:
            rows = self._results(client, sid, cap, until)
        except (_DownError, _QueryError):
            if not stopped:
                raise
            rows = []
        cut_note = stopped or _server_cut(content, state)
        return _Answer(
            rows, content, cut_note, cut_note is not None, tuple(_messages(content, ("WARN",)))
        )

    def _settled(
        self, client: httpx.Client, sid: str, deadline: float
    ) -> tuple[dict[str, Any], str]:
        """The job's properties once they stop changing; at the limit it is finalized, not cancelled."""
        try:
            return self._wait(client, sid, deadline), ""
        except _TimeoutError:
            return self._stop(client, sid)

    def _stop(self, client: httpx.Client, sid: str) -> tuple[dict[str, Any], str]:
        """At its limit: finalize the job and keep what it made final; cancel only when that fails."""
        failure = self._control(client, sid, "finalize")
        content = self._final(client, sid) if failure is None else self._peek(client, sid)
        state = str(content.get("dispatchState", "")).upper()
        finished = state in _SETTLED_STATES or _flag(content.get("isDone"))
        if content and not _flag(content.get("isFailed")) and (failure is None or finished):
            note = (
                ""
                if failure  # it finished while finalize was being refused: a whole answer
                else f"Stopped at the {self.max_seconds:g}s limit and the job was finalized"
                f"{_events_read(content)}. {_INCOMPLETE}"
            )
            return content, note
        unconfirmed = self._control(client, sid, "cancel")
        content = self._peek(client, sid)
        why = "; ".join(note for note in (failure, unconfirmed) if note) or "no reason given"
        return content, (
            f"Stopped at the {self.max_seconds:g}s limit{_events_read(content)} and the job could not "
            f"be finalized ({why}); it was cancelled. {_INCOMPLETE}"
        )

    def _final(self, client: httpx.Client, sid: str) -> dict[str, Any]:
        """The job after finalize: its properties once settled, or what it has when the grace runs out."""
        until = time.monotonic() + FINALIZE_SECONDS
        content: dict[str, Any] = {}
        while True:
            left = max(0.1, min(CALL_SECONDS, until - time.monotonic()))
            try:
                content = self._properties(client, sid, left)
            except (httpx.HTTPError, ValueError):
                return {}
            state = str(content.get("dispatchState", "")).upper()
            if (
                state in _SETTLED_STATES
                or _flag(content.get("isDone"))
                or _flag(content.get("isFailed"))
            ):
                return content
            if time.monotonic() >= until:
                return content
            time.sleep(POLL_SECONDS)

    def _wait(self, client: httpx.Client, sid: str, deadline: float) -> dict[str, Any]:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise _TimeoutError
            content = self._properties(client, sid, max(0.1, min(CALL_SECONDS, left)))
            state = str(content.get("dispatchState", "")).upper()
            if (
                state in _SETTLED_STATES
                or _flag(content.get("isDone"))
                or _flag(content.get("isFailed"))
            ):
                return content
            time.sleep(min(POLL_SECONDS, max(0.0, deadline - time.monotonic())))

    def _peek(self, client: httpx.Client, sid: str) -> dict[str, Any]:
        try:
            return self._properties(client, sid, CALL_SECONDS)
        except (httpx.HTTPError, ValueError):
            return {}

    def _properties(self, client: httpx.Client, sid: str, timeout: float) -> dict[str, Any]:
        response = client.get(
            f"{self.url}/services/search/jobs/{sid}",
            params={"output_mode": "json"},
            timeout=timeout,
        )
        response.raise_for_status()
        return _job_content(_json(response))

    def _results(
        self, client: httpx.Client, sid: str, cap: int, until: float
    ) -> list[Mapping[str, Any]]:
        rows: list[Mapping[str, Any]] = []
        for page in self._result_pages(client, sid, cap, until, PAGE_ROWS):
            rows.extend(page)
        return rows

    def _result_pages(
        self, client: httpx.Client, sid: str, cap: int, until: float, page_rows: int
    ) -> Any:
        offset = 0
        while offset < cap:
            left = until - time.monotonic()
            if left <= 0:
                raise _TimeoutError
            size = min(page_rows, cap - offset)
            response = client.get(
                f"{self.url}/services/search/jobs/{sid}/results",
                params={"output_mode": "json", "count": size, "offset": offset},
                timeout=max(0.1, min(CALL_SECONDS, left)),
            )
            response.raise_for_status()
            payload = _json(response)
            page = payload.get("results") if isinstance(payload, Mapping) else None
            if not isinstance(page, list):
                raise _QueryError("the search server returned no results list")
            rows = [row for row in page if isinstance(row, Mapping)]
            if rows:
                yield rows
            offset += len(page)
            if len(page) < size:
                break

    def _control(self, client: httpx.Client, sid: str, action: str) -> str | None:
        """Ask the server to finalize or cancel one job; a note when it did not confirm."""
        try:
            response = client.post(
                f"{self.url}/services/search/jobs/{sid}/control",
                data={"action": action},
                timeout=CANCEL_SECONDS,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            return f"{action} failed (HTTP {exc.response.status_code})"
        except (httpx.HTTPError, ValueError) as exc:
            return f"{action} failed ({type(exc).__name__})"
        return None

    def _cancel(self, client: httpx.Client, sid: str) -> str | None:
        """Cancel a job that will not be read; a note when the server did not confirm it."""
        failure = self._control(client, sid, "cancel")
        if failure is None:
            return None
        limit = max(1, int(self.max_seconds))
        return f"the job could not be cancelled ({failure}); the server stops it at its own {limit}s limit"

    def _remove(self, client: httpx.Client, sid: str) -> None:
        """Delete a job once its rows are read: a job left behind holds a search slot until its TTL."""
        with contextlib.suppress(httpx.HTTPError):
            client.delete(f"{self.url}/services/search/jobs/{sid}", timeout=CANCEL_SECONDS)

    def _fit(self, rows: list[Mapping[str, Any]]) -> tuple[list[dict[str, str]], int, int, bool]:
        """Rows kept whole within the limits: (kept, rows not read, cells cut, more rows on the server)."""
        kept: list[dict[str, str]] = []
        used = trimmed = 0
        for row in rows[: self.max_rows]:
            cells = {str(key): _trim(value, self.max_cell_chars) for key, value in row.items()}
            size = sum(len(cell) for cell, _cut in cells.values())
            if kept and used + size > self.max_chars:
                break
            trimmed += sum(cut for _cell, cut in cells.values())
            kept.append({key: cell for key, (cell, _cut) in cells.items()})
            used += size
        return kept, min(len(rows), self.max_rows) - len(kept), trimmed, len(rows) > self.max_rows

    def _pages_result(
        self,
        text: str,
        answer: _Answer,
        notes: list[str],
        began: float,
        start: float,
        end: float,
        window: Window,
    ) -> QueryResult:
        """The streamed answer's state. Its rows were consumed, so only a reported count of 0 is a zero."""
        seconds = round(time.monotonic() - began, 3)
        note = " ".join(notes) or None
        kind = _failure_kind(answer.problem or "", bool(answer.cut))
        if kind is None and count(answer.content.get("resultCount")) == 0:
            synthetic = QueryResult((), (), False, seconds, None)
            return _with_note(self._type_zero(text, synthetic, start, end, window), note)
        state = kind or "ROWS"
        return _with_note(
            _stated((), (), bool(answer.cut), seconds, answer.problem, state),
            note,
        )

    def _typed(
        self,
        text: str,
        answer: _Answer,
        result: QueryResult,
        start: float,
        end: float,
        window: Window,
    ) -> QueryResult:
        kind = _failure_kind(answer.problem or "", bool(answer.cut or result.truncated))
        if kind:
            return _stated(
                result.columns,
                result.rows,
                result.truncated or kind == "TRUNCATED",
                result.seconds,
                result.error,
                kind,
            )
        if not _count_zero(text, result.columns, result.rows):
            return _stated(result.columns, result.rows, False, result.seconds, result.error, "ROWS")
        return self._type_zero(text, result, start, end, window)

    def _type_zero(
        self, text: str, result: QueryResult, start: float, end: float, window: Window
    ) -> QueryResult:
        began = time.monotonic()
        spans = _filter_spans(text)
        if spans is None:
            return _from_zero(result, began, "ERROR", note=_UNREAD)
        typed = self._sourcetype_state(text, spans, result, began, start, end, window)
        if typed is not None:
            return typed
        return self._field_state(text, spans, result, began, start, end, window)

    def _sourcetype_state(
        self,
        text: str,
        spans: list[tuple[int, int]],
        result: QueryResult,
        began: float,
        start: float,
        end: float,
        window: Window,
    ) -> QueryResult | None:
        names = _named_values(text, spans, "sourcetype")
        if not names:
            return None
        total, ran = self._bounded_count(_sourcetype_count_spl(names, True), start, end, window)
        if total is None:
            return _from_zero(result, began, "ERROR", control_spl=ran, note=_COUNT_FAILED)
        if total > 0:
            return None
        total, ran = self._bounded_count(_sourcetype_count_spl(names, False), start, end, window)
        if total is None:
            return _from_zero(result, began, "ERROR", control_spl=ran, note=_COUNT_FAILED)
        if total == 0:
            return _from_zero(result, began, "NO_SOURCETYPE", control_count=0, control_spl=ran)
        return None

    def _field_state(
        self,
        text: str,
        spans: list[tuple[int, int]],
        result: QueryResult,
        began: float,
        start: float,
        end: float,
        window: Window,
    ) -> QueryResult:
        terms = _field_terms(text, spans)
        exact = [term for term in terms if not term.wild]
        if not exact:
            note = _INEXACT if terms else None
            return _from_zero(result, began, "ERROR" if terms else "NO_ROWS", note=note)
        total, ran = self._bounded_count(_control_spl(text, spans, exact), start, end, window)
        if total is None:
            return _from_zero(result, began, "ERROR", control_spl=ran, note=_CONTROL_FAILED)
        if total > 0:
            return _from_zero(
                result, began, "FIELD_NOT_EXTRACTED", control_count=total, control_spl=ran
            )
        if any(term.wild for term in terms):
            return _from_zero(
                result, began, "ERROR", control_count=total, control_spl=ran, note=_WILDCARD
            )
        return _from_zero(result, began, "NO_ROWS", control_count=total, control_spl=ran)

    def _bounded_count(
        self, text: str, start: float, end: float, window: Window
    ) -> tuple[int | None, str]:
        """One count in the same bounds as the query. None when it did not finish."""
        refused = check(text)
        if refused:
            return None, text
        try:
            scoped = self._scope(text, window)
        except _OutOfScopeError:
            return None, text
        try:
            answer = self._run(_search_text(scoped), start, end, 5, None)
        except _TimeoutError:
            return None, scoped
        except SourceDownError:
            raise
        if answer.problem or answer.cut or (value := _count_value(answer.rows)) is None:
            return None, scoped
        return value, scoped

    def _shape(self, text: str, answer: _Answer, began: float) -> QueryResult:
        kept, unread, trimmed, more = self._fit(answer.rows)
        columns = list(dict.fromkeys(key for cells in kept for key in cells))
        if "_raw" in columns and not (
            self.preserve_projected_fields
            and re.search(r"\|\s*table\b", spl_guard.visible(text), re.IGNORECASE)
        ):
            columns = [column for column in RAW_COLUMNS if column in columns]
        table = tuple(tuple(cells.get(column, "") for column in columns) for cells in kept)
        blank = [column for column in columns if all(cells.get(column) == "" for cells in kept)]
        if kept:
            self._remember(kept)
        notes = self._notes(text, answer, kept, blank, more, unread, trimmed)
        partial = answer.cut or more or unread > 0 or trimmed > 0
        absent = not kept and not answer.problem and not partial
        seconds = round(time.monotonic() - began, 3)
        return QueryResult(tuple(columns), table, partial, seconds, " ".join(notes) or None, absent)

    def _notes(
        self,
        text: str,
        answer: _Answer,
        kept: list[dict[str, str]],
        blank: list[str],
        more: bool,
        unread: int,
        trimmed: int,
    ) -> list[str]:
        """Text the model can act on; empty when the answer is whole."""
        notes: list[str] = []
        if answer.problem:
            notes.append(
                f"{answer.problem} To finish, {_NARROW}." if answer.cut else answer.problem
            )
        if more:
            notes.append(
                f"Showing the first {len(kept)} of {_total(answer.content, len(kept))} rows. To see other rows, "
                "sort deliberately (`| sort`, `| head`), filter, or aggregate."
            )
        if unread:
            notes.append(
                f"Stopped after {len(kept)} rows because the result exceeded {self.max_chars:,} characters; "
                f"{unread} more row(s) were not read. To see them, keep fewer columns (`| table a b`), "
                "aggregate, or narrow the time range."
            )
        if trimmed:
            notes.append(
                f"{trimmed} value(s) longer than {self.max_cell_chars:,} characters were cut (marked in the cell). "
                "Ask for that field alone, or extract the part you need (`| spath`, `| rex`)."
            )
        if blank:
            notes.append(
                f"Empty in every row: {', '.join(blank)}: the field may not exist or may not be extracted "
                "for these events."
            )
        if not kept and not answer.problem:
            notes.append(f"No rows matched. {self._fields_hint(text)}")
        if kept and answer.warnings:
            notes.append(f"Splunk warnings: {'; '.join(answer.warnings)}")
        return notes

    def _remember(self, kept: list[dict[str, str]]) -> None:
        """Field names seen per (index, sourcetype), for the hint when a later search finds nothing."""
        for cells in kept:
            source = (cells.get("index", ""), cells.get("sourcetype", ""))
            if all(source):
                names = self._seen.setdefault(source, [])
                names.extend(key for key, value in cells.items() if value and key not in names)
                del names[FIELD_CACHE_PER_SOURCE:]

    def _fields_hint(self, text: str) -> str:
        keys = _source_keys(text, dict(self._seen))
        names = sorted({name for key in keys for name in self._seen[key] if name != "_raw"})[
            :FIELD_HINT_LIMIT
        ]
        if not names:
            return (
                "If that is unexpected, the field or the name may not exist on this data: `tstats` sees only "
                "index-time fields, and a sourcetype can answer to another name on `search` than on `tstats` "
                "(the census lists both). Learn a source's field names by reading a few events (`| head 5`)."
            )
        known = sum(len(self._seen[key]) for key in keys)
        more = f" and {known - len(names)} more" if known > len(names) else ""
        return (
            "If that is unexpected, the field may not exist or may not be extracted on this data. "
            f"Fields seen so far on it: {', '.join(names)}{more}."
        )


def splunk_source(indexes: tuple[str, ...] | None = None) -> EvidenceSource:
    """The lab Splunk, built from ``LAB_SPLUNK_URL``, ``LAB_SPLUNK_USER`` and ``LAB_SPLUNK_PASSWORD``."""
    return SplunkEvidence(indexes=indexes)
