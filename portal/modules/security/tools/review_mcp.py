"""Host-native analyst surface for the grounded, replay-only security reviewer.

The reviewer reads indexed Splunk telemetry and writes only its private local run,
concern, and verdict stores. Every concern remains a candidate until an analyst records
a verdict. This server has no attack, emulation, or target-execution tools.
"""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any, cast

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.modules.security.core.investigator import jobs as investigations
from portal.modules.security.core.investigator import risk_hunt
from portal.modules.security.core.review.contracts import Verdict, to_plain
from portal.modules.security.core.review.service import (
    ReviewRequest,
    ReviewRuntime,
    build_default_runtime,
)
from portal.modules.security.core.review.window import SourceSpec
from portal.platform.mcp_host.eval_scope import bind_native_context

logger = logging.getLogger(__name__)
_port = int(os.environ.get("REVIEW_MCP_PORT") or os.environ.get("MCP_PORT", "8943"))
_READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True)
_INDEX = re.compile(r"^[A-Za-z0-9_.-]+$")
_RELATIVE = re.compile(r"^-(\d+)([smhdw])$")
_ROW_REF = re.compile(r"\b[RP]\d+(?:\.dec)?\b")
_RELATIVE_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
mcp = MCPServer(
    "Portal Security Review",
    instructions=(
        "Read-only review of already-indexed security telemetry. Concerns are candidates with "
        "checkable evidence; the analyst decides. No attack, emulation, or target-execution tools."
    ),
)
_runtime: ReviewRuntime | None = None


def _get_runtime() -> ReviewRuntime:
    global _runtime
    if _runtime is None:
        _runtime = build_default_runtime()
    return _runtime


