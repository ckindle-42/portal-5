"""Per-turn operational trace — bounded, file-backed, never consulted by routing.

Ground Rule 4 keeps conversation state out of the pipeline. This module holds
*operational* state only, on the same footing as ``metrics_state.json``: a
record of what the router decided and what the tool loop did on one turn,
written once at the end of that turn, read only by an operator through
``/v1/trace/*``. Nothing here is ever read back into a routing, backend or
tool decision, and the store is discarded when the container restarts.

Why a directory instead of a process-local ring: ``PIPELINE_WORKERS`` defaults
to 2, so an in-memory ring would scatter turns across worker processes and a
lookup would miss whenever the read landed on the wrong worker — the same
cross-process problem ``PROMETHEUS_MULTIPROC_DIR`` already solves for metrics.
Records go to a tmpfs directory shared by every worker in the container.

Capture is metadata by default: workspace resolution chain, backend and model,
tool names with durations and outcomes, plus one bounded result per execution
(success, error type, stdout/stderr heads, or a content-free structured shape).
Message and tool-argument bodies are captured only when ``PORTAL_TRACE_BODIES``
is set, because prompts are user content and this store is readable by anyone
holding the pipeline key.

Every public helper swallows its own exceptions. A trace failure must never
change the outcome of a turn.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import os
import re
import tempfile
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

_TRUE = frozenset({"1", "true", "yes", "on"})


def _flag(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in _TRUE


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


ENABLED: bool = _flag("PORTAL_TRACE", "1")
CAPTURE_BODIES: bool = _flag("PORTAL_TRACE_BODIES", "0")
MAX_RECORDS: int = _env_int("PORTAL_TRACE_MAX", 200)
# Keep enough room for the compact fallback record even when an operator sets
# an unusually small limit. Records stay valid JSON at every configured size.
MAX_RECORD_BYTES: int = max(512, _env_int("PORTAL_TRACE_MAX_BYTES", 32768))
#: Characters of each captured message kept verbatim; the rest is a size and a hash.
HEAD_CHARS: int = 160
#: Always-on tool error/stdout/stderr heads on ``tool.completed``. Full bodies stay opt-in.
TOOL_RESULT_HEAD_CHARS: int = 512
TOOL_RECEIPT_MAX_BYTES = 1024
_RECEIPT_TEXT_MAX_CHARS = 720
_RECEIPT_TEXT_KEYS = frozenset({"text", "snippet", "content"})
_SECRET_ASSIGN = re.compile(
    r"(?i)\b((?:authorization|api[_-]?key|password|secret|access[_-]?token|token|bearer)"
    r"\s*[:=]\s*)(\S+)"
)

# Correlation ids are minted as ``p5-<hex12>`` but may be supplied by a client
# through X-Correlation-ID, so the id is a filename component we do not trust.
_CID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_REDACT = ("authorization", "api_key", "apikey", "password", "secret")


def _is_credential_key(lowered: str) -> bool:
    """A credential-shaped key: the names in _REDACT, or a singular *token (access_token,
    x-token). Token *counts* (reasoning_tokens, prompt_tokens, max_tokens) are not secrets:
    blanking them turned the T1 timing rollup's counts into "<redacted>" in /v1/trace and the
    WFE runner then failed adding to them (campaign wfe_math_20261018c, every row
    HARNESS_ERROR)."""
    return any(name in lowered for name in _REDACT) or lowered.endswith("token")


def trace_dir() -> Path:
    """Directory holding one JSON record per turn (tmpfs inside the container)."""
    configured = os.environ.get("PORTAL_TRACE_DIR", "").strip()
    return Path(configured) if configured else Path(tempfile.gettempdir()) / "portal_traces"


def _redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return redact(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    return value


def redact(mapping: dict[str, Any]) -> dict[str, Any]:
    """Copy *mapping* with credential-shaped values replaced by a marker."""
    out: dict[str, Any] = {}
    for key, value in mapping.items():
        lowered = str(key).lower()
        out[key] = "<redacted>" if _is_credential_key(lowered) else _redact_value(value)
    return out


def _redact_secret_text(text: str) -> str:
    return _SECRET_ASSIGN.sub(r"\1<redacted>", text)


def _parse_tool_payload(result: Any) -> dict[str, Any] | None:
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except json.JSONDecodeError:
            return None
    if not isinstance(result, dict):
        return None
    return redact(result)


def _stream_text(value: Any) -> str:
    return _redact_secret_text(value) if isinstance(value, str) else ""


def _clip_head(text: str) -> tuple[str, bool]:
    if len(text) <= TOOL_RESULT_HEAD_CHARS:
        return text, False
    return text[:TOOL_RESULT_HEAD_CHARS], True


def _error_message(parsed: dict[str, Any] | None) -> str:
    """The tool's own error string, when the payload carries one."""
    if not isinstance(parsed, dict):
        return ""
    for key in ("error", "message", "detail"):
        value = parsed.get(key)
        if isinstance(value, str) and value.strip():
            return value
    if parsed.get("isError") is True:
        text = parsed.get("text")
        if isinstance(text, str) and text.strip():
            return text
    return ""


def _result_shape(parsed: dict[str, Any] | None) -> dict[str, Any]:
    """Summarize structured results without recording their user content."""
    if not isinstance(parsed, dict):
        return {}
    shape: dict[str, Any] = {"keys": sorted(parsed)[:16]}
    for key in ("memories", "results", "matches", "documents", "hits", "nodes", "edges"):
        items = parsed.get(key)
        if isinstance(items, list):
            shape[f"{key}_count"] = len(items)
            if key == "memories":
                shape["memory_ids"] = [
                    str(item["id"])
                    for item in items[:5]
                    if isinstance(item, dict) and item.get("id")
                ]
    count = parsed.get("num_results")
    if isinstance(count, int) and not isinstance(count, bool):
        shape["num_results"] = count
    return shape


