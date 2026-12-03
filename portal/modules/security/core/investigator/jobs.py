"""Private investigation records and restartable workers shared by the CLI and review MCP."""

from __future__ import annotations

import fcntl
import json
import math
import os
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import IO, Any

import httpx
import yaml

from portal.modules.security.core.review.model_client import _default_base_url, _setting

from . import spl_time
from .evidence import EvidenceSource, Window
from .evidence_duckdb import DuckDBEvidence
from .evidence_splunk import SplunkEvidence
from .loop import Complete, Record
from .team import coverage, investigate

_WORKERS = ThreadPoolExecutor(max_workers=1, thread_name_prefix="investigator")
_ACTIVE = {"queued", "running"}
_PAGE = 4000
_KEEP_RUNS = 20


def _workspace() -> str:
    config = Path(__file__).resolve().parents[5] / "config" / "portal.yaml"
    workspaces = yaml.safe_load(config.read_text())["workspaces"]
    return str(workspaces["security-reviewer"]["tool_model_defaults"]["investigation_start"])


def splunk_source(indexes: tuple[str, ...] | None = None) -> SplunkEvidence:
    """The lab Splunk, built from ``LAB_SPLUNK_URL``, ``LAB_SPLUNK_USER`` and ``LAB_SPLUNK_PASSWORD``."""
    return SplunkEvidence(indexes=indexes)


