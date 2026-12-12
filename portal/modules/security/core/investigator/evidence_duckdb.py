"""A DuckDB snapshot containing only the estate's visible events."""

from __future__ import annotations

import functools
import hashlib
import re
import time
from collections.abc import Callable, Sequence
from contextlib import ExitStack
from pathlib import Path
from threading import Event, RLock, Timer
from typing import Any, cast

import duckdb

from .evidence import QueryResult, Window
from .grouping import group_hosts

Record = dict[str, Any]


def _serial[F: Callable[..., Any]](method: F) -> F:
    """One snapshot answers one question at a time: its connection, deadline and timer are shared."""

    @functools.wraps(method)
    def one_at_a_time(self: Any, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            try:
                return method(self, *args, **kwargs)
            finally:
                if self._closing.is_set():
                    self.db.close()

    return cast(F, one_at_a_time)


_LIMITS: dict[str, str | int | float | bool | list[str]] = {
    "memory_limit": "512MB",
    "threads": "2",
    "max_temp_directory_size": "2GB",
}
_QUERY_LIMITS = {
    **_LIMITS,
    "enable_external_access": "false",
    "lock_configuration": "true",
    "allow_persistent_secrets": "false",
    "python_enable_replacements": "false",
}
_MAX_ROWS = 200
_MAX_FIELD = 65_536
_MAX_ANSWER = 262_144
_SECONDS = 90
_TRAILING_LIMIT = re.compile(r"\blimit\s+\d+\s*(?:offset\s+\d+\s*)?;?\s*$", re.I)


def _snapshot(estate: Path, window: Window, target: Path) -> None:
    partial = target.with_suffix(".building")
    partial.unlink(missing_ok=True)
    Path(f"{partial}.wal").unlink(missing_ok=True)
    with duckdb.connect(str(partial), config=_LIMITS) as db:
        literal = str(estate.resolve(strict=True)).replace("'", "''")
        db.execute(f"ATTACH '{literal}' AS estate (READ_ONLY)")
        db.execute("SET enable_external_access=false")
        fields = {r[0] for r in db.execute("DESCRIBE estate.main.events").fetchall()}
        index = ', "index"' if "index" in fields else ""
        db.execute(
            f"CREATE TABLE events AS SELECT t, host, source, raw{index} "
            "FROM estate.main.events WHERE epoch(t) < ?",
            [window.end],
        )
    partial.replace(target)


def _cell(value: object) -> str:
    text = "NULL" if value is None else str(value)
    if len(text) > _MAX_FIELD:
        return f"{text[:_MAX_FIELD]} …[cut: longer than {_MAX_FIELD} characters]"
    return text


def _cut_row(cells: list[str], budget: int) -> list[str]:
    kept: list[str] = []
    used = 0
    for cell in cells:
        room = max(0, budget - used)
        if len(cell) > room:
            cell = f"{cell[:room]} …[cut: row longer than {budget} characters]"
        kept.append(cell)
        used += len(cell)
    return kept


def _bounded(relation: duckdb.DuckDBPyRelation, started: float) -> QueryResult:
    columns = tuple(" ".join(str(name).split())[:128] for name in relation.columns[:32])
    projection = ", ".join(
        f"left(cast(#{i} as varchar), {_MAX_FIELD + 1})" for i in range(1, len(columns) + 1)
    )
    cursor = relation.limit(_MAX_ROWS + 1).project(projection)
    rows: list[tuple[str, ...]] = []
    truncated = False
    size = 0
    for row in cursor.fetchall():
        if len(rows) == _MAX_ROWS:
            truncated = True
            break
        cells = [_cell(value) for value in row[: len(columns)]]
        row_size = sum(len(cell) for cell in cells) + len(cells) - 1
        if size + row_size > _MAX_ANSWER:
            if rows:
                truncated = True
                break
            cells = _cut_row(cells, _MAX_ANSWER)
            row_size = sum(len(cell) for cell in cells) + len(cells) - 1
            truncated = True
        rows.append(tuple(cells))
        size += row_size
    absent = not rows and not truncated
    if truncated:
        state = "TRUNCATED"
    elif absent:
        state = "NO_ROWS"
    else:
        state = "ROWS"
    return QueryResult(
        columns, tuple(rows), truncated, time.monotonic() - started, None, absent, state
    )


class DuckDBEvidence(ExitStack):
    language = "DuckDB SQL"
    guide = (
        "Use SELECT over events(t TIMESTAMP UTC, host VARCHAR, source VARCHAR, raw VARCHAR). "
        "Raw contains original event text. Aggregate for coverage, then read individual rows. "
        "Answers show whole rows, up to 200 rows; any field longer than 65536 characters is cut "
        "in place and says so. A reply shows as much of an answer as fits; more continues it."
    )

    def __init__(self, estate: Path, window: Window, snapshot: Path):
        super().__init__()
        self.window = window
        identity = f"{estate.resolve()} {window.end!r}".encode()
        snapshot = snapshot.with_stem(
            f"{snapshot.stem}-{hashlib.sha256(identity).hexdigest()[:16]}"
        )
        if not snapshot.exists():
            _snapshot(estate, window, snapshot)
        self.db = duckdb.connect(str(snapshot), read_only=True, config=_QUERY_LIMITS)
        self._closing = Event()
        self.callback(self._close_snapshot)
        self.deadline = 0.0
        self._lock = RLock()
        self.has_index = "index" in {r[0] for r in self.db.execute("describe events").fetchall()}
        if self.has_index:
            self.guide += ' The "index" column names the originating index.'

    def _close_snapshot(self) -> None:
        """A cancelled read may still own the connection; let it close on its way out."""
        self._closing.set()
        if self._lock.acquire(blocking=False):
            try:
                self.db.close()
            finally:
                self._lock.release()

    @_serial
    def census(self, window: Window) -> str:
        index = '"index", ' if self.has_index else ""
        period_counts = (
            f"count(*) filter (where epoch(t) < {window.start!r}) history_events, "
            f"count(*) filter (where epoch(t) >= {window.start!r}) window_events"
        )
        queries = [
            f"SELECT count(distinct source) sources, count(distinct host) hosts, {period_counts} FROM events",
            f"SELECT {index}source, count(distinct host) hosts, {period_counts} FROM events GROUP BY ALL ORDER BY window_events DESC, {index}source",
            f"SELECT host, count(distinct source) sources, {period_counts} FROM events GROUP BY ALL ORDER BY window_events DESC, host",
        ]
        lines = []
        for sql in queries:
            result = self.query(sql, window)
            if result.error:
                raise ValueError(result.error)
            lines.extend([" | ".join(result.columns), *(" | ".join(r) for r in result.rows)])
            if result.truncated:
                lines.append("[breakdown truncated; query events for the rest]")
        return "\n".join(lines)

    def _is_one_select(self, text: str) -> bool:
        if len(text) > 16000:
            return False
        statements = self.db.extract_statements(text)
        return len(statements) == 1 and statements[0].type == duckdb.StatementType.SELECT

    @_serial
    def _part_groups(self, window: Window, most: int) -> tuple[list[list[str]], Record]:
        """Hosts that log alike, grouped by which sources they send and how much, never by meaning."""
        key = (window.start, window.end, most)
        cache = getattr(self, "_parts_cache", None)
        if cache and cache[0] == key:
            return cache[1], cache[2]
        sql = (
            "SELECT host, source, count(*) AS n FROM events "
            f"WHERE epoch(t) >= {window.start!r} GROUP BY ALL ORDER BY n DESC LIMIT 5000"
        )
        timer = Timer(_SECONDS, self.db.interrupt)
        timer.start()
        try:
            rows = self.db.sql(sql).fetchall()
        except duckdb.Error:
            rows = []
        finally:
            timer.cancel()
            timer.join()
        by_host: Record = {}
        for host, source, count in rows:
            by_host.setdefault(str(host), {})[str(source)] = int(count)
        groups = group_hosts(by_host, most)
        hosts = [list(group.hosts) for group in groups]
        self._parts_cache = (key, hosts, by_host)
        return hosts, by_host

    def part_hosts(self, window: Window, most: int) -> tuple[tuple[str, ...], ...]:
        hosts, _ = self._part_groups(window, most)
        return tuple(tuple(group) for group in hosts)

    def parts(self, window: Window, most: int) -> tuple[str, ...]:
        """At most ``most`` parts of hosts that log alike, each described in full with counts."""
        hosts, by_host = self._part_groups(window, most)
        texts = []
        for group in hosts:
            totals: dict[str, int] = {}
            for host in group:
                for source, count in by_host.get(host, {}).items():
                    totals[source] = totals.get(source, 0) + count
            more = f" and {len(group) - 80} more" if len(group) > 80 else ""
            lines = [f"Hosts: {', '.join(group[:80])}{more}", "Sources and events in the window:"]
            lines.extend(
                f"{source} | {count}"
                for source, count in sorted(totals.items(), key=lambda item: -item[1])[:90]
            )
            texts.append("\n".join(lines))
        return tuple(texts)

    @_serial
    def trace(self, value: str, window: Window) -> QueryResult:
        """Everywhere one exact value appears: host, source, events before and inside the window, first and last time."""
        started = time.monotonic()
        self.deadline = started + _SECONDS
        timer = Timer(_SECONDS, self.db.interrupt)
        timer.start()
        try:
            if window != self.window:
                raise ValueError("expected the investigation window")
            text = str(value).strip()
            if len(text) < 3:
                raise ValueError("give an exact value of at least 3 characters")
            literal = text.replace("'", "''")
            sql = (
                "SELECT host, source, "
                f"count(*) FILTER (WHERE epoch(t) < {window.start!r}) AS before, "
                f"count(*) FILTER (WHERE epoch(t) >= {window.start!r}) AS inside, "
                "min(t) AS first, max(t) AS last, "
                f"count(distinct floor(epoch(t)/86400)) FILTER (WHERE epoch(t) < {window.start!r}) "
                "AS before_days FROM events "
                f"WHERE strpos(raw, '{literal}') > 0 OR strpos(host, '{literal}') > 0 "
                f"OR strpos(source, '{literal}') > 0 "
                "GROUP BY ALL ORDER BY inside DESC, host, source"
            )
            return _bounded(self.db.sql(sql), started)
        except (duckdb.Error, ValueError) as exc:
            return QueryResult(
                (), (), False, time.monotonic() - started, str(exc)[:500], False, "ERROR"
            )
        finally:
            timer.cancel()
            timer.join()

    @_serial
    def confirm_hosts(self, hosts: Sequence[str], window: Window) -> set[str] | None:
        """Which of ``hosts`` the snapshot itself holds a window event for; None when it cannot say."""
        if not hosts:
            return set()
        names = ", ".join("'" + str(host).replace("'", "''") + "'" for host in list(hosts)[:200])
        sql = f"SELECT DISTINCT host FROM events WHERE epoch(t) >= {window.start!r} AND host IN ({names})"
        return self._distinct(sql, "host")

    @_serial
    def estate_hosts(self, window: Window) -> int | None:
        """How many hosts the snapshot holds a window event for, or None when counting fails."""
        found = self._distinct(
            f"SELECT count(DISTINCT host) AS n FROM events WHERE epoch(t) >= {window.start!r}", "n"
        )
        return int(next(iter(found))) if found else None

    @_serial
    def _distinct(self, sql: str, column: str) -> set[str] | None:
        timer = Timer(_SECONDS, self.db.interrupt)
        timer.start()
        try:
            return {str(row[0]) for row in self.db.execute(sql).fetchall()}
        except duckdb.Error:
            return None
        finally:
            timer.cancel()
            timer.join()

    @_serial
    def query(self, text: str, window: Window) -> QueryResult:
        started = time.monotonic()
        self.deadline = started + _SECONDS
        timer = Timer(_SECONDS, self.db.interrupt)
        timer.start()
        try:
            if window != self.window or not self._is_one_select(text):
                raise ValueError("expected one read-only SELECT inside the investigation window")
            return _bounded(self.db.sql(text), started)
        except (duckdb.Error, ValueError) as exc:
            return QueryResult(
                (), (), False, time.monotonic() - started, str(exc)[:500], False, "ERROR"
            )
        finally:
            timer.cancel()
            timer.join()

    @_serial
    def count_without_limit(self, text: str, window: Window) -> int | None:
        """Count the matches a trailing LIMIT hides, best effort, inside the query's own deadline."""
        match = _TRAILING_LIMIT.search(text)
        remaining = self.deadline - time.monotonic()
        if not match or window != self.window or remaining < 2:
            return None
        inner = text[: match.start()].strip().rstrip(";")
        timer = Timer(remaining, self.db.interrupt)
        timer.start()
        try:
            if not self._is_one_select(inner):
                return None
            value = self.db.execute(f"select count(*) from ({inner})").fetchone()
            return int(value[0]) if value else None
        except (duckdb.Error, ValueError, TypeError):
            return None
        finally:
            timer.cancel()
            timer.join()