def _guard(tool: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 -- surface failures in the tool response
        logger.exception("review tool %s failed", tool)
        return {"error": f"{type(exc).__name__}: {exc}"}


def _plain_dict(value: Any) -> dict[str, Any]:
    plain = to_plain(value)
    if not isinstance(plain, dict):
        raise TypeError("review response did not serialize to an object")
    return plain


def _epoch(value: str) -> float:
    """UTC epoch for now, a relative offset, or a casefile instant."""
    text = value.strip()
    if text == "now":
        return time.time()
    relative = _RELATIVE.fullmatch(text)
    if relative:
        return time.time() - int(relative.group(1)) * _RELATIVE_UNITS[relative.group(2)]
    from portal.modules.security.core.casefile.cli import _instant

    return _instant(text)


def _window(start: str, end: str) -> tuple[float, float]:
    start_epoch, end_epoch = _epoch(start), _epoch(end)
    if end_epoch <= start_epoch:
        raise ValueError("end must be after start")
    return start_epoch, end_epoch


def _one_index(index: str) -> str:
    if not _INDEX.fullmatch(index):
        raise ValueError("index must be one Splunk index name")
    return index


def _require_budget(max_queries: int, limit: int, label: str) -> None:
    if max_queries != limit:
        raise ValueError(
            f"{label} query budget is fixed at {limit}; max_queries must equal {limit}"
        )


def _indicator_pairs(indicators: list[str]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for value in indicators:
        kind, separator, indicator = value.partition(":")
        if not separator or not kind or not indicator:
            raise ValueError("indicator must be type:value")
        pairs.append((kind, indicator))
    if not pairs:
        raise ValueError("at least one indicator is required")
    return pairs


@mcp.tool()
def review_start(
    sources: list[dict[str, str]],
    start: float,
    end: float,
    environment_id: str | None = None,
) -> dict[str, Any]:
    """Start an asynchronous review of explicit indexed sources and an epoch time window."""

    def start_run() -> dict[str, Any]:
        runtime = _get_runtime()
        source_specs = [
            SourceSpec(index=item["index"], sourcetype=item["sourcetype"]) for item in sources
        ]
        request = ReviewRequest(
            sources=source_specs,
            start=start,
            end=end,
            environment_id=environment_id or runtime.environment_id,
            config=runtime.config,
        )
        run_id = runtime.start(request)
        record = runtime.status(run_id)
        return {
            "run_id": run_id,
            "status": record.status.value if record is not None else "QUEUED",
        }

    return _guard("review_start", start_run)


@mcp.tool()
def review_status(run_id: str) -> dict[str, Any]:
    """Read the persisted status and progress of one review run."""

    def get_status() -> dict[str, Any]:
        record = _get_runtime().status(run_id)
        return {"error": f"unknown run {run_id!r}"} if record is None else to_plain(record)

    return _guard("review_status", get_status)


@mcp.tool()
def review_result(run_id: str) -> dict[str, Any]:
    """Read a completed review result, or the current status while it is still running."""

    def get_result() -> dict[str, Any]:
        runtime = _get_runtime()
        record = runtime.status(run_id)
        if record is None:
            return {"error": f"unknown run {run_id!r}"}
        if record.result is None:
            return {"run_id": run_id, "status": record.status.value, "progress": record.progress}
        return record.result

    return _guard("review_result", get_result)


@mcp.tool()
def review_cancel(run_id: str) -> dict[str, Any]:
    """Request cancellation at the next review checkpoint."""
    return _guard(
        "review_cancel", lambda: {"run_id": run_id, "cancelled": _get_runtime().cancel(run_id)}
    )


@mcp.tool()
def review_verdict(
    concern_id: str,
    verdict: str,
    actor: str,
    note: str = "",
) -> dict[str, Any]:
    """Record the analyst's something, nothing, or unsure verdict for a concern."""

    def record_verdict() -> dict[str, Any]:
        writeback = _get_runtime().verdict(concern_id, Verdict(verdict), actor=actor, note=note)
        return _plain_dict(writeback)

    return _guard("review_verdict", record_verdict)


@mcp.tool()
def review_queue(limit: int | None = None) -> dict[str, Any]:
    """List concerns that still need an analyst decision."""

    def get_queue() -> dict[str, Any]:
        runtime = _get_runtime()
        concerns = runtime.queue() if limit is None else runtime.queue(limit=limit)
        return {"count": len(concerns), "concerns": to_plain(concerns)}

    return _guard("review_queue", get_queue)


@mcp.tool()
def review_explain(concern_id: str) -> dict[str, Any]:
    """Return concern claims and the verbatim reviewer-visible text of every cited event."""
    return _guard("review_explain", lambda: _get_runtime().explain(concern_id))


@mcp.tool()
def review_doctor(fix: bool = False) -> dict[str, Any]:
    """Check Splunk, reasoning models, databases, and embedder-bound calibrations."""
    return _guard("review_doctor", lambda: _get_runtime().doctor(fix=fix))


@mcp.tool()
def risk_hunt_start(
    start: float | str,
    end: float | str,
    indexes: list[str] | str | None = None,
    estate: str | None = None,
) -> dict[str, Any]:
    """Start a Sigma risk hunt on Splunk indexes or a recorded DuckDB estate."""
    names = [name.strip() for name in indexes.split(",")] if isinstance(indexes, str) else indexes
    return _guard("risk_hunt_start", lambda: risk_hunt.start(start, end, names, estate))


@mcp.tool()
def risk_hunt_status(run_id: str) -> dict[str, Any]:
    """Read a Sigma risk-hunt job status and stage counts."""
    return _guard("risk_hunt_status", lambda: risk_hunt.status(run_id))


@mcp.tool()
def risk_hunt_read(
    run_id: str,
    section: str = "report",
    offset: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    """Read the risk-hunt report, ranked entities, cases, or exact evidence rows."""
    return _guard(
        "risk_hunt_read", lambda: risk_hunt.read(run_id, section, offset=offset, limit=limit)
    )


@mcp.tool()
def risk_hunt_cancel(run_id: str) -> dict[str, Any]:
    """Request that a running Sigma risk hunt stop at its next checkpoint."""
    return _guard("risk_hunt_cancel", lambda: risk_hunt.cancel(run_id))


@mcp.tool()
def risk_hunt_replay(run_id: str) -> dict[str, Any]:
    """Check a stored risk-hunt record's deterministic calculations and evidence references."""
    return _guard("risk_hunt_replay", lambda: risk_hunt.replay(run_id))


@mcp.tool()
def investigation_start(
    start: float | str,
    end: float | str,
    budget: int = investigations.DEFAULT_QUERY_BUDGET,
    model: str | None = None,
    parts: int = investigations.DEFAULT_PARTS,
    parallel: int = investigations.DEFAULT_PARALLEL,
    lead_budget: int | None = investigations.DEFAULT_LEAD_BUDGET,
    indexes: list[str] | str | None = None,
    estate: str | None = None,
    temperature: float | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
    min_p: float | None = None,
) -> dict[str, Any]:
    """Start a read-only investigation of Splunk by a team of local investigators.

    start, end: the period, as dates ("2026-12-02") or epoch seconds; end is exclusive, so one day
    is start="2026-12-02", end="2026-12-03".
    indexes: the Splunk index or indexes to look in, for example ["web", "database"]. Always pass
    the ones the user names. Leave out only when the user wants everything.
    parts: how many investigators share the estate; parallel: how many work at once.
    budget: queries for each investigator; lead_budget: queries for the lead who connects them.
    temperature, top_p, top_k, min_p: optional per-run sampling overrides for the investigator.
    estate: a recorded DuckDB file instead of Splunk. The newest 20 runs are kept.
    """
    names = [n.strip() for n in indexes.split(",")] if isinstance(indexes, str) else indexes
    names = [n for n in names if n] if names else None
    sampling = {
        key: value
        for key, value in {
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "min_p": min_p,
        }.items()
        if value is not None
    }
    return _guard(
        "investigation_start",
        lambda: investigations.start(
            start, end, budget, model, parts, parallel, lead_budget, names, estate, sampling
        ),
    )


@mcp.tool()
def investigation_follow(run_id: str) -> dict[str, Any]:
    """Return progress and resume an interrupted investigation from its last recorded answer."""
    return _guard("investigation_follow", lambda: investigations.follow(run_id))


@mcp.tool()
def investigation_read(
    run_id: str,
    result: int | None = None,
    turn: int | None = None,
    session: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    """Read the page an analyst reads first, the report with coverage, a numbered result, or a
    model exchange. Page with next_offset."""
    return _guard(
        "investigation_read", lambda: investigations.read(run_id, result, turn, session, offset)
    )


@mcp.tool()
def investigation_cancel(run_id: str) -> dict[str, Any]:
    """Stop at the next checkpoint and preserve the investigation so far."""
    return _guard("investigation_cancel", lambda: investigations.cancel(run_id))


@mcp.tool()
def investigation_hold(run_id: str, holding: bool = True) -> dict[str, Any]:
    """Keep a run past the store's twenty most recent while it is still the evidence."""
    return _guard("investigation_hold", lambda: investigations.hold(run_id, holding))


def _pack_rows_and_coverage(
    packs: list[Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Index pack rows by id and summarize each section for the MCP wire."""
    rows_by_id: dict[str, Any] = {}
    coverage: list[dict[str, Any]] = []
    for pack in packs:
        if not isinstance(pack, dict):
            continue
        for section in pack.get("sections") or []:
            if not isinstance(section, dict):
                continue
            raw_rows = section.get("rows")
            rows: list[Any] = raw_rows if isinstance(raw_rows, list) else []
            raw_ids = section.get("row_ids")
            row_ids: list[Any] = raw_ids if isinstance(raw_ids, list) else []
            for row_id, row in zip(row_ids, rows, strict=False):
                if isinstance(row, dict) and row.get("_casefile_summary"):
                    continue
                rows_by_id.setdefault(str(row_id), row)
            error = section.get("error")
            if not rows and section.get("status") == "ok" and not error:
                continue
            entry: dict[str, Any] = {
                "name": section.get("name"),
                "status": section.get("status"),
                "rows": len(rows),
                "truncated": bool(section.get("truncated")),
            }
            if error:
                entry["error"] = error
            coverage.append(entry)
    return rows_by_id, coverage


def _referenced_row_ids(result: dict[str, Any], rows_by_id: dict[str, Any]) -> set[str]:
    """Collect cited row ids from every non-pack field, recursively."""
    referenced: set[str] = set()

    def collect(value: Any) -> None:
        if isinstance(value, str):
            referenced.update(_ROW_REF.findall(value))
            if value in rows_by_id:
                referenced.add(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                collect(key)
                collect(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                collect(item)

    for key, value in result.items():
        if key != "evidence_packs":
            collect(value)
    return referenced


def _compact_casefile_for_mcp(result: dict[str, Any]) -> dict[str, Any]:
    """Keep only cited rows verbatim on the MCP wire and summarize every section."""
    packs = result.get("evidence_packs")
    if not isinstance(packs, list):
        return result
    rows_by_id, coverage = _pack_rows_and_coverage(packs)
    compact = {key: value for key, value in result.items() if key != "evidence_packs"}
    compact["cited_evidence"] = {
        row_id: rows_by_id[row_id]
        for row_id in sorted(_referenced_row_ids(result, rows_by_id))
        if row_id in rows_by_id
    }
    compact["evidence_coverage"] = coverage
    return compact


@mcp.tool(annotations=_READ_ONLY)
def casefile_investigate(
    index: str,
    entity: str,
    entity_type: str = "host",
    start: str = "-24h",
    end: str = "now",
    max_queries: int = 60,
) -> dict[str, Any]:
    """Read-only multi-axis casefile of one index entity; times are now, -24h, UTC, ISO, or epoch, and max_queries must equal the fixed engine budget."""

    def run() -> dict[str, Any]:
        from portal.modules.security.core.casefile.engine import investigate
        from portal.modules.security.core.casefile.evidence import ENTITY_TYPES, QUERY_LIMIT

        _require_budget(max_queries, QUERY_LIMIT, "casefile investigate")
        if entity_type not in ENTITY_TYPES:
            raise ValueError(f"entity_type must be one of {', '.join(ENTITY_TYPES)}")
        if not entity or len(entity) > 160:
            raise ValueError("entity must contain 1 to 160 characters")
        start_epoch, end_epoch = _window(start, end)
        return _compact_casefile_for_mcp(
            investigate(_one_index(index), entity_type, entity, start_epoch, end_epoch)
        )

    return _guard("casefile_investigate", run)


@mcp.tool(annotations=_READ_ONLY)
def casefile_scope(
    index: str,
    indicators: list[str],
    start: str = "-24h",
    end: str = "now",
    max_queries: int = 60,
) -> dict[str, Any]:
    """Read-only estate sweep of type:value indicators (ip, domain, hash, account/user, ...) in one index; times match casefile_investigate, and max_queries must equal the configured scope budget."""

    def run() -> dict[str, Any]:
        from portal.modules.security.core.casefile.evidence import casefile_config
        from portal.modules.security.core.casefile.scope import scope_case

        settings = casefile_config()["investigation"]
        limit = int(settings.get("scope_max_queries", 60))
        _require_budget(max_queries, limit, "casefile scope")
        start_epoch, end_epoch = _window(start, end)
        return scope_case(
            index=_one_index(index),
            start=start_epoch,
            end=end_epoch,
            on_demand=_indicator_pairs(indicators),
        )

    return _guard("casefile_scope", run)


@mcp.tool(annotations=_READ_ONLY)
def casefile_hunt(index: str, start: str = "-24h", end: str = "now") -> dict[str, Any]:
    """Read-only estate-wide baseline hunt for one index; times match casefile_investigate."""

    def run() -> dict[str, Any]:
        from portal.modules.security.core.casefile.evidence import hunt

        start_epoch, end_epoch = _window(start, end)
        return hunt(_one_index(index), start_epoch, end_epoch)

    return _guard("casefile_hunt", run)


def _route(
    path: str,
    methods: list[str],
    name: str | None = None,
    include_in_schema: bool = True,
) -> Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]]:
    return cast(
        Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
        mcp.custom_route(path, methods=methods, name=name, include_in_schema=include_in_schema),
    )


@_route("/ready", methods=["GET"])
async def ready(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "review-mcp", "port": _port})


@_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "review-mcp", "port": _port})


bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