def _receipt_field(key: str, value: Any) -> Any | None:
    lowered = key.casefold().replace("-", "_")
    if _is_credential_key(lowered):
        return None
    if isinstance(value, bool):
        return value if lowered in {"success", "complete", "completed"} else None
    if isinstance(value, list) and (lowered.endswith(("_id", "_ids")) or lowered == "id"):
        return [str(item)[:120] for item in value[:5] if isinstance(item, (str, int))]
    if isinstance(value, (int, float)):
        if (
            lowered in {"count", "index", "num_results", "total", "file_size", "bytes"}
            or lowered.endswith(("_count", "_total", "_requests", "_events", "_leads", "_bytes"))
            or lowered in {"events", "leads", "splunk_requests"}
        ):
            return value
        return None
    if not isinstance(value, str) or not value.strip():
        return None
    if not (
        lowered
        in {
            "id",
            "uuid",
            "status",
            "state",
            "stage",
            "outcome",
            "index",
            "citation",
            "ref",
            "source",
            "source_file",
            "filename",
            "document",
            "title",
            "name",
            "summary",
            "message",
            "snippet",
            "content",
            "text",
            # a finished edit's source fingerprint — pixels, not the temp file
            "source_pixels_sha256",
        }
        or lowered.endswith(("_id", "_uuid", "_identifier", "_index", "_status", "_state"))
        or "url" in lowered
        or "link" in lowered
    ):
        return None
    value = " ".join(_redact_secret_text(value).split())
    if "url" in lowered or "link" in lowered:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        with contextlib.suppress(ValueError):
            if parts.port:
                host = f"{host}:{parts.port}"
        value = urlunsplit((parts.scheme, host, parts.path, "", ""))
    limit = _RECEIPT_TEXT_MAX_CHARS if lowered in _RECEIPT_TEXT_KEYS else 120
    return value[:limit] or None


def _receipt_add(receipt: dict[str, Any], key: str, value: Any) -> None:
    clean = _receipt_field(key, value)
    if clean is not None and key not in receipt and len(receipt) < 24:
        receipt[key] = clean


def _put_memory_ids(receipt: dict[str, Any], name: str, values: list[Any]) -> None:
    """Every memory id, not a 5-id prefix. The byte fit drops a tail and flags it."""
    key = f"{name}_ids"
    if key in receipt:
        return
    ids = [
        str(item["id"])[:120]
        for item in values
        if isinstance(item, dict) and isinstance(item.get("id"), (str, int))
    ]
    if ids:
        receipt[key] = ids


_IDENTITY_LISTS = frozenset({"leaves", "requirement_ids"})
_IDENTITY_TEXT_MAX = 240


def _keep_listed_identities(name: str, values: list[Any], receipt: dict[str, Any]) -> None:
    """Fold requirement identities from a list into the one scalar receipt field."""
    if name not in _IDENTITY_LISTS:
        return
    found = [item.strip() for item in values if isinstance(item, str) and item.strip()]
    if not found:
        return
    existing = receipt.get("requirement_id")
    chosen: list[str] = []
    prior = existing.split("|") if isinstance(existing, str) else []
    for item in [part.strip() for part in prior if part.strip()] + found:
        if item in chosen:
            continue
        if len(" | ".join([*chosen, item])) > _IDENTITY_TEXT_MAX:
            break
        chosen.append(item)
    if not chosen:
        return
    if "requirement_id" not in receipt and len(receipt) >= 24:
        return
    receipt["requirement_id"] = " | ".join(chosen)


def _receipt_visit_list(name: str, values: list[Any], receipt: dict[str, Any], depth: int) -> None:
    _receipt_add(receipt, f"{name}_count", len(values))
    if name.casefold() in {"memory", "memories"}:
        _put_memory_ids(receipt, name, values)
        return
    _keep_listed_identities(name, values, receipt)
    ids = [
        item["id"]
        for item in values[:5]
        if isinstance(item, dict) and isinstance(item.get("id"), (str, int))
    ]
    if not ids:
        ids = [
            item["index"].strip()
            for item in values[:5]
            if isinstance(item, dict)
            and isinstance(item.get("index"), str)
            and item["index"].strip()
        ]
    if ids:
        _receipt_add(receipt, f"{name}_ids", ids)
    for item in values[:5]:
        _receipt_visit(item, receipt, name, depth + 1)


def _fit_receipt(receipt: dict[str, Any]) -> None:
    while receipt:
        encoded = json.dumps(receipt, separators=(",", ":")).encode("utf-8")
        if len(encoded) <= TOOL_RECEIPT_MAX_BYTES:
            return
        shrunk = False
        for key in ("memories_ids", "memory_ids"):
            ids = receipt.get(key)
            if isinstance(ids, list) and len(ids) > 1:
                receipt[key] = ids[:-1]
                receipt[f"{key}_truncated"] = True
                shrunk = True
                break
        if shrunk:
            continue
        long_key = max(
            (k for k, v in receipt.items() if isinstance(v, str) and len(v) > 120),
            key=lambda k: len(receipt[k]),
            default=None,
        )
        if long_key is not None:
            overflow = len(encoded) - TOOL_RECEIPT_MAX_BYTES
            keep = max(120, len(receipt[long_key]) - overflow - 8)
            receipt[long_key] = receipt[long_key][:keep]
            continue
        receipt.pop(next(reversed(receipt)))


