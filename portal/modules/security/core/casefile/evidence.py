"""Fixed, bounded Splunk evidence packs and no-alert discovery."""

from __future__ import annotations

import ipaddress
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, cast

from portal.modules.security.core.investigator import render, spl_guard
from portal.modules.security.core.investigator.evidence_splunk import SplunkEvidence

QUERY_LIMIT = 60
WALL_LIMIT_SECONDS = 30 * 60
QUERY_TIMEOUT_SECONDS = 30.0
ROW_LIMIT = 100
DISPLAY_LIMIT = 20
PACK_CELL_LIMIT = 2_000
MODEL_ROOTS = {
    "processes": "Endpoint.Processes",
    "authentication": "Authentication",
    "network_traffic": "Network_Traffic",
    "network_resolution": "Network_Resolution",
    "web": "Web",
    "ids": "Intrusion_Detection",
}
ENTITY_FIELDS = {
    "Endpoint.Processes": {
        "host": ("Processes.dest", "host"),
        "user": ("Processes.user",),
        "ip": ("Processes.src", "Processes.dest"),
        "hash": ("Processes.process_hash",),
        "process": ("Processes.process_name",),
    },
    "Authentication": {
        "host": ("Authentication.dest", "Authentication.src", "host"),
        "user": ("Authentication.user", "Authentication.src_user"),
        "ip": ("Authentication.src", "Authentication.dest"),
    },
    "Network_Traffic": {
        "host": ("All_Traffic.src", "All_Traffic.dest", "host"),
        "user": ("All_Traffic.user",),
        "ip": ("All_Traffic.src", "All_Traffic.dest"),
    },
    "Network_Resolution": {
        "host": ("DNS.dest", "host"),
        "user": ("DNS.user",),
        "ip": ("DNS.src", "DNS.dest", "DNS.answer"),
    },
    "Web": {
        "host": ("Web.dest", "host"),
        "user": ("Web.user",),
        "ip": ("Web.src", "Web.dest"),
    },
    "Intrusion_Detection": {
        "host": ("IDS_Attacks.dest", "IDS_Attacks.src", "host"),
        "ip": ("IDS_Attacks.src", "IDS_Attacks.dest"),
    },
}
TOOL_NAMES = (*MODEL_ROOTS, "events", "pivot")
ENTITY_TYPES = ("host", "user", "ip", "hash", "process")
_FIELD_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")


@dataclass(frozen=True)
class Window:
    """UTC epoch bounds passed to the existing Splunk client."""

    start: float
    end: float


@dataclass(frozen=True)
class QueryResult:
    """The query result fields the evidence pack consumes from the Splunk client."""

    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    truncated: bool
    seconds: float
    error: str | None = None
    absent: bool = False


class BudgetReachedError(RuntimeError):
    """The run reached its hard query or wall-time limit."""


@dataclass
class QueryBudget:
    """Measured work for one lead, shared by its pack, pivots and follow-ups."""

    began: float = field(default_factory=time.monotonic)
    queries: int = 0
    splunk_seconds: float = 0.0
    model_calls: int = 0
    model_seconds: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.began

    def check(self) -> None:
        if self.queries >= QUERY_LIMIT or self.elapsed >= WALL_LIMIT_SECONDS:
            raise BudgetReachedError("the 60-query or 30-minute hard limit was reached")

    def cost(self) -> dict[str, int | float]:
        return {
            "wall_seconds": round(self.elapsed, 3),
            "splunk_queries": self.queries,
            "splunk_seconds": round(self.splunk_seconds, 3),
            "model_calls": self.model_calls,
            "model_seconds": round(self.model_seconds, 3),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
        }


@dataclass
class EvidenceSection:
    """One named query result, including its stable row references."""

    name: str
    status: str
    rows: list[dict[str, Any]] = field(default_factory=list)
    row_ids: list[str] = field(default_factory=list)
    error: str | None = None
    truncated: bool = False


