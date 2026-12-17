"""Deterministic typed investigative pivots; Python authors every SPL query."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from portal.modules.security.core.investigator import spl_guard

from .evidence import (
    PACK_ROW_LIMIT,
    PACK_TOKEN_LIMIT,
    PLAN_TIMELINE_NAME,
    BudgetReachedError,
    EvidenceCollector,
    EvidencePack,
    EvidenceSection,
    QueryResult,
    Window,
    _cell_items,
    _clean_rows,
    _lead_constraint,
    _quote,
    _time,
    enrich_derived_rows,
    extract_xml_event_fields,
    rows_from,
    sparse_raw_snippet,
    sparse_table_columns,
)

MAX_PIVOTS = 3
PIVOT_ROW_CAP = 12
PIVOT_TEMPORAL_CAP = 15
QUERY_RESERVE = 2
TERM_CHARS = 160
PIVOT_ROW_HEADROOM = 90
PIVOT_TOKEN_HEADROOM = 12_000
TIMELINE_CAP = 80
_SPLUNK_TIME = "%m/%d/%Y %H:%M:%S.%f"
_PIVOT_ROW_ID = re.compile(r"^P(\d+)$")

PIVOT_TOOLS = {
    "pivot_process_tree": (
        "parent/child process, image, command line and script-block events for a binary or command"
    ),
    "pivot_user_session": (
        "authentication and post-login process, osquery and audit activity for an account or uid"
    ),
    "pivot_network_peer": "all telemetry across sourcetypes for a discovered IP, host or domain",
    "pivot_web_or_app": (
        "HTTP, access, MySQL and application logs for a URI, cookie, scanner or webshell path"
    ),
    "pivot_sourcetype_slice": (
        "a targeted raw slice of one sourcetype named in the pack, optional filter_term"
    ),
    "pivot_temporal_window": ("chronological cross-sourcetype slice around a cited _time anchor"),
}

READER_PROTOCOL = (
    'Pivot protocol: instead of judging, you may return {"needs_pivot": true, "hypotheses": '
    '[competing malicious and benign explanations], "pivot_requests": [...]} with at most '
    "3 requests when the pack holds a lead that needs more telemetry. Each request has tool, "
    "row_id and key. tool is one of "
    + "; ".join(f"{name} ({text})" for name, text in PIVOT_TOOLS.items())
    + ". row_id cites a pack row such as R12 and key names a field present in that row (for "
    "example _time, DestinationIp, sourcetype, Image, eventName, uid); the pivot value is "
    "read from that cited cell, so never supply values yourself. pivot_sourcetype_slice "
    "accepts an optional filter_term and pivot_temporal_window optional minutes_before and "
    "minutes_after. When the evidence is already decisive, or the lead is clearly benign "
    "with positive ordinary rows, request no pivots and return the full four-axis "
    "assessment (activity_assessment, compromise_assessment, "
    'indicators_and_techniques, scope_and_pivots); NEVER return {"needs_pivot": false} alone.'
)


@dataclass(frozen=True)
class PivotRequest:
    """One validated typed pivot; the value was read from the cited pack row."""

    tool: str
    row_id: str
    key: str
    value: str
    filter_term: str = ""
    minutes_before: int = 5
    minutes_after: int = 10


@dataclass
class PivotCeiling:
    """One pivot-evidence allowance shared by every pivot round of an investigation."""

    rows: int
    tokens: int
    sections: list[EvidenceSection] = field(default_factory=list)

    @classmethod
    def capture(cls, pack: EvidencePack) -> PivotCeiling:
        """Baseline taken once before an investigation's first pivot round."""
        return cls(
            rows=len(pack.references),
            tokens=max(1, (len(pack.prompt_text()) + 3) // 4),
        )


def _clean_term(value: Any) -> str:
    return re.sub(r"[\r\n]+", " ", str(value or "").strip())[:TERM_CHARS]


def _clamped_minutes(value: Any, default: int) -> int:
    try:
        return max(0, min(120, int(float(value))))
    except (TypeError, ValueError):
        return default


def time_value(value: Any) -> float | None:
    """Parse an epoch or Splunk-rendered _time cell into UTC epoch seconds."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    candidate = text.replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(candidate)
    except ValueError:
        try:
            moment = datetime.strptime(candidate, _SPLUNK_TIME)
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.timestamp()


def _wildcard(value: str) -> str:
    inner = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"*{inner}*"'


def _rows_tail(cap: int, extra: tuple[str, ...] = ()) -> str:
    return f"{sparse_raw_snippet()} | table {sparse_table_columns(extra)} | head {cap}"


#: Actor/source role, then the fields that say which family an event belongs to.
_ACTOR_FIELDS = (
    "clientip",
    "client_ip",
    "c_ip",
    "cip",
    "src",
    "src_ip",
    "srcip",
    "SourceIp",
    "source_ip",
    "sourceIPAddress",
)
_DEST_FIELDS = (
    "dest",
    "dest_ip",
    "destip",
    "DestinationIp",
    "DestinationHostname",
    "dhost",
    "host",
)
_FAMILY_MARKERS = {
    "web": (
        "clientip",
        "client_ip",
        "c_ip",
        "cip",
        "uri",
        "uri_path",
        "cs_uri_stem",
        "http_method",
    ),
    "ids": ("signature", "signature_id", "ids_type"),
    "auth": ("user", "src_user", "Account_Name", "TargetUserName", "uid"),
    "flow": ("bytes", "bytes_in", "bytes_out", "packets", "src_ip", "dest_ip", "dest"),
    "dns": (
        "dns_query",
        "dns.rrname",
        "dns.rrtype",
        "dns.type",
        "qtype_name",
        "rrname",
        "query",
        "answer",
        "answers",
    ),
}
_CENSUS_CAP = 40


def _or_equals(fields: tuple[str, ...], value: str) -> str:
    quoted = _quote(value)
    return "(" + " OR ".join(f"{name}={quoted}" for name in fields) + ")"


def _or_present(fields: tuple[str, ...]) -> str:
    return "(" + " OR ".join(f"isnotnull({name})" for name in fields) + ")"


def _family_case() -> str:
    parts = [
        f'{_or_present(tuple(_FAMILY_MARKERS[name]))}, "{name}"'
        for name in ("dns", "web", "ids", "auth")
    ]
    parts.append('1=1, "flow"')
    return "case(" + ", ".join(parts) + ")"


def counterpart_census_spl(index: str, start: float, end: float, value: str) -> str:
    """One aggregate: the actor's events, dest fan-in and first/last seen by family and dest."""
    dest = "coalesce(" + ", ".join(_DEST_FIELDS) + ")"
    src = "coalesce(" + ", ".join(_ACTOR_FIELDS) + ")"
    src_or = " OR ".join(f"{name}=*" for name in _ACTOR_FIELDS)
    dest_or = " OR ".join(f"{name}=*" for name in _DEST_FIELDS)
    return (
        f"index={_quote(index)} {_time(start, end)} ({src_or}) ({dest_or}) "
        f"| eval casefile_family={_family_case()} "
        f"| eval casefile_dest={dest} | eval casefile_src={src} "
        f"| eval casefile_hit=if({_or_equals(_ACTOR_FIELDS, value)}, 1, 0) "
        "| eval casefile_first=if(casefile_hit=1, _time, 1e15) "
        "| eval casefile_last=if(casefile_hit=1, _time, 0) "
        "| stats sum(casefile_hit) as events count as dest_events "
        "dc(casefile_src) as dest_sources min(casefile_first) as first_seen "
        "max(casefile_last) as last_seen by casefile_family casefile_dest "
        "| where events > 0 "
        f"| sort {_CENSUS_CAP} -events"
    )


def counterpart_read_spl(
    index: str, start: float, end: float, value: str, family: str, dest: str
) -> str:
    """Rows where the value is the actor in one family at one dest host."""
    markers = _FAMILY_MARKERS.get(family, _FAMILY_MARKERS["flow"])
    return (
        f"index={_quote(index)} {_time(start, end)} {_or_equals(_ACTOR_FIELDS, value)} "
        f"{_or_equals(_DEST_FIELDS, dest)} | where {_or_present(markers)} "
        f"{_rows_tail(PIVOT_ROW_CAP, (*_ACTOR_FIELDS, *_DEST_FIELDS))}"
    )


def next_pivot_number(references: dict[str, Any]) -> int:
    highest = 0
    for row_id in references:
        match = _PIVOT_ROW_ID.match(str(row_id))
        if match:
            highest = max(highest, int(match.group(1)))
    return highest + 1


def _posix_source(value: str) -> bool:
    """A source path. A sourcetype that contains both ':' and '/' stays a sourcetype."""
    return "/" in value and ":" not in value


def _extract_value(raw_value: Any, filter_term: str, *, raw_event: bool = False) -> str:
    """Extract a scalar from a native or serialized Splunk multivalue cell.

    For a Splunk multivalue cell (list/tuple), if *filter_term* matches one item
    (case-insensitive substring) pick that item; otherwise pick the first
    non-empty item.  For a scalar, return the cleaned string.

    Returns the **full** string (truncation is applied later by the caller
    once the grounded filter_term check has run).
    """
    if raw_event:
        return re.sub(r"[\r\n]+", " ", str(raw_value or "").strip())
    items = _cell_items(list(raw_value) if isinstance(raw_value, tuple) else raw_value)
    if not items:
        return ""
    match = next(
        (item for item in items if filter_term and filter_term.casefold() in item.casefold()),
        items[0],
    )
    return re.sub(r"[\r\n]+", " ", match)


def _slice_clause(key: str, value: str) -> str:
    """Return an exact-match field clause for source or sourcetype.

    If *key* names a source field ("source" / "sources"), or the value looks
    like a POSIX path ("/" present, no ":"), emit ``source=<quoted value>``
    with **no leading wildcard** so ``spl_guard`` and Splunk accept the exact
    field filter.

    Otherwise the value is treated as a sourcetype name.
    """
    if key.casefold() in {"source", "sources"} or _posix_source(value):
        return f"source={_quote(value)}"
    return f"sourcetype={_quote(value)}"


def parse_requests(
    answer: dict[str, Any], references: dict[str, dict[str, Any]]
) -> list[PivotRequest]:
    """Validate model pivot requests; values come from the cited rows, never the model."""
    raw = answer.get("pivot_requests")
    if not isinstance(raw, list):
        return []
    requests: list[PivotRequest] = []
    seen: set[tuple[str, str, str]] = set()
    for item in raw:
        if len(requests) >= MAX_PIVOTS:
            break
        if not isinstance(item, dict):
            continue
        tool = str(item.get("tool", ""))
        if tool not in PIVOT_TOOLS:
            continue
        row_id = str(item.get("row_id", ""))
        reference = references.get(row_id, {})
        if not isinstance(reference, dict):
            continue
        row = reference.get("raw_row")
        if not isinstance(row, dict):
            row = reference.get("row")
        if not isinstance(row, dict) or row.get("_casefile_summary") is True:
            continue
        key = str(item.get("key", "")).strip()
        if not key or key not in row:
            continue
        raw_value = row.get(key)
        filter_term = _clean_term(item.get("filter_term"))
        raw_text = _extract_value(raw_value, filter_term, raw_event=key == "_raw")
        value = raw_text[:TERM_CHARS]
        # Grounded filter_term: match against full authoritative raw_text before truncation
        if (
            len(filter_term) >= 3
            and (key == "_raw" or len(raw_text) > 80 or raw_text.startswith("["))
            and filter_term.lower() in raw_text.lower()
        ):
            value = filter_term
        marker = (tool, row_id, key)
        if not value or marker in seen:
            continue
        seen.add(marker)
        requests.append(
            PivotRequest(
                tool=tool,
                row_id=row_id,
                key=key,
                value=value,
                filter_term=filter_term,
                minutes_before=_clamped_minutes(item.get("minutes_before"), 5),
                minutes_after=_clamped_minutes(item.get("minutes_after"), 10),
            )
        )
    return requests


class PivotRunner:
    """Execute validated pivots as fixed SPL under the shared query budget."""

    def __init__(
        self,
        collector: EvidenceCollector,
        pack: EvidencePack,
        seed: dict[str, Any] | None,
        ceiling: PivotCeiling | None = None,
    ) -> None:
        self.collector, self.pack, self.seed = collector, pack, seed
        self._ceiling = ceiling if ceiling is not None else PivotCeiling.capture(pack)
        self._next = 1 + max(
            (
                int(match.group(1))
                for row_id in pack.references
                if (match := _PIVOT_ROW_ID.match(str(row_id)))
            ),
            default=0,
        )
        self._rows_added = 0
        self.sections = self._ceiling.sections

    def execute(self, requests: list[PivotRequest]) -> list[dict[str, Any]]:
        return [self._execute_one(request) for request in requests]

    def _constraint(self) -> str:
        return _lead_constraint(self.pack.entity_type, self.pack.entity, self.seed)

    def _base(
        self,
        constraint: str = "",
        start: float | None = None,
        end: float | None = None,
    ) -> str:
        window_start = self.pack.start if start is None else start
        window_end = self.pack.end if end is None else end
        head = (
            f"index={_quote(self.pack.index)} {_time(window_start, window_end)}"
            f"{' ' + constraint if constraint else ''}"
        )
        return head + " "

    def _run(self, spl: str, cap: int) -> QueryResult:
        return self.collector.query(spl, row_limit=cap)

    def _add_section(self, name: str, result: QueryResult, cap: int, spl: str) -> EvidenceSection:
        rows = sorted(
            _clean_rows([extract_xml_event_fields(row) for row in rows_from(result)]),
            key=_chronological,
        )
        window = Window(self.pack.start, self.pack.end)
        section = self.pack.add_rows(
            name,
            rows,
            self._next,
            result.error,
            self.collector._limits(window, cap, result.seconds, cap) | {"spl": spl},
            display_limit=cap,
            id_prefix="P",
        )
        self._next += len(section.rows)
        self._rows_added += len(section.rows)
        self.sections.append(section)
        self._trim_to_ceilings()
        return section

    def _over_ceilings(self) -> bool:
        tokens = max(1, (len(self.pack.prompt_text()) + 3) // 4)
        row_limit = max(PACK_ROW_LIMIT, self._ceiling.rows + PIVOT_ROW_HEADROOM)
        token_limit = max(PACK_TOKEN_LIMIT, self._ceiling.tokens + PIVOT_TOKEN_HEADROOM)
        return tokens > token_limit or len(self.pack.references) > row_limit

    def _trim_to_ceilings(self) -> None:
        """Drop the newest pivot rows first; sections already rendered to the planner never change."""
        while True:
            section = next(
                (
                    item
                    for item in reversed(self.sections)
                    if item.rows and not self.pack.section_baked(item)
                ),
                None,
            )
            if section is None or not self._over_ceilings():
                break
            row_id = section.row_ids.pop()
            section.rows.pop()
            self.pack.references.pop(row_id, None)
            section.truncated = True
            section.status = "partial"
            section.error = "pivot rows trimmed to the evidence-pack row or token ceiling"

    def _budget_left(self) -> bool:
        return self.collector.budget.query_limit - self.collector.budget.queries > QUERY_RESERVE

    def _execute_one(self, request: PivotRequest) -> dict[str, Any]:
        receipt: dict[str, Any] = {
            "tool": request.tool,
            "args": _receipt_args(request),
            "rows_returned": 0,
            "rows_kept": 0,
            "zero_reason": None,
        }
        before = self._rows_added
        before_sections = len(self.sections)
        if not self._budget_left():
            receipt["zero_reason"] = "TRUNCATED"
            receipt["args"]["skipped"] = "query_reserve"
            return receipt
        try:
            reason = self._dispatch(request)
        except BudgetReachedError:
            reason = "TRUNCATED"
            receipt["args"]["skipped"] = "query_reserve_stopped"
        receipt["rows_returned"] = self._rows_added - before
        receipt["rows_kept"] = sum(len(s.rows) for s in self.sections[before_sections:])
        receipt["zero_reason"] = reason if receipt["rows_returned"] == 0 else None
        return receipt

    def _dispatch(self, request: PivotRequest) -> str | None:
        if request.tool == "pivot_process_tree":
            return self._process_tree(request)
        if request.tool == "pivot_user_session":
            return self._user_session(request)
        if request.tool == "pivot_network_peer":
            return self._network_peer(request)
        if request.tool == "pivot_web_or_app":
            return self._web_or_app(request)
        if request.tool == "pivot_sourcetype_slice":
            return self._sourcetype_slice(request)
        return self._temporal_window(request)

    def _field_then_raw(self, request: PivotRequest, field_spl: str, raw_spl: str) -> str | None:
        name = f"Pivot {request.tool}: {request.value}"
        field_result = self._run(field_spl, PIVOT_ROW_CAP)
        field = self._add_section(name, field_result, PIVOT_ROW_CAP, field_spl)
        if field.rows:
            return None
        raw_result = self._run(raw_spl, PIVOT_ROW_CAP)
        control = self._add_section(name, raw_result, PIVOT_ROW_CAP, raw_spl)
        if control.rows and field_result.absent:
            reason = "FIELD_NOT_EXTRACTED"
        elif field_result.truncated or raw_result.truncated:
            reason = "TRUNCATED"
        elif field_result.absent and raw_result.absent:
            reason = "NO_ROWS"
        else:
            reason = "QUERY_ERROR"
        self.pack.record_zero_control(
            {
                "tool": request.tool,
                "reason": reason,
                "detail": (
                    f"field pivot {request.key}={request.value!r} returned 0 rows; "
                    + (
                        "raw-term control returned rows"
                        if control.rows
                        else "raw-term control returned 0 rows"
                    )
                ),
                "field_note": field_result.error or "",
                "raw_note": raw_result.error or "",
            }
        )
        return reason

    def _single(self, request: PivotRequest, spl: str) -> str | None:
        section = self._add_section(
            f"Pivot {request.tool}: {request.value}",
            self._run(spl, PIVOT_ROW_CAP),
            PIVOT_ROW_CAP,
            spl,
        )
        if section.rows:
            return None
        reason = "QUERY_ERROR" if section.query_error else "NO_ROWS"
        self.pack.record_zero_control(
            {
                "tool": request.tool,
                "reason": reason,
                "detail": f"sourcetype slice {request.value!r} returned 0 rows",
                "error": section.query_error or "",
            }
        )
        return reason

    def _process_tree(self, request: PivotRequest) -> str | None:
        value = _quote(request.value)
        variants = " OR ".join(
            (
                f"Image={value}",
                f"ParentImage={value}",
                f"NewProcessName={value}",
                f"ProcessName={value}",
                f"exe={value}",
                f"comm={value}",
                f"CommandLine={_wildcard(request.value)}",
                f"ParentCommandLine={_wildcard(request.value)}",
                f"ScriptBlockText={_wildcard(request.value)}",
                f"proctitle={_wildcard(request.value)}",
            )
        )
        lineage_first = (
            " | eval casefile_lineage=if(isnotnull(ParentImage) OR "
            "isnotnull(ParentProcessGuid) OR isnotnull(ppid), 1, 0)"
            f" | sort {PIVOT_ROW_CAP} -casefile_lineage -_time"
        )
        tail = lineage_first + _rows_tail(PIVOT_ROW_CAP)
        field_spl = self._base(self._constraint()) + f"({variants})" + tail
        raw_spl = self._base(self._constraint()) + _quote(request.value) + tail
        return self._field_then_raw(request, field_spl, raw_spl)

    def _user_session(self, request: PivotRequest) -> str | None:
        value = _quote(request.value)
        variants = " OR ".join(
            (
                f"User={value}",
                f"Account_Name={value}",
                f"TargetUserName={value}",
                f"src_user={value}",
                f"SourceUserName={value}",
                f"userIdentity.userName={value}",
                f"uid={value}",
                f"auid={value}",
                f"euid={value}",
            )
        )
        field_spl = self._base(self._constraint()) + f"({variants})" + _rows_tail(PIVOT_ROW_CAP)
        raw_spl = self._base(self._constraint()) + _quote(request.value) + _rows_tail(PIVOT_ROW_CAP)
        return self._field_then_raw(request, field_spl, raw_spl)

    def _network_peer(self, request: PivotRequest) -> str | None:
        value = _quote(request.value)
        variants = " OR ".join(
            (
                f"DestinationIp={value}",
                f"SourceIp={value}",
                f"sourceIPAddress={value}",
                f"src_ip={value}",
                f"dest_ip={value}",
                f"src={value}",
                f"dest={value}",
                f"SourceHostname={value}",
                f"DestinationHostname={value}",
                f"query={value}",
                f"DestinationDomain={value}",
            )
        )
        field_spl = self._base() + f"({variants})" + _rows_tail(PIVOT_ROW_CAP)
        raw_spl = self._base() + _quote(request.value) + _rows_tail(PIVOT_ROW_CAP)
        return self._field_then_raw(request, field_spl, raw_spl)

    def _web_or_app(self, request: PivotRequest) -> str | None:
        wildcard = _wildcard(request.value)
        variants = " OR ".join(
            (
                f"uri={wildcard}",
                f"uri_path={wildcard}",
                f"url={wildcard}",
                f"cs_uri_stem={wildcard}",
                f"c_uri={wildcard}",
                f"uri_query={wildcard}",
                f"Referer={wildcard}",
            )
        )
        field_spl = self._base() + f"({variants})" + _rows_tail(PIVOT_ROW_CAP)
        raw_spl = self._base() + _quote(request.value) + _rows_tail(PIVOT_ROW_CAP)
        return self._field_then_raw(request, field_spl, raw_spl)

    def _sourcetype_slice(self, request: PivotRequest) -> str | None:
        # Skip the filter_term clause when it is part of the slice name itself:
        # the source/sourcetype filter already covers it, and a name such as a
        # source path's basename lives in metadata, not _raw, so as a raw term it
        # removes every row.
        ft = request.filter_term
        term = f" {_quote(ft)}" if ft and ft.casefold() not in request.value.casefold() else ""
        spl = self._base(self._constraint()) + _slice_clause(request.key, request.value) + term
        spl += _rows_tail(PIVOT_ROW_CAP)
        if spl_guard.check(spl):
            return self._raw_term_slice(request, term)
        reason = self._single(request, spl)
        if reason == "QUERY_ERROR":
            return self._raw_term_slice(request, term)
        return reason

    def _raw_term_slice(self, request: PivotRequest, term: str) -> str | None:
        """Raw-term search of the pivot value under the entity constraint."""
        spl = (
            self._base(self._constraint())
            + _quote(request.value)
            + term
            + _rows_tail(PIVOT_ROW_CAP)
        )
        if spl_guard.check(spl):
            self.pack.record_zero_control(
                {
                    "tool": request.tool,
                    "reason": "QUERY_ERROR",
                    "detail": f"sourcetype slice {request.value!r} was refused before search",
                    "error": spl_guard.check(spl) or "",
                }
            )
            return "QUERY_ERROR"
        return self._single(request, spl)

    def _temporal_window(self, request: PivotRequest) -> str | None:
        anchor = time_value(request.value)
        if anchor is None:
            self.pack.record_zero_control(
                {
                    "tool": request.tool,
                    "reason": "NO_ROWS",
                    "detail": f"the cited {request.key} cell {request.value!r} did not parse "
                    "as a timestamp",
                }
            )
            return "NO_ROWS"
        start = max(0.0, anchor - request.minutes_before * 60)
        end = anchor + request.minutes_after * 60
        spl = (
            self._base(self._constraint(), start, end)
            + "| sort 0 _time"
            + _rows_tail(PIVOT_TEMPORAL_CAP)
        )
        return self._single(request, spl)


def _receipt_args(request: PivotRequest) -> dict[str, Any]:
    args: dict[str, Any] = {"row_id": request.row_id, "key": request.key, "value": request.value}
    if request.filter_term:
        args["filter_term"] = request.filter_term
    if request.tool == "pivot_temporal_window":
        args["minutes_before"] = request.minutes_before
        args["minutes_after"] = request.minutes_after
    return args


def _chronological(row: dict[str, Any]) -> tuple[int, float]:
    moment = time_value(row.get("_time"))
    return (moment is None, moment if moment is not None else 0.0)


def merge_timeline(pack: EvidencePack) -> None:
    """Add a compact chronological row order across Stage-1 and pivot evidence."""
    entries: list[dict[str, Any]] = []
    for row_id, reference in pack.references.items():
        row = reference.get("row")
        if not isinstance(row, dict) or row.get("derived"):
            continue
        moment = time_value(row.get("_time"))
        if moment is None:
            continue
        entries.append(
            {"row_id": row_id, "time": moment, "sourcetype": str(row.get("sourcetype", ""))}
        )
    entries.sort(key=lambda item: (item["time"], item["row_id"]))
    if entries:
        name = PLAN_TIMELINE_NAME
        pack.sections = [section for section in pack.sections if section.name != name]
        pack.add_context(name, {"entries": entries[:TIMELINE_CAP]})


def execute_pivots(
    collector: EvidenceCollector,
    pack: EvidencePack,
    seed: dict[str, Any] | None,
    requests: list[PivotRequest],
    ceiling: PivotCeiling | None = None,
) -> list[dict[str, Any]]:
    """Run validated pivots, decode payloads, refresh summaries and merge the timeline."""
    if not requests:
        return []
    runner = PivotRunner(collector, pack, seed, ceiling)
    receipts = runner.execute(requests)
    enrich_derived_rows(pack, "Decoded pivot payloads")
    collector.refresh_result_summaries(pack)
    merge_timeline(pack)
    return receipts