def _receipt_visit(value: Any, receipt: dict[str, Any], parent: str = "", depth: int = 0) -> None:
    if depth > 4:
        return
    if not isinstance(value, dict):
        if parent:
            _receipt_add(receipt, parent, value)
        return
    for key, child in value.items():
        name = str(key)[:64]
        if isinstance(child, dict):
            _receipt_visit(child, receipt, name, depth + 1)
        elif isinstance(child, list):
            _receipt_visit_list(name, child, receipt, depth)
        else:
            nested = None
            if isinstance(child, str) and child.lstrip().startswith(("{", "[")):
                with contextlib.suppress(json.JSONDecodeError):
                    nested = json.loads(child)
            if isinstance(nested, (dict, list)):
                _receipt_visit(nested, receipt, name, depth + 1)
            else:
                _receipt_add(receipt, name, child)


def _tool_receipt(parsed: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        return {}
    receipt: dict[str, Any] = {}
    _receipt_visit(parsed, receipt)
    _fit_receipt(receipt)
    return receipt


def _tool_status(parsed: dict[str, Any] | None, error_type: str) -> tuple[bool, str]:
    if error_type:
        return False, error_type[:80]
    if not isinstance(parsed, dict):
        return True, ""
    declared = parsed.get("error_type")
    etype = declared[:80] if isinstance(declared, str) else ""
    if not etype and parsed.get("timed_out"):
        etype = "timeout"
    elif not etype and (parsed.get("error") or parsed.get("isError") is True):
        etype = "tool_error"
    success = bool(parsed.get("success")) if "success" in parsed else not etype
    if parsed.get("timed_out") or parsed.get("isError") is True:
        success = False
    return success, etype


def tool_result_failed(result: Any) -> bool:
    """True when a tool payload is a failure, including MCP ``isError``."""
    parsed = result if isinstance(result, dict) else None
    success, _etype = _tool_status(parsed, "")
    return not success


def bounded_tool_result(result: Any, *, error_type: str = "") -> dict[str, Any]:
    """Tool name stays on the span. This is the capped, redacted execution receipt."""
    parsed = _parse_tool_payload(result)
    stdout_head, stdout_cut = _clip_head(_stream_text((parsed or {}).get("stdout")))
    stderr_head, stderr_cut = _clip_head(_stream_text((parsed or {}).get("stderr")))
    success, etype = _tool_status(parsed, error_type)
    message = _error_message(parsed)
    if not message and not success and isinstance(result, str):
        message = result
    error_head, error_cut = _clip_head(_stream_text(message))
    fields: dict[str, Any] = {
        "success": success,
        "error_type": etype,
        "error_head": error_head,
        "stdout_head": stdout_head,
        "stderr_head": stderr_head,
    }
    receipt = _tool_receipt(parsed)
    if receipt:
        fields["receipt"] = receipt
    if not stdout_head and not stderr_head:
        fields["result_shape"] = _result_shape(parsed)
    if error_cut:
        fields["error_truncated"] = True
    if stdout_cut:
        fields["stdout_truncated"] = True
    if stderr_cut:
        fields["stderr_truncated"] = True
    return fields


class TurnTrace:
    """One turn's spans, written to disk by :meth:`finalize`.

    ``finalize`` overwrites rather than no-ops, which is what lets the handler's
    ``finally`` and the streaming generator's ``finally`` both call it: the
    handler returns as soon as the response headers are ready, so its write
    captures the routing decision, and the later streaming write replaces that
    record with the complete one including every tool hop. A client that
    disconnects mid-stream still leaves the earlier, partial record on disk.
    """

    __slots__ = ("cid", "started_at", "_t0", "_spans", "_meta", "_bodies", "_seen")

    def __init__(self, cid: str) -> None:
        self.cid = cid
        self.started_at = time.time()
        self._t0 = time.monotonic()
        self._spans: list[dict[str, Any]] = []
        # Present on every record, including turns that return before routing.
        self._meta: dict[str, Any] = {"requested": None}
        self._bodies: dict[str, Any] = {}
        self._seen = 0

    def span(self, name: str, **fields: Any) -> None:
        """Append one named event with its offset from the start of the turn."""
        self._spans.append(
            {
                "name": name,
                "at_ms": round((time.monotonic() - self._t0) * 1000, 1),
                **redact(fields),
            }
        )

    def set(self, **fields: Any) -> None:
        """Merge turn-level facts (workspace, backend, model, outcome)."""
        self._meta.update(redact(fields))

    def capture(self, **fields: Any) -> None:
        """Keep opt-in message or tool-argument bodies on this turn."""
        for key, value in redact(fields).items():
            if key == "backend_request" and isinstance(value, dict):
                value = self._digest_request(value)
            if key not in self._bodies:
                self._bodies[key] = value
            elif isinstance(self._bodies[key], list):
                self._bodies[key].append(value)
            else:
                self._bodies[key] = [self._bodies[key], value]

    def _digest_request(self, body: dict[str, Any]) -> dict[str, Any]:
        """One tool-loop hop's request, compact: the messages new since the previous
        hop (role, size, sha256, head) plus a hash of the prefix already seen.

        A hop re-sends the whole conversation, so keeping every hop's full messages
        outgrows the record cap and loses the lot. The digest still shows whether each
        ``role:tool`` result arrived whole (``chars``/``sha256``), in order (``i``), and
        whether earlier messages were left untouched (``prefix_sha256``).
        """
        messages = body.get("messages") or []
        start = min(self._seen, len(messages))
        prefix = json.dumps(messages[:start], default=str, sort_keys=True)
        entries = []
        for i, msg in enumerate(messages[start:], start):
            raw = msg.get("content") if isinstance(msg, dict) else msg
            text = raw if isinstance(raw, str) else json.dumps(raw, default=str)
            entry: dict[str, Any] = {
                "i": i,
                "role": msg.get("role") if isinstance(msg, dict) else None,
                "chars": len(text),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
                "head": text[:HEAD_CHARS],
            }
            if len(text) > HEAD_CHARS:
                entry["head_truncated"] = True
            if isinstance(msg, dict) and msg.get("tool_call_id"):
                entry["tool_call_id"] = msg["tool_call_id"]
            if isinstance(msg, dict) and msg.get("tool_calls"):
                entry["tool_calls"] = len(msg["tool_calls"])
            entries.append(entry)
        self._seen = len(messages)
        return {
            "n_messages": len(messages),
            "new_from": start,
            "prefix_sha256": hashlib.sha256(prefix.encode("utf-8")).hexdigest()[:16],
            "tools": len(body.get("tools") or []),
            "params": {k: v for k, v in body.items() if k not in ("messages", "tools")},
            "messages": entries,
        }

    def to_dict(self) -> dict[str, Any]:
        record = {
            "correlation_id": self.cid,
            "started_at": self.started_at,
            "duration_ms": round((time.monotonic() - self._t0) * 1000, 1),
            "bodies_captured": CAPTURE_BODIES,
            # Derived from completed spans so this count cannot drift from the record.
            "tool_calls": sum(1 for s in self._spans if s.get("name") == "tool.completed"),
            **self._meta,
            "spans": list(self._spans),
        }
        if self._bodies:
            record["bodies"] = dict(self._bodies)
        return record

    def finalize(self) -> None:
        """Write (or rewrite) this turn's record. Never raises."""
        with contextlib.suppress(Exception):
            _write(self.cid, self.to_dict())


_current: ContextVar[TurnTrace | None] = ContextVar("portal_turn_trace", default=None)


def start_trace(cid: str) -> TurnTrace | None:
    """Open a trace for *cid* and bind it to the request context.

    Bound inside the request handler rather than in ``CorrelationIdMiddleware``:
    the middleware resets its contextvar once ``call_next`` returns, which for a
    streaming response is before the body generator has run. The generator
    executes in a child task holding a copy of the context taken at spawn time,
    so a handler-bound trace stays reachable for the whole stream.
    """
    if not ENABLED or not _CID_RE.match(cid or ""):
        return None
    trace = TurnTrace(cid)
    _current.set(trace)
    return trace


def current_trace() -> TurnTrace | None:
    """The trace for the turn in flight, or ``None`` when tracing is off."""
    return _current.get()


def span(name: str, **fields: Any) -> None:
    """Record a span on the current turn. No-op when tracing is off."""
    with contextlib.suppress(Exception):
        trace = _current.get()
        if trace is not None:
            trace.span(name, **fields)


def note_hint_mismatch(
    *, workspace: str, hinted: str, served: str, backend: str, path: str
) -> None:
    """Record that the seat's model_hint was not what the backend served."""
    span(
        "model.hint_mismatch",
        workspace=workspace,
        hinted=hinted,
        served=served,
        backend=backend,
        path=path,
    )


def note_routing_memory_chars(chars: int) -> None:
    """Add the system-side memory text size to an existing auto-route receipt."""
    with contextlib.suppress(Exception):
        trace = _current.get()
        if trace is None:
            return
        receipt = trace._meta.get("routing_receipt")
        if not isinstance(receipt, dict):
            return
        trace.set(
            routing_receipt={
                **receipt,
                "memory_chars_excluded": int(receipt.get("memory_chars_excluded", 0))
                + max(0, chars),
            }
        )


def note(**fields: Any) -> None:
    """Merge turn-level facts onto the current turn. No-op when tracing is off."""
    with contextlib.suppress(Exception):
        trace = _current.get()
        if trace is not None:
            trace.set(**fields)


def capture(**fields: Any) -> None:
    """Capture message or tool-argument bodies only when explicitly enabled."""
    with contextlib.suppress(Exception):
        trace = _current.get()
        if CAPTURE_BODIES and trace is not None:
            trace.capture(**fields)


def finalize_trace() -> None:
    """Write the current turn's record. Safe to call more than once."""
    with contextlib.suppress(Exception):
        trace = _current.get()
        if trace is not None:
            trace.finalize()


def _write(cid: str, record: dict[str, Any]) -> None:
    directory = trace_dir()
    directory.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(record, default=str, separators=(",", ":"))
    if len(payload.encode("utf-8")) > MAX_RECORD_BYTES:
        # Spans go first: the captured bodies are the opt-in evidence, so they stay
        # whenever they fit on their own.
        thin = {k: v for k, v in record.items() if k != "spans"}
        thin["truncated"] = True
        thin["spans"] = []
        payload = json.dumps(thin, default=str, separators=(",", ":"))
        if len(payload.encode("utf-8")) > MAX_RECORD_BYTES:
            thin.pop("bodies", None)
            thin["bodies_dropped"] = True
            payload = json.dumps(thin, default=str, separators=(",", ":"))
        if len(payload.encode("utf-8")) > MAX_RECORD_BYTES:
            thin = {"correlation_id": cid, "truncated": True, "spans": []}
            payload = json.dumps(thin, separators=(",", ":"))
        if len(payload.encode("utf-8")) > MAX_RECORD_BYTES:
            raise ValueError("minimum trace record exceeds configured size limit")
    target = directory / f"{cid}.json"
    tmp = directory / f".{cid}.{os.getpid()}.tmp"
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(target)
    _prune(directory)


def _prune(directory: Path) -> None:
    """Keep the newest ``MAX_RECORDS`` records; drop the rest."""
    with contextlib.suppress(Exception):
        entries = [e for e in os.scandir(directory) if e.name.endswith(".json")]
        if len(entries) <= MAX_RECORDS:
            return
        entries.sort(key=lambda e: e.stat().st_mtime, reverse=True)
        for stale in entries[MAX_RECORDS:]:
            with contextlib.suppress(OSError):
                os.unlink(stale.path)


def read_trace(cid: str) -> dict[str, Any] | None:
    """Load one record by correlation id, or ``None`` when it is not on disk."""
    if not _CID_RE.match(cid or ""):
        return None
    path = trace_dir() / f"{cid}.json"
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001 — a missing or half-written record is not an error
        return None


def recent_traces(limit: int = 20) -> list[dict[str, Any]]:
    """Summaries of the most recent turns, newest first."""
    directory = trace_dir()
    try:
        entries = [e for e in os.scandir(directory) if e.name.endswith(".json")]
    except OSError:
        return []
    entries.sort(key=lambda e: e.stat().st_mtime, reverse=True)
    out: list[dict[str, Any]] = []
    for entry in entries[: max(1, limit)]:
        record = read_trace(entry.name[: -len(".json")])
        if record is None:
            continue
        out.append(
            {
                key: record.get(key)
                for key in (
                    "correlation_id",
                    "started_at",
                    "duration_ms",
                    "workspace",
                    "requested",
                    "persona",
                    "backend",
                    "model",
                    "outcome",
                    "owui_task",
                    "tool_calls",
                )
            }
        )
    return out


_FIELDS = (
    "prefill_s",
    "ttft_s",
    "reasoning_tokens",
    "reasoning_deltas",
    "answer_deltas",
    "reasoning_chars",
    "answer_chars",
    "reasoning_s",
    "answer_tokens",
    "answer_s",
    "answer_tps",
    "tool_s",
    "total_s",
    "timing_source",
    "split_source",
)
_ADDITIVE = (
    "prefill_s",
    "reasoning_tokens",
    "reasoning_deltas",
    "answer_deltas",
    "reasoning_chars",
    "answer_chars",
    "reasoning_s",
    "answer_tokens",
    "answer_s",
    "tool_s",
    "total_s",
)
_CURRENT: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "portal_timings", default=None
)


