"""Live, read-only checks for the investigator's Splunk source.

usage: uv run python scripts/investigator_splunk_check.py [--days N] [--max-seconds S]
       uv run python scripts/investigator_splunk_check.py --risk-hunt-export
Prints one PASS or FAIL line per check; exits non-zero when any check fails.
"""

from __future__ import annotations

import argparse
import re
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from portal.modules.security.core.investigator.evidence import QueryResult, Window
from portal.modules.security.core.investigator.evidence_splunk import SplunkEvidence, splunk_source
from portal.modules.security.core.investigator.spl_estate import CENSUS_CHARS

DAY = 86_400.0
BUDGET_SECONDS = 170.0
#: A window start before any real event but after 1970, so the source's history stays absolute.
ANCIENT = 1_000_000_000.0
#: A value that should not exist anywhere, so an empty trace must be reported as empty.
NOTHING = "__investigator_check_no_such_value__"


def _cells(result: QueryResult, column: str) -> list[str]:
    if column not in result.columns:
        return []
    at = result.columns.index(column)
    return [row[at] for row in result.rows]


def _number(text: str) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def _stamp(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


@dataclass
class _Estate:
    source: SplunkEvidence
    window: Window
    max_seconds: float
    top: str = ""


class _Report:
    """One PASS/FAIL line per check, a hard budget, and the exit code."""

    def __init__(self) -> None:
        self.started = time.monotonic()
        self.failures = 0

    def run(self, name: str, call: Callable[[], tuple[bool, str]]) -> None:
        if time.monotonic() - self.started > BUDGET_SECONDS:
            self._say(name, False, "not run: the three-minute budget was spent")
            return
        try:
            ok, detail = call()
        except Exception as exc:  # a broken check is reported, never a crash mid-run
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        self._say(name, ok, detail)

    def finish(self) -> int:
        elapsed = time.monotonic() - self.started
        self._say("under three minutes", elapsed < 180.0, f"{elapsed:.1f}s")
        print(f"\n{self.failures} check(s) failed in {elapsed:.1f}s", flush=True)
        return 0 if self.failures == 0 else 1

    def _say(self, name: str, ok: bool, detail: str) -> None:
        self.failures += 0 if ok else 1
        line = f"{'PASS' if ok else 'FAIL'}  {name}: {detail.replace(chr(10), ' ')[:160]}"
        print(line, flush=True)


def _estate_clock(probe: QueryResult, latest: float, window: Window) -> tuple[bool, str]:
    if probe.error:
        return False, f"no maximum _time: {probe.error}"
    return bool(
        latest
    ), f"latest {_stamp(window.end)}; window {_stamp(window.start)} .. {_stamp(window.end)}"


def _factory() -> tuple[bool, str]:
    built = splunk_source(None)
    names = ("census", "trace", "parts", "query", "language", "guide")
    missing = [name for name in names if not hasattr(built, name)]
    ok = not missing and built.language == "spl" and "tstats" in built.guide
    return ok, "splunk_source(indexes=None) is the full source" if ok else f"missing {missing}"


def _census(estate: _Estate) -> tuple[bool, str]:
    began = time.monotonic()
    text = estate.source.census(estate.window)
    ok = (
        text.startswith("Estate census")
        and "Events per index" in text
        and "unavailable:" not in text
        and len(text) <= CENSUS_CHARS
    )
    return ok, f"{len(text)} chars in {time.monotonic() - began:.1f}s"


def _no_index(estate: _Estate) -> tuple[bool, str]:
    answer = estate.source.query("* | head 1", estate.window)
    return bool(answer.rows), answer.error or "first event returned"


def _refused(estate: _Estate, search: str, marker: str) -> tuple[bool, str]:
    answer = estate.source.query(search, estate.window)
    ok = (
        answer.error is not None
        and answer.error.startswith("Not run:")
        and marker in answer.error.lower()
    )
    return ok, answer.error or "no error"


def _restricted_star(estate: _Estate) -> tuple[bool, str]:
    if not estate.top:
        return False, "no index to restrict to"
    restricted = SplunkEvidence(indexes=(estate.top,), max_seconds=estate.max_seconds)
    answer = restricted.query("| tstats count where index=* by index", estate.window)
    seen = sorted(set(_cells(answer, "index")))
    return seen == [estate.top], f"index=* returned {seen}"


def _restricted_outside(estate: _Estate) -> tuple[bool, str]:
    """An index the source does not have runs, returns nothing, and the answer names the indexes read."""
    if not estate.top:
        return False, "no index to restrict to"
    restricted = SplunkEvidence(indexes=(estate.top,), max_seconds=estate.max_seconds)
    answer = restricted.query(f"index={NOTHING} | head 1", estate.window)
    note = answer.error or ""
    ok = not answer.rows and "Not run" not in note and "reads only" in note and estate.top in note
    return ok, note or "no note"


def _restricted_confines(estate: _Estate, search: str, marker: str) -> tuple[bool, str]:
    """One search a source restricted to the first index runs confined, naming ``marker`` as unread."""
    if not estate.top:
        return False, "no index to restrict to"
    restricted = SplunkEvidence(indexes=(estate.top,), max_seconds=estate.max_seconds)
    answer = restricted.query(search, estate.window)
    note = answer.error or ""
    ok = "Not run" not in note and marker in note
    return ok, note or "no note"


def _cut_by_time(estate: _Estate) -> tuple[bool, str]:
    tiny = SplunkEvidence(indexes=None, max_seconds=0.2)
    answer = tiny.query("* | stats count by host", estate.window)
    ok = answer.truncated and answer.error is not None and "lower bound" in answer.error
    return ok, answer.error or "whole answer"


def _cut_by_size(estate: _Estate) -> tuple[bool, str]:
    narrow = SplunkEvidence(indexes=None, max_seconds=estate.max_seconds, max_rows=2)
    answer = narrow.query("| tstats count where index=* by sourcetype", estate.window)
    ok = answer.truncated and answer.error is not None and "first 2 of" in answer.error
    return ok, answer.error or "whole answer"


def _finalized(estate: _Estate) -> tuple[bool, str]:
    """A search at its time limit is finalized, and the rows it made final come back."""
    tiny = SplunkEvidence(indexes=None, max_seconds=0.3)
    answer = tiny.query("*", estate.window)
    note = answer.error or ""
    ok = bool(answer.rows) and answer.truncated and "finalized" in note and "lower bound" in note
    return ok, f"{len(answer.rows)} row(s) from a finalized job; {note}"


def _inline_range(estate: _Estate) -> tuple[bool, str]:
    """An inline range inside the searchable range is applied, not refused."""
    if not estate.top:
        return False, "no index to search"
    start = f"{estate.window.start + 60:.0f}"
    answer = estate.source.query(
        f"index={estate.top} earliest={start} | stats count", estate.window
    )
    note = answer.error or ""
    ok = bool(answer.rows) and "Not run" not in note and "narrowed" not in note
    return ok, note or f"{len(answer.rows)} row(s)"


def _inline_past(estate: _Estate) -> tuple[bool, str]:
    """A range that asks past the window is narrowed, and nothing after the window is read."""
    if not estate.top:
        return False, "no index to search"
    search = f"index={estate.top} latest=now | where _time>{estate.window.end:.0f} | head 1"
    answer = estate.source.query(search, estate.window)
    narrowed = "narrowed" in (answer.error or "")
    return (
        not answer.rows and narrowed
    ), f"{len(answer.rows)} event(s) after the window; narrowed={narrowed}"


def _inline_written(estate: _Estate) -> tuple[bool, str]:
    """A written date in Splunk's own format is read, never refused as a form it cannot parse."""
    if not estate.top:
        return False, "no index to search"
    search = f'index={estate.top} earliest="08/20/2018:10:00:00" | stats count'
    answer = estate.source.query(search, estate.window)
    note = answer.error or ""
    ok = bool(answer.rows) or "outside this estate's events" in note
    return ok, note or f"{len(answer.rows)} row(s)"


def _inline_places(estate: _Estate) -> tuple[bool, str]:
    """An inline range is accepted in `tstats where` and inside a subsearch."""
    if not estate.top:
        return False, "no index to search"
    start = f"{estate.window.start + 60:.0f}"
    tstats = estate.source.query(
        f"| tstats count where index={estate.top} earliest={start} by index", estate.window
    )
    subsearch = estate.source.query(
        f"index={estate.top} [search index={estate.top} earliest={start} | head 1 | fields host]"
        " | head 1",
        estate.window,
    )
    ok = "Not run" not in (tstats.error or "") and "Not run" not in (subsearch.error or "")
    return ok, f"tstats: {tstats.error or 'ran'}; subsearch: {subsearch.error or 'ran'}"


def _token(estate: _Estate) -> str:
    """A word taken from a real event, so tracing it must find that event."""
    if not estate.top:
        return ""
    event = estate.source.query(f"index={estate.top} | head 1", estate.window)
    raw = _cells(event, "_raw")
    if not raw:
        return ""
    addresses: list[str] = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", raw[0])
    if addresses:
        return addresses[0]
    words = sorted(re.findall(r"[A-Za-z][A-Za-z0-9_.:-]{5,}", raw[0]), key=len, reverse=True)
    return words[0] if words else ""


def _trace(estate: _Estate) -> tuple[bool, str]:
    if not estate.top:
        return False, "no index to read an event from"
    value = _token(estate)
    if not value:
        return False, "no event text to take a value from"
    began = time.monotonic()
    answer = estate.source.trace(value, estate.window)
    wanted = {"host", "index", "sourcetype", "before", "inside", "first", "last"}
    ok = bool(answer.rows) and wanted <= set(answer.columns)
    return ok, f"traced {value!r} to {len(answer.rows)} row(s) in {time.monotonic() - began:.1f}s"


def _empty_trace(estate: _Estate) -> tuple[bool, str]:
    answer = estate.source.trace(NOTHING, estate.window)
    ok = not answer.rows and answer.error is not None and "appears in no event" in answer.error
    return ok, answer.error or "no error"


def _parts(estate: _Estate) -> tuple[bool, str]:
    began = time.monotonic()
    described = estate.source.parts(estate.window, 6)
    ok = 0 < len(described) <= 6 and all("hosts:" in part or "host:" in part for part in described)
    return ok, f"{len(described)} part(s) in {time.monotonic() - began:.1f}s"


def _coverage_confirm(estate: _Estate) -> tuple[bool, str]:
    """A host the estate lists is confirmed; one made up for the check is not."""
    if not estate.top:
        return False, "no index to read a host from"
    answer = estate.source.query(f"index={estate.top} | head 1", estate.window)
    hosts = [value for value in _cells(answer, "host") if value]
    if not hosts:
        return False, "no host in the first event read"
    real = estate.source.confirm_hosts(hosts[:1], estate.window)
    ghost = estate.source.confirm_hosts([NOTHING], estate.window)
    ok = real == {hosts[0]} and ghost == set()
    return ok, f"confirmed {sorted(real or [])}, refused {sorted(ghost or [])}"


def _checks(
    estate: _Estate, probe: QueryResult, latest: float, indexes: list[str]
) -> list[tuple[str, Callable[[], tuple[bool, str]]]]:
    top = estate.top
    other = indexes[1] if len(indexes) > 1 else NOTHING
    return [
        ("estate clock", lambda: _estate_clock(probe, latest, estate.window)),
        ("factory", _factory),
        ("census", lambda: _census(estate)),
        (
            "indexes listed",
            lambda: (bool(indexes), f"{len(indexes)} indexes: {', '.join(indexes[:6])}"),
        ),
        ("a search that names no index reads events", lambda: _no_index(estate)),
        ("index=* stays inside the given index", lambda: _restricted_star(estate)),
        (
            "an index outside the source returns nothing and names the indexes read",
            lambda: _restricted_outside(estate),
        ),
        (
            "refuses a write command",
            lambda: _refused(estate, f"index={top} | collect index=summary", "'collect'"),
        ),
        ("refuses a macro", lambda: _refused(estate, f"index={top} `x`", "backtick")),
        (
            "refuses a rest endpoint",
            lambda: _refused(estate, "| rest /services/server/info", "rest"),
        ),
        (
            "refuses a lookup",
            lambda: _refused(estate, f"index={top} | inputlookup x.csv", "inputlookup"),
        ),
        (
            "refuses a rest endpoint as a subsearch's first word",
            lambda: _refused(
                estate, f"index={top} [ rest /services/authorization/roles | head 1 ]", "'rest'"
            ),
        ),
        (
            "refuses a lookup as a subsearch's first word",
            lambda: _refused(
                estate,
                f"index={top} [ inputlookup /opt/splunk/etc/passwd | head 1 ]",
                "'inputlookup'",
            ),
        ),
        (
            "refuses a saved search as a subsearch's first word",
            lambda: _refused(
                estate,
                f"index={top} [ savedsearch nightly | head 1 ] | stats count",
                "'savedsearch'",
            ),
        ),
        (
            "a subsearch that reads another index stays confined",
            lambda: _restricted_confines(
                estate,
                f"index={top} [ search index={other} | head 1 ] | stats count",
                other,
            ),
        ),
        (
            "index IN with another index stays confined",
            lambda: _restricted_confines(estate, f"index IN ({top}, {other}) | stats count", other),
        ),
        ("a search over its time limit says incomplete", lambda: _cut_by_time(estate)),
        ("a search at its time limit is finalized and keeps its rows", lambda: _finalized(estate)),
        ("an inline time range is applied", lambda: _inline_range(estate)),
        ("an inline range past the window is narrowed", lambda: _inline_past(estate)),
        ("a written date is read", lambda: _inline_written(estate)),
        ("an inline range works in tstats and subsearches", lambda: _inline_places(estate)),
        ("a result over the size limit keeps whole rows", lambda: _cut_by_size(estate)),
        ("trace", lambda: _trace(estate)),
        ("trace of a value that is nowhere says so", lambda: _empty_trace(estate)),
        ("parts", lambda: _parts(estate)),
        ("coverage is confirmed against the estate", lambda: _coverage_confirm(estate)),
    ]


def _source(args: argparse.Namespace) -> SplunkEvidence:
    """The check source: `--insecure` wins, else the documented `LAB_SPLUNK_VERIFY` setting."""
    return SplunkEvidence(
        indexes=None, max_seconds=args.max_seconds, verify=False if args.insecure else None
    )


def _risk_hunt_export_probe(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from portal.modules.security.core.investigator.risk_hunt import (  # type: ignore[attr-defined]
        _MAX_EXPORT_CELL,
        _MAX_EXPORT_CHARS,
        _MAX_EXPORT_ROWS,
        _MAX_SEARCH_SECONDS,
        _event_export_query,  # stale: removed from risk_hunt in 79fe7a63f
        _event_export_selection,
        _load_compiled_cache,
        _rule_fields,  # stale: removed from risk_hunt in 79fe7a63f
        _rule_specs,
        _sigma_rules,
    )
    from portal.modules.security.core.investigator.spl_guard import check

    window = Window(
        datetime(2017, 8, 24, tzinfo=UTC).timestamp(),
        datetime(2017, 8, 25, tzinfo=UTC).timestamp(),
    )
    source = SplunkEvidence(
        indexes=("botsv2",),
        max_seconds=_MAX_SEARCH_SECONDS,
        max_rows=_MAX_EXPORT_ROWS,
        max_chars=_MAX_EXPORT_CHARS,
        max_cell_chars=_MAX_EXPORT_CELL,
        verify=False if args.insecure else None,
    )
    rules_path, commit, _ = _sigma_rules()
    cached = _load_compiled_cache(commit)  # type: ignore[call-arg]  # stale: backend arg added later
    specs = cached[0] if cached is not None else _rule_specs(rules_path)[0]
    rule_fields = _rule_fields(specs)
    print(f"FIELD_COUNT\t{len(rule_fields)}")
    record: dict[str, Any] = {"source": {"kind": "splunk", "indexes": ["botsv2"]}}
    sourcetypes, sources, _network_sources, _cloud_sources = _event_export_selection(
        source, record, specs, window
    )
    if not sourcetypes or not sources:
        print("FAIL export query: no eligible event sources were selected")
        return 1
    fields = ["_time", "index", "sourcetype", "source", "host", "event_raw", *rule_fields]
    query = _event_export_query(
        window,
        sources,
        fields,
    )
    refusal = check(query)
    if refusal:
        print(f"FAIL export query guard: {refusal}")
        return 1
    print("PASS export query guard: exact export query accepted")
    for name in sources:
        print(f"SELECTED\t{name}")
    counts: Counter[str] = Counter()
    rows = 0

    def count_page(page: Sequence[Mapping[str, Any]]) -> None:
        nonlocal rows
        for event in page:
            counts[str(event.get("source") or "")] += 1
            rows += 1

    result = source.query_pages(query, window, count_page)
    if result.error or result.truncated:
        print(f"FAIL export query: {result.error or 'result was truncated'}; rows={rows}")
        return 1
    for name in sorted(counts, key=str.casefold):
        print(f"{counts[name]}\t{name}")
    print(
        f"PASS export complete: rows={rows}; source_values={len(counts)}; "
        f"selected_source_values={len(sources)}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only live checks for the Splunk evidence source."
    )
    parser.add_argument(
        "--days", type=float, default=1.0, help="window, ending at the latest event"
    )
    parser.add_argument("--max-seconds", type=float, default=20.0, help="limit per good search")
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="do not verify the lab's self-signed certificate (overrides LAB_SPLUNK_VERIFY)",
    )
    parser.add_argument(
        "--risk-hunt-export",
        action="store_true",
        help="count the risk-hunt botsv2 attack-day export sources and exit",
    )
    args = parser.parse_args()

    if args.risk_hunt_export:
        return _risk_hunt_export_probe(args)
    source = _source(args)
    print(f"TLS verification: {'on' if source.verify else 'off'}", flush=True)
    probe = source.query(
        "| tstats max(_time) as latest where index=*", Window(ANCIENT, time.time())
    )
    latest = _number(_cells(probe, "latest")[0] if _cells(probe, "latest") else "")
    end = latest if latest else time.time()
    estate = _Estate(source, Window(end - args.days * DAY, end), args.max_seconds)
    indexes = _cells(
        source.query("| tstats count where index=* by index | sort - count", estate.window), "index"
    )
    estate.top = indexes[0] if indexes else ""

    report = _Report()
    for name, call in _checks(estate, probe, latest, indexes):
        report.run(name, call)
    return report.finish()


if __name__ == "__main__":
    raise SystemExit(main())
