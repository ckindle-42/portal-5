"""Private investigation records and restartable workers shared by the CLI and review MCP."""

from __future__ import annotations

import fcntl
import json
import logging
import math
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any
from urllib.parse import quote

import httpx
import yaml

from portal.modules.security.core.review.model_client import _default_base_url, _setting
from portal.platform import untrusted
from portal.platform.mcp_host.eval_scope import CHAT_ID
from portal.platform.mcp_host.logging_config import redact_secrets

from . import challenge, loop, spl_time
from .evidence import EvidenceSource, Window
from .evidence_duckdb import DuckDBEvidence
from .evidence_splunk import SplunkEvidence
from .loop import Complete, Record
from .render import front_page, person_page
from .team import FOLLOW_DEFAULTS, coverage, investigate, resume_paused

_WORKERS = ThreadPoolExecutor(max_workers=1, thread_name_prefix="investigator")
_CHAT_RETRY_SECONDS = 10
_CHAT_WORKER: threading.Thread | None = None
_CHAT_WORKER_LOCK = threading.Lock()
_ACTIVE = {"queued", "running", "challenging"}
_PAGE = 4000
_KEEP_RUNS = 20
DEFAULT_QUERY_BUDGET = 25
DEFAULT_LEAD_BUDGET = 40
DEFAULT_PARTS = 6
DEFAULT_PARALLEL = 4
#: How cases are challenged when the workspace does not say.
_CHALLENGE = {
    "enabled": True,
    "challengers": 3,
    "budget": 12,
    "parallel": 3,
    "seats": [],
    "max_cases": 12,
    "search_parallel": 3,
}
_SEAT_SETTINGS = (
    "model_hint",
    "context_limit",
    "predict_limit",
    "reasoning_effort",
    "think",
    "emits_reasoning",
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "repeat_penalty",
    "presence_penalty",
    "seed",
)
_RUN_SAMPLING = ("temperature", "top_p", "top_k", "min_p")
_INDEX_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def _challenge() -> Record:
    """The security-reviewer workspace's `investigation_challenge`, over these defaults."""
    config = Path(__file__).resolve().parents[5] / "config" / "portal.yaml"
    workspace = yaml.safe_load(config.read_text())["workspaces"]["security-reviewer"]
    declared = workspace.get("investigation_challenge") or {}
    return {
        **_CHALLENGE,
        **{key: value for key, value in declared.items() if key in _CHALLENGE},
    }


def _workspace() -> str:
    config = Path(__file__).resolve().parents[5] / "config" / "portal.yaml"
    workspaces = yaml.safe_load(config.read_text())["workspaces"]
    return str(workspaces["security-reviewer"]["tool_model_defaults"]["investigation_start"])


def _code_commit() -> str:
    root = Path(__file__).resolve().parents[5]
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("could not record the investigation's source commit") from exc
    return result.stdout.strip()


def _seat_settings(workspace: str) -> Record:
    from portal.platform.inference.model_addressing import workspaces  # noqa: PLC0415

    config = workspaces().get(workspace) or {}
    return {key: config[key] for key in _SEAT_SETTINGS if key in config}


def _sampling_settings(workspace: str, overrides: Record | None) -> Record:
    defaults = _seat_settings(workspace)
    unknown = set(overrides or ()) - set(_RUN_SAMPLING)
    if unknown:
        raise ValueError(f"unsupported sampling setting(s): {', '.join(sorted(unknown))}")
    values = {key: defaults[key] for key in _RUN_SAMPLING if key in defaults}
    for key, value in (overrides or {}).items():
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
        ):
            raise ValueError(f"{key} must be a finite number")
        if key == "top_k":
            if not isinstance(value, int) or value < 1:
                raise ValueError("top_k must be a positive integer")
        elif (
            value < 0
            or (key == "temperature" and value > 2)
            or (key in ("top_p", "min_p") and value > 1)
        ):
            raise ValueError(f"{key} is outside its valid sampling range")
        values[key] = value
    return values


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


def _index_epoch(value: Any) -> float | None:
    """Epoch seconds from Splunk index metadata, or None when the value is unusable."""
    if value in (None, ""):
        return None
    try:
        text = str(value)
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text).timestamp()
    except (ValueError, TypeError):
        try:
            result = float(value)
        except (ValueError, TypeError):
            return None
        return result if math.isfinite(result) else None