def _empty() -> dict[str, Any]:
    return {
        name: (0 if name in ("tool_s", "reasoning_deltas", "answer_deltas") else None)
        for name in _FIELDS
    }


def _blank() -> dict[str, Any]:
    return dict.fromkeys(_FIELDS)


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result >= 0 else None


def _int(value: Any) -> int | None:
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    return result if result >= 0 else None


def _finish(values: dict[str, Any]) -> dict[str, Any]:
    out = {name: values.get(name) for name in _FIELDS}
    if out.get("timing_source") not in ("engine", "measured"):
        out["timing_source"] = "measured"
    if out.get("split_source") not in ("engine", "deltas", "chars"):
        out["split_source"] = None
    answer_s, answer_tokens = out.get("answer_s"), out.get("answer_tokens")
    out["answer_tps"] = (
        round(answer_tokens / answer_s, 3)
        if isinstance(answer_s, int | float)
        and answer_s > 0
        and isinstance(answer_tokens, int | float)
        else None
    )
    for name in _ADDITIVE:
        value = out.get(name)
        if value is not None:
            out[name] = round(value, 6) if name.endswith("_s") else int(value)
    for name in ("ttft_s",):
        value = out.get(name)
        if value is not None:
            out[name] = round(value, 6)
    return out


def _explicit_timings(data: dict[str, Any]) -> dict[str, Any]:
    explicit = data.get("portal_timings")
    values = _blank()
    if not isinstance(explicit, dict):
        return values
    for name in _FIELDS:
        value = explicit.get(name)
        if name in (
            "reasoning_tokens",
            "reasoning_deltas",
            "answer_deltas",
            "reasoning_chars",
            "answer_chars",
            "answer_tokens",
        ):
            values[name] = _int(value) if value is not None else None
        elif name not in ("timing_source", "answer_tps", "split_source"):
            values[name] = _number(value) if value is not None else None
    values["timing_source"] = explicit.get("timing_source")
    values["split_source"] = explicit.get("split_source")
    return values