def epoch(value: float | str, now: float | None = None) -> float:
    """A window bound: epoch seconds, or a written UTC date such as ``2026-08-20`` or an ISO timestamp."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        result = float(value)
    else:
        parsed = spl_time.parse(str(value), time.time() if now is None else now)
        if parsed is None:
            raise ValueError(
                f"{value!r} is not a time: write epoch seconds or a UTC date such as 2026-08-20 "
                "or 2026-08-20T13:00:00Z"
            )
        result = parsed
    if not math.isfinite(result):
        raise ValueError(f"{value!r} is not a finite time")
    return result


def window_of(start: float | str, end: float | str) -> Window:
    """The period under investigation; a bare end date is exclusive, as the instructions say."""
    first, last = epoch(start), epoch(end)
    if not first < last:
        raise ValueError(
            f"the window ends at {last:.0f} but starts at {first:.0f}; the end must be after the start"
        )
    return Window(first, last)


def _indexes(indexes: tuple[str, ...] | list[str] | None) -> tuple[str, ...] | None:
    if indexes is None:
        return None
    names = tuple(dict.fromkeys(str(name).strip() for name in indexes if str(name).strip()))
    if not names:
        return None
    source = splunk_source(names)
    available = source.available_indexes()
    if not available:
        raise ValueError(
            "the Splunk server listed no indexes; check LAB_SPLUNK_URL, LAB_SPLUNK_USER and "
            "LAB_SPLUNK_PASSWORD, or start without indexes to read every readable one"
        )
    unknown = sorted(set(names) - set(available))
    if unknown:
        raise ValueError(
            f"no index named {', '.join(unknown)}; this estate has: {', '.join(available)}"
        )
    return names


def new_record(
    estate: Path | None,
    window: Window,
    budget: int,
    model: str | None = None,
    parts: int = 6,
    parallel: int = 3,
    lead_budget: int | None = None,
    indexes: tuple[str, ...] | None = None,
) -> Record:
    if not (
        math.isfinite(window.start) and math.isfinite(window.end) and window.start < window.end
    ):
        raise ValueError("expected finite epoch seconds with start before end")
    if not 1 <= budget <= 200:
        raise ValueError("query budget must be between 1 and 200")
    if not 1 <= parts <= 20:
        raise ValueError("parts must be between 1 and 20")
    if not 1 <= parallel <= 16:
        raise ValueError("parallel sessions must be between 1 and 16")
    if lead_budget is not None and not 1 <= lead_budget <= 200:
        raise ValueError("the lead query budget must be between 1 and 200")
    if estate is not None and indexes:
        raise ValueError(
            "indexes name Splunk indexes; a recorded DuckDB estate is already one source"
        )
    workspace = _workspace()
    if model and model not in (workspace, "default"):
        raise ValueError(f"The configured investigation workspace is {workspace!r}")
    source: Record = (
        {"kind": "duckdb", "estate": str(estate.resolve(strict=True))}
        if estate is not None
        else {"kind": "splunk", "indexes": list(indexes or ())}
    )
    return {
        "id": uuid.uuid4().hex,
        "source": source,
        "window": {"start": window.start, "end": window.end},
        "budget": budget,
        "lead_budget": lead_budget or budget,
        "max_parts": parts,
        "parallel": parallel,
        "workspace": workspace,
        "status": "queued",
        "results": [],
        "queries": 0,
        "turns": [],
        "repairs": 0,
        "hold": False,
    }


def directory(run_id: str) -> Path:
    if uuid.UUID(hex=run_id).hex != run_id:
        raise ValueError("invalid investigation id")
    output = Path(os.getenv("AI_OUTPUT_DIR", str(Path.home() / "AI_Output")))
    return (
        Path(os.getenv("PORTAL_INVESTIGATOR_DIR", str(output / "review/investigations"))) / run_id
    )


def _save(path: Path, record: Record) -> None:
    temporary = path / "record.new"
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path / "record.json")


def load(run_id: str) -> Record:
    path = directory(run_id) / "record.json"
    if not path.is_file():
        raise ValueError(f"no investigation {run_id!r} is stored at {path.parent}")
    with path.open(encoding="utf-8") as stream:
        record: Record = json.load(stream)
    return record


def _prune(base: Path, keep: int | None = None) -> None:
    """Delete the oldest finished runs, keeping the most recent ones and every run on hold."""
    limit = _KEEP_RUNS if keep is None else keep
    runs = sorted(
        (path for path in base.iterdir() if path.is_dir() and (path / "record.json").is_file()),
        key=lambda path: path.stat().st_mtime,
    )
    for old in runs[:-limit] if limit else runs:
        try:
            record = json.loads((old / "record.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if record.get("status") not in _ACTIVE and not record.get("hold"):
            shutil.rmtree(old, ignore_errors=True)


def create(
    estate: Path | None,
    window: Window,
    budget: int,
    model: str | None = None,
    parts: int = 6,
    parallel: int = 3,
    lead_budget: int | None = None,
    indexes: tuple[str, ...] | list[str] | None = None,
) -> str:
    checked = _indexes(indexes) if estate is None else None
    record = new_record(estate, window, budget, model, parts, parallel, lead_budget, checked)
    run_id = str(record["id"])
    path = directory(run_id)
    path.mkdir(mode=0o700, parents=True)
    _prune(path.parent)
    _save(path, record)
    return run_id


def _pipeline(workspace: str) -> Complete:
    url = f"{_default_base_url()}/v1/chat/completions"
    key = _setting("PIPELINE_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    from portal.platform.inference.model_addressing import workspaces  # noqa: PLC0415

    answer_cap = (workspaces().get(workspace) or {}).get("predict_limit")
    pinned: list[str | None] = []

    def complete(messages: list[Record], tools: list[Record], slot: int = 0) -> Record:
        if not pinned:
            pinned.append(_seat_pin(workspace))
        body: Record = {
            "model": workspace,
            "stream": False,
            "messages": messages,
            "tools": tools,
            "portal_client_tools_only": True,
        }
        if pinned[0]:
            body["portal_backend"] = pinned[0]
        if answer_cap:
            body["max_tokens"] = int(answer_cap)
        response = httpx.post(
            url, headers=headers, json=body, timeout=httpx.Timeout(1800, connect=10)
        )
        response.raise_for_status()
        answer: Record = response.json()
        return answer

    return complete


def _seat_pin(workspace: str) -> str | None:
    """The backend that is this seat's own engine: healthy, routed to it, serving its hint itself."""
    from portal.platform.inference.model_addressing import (  # noqa: PLC0415
        workspace_model_hint,
        workspace_routing_groups,
    )

    hint = workspace_model_hint(workspace)
    if not hint:
        return None
    key = _setting("PIPELINE_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        response = httpx.get(
            f"{_default_base_url()}/v1/backends", headers=headers, timeout=httpx.Timeout(15)
        )
        response.raise_for_status()
        data = response.json().get("data") or []
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    groups = set(workspace_routing_groups(workspace))
    serving = [
        backend
        for backend in data
        if isinstance(backend, dict) and hint in (backend.get("models") or [])
    ]
    routed = [backend for backend in serving if backend.get("group") in groups]
    chosen = (routed or serving)[:1]
    return str(chosen[0]["id"]) if chosen and chosen[0].get("id") else None


def _source(record: Record, path: Path) -> EvidenceSource:
    """The estate this run reads: Splunk unless the record names a recorded DuckDB file."""
    source = record.get("source") or {"kind": "duckdb", "estate": record.get("estate")}
    if source.get("kind") == "splunk":
        names = source.get("indexes") or None
        return splunk_source(tuple(names) if names else None)
    return DuckDBEvidence(
        Path(str(source["estate"])), Window(**record["window"]), path / "events.duckdb"
    )


def _work(run_id: str, lock: IO[str], complete: Complete | None) -> None:
    with lock:
        record, path = load(run_id), directory(run_id)
        if record["status"] not in _ACTIVE:
            return
        stop = (path / "cancel").exists
        source: EvidenceSource | None = None
        try:
            if stop():
                record["status"] = "cancelled"
            else:
                source = _source(record, path)
                investigate(
                    record,
                    source,
                    complete or _pipeline(record["workspace"]),
                    lambda: _save(path, record),
                    stop,
                )
        except Exception as exc:
            record.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        finally:
            close = getattr(source, "close", None)
            if callable(close):
                close()
        _save(path, record)