@dataclass
class EvidencePack:
    """Evidence gathered for one entity inside a fixed index and time window."""

    index: str
    entity_type: str
    entity: str
    start: float
    end: float
    sections: list[EvidenceSection] = field(default_factory=list)
    references: dict[str, dict[str, Any]] = field(default_factory=dict)
    characters: int = 0
    token_estimate: int = 0

    def add(self, name: str, result: QueryResult, first_number: int = 1) -> EvidenceSection:
        status = (
            "empty"
            if result.absent
            else "error"
            if result.error and not result.rows
            else "partial"
            if result.error or result.truncated
            else "ok"
            if result.rows
            else "empty"
        )
        shown = result.rows[:DISPLAY_LIMIT]
        truncated = result.truncated or len(result.rows) > len(shown)
        error = result.error
        if truncated:
            note = f"showing {len(shown)} rows; the source returned more or marked the result cut"
            error = f"{error}; {note}" if error else note
            status = "partial"
        section = EvidenceSection(name, status, error=error, truncated=truncated)
        for offset, raw in enumerate(shown):
            row = dict(zip(result.columns, raw, strict=False))
            row_id = f"R{first_number + offset}"
            section.rows.append(row)
            section.row_ids.append(row_id)
            self.references[row_id] = {"section": name, "row": row}
        self.sections.append(section)
        return section

    def add_rows(
        self,
        name: str,
        rows: list[dict[str, Any]],
        first_number: int,
        error: str | None = None,
    ) -> EvidenceSection:
        status = "error" if error and not rows else "ok" if rows else "empty"
        section = EvidenceSection(name, status, error=error)
        for offset, row in enumerate(rows[:DISPLAY_LIMIT]):
            row_id = f"R{first_number + offset}"
            section.rows.append(row)
            section.row_ids.append(row_id)
            self.references[row_id] = {"section": name, "row": row}
        section.truncated = len(rows) > DISPLAY_LIMIT
        if section.truncated:
            section.status = "partial"
            section.error = (
                f"{error}; rows cut before display" if error else "rows cut before display"
            )
        self.sections.append(section)
        return section

    def prompt_text(self) -> str:
        chunks = [f"index={self.index}; window={self.start:.3f}..{self.end:.3f} UTC"]
        for section in self.sections:
            chunks.append(f"## {section.name} ({section.status}; {len(section.rows)} rows)")
            if section.error:
                chunks.append(render.quote(f"Query note: {section.error}"))
            for row_id, row in zip(section.row_ids, section.rows, strict=True):
                content = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
                chunks.append(render.quote(f"[{row_id}] {content}"))
        text = "\n".join(chunks)
        self.characters = len(text)
        self.token_estimate = max(1, (self.characters + 3) // 4)
        return text

    def public(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "entity": {"type": self.entity_type, "value": self.entity},
            "sections": [
                {
                    "name": section.name,
                    "status": section.status,
                    "row_ids": section.row_ids,
                    "rows": section.rows,
                    "error": section.error,
                    "truncated": section.truncated,
                }
                for section in self.sections
            ],
            "size": {"characters": self.characters, "tokens_estimate": self.token_estimate},
        }


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _time(start: float, end: float) -> str:
    return f"earliest={start:.3f} latest={end:.3f}"


def _fields_for(model: str, entity_type: str, entity: str) -> str | None:
    fields = ENTITY_FIELDS.get(model, {}).get(entity_type, ())
    if not fields:
        return None
    return "(" + " OR ".join(f"{field}={_quote(entity)}" for field in fields) + ")"


def _tstats(
    model: str,
    aggregations: str,
    by: str,
    index: str,
    start: float,
    end: float,
    entity_type: str | None = None,
    entity: str | None = None,
) -> str:
    filters = [f"index={_quote(index)}"]
    if entity_type and entity is not None:
        match = _fields_for(model, entity_type, entity)
        if match:
            filters.append(match)
        else:
            filters.append("sourcetype=__casefile_no_match__")
    return (
        f"| tstats summariesonly=false {aggregations} from datamodel={model} "
        f"where {' AND '.join(filters)} {_time(start, end)} by {by}"
    )


class EvidenceCollector:
    """Run fixed data-model and raw-event templates under one shared budget."""

    def __init__(self, index: str, start: float, end: float, budget: QueryBudget) -> None:
        self.index, self.start, self.end, self.budget = index, start, end, budget
        self._sources: dict[str, SplunkEvidence] = {}
        self._catalog: dict[str, Any] | None = None
        self._next_reference = 1

    def _source(self, index: str | None = None) -> SplunkEvidence:
        key = index or self.index
        if key not in self._sources:
            self._sources[key] = SplunkEvidence(
                indexes=(key,),
                max_seconds=QUERY_TIMEOUT_SECONDS,
                max_rows=ROW_LIMIT,
                max_chars=24_000,
                max_cell_chars=PACK_CELL_LIMIT,
            )
        return self._sources[key]

    def query(
        self, query: str, window: Window | None = None, index: str | None = None
    ) -> QueryResult:
        self.budget.check()
        refusal = spl_guard.check(query)
        if refusal:
            return QueryResult((), (), False, 0.0, f"Not run: {refusal}.")
        selected_window = window or Window(self.start, self.end)
        began = time.monotonic()
        self.budget.queries += 1
        try:
            result = self._source(index).query(query, cast(Any, selected_window))
        finally:
            self.budget.splunk_seconds += time.monotonic() - began
        return cast(QueryResult, result)

    def _section(
        self,
        pack: EvidencePack,
        name: str,
        query: str,
        window: Window | None = None,
        index: str | None = None,
    ) -> EvidenceSection:
        try:
            section = pack.add(name, self.query(query, window, index), self._next_reference)
            self._next_reference += len(section.rows)
            return section
        except BudgetReachedError as exc:
            section = EvidenceSection(name, "budget_stopped", error=str(exc))
            pack.sections.append(section)
            return section

    def _capped_section(
        self,
        pack: EvidencePack,
        name: str,
        query: str,
        row_cap: int = 16,
        index: str | None = None,
    ) -> EvidenceSection:
        section = self._section(pack, name, query, index=index)
        if len(section.rows) >= row_cap:
            section.status = "partial"
            section.truncated = True
            section.error = (
                f"{section.error}; template caps the rows at {row_cap}"
                if section.error
                else f"template caps the rows at {row_cap}; absence beyond the cap is unknown"
            )
        return section

    def coverage(self, pack: EvidencePack) -> dict[str, bool]:
        coverage: dict[str, bool] = {}
        for key, model in MODEL_ROOTS.items():
            query = _tstats(
                model, "count as events", "sourcetype", self.index, self.start, self.end
            )
            section = self._section(pack, f"CIM coverage: {model}", query)
            coverage[key] = section.status in {"empty", "error"}
        return coverage

    def _entity_query(self, pack: EvidencePack, key: str) -> EvidenceSection | None:
        model = MODEL_ROOTS[key]
        filt = _fields_for(model, pack.entity_type, pack.entity)
        if not filt:
            pack.sections.append(EvidenceSection(f"{model} evidence", "not_applicable"))
            return None
        if key == "processes":
            aggs = (
                "count as events values(Processes.process) as process "
                "values(Processes.parent_process) as parent_process "
                "values(Processes.process_hash) as process_hash"
            )
            by = (
                "Processes.dest Processes.user Processes.parent_process_name Processes.process_name"
            )
        elif key == "authentication":
            aggs = "count as events values(Authentication.action) as action"
            by = (
                "Authentication.user Authentication.src_user Authentication.src Authentication.dest"
            )
        elif key == "network_traffic":
            aggs = "count as events values(All_Traffic.app) as app"
            by = "All_Traffic.src All_Traffic.dest All_Traffic.dest_port All_Traffic.app"
        elif key == "network_resolution":
            aggs = (
                "count as events values(DNS.answer) as answer values(DNS.reply_code) as reply_code"
            )
            by = "DNS.query DNS.dest"
        elif key == "web":
            aggs = "count as events values(Web.url) as url"
            by = "Web.dest Web.user Web.http_method Web.status"
        else:
            aggs = (
                "count as events values(IDS_Attacks.category) as category "
                "values(IDS_Attacks.severity) as severity"
            )
            by = "IDS_Attacks.src IDS_Attacks.dest IDS_Attacks.signature"
        query = _tstats(
            model, aggs, by, self.index, self.start, self.end, pack.entity_type, pack.entity
        )
        if key in {"processes", "network_traffic", "authentication"}:
            query += " | sort 0 events"
        return self._section(pack, f"{model} evidence", query)

    def _network_history(self, pack: EvidencePack) -> None:
        model = MODEL_ROOTS["network_traffic"]
        filt = _fields_for(model, pack.entity_type, pack.entity)
        if not filt:
            return
        start = self.start - 7 * 86_400
        query = _tstats(
            model,
            "count as events",
            "All_Traffic.dest All_Traffic.dest_port",
            self.index,
            start,
            self.start,
            pack.entity_type,
            pack.entity,
        )
        query += " | sort 0 events"
        history = self._section(
            pack,
            "Network destinations in the prior 7 days",
            query,
            Window(start, self.end),
        )
        current = next(
            (
                section
                for section in reversed(pack.sections)
                if section.name == "Network_Traffic evidence"
            ),
            None,
        )
        if current is None:
            return
        previous: dict[str, int] = {}
        previous_ids: dict[str, list[str]] = {}
        for row, row_id in zip(history.rows, history.row_ids, strict=True):
            dest = str(row.get("All_Traffic.dest", ""))
            if dest:
                previous[dest] = previous.get(dest, 0) + _count(row)
                previous_ids.setdefault(dest, []).append(row_id)
        observed: dict[str, dict[str, Any]] = {}
        for row, row_id in zip(current.rows, current.row_ids, strict=True):
            dest = str(row.get("All_Traffic.dest", ""))
            if not dest:
                continue
            item = observed.setdefault(
                dest,
                {"destination": dest, "window_events": 0, "current_rows": [], "prior_rows": []},
            )
            item["window_events"] += _count(row)
            item["current_rows"].append(row_id)
        history_complete = (
            history.status not in {"error", "budget_stopped"} and not history.truncated
        )
        derived: list[dict[str, Any]] = []
        for dest, item in observed.items():
            item["prior_7d_events"] = previous.get(dest, 0)
            item["prior_rows"] = previous_ids.get(dest, [])
            item["first_seen_in_window"] = history_complete and dest not in previous
            item["history_complete"] = history_complete
            derived.append(item)
        section = pack.add_rows(
            "Network destination first-seen comparison", derived, self._next_reference
        )
        self._next_reference += len(section.rows)
        if not history_complete or current.truncated:
            section.status = "partial"
            section.error = "one or both network result sets were incomplete; first-seen flags are not evidence of absence"

    def _detection_sections(self, pack: EvidencePack) -> None:
        risk_filter = f"risk_object={_quote(pack.entity)}"
        notable_fields = {
            "host": ("host", "dest", "src"),
            "user": ("user", "src_user"),
            "ip": ("src", "dest"),
            "hash": ("file_hash", "process_hash"),
            "process": ("process_name", "process"),
        }[pack.entity_type]
        notable_filter = (
            "(" + " OR ".join(f"{field}={_quote(pack.entity)}" for field in notable_fields) + ")"
        )
        risk_query = (
            f'index="risk" orig_index={_quote(self.index)} {risk_filter} '
            "| table _time search_name risk_object risk_object_type risk_score risk_message source "
            "| sort 0 - _time | head 16"
        )
        self._capped_section(pack, "ESCU/Sigma risk events", risk_query, index="risk")
        notable_query = (
            f'index="notable" orig_index={_quote(self.index)} {notable_filter} '
            "| table _time rule_name event_id search_name rule_title severity src dest user "
            "| sort 0 - _time | head 16"
        )
        self._capped_section(pack, "ESCU/Sigma notables", notable_query, index="notable")

    def _metadata_rows(self, kind: str) -> tuple[list[dict[str, str]], str | None]:
        query = (
            f"| metadata type={kind} index={_quote(self.index)} {_time(self.start, self.end)} "
            "| sort - totalCount | head 20"
        )
        result = self.query(query)
        rows = [dict(zip(result.columns, row, strict=False)) for row in result.rows]
        return rows, result.error

    def raw_catalog(self) -> dict[str, Any]:
        if self._catalog is not None:
            return self._catalog
        try:
            sourcetypes, sourcetype_error = self._metadata_rows("sourcetypes")
            sources, source_error = self._metadata_rows("sources")
        except BudgetReachedError:
            sourcetypes, sources = [], []
            sourcetype_error = source_error = "query budget reached before metadata discovery"
        self._catalog = {
            "sourcetypes": sourcetypes,
            "sources": sources,
            "sourcetype_error": sourcetype_error,
            "source_error": source_error,
            "fields": {},
        }
        return self._catalog

    def _add_catalog(self, pack: EvidencePack, catalog: dict[str, Any]) -> None:
        for key, title, error_key in (
            ("sourcetypes", "Source metadata: sourcetypes", "sourcetype_error"),
            ("sources", "Source metadata: sources", "source_error"),
        ):
            rows = catalog[key]
            section = pack.add_rows(title, rows, self._next_reference, catalog[error_key])
            self._next_reference += len(section.rows)

    def _fieldsummary(self, sourcetype: str = "", source: str = "") -> set[str]:
        clauses = [f"index={_quote(self.index)}"]
        if sourcetype:
            clauses.append(f"sourcetype={_quote(sourcetype)}")
        if source:
            clauses.append(f"source={_quote(source)}")
        query = " ".join(clauses) + " | fieldsummary maxvals=5"
        result = self.query(query)
        fields = {row[0] for row in result.rows if row and _FIELD_NAME.fullmatch(row[0])}
        self.raw_catalog()["fields"][(sourcetype, source)] = fields
        return fields

    def _raw_query(
        self,
        entity: str,
        sourcetype: str = "",
        source: str = "",
        terms: tuple[str, ...] = (),
        fields: tuple[str, ...] = (),
        start: float | None = None,
        end: float | None = None,
    ) -> str:
        selected_start = self.start if start is None else start
        selected_end = self.end if end is None else end
        pieces = [f"index={_quote(self.index)}", _time(selected_start, selected_end)]
        if sourcetype:
            pieces.append(f"sourcetype={_quote(sourcetype)}")
        if source:
            pieces.append(f"source={_quote(source)}")
        catalog = self.raw_catalog()
        discovered = fields or tuple(catalog["fields"].get((sourcetype, source), ()))
        usable = tuple(name for name in discovered if _FIELD_NAME.fullmatch(name))[:24]
        pieces.append(_quote(entity))
        pieces.extend(_quote(term[:160]) for term in terms[:3])
        columns = " ".join(usable[:16])
        table = f" | table {columns}" if columns else " | table _time index source sourcetype host"
        return " ".join(pieces) + table + " | head 16"

    def _fallback_query(self, pack: EvidencePack, fields: set[str], catalog: dict[str, Any]) -> str:
        candidates = [
            f"sourcetype={_quote(str(row['sourcetype']))}"
            for row in catalog["sourcetypes"][:3]
            if row.get("sourcetype")
        ]
        candidates.extend(
            f"source={_quote(str(row['source']))}"
            for row in catalog["sources"][:2]
            if row.get("source")
        )
        source_filter = "(" + " OR ".join(candidates) + ")" if candidates else ""
        usable = tuple(name for name in sorted(fields) if _FIELD_NAME.fullmatch(name))[:24]
        entity_filter = _quote(pack.entity)
        scope = " ".join(part for part in (source_filter, entity_filter) if part)
        columns = " ".join(usable[:16])
        table = f" | table {columns}" if columns else " | table _time index source sourcetype host"
        return f"index={_quote(self.index)} {_time(self.start, self.end)} {scope}{table} | head 16"

    def raw_fallback(self, pack: EvidencePack, empty_models: list[str]) -> None:
        catalog = self.raw_catalog()
        selected_types = [str(row.get("sourcetype", "")) for row in catalog["sourcetypes"][:3]]
        selected_sources = [str(row.get("source", "")) for row in catalog["sources"][:2]]
        candidates = [("sourcetype", name) for name in selected_types if name]
        if not candidates:
            candidates = [("source", name) for name in selected_sources if name]
        if not candidates:
            pack.sections.append(
                EvidenceSection(
                    "Raw-event fallback for empty models: " + ", ".join(empty_models),
                    "empty",
                    error="metadata returned no sourcetypes or sources for the selected index",
                )
            )
            return
        fields = self._fieldsummary()
        query = self._fallback_query(pack, fields, catalog)
        self._capped_section(
            pack,
            "Raw-event fallback for empty models: " + ", ".join(empty_models),
            query,
        )

    def build_pack(self, entity_type: str, entity: str) -> EvidencePack:
        pack = EvidencePack(self.index, entity_type, entity, self.start, self.end)
        coverage = self.coverage(pack)
        content: dict[str, EvidenceSection | None] = {}
        for key in MODEL_ROOTS:
            content[key] = self._entity_query(pack, key)
        self._network_history(pack)
        self._detection_sections(pack)
        self._add_catalog(pack, self.raw_catalog())
        failed_content = {
            key
            for key, section in content.items()
            if section is not None and section.status in {"empty", "error"}
        }
        empty = [
            MODEL_ROOTS[key]
            for key, is_empty in coverage.items()
            if is_empty or key in failed_content
        ]
        if empty:
            try:
                self.raw_fallback(pack, empty)
            except BudgetReachedError as exc:
                pack.sections.append(
                    EvidenceSection("Raw-event fallback", "budget_stopped", error=str(exc))
                )
        pack.prompt_text()
        return pack

    def followup(self, pack: EvidencePack, request: dict[str, Any]) -> EvidenceSection | None:
        tool = request["tool"]
        if tool == "pivot":
            return None
        if tool == "events":
            return self.raw_events(pack, request)
        model = MODEL_ROOTS[tool]
        return self._entity_query(pack, tool) if model else None

    def raw_events(self, pack: EvidencePack, request: dict[str, Any]) -> EvidenceSection:
        sourcetype = str(request.get("sourcetype", ""))
        source = str(request.get("source", ""))
        catalog = self.raw_catalog()
        known_types = {str(row.get("sourcetype", "")) for row in catalog["sourcetypes"]}
        known_sources = {str(row.get("source", "")) for row in catalog["sources"]}
        if (sourcetype and sourcetype not in known_types) or (
            source and source not in known_sources
        ):
            raise ValueError("events requires a sourcetype or source returned by index metadata")
        if not sourcetype and not source:
            raise ValueError("events requires a metadata-discovered sourcetype or source")
        field_key = (sourcetype, source)
        fields = catalog["fields"].get(field_key)
        if fields is None:
            fields = self._fieldsummary(sourcetype, source)
        requested_fields = tuple(request.get("fields") or ())
        if any(name not in fields for name in requested_fields):
            raise ValueError("events fields must come from fieldsummary for the selected source")
        terms = tuple(str(term) for term in request.get("terms", ()))
        query = self._raw_query(
            str(request["entity"]),
            sourcetype,
            source,
            terms,
            requested_fields or tuple(sorted(fields)),
        )
        return self._capped_section(
            pack,
            f"Raw events: sourcetype={sourcetype or '(any)'} source={source or '(any)'}",
            query,
        )


def _count(row: dict[str, str]) -> int:
    for key in ("events", "count"):
        try:
            return int(float(row.get(key, "0")))
        except ValueError:
            continue
    return 0


def _pair_counts(rows: list[dict[str, str]], first: str, second: str) -> dict[tuple[str, str], int]:
    return {(row.get(first, ""), row.get(second, "")): _count(row) for row in rows}


def _host_key(value: str) -> tuple[str, str]:
    try:
        return "ip", str(ipaddress.ip_address(value))
    except ValueError:
        return "host", value


def rows_from(result: QueryResult) -> list[dict[str, str]]:
    return [dict(zip(result.columns, row, strict=False)) for row in result.rows]


def _run_hunt_queries(
    collector: EvidenceCollector, index: str, start: float, end: float
) -> tuple[dict[str, list[dict[str, str]]], list[str], Window, Window]:
    prior = Window(start - 7 * 86_400, start)
    current = Window(start, end)
    definitions = (
        ("processes", "processes", "Processes.dest Processes.process_name"),
        ("authentication", "authentication", "Authentication.user Authentication.dest"),
        ("network_traffic", "network_traffic", "All_Traffic.dest All_Traffic.dest_port"),
    )
    output: dict[str, list[dict[str, str]]] = {}
    incomplete: list[str] = []
    for key, tool, by in definitions:
        model = MODEL_ROOTS[tool]
        query_now = _tstats(model, "count as events", by, index, start, end) + " | sort 0 events"
        query_prior = (
            _tstats(model, "count as events", by, index, prior.start, prior.end)
            + " | sort 0 events"
        )
        now_result = collector.query(query_now, current)
        prior_result = collector.query(query_prior, prior)
        if _incomplete(now_result) or _incomplete(prior_result):
            incomplete.append(key)
        output[key] = rows_from(now_result)
        output[f"{key}_prior"] = rows_from(prior_result)
    return output, incomplete, current, prior


def _incomplete(result: QueryResult) -> bool:
    return result.truncated or bool(result.error and not result.absent)


def _lead(leads: dict[tuple[str, str], dict[str, Any]], kind: str, value: str) -> dict[str, Any]:
    return leads.setdefault(
        (kind, value),
        {"entity_type": kind, "entity": value, "reasons": [], "rank_signals": [0, 0, 0]},
    )


def _process_leads(
    rows: dict[str, list[dict[str, str]]],
    incomplete: list[str],
    leads: dict[tuple[str, str], dict[str, Any]],
) -> None:
    prior = _pair_counts(rows["processes_prior"], "Processes.dest", "Processes.process_name")
    for row in rows["processes"]:
        host, process = row.get("Processes.dest", ""), row.get("Processes.process_name", "")
        if (
            host
            and process
            and prior.get((host, process), 0) == 0
            and "processes" not in incomplete
        ):
            kind, value = _host_key(host)
            lead = _lead(leads, kind, value)
            lead["reasons"].append(
                f"process {process!r} appears in the window and not the prior 7 days"
            )
            lead["rank_signals"][0] += 1
            lead["rank_signals"][2] += _count(row)


def _network_leads(
    rows: dict[str, list[dict[str, str]]],
    incomplete: list[str],
    leads: dict[tuple[str, str], dict[str, Any]],
) -> None:
    prior = {row.get("All_Traffic.dest", "") for row in rows["network_traffic_prior"]}
    for row in rows["network_traffic"]:
        dest = row.get("All_Traffic.dest", "")
        if dest and dest not in prior and "network_traffic" not in incomplete:
            kind, value = _host_key(dest)
            lead = _lead(leads, kind, value)
            lead["reasons"].append("destination appears in the window and not the prior 7 days")
            lead["rank_signals"][1] += 1
            lead["rank_signals"][2] += _count(row)


def _account_leads(
    rows: dict[str, list[dict[str, str]]],
    incomplete: list[str],
    leads: dict[tuple[str, str], dict[str, Any]],
) -> None:
    prior = _pair_counts(rows["authentication_prior"], "Authentication.user", "Authentication.dest")
    for row in rows["authentication"]:
        user, dest = row.get("Authentication.user", ""), row.get("Authentication.dest", "")
        if user and prior.get((user, dest), 0) == 0 and "authentication" not in incomplete:
            lead = _lead(leads, "user", user)
            lead["reasons"].append(
                f"account observed on {dest or 'an unknown destination'} with no prior 7-day match"
            )
            lead["rank_signals"][0] += 1
            lead["rank_signals"][2] += _count(row)


def _host_fallback(
    collector: EvidenceCollector,
    index: str,
    start: float,
    end: float,
    current: Window,
    prior: Window,
    incomplete: list[str],
    leads: dict[tuple[str, str], dict[str, Any]],
) -> None:
    base = f"| tstats summariesonly=false count as events where index={_quote(index)} "
    now = collector.query(base + f"{_time(start, end)} by host | sort 0 events", current)
    then = collector.query(base + f"{_time(prior.start, prior.end)} by host | sort 0 events", prior)
    if _incomplete(now) or _incomplete(then):
        incomplete.append("index_host_fallback")
    previous = {row.get("host", "") for row in rows_from(then)}
    if "index_host_fallback" in incomplete:
        return
    for row in rows_from(now):
        host = row.get("host", "")
        if host and host not in previous:
            kind, value = _host_key(host)
            lead = _lead(leads, kind, value)
            lead["reasons"].append(
                "indexed host has events in the window and none in the prior 7 days"
            )
            lead["rank_signals"][0] += 1
            lead["rank_signals"][2] += _count(row)


def _rank(leads: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    ranked = sorted(
        leads.values(),
        key=lambda lead: (
            -lead["rank_signals"][0],
            -lead["rank_signals"][1],
            lead["rank_signals"][2],
            lead["entity"],
        ),
    )
    for rank, lead in enumerate(ranked, 1):
        lead["rank"] = rank
    return ranked


def hunt(index: str, start: float, end: float) -> dict[str, Any]:
    """Rank entity leads from fixed current-versus-prior baseline aggregates."""
    budget = QueryBudget()
    collector = EvidenceCollector(index, start, end, budget)
    rows, incomplete, current, prior = _run_hunt_queries(collector, index, start, end)
    leads: dict[tuple[str, str], dict[str, Any]] = {}
    if not any(rows[key] for key in ("processes", "authentication", "network_traffic")):
        _host_fallback(collector, index, start, end, current, prior, incomplete, leads)
    _process_leads(rows, incomplete, leads)
    _network_leads(rows, incomplete, leads)
    _account_leads(rows, incomplete, leads)
    ranked = _rank(leads)
    components = ("processes", "authentication", "network_traffic")
    return {
        "status": "complete",
        "index": index,
        "window": {"start": start, "end": end},
        "leads": ranked[:50],
        "incomplete_components": incomplete,
        "baseline_rows": {
            key: {"window": len(rows[key]), "prior_7d": len(rows[f"{key}_prior"])}
            for key in components
        },
        "cost": budget.cost(),
        "within_soft_targets": budget.queries <= 20 and budget.elapsed <= 600,
        "unproven": "ranked output needs live analyst review; it is not a verdict",
    }