def _engine_timings(data: dict[str, Any], usage: dict[str, Any]) -> dict[str, Any]:
    prompt_duration = _number(usage.get("prompt_eval_duration"))
    if prompt_duration is None:
        prompt_ns = _number(
            data.get("prompt_eval_duration") or usage.get("prompt_eval_duration_ns")
        )
        prompt_duration = prompt_ns / 1_000_000_000 if prompt_ns is not None else None

    generation_duration = _number(
        usage.get("generation_duration") or data.get("generation_duration")
    )
    eval_ns = _number(data.get("eval_duration") or usage.get("eval_duration"))
    if generation_duration is None and eval_ns is not None:
        generation_duration = eval_ns / 1_000_000_000

    total_duration = _number(usage.get("total_time") or data.get("total_time"))
    if total_duration is None and prompt_duration is not None and generation_duration is not None:
        total_duration = prompt_duration + generation_duration
    ttft = _number(usage.get("time_to_first_token") or data.get("time_to_first_token"))
    completion_tokens = _int(
        next(
            (
                value
                for value in (
                    usage.get("completion_tokens"),
                    data.get("eval_count"),
                    usage.get("eval_count"),
                )
                if value is not None
            ),
            None,
        )
    )
    completion_details = cast(dict[str, Any], usage.get("completion_tokens_details") or {})
    return {
        "prefill_s": prompt_duration,
        "generation_s": generation_duration,
        "total_s": total_duration,
        "ttft_s": ttft,
        "completion_tokens": completion_tokens,
        "reasoning_tokens": _int(completion_details.get("reasoning_tokens")),
        "has_timing": any(
            value is not None
            for value in (prompt_duration, generation_duration, total_duration, ttft)
        ),
    }