def _index_catalog(source: SplunkEvidence, name: str) -> tuple[str, Record | None]:
    """Catalog status for a validated index name: ok, missing, or down."""
    if not _INDEX_NAME.fullmatch(name):
        raise ValueError(f"index {name} is not a Splunk index name")
    try:
        response = httpx.get(
            f"{source.url}/services/data/indexes/{quote(name, safe='._-')}",
            params={"output_mode": "json"},
            auth=(source.user, source.password),
            verify=source.verify,
            timeout=10.0,
        )
    except httpx.RequestError:
        return "down", None
    if response.status_code == 404:
        return "missing", None
    if response.status_code != 200:
        return "down", None
    try:
        entries = response.json().get("entry") or []
        content = entries[0].get("content") if entries else None
    except (ValueError, AttributeError, IndexError, TypeError):
        return "down", None
    return ("ok", content) if isinstance(content, dict) else ("down", None)


def _index_span(content: Record) -> tuple[float, float] | None:
    """Inclusive event span from catalog metadata, or None when the index holds no events."""
    try:
        total = int(content.get("totalEventCount") or 0)
    except (TypeError, ValueError):
        total = 0
    earliest, latest = _index_epoch(content.get("minTime")), _index_epoch(content.get("maxTime"))
    if total <= 0 or earliest is None or latest is None:
        return None
    return earliest, latest


def _span_overlaps(window: Window, earliest: float, latest: float) -> bool:
    """True when an event at either end of the index span falls inside the exclusive-end window."""
    return earliest < window.end and latest >= window.start


def _outside_window_error(
    name: str, window: Window, span: tuple[float, float] | None
) -> ValueError:
    """The named index is real, but this window holds none of its events."""
    asked = f"{window.start:.3f}..{window.end:.3f}"
    if span is None:
        return ValueError(
            f"index {name} has no events in window {asked}; Splunk reported no event span for it"
        )
    earliest, latest = span
    return ValueError(
        f"index {name} has no events in window {asked}; its events span {earliest:.3f}..{latest:.3f}"
    )


def _indexes(indexes: tuple[str, ...] | list[str] | None, window: Window) -> tuple[str, ...] | None:
    if indexes is None:
        return None
    names = tuple(dict.fromkeys(str(name).strip() for name in indexes if str(name).strip()))
    if not names:
        return None
    unsafe = [name for name in names if not _INDEX_NAME.fullmatch(name)]
    if unsafe:
        raise ValueError(f"index {', '.join(unsafe)} is not a Splunk index name")
    source = splunk_source(names)
    available = source.available_indexes(window)
    missing = [name for name in names if name not in available]
    if not missing:
        return names
    unread: list[str] = []
    outside: list[ValueError] = []
    catalog_down = False
    for name in missing:
        status, content = _index_catalog(source, name)
        if status == "down":
            catalog_down = True
            unread.append(name)
            continue
        if status == "missing" or content is None:
            unread.append(name)
            continue
        span = _index_span(content)
        if span is not None and _span_overlaps(window, span[0], span[1]):
            continue
        outside.append(_outside_window_error(name, window, span))
    if outside:
        raise (
            outside[0] if len(outside) == 1 else ValueError("; ".join(str(err) for err in outside))
        )
    if unread:
        if not available or catalog_down:
            raise ValueError(
                "Splunk listed no indexes with events in this window and its lookback; check the "
                "connection, dates, or index names"
            )
        raise ValueError(
            f"index {', '.join(unread)} is not readable; check its spelling and source access"
        )
    return names


def new_record(
    estate: Path | None,
    window: Window,
    budget: int = DEFAULT_QUERY_BUDGET,
    model: str | None = None,
    parts: int = DEFAULT_PARTS,
    parallel: int = DEFAULT_PARALLEL,
    lead_budget: int | None = DEFAULT_LEAD_BUDGET,
    indexes: tuple[str, ...] | None = None,
    *,
    challenge: Record | None = None,
    follow: Record | None = None,
    sampling: Record | None = None,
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
    settings_for_seat = _seat_settings(workspace)
    sampling_for_run = _sampling_settings(workspace, sampling)
    settings = dict(_challenge() if challenge is None else challenge)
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
        "code": _code_commit(),
        "engine": None,
        "seat_settings": {workspace: settings_for_seat},
        "sampling": sampling_for_run,
        "challenge": settings,
        "follow": dict(FOLLOW_DEFAULTS if follow is None else follow),
        "search_parallel": int(settings.get("search_parallel") or 1),
        "status": "queued",
        "results": [],
        "cases": [],
        "findings": [],
        "queries": 0,
        "turns": [],
        "repairs": 0,
        "hold": False,
    }