def resume(run_id: str, *, background: bool = False, complete: Complete | None = None) -> None:
    record = load(run_id)
    if record["status"] == "paused":
        record.update(status="running")
        record.pop("error", None)
        for session in record.get("sessions") or []:
            if session.get("status") == "paused":
                session["status"] = "running"
        _save(directory(run_id), record)
    lock = (directory(run_id) / "worker.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return
    if background:
        _WORKERS.submit(_work, run_id, lock, complete)
    else:
        _work(run_id, lock, complete)


def _status(record: Record) -> Record:
    checks = record.get("checks") or {}
    sessions = record.get("sessions") or []
    source = record.get("source") or {}
    return {
        "id": record["id"],
        "status": record["status"],
        "source": source.get("kind", "duckdb"),
        "indexes": source.get("indexes")
        or ("all readable" if source.get("kind") == "splunk" else None),
        "window": record["window"],
        "hold": bool(record.get("hold")),
        "queries": record.get(
            "queries", sum(1 for r in record["results"] if r.get("kind", "query") == "query")
        ),
        "budget": record["budget"],
        "lead_budget": record.get("lead_budget", record["budget"]),
        "parts": len(record.get("parts") or []),
        "turns": sum(len(session["turns"]) for session in sessions),
        "capacity_hits": record.get("capacity_hits", 0),
        "model_changes": record.get("model_changes", 0),
        "estate_hosts": record.get("estate_hosts"),
        "sessions": [
            {
                "role": session["role"],
                "part": session.get("part"),
                "status": session["status"],
                "queries": session["queries"],
                "turns": len(session["turns"]),
                "capacity_hits": session.get("capacity_hits", 0),
                "model_changes": session.get("model_changes", 0),
                "traces": session.get("traces", 0),
                "handoff_cut": session.get("handoff_cut"),
            }
            for session in sessions
        ],
        "error": record.get("error"),
        "unsupported": sum(1 for values in checks.values() if not values),
        "unknown_references": record.get("unknown_references", []),
    }


def start(
    start: float | str,
    end: float | str,
    budget: int = 45,
    model: str | None = None,
    parts: int = 6,
    parallel: int = 3,
    lead_budget: int | None = None,
    indexes: tuple[str, ...] | list[str] | None = None,
    estate: str | Path | None = None,
) -> Record:
    """Start on Splunk (the normal case) or on ``estate``, a recorded DuckDB file."""
    run_id = create(
        Path(estate) if estate is not None else None,
        window_of(start, end),
        budget,
        model,
        parts,
        parallel,
        lead_budget,
        indexes,
    )
    return follow(run_id)


def follow(run_id: str) -> Record:
    record = load(run_id)
    if record["status"] in _ACTIVE or record["status"] == "paused":
        resume(run_id, background=True)
        record = load(run_id)
    return _status(record)


def cancel(run_id: str) -> Record:
    record = load(run_id)
    if record["status"] in _ACTIVE:
        (directory(run_id) / "cancel").touch()
        resume(run_id, background=True)
    return {**_status(record), "cancellation_requested": (directory(run_id) / "cancel").exists()}


def hold(run_id: str, holding: bool = True) -> Record:
    """Keep (or release) a run past the store's twenty most recent, for as long as it is evidence."""
    record, path = load(run_id), directory(run_id)
    record["hold"] = bool(holding)
    _save(path, record)
    return _status(record)


def read(
    run_id: str,
    result: int | None = None,
    turn: int | None = None,
    session: int | None = None,
    offset: int = 0,
) -> Record:
    record = load(run_id)
    if offset < 0 or (result is not None and turn is not None):
        raise ValueError("choose one view and a nonnegative offset")
    if result is None and turn is None:
        data: Any = {k: record.get(k) for k in ("report", "checks", "unknown_references")}
        data["coverage"] = coverage(record)
    elif result is not None:
        rows = record["results"]
        if not 1 <= result <= len(rows):
            raise ValueError(f"number must be between 1 and {len(rows)}")
        data = next((row for row in rows if row["number"] == result), rows[result - 1])
    else:
        sessions = record.get("sessions") or []
        index = 0 if session is None else session
        if not 0 <= index < len(sessions):
            raise ValueError(f"session must be between 0 and {max(0, len(sessions) - 1)}")
        rows = sessions[index]["turns"]
        if turn is None or not 1 <= turn <= len(rows):
            raise ValueError(f"turn must be between 1 and {len(rows)}")
        data = rows[turn - 1]
    text = json.dumps(data, ensure_ascii=False)
    return {
        **_status(record),
        "offset": offset,
        "text": text[offset : offset + _PAGE],
        "next_offset": offset + _PAGE if offset + _PAGE < len(text) else None,
    }