def _content_phases(data: dict[str, Any], measured: dict[str, Any]) -> tuple[bool, bool]:
    choices = data.get("choices") or []
    message = choices[0].get("message") or {} if choices and isinstance(choices[0], dict) else {}
    native = cast(
        dict[str, Any], data.get("message") if isinstance(data.get("message"), dict) else {}
    )
    has_reasoning = any(
        message.get(name) or native.get(name)
        for name in ("reasoning", "reasoning_content", "thinking")
    ) or bool(
        _int(measured.get("reasoning_deltas"))
        or _int(measured.get("reasoning_tokens"))
        or _int(measured.get("reasoning_chars"))
    )
    has_answer = bool(
        message.get("content")
        or native.get("content")
        or _int(measured.get("answer_deltas"))
        or _int(measured.get("answer_tokens"))
        or _int(measured.get("answer_chars"))
    )
    return has_reasoning, has_answer


def _phase_evidence(data: dict[str, Any], measured: dict[str, Any]) -> dict[str, int | None]:
    explicit = cast(
        dict[str, Any],
        data.get("portal_timings") if isinstance(data.get("portal_timings"), dict) else {},
    )
    choices = data.get("choices") or []
    message = choices[0].get("message") or {} if choices and isinstance(choices[0], dict) else {}
    native = cast(
        dict[str, Any], data.get("message") if isinstance(data.get("message"), dict) else {}
    )
    reasoning_text = next(
        (
            message.get(name) or native.get(name)
            for name in ("reasoning", "reasoning_content", "thinking")
            if message.get(name) or native.get(name)
        ),
        "",
    )
    answer_text = message.get("content") or native.get("content") or ""
    measured_evidence = dict(measured)
    if measured_evidence.get("reasoning_deltas") is None:
        measured_evidence["reasoning_deltas"] = measured.get("reasoning_tokens")
    if measured_evidence.get("answer_deltas") is None:
        measured_evidence["answer_deltas"] = measured.get("answer_tokens")
    return {
        name: _int(measured_evidence.get(name))
        if measured_evidence.get(name) is not None
        else _int(explicit.get(name))
        if explicit.get(name) is not None
        else derived
        for name, derived in (
            ("reasoning_deltas", None),
            ("answer_deltas", None),
            ("reasoning_chars", len(reasoning_text) if isinstance(reasoning_text, str) else None),
            ("answer_chars", len(answer_text) if isinstance(answer_text, str) else None),
        )
    }


def _answer_token_count(
    engine: dict[str, Any],
    evidence: dict[str, int | None],
    measured: dict[str, Any],
    has_reasoning: bool,
    has_answer: bool,
) -> tuple[int | None, int | None, str | None]:
    total = engine["completion_tokens"]
    reasoning = engine["reasoning_tokens"]
    reasoning_deltas = evidence.get("reasoning_deltas")
    answer_deltas = evidence.get("answer_deltas")
    reasoning_chars = evidence.get("reasoning_chars")
    answer_chars = evidence.get("answer_chars")

    if measured.get("tool_turn"):
        split_source = "engine" if reasoning is not None else "deltas"
        return (
            reasoning if reasoning is not None else _int(measured.get("reasoning_tokens")),
            0,
            split_source,
        )
    if reasoning is not None:
        answer_tokens = (
            max(0, total - reasoning) if total is not None else _int(measured.get("answer_tokens"))
        )
        return reasoning, answer_tokens, "engine"
    if total is not None:
        delta_counts_cover_text = not (
            (reasoning_chars and not reasoning_deltas) or (answer_chars and not answer_deltas)
        )
        if (
            reasoning_deltas is not None
            and answer_deltas is not None
            and reasoning_deltas + answer_deltas > 0
            and delta_counts_cover_text
        ):
            answer_tokens = round(total * answer_deltas / (reasoning_deltas + answer_deltas))
            return total - answer_tokens, answer_tokens, "deltas"
        if (
            reasoning_chars is not None
            and answer_chars is not None
            and (reasoning_chars + answer_chars) > 0
        ):
            answer_tokens = round(total * answer_chars / (reasoning_chars + answer_chars))
            return total - answer_tokens, answer_tokens, "chars"
        if has_answer and not has_reasoning:
            return 0, total, "engine"
        if has_reasoning and not has_answer:
            return total, 0, "engine"
        return None, None, None
    measured_reasoning = _int(measured.get("reasoning_tokens"))
    measured_answer = _int(measured.get("answer_tokens"))
    if measured_reasoning is not None or measured_answer is not None:
        return measured_reasoning, measured_answer, "deltas"
    return None, None, None


def _answer_duration(
    values: dict[str, Any],
    engine: dict[str, Any],
    measured: dict[str, Any],
    has_reasoning: bool,
    has_answer: bool,
) -> float | None:
    generation_s = _number(engine.get("generation_s"))
    if (
        generation_s is not None
        and has_answer
        and (not has_reasoning or values.get("reasoning_s") is not None)
    ):
        return max(0.0, generation_s - (_number(values.get("reasoning_s")) or 0.0))
    return _number(measured.get("answer_s"))


def _should_recompute_split(
    values: dict[str, Any],
    engine: dict[str, Any],
    measured: dict[str, Any],
    has_reasoning: bool,
    has_answer: bool,
) -> bool:
    if engine["completion_tokens"] is None:
        return False
    if values.get("split_source") is None:
        return True
    return (
        values.get("split_source") == "engine"
        and engine["reasoning_tokens"] is None
        and ((has_reasoning and has_answer) or bool(measured.get("tool_turn")))
    )


def _split_source_for(engine: dict[str, Any], evidence: dict[str, int | None]) -> str | None:
    if engine["completion_tokens"] is not None or engine["reasoning_tokens"] is not None:
        return "engine"
    if any(evidence.get(name) is not None for name in ("reasoning_deltas", "answer_deltas")):
        return "deltas"
    if any(evidence.get(name) is not None for name in ("reasoning_chars", "answer_chars")):
        return "chars"
    return None