def directory(run_id: str) -> Path:
    if uuid.UUID(hex=run_id).hex != run_id:
        raise ValueError("invalid investigation id")
    output = Path(os.getenv("AI_OUTPUT_DIR", str(Path.home() / "AI_Output")))
    stores = [
        output / "review/investigations",
        output / "review/experiments/investigations",
        Path.home() / "AI_Output/review/investigations",
        Path.home() / "AI_Output/review/experiments/investigations",
        Path("/Volumes/data01/portal5_hunt/investigations"),
    ]
    configured = os.getenv("PORTAL_INVESTIGATOR_DIR")
    if configured:
        stores.append(Path(configured).expanduser())
    unique = list(dict.fromkeys(path.expanduser().absolute() for path in stores))
    for store in unique:
        path = store / run_id
        if (path / "record.json").is_file():
            return path
    return unique[0] / run_id


def _save(path: Path, record: Record) -> None:
    """Write the record, sealing a completed one at this write."""
    if record.get("status") == "complete":
        record["digest"] = loop.record_digest(record)
    else:
        record.pop("digest", None)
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
    budget: int = DEFAULT_QUERY_BUDGET,
    model: str | None = None,
    parts: int = DEFAULT_PARTS,
    parallel: int = DEFAULT_PARALLEL,
    lead_budget: int | None = DEFAULT_LEAD_BUDGET,
    indexes: tuple[str, ...] | list[str] | None = None,
    *,
    challenge: Record | None = None,
    sampling: Record | None = None,
) -> str:
    checked = _indexes(indexes, window) if estate is None else None
    record = new_record(
        estate,
        window,
        budget,
        model,
        parts,
        parallel,
        lead_budget,
        checked,
        challenge=challenge,
        sampling=sampling,
    )
    stamp(record)
    run_id = str(record["id"])
    path = directory(run_id)
    path.mkdir(mode=0o700, parents=True)
    _prune(path.parent)
    _save(path, record)
    return run_id


