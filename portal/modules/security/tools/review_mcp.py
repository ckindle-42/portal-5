"""Host-native analyst surface for the grounded, replay-only security reviewer.

The reviewer reads indexed Splunk telemetry and writes only its private local run,
concern, and verdict stores. Every concern remains a candidate until an analyst records
a verdict. This server has no attack, emulation, or target-execution tools.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import tempfile
import threading
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import HTTPException
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.modules.security.core.casefile.scope import _KINDS, _kind, infer_indicator_kind
from portal.modules.security.core.investigator import jobs as investigations
from portal.modules.security.core.investigator import risk_hunt
from portal.modules.security.core.review.contracts import Verdict, to_plain
from portal.modules.security.core.review.runs import RunStore
from portal.modules.security.core.review.service import (
    ReviewRequest,
    ReviewRuntime,
    _runtime_root,
    build_default_runtime,
    explain_concern,
)
from portal.modules.security.core.review.store import ReviewStore
from portal.modules.security.core.review.window import SourceSpec
from portal.platform.inference.router.auth import PORTAL5_ADMIN_KEY, _verify_admin_key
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
_review_store: ReviewStore | None = None
_run_store: RunStore | None = None
_runtime_lock = threading.Lock()
_PROGRESS_CAP = 50
_progress_lock = threading.Lock()


def _state_dir() -> str:
    return os.environ.get("REVIEW_STATE_DIR") or os.path.expanduser("~/.portal5/review_state")


def _write_json_atomic(path: str, payload: Any) -> None:
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, default=str)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_progress() -> list[dict[str, Any]]:
    try:
        with open(os.path.join(_state_dir(), "casefile_progress.json"), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _progress_start(tool: str, index: str, window: dict[str, str], extra: dict[str, Any]) -> str:
    now = datetime.now(UTC)
    run_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"
    entry: dict[str, Any] = {
        "run_id": run_id,
        "tool": tool,
        "index": index,
        **extra,
        "window": window,
        "status": "running",
        "started_at": now.isoformat(),
        "completed_at": None,
        "wall_s": None,
    }
    try:
        with _progress_lock:
            rows = [*_read_progress(), entry][-_PROGRESS_CAP:]
            _write_json_atomic(os.path.join(_state_dir(), "casefile_progress.json"), rows)
    except Exception:  # noqa: BLE001 -- progress persistence must never fail a tool call
        logger.warning("casefile progress start not persisted for %s", tool, exc_info=True)
    return run_id


def _prune_casefiles(directory: str) -> None:
    files = [
        os.path.join(directory, name) for name in os.listdir(directory) if name.endswith(".json")
    ]
    files.sort(key=lambda path: (os.path.getmtime(path), path), reverse=True)
    for stale in files[_PROGRESS_CAP:]:
        os.unlink(stale)


def _progress_finish(
    run_id: str, started: float, update: dict[str, Any], result: dict[str, Any] | None = None
) -> None:
    update = {
        **update,
        "completed_at": datetime.now(UTC).isoformat(),
        "wall_s": round(time.monotonic() - started, 1),
    }
    try:
        with _progress_lock:
            if result is not None:
                directory = os.path.join(_state_dir(), "casefiles")
                path = os.path.join(directory, f"{run_id}.json")
                _write_json_atomic(path, result)
                update["result_path"] = path
                _prune_casefiles(directory)
            rows = _read_progress()
            for row in rows:
                if row.get("run_id") == run_id:
                    row.update(update)
            _write_json_atomic(os.path.join(_state_dir(), "casefile_progress.json"), rows)
    except Exception:  # noqa: BLE001 -- progress persistence must never fail a tool call
        logger.warning("casefile progress finish not persisted for %s", run_id, exc_info=True)


def _summarize_hunt(result: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"hypotheses_count": len(result.get("hypotheses") or [])}
    if result.get("index_time_bounds") is not None:
        out["index_time_bounds"] = result["index_time_bounds"]
    if result.get("window_selection") is not None:
        out["window_selection"] = result["window_selection"]
    return out


def _summarize_investigate(result: dict[str, Any]) -> dict[str, Any]:
    gate = result.get("citation_gate")
    gate = gate if isinstance(gate, dict) else {}
    indicators = result.get("indicators_and_techniques")
    out = {
        "activity_assessment": result.get("activity_assessment"),
        "compromise_assessment": result.get("compromise_assessment"),
        "indicators_count": len(indicators) if isinstance(indicators, list) else 0,
        "citation_passed": gate.get("passed"),
        "conclusion_grounded": gate.get("conclusion_grounded"),
    }
    if result.get("window_selection") is not None:
        out["window_selection"] = result["window_selection"]
    return out


def _summarize_scope(result: dict[str, Any]) -> dict[str, Any]:
    affected = result.get("affected_entities")
    out: dict[str, Any] = {
        "matched_count": len(affected) if isinstance(affected, (list, dict)) else 0
    }
    if result.get("window_selection") is not None:
        out["window_selection"] = result["window_selection"]
    return out


def _tracked(
    tool: str,
    index: str,
    start: str,
    end: str,
    extra: dict[str, Any],
    fn: Callable[[], dict[str, Any]],
    summarize: Callable[[dict[str, Any]], dict[str, Any]],
    persist_result: bool = False,
) -> dict[str, Any]:
    """Run a casefile tool under _guard, recording running/complete/error/partial/blocked progress."""
    run_id = _progress_start(tool, index, {"start": start, "end": end}, extra)
    started = time.monotonic()
    result = _guard(tool, fn)
    persisted: Any = None
    if isinstance(result, dict) and "_persisted_result" in result:
        persisted = result.pop("_persisted_result")
        if isinstance(persisted, dict) and "run_id" not in persisted:
            persisted["run_id"] = run_id
    if "error" in result and len(result) == 1:
        error = str(result["error"])
        receipt = {
            "status": "error",
            "error": error,
            "run_id": run_id,
            "tool": tool,
            "index": index,
            "window": {"start": start, "end": end},
        }
        _progress_finish(run_id, started, {"status": "error", "error": error[:300]}, receipt)
        result["run_id"] = run_id
        return result
    result_status = str(result.get("status", "")) if isinstance(result, dict) else ""
    status = result_status if result_status in {"partial", "blocked"} else "complete"
    try:
        update = {"status": status, **summarize(result)}
    except Exception:  # noqa: BLE001 -- summary is best effort
        logger.warning("casefile progress summary failed for %s", tool, exc_info=True)
        update = {"status": status}
    to_persist = persisted if persisted is not None else (result if persist_result else None)
    _progress_finish(run_id, started, update, to_persist)
    if isinstance(result, dict):
        result["run_id"] = run_id
    return result


def _get_runtime() -> ReviewRuntime:
    global _runtime
    if _runtime is None:
        with _runtime_lock:
            if _runtime is None:
                _runtime = build_default_runtime()
    return _runtime


def _get_review_store() -> ReviewStore:
    global _review_store
    with _runtime_lock:
        if _runtime is not None:
            return _runtime.review_store
        if _review_store is None:
            _review_store = ReviewStore(_runtime_root(None) / "review.sqlite3")
        return _review_store


def _get_run_store() -> RunStore:
    global _run_store
    with _runtime_lock:
        if _runtime is not None:
            return _runtime.run_store
        if _run_store is None:
            _run_store = RunStore(_runtime_root(None) / "runs.sqlite3")
        return _run_store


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
    from portal.modules.security.core.casefile.evidence import require_search_index

    require_search_index(index)
    return index


def _require_budget(max_queries: int, limit: int, label: str) -> None:
    if max_queries != limit:
        raise ValueError(
            f"{label} query budget is fixed at {limit}; max_queries must equal {limit}"
        )


def _resolve_indicator(kind: str, separator: str, indicator: str, bare: str) -> tuple[str, str]:
    """Resolve a single indicator to (kind, value); raises ValueError on invalid input.

    A 'type:value' prefix is honored only when the type is a recognized kind (after alias
    normalization). A bare value that merely contains ':' (a URL, a Windows path) is inferred
    from the whole value rather than misread as an unknown type; an explicit unknown kind tag
    (e.g. 'bogus:x') still raises.
    """
    if separator and kind:
        normalized = _kind(kind)
        if normalized in _KINDS:
            if not indicator:
                raise ValueError("indicator must be type:value")
            return (normalized, indicator)
        # Unrecognized prefix: a bare URL/path containing ':' infers from the full value;
        # otherwise it is an explicit unknown kind tag and must raise.
        inferred = infer_indicator_kind(bare)
        if inferred:
            return (inferred, bare)
        raise ValueError(f"unknown kind: {kind}")
    if separator and not kind:
        # ':value' — infer from the part after the colon
        inferred = infer_indicator_kind(indicator)
        return (inferred, indicator) if inferred else ("account", indicator)
    # bare value, no separator — infer or default
    if not bare:
        raise ValueError("indicator must be type:value")
    inferred = infer_indicator_kind(bare)
    return (inferred, bare) if inferred else ("account", bare)


def _indicator_pairs(indicators: list[str]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for value in indicators:
        stripped = value.strip()
        if not stripped:
            raise ValueError("indicator must be type:value")
        kind, separator, indicator = stripped.partition(":")
        pairs.append(_resolve_indicator(kind, separator, indicator, stripped))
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
        record = (
            _get_runtime().status(run_id) if _runtime is not None else _get_run_store().get(run_id)
        )
        return {"error": f"unknown run {run_id!r}"} if record is None else to_plain(record)

    return _guard("review_status", get_status)


@mcp.tool()
def review_result(run_id: str) -> dict[str, Any]:
    """Read a completed review result, or the current status while it is still running."""

    def get_result() -> dict[str, Any]:
        record = (
            _get_runtime().status(run_id) if _runtime is not None else _get_run_store().get(run_id)
        )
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
        "review_cancel",
        lambda: {
            "run_id": run_id,
            "cancelled": (
                _get_runtime().cancel(run_id)
                if _runtime is not None
                else _get_run_store().request_cancel(run_id)
            ),
        },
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


_QUEUE_DEFAULT_LIMIT = 20
_QUEUE_MAX_LIMIT = 50
_QUEUE_ENTITY_CAP = 4


def _compact_concern(concern: Any) -> dict[str, Any]:
    """One queue row: identity, kind, severity, entities and a short summary, no verbatim events."""
    payload = concern.payload if isinstance(concern.payload, dict) else {}
    judge = payload.get("judge")
    judge = judge if isinstance(judge, dict) else {}
    evidence = payload.get("evidence")
    entities = payload.get("entities")
    entities = list(entities) if isinstance(entities, (list, tuple)) else []
    return {
        "concern_id": concern.concern_id,
        "run_id": concern.run_id,
        "level": payload.get("level"),
        "outcome": concern.outcome,
        "priority_p": concern.priority_p,
        "entities": _truncate_cell(entities[:_QUEUE_ENTITY_CAP]),
        "brief": _truncate_cell(payload.get("brief") or ""),
        "card": _truncate_cell(concern.card or ""),
        "judge_verdict": judge.get("verdict"),
        "defense_response": payload.get("defense_response"),
        "evidence_count": len(evidence) if isinstance(evidence, (list, tuple)) else 0,
    }


@mcp.tool()
def review_queue(limit: int | None = None) -> dict[str, Any]:
    """Compact listing of concerns that still need an analyst decision: id, kind, severity, entity
    and a short summary, WITHOUT the verbatim cited-event text. Use review_explain(concern_id) for
    the claims and full cited events. limit defaults to 20 and is capped at 50; more_available says
    whether further concerns await a decision."""

    def get_queue() -> dict[str, Any]:
        wanted = limit if limit is not None else _QUEUE_DEFAULT_LIMIT
        effective = min(max(1, wanted), _QUEUE_MAX_LIMIT)
        concerns = _get_review_store().queue(limit=effective + 1)
        more = len(concerns) > effective
        rows = [_compact_concern(concern) for concern in concerns[:effective]]
        return {"count": len(rows), "more_available": more, "concerns": rows}

    return _guard("review_queue", get_queue)


@mcp.tool()
def review_explain(concern_id: str) -> dict[str, Any]:
    """Return concern claims and the verbatim reviewer-visible text of every cited event."""
    return _guard("review_explain", lambda: explain_concern(_get_review_store(), concern_id))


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
    """Read a Sigma risk-hunt job status, stage counts, and any rule query errors."""
    return _guard("risk_hunt_status", lambda: risk_hunt.status(run_id))


@mcp.tool()
def risk_hunt_read(
    run_id: str,
    section: str = "report",
    offset: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    """Read one risk-hunt page. Outcome summary is on every page; only entities and cases are paged."""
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
    indexes: the Splunk index or indexes to look in. A named Splunk environment or estate is that
    index; pass it, and do not ask the analyst to pick a generic index. Indexed history is start 0
    and end now. Leave indexes out only when the user named no index and wants every index.
    parts: how many investigators share the estate; parallel: how many work at once.
    budget: queries for each investigator; lead_budget: queries for the lead who connects them.
    temperature, top_p, top_k, min_p: optional per-run sampling overrides for the investigator.
    estate: a recorded DuckDB file instead of Splunk. The newest 20 runs are kept.
    A run started from chat writes its result back into that chat when it finishes, fails, or
    needs an answer. Do not tell the analyst to check back.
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
def investigation_follow(run_id: str, answer: str | None = None) -> dict[str, Any]:
    """Return progress or resume; a chat-started run writes its own result back."""
    return _guard("investigation_follow", lambda: investigations.follow(run_id, answer))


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
                entry["error"] = str(error)[:160]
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
        if key not in ("evidence_packs", "evidence_pack"):
            collect(value)
    return referenced


_CELL_LIMIT = 280


def _truncate_cell(value: Any) -> Any:
    if isinstance(value, str):
        if len(value) <= _CELL_LIMIT:
            return value
        return value[:_CELL_LIMIT] + f"...[{len(value) - _CELL_LIMIT} chars]"
    if isinstance(value, dict):
        return {key: _truncate_cell(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_truncate_cell(item) for item in value]
    return value


def _truncate_row(row: Any) -> Any:
    if isinstance(row, dict):
        return {key: _truncate_cell(value) for key, value in row.items()}
    return row


def _summarise_coverage(value: Any) -> Any:
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict):
        return {key: _summarise_coverage(item) for key, item in value.items()}
    return value


def _summarise_planner_view(view: Any) -> Any:
    if not isinstance(view, dict):
        return view
    blocks = view.get("blocks")
    block_rows = 0
    if isinstance(blocks, list):
        block_rows = sum(int(item.get("rows", 0)) for item in blocks if isinstance(item, dict))
    coverage = view.get("coverage")
    coverage_summary: dict[str, Any] = {}
    if isinstance(coverage, dict):
        coverage_summary = {key: _summarise_coverage(item) for key, item in coverage.items()}
    return {
        "prefix_sha256": view.get("prefix_sha256"),
        "blocks": len(blocks) if isinstance(blocks, list) else 0,
        "block_rows": block_rows,
        "coverage": coverage_summary,
    }


def _summarise_pivot_round(round_item: Any) -> Any:
    if not isinstance(round_item, dict):
        return round_item
    return {
        "round": round_item.get("round"),
        "action": round_item.get("action"),
        "requested": round_item.get("requested"),
        "executed": round_item.get("executed"),
        "planner_coverage": _summarise_coverage(round_item.get("planner_coverage")),
    }


def _summarise_relationships(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    output: dict[str, Any] = {}
    for key, rows in value.items():
        if isinstance(rows, list):
            output[key] = [_truncate_row(row) for row in rows]
        else:
            output[key] = rows
    return output


_HUNT_TOP_DESTINATIONS = 5
_RARE_DEST_QUERY_ID = "H-NET-RARE-DEST"
_DEST_RE = re.compile(r"contacted external destination ('[^']+'|\"[^\"]+\")")


def _rare_destination(row: dict[str, Any]) -> str | None:
    statement = row.get("statement")
    if not isinstance(statement, str):
        return None
    match = _DEST_RE.search(statement)
    if not match:
        return None
    token = match.group(1)
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    return token


def _contrast_reason(row: dict[str, Any]) -> str:
    contrast = str(row.get("contrast") or "")
    denominator = row.get("denominator")
    denominator = denominator if isinstance(denominator, dict) else {}
    if contrast == "estate_rarity":
        sharing = row.get("entities_sharing")
        estate = row.get("estate_entities")
        if estate is None:
            estate = denominator.get("window")
        unit = denominator.get("unit") or "entities"
        parts = [
            f"seen on {sharing} of {estate} {unit}"
            if sharing is not None and estate is not None
            else "estate rarity"
        ]
        rare = row.get("rare_destinations")
        if isinstance(rare, int) and rare > 0:
            parts.append(f"{rare} rare destinations")
        unique = row.get("unique_processes")
        if isinstance(unique, int) and unique > 0:
            parts.append(f"{unique} unique processes")
        observed = row.get("observed")
        events = observed.get("events") if isinstance(observed, dict) else None
        if isinstance(events, int) and events > 0:
            parts.append(f"{events} events")
        return "; ".join(parts)
    if contrast == "temporal_burst":
        peak = row.get("peak_events")
        bucket_seconds = row.get("bucket_seconds")
        ratio = row.get("peak_ratio")
        minutes = int(bucket_seconds) // 60 if isinstance(bucket_seconds, (int, float)) else None
        burst = (
            f"{peak} events in a {minutes}-minute burst"
            if peak is not None and minutes
            else "temporal burst"
        )
        if isinstance(ratio, (int, float)):
            return f"{burst}, {ratio:.1f}x in-window rate"
        return burst
    if contrast == "late_first_appearance":
        fraction = row.get("late_fraction")
        if isinstance(fraction, (int, float)):
            return f"first appears {fraction:.0%} into the window"
        return "late first appearance"
    statement = row.get("statement")
    return str(statement)[:120] if isinstance(statement, str) else contrast or "contrast"


def _compact_hunt_lead(lead: Any) -> Any:
    if not isinstance(lead, dict):
        return lead
    hypotheses = lead.get("hypotheses")
    rows = hypotheses if isinstance(hypotheses, list) else []
    triggers: dict[str, dict[str, Any]] = {}
    rare: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        query_id = str(row.get("query_id", ""))
        trigger = triggers.setdefault(
            query_id, {"query_id": query_id, "count": 0, "total_events": 0}
        )
        trigger["count"] += 1
        observed = row.get("observed")
        if isinstance(observed, dict):
            trigger["total_events"] += int(observed.get("events") or 0)
        contrast = row.get("contrast")
        if isinstance(contrast, str) and contrast:
            reasons = trigger.setdefault("contrast_reasons", {})
            reasons.setdefault(contrast, _contrast_reason(row))
        if query_id == _RARE_DEST_QUERY_ID:
            rare.append(row)
    compact: dict[str, Any] = {
        key: lead[key]
        for key in (
            "entity_type",
            "entity",
            "aliases",
            "rank",
            "status",
            "family",
            "family_rank",
            "family_strength",
        )
        if key in lead
    }
    compact["hypothesis_count"] = len(rows)
    compact["triggers"] = list(triggers.values())
    if rare:
        top = sorted(
            rare,
            key=lambda row: (
                -int((row.get("observed") or {}).get("events") or 0)
                if isinstance(row.get("observed"), dict)
                else 0
            ),
        )[:_HUNT_TOP_DESTINATIONS]
        compact["rare_destinations"] = {
            "count": len(rare),
            "top": [
                {
                    "destination": _rare_destination(row),
                    "events": (row.get("observed") or {}).get("events")
                    if isinstance(row.get("observed"), dict)
                    else None,
                    "estate_hosts": row.get("estate_hosts"),
                }
                for row in top
            ],
        }
    return compact


def _compact_hunt_for_mcp(result: dict[str, Any]) -> dict[str, Any]:
    """Keep lead ranking context; collapse fan-out hypotheses for the MCP turn."""
    compact = dict(result)
    hypotheses = result.get("hypotheses")
    if isinstance(hypotheses, list):
        compact["hypotheses"] = [_compact_hunt_lead(lead) for lead in hypotheses]
    compact["_persisted_result"] = result
    return compact


def _compact_casefile_for_mcp(result: dict[str, Any]) -> dict[str, Any]:
    """Keep cited rows and verdict fields; summarize bulky diagnostics."""
    packs = result.get("evidence_packs")
    pack_key = "evidence_packs"
    if not isinstance(packs, list):
        single = result.get("evidence_pack")
        if isinstance(single, dict):
            packs = [single]
            pack_key = "evidence_pack"
    if isinstance(packs, list):
        rows_by_id, coverage = _pack_rows_and_coverage(packs)
        excluded = {pack_key}
        compact = {key: value for key, value in result.items() if key not in excluded}
        compact["cited_evidence"] = {
            row_id: _truncate_row(rows_by_id[row_id])
            for row_id in sorted(_referenced_row_ids(result, rows_by_id))
            if row_id in rows_by_id
        }
        compact["evidence_coverage"] = coverage
    else:
        compact = dict(result)
    if "planner_view" in compact:
        compact["planner_view"] = _summarise_planner_view(compact.get("planner_view"))
    if isinstance(compact.get("pivot_rounds"), list):
        compact["pivot_rounds"] = [_summarise_pivot_round(item) for item in compact["pivot_rounds"]]
    if isinstance(compact.get("relationships"), dict):
        compact["relationships"] = _summarise_relationships(compact.get("relationships"))
    compact["_persisted_result"] = result
    return compact


def _casefile_reference(run_id: str, marker: str) -> dict[str, Any]:
    """Load one persisted casefile result by run id from the review state dir."""
    if not _INDEX.fullmatch(run_id):
        raise ValueError(f"invalid run_id {run_id!r}")
    try:
        with open(
            os.path.join(_state_dir(), "casefiles", f"{run_id}.json"), encoding="utf-8"
        ) as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ValueError(f"no persisted casefile result for run {run_id!r}") from exc
    if not isinstance(data, dict) or marker not in data:
        raise ValueError(f"run {run_id!r} is not a persisted casefile result")
    return data


def _reference_conflicts(
    result: dict[str, Any],
    lead: dict[str, Any],
    index: str | None,
    entity: str | None,
    entity_type: str | None,
    start: str | None,
    end: str | None,
    start_epoch: float,
    end_epoch: float,
    *,
    allow_covering: bool = False,
) -> list[str]:
    """Explicit arguments that disagree with the referenced run; empty means clean inherit."""
    conflicts: list[str] = []
    resolved_index = str(result.get("index") or "")
    resolved_entity = str(lead.get("entity") or "")
    resolved_entity_type = str(lead.get("entity_type") or "")
    if index is not None and index != resolved_index:
        conflicts.append(f"index {index!r} but the referenced run used {resolved_index!r}")
    if entity is not None and entity.casefold() != resolved_entity.casefold():
        conflicts.append(f"entity {entity!r} but the referenced lead is {resolved_entity!r}")
    if entity_type is not None and entity_type != resolved_entity_type:
        conflicts.append(
            f"entity_type {entity_type!r} but the referenced lead is {resolved_entity_type!r}"
        )
    parsed: dict[str, float] = {}
    for label, given in (("start", start), ("end", end)):
        if given is None:
            continue
        try:
            parsed[label] = _epoch(given)
        except Exception:  # noqa: BLE001 -- any parse failure is a conflict to report
            conflicts.append(f"{label} {given!r} is not a parseable time")
    covering = (
        allow_covering
        and "start" in parsed
        and "end" in parsed
        and parsed["start"] <= start_epoch
        and parsed["end"] >= end_epoch
    )
    if not covering:
        if "start" in parsed and abs(parsed["start"] - start_epoch) > 1e-6:
            conflicts.append(f"start {start!r} but the referenced window is {start_epoch:.3f}")
        if "end" in parsed and abs(parsed["end"] - end_epoch) > 1e-6:
            conflicts.append(f"end {end!r} but the referenced window is {end_epoch:.3f}")
    return conflicts


class _NoHuntLeadError(ValueError):
    """The referenced hunt completed with no ranked leads; carries the coverage reply."""

    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__(f"hunt {payload.get('hunt_run_id')!r} found no leads")
        self.payload = payload


def _no_lead_payload(hunt_run_id: str, hunt: dict[str, Any]) -> dict[str, Any]:
    """What the analyst must be told when the hunt they are following up has no leads."""
    bounds = hunt.get("index_time_bounds")
    bounds = bounds if isinstance(bounds, dict) else {}
    causes = hunt.get("incomplete_causes")
    gaps = sorted(
        str(component)
        for component in (causes if isinstance(causes, dict) else {})
        if str(component)
    )
    return {
        "status": "no_lead",
        "hunt_run_id": hunt_run_id,
        "index": str(hunt.get("index") or ""),
        "window": hunt.get("window") if isinstance(hunt.get("window"), dict) else {},
        "events": bounds.get("total_events"),
        "indexed_span": {
            key: bounds[key] for key in ("earliest_utc", "latest_utc") if key in bounds
        },
        "components_with_gaps": gaps,
        "not_covered": hunt.get("not_covered") or [],
        "analyst_reply": (
            "The hunt found no leads, so there is nothing to investigate. Say in plain words "
            "what the index held (event count, active span), what could not be seen "
            "(components_with_gaps and their cause in the hunt receipt, and every not_covered "
            "sentence), and that no lead "
            "exists. Do not invent a lead."
        ),
    }


def _resolve_hunt_lead(
    hunt_run_id: str,
    hunt_rank: int,
    index: str | None,
    entity: str | None,
    entity_type: str | None,
    start: str | None,
    end: str | None,
    *,
    allow_covering: bool = False,
) -> tuple[str, str, str, float, float, dict[str, Any]]:
    """Resolve a persisted hunt lead: index, window, entity and type; explicit args must agree."""
    if hunt_rank < 1:
        raise ValueError("hunt_rank must be at least 1")
    result = _casefile_reference(hunt_run_id, "hypothesis_cap")
    leads = result.get("hypotheses")
    if not isinstance(leads, list) or not leads:
        raise _NoHuntLeadError(_no_lead_payload(hunt_run_id, result))
    lead = next(
        (item for item in leads if isinstance(item, dict) and item.get("rank") == hunt_rank),
        None,
    )
    if lead is None:
        ranks = sorted(
            int(item["rank"])
            for item in leads
            if isinstance(item, dict) and isinstance(item.get("rank"), int)
        )
        raise ValueError(
            f"hunt {hunt_run_id!r} has no persisted lead ranked {hunt_rank}; "
            f"available ranks: {ranks}"
        )
    window = result.get("window")
    if not isinstance(window, dict):
        raise ValueError(f"hunt {hunt_run_id!r} has no persisted window")
    try:
        start_epoch, end_epoch = float(window["start"]), float(window["end"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"hunt {hunt_run_id!r} has no numeric persisted window") from exc
    resolved_index = str(result.get("index") or "")
    resolved_entity_type = str(lead.get("entity_type") or "")
    resolved_entity = str(lead.get("entity") or "")
    conflicts = _reference_conflicts(
        result,
        lead,
        index,
        entity,
        entity_type,
        start,
        end,
        start_epoch,
        end_epoch,
        allow_covering=allow_covering,
    )
    if conflicts:
        raise ValueError(
            "hunt lead reference conflict: "
            + "; ".join(conflicts)
            + "; drop the explicit argument or reference another lead"
        )
    lead_ref: dict[str, Any] = {
        "hunt_run_id": hunt_run_id,
        "rank": hunt_rank,
        "entity_type": resolved_entity_type,
        "entity": resolved_entity,
        "hypotheses": lead.get("hypotheses") if isinstance(lead.get("hypotheses"), list) else [],
    }
    return resolved_index, resolved_entity_type, resolved_entity, start_epoch, end_epoch, lead_ref


def _matching_hunt_lead(index: str, entity: str, entity_type: str | None) -> tuple[str, int] | None:
    """Newest recent persisted hunt lead for this index whose entity matches; (run_id, rank) or None.

    Scans completed hunts newest-first so a focused investigate inherits the flagged behavior even
    when the caller passes index+entity instead of hunt_run_id+hunt_rank. Bounded by the progress cap.
    """
    folded = entity.casefold()
    for row in reversed(_read_progress()):
        if (
            row.get("tool") != "casefile_hunt"
            or row.get("index") != index
            or row.get("status") != "complete"
        ):
            continue
        run_id = str(row.get("run_id") or "")
        try:
            result = _casefile_reference(run_id, "hypothesis_cap")
        except ValueError:
            continue
        for lead in result.get("hypotheses") or []:
            if not isinstance(lead, dict):
                continue
            if entity_type is not None and entity_type != lead.get("entity_type"):
                continue
            names = [str(lead.get("entity") or "")]
            aliases = lead.get("aliases")
            if isinstance(aliases, list):
                names.extend(str(alias) for alias in aliases)
            if folded not in {name.casefold() for name in names if name}:
                continue
            rank = lead.get("rank")
            if isinstance(rank, int) and rank >= 1:
                return run_id, rank
    return None


@mcp.tool(annotations=_READ_ONLY)
def casefile_investigate(
    index: str | None = None,
    entity: str | None = None,
    entity_type: str | None = None,
    start: str | None = None,
    end: str | None = None,
    max_queries: int = 60,
    hunt_run_id: str | None = None,
    hunt_rank: int = 1,
) -> dict[str, Any]:
    """Read-only multi-axis casefile of one index entity. Pass the analyst's environment or index name as index. Indexed history is start 0 and end now; ask for a window only when the analyst named neither a span nor the whole history. A window outside the index bounds becomes their overlap, or the full bounds when they do not overlap, and window_selection says which. Times are now, -24h, 0, UTC, ISO, or epoch, and max_queries must equal the fixed engine budget. To pick up a casefile_hunt lead, pass hunt_run_id plus hunt_rank (default 1, the lead's rank from that hunt's receipt): index, the hunt's resolved window, the entity and its type are inherited from the lead, and the lead's hypotheses and contrasts seed the investigation's open questions; the receipt carries lead_reference. An explicit index, entity, entity_type, start or end that disagrees with the lead is reported as a conflict, never silently resolved - omit them to inherit. When hunt_run_id is given, a start and end that cover the lead window inherit the lead. When hunt_run_id is omitted but index and entity match a lead from a recent persisted hunt of the same index, that lead is inherited automatically under the same conflict rules; an explicit argument that disagrees falls back to the caller's own index, entity and window. A referenced hunt that found no leads returns status no_lead with the hunt's coverage instead of an error: tell the analyst there is no lead and report the coverage."""

    def run() -> dict[str, Any]:
        from portal.modules.security.core.casefile.engine import investigate
        from portal.modules.security.core.casefile.evidence import (
            ENTITY_TYPES,
            QUERY_LIMIT,
            require_investigation_entity,
        )

        _require_budget(max_queries, QUERY_LIMIT, "casefile investigate")
        lead_ref: dict[str, Any] | None = None
        if hunt_run_id is not None:
            try:
                index_name, kind, value, start_epoch, end_epoch, lead_ref = _resolve_hunt_lead(
                    hunt_run_id,
                    hunt_rank,
                    index,
                    entity,
                    entity_type,
                    start,
                    end,
                    allow_covering=True,
                )
            except _NoHuntLeadError as exc:
                return exc.payload
        else:
            if not index or not entity:
                raise ValueError("index and entity are required when no hunt_run_id is given")
            index_name, kind, value = index, entity_type or "host", entity
            start_epoch, end_epoch = _window(start or "-24h", end or "now")
            match = _matching_hunt_lead(index, entity, entity_type)
            if match is not None:
                try:
                    index_name, kind, value, start_epoch, end_epoch, lead_ref = _resolve_hunt_lead(
                        match[0], match[1], index, entity, entity_type, start, end
                    )
                except ValueError:
                    # Explicit index/entity/window disagree with the lead: keep the caller's framing.
                    lead_ref = None
        if kind not in ENTITY_TYPES:
            raise ValueError(f"entity_type must be one of {', '.join(ENTITY_TYPES)}")
        require_investigation_entity(value)
        return _compact_casefile_for_mcp(
            investigate(_one_index(index_name), kind, value, start_epoch, end_epoch, lead=lead_ref)
        )

    extra: dict[str, Any] = {"entity_type": entity_type or "", "entity": (entity or "")[:160]}
    if hunt_run_id is not None:
        extra["hunt_run_id"] = hunt_run_id
        extra["hunt_rank"] = hunt_rank
    return _tracked(
        "casefile_investigate",
        index or "",
        start or "auto",
        end or "auto",
        extra,
        run,
        _summarize_investigate,
        persist_result=True,
    )


@mcp.tool(annotations=_READ_ONLY)
def casefile_scope(
    index: str | None = None,
    indicators: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    max_queries: int = 60,
    casefile_run_id: str | None = None,
) -> dict[str, Any]:
    """Read-only estate sweep of type:value indicators (ip, domain, hash, account/user, ...) in one index. Pass the analyst's environment or index name as index. Indexed history is start 0 and end now. A window outside the index bounds becomes their overlap, or the full bounds when they do not overlap, and window_selection says which. Times match casefile_investigate, and max_queries must equal the configured scope budget. To sweep an investigation's own produced indicators, pass casefile_run_id: the index, window and grounded indicators of that stored casefile_investigate receipt are inherited (its receipt carries case_reference), and any indicators given extend them; an explicit index, start or end alongside casefile_run_id is reported as a conflict, never silently resolved."""

    def run() -> dict[str, Any]:
        from portal.modules.security.core.casefile.evidence import casefile_config
        from portal.modules.security.core.casefile.scope import scope_case

        settings = casefile_config()["investigation"]
        limit = int(settings.get("scope_max_queries", 60))
        _require_budget(max_queries, limit, "casefile scope")
        on_demand = _indicator_pairs(indicators) if indicators else None
        if casefile_run_id is not None:
            if index is not None or start is not None or end is not None:
                raise ValueError(
                    "casefile_run_id supplies the index and time window; drop the explicit "
                    "index, start and end or sweep without the reference"
                )
            report = _casefile_reference(casefile_run_id, "activity_assessment")
            result = scope_case(case_report=report, on_demand=on_demand)
            result["case_reference"] = {"casefile_run_id": casefile_run_id}
            return _compact_casefile_for_mcp(result)
        if not index:
            raise ValueError("index is required when no casefile_run_id is given")
        if not on_demand:
            raise ValueError("at least one indicator is required when no casefile_run_id is given")
        start_epoch, end_epoch = _window(start or "-24h", end or "now")
        return _compact_casefile_for_mcp(
            scope_case(
                index=_one_index(index),
                start=start_epoch,
                end=end_epoch,
                on_demand=on_demand,
            )
        )

    return _tracked(
        "casefile_scope",
        index or "",
        start or "auto",
        end or "auto",
        {"indicators_count": len(indicators or []), "casefile_run_id": casefile_run_id},
        run,
        _summarize_scope,
    )


@mcp.tool(annotations=_READ_ONLY)
def casefile_hunt(index: str, start: str | None = None, end: str | None = None) -> dict[str, Any]:
    """Read-only estate-wide baseline hunt for one index. Pass the analyst's environment or index name as index. Omit start and end to hunt the index's actual active span — the right choice whenever the analyst did not name a window; give both to hunt an explicit window. A caller window that covers the whole indexed span uses that same active span, and window_selection says so. Times match casefile_investigate."""

    def run() -> dict[str, Any]:
        from portal.modules.security.core.casefile.evidence import hunt

        if start is None and end is None:
            result = hunt(_one_index(index))
        else:
            start_epoch, end_epoch = _window(start or "-24h", end or "now")
            result = hunt(_one_index(index), start_epoch, end_epoch)
        return _compact_hunt_for_mcp(result)

    return _tracked(
        "casefile_hunt",
        index,
        start or "auto",
        end or "auto",
        {},
        run,
        _summarize_hunt,
    )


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


def _casefile_progress_auth(request: Request) -> JSONResponse | None:
    if not PORTAL5_ADMIN_KEY.strip():
        return JSONResponse({"error": "casefile progress unavailable"}, status_code=503)
    try:
        _verify_admin_key(request.headers.get("authorization"))
    except HTTPException as exc:
        return JSONResponse(
            {"error": exc.detail},
            status_code=exc.status_code,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return None


@_route("/casefile/progress", methods=["GET"])
async def casefile_progress(request: Request) -> JSONResponse:
    if (denied := _casefile_progress_auth(request)) is not None:
        return denied
    rows = _read_progress()
    index = request.query_params.get("index")
    if index:
        rows = [row for row in rows if row.get("index") == index]
    return JSONResponse(
        {
            "status": "ok",
            "active": [row for row in rows if row.get("status") == "running"],
            "recent": rows[::-1][:25],
        }
    )


@_route("/casefile/progress/{run_id}", methods=["GET"])
async def casefile_progress_result(request: Request) -> JSONResponse:
    if (denied := _casefile_progress_auth(request)) is not None:
        return denied
    run_id = str(request.path_params.get("run_id", ""))
    if not _INDEX.fullmatch(run_id):
        return JSONResponse({"error": "invalid run_id"}, status_code=400)
    try:
        with open(
            os.path.join(_state_dir(), "casefiles", f"{run_id}.json"), encoding="utf-8"
        ) as handle:
            return JSONResponse(json.load(handle))
    except (OSError, ValueError):
        return JSONResponse({"error": "casefile not found"}, status_code=404)


bind_native_context(mcp)

if __name__ == "__main__":
    investigations.start_chat_delivery_worker(risk_hunt._root())
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