def _resolve_token_split(
    values: dict[str, Any],
    engine: dict[str, Any],
    evidence: dict[str, int | None],
    measured: dict[str, Any],
    has_reasoning: bool,
    has_answer: bool,
) -> None:
    if _should_recompute_split(values, engine, measured, has_reasoning, has_answer):
        values["reasoning_tokens"] = None
        values["answer_tokens"] = None
        values["split_source"] = None
    if values.get("reasoning_tokens") is None or values.get("answer_tokens") is None:
        reasoning_tokens, answer_tokens, split_source = _answer_token_count(
            engine, evidence, measured, has_reasoning, has_answer
        )
        if values.get("reasoning_tokens") is None:
            values["reasoning_tokens"] = reasoning_tokens
        if values.get("answer_tokens") is None:
            values["answer_tokens"] = answer_tokens
        if values.get("split_source") is None:
            values["split_source"] = split_source
    if values.get("reasoning_tokens") is None:
        values["reasoning_tokens"] = engine["reasoning_tokens"]
        if values["reasoning_tokens"] is None:
            values["reasoning_tokens"] = _int(measured.get("reasoning_tokens"))
    if values.get("reasoning_tokens") is None and not has_reasoning and has_answer:
        values["reasoning_tokens"] = 0
    if values.get("split_source") is None and (
        values.get("reasoning_tokens") is not None or values.get("answer_tokens") is not None
    ):
        values["split_source"] = _split_source_for(engine, evidence)


def _resolve_durations(
    values: dict[str, Any],
    engine: dict[str, Any],
    measured: dict[str, Any],
    has_reasoning: bool,
    has_answer: bool,
) -> None:
    for name in ("prefill_s", "ttft_s", "total_s"):
        if values.get(name) is None:
            values[name] = engine[name]
        if values.get(name) is None:
            values[name] = _number(measured.get(name))
    if values.get("reasoning_s") is None:
        values["reasoning_s"] = _number(measured.get("reasoning_s"))
    if measured.get("tool_turn"):
        # A tool-call or withheld hop has no answer phase: its zero answer tokens
        # must not be paired with its full generation time in the request rollup.
        values["answer_s"] = 0.0
    elif values.get("answer_s") is None:
        values["answer_s"] = _answer_duration(values, engine, measured, has_reasoning, has_answer)
    if measured.get("tool_s") is not None:
        values["tool_s"] = _number(measured.get("tool_s"))


#: Answer-rate observations need at least this many answer tokens (metrics, WFE report).
MIN_ANSWER_TOKENS_FOR_RATE = 32