def _pipeline(workspace: str, record: Record) -> Complete:
    url = f"{_default_base_url()}/v1/chat/completions"
    key = _setting("PIPELINE_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    from portal.platform.inference.model_addressing import workspaces  # noqa: PLC0415

    answer_cap = (workspaces().get(workspace) or {}).get("predict_limit")
    pinned: list[str | None] = []

    def complete(messages: list[Record], tools: list[Record], slot: int = 0) -> Record:
        if not pinned:
            pin, engine = _seat_pin(workspace)
            pinned.append(pin)
            record.setdefault("seat_settings", {})[workspace] = _seat_settings(workspace)
            record.setdefault("seats", {})[workspace] = {
                "backend": pin,
                "engine": engine,
                "settings": record["seat_settings"][workspace],
            }
            if workspace == record["workspace"]:
                record["engine"] = engine
        body: Record = {
            "model": workspace,
            "stream": False,
            "messages": messages,
            "tools": tools,
            "portal_client_tools_only": True,
        }
        if workspace == record["workspace"]:
            body.update(record.get("sampling") or {})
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


def _seat_of(record: Record, slot: int) -> str:
    """The workspace one session asks, so challengers may sit on other models than the lead."""
    session: Record = next(
        (item for item in record.get("sessions") or [] if item.get("slot") == slot), {}
    )
    return str(session.get("seat") or record["workspace"])


def _seats(record: Record) -> Complete:
    """One request per session, on that session's own seat; a seat's caller is built once."""
    made: dict[str, Complete] = {}

    def complete(messages: list[Record], tools: list[Record], slot: int = 0) -> Record:
        workspace = _seat_of(record, slot)
        if workspace not in made:
            made[workspace] = _pipeline(workspace, record)
        return made[workspace](messages, tools, slot)

    return complete


def _seat_pin(workspace: str) -> tuple[str | None, str | None]:
    """The backend that is this seat's own engine: healthy, routed to it, serving its hint itself."""
    from portal.platform.inference.model_addressing import (  # noqa: PLC0415
        workspace_model_hint,
        workspace_routing_groups,
    )

    hint = workspace_model_hint(workspace)
    if not hint:
        return None, None
    key = _setting("PIPELINE_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        response = httpx.get(
            f"{_default_base_url()}/v1/backends", headers=headers, timeout=httpx.Timeout(15)
        )
        response.raise_for_status()
        data = response.json().get("data") or []
    except (httpx.HTTPError, ValueError, AttributeError):
        return None, None
    groups = set(workspace_routing_groups(workspace))
    serving = [
        backend
        for backend in data
        if isinstance(backend, dict) and hint in (backend.get("models") or [])
    ]
    routed = [backend for backend in serving if backend.get("group") in groups]
    chosen = (routed or serving)[:1]
    if not chosen:
        return None, None
    backend = chosen[0]
    return (
        str(backend["id"]) if backend.get("id") else None,
        str(backend["type"]) if backend.get("type") else None,
    )


def _source(record: Record, path: Path) -> EvidenceSource:
    """The estate this run reads: Splunk unless the record names a recorded DuckDB file."""
    source = record.get("source") or {"kind": "duckdb", "estate": record.get("estate")}
    if source.get("kind") == "splunk":
        names = source.get("indexes") or None
        return splunk_source(tuple(names) if names else None)
    return DuckDBEvidence(
        Path(str(source["estate"])), Window(**record["window"]), path / "events.duckdb"
    )


def _challenge_wanted(record: Record) -> bool:
    """Cases handed in that no fresh session has tested yet, while the stage is switched on."""
    return (
        bool((record.get("challenge") or {}).get("enabled"))
        and record["status"] in {"complete", "challenging"}
        and bool(record.get("cases"))
        and "verdicts" not in record
    )


def _advance(
    record: Record,
    source: EvidenceSource,
    complete: Complete,
    save: Callable[[], None],
    stop: Callable[[], bool],
) -> None:
    """Take the run from where it stopped to the end of its stage; the stage is in the record."""
    if record.get("stage") == "challenge":
        challenge.run(record, source, complete, save, stop)
    else:

        def checkpoint() -> None:
            if record["status"] != "complete":
                save()

        investigate(record, source, complete, checkpoint, stop)
        if record["status"] == "complete":
            challenge.run(record, source, complete, save, stop)


def _work(run_id: str, lock: IO[str], complete: Complete | None) -> None:
    with lock:
        record, path = load(run_id), directory(run_id)
        if record["status"] not in _ACTIVE and not _challenge_wanted(record):
            return
        stop = (path / "cancel").exists
        source: EvidenceSource | None = None
        try:
            if stop():
                record["status"] = "cancelled"
            else:
                source = _source(record, path)
                _advance(
                    record,
                    source,
                    complete or _seats(record),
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
        deliver_investigation(record, lambda: _save(path, record))


def _answer_question(record: Record, answer: str) -> None:
    if CHAT_ID.get().strip() != record.get("chat_id"):
        raise ValueError("answer this investigation from its originating chat")
    answer = answer.strip()
    if not answer or len(answer) > 4000:
        raise ValueError("answer must contain 1 to 4000 characters")
    position = record.get("paused_at")
    if not isinstance(position, list) or len(position) != 2:
        raise ValueError("the investigation question checkpoint is not readable")
    slot, count = position
    if not isinstance(slot, int) or not isinstance(count, int) or count < 1:
        raise ValueError("the investigation question checkpoint is not readable")
    try:
        turn = record["sessions"][slot]["turns"][count - 1]
    except (IndexError, KeyError, TypeError):
        raise ValueError("the investigation question checkpoint is not readable") from None
    if not turn.get("actions") or turn["actions"][-1][0] != "ask_analyst":
        raise ValueError("the investigation is not waiting for an analyst answer")
    turn.setdefault("replies", []).append(answer)
    record.pop("question", None)
    record.pop("question_context", None)


def resume(
    run_id: str,
    *,
    background: bool = False,
    complete: Complete | None = None,
    answer: str | None = None,
) -> None:
    lock = (directory(run_id) / "worker.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if answer is None:
            lock.close()
            return
        fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        record = load(run_id)
        if record["status"] == "paused":
            if record.get("question"):
                if answer is None:
                    lock.close()
                    return
                _answer_question(record, answer)
            elif answer is not None:
                raise ValueError("the investigation is not waiting for an analyst answer")
            resume_paused(record)
            _save(directory(run_id), record)
        elif answer is not None:
            raise ValueError("the investigation is not waiting for an analyst answer")
        if background:
            _WORKERS.submit(_work, run_id, lock, complete)
        else:
            _work(run_id, lock, complete)
    except BaseException:
        lock.close()
        raise


def _cost(record: Record) -> Record:
    """What the challenge stage may spend and what it has spent: bounded, and visible in status."""
    config = record.get("challenge") or {}
    sessions = [
        session for session in record.get("sessions") or [] if session["role"] == "challenge"
    ]
    planned_cases = len(challenge.challenged(record)) if config.get("enabled") else 0
    challengers = max(1, min(int(config.get("challengers") or 1), challenge._MAX_CHALLENGERS))
    budget = max(1, min(int(config.get("budget") or 1), 60))
    return {
        "enabled": bool(config.get("enabled")),
        "case_limit": int(config.get("max_cases") or 0),
        "cases": len(record.get("cases") or []),
        "challenged": len({session.get("case") for session in sessions}),
        "challengers": challengers,
        "budget_per_challenger": budget,
        "planned_queries": planned_cases * challengers * budget,
        "spent_queries": sum(int(session["queries"]) for session in sessions),
        "planned_traces": planned_cases * challengers * loop._MAX_TRACES,
        "spent_traces": sum(int(session.get("traces", 0)) for session in sessions),
        "sessions": len(sessions),
        "rulings": len(record.get("rulings") or []),
    }


def _period(window: Record) -> str:
    """The period in words, so a wrong date shows at once in a chat."""
    start, end = (
        datetime.fromtimestamp(window[edge], UTC).strftime("%Y-%m-%d %H:%M")
        for edge in ("start", "end")
    )
    return f"{start} to {end} UTC, {(window['end'] - window['start']) / 86_400:,.1f} days"


def _status(record: Record) -> Record:
    checks = record.get("checks") or {}
    sessions = record.get("sessions") or []
    source = record.get("source") or {}
    verdicts = record.get("verdicts") or []
    findings = record.get("findings") or []
    owed, called = loop.uncovered(record)
    status: Record = {
        "id": record["id"],
        "status": record["status"],
        "source": source.get("kind", "duckdb"),
        "indexes": source.get("indexes")
        or ("all readable" if source.get("kind") == "splunk" else None),
        "window": record["window"],
        "sampling": record.get("sampling") or {},
        "period": _period(record["window"]),
        "hold": bool(record.get("hold")),
        "queries": record.get(
            "queries", sum(1 for r in record["results"] if r.get("kind", "query") == "query")
        ),
        "budget": record["budget"],
        "lead_budget": record.get("lead_budget", record["budget"]),
        "parts": len(record.get("parts") or []),
        "turns": sum(len(session["turns"]) for session in sessions),
        "traces": sum(int(session.get("traces", 0)) for session in sessions),
        "capacity_hits": record.get("capacity_hits", 0),
        "model_changes": record.get("model_changes", 0),
        "estate_hosts": record.get("estate_hosts"),
        "stage": record.get("stage", "hunt"),
        "challenge": _cost(record),
        "verdicts": {
            where: sum(1 for verdict in verdicts if verdict["where"] == where)
            for where in ("act", "decide", "ordinary", "unchallenged", "context")
        },
        "findings": {
            "handed_in": len(findings),
            "followed": sum(1 for finding in findings if finding.get("followed_by") is not None),
            "ordinary": sum(1 for finding in findings if finding.get("says") == "ordinary"),
            "not_followed": [
                finding["number"] for finding in findings if finding.get("not_followed")
            ],
            "open": [finding["number"] for finding in owed],
            "ordinary_open": [finding["number"] for finding in called],
        },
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
    if record.get("chat_id"):
        status["chat"] = (
            "This run writes its result into the originating chat when it finishes, "
            "fails, or needs an answer. The analyst does not need to check back."
        )
    return status


def start(
    start: float | str,
    end: float | str,
    budget: int = DEFAULT_QUERY_BUDGET,
    model: str | None = None,
    parts: int = DEFAULT_PARTS,
    parallel: int = DEFAULT_PARALLEL,
    lead_budget: int | None = DEFAULT_LEAD_BUDGET,
    indexes: tuple[str, ...] | list[str] | None = None,
    estate: str | Path | None = None,
    sampling: Record | None = None,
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
        sampling=sampling,
    )
    return follow(run_id)


def follow(run_id: str, answer: str | None = None) -> Record:
    record = load(run_id)
    waiting_for_answer = record["status"] == "paused" and bool(record.get("question"))
    if waiting_for_answer:
        if answer is not None:
            resume(run_id, background=True, answer=answer)
    elif record["status"] in _ACTIVE or record["status"] == "paused" or _challenge_wanted(record):
        resume(run_id, background=True, answer=answer)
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
        data: Any = {k: record.get(k) for k in ("report", "checks", "unknown_references", "cases")}
        data["verdicts"] = record.get("verdicts") or []
        data["coverage"] = coverage(record)
        data["page"] = front_page(record, data["coverage"])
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
    text, scan = untrusted.guard_text("investigation_read", text, "investigation store")
    response: Record = {
        **_status(record),
        "page": data.get("page") if isinstance(data, dict) else None,
        "offset": offset,
        "text": text[offset : offset + _PAGE],
        "next_offset": offset + _PAGE if offset + _PAGE < len(text) else None,
    }
    if scan is not None:
        response["untrusted_scan"] = scan
    return response


logger = logging.getLogger(__name__)
_CHAT_ID = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
_CHAT_DONE = {"complete", "failed", "paused", "exhausted", "partial"}
_CHAT_TEXT_CAP = 8000


def stamp(record: Record) -> None:
    """Record the originating chat from MCP context; CLI and tool arguments leave it unset."""
    chat_id = CHAT_ID.get().strip()
    if _CHAT_ID.fullmatch(chat_id):
        record["chat_id"] = chat_id


def deliver_investigation(record: Record, save: Callable[[], None]) -> None:
    _deliver_chat(record, save, _investigation_chat_text(record), "investigation")


def deliver_risk_hunt(record: Record, save: Callable[[], None]) -> None:
    _deliver_chat(record, save, _risk_chat_text(record), "risk hunt")


def _deliver_chat(record: Record, save: Callable[[], None], text: str, kind: str) -> None:
    """Post once to the originating chat; a missing chat or key never fails the run."""
    chat_id = str(record.get("chat_id") or "")
    token = _chat_token(record)
    if not _chat_pending(record):
        return
    delivered = list(record.get("chat_delivered") or [])
    try:
        message_id = uuid.uuid5(
            uuid.NAMESPACE_URL, f"portal5:{chat_id}:{record.get('id')}:{token}"
        ).hex
        posted = _post_chat(chat_id, message_id, text)
    except Exception:
        logger.exception("%s %s chat delivery failed", kind, record.get("id"))
        return
    if posted is None:
        return
    delivered.append(token)
    record["chat_delivered"] = delivered
    save()
    if not posted:
        logger.info("%s %s chat %s was not writable", kind, record.get("id"), chat_id)


def _chat_pending(record: Record) -> bool:
    token = _chat_token(record)
    return bool(
        record.get("chat_id")
        and record.get("status") in _CHAT_DONE
        and token
        and token not in (record.get("chat_delivered") or [])
    )


def _chat_token(record: Record) -> str:
    status = str(record.get("status") or "")
    if status == "paused":
        if not record.get("question"):
            return f"paused:{record.get('paused_at')}:{record.get('error') or ''}"
        detail = record["question"]
        fingerprint = uuid.uuid5(
            uuid.NAMESPACE_URL, f"{record.get('id')}:{record.get('paused_at')}:{detail}"
        ).hex
        return f"paused:{fingerprint}"
    return status


def _investigation_chat_text(record: Record) -> str:
    run_id = record.get("id")
    status = record.get("status")
    window = record.get("window") or {}
    period = f" Window {_period(window)}." if window.get("start") and window.get("end") else ""
    if status == "paused":
        if question := record.get("question"):
            context = record.get("question_context") or ""
            text = (
                f"Investigation `{run_id}` needs your input.{period}\n\n{context}\n\n"
                f"Question: {question}\n\nReply with your answer. The same run will continue."
            )
            return _guard_chat_text("investigation_read", text, "investigation store")
        reason = record.get("error") or "the run stopped and can continue"
        text = (
            f"Investigation `{run_id}` paused and needs a follow to continue.{period}\n\n"
            f"{reason}\n\n"
            f"Reply in this chat with the run id and say to continue it."
        )
        return _guard_chat_text("investigation_read", text, "investigation store")
    if status in {"failed", "exhausted"}:
        reason = record.get("error") or status
        so_far = "Nothing was handed in before it stopped, so this run says nothing either way."
        if record.get("findings") or record.get("cases"):
            so_far = (
                "What was handed in before it stopped is below.\n\n"
                f"{person_page(record, coverage(record)).strip()}"
            )
        text = (
            f"The investigation did not finish.{period}\n\n"
            f"{reason}\n\n"
            f"{so_far}\n\nAsk to start it again after the failure is cleared.\n\n"
            f"To check: run `{run_id}`."
        )
        return _guard_chat_text("investigation_read", text, "investigation store")
    if status == "cancelled":
        text = (
            f"The investigation was cancelled.{period}\n\n"
            "It stopped before a finished report. What was handed in so far is below.\n\n"
            f"{person_page(record, coverage(record))}\n"
            f"Run `{run_id}`."
        )
        return _guard_chat_text("investigation_read", text, "investigation store")
    page = person_page(record, coverage(record))
    lead = (
        "The investigation finished." if status == "complete" else f"The investigation is {status}."
    )
    return _guard_chat_text(
        "investigation_read",
        f"{lead}{period}\n\n{page}Run `{run_id}`.",
        "investigation store",
    )


def _risk_chat_text(record: Record) -> str:
    run_id = record.get("id")
    status = record.get("status")
    error = record.get("error")
    cases = record.get("cases") or []
    window = record.get("window") or {}
    period = f" Window {_period(window)}." if window.get("start") and window.get("end") else ""
    lines = [f"Risk hunt `{run_id}` {status}.{period}", f"Cases found: {len(cases)}."]
    for number, case in enumerate(cases[:12], 1):
        entity = " ".join(str(case.get("entity") or "unknown entity").split())[:180]
        kind = " ".join(str(case.get("entity_type") or "entity").split())[:60]
        summary = " ".join(str(case.get("summary") or "").split())
        if not summary:
            claims = case.get("claims") or []
            summary = "; ".join(
                " ".join(str(claim.get("claim") or "").split())
                for claim in claims[:2]
                if isinstance(claim, dict) and claim.get("claim")
            )
        summary = summary[:420] or "No case summary was produced."
        lines.append(f"\n{number}. {kind} `{entity}` — {summary}")
        shown, total = case.get("evidence_shown"), case.get("evidence_total")
        if isinstance(shown, int) and isinstance(total, int):
            lines.append(f"   Evidence rows shown: {shown} of {total}.")
        unknowns = case.get("unknowns") or []
        if isinstance(unknowns, list) and unknowns and isinstance(unknowns[0], str):
            lines.append(f"   Still unknown: {' '.join(unknowns[0].split())[:220]}")
    if len(cases) > 12:
        lines.append(f"\nShowing 12 of {len(cases)} cases; ask for the remaining case pages.")
    if not cases:
        flagged = [item for item in record.get("entities") or [] if item.get("flagged")]
        lines.append(
            f"Entities evaluated: {len(record.get('entities') or [])}; flagged: {len(flagged)}."
        )
        for item in flagged[:6]:
            entity = " ".join(str(item.get("entity") or "unknown entity").split())[:160]
            kind = " ".join(str(item.get("entity_type") or "entity").split())[:60]
            lines.append(f"\n- {kind} `{entity}`, score {item.get('score', 'unknown')}.")
    if error:
        lines.append(f"\n\nRun detail: {error}")
    if len(cases) > 12:
        lines.append("Use risk_hunt_read with section `cases` and an offset to page further.")
    return _guard_chat_text("risk_hunt_read", "\n".join(lines), "risk-hunt store")


def _clip_chat(text: str) -> str:
    if len(text) <= _CHAT_TEXT_CAP:
        return text
    return text[: _CHAT_TEXT_CAP - 40] + "\n\n… truncated; read the stored run for the rest."


_LIVE_MARKUP = (
    (re.compile(r"\](?=[(\[:])"), "] "),
    (re.compile(r"!(?=\[)"), "! "),
    (re.compile(r"<(?=[A-Za-z/!?])"), "< "),
    (re.compile(r"&(?=#|[A-Za-z][A-Za-z0-9]*;)"), "& "),
    (re.compile(r"(?i)http(?=s?:/)"), "hxxp"),
    (re.compile(r"(?i)ftp(?=s?:/)"), "fxp"),
    (re.compile(r"(?i)www\.(?=\w)"), "www[.]"),
)


def _inert(text: str) -> str:
    """Log-derived text in a chat may not render as a link, an image or HTML."""
    for pattern, replacement in _LIVE_MARKUP:
        text = pattern.sub(replacement, text)
    return text


def _guard_chat_text(tool: str, text: str, source: str) -> str:
    # Scan and redact what the log really said; neutralising first would hide both.
    guarded, _ = untrusted.guard_text(tool, text, source)
    redacted = redact_secrets(guarded, max_chars=max(2 * len(guarded), _CHAT_TEXT_CAP))
    return _clip_chat(_inert(redacted))


def _post_chat(chat_id: str, message_id: str, text: str) -> bool | None:
    key = os.environ.get("OWUI_API_KEY", "").strip()
    if not key:
        return None
    base = (os.environ.get("OPENWEBUI_URL") or "http://localhost:8080").rstrip("/")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=httpx.Timeout(10.0)) as client:
        chat = client.get(f"{base}/api/v1/chats/{chat_id}", headers=headers)
        if chat.status_code == 404:
            return False
        if chat.status_code in {401, 403}:
            return None
        chat.raise_for_status()
        payload = chat.json()
        if not isinstance(payload, dict):
            return None
        if payload.get("run_ids"):
            return None
        chat_data = payload.get("chat")
        history = chat_data.get("history", {}) if isinstance(chat_data, dict) else {}
        messages = history.get("messages", {}) if isinstance(history, dict) else {}
        if not isinstance(messages, dict):
            messages = {}
        if message_id not in messages:
            body: dict[str, Any] = {
                "messages": {
                    message_id: {
                        "id": message_id,
                        "role": "assistant",
                        "content": text,
                        "parentId": _chat_current_id(payload),
                        "childrenIds": [],
                        "done": True,
                        "timestamp": int(time.time()),
                    }
                }
            }
            posted = client.post(
                f"{base}/api/v1/chats/{chat_id}/messages", headers=headers, json=body
            )
            if posted.status_code == 404:
                return False
            if posted.status_code in {401, 403}:
                return None
            posted.raise_for_status()
        reloaded = client.post(
            f"{base}/api/v1/chats/{chat_id}/messages/{message_id}/event",
            headers=headers,
            json={"type": "chat:reload", "data": {}},
        )
        if reloaded.status_code == 404:
            return False
        if reloaded.status_code in {401, 403}:
            return None
        reloaded.raise_for_status()
    return True


def _chat_current_id(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    chat = payload.get("chat") if isinstance(payload.get("chat"), dict) else payload
    history = chat.get("history") if isinstance(chat, dict) else None
    current = history.get("currentId") if isinstance(history, dict) else None
    if isinstance(current, str) and current:
        return current
    current = payload.get("current_message_id") or payload.get("currentId")
    return current if isinstance(current, str) and current else None


def _delivery_roots(risk_root: Path | None) -> list[tuple[str, Path]]:
    output = Path(os.getenv("AI_OUTPUT_DIR", str(Path.home() / "AI_Output"))).expanduser()
    investigation_roots = [
        output / "review/investigations",
        output / "review/experiments/investigations",
        Path.home() / "AI_Output/review/investigations",
        Path.home() / "AI_Output/review/experiments/investigations",
        Path("/Volumes/data01/portal5_hunt/investigations"),
    ]
    if configured := os.getenv("PORTAL_INVESTIGATOR_DIR"):
        investigation_roots.append(Path(configured).expanduser())
    roots = [("investigation", root) for root in investigation_roots]
    if risk_root is not None:
        roots.append(("risk hunt", risk_root))
    seen: set[tuple[str, Path]] = set()
    unique: list[tuple[str, Path]] = []
    for kind, root in roots:
        item = (kind, root.absolute())
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _retry_chat_deliveries(roots: list[tuple[str, Path]]) -> None:
    # Run records reach many megabytes: read one again only after its file changes.
    settled: dict[Path, int] = {}
    while True:
        for kind, root in roots:
            try:
                records = list(root.glob("*/record.json")) if root.is_dir() else []
            except OSError:
                continue
            for path in records:
                try:
                    changed = path.stat().st_mtime_ns
                    if settled.get(path) == changed:
                        continue
                    with (path.parent / "worker.lock").open("a") as lock:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            continue
                        record: Record = json.loads(path.read_text(encoding="utf-8"))
                        if not _chat_pending(record):
                            settled[path] = changed
                            continue

                        def save(path: Path = path, record: Record = record) -> None:
                            _save(path.parent, record)

                        if kind == "risk hunt":
                            deliver_risk_hunt(record, save)
                        else:
                            deliver_investigation(record, save)
                except (OSError, ValueError, TypeError):
                    logger.exception("chat delivery retry failed for run %s", path.parent.name)
        time.sleep(_CHAT_RETRY_SECONDS)


def start_chat_delivery_worker(risk_root: Path | None = None) -> None:
    global _CHAT_WORKER
    if not os.environ.get("OWUI_API_KEY", "").strip():
        logger.warning("chat delivery retry worker disabled because OWUI_API_KEY is missing")
        return
    with _CHAT_WORKER_LOCK:
        if _CHAT_WORKER is not None and _CHAT_WORKER.is_alive():
            return
        _CHAT_WORKER = threading.Thread(
            target=_retry_chat_deliveries,
            args=(_delivery_roots(risk_root),),
            name="investigation-chat-delivery",
            daemon=True,
        )
        _CHAT_WORKER.start()