def normalize_engine_timings(
    data: dict[str, Any], measured: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Map Ollama-native, oMLX OpenAI, and Portal timing shapes to one object."""
    measured = measured or {}
    values = _explicit_timings(data)
    usage = cast(dict[str, Any], data.get("usage") if isinstance(data.get("usage"), dict) else {})
    engine = _engine_timings(data, usage)
    evidence = _phase_evidence(data, measured)
    has_reasoning, has_answer = _content_phases(data, measured)
    for name, value in evidence.items():
        if values.get(name) is None:
            values[name] = value
    _resolve_token_split(values, engine, evidence, measured, has_reasoning, has_answer)
    _resolve_durations(values, engine, measured, has_reasoning, has_answer)
    if values.get("timing_source") not in ("engine", "measured"):
        values["timing_source"] = "engine" if engine["has_timing"] else "measured"
    return _finish(values)


def usage_metric_kwargs(
    data: dict[str, Any], measured: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build per-model-call timing kwargs for ``power._record_usage``.

    Engine generation duration wins for decode time. Otherwise a streamed
    measurement supplies decode time as request-to-last-token minus TTFT; the
    non-streaming caller deliberately does not pass wall time as decode time.
    Tool dispatch is never included because this input describes one model call.
    """
    measured = measured or {}
    usage = cast(dict[str, Any], data.get("usage") if isinstance(data.get("usage"), dict) else {})
    engine = _engine_timings(data, usage)
    timings = normalize_engine_timings(data, measured)
    decode_seconds = engine["generation_s"]
    if (
        decode_seconds is None
        and "ttft_s" in measured
        and ("answer_s" in measured or "reasoning_s" in measured)
    ):
        total_s = _number(measured.get("total_s"))
        ttft_s = _number(measured.get("ttft_s"))
        if total_s is not None and ttft_s is not None:
            decode_seconds = max(0.0, total_s - ttft_s)
    return {
        "decode_seconds": decode_seconds,
        "ttft_seconds": timings.get("ttft_s"),
        "reasoning_tokens": timings.get("reasoning_tokens"),
        "answer_seconds": timings.get("answer_s"),
        "answer_tokens": timings.get("answer_tokens"),
    }


def start_timings() -> None:
    """Start a fresh timing rollup for the current pipeline request."""
    _CURRENT.set(_empty())


def current_portal_timings() -> dict[str, Any]:
    """Return a stable copy of the request timing rollup."""
    current = _CURRENT.get()
    return _finish(dict(current)) if current is not None else _finish(_empty())


def add_model_turn(data: dict[str, Any], measured: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalize and add one engine call to the current request rollup."""
    turn = normalize_engine_timings(data, measured)
    current = _CURRENT.get()
    if current is None:
        current = _empty()
        _CURRENT.set(current)
    for name in _ADDITIVE:
        value = turn.get(name)
        if value is not None:
            current[name] = (current.get(name) or 0) + value
    split_source = turn.get("split_source")
    if split_source in ("engine", "deltas", "chars"):
        rank = {"engine": 0, "deltas": 1, "chars": 2}
        previous = current.get("split_source")
        current["split_source"] = (
            split_source
            if previous not in rank
            else max((previous, split_source), key=lambda item: rank[item])
        )
    if current.get("ttft_s") is None and turn.get("ttft_s") is not None:
        current["ttft_s"] = turn["ttft_s"]
    if turn.get("timing_source") == "measured" or (
        current.get("timing_source") == "engine" and turn.get("timing_source") == "engine"
    ):
        current["timing_source"] = turn["timing_source"]
    elif turn.get("timing_source") == "engine" and current.get("timing_source") is None:
        current["timing_source"] = "engine"
    return current_portal_timings()


def add_tool_time(seconds: float) -> dict[str, Any]:
    """Add elapsed tool dispatch time; it remains separate from model total_s."""
    current = _CURRENT.get()
    if current is None:
        current = _empty()
        _CURRENT.set(current)
    current["tool_s"] = (current.get("tool_s") or 0) + max(0.0, seconds)
    return current_portal_timings()


def _reasoning_char_length(reasoning_text: Any, content: Any, inline: bool) -> int:
    if isinstance(reasoning_text, str):
        return len(reasoning_text)
    if not inline or not isinstance(content, str):
        return 0
    thoughts = re.findall(r"<think>(.*?)</think>", content, flags=re.I | re.S)
    open_thought = re.search(r"<think>(.*)$", content, flags=re.I | re.S)
    return sum(map(len, thoughts)) + (len(open_thought.group(1)) if open_thought else 0)


class StreamMeasurement:
    """Observe response events while preserving their original SSE payloads."""

    def __init__(self) -> None:
        self.started = time.monotonic()
        self.first_any: float | None = None
        self.first_reasoning: float | None = None
        self.first_answer: float | None = None
        self.last_reasoning: float | None = None
        self.last_answer: float | None = None
        self.last_any: float | None = None
        self.reasoning_tokens = 0
        self.answer_tokens = 0
        self.reasoning_chars = 0
        self.answer_chars = 0
        self.saw_tool_calls = False
        self.finish_reason: str | None = None
        self.engine_data: dict[str, Any] = {}

    def observe(
        self,
        frame: dict[str, Any],
        *,
        visible_content: str | None = None,
        content_override: bool = False,
        inline_reasoning: bool = False,
    ) -> None:
        if isinstance(frame.get("portal_timings"), dict):
            self.engine_data["portal_timings"] = frame["portal_timings"]
        if isinstance(frame.get("usage"), dict):
            self.engine_data["usage"] = frame["usage"]
        elif any(k in frame for k in ("eval_count", "eval_duration", "prompt_eval_duration")):
            self.engine_data.update(frame)
        choices = frame.get("choices") or []
        if choices:
            choice = choices[0] if isinstance(choices[0], dict) else {}
            delta = choice.get("delta") or {}
        else:
            message = frame.get("message") or {}
            if not message:
                return
            choice = {"finish_reason": "tool_calls" if message.get("tool_calls") else None}
            delta = {
                "content": message.get("content"),
                "reasoning": message.get("thinking"),
                "tool_calls": message.get("tool_calls"),
            }
        if choice.get("finish_reason"):
            self.finish_reason = str(choice["finish_reason"])
        now = time.monotonic()
        reasoning = next(
            (delta.get(k) for k in ("reasoning", "reasoning_content", "thinking") if delta.get(k)),
            "inline" if inline_reasoning else None,
        )
        reasoning_text = next(
            (delta.get(k) for k in ("reasoning", "reasoning_content", "thinking") if delta.get(k)),
            None,
        )
        answer = visible_content if content_override else delta.get("content")
        tool_calls = delta.get("tool_calls")
        self.saw_tool_calls = self.saw_tool_calls or bool(tool_calls)
        if not (reasoning or answer or tool_calls):
            return
        self.first_any = self.first_any or now
        self.last_any = now
        if reasoning:
            self.first_reasoning = self.first_reasoning or now
            self.last_reasoning = now
            self.reasoning_chars += _reasoning_char_length(
                reasoning_text, delta.get("content"), inline_reasoning
            )
            self.reasoning_tokens += 1
        if answer:
            self.first_answer = self.first_answer or now
            self.last_answer = now
            if isinstance(answer, str):
                self.answer_chars += len(answer)
            self.answer_tokens += 1

    def result(self) -> dict[str, Any]:
        end = self.last_any or time.monotonic()
        ttft = self.first_any - self.started if self.first_any is not None else None
        total = end - self.started if self.first_any is not None else None
        reasoning_end = self.first_answer or self.last_reasoning
        reasoning_s = (
            max(0.0, reasoning_end - self.first_reasoning)
            if self.first_reasoning is not None and reasoning_end is not None
            else None
        )
        answer_s = (
            max(0.0, self.last_answer - self.first_answer)
            if self.first_answer is not None
            and self.last_answer is not None
            and self.finish_reason != "tool_calls"
            else None
        )
        answer_tokens = (
            0 if self.saw_tool_calls or self.finish_reason == "tool_calls" else self.answer_tokens
        )
        if answer_s == 0 and total is not None and answer_tokens:
            answer_s = max(0.0, total - (ttft or 0.0) - (reasoning_s or 0.0))
        return {
            "prefill_s": ttft,
            "ttft_s": ttft,
            "reasoning_tokens": self.reasoning_tokens,
            # These counts are nonempty stream frames, not tokenizer tokens.
            "reasoning_deltas": self.reasoning_tokens,
            "answer_deltas": self.answer_tokens,
            "reasoning_chars": self.reasoning_chars,
            "answer_chars": self.answer_chars,
            "reasoning_s": reasoning_s,
            "answer_tokens": answer_tokens,
            "answer_s": answer_s,
            "total_s": total,
            "tool_turn": self.saw_tool_calls or self.finish_reason == "tool_calls",
        }
