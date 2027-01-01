"""Streaming transport — pure bytes-in / SSE-bytes-out, no routing policy.

This module owns the streaming machinery extracted from ``router_pipe.py``:

* :func:`_json_completion_to_sse` — convert a non-streaming completion JSON to
  SSE frames for the fallback path.
* :func:`_stream_with_tool_loop` — semaphore-owning wrapper for multi-hop
  tool dispatch; delegates to :func:`_stream_with_tool_loop_impl`.
* :func:`_stream_with_tool_loop_impl` — the ~300-line tool-loop core (no
  semaphore ownership, no policy).
* :func:`_stream_with_preamble` — semaphore-owning wrapper for the no-tools
  path; emits the role preamble before opening the backend connection.
* :func:`_stream_from_backend_guarded` — lowest-level: HTTP stream → SSE
  bytes, with channel separation and error envelope.

**Transport-only contract**: a prepared request goes in; OWUI-shaped SSE
bytes come out. No routing decisions, no persona resolution, no tool policy.
Imports from ``router.workspaces``, ``router.tools``, ``router.metrics``,
``router.state``, ``router.power``, and ``router.concurrency`` (for
:class:`~portal.platform.inference.router.concurrency.RequestSlot` type). None of
those modules import ``streaming`` — the dependency graph is acyclic.

The shared ``httpx.AsyncClient`` is injected by ``lifespan`` as
``_http_client``; ``_SHOW_ROUTING_STATUS`` is parsed from env at import time.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import logging
import os
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx
from fastapi import HTTPException

from portal.platform.inference.config import PersonaSpec
from portal.platform.inference.load_guard import note_failure, protect_failover
from portal.platform.inference.model_addressing import workspace_context_limit
from portal.platform.inference.router import no_answer
from portal.platform.inference.router.attack_ids import AttackIdFilter, rewrite_attack_ids
from portal.platform.inference.router.backend_introspect import (
    _backend_type_for_url,
    make_room_for_omlx,
)
from portal.platform.inference.router.cad_conversion import _recover_cad_conversion
from portal.platform.inference.router.compliance_quotes import (
    ComplianceQuotes,
    is_compliance_workspace,
)
from portal.platform.inference.router.context_budget import (
    REFUSAL_PREFIX,
    ContextOverflowError,
    note_capacity_refusal,
)
from portal.platform.inference.router.context_budget import fit_prompt_for_request as fit_context
from portal.platform.inference.router.correlation import (
    get_correlation_id as _corr_id,
)
from portal.platform.inference.router.correlation import (
    workspace_request_kwargs,
)
from portal.platform.inference.router.download_links import (
    DownloadLineFilter,
    PublishedLinkGuard,
    missing_published_suffix,
    offers_file_creation,
    prior_office_filenames,
    published_url_map,
    successful_file_creation,
)
from portal.platform.inference.router.eval_gate import (
    apply_bite_tool_scope,
    apply_eval_scope,
    note_tools_exposed,
    offered_tool_names,
    resolve_bite_tool_pool,
)
from portal.platform.inference.router.metrics import (
    _answer_without_tool_retried,
    _hint_fallback_total,
    _record_response_time,
    _stream_heartbeats_total,
    _tool_calls_recovered,
    _tool_loop_hops,
    _toolless_synthesis_retried,
)
from portal.platform.inference.router.non_streaming import (
    _REQUEST_ERROR_STATUSES,
    BackendRequestError,
    _is_capacity_error,
    _try_non_streaming,
    backend_error_detail,
    engine_wire_body,
    format_omlx_prefill_error,
    is_omlx_capacity_refusal,
    is_omlx_prefill_refusal,
    resolve_hop_target,
)
from portal.platform.inference.router.parallel_seat import release_omlx_fallback
from portal.platform.inference.router.refusal import (
    candidate_model,
    classify_refusal,
    fallback_blocked_by_primary,
    free_idle_residents,
    log_decision,
    wait_engine_idle,
)
from portal.platform.inference.router.state import _record_error, _record_persona
from portal.platform.inference.router.text_repeat import LineRepetitionGuard
from portal.platform.inference.router.text_tool_calls import (
    TextToolCallHoldback,
    drop_unparsed_markup,
    salvage_text_tool_calls,
)
from portal.platform.inference.router.thinking import (
    NO_ANSWER_MESSAGE,
    TOKEN_LIMIT_NOTICE,
    ThinkTagFilter,
    _reasoning_text,
    _thinking_enabled,
    split_think,
)
from portal.platform.inference.router.tool_repeat import (
    UNGROUNDED_NOTICE,
    ToolRepeatGuard,
    apply_tool_byte_budget,
    hold_ungrounded_answer,
    next_hop_tool_offer,
    next_tool_action,
    no_tool_call_retry,
    owed_document_retry,
    pin_owed_document,
    prepare_cited_synthesis,
    prepare_toolless_finalizer,
    tool_result_byte_budget,
    tool_results_refused,
    tool_results_terminal_failure,
)
from portal.platform.inference.router.tools import (
    _dispatch_tool_call,
    _select_explicit_required_tools,
    attach_workspace_tools,
    cad_pending_delivery,
    dispatch_guarded_tool_calls,
    format_tool_result_carry,
    partition_tool_calls,
    pending_document_creates,
)
from portal.platform.inference.router.trace import (
    StreamMeasurement,
    add_model_turn,
    finalize_trace,
    note_hint_mismatch,
    usage_metric_kwargs,
)
from portal.platform.inference.router.trace import (
    capture as trace_capture,
)
from portal.platform.inference.router.trace import (
    note as trace_note,
)
from portal.platform.inference.router.trace import (
    span as trace_span,
)
from portal.platform.inference.router.truncation import check as check_truncation
from portal.platform.inference.router.truncation import take_notice as take_truncation_notice
from portal.platform.inference.router.validation import (
    _inject_ollama_options,
    _inject_omlx_options,
    _model_supports_tools,
)
from portal.platform.inference.router.workspaces import (
    _PERSONA_MAP,
    MAX_TOOL_HOPS,
    WORKSPACES,
    _configured_tool_calls,
    _resolve_persona_tool_choice,
    _resolve_persona_tools,
    _tool_hop_limit,
)
from portal.platform.mcp_host.logging_config import log_user_content

if TYPE_CHECKING:
    from portal.platform.inference.router.concurrency import RequestSlot

logger = logging.getLogger(__name__)

# ── Module-level singletons (injected by lifespan) ───────────────────────────

_http_client: httpx.AsyncClient | None = None

# ── Routing visibility ────────────────────────────────────────────────────────
# When true, the first line of every streaming response shows which workspace
# and model was selected. Set SHOW_ROUTING_STATUS=true in .env to enable.
_SHOW_ROUTING_STATUS: bool = os.environ.get("SHOW_ROUTING_STATUS", "false").lower() in (
    "1",
    "true",
    "yes",
)


# ── SSE helpers ───────────────────────────────────────────────────────────────


def _as_bytes(body: bytes | memoryview[int]) -> bytes:
    """Normalise a response body that may be bytes or memoryview for json.loads."""
    return body.tobytes() if isinstance(body, memoryview) else body


def _exec_audit_event(calls: list[dict[str, Any]]) -> bytes:
    """The trailing ``exec_audit`` SSE event: every tool call the pipeline dispatched."""
    event = {
        "type": "exec_audit",
        "tool_calls": [
            {
                "tool": tc.get("function", {}).get("name", ""),
                "arguments": tc.get("function", {}).get("arguments", ""),
                "output": tc.get("_output", ""),
            }
            for tc in calls
        ],
    }
    return f"data: {json.dumps(event)}\n\n".encode()


def _exec_audit_frame(enabled: bool, calls: list[dict[str, Any]]) -> bytes | None:
    return _exec_audit_event(calls) if enabled and calls else None


def _content_chunk(request_id: str, workspace_id: str, text: str) -> bytes:
    """One OpenAI chunk carrying ``text`` as assistant content."""
    payload = {
        "id": request_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": workspace_id,
        "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}],
    }
    return f"data: {json.dumps(payload)}\n\n".encode()


def _reasoning_chunk(request_id: str, workspace_id: str, text: str) -> bytes:
    """One OpenAI chunk carrying ``text`` on the reasoning channel."""
    payload = {
        "id": request_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": workspace_id,
        "choices": [{"index": 0, "delta": {"reasoning_content": text}, "finish_reason": None}],
    }
    return f"data: {json.dumps(payload)}\n\n".encode()


def _tail_reasoning_frames(
    think_filter: ThinkTagFilter,
    request_id: str,
    workspace_id: str,
    thinking_enabled: bool,
    held: list[bytes] | None = None,
) -> list[bytes]:
    """Reasoning still withheld at the terminal boundary, as SSE frames."""
    text = think_filter.take_reasoning()
    if not (thinking_enabled and text):
        return []
    return _route(held, _reasoning_chunk(request_id, workspace_id, text))


def _backend_error_chunk(status: int, raw: bytes) -> bytes:
    """Error envelope for a non-200 backend reply: the engine's own message plus
    the status, so the fallback wrapper can tell a malformed request (surface it)
    from an unavailable backend (fall back)."""
    msg = f"Backend returned HTTP {status}: {backend_error_detail(raw)}"
    return f"data: {json.dumps({'error': msg, 'status': status})}\n\n".encode()


def _stream_error(chunk: bytes) -> int | None:
    """``None`` unless ``chunk`` is an error envelope; else its HTTP status (0 if
    unknown). Parsed, not substring-matched: a delta whose text contained the
    JSON key ``"error"`` used to be taken for a failure."""
    if b'"error"' not in chunk or not chunk.startswith(b"data:"):
        return None
    try:
        obj = json.loads(chunk[5:].strip())
    except Exception:
        return None
    if not isinstance(obj, dict) or "error" not in obj or obj.get("choices"):
        return None
    status = obj.get("status")
    return status if isinstance(status, int) else 0


def _stream_error_detail(chunk: bytes) -> str:
    """The message text from a ``_backend_error_chunk`` envelope, else ''."""
    if not chunk.startswith(b"data:"):
        return ""
    try:
        obj = json.loads(chunk[5:].strip())
    except Exception:
        return ""
    return str(obj.get("error", "")) if isinstance(obj, dict) else ""


def _format_omlx_prefill_detail(
    status: int, raw: bytes, body: dict[str, Any], is_omlx: bool
) -> bytes:
    """Add the failing hop's prompt estimate to an oMLX prefill refusal body."""
    if not is_omlx or not is_omlx_prefill_refusal(status, raw):
        return raw
    return format_omlx_prefill_error(backend_error_detail(raw), body).encode()


def _format_omlx_prefill_error_chunk(
    status: int | None, buffer: bytes | None, body: dict[str, Any], is_omlx: bool
) -> bytes | None:
    """The client-facing error once the chain is exhausted: a prefill refusal names its size."""
    if not is_omlx or not buffer or not is_omlx_prefill_refusal(status or 0, buffer):
        return buffer
    detail = _stream_error_detail(buffer).removeprefix(f"Backend returned HTTP {status}: ")
    return _backend_error_chunk(
        status or 400,
        format_omlx_prefill_error(detail, body).encode(),
    )


def _is_noncascadable_stream_error(status: int | None, buffer: bytes | None) -> bool:
    """Whether a streamed backend error should surface to the client instead of
    falling back to the next candidate — mirrors non_streaming.py's
    ``_raise_for_backend_status`` rule (see there for why a 400 needs a
    capacity exception: oMLX's prefill_memory_guard also returns 400, and that
    one should cascade to Ollama, not surface)."""
    if status not in _REQUEST_ERROR_STATUSES:
        return False
    return not (status == 400 and buffer and _is_capacity_error(_stream_error_detail(buffer)))


def _is_local_context_refusal(status: int | None, buffer: bytes | None) -> bool:
    """Whether the stream failed on this pipeline's own pre-dispatch context refusal:
    no backend saw the request, so the P-2 failover pin would punish a model that
    never failed and block loads behind it (2026-11-20 bench cascade)."""
    return (
        status == 0
        and buffer is not None
        and _stream_error_detail(buffer).startswith(REFUSAL_PREFIX)
    )


def _chunk_has_output(chunk: bytes) -> bool:
    """Whether an SSE chunk puts model output in front of the client (content,
    reasoning or a tool call — not the role preamble or routing status line)."""
    if not chunk.startswith(b"data:"):
        return False
    try:
        obj = json.loads(chunk[5:].strip())
    except Exception:
        return False
    if isinstance(obj, dict) and obj.get("portal_chain_label"):
        return False  # a chain's section separator is framing, not an answer
    for choice in (obj.get("choices") or []) if isinstance(obj, dict) else []:
        d = choice.get("delta") or {}
        content = d.get("content")
        if content and not (isinstance(content, str) and content.startswith("`⚡ ")):
            return True
        if d.get("reasoning") or d.get("reasoning_content") or d.get("thinking"):
            return True
        if d.get("tool_calls"):
            return True
    return False


def _chunk_has_finish_reason(chunk: bytes) -> bool:
    """Whether an SSE chunk closes an OpenAI choice."""
    if not chunk.startswith(b"data:"):
        return False
    try:
        obj = json.loads(chunk[5:].strip())
    except Exception:
        return False
    return isinstance(obj, dict) and any(
        choice.get("finish_reason") for choice in obj.get("choices", [])
    )


def _route(held: list[bytes] | None, frame: bytes) -> list[bytes]:
    """The frames to send now: the frame itself, or none while this hop's output is being held."""
    if held is None:
        return [frame]
    held.append(frame)
    return []


def _indexed_tool_calls(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Streamed tool_call deltas must carry ``index``: an OpenAI-style client
    defaults a missing one to 0 and merges every call in the turn into one."""
    return [{**tc, "index": tc.get("index", i)} for i, tc in enumerate(tool_calls)]


def _completion_finish_chunk(reason: str) -> bytes:
    return f"data: {json.dumps({'choices': [{'delta': {}, 'finish_reason': reason}]})}\n\n".encode()


def stream_usage_requested(body: dict[str, Any]) -> bool:
    """Whether the client asked (``stream_options.include_usage``) for a closing usage chunk."""
    options = body.get("stream_options")
    return isinstance(options, dict) and bool(options.get("include_usage"))


def terminal_usage_chunk(usage: dict[str, Any] | None) -> bytes:
    """The closing usage-only SSE frame; missing usage is reported as zeros."""
    payload = (
        usage
        if isinstance(usage, dict) and usage
        else {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    )
    return f"data: {json.dumps({'choices': [], 'usage': payload})}\n\n".encode()


def _requested_usage_chunk(body: dict[str, Any], frame: dict[str, Any]) -> bytes | None:
    """Return a usage-only SSE chunk when the request asked to include engine usage."""
    usage = frame.get("usage")
    if not stream_usage_requested(body):
        return None
    if not isinstance(usage, dict):
        return None
    return f"data: {json.dumps({'choices': [], 'usage': usage})}\n\n".encode()


#: Opens the content notice that carries a Pipeline-originated error to the client.
_PIPELINE_ERROR_NOTICE = "\n\n[Pipeline stream error — the reply ended early: "

#: Opens the content notice that carries an in-band backend error (ollama#18563) to the client.
_IN_BAND_ERROR_NOTICE = "\n\n[Backend stream error — the reply ended early: "

_STREAM_HEARTBEAT_S = 10.0
#: Progress cadence on a silent wait: 6 x 10s heartbeats = 1 minute.
_PROGRESS_EVERY_BEATS = 6


def _error_text(value: Any) -> str:
    """An engine's error value as text: a string, or an OpenAI ``{"message": ...}``."""
    if isinstance(value, dict):
        value = value.get("message") or value
    return str(value or "").strip()


def _in_band_backend_error(line: str) -> str | None:
    """The message of an ``{"error": ...}`` object a backend wrote inside its own 200
    stream — Ollama native NDJSON, or an OpenAI ``data:`` frame — else ``None``."""
    if '"error"' not in line:
        return None
    payload = line[5:].strip() if line.startswith("data:") else line.strip()
    if not payload.startswith("{"):
        return None
    try:
        obj = json.loads(payload)
    except Exception:
        return None
    if not isinstance(obj, dict) or "error" not in obj or obj.get("choices"):
        return None
    return _error_text(obj["error"])


_IN_BAND_TOOL_CALL_CODES = frozenset({"incomplete_tool_call", "invalid_tool_call"})


def _in_band_tool_call_error(line: str) -> str | None:
    """Return the error code when an in-band SSE error is an oMLX 0.8.0 tool-call failure."""
    if '"error"' not in line:
        return None
    payload = line[5:].strip() if line.startswith("data:") else line.strip()
    if not payload.startswith("{"):
        return None
    try:
        obj = json.loads(payload)
    except Exception:
        return None
    err = obj.get("error") if isinstance(obj, dict) and not obj.get("choices") else None
    if isinstance(err, dict):
        code = str(err.get("code") or "").strip()
        if code in _IN_BAND_TOOL_CALL_CODES:
            return code
    return None


#: True while a fallback driver (``_stream_with_fallback`` or a chain's hop loop) runs
#: this stream: a Pipeline error is then an envelope it can cascade on, not the
#: client's final framing.
_CASCADE_ERRORS: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "portal_cascade_stream_errors", default=False
)
_STREAM_ACTIVITY: contextvars.ContextVar[Callable[[], None] | None] = contextvars.ContextVar(
    "portal_stream_activity", default=None
)


class _EngineRequestRef:
    """Mutable engine request markers shared with the turn deadline's pump task."""

    __slots__ = ("engines",)

    def __init__(self) -> None:
        self.engines: dict[object, tuple[str, str]] = {}


_STREAM_ENGINE: contextvars.ContextVar[_EngineRequestRef | None] = contextvars.ContextVar(
    "portal_stream_engine", default=None
)


def note_stream_engine(url: str, model: str) -> None:
    """Record the engine request this turn is awaiting, for deadline liveness."""
    ref = _STREAM_ENGINE.get()
    if ref is not None:
        ref.engines[asyncio.current_task() or ref] = (url, model)


def clear_stream_engine() -> None:
    """Clear this task's engine request from the turn's shared liveness marker."""
    ref = _STREAM_ENGINE.get()
    if ref is not None:
        ref.engines.pop(asyncio.current_task() or ref, None)


def mark_stream_activity() -> None:
    """Record live engine or tool progress so the turn idle deadline resets."""
    cb = _STREAM_ACTIVITY.get()
    if cb is not None:
        cb()


def _error_terminal_frames(
    request_id: str, workspace_id: str, message: str, *, notice: str = _PIPELINE_ERROR_NOTICE
) -> list[bytes]:
    """The terminal framing a Pipeline error leaves the client with: the error as
    content, one finish chunk, one ``[DONE]`` — never a bare ``data: {"error": ...}``
    frame, which OpenAI-compatible clients reject as an invalid stream event."""
    return [
        _content_chunk(request_id, workspace_id, f"{notice}{message}]"),
        _completion_finish_chunk("stop"),
        b"data: [DONE]\n\n",
    ]


def _stream_error_frames(request_id: str, workspace_id: str, message: str) -> list[bytes]:
    """Under a fallback driver an error is the envelope it cascades on; standalone
    it is the client's well-formed ending."""
    if _CASCADE_ERRORS.get():
        return [f"data: {json.dumps({'error': message})}\n\n".encode()]
    return _error_terminal_frames(request_id, workspace_id, message)


#: Opens the content notice that ends a degenerate line-repetition loop.
_REPETITION_STOP_NOTICE = "\n\n[Pipeline stopped this reply — repetition loop: "


def _repetition_stop_frames(
    request_id: str, workspace_id: str, guard: LineRepetitionGuard, hop: int | None = None
) -> list[bytes]:
    """Log, metric, trace receipt and the client-visible ending for a repetition trip.

    Never an error envelope (``_CASCADE_ERRORS`` is not consulted): a repetition
    trip is content-borne, so a fallback driver must pass the ending through
    instead of cascading a retry of the same prompt.
    """
    logger.warning(
        "Repetition guard ended the stream: workspace=%s hop=%s line repeated %dx (len=%d)",
        workspace_id,
        hop,
        guard.tripped_count,
        len(guard.tripped_line or ""),
    )
    log_user_content(
        logger,
        "Repetition guard sample",
        workspace=workspace_id,
        hop=hop,
        sample=(guard.tripped_line or "")[:120],
    )
    _record_error(workspace_id, "repetition_stop")
    trace_note(
        repetition_stop={
            "line_repeats": guard.tripped_count,
            "sample": (guard.tripped_line or "")[:120],
            "hop": hop,
        }
    )
    return _error_terminal_frames(
        request_id, workspace_id, guard.stop_message(), notice=_REPETITION_STOP_NOTICE
    )


async def _backend_error_ending(
    status: int,
    raw: bytes,
    request_id: str,
    workspace_id: str,
    body: dict[str, Any] | None = None,
    persona: str = "",
) -> list[bytes]:
    """A non-200 backend reply as the client sees it, by audience.

    A fallback driver gets the envelope it cascades on, a malformed request its
    technical ending (a retry cannot fix it), any other failure the chat
    audience's notice or the program's technical ending.
    """
    envelope = _backend_error_chunk(status, raw)
    if _CASCADE_ERRORS.get():
        return [envelope]
    detail = _stream_error_detail(envelope)
    if _is_noncascadable_stream_error(status, envelope):
        return _error_terminal_frames(request_id, workspace_id, detail)
    if no_answer.chat_ui():
        if body is not None:
            frames = await _capacity_fallback_frames(workspace_id, body, [detail], persona)
            if frames is not None:
                return frames
        text = await no_answer.chat_reply(
            workspace_id,
            no_answer.workspace_model(workspace_id),
            [detail],
            path="streaming",
        )
        return _closed(_no_answer_frames(request_id, workspace_id, text), body)
    no_answer.record_api(workspace_id, [detail], path="streaming")
    return _error_terminal_frames(request_id, workspace_id, detail)


def _no_answer_frames(request_id: str, workspace_id: str, text: str) -> list[bytes]:
    """The chat audience's ending: the notice as answer content, one finish, one ``[DONE]``."""
    return [
        _content_chunk(request_id, workspace_id, text),
        _completion_finish_chunk("stop"),
        b"data: [DONE]\n\n",
    ]


def _frame_usage(frame: bytes) -> dict[str, Any] | None:
    """The usage object a forwarded SSE frame carries, else ``None``."""
    if not frame.startswith(b"data:"):
        return None
    try:
        payload = json.loads(frame[5:].strip() or b"null")
    except ValueError:
        return None
    usage = payload.get("usage") if isinstance(payload, dict) else None
    return usage if isinstance(usage, dict) and usage else None


def _closing_usage(body: dict[str, Any] | None, *, engine_reported: bool) -> list[bytes]:
    """The frame a served turn closes with: an engine that reported nothing is
    reported as the Pipeline's own zero account, never as a silently missing usage."""
    if engine_reported or body is None or not stream_usage_requested(body):
        return []
    return [
        terminal_usage_chunk(
            {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "source": "pipeline"}
        )
    ]


def _closed(frames: list[bytes], body: dict[str, Any] | None) -> list[bytes]:
    """``frames`` with the closing usage frame before a trailing ``[DONE]``."""
    reported = any(_frame_usage(frame) is not None for frame in frames)
    closing = _closing_usage(body, engine_reported=reported)
    if not closing:
        return frames
    tail = [frames[-1]] if frames and frames[-1].strip() == b"data: [DONE]" else []
    return frames[: len(frames) - len(tail)] + closing + tail


async def _with_closing_usage(
    stream: AsyncIterator[bytes], body: dict[str, Any]
) -> AsyncIterator[bytes]:
    """Forward a turn's frames and close it with the usage frame the client asked for.

    An engine-sent usage frame passes through untouched; a turn the engine left without
    one still ends with one, so a client can tell "no tokens" from "no report".
    """
    seen = False
    pending_done = False
    async with _closing_frames(stream) as frames:
        async for frame in frames:
            if pending_done:
                yield b"data: [DONE]\n\n"
                pending_done = False
            if frame.strip() == b"data: [DONE]":
                pending_done = True
                continue
            seen = seen or _frame_usage(frame) is not None
            yield frame
    for closing in _closing_usage(body, engine_reported=seen):
        yield closing
    if pending_done:
        yield b"data: [DONE]\n\n"


async def _capacity_fallback_frames(
    workspace_id: str, body: dict[str, Any], reasons: list[str], persona: str = ""
) -> list[bytes] | None:
    """A lighter declared seat's answer as SSE, or None when none fits or serves."""
    from portal.platform.inference.router.capacity_fallback import try_capacity_fallback

    fallback = await try_capacity_fallback(
        workspace_id,
        body,
        reasons,
        persona=persona,
        max_hops=_tool_hop_limit(workspace_id, MAX_TOOL_HOPS),
        dispatch=_try_non_streaming,
    )
    if fallback is None:
        return None
    data = json.loads(_as_bytes(fallback.body))
    return list(
        _json_completion_to_sse(
            data,
            workspace_id,
            thinking_enabled=_thinking_enabled(body),
            include_usage=stream_usage_requested(body),
        )
    )


async def _exhausted_frames(
    workspace_id: str, body: dict[str, Any], message: str, persona: str = ""
) -> list[bytes]:
    """How a stream with no candidate left ends, by audience."""
    request_id = f"chatcmpl-{workspace_id}"
    if not no_answer.chat_ui():
        no_answer.record_api(workspace_id, [message], path="streaming")
        return _closed(_error_terminal_frames(request_id, workspace_id, message), body)
    frames = await _capacity_fallback_frames(workspace_id, body, [message], persona)
    if frames is not None:
        return _closed(frames, body)
    text = await no_answer.chat_reply(
        workspace_id,
        no_answer.workspace_model(workspace_id, body),
        [message],
        path="streaming",
    )
    return _closed(_no_answer_frames(request_id, workspace_id, text), body)


def _in_band_error_frames(
    request_id: str, workspace_id: str, model: str, message: str
) -> list[bytes]:
    """Log, count, close: the error as content, one finish chunk, one ``[DONE]``."""
    logger.error(
        "Backend wrote an error inside a started stream (workspace=%s model=%s "
        "correlation_id=%s): %s",
        workspace_id,
        model,
        _corr_id() or "-",
        message,
    )
    _record_error(workspace_id, "backend_in_band_error")
    if _CASCADE_ERRORS.get():
        return _stream_error_frames(request_id, workspace_id, message)
    return _error_terminal_frames(request_id, workspace_id, message, notice=_IN_BAND_ERROR_NOTICE)


def _context_overflow_frames(workspace_id: str, exc: ContextOverflowError) -> list[bytes]:
    """A prompt that cannot fit this seat ends in band (or cascades), never truncated."""
    _record_error(workspace_id, "context_overflow")
    return _stream_error_frames(f"chatcmpl-{workspace_id}", workspace_id, str(exc))


def _json_completion_to_sse(
    data: dict[str, Any],
    workspace_id: str,
    *,
    thinking_enabled: bool = True,
    include_usage: bool = False,
) -> Iterator[bytes]:
    """Convert a completion to SSE without treating reasoning as answer text."""
    choice = data.get("choices", [{}])[0]
    message = choice.get("message", {})
    role = message.get("role", "assistant")
    if role:
        yield f"data: {json.dumps({'choices': [{'delta': {'role': role}}]})}\n\n".encode()
    content = message.get("content") or ""
    content_filter = ThinkTagFilter()
    visible = content_filter.feed(content, final=True) if isinstance(content, str) else ""
    if isinstance(visible, str):
        visible = rewrite_attack_ids(visible)
    inline_reasoning = content_filter.take_reasoning()
    delta: dict[str, Any] = {}
    if visible:
        delta["content"] = visible
    if thinking_enabled:
        for name in ("reasoning", "reasoning_content", "thinking"):
            if message.get(name):
                delta[name] = message[name]
        if inline_reasoning and not delta.get("reasoning_content"):
            delta["reasoning_content"] = inline_reasoning
    if delta:
        yield f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\n".encode()
    tool_calls = message.get("tool_calls")
    if tool_calls:
        yield f"data: {json.dumps({'choices': [{'delta': {'tool_calls': _indexed_tool_calls(tool_calls)}}]})}\n\n".encode()
    finish_reason = choice.get("finish_reason", "stop")
    if finish_reason == "length" and TOKEN_LIMIT_NOTICE not in visible:
        notice = f"\n\n{TOKEN_LIMIT_NOTICE}" if visible.strip() else TOKEN_LIMIT_NOTICE
        yield _content_chunk(str(data.get("id", "chatcmpl")), workspace_id, notice)
    elif not visible.strip() and not tool_calls:
        yield _content_chunk(str(data.get("id", "chatcmpl")), workspace_id, NO_ANSWER_MESSAGE)
        finish_reason = (
            "length"
            if content_filter.removed
            or any(message.get(name) for name in ("reasoning", "reasoning_content", "thinking"))
            or finish_reason == "length"
            else "stop"
        )
    yield _completion_finish_chunk(str(finish_reason or "stop"))
    if include_usage:
        usage = data.get("usage")
        yield terminal_usage_chunk(usage if isinstance(usage, dict) else None)
    yield b"data: [DONE]\n\n"


# ── Streaming wrappers (own the RequestSlot lifecycle) ────────────────────────


async def _stream_with_tool_loop(
    backend_url: str,
    body: dict[str, Any],
    slot: RequestSlot,
    workspace_id: str,
    model: str,
    persona: str,
    effective_tools: set[str],
    start_time: float | None = None,
    *,
    client_tools_only: bool = False,
) -> AsyncIterator[bytes]:
    """Streaming wrapper with the multi-hop tool loop; owns the RequestSlot lifecycle.

    The **semaphore-ownership boundary** for the tool-loop path.
    Delegates the actual streaming work (and the loop) to
    ``_stream_with_tool_loop_impl``, which doesn't know about
    semaphores. This wrapper's only responsibility is the
    ``try/finally`` that calls ``slot.release()`` once the entire
    stream — across all tool hops — is done.

    The release happens **after** the inner generator is exhausted,
    not after the first hop. A multi-hop request holds all three
    semaphores for the entire conversation, not just the first
    backend POST. This is deliberate: the rate-limiting intent is
    "one in-flight conversation per slot," not "one HTTP request
    per slot."

    Args mirror ``_stream_with_tool_loop_impl`` plus:
        slot: :class:`~portal.platform.inference.router.concurrency.RequestSlot`
            (detached from the handler). ``slot.release()`` is called
            in ``finally:`` after the stream completes.

    Yields:
        SSE bytes for OWUI consumption.
    """
    outcome = "interrupted"
    try:
        async with _closing_frames(
            _stream_with_tool_loop_impl(
                backend_url,
                body,
                workspace_id,
                model,
                persona,
                effective_tools,
                start_time,
                client_tools_only=client_tools_only,
            )
        ) as frames:
            async for chunk in frames:
                yield chunk
        outcome = "complete"
    except Exception:
        outcome = "error"
        raise
    finally:
        trace_note(outcome=outcome)
        trace_span("stream.finished", outcome=outcome)
        slot.release()
        finalize_trace()


def _accumulate_tool_calls(
    tc_deltas: list[dict[str, Any]], tool_calls_buf: list[dict[str, Any]]
) -> None:
    """Accumulate streamed tool_call deltas into tool_calls_buf in place."""
    for tc_delta in tc_deltas:
        idx = tc_delta.get("index", 0)
        while len(tool_calls_buf) <= idx:
            tool_calls_buf.append(
                {
                    "id": "",
                    "type": "function",
                    "function": {"name": "", "arguments": ""},
                }
            )
        buf = tool_calls_buf[idx]
        if "id" in tc_delta:
            buf["id"] = tc_delta["id"]
        if "function" in tc_delta:
            fn = tc_delta["function"]
            if "name" in fn:
                buf["function"]["name"] += fn["name"]
            if "arguments" in fn:
                buf["function"]["arguments"] += fn["arguments"]


def _apply_reasoning_rewrite(
    line: str,
    delta: dict[str, Any],
    choice: dict[str, Any],
    obj: dict[str, Any],
    thinking_enabled: bool,
    think_filter: ThinkTagFilter,
    attack_filter: AttackIdFilter | None = None,
) -> tuple[bytes | None, bool, bool, str | None, str]:
    """Separate reasoning channels and incrementally filter inline wrappers.

    Returns:
        (
            rewritten_chunk_or_None,
            content_emitted,
            skip_default_yield,
            visible_content,
            inline_reasoning,
        )

        - rewritten_chunk_or_None: SSE bytes to yield instead of the original line,
          or None if no rewrite is needed.
        - content_emitted: True if content should count as emitted to the client.
        - skip_default_yield: True if the caller should ``continue`` instead of yielding
          the original line.
        - inline_reasoning: ``<think>`` text separated from content on this delta.
    """
    new_delta = dict(delta)
    changed = False
    if not thinking_enabled:
        for name in ("reasoning", "reasoning_content", "thinking"):
            if name in new_delta:
                new_delta.pop(name)
                changed = True

    content = delta.get("content")
    visible = think_filter.feed(content) if isinstance(content, str) else content
    if attack_filter is not None and isinstance(visible, str):
        visible = attack_filter.feed(visible)
    inline_reasoning = think_filter.take_reasoning()
    if thinking_enabled and inline_reasoning:
        # Inline ``<think>`` text is reasoning, exactly like an engine-sent
        # ``reasoning_content`` field: never answer content, never dropped.
        new_delta["reasoning_content"] = (
            new_delta["reasoning_content"] + inline_reasoning
            if isinstance(new_delta.get("reasoning_content"), str)
            else inline_reasoning
        )
        changed = True
    if isinstance(content, str) and visible != content:
        changed = True
        if visible:
            new_delta["content"] = visible
        else:
            new_delta.pop("content", None)

    emitted = bool(visible.strip()) if isinstance(visible, str) else False
    if not changed:
        return None, emitted, False, visible, inline_reasoning
    new_obj = dict(obj)
    new_obj["choices"] = [dict(choice, delta=new_delta)]
    return (
        f"data: {json.dumps(new_obj)}\n\n".encode(),
        emitted,
        True,
        visible,
        inline_reasoning,
    )


def _single_cad_tool_on_omlx(backend_url: str, body: dict[str, Any]) -> bool:
    return (
        offered_tool_names(body) == ["cad_build"] and _backend_type_for_url(backend_url) == "omlx"
    )


async def _rescue_empty_hop(
    backend_url: str,
    body: dict[str, Any],
    workspace_id: str = "unknown",
    model: str = "unknown",
) -> tuple[str, list[dict[str, Any]], str]:
    """P-1: re-issue a streamed tool-loop hop that ended with no content and no tool
    call, non-streamed. oMLX's streaming tool parser drops a malformed ``<tool_call>``
    (one extra brace) and returns empty content, while the non-streamed reply keeps the
    text, from which ``salvage_text_tool_calls`` recovers the call.
    Returns ``(answer_text, tool_calls, reasoning_text)``; all empty when the
    retry has nothing."""
    if workspace_id == "auto-coding::cad":
        offered = offered_tool_names(body)
        if recovered := _recover_cad_conversion(body, set(offered)):
            logger.info("Recovered explicit CAD conversion from the prior published download")
            return "", [recovered], ""
    rescue_body = {**body, "stream": False}
    cad_rescue = _single_cad_tool_on_omlx(backend_url, body)
    if cad_rescue and body.get("tool_choice") == "required":
        # oMLX's forced prefix stops before the first parameter tag. On an
        # empty CAD hop, let the model emit the whole envelope on recovery.
        rescue_body["tool_choice"] = "auto"
    started = time.monotonic()
    note_stream_engine(backend_url, str(body.get("model") or model))
    try:
        r = await _http_client.post(  # type: ignore[union-attr]
            backend_url,
            json=engine_wire_body(rescue_body),
            **workspace_request_kwargs(_http_client, workspace_id),
        )
        if r.status_code != 200:
            return "", [], ""
        data = r.json()
    except Exception as e:  # noqa: BLE001 — a failed rescue falls back to the no-answer path
        logger.warning("Empty-hop rescue against %s failed: %s", backend_url, e)
        return "", [], ""
    finally:
        clear_stream_engine()
    msg = ((data.get("choices") or [{}])[0] or {}).get("message") or {}
    calls = list(msg.get("tool_calls") or [])
    text, inline_reasoning = split_think(str(msg.get("content") or ""))
    text = text.strip()
    thinking_allowed = _thinking_enabled(body)
    reasoning = _reasoning_text(msg) + inline_reasoning if thinking_allowed else ""
    if not calls and text and body.get("tools"):
        _, calls = salvage_text_tool_calls(text, body.get("tools"))
        text = "" if calls else text
    if cad_rescue:
        # A recovered completion may contain repeated builds. Run at most one
        # validly framed candidate before giving its tool feedback to the model.
        calls = [call for call in calls if (call.get("function") or {}).get("name") == "cad_build"][
            :1
        ]
    measured: dict[str, Any] = {
        "total_s": max(0.0, time.monotonic() - started),
        "tool_turn": bool(calls),
    }
    if calls:
        measured.update(answer_tokens=0, answer_s=0)
    from portal.platform.inference.router.power import _record_usage

    _record_usage(
        model=data.get("model") or body.get("model") or model,
        workspace=workspace_id,
        data=data,
        **usage_metric_kwargs(data, measured),
    )
    trace_note(portal_timings=add_model_turn(data, measured))
    return text, calls, reasoning


def _record_tool_loop_turn(
    measurement: StreamMeasurement,
    workspace_id: str,
    model: str,
    *,
    tool_turn: bool,
) -> None:
    """Record one completed engine call from the streaming tool loop."""
    measured = measurement.result()
    if tool_turn:
        measured["tool_turn"] = True
        measured["answer_tokens"] = 0
        measured["answer_s"] = 0
    engine_data = measurement.engine_data
    from portal.platform.inference.router.power import _record_usage

    _record_usage(
        model=engine_data.get("model") or model,
        workspace=workspace_id,
        data=engine_data,
        **usage_metric_kwargs(engine_data, measured),
    )
    trace_note(portal_timings=add_model_turn(engine_data, measured))


def _append_exec_audit(
    exec_audit_calls: list[dict[str, Any]],
    calls: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> None:
    exec_audit_calls.extend(
        {**tc, "_output": dr.get("content", "")} for tc, dr in zip(calls, results, strict=True)
    )


async def _dispatch_hop_tool_calls(
    all_tool_calls: list[dict[str, Any]],
    effective_tools: set[str],
    workspace_id: str,
    persona: str,
    request_id: str,
    hop: int,
    max_hops: int,
    guard: ToolRepeatGuard | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Dispatch one hop. Independent calls overlap; results stay in call order."""

    def _log_repeat(tc: dict[str, Any]) -> None:
        logger.warning(
            "Tool loop hop=%d workspace=%s tool=%s repeated with the same arguments; "
            "answered from the earlier result%s",
            hop,
            workspace_id,
            tc["function"]["name"],
            " — tools withheld next hop" if guard and guard.force_synthesis else "",
        )

    dispatch_results = await dispatch_guarded_tool_calls(
        all_tool_calls,
        effective_tools,
        workspace_id,
        persona,
        request_id,
        guard,
        dispatch_fn=_dispatch_tool_call,
        on_fresh=mark_stream_activity,
        on_repeat=_log_repeat,
    )
    assistant_msg = {
        "role": "assistant",
        "content": None,
        "tool_calls": all_tool_calls,
    }
    logger.info(
        "Tool loop hop=%d/%d workspace=%s tools_called=%s",
        hop,
        max_hops,
        workspace_id,
        [tc["function"]["name"] for tc in all_tool_calls],
    )
    # Log tool-returned {"error": ...} bodies so first runs remain self-diagnosing.
    for result in dispatch_results:
        try:
            content = json.loads(result.get("content") or "{}")
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(content, dict) and content.get("error"):
            logger.warning(
                "Tool loop hop=%d workspace=%s tool=%s error=%s",
                hop,
                workspace_id,
                result.get("name"),
                content["error"],
            )
    return assistant_msg, dispatch_results


def _arm_final_answer(body: dict[str, Any], guard: ToolRepeatGuard, *, cited: bool) -> None:
    """One more hop with tools withheld. Cited asks for sources."""
    if cited:
        prepare_cited_synthesis(body, guard)
    else:
        prepare_toolless_finalizer(body, guard)


async def _return_client_owned_calls(
    all_tool_calls: list[dict[str, Any]],
    effective_tools: set[str],
    workspace_id: str,
    persona: str,
    request_id: str,
    hop: int,
    hop_limit: int,
    guard: ToolRepeatGuard,
    carry_tool_calls: list[dict[str, Any]],
    carry_results: list[dict[str, Any]],
    exec_audit: bool,
    exec_audit_calls: list[dict[str, Any]],
    download_lines: DownloadLineFilter,
    successful_creation: bool,
) -> AsyncIterator[bytes]:
    """Return the client's calls. Dispatch pipeline-owned calls in a mixed turn first."""
    owned_calls, client_calls = partition_tool_calls(all_tool_calls, effective_tools)
    if owned_calls:
        _, results = await _dispatch_hop_tool_calls(
            owned_calls,
            effective_tools,
            workspace_id,
            persona,
            request_id,
            hop,
            hop_limit,
            guard,
        )
        carry_tool_calls.extend(owned_calls)
        carry_results.extend(results)
        if exec_audit:
            _append_exec_audit(exec_audit_calls, owned_calls, results)
        if not successful_creation and any(successful_file_creation(result) for result in results):
            released = download_lines.mark_successful_creation()
            if released:
                yield _content_chunk(request_id, workspace_id, released)
    passthrough_delta: dict[str, Any] = {"tool_calls": _indexed_tool_calls(client_calls)}
    mixed = bool(owned_calls and client_calls)
    if carry := format_tool_result_carry(carry_tool_calls, carry_results, force=mixed):
        passthrough_delta["content"] = f"\n\n{carry}"
    if audit_frame := _exec_audit_frame(exec_audit, exec_audit_calls):
        yield audit_frame
    passthrough_chunk = {
        "id": request_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": workspace_id,
        "choices": [
            {
                "index": 0,
                "delta": passthrough_delta,
                "finish_reason": None,
            }
        ],
    }
    yield f"data: {json.dumps(passthrough_chunk)}\n\n".encode()
    finish_chunk = {
        "id": request_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": workspace_id,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
    }
    yield f"data: {json.dumps(finish_chunk)}\n\n".encode()
    yield b"data: [DONE]\n\n"


_DONE = b"data: [DONE]\n\n"


async def _stream_with_tool_loop_impl(
    backend_url: str,
    body: dict[str, Any],
    workspace_id: str,
    model: str,
    persona: str,
    effective_tools: set[str],
    start_time: float | None = None,
    *,
    client_tools_only: bool = False,
) -> AsyncIterator[bytes]:
    """The tool loop's frames, terminated by exactly one ``[DONE]``.

    The loop body forwards the backend's ``[DONE]`` and then, on several paths,
    appends frames after it (the reasoning fallback, the empty-response notice).
    OpenAI-SDK clients stop reading at the first ``[DONE]``, so those frames
    never reached them. Every ``[DONE]`` inside is dropped and one is emitted
    at the true end — error paths included.
    """
    # aclosing: a client disconnect closes the backend stream now, not at GC.
    async with contextlib.aclosing(
        _tool_loop_frames(
            backend_url,
            body,
            workspace_id,
            model,
            persona,
            effective_tools,
            start_time,
            client_tools_only=client_tools_only,
        )
    ) as frames:
        async for chunk in frames:
            if chunk != _DONE:
                yield chunk
    yield _DONE


#: Tool-hop socket keepalive; progress is reasoning_content and wire-only.
_TOOL_HOP_HEARTBEAT = b": portal tool hop in progress\n\n"


def _tool_progress_tool(cell: dict[str, Any]) -> str:
    """Tool name(s) being waited on now, or ``""`` when no tool wait is open (cell cleared after each dispatch)."""
    names = cell.get("names")
    if not names:
        return ""
    return ", ".join(str(name) for name in names if name)


async def _tool_loop_frames(
    backend_url: str,
    body: dict[str, Any],
    workspace_id: str,
    model: str,
    persona: str,
    effective_tools: set[str],
    start_time: float | None = None,
    *,
    client_tools_only: bool = False,
) -> AsyncGenerator[bytes, None]:
    """The tool loop's frames, closed with the usage frame the client asked for."""
    request_id = _corr_id() or f"chatcmpl-p5-{int(time.time())}"
    cell: dict[str, Any] = {}
    quotes = ComplianceQuotes() if is_compliance_workspace(workspace_id) else None
    if quotes is not None:
        quotes.add_conversation(list(body.get("messages") or []))
    frames = _tool_loop_frames_impl(
        backend_url,
        body,
        workspace_id,
        model,
        persona,
        effective_tools,
        start_time,
        client_tools_only=client_tools_only,
        quote_filter=quotes,
        tool_wait_cell=cell,
    )
    usage_frames = _with_closing_usage(quotes.frames(frames) if quotes else frames, body)
    async with _closing_frames(
        _with_stream_heartbeats(
            usage_frames,
            notice=_TOOL_HOP_HEARTBEAT,
            tool_of=lambda: _tool_progress_tool(cell),
            engine_open_of=lambda: bool(cell.get("engine_open")),
            request_id=request_id,
            workspace_id=workspace_id,
        )
    ) as beat_frames:
        async for frame in beat_frames:
            yield frame


@dataclass
class _StreamToolLoopState:
    request_id: str
    backend_url: str
    engine: str
    workspace_id: str
    model: str
    persona: str
    effective_tools: set[str]
    client_tools_only: bool
    quote_filter: ComplianceQuotes | None
    start_time: float | None
    current_body: dict[str, Any]
    bite_hops_supplied: bool
    hop_limit: int
    exec_audit: bool
    exec_audit_calls: list[dict[str, Any]]
    carry_tool_calls: list[dict[str, Any]]
    carry_results: list[dict[str, Any]]
    repeat_guard: ToolRepeatGuard
    line_guard: LineRepetitionGuard
    tool_byte_budget: int
    call_limit: int | None
    download_lines: DownloadLineFilter
    link_guard: PublishedLinkGuard
    successful_creation: bool
    require_tool: bool
    required_choice: bool
    pending_documents: tuple[str, ...]
    offered_tools: Any
    tool_wait_cell: dict[str, Any] | None = None
    hop: int = 0
    finalizer_pending: bool = False
    tool_result_bytes: int = 0
    calls_dispatched: int = 0
    no_answer_retried: bool = False


@dataclass
class _StreamHopState:
    tool_calls_buf: list[dict[str, Any]] = field(default_factory=list)
    content_buf: str = ""
    reasoning_buf: str = ""
    timing_measurement: StreamMeasurement = field(default_factory=StreamMeasurement)
    finish_reason: str | None = None
    content_emitted: bool = False
    reasoning_seen: bool = False
    think_filter: ThinkTagFilter = field(default_factory=ThinkTagFilter)
    attack_filter: AttackIdFilter = field(default_factory=AttackIdFilter)
    thinking_allowed: bool = True
    holdback: TextToolCallHoldback | None = None
    held_frames: list[bytes] | None = None
    cad_hop: bool = False
    terminated: bool = False
    retry_hop: bool = False
    retry_final: bool = False
    hop_output: bool = False
    freed_for_hop: bool = False
    wait_for_idle: bool = False
    connect_retried: bool = False


def _init_stream_tool_loop(
    backend_url: str,
    body: dict[str, Any],
    workspace_id: str,
    model: str,
    persona: str,
    effective_tools: set[str],
    start_time: float | None,
    *,
    client_tools_only: bool,
    quote_filter: ComplianceQuotes | None,
) -> _StreamToolLoopState:
    """Initialise per-turn guards, budgets, and hop limits for the streaming tool loop."""
    current_body = dict(body)
    bite_hops_supplied = "portal_bite_max_hops" in current_body
    max_hops = _tool_hop_limit(workspace_id, MAX_TOOL_HOPS)
    requested_hops = current_body.pop("portal_bite_max_hops", max_hops)
    if bite_hops_supplied:
        _validate_bite_max_hops({"portal_bite_max_hops": requested_hops})
    carry_results: list[dict[str, Any]] = []
    download_lines = DownloadLineFilter(prior_office_filenames(body.get("messages")))
    successful_creation = not offers_file_creation(current_body.get("tools"))
    if successful_creation:
        download_lines.mark_successful_creation()
    return _StreamToolLoopState(
        request_id=_corr_id() or f"chatcmpl-p5-{int(time.time())}",
        backend_url=backend_url,
        engine=_backend_type_for_url(backend_url),
        workspace_id=workspace_id,
        model=model,
        persona=persona,
        effective_tools=effective_tools,
        client_tools_only=client_tools_only,
        quote_filter=quote_filter,
        start_time=start_time,
        current_body=current_body,
        bite_hops_supplied=bite_hops_supplied,
        hop_limit=min(requested_hops, max_hops),
        exec_audit=bool(body.get("exec_audit")),
        exec_audit_calls=[],
        carry_tool_calls=[],
        carry_results=carry_results,
        repeat_guard=ToolRepeatGuard(),
        line_guard=LineRepetitionGuard(),
        tool_byte_budget=tool_result_byte_budget(workspace_context_limit(workspace_id)),
        call_limit=_configured_tool_calls(workspace_id),
        download_lines=download_lines,
        link_guard=PublishedLinkGuard(lambda: published_url_map(carry_results)),
        successful_creation=successful_creation,
        require_tool=bool(WORKSPACES.get(workspace_id, {}).get("require_tool_before_answer")),
        required_choice=body.get("tool_choice") == "required",
        pending_documents=pending_document_creates(
            list(body.get("messages") or []),
            set(effective_tools),
            body.get("tool_choice"),
            _select_explicit_required_tools,
        )
        + cad_pending_delivery(
            list(body.get("messages") or []), set(effective_tools), workspace_id
        ),
        offered_tools=current_body.get("tools"),
    )


def _new_stream_hop_state(turn: _StreamToolLoopState) -> _StreamHopState:
    """Create fresh per-hop accumulators, holdback, and grounding hold state."""
    tools_offered = bool(turn.current_body.get("tools"))
    holdback = (
        TextToolCallHoldback() if tools_offered or turn.repeat_guard.force_synthesis else None
    )
    held_frames: list[bytes] | None = (
        []
        if hold_ungrounded_answer(
            turn.repeat_guard,
            turn.require_tool,
            turn.required_choice,
            tools_offered,
            turn.pending_documents,
            list(turn.current_body.get("messages") or []),
        )
        else None
    )
    return _StreamHopState(
        thinking_allowed=_thinking_enabled(turn.current_body),
        holdback=holdback,
        held_frames=held_frames,
    )


def _preamble_frames(turn: _StreamToolLoopState) -> list[bytes]:
    """Emit the assistant role chunk and optional routing status on hop 1."""
    if turn.hop != 1:
        return []
    ts = int(time.time())
    role_chunk = {
        "id": turn.request_id,
        "object": "chat.completion.chunk",
        "created": ts,
        "model": turn.workspace_id,
        "choices": [
            {"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}
        ],
    }
    frames = [f"data: {json.dumps(role_chunk)}\n\n".encode()]
    if _SHOW_ROUTING_STATUS:
        ws_name = WORKSPACES.get(turn.workspace_id, {}).get("name", turn.workspace_id)
        frames.append(
            _content_chunk(turn.request_id, turn.workspace_id, f"`⚡ {ws_name} → {turn.model}`\n\n")
        )
    return frames


_UNLOAD_SETTLE_POLL_S = 1.0
_UNLOAD_SETTLE_MAX_S = 30.0


async def _wait_out_unload(engine: str, model: str) -> None:
    """Wait until a pending unload of ``model`` lands (residency clears) or the cap ends."""
    from portal.platform.inference import load_guard

    guard = load_guard.GUARD
    if guard is None or not guard.enabled():
        return
    deadline = time.monotonic() + _UNLOAD_SETTLE_MAX_S
    while time.monotonic() < deadline:
        try:
            state = await guard.refusal_state(engine, model)
        except Exception:  # noqa: BLE001 — an unreadable state ends the wait, not the hop
            return
        if not state.get("resident"):
            return
        await asyncio.sleep(_UNLOAD_SETTLE_POLL_S)


async def _handle_hop_http_error(
    status_code: int, err: bytes, turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> tuple[bool, list[bytes]]:
    """Classify a hop HTTP refusal: wait/retry contention, free idle memory, or end."""
    if not hop_state.freed_for_hop:
        engine = _backend_type_for_url(turn.backend_url)
        model = str(turn.current_body.get("model") or turn.model)
        decision = await classify_refusal(
            None,
            model,
            status_code,
            backend_error_detail(err),
            workspace_id=turn.workspace_id,
            engine=engine,
        )
        log_decision(
            decision.kind,
            decision.evidence,
            workspace_id=turn.workspace_id,
            engine=engine,
            model=model,
            status=status_code,
        )
        if decision.kind == "transient_contention":
            hop_state.freed_for_hop = True
            hop_state.wait_for_idle = True
            return True, []
        if decision.kind == "unload_pending":
            hop_state.freed_for_hop = True
            await _wait_out_unload(engine, model)
            return True, []
        if decision.kind == "capacity_freeable":
            if freed := await free_idle_residents():
                hop_state.freed_for_hop = True
                logger.info(
                    "oMLX capacity refusal (workspace=%s, hop=%d); freed Ollama %s, retrying oMLX",
                    turn.workspace_id,
                    turn.hop,
                    freed,
                )
                return True, []
    logger.error("Tool-loop backend returned HTTP %d: %s", status_code, err[:200])
    _record_error(turn.workspace_id, f"backend_http_{status_code}")
    detail = _format_omlx_prefill_detail(
        status_code,
        err,
        turn.current_body,
        _backend_type_for_url(turn.backend_url) == "omlx",
    )
    frames = await _backend_error_ending(status_code, detail, turn.request_id, turn.workspace_id)
    return False, frames


async def _handle_in_band_error_line(
    line: str, in_band: str, turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> tuple[bool, list[bytes]]:
    """Handle an in-band SSE error: tool parse fallthrough, classified retry, or abort."""
    if not hop_state.hop_output and (tool_err := _in_band_tool_call_error(line)):
        logger.warning(
            "Tool loop hop %d: backend reported %s before output; "
            "falling through to hop recovery (workspace=%s model=%s)",
            turn.hop,
            tool_err,
            turn.workspace_id,
            turn.current_body.get("model", turn.model),
        )
        _record_error(turn.workspace_id, "unparsed_tool_call")
        return True, []
    if not hop_state.hop_output and not hop_state.freed_for_hop:
        engine = _backend_type_for_url(turn.backend_url)
        model = str(turn.current_body.get("model") or turn.model)
        decision = await classify_refusal(
            None, model, None, in_band, workspace_id=turn.workspace_id, engine=engine
        )
        log_decision(
            decision.kind,
            decision.evidence,
            workspace_id=turn.workspace_id,
            engine=engine,
            model=model,
            status=None,
        )
        if decision.kind == "transient_contention":
            hop_state.freed_for_hop = True
            hop_state.wait_for_idle = True
            hop_state.retry_hop = True
            return True, []
        if decision.kind == "capacity_freeable":
            if freed := await free_idle_residents():
                hop_state.freed_for_hop = True
                hop_state.retry_hop = True
                logger.info(
                    "oMLX in-band capacity refusal (workspace=%s, hop=%d); freed Ollama %s, retrying",
                    turn.workspace_id,
                    turn.hop,
                    freed,
                )
                return True, []
    return False, _in_band_error_frames(
        turn.request_id,
        turn.workspace_id,
        turn.current_body.get("model", turn.model),
        in_band,
    )


def _apply_sse_content_filters(
    line: str,
    delta: dict[str, Any],
    choice: dict[str, Any],
    obj: dict[str, Any],
    turn: _StreamToolLoopState,
    hop_state: _StreamHopState,
) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any], bool]:
    """Run tool-text holdback and download/link guards on a streamed delta."""
    orig_ct = delta.get("content")
    shown = orig_ct
    if hop_state.holdback is not None and orig_ct and isinstance(orig_ct, str):
        shown = hop_state.holdback.feed(orig_ct)
        if shown != orig_ct:
            if not shown:
                return line, delta, choice, obj, True
            delta = dict(delta, content=shown)
            choice = dict(choice, delta=delta)
            obj = dict(obj, choices=[choice])
            line = f"data: {json.dumps(obj)}"
    if isinstance(shown, str) and shown:
        shown_dl = turn.link_guard.feed(turn.download_lines.feed(shown))
        if shown_dl != shown:
            delta = dict(delta, content=shown_dl)
            choice = dict(choice, delta=delta)
            obj = dict(obj, choices=[choice])
            line = f"data: {json.dumps(obj)}"
    return line, delta, choice, obj, False


def _observe_sse_delta_meta(
    obj: dict[str, Any],
    delta: dict[str, Any],
    turn: _StreamToolLoopState,
    hop_state: _StreamHopState,
) -> None:
    """Record truncation, stream activity, and reasoning buffer state for a parsed SSE chunk."""
    if isinstance(obj.get("usage"), dict):
        check_truncation(
            turn.current_body.get("model", ""),
            turn.workspace_id,
            int(obj["usage"].get("prompt_tokens") or 0),
        )
    if delta.get("content") or delta.get("tool_calls") or _reasoning_text(delta):
        mark_stream_activity()
        hop_state.hop_output = True
    hop_state.reasoning_seen = hop_state.reasoning_seen or any(
        delta.get(name) for name in ("reasoning", "reasoning_content", "thinking")
    )
    if hop_state.thinking_allowed:
        hop_state.reasoning_buf += _reasoning_text(delta)


def _emit_rewritten_sse(
    line: str,
    delta: dict[str, Any],
    choice: dict[str, Any],
    obj: dict[str, Any],
    timing_frame: dict[str, Any],
    frame_finish: str | None,
    turn: _StreamToolLoopState,
    hop_state: _StreamHopState,
) -> list[bytes]:
    """Apply reasoning rewrite, repetition guard, timing, and frame routing to a delta."""
    rewrite, emitted, skip, visible, inline = _apply_reasoning_rewrite(
        line,
        delta,
        choice,
        obj,
        hop_state.thinking_allowed,
        hop_state.think_filter,
        hop_state.attack_filter,
    )
    if isinstance(visible, str):
        hop_state.content_buf += visible
    if isinstance(visible, str) and visible and turn.line_guard.feed(visible):
        hop_state.terminated = True
        return _repetition_stop_frames(
            turn.request_id, turn.workspace_id, turn.line_guard, turn.hop
        )
    if hop_state.thinking_allowed and inline:
        hop_state.reasoning_buf += inline
    raw_content = delta.get("content")
    hop_state.timing_measurement.observe(
        timing_frame,
        visible_content=visible,
        content_override=isinstance(raw_content, str),
        inline_reasoning=isinstance(raw_content, str) and visible != raw_content,
    )
    out: list[bytes] = []
    if rewrite is not None:
        out.extend(_route(hop_state.held_frames, rewrite))
        hop_state.content_emitted = hop_state.content_emitted or emitted
    if skip:
        return out
    if emitted:
        hop_state.content_emitted = True
    if delta or not frame_finish:
        out.extend(_route(hop_state.held_frames, (line + "\n\n").encode()))
    return out


def _process_sse_choice(
    obj: dict[str, Any], line: str, turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> list[bytes]:
    """Process one parsed OpenAI SSE chunk, updating ``hop_state`` and returning frames."""
    timing_frame = obj
    choice = (obj.get("choices") or [{}])[0]
    delta = choice.get("delta", {})
    _observe_sse_delta_meta(obj, delta, turn, hop_state)
    if delta.get("tool_calls"):
        hop_state.timing_measurement.observe(timing_frame)
        _accumulate_tool_calls(delta["tool_calls"], hop_state.tool_calls_buf)
        if choice.get("finish_reason"):
            hop_state.finish_reason = choice["finish_reason"]
        return []
    frame_finish = choice.get("finish_reason")
    if frame_finish:
        hop_state.finish_reason = frame_finish
        if frame_finish == "tool_calls":
            hop_state.timing_measurement.observe(timing_frame)
            return []
        choice = dict(choice, finish_reason=None)
        obj = dict(obj, choices=[choice])
        line = f"data: {json.dumps(obj)}"
    line, delta, choice, obj, suppressed = _apply_sse_content_filters(
        line, delta, choice, obj, turn, hop_state
    )
    if suppressed:
        hop_state.timing_measurement.observe(timing_frame)
        return []
    return _emit_rewritten_sse(
        line, delta, choice, obj, timing_frame, frame_finish, turn, hop_state
    )


async def _timeout_error_frames(
    turn: _StreamToolLoopState, timeout_exc: httpx.TimeoutException
) -> list[bytes]:
    """Probe engine state after a stream timeout and build the client-facing error frames."""
    logger.warning(
        "Tool-loop backend %s timed out [%s] (workspace=%s, hop=%d) — probing engine state",
        turn.backend_url,
        type(timeout_exc).__name__,
        turn.workspace_id,
        turn.hop,
    )
    from portal.platform.inference.router.backend_introspect import (
        model_still_running as _msr,
    )

    if await _msr(turn.backend_url, timeout_s=5.0):
        logger.warning(
            "Backend %s: a model remains loaded after stream timeout (workspace=%s)",
            turn.backend_url,
            turn.workspace_id,
        )
        return _stream_error_frames(
            turn.request_id,
            turn.workspace_id,
            "Response timed out — model may still be generating. Please retry.",
        )
    logger.warning(
        "Backend %s: no loaded model after timeout — backend may be down (workspace=%s)",
        turn.backend_url,
        turn.workspace_id,
    )
    _record_error(turn.workspace_id, "stream_timeout")
    return _stream_error_frames(
        turn.request_id,
        turn.workspace_id,
        "Backend timed out and no model is loaded. Please retry.",
    )


async def _stream_hop_response_lines(
    resp: httpx.Response, turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> AsyncGenerator[bytes, None]:
    """Read SSE lines from a 200 backend response, handling in-band errors and JSON chunks."""
    async for line in resp.aiter_lines():
        if not line:
            continue
        in_band = _in_band_backend_error(line)
        if in_band is not None:
            raise _InBandRefusalError(in_band, line)
        if not line.startswith("data: "):
            yield (line + "\n\n").encode()
            continue
        data_str = line[6:].strip()
        if data_str == "[DONE]":
            continue
        try:
            obj = json.loads(data_str)
        except Exception:
            yield (line + "\n\n").encode()
            continue
        for frame in _process_sse_choice(obj, line, turn, hop_state):
            yield frame
        if hop_state.terminated:
            return


async def _prepare_hop_engine_body(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> tuple[dict[str, Any] | None, list[bytes]]:
    """Fit prompt context and build the per-hop backend request body."""
    try:
        await fit_context(
            turn.current_body,
            workspace_id=turn.workspace_id,
            model=turn.model,
            engine=turn.engine,
            source="client" if turn.client_tools_only else None,
        )
    except ContextOverflowError as exc:
        return None, _context_overflow_frames(turn.workspace_id, exc)
    hop_state.cad_hop = _single_cad_tool_on_omlx(turn.backend_url, turn.current_body)
    engine_body = (
        {**turn.current_body, "tool_choice": "auto"}
        if hop_state.cad_hop and turn.current_body.get("tool_choice") == "required"
        else turn.current_body
    )
    return engine_body, []


async def _open_and_stream_hop(
    engine_body: dict[str, Any], turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> AsyncGenerator[bytes, None]:
    """Open one backend HTTP stream for this hop and yield SSE frames."""
    trace_capture(backend_request=engine_body)
    note_stream_engine(turn.backend_url, str(engine_body.get("model") or turn.model))
    cell = turn.tool_wait_cell
    if cell is not None:
        cell["engine_open"] = True
    try:
        async with _http_client.stream(  # type: ignore[union-attr]
            "POST",
            turn.backend_url,
            json=engine_wire_body(engine_body),
            **workspace_request_kwargs(_http_client, turn.workspace_id),
        ) as resp:
            if resp.status_code != 200:
                raise _StatusRefusalError(resp.status_code, await resp.aread())
            async for frame in _stream_hop_response_lines(resp, turn, hop_state):
                yield frame
            if hop_state.terminated:
                return
        clear_stream_engine()
    finally:
        if cell is not None:
            cell.pop("engine_open", None)


async def _recover_hop_stream_refusal(
    exc: Exception, turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> tuple[str, list[bytes]]:
    """Handle a hop refusal after its response context closed: retry, finalize, or end."""
    if isinstance(exc, _StatusRefusalError):
        should_retry, frames = await _handle_hop_http_error(exc.status, exc.body, turn, hop_state)
        if should_retry:
            if hop_state.wait_for_idle:
                hop_state.wait_for_idle = False
                await wait_engine_idle(
                    turn.engine,
                    str(turn.current_body.get("model") or turn.model),
                    workspace_id=turn.workspace_id,
                )
            return "retry", []
        return "terminated", frames
    if isinstance(exc, _InBandRefusalError):
        should_break, frames = await _handle_in_band_error_line(
            exc.line, exc.detail, turn, hop_state
        )
        if should_break:
            if hop_state.retry_hop:
                if hop_state.wait_for_idle:
                    hop_state.wait_for_idle = False
                    await wait_engine_idle(
                        turn.engine,
                        str(turn.current_body.get("model") or turn.model),
                        workspace_id=turn.workspace_id,
                    )
                return "retry", frames
            return "finalize", frames
        return "terminated", frames
    raise exc


async def _stream_hop_from_backend(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> AsyncGenerator[bytes, None]:
    """Fit context and stream one hop from the backend with capacity/connect retries."""
    engine_body, overflow_frames = await _prepare_hop_engine_body(turn, hop_state)
    if engine_body is None:
        for frame in overflow_frames:
            yield frame
        hop_state.terminated = True
        return
    for _attempt in range(3):
        hop_state.hop_output = False
        hop_state.retry_hop = False
        try:
            async with _closing_frames(
                _open_and_stream_hop(engine_body, turn, hop_state)
            ) as hop_frames:
                async for frame in hop_frames:
                    yield frame
            if hop_state.terminated:
                return
            if hop_state.retry_hop:
                continue
            break
        except (_StatusRefusalError, _InBandRefusalError) as refusal:
            action, err_frames = await _recover_hop_stream_refusal(refusal, turn, hop_state)
            for frame in err_frames:
                yield frame
            if action == "retry":
                continue
            if action == "finalize":
                break
            hop_state.terminated = True
            return
        except httpx.TimeoutException as timeout_exc:
            if isinstance(timeout_exc, httpx.ConnectTimeout) and not hop_state.connect_retried:
                hop_state.connect_retried = True
                logger.warning(
                    "Tool-loop backend %s connect timed out (workspace=%s, hop=%d); retrying once",
                    turn.backend_url,
                    turn.workspace_id,
                    turn.hop,
                )
                continue
            for frame in await _timeout_error_frames(turn, timeout_exc):
                yield frame
            hop_state.terminated = True
            return
        except Exception as exc:
            logger.error("Tool-loop stream error from %s: %s", turn.backend_url, exc)
            _record_error(turn.workspace_id, "stream_error")
            for frame in _stream_error_frames(
                turn.request_id, turn.workspace_id, "Backend connection error"
            ):
                yield frame
            hop_state.terminated = True
            return


def _flush_holdback_and_think_tail(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> list[bytes]:
    """Salvage or drop withheld call markup, flush trailing think state, and record turn timing."""
    out: list[bytes] = []
    if hop_state.holdback is not None and hop_state.holdback.holding:
        held = hop_state.holdback.take()
        _, salvaged = salvage_text_tool_calls(held, turn.current_body.get("tools"))
        if salvaged:
            logger.info(
                "Tool loop hop %d: recovered %d tool call(s) written as text (workspace=%s model=%s)",
                turn.hop,
                len(salvaged),
                turn.workspace_id,
                turn.current_body.get("model", ""),
            )
            _tool_calls_recovered.labels(workspace=turn.workspace_id).inc(len(salvaged))
            hop_state.tool_calls_buf.extend(salvaged)
            hop_state.finish_reason = "tool_calls"
        else:
            logger.warning(
                "Tool loop hop %d: unparseable tool-call markup withheld (workspace=%s model=%s chars=%d)",
                turn.hop,
                turn.workspace_id,
                turn.current_body.get("model", ""),
                len(held),
            )
            log_user_content(
                logger,
                "Unparseable tool-call markup",
                workspace=turn.workspace_id,
                hop=turn.hop,
                held=held[:200],
            )
            _record_error(turn.workspace_id, "unparsed_tool_call")
            visible_held = hop_state.think_filter.feed(drop_unparsed_markup(held))
            visible_held = hop_state.attack_filter.feed(visible_held)
            visible_held = turn.link_guard.feed(turn.download_lines.feed(visible_held))
            if visible_held:
                out.extend(
                    _route(
                        hop_state.held_frames,
                        _content_chunk(turn.request_id, turn.workspace_id, visible_held),
                    )
                )
                hop_state.content_emitted = hop_state.content_emitted or bool(visible_held.strip())
    tail = hop_state.think_filter.feed("", final=True)
    tail = hop_state.attack_filter.feed(tail or "", final=True)
    out.extend(
        _tail_reasoning_frames(
            hop_state.think_filter,
            turn.request_id,
            turn.workspace_id,
            hop_state.thinking_allowed,
            hop_state.held_frames,
        )
    )
    if tail:
        out.extend(
            _route(hop_state.held_frames, _content_chunk(turn.request_id, turn.workspace_id, tail))
        )
        hop_state.content_emitted = hop_state.content_emitted or bool(tail.strip())
    discarded_answer = (
        hop_state.held_frames is not None
        and hop_state.finish_reason != "tool_calls"
        and not hop_state.tool_calls_buf
        and hop_state.content_emitted
    )
    _record_tool_loop_turn(
        hop_state.timing_measurement,
        turn.workspace_id,
        turn.current_body.get("model", turn.model),
        tool_turn=hop_state.finish_reason == "tool_calls"
        or bool(hop_state.tool_calls_buf)
        or discarded_answer,
    )
    return out


async def _maybe_rescue_empty_hop(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> list[bytes]:
    """Re-issue an empty streamed hop non-streamed to recover malformed tool calls."""
    if (
        hop_state.content_emitted
        or hop_state.finish_reason == "tool_calls"
        or hop_state.finish_reason == "length"
        or not turn.current_body.get("tools")
        or hop_state.reasoning_seen
        or hop_state.think_filter.removed
    ):
        return []
    rtext, rcalls, rreasoning = await _rescue_empty_hop(
        turn.backend_url,
        turn.current_body,
        turn.workspace_id,
        turn.current_body.get("model", turn.model),
    )
    if rcalls:
        logger.info("Tool loop hop %d: empty stream rescued %d call(s)", turn.hop, len(rcalls))
        _tool_calls_recovered.labels(workspace=turn.workspace_id).inc(len(rcalls))
        hop_state.tool_calls_buf.extend(rcalls)
        hop_state.content_buf += rtext
        if hop_state.thinking_allowed:
            hop_state.reasoning_buf += rreasoning
        hop_state.reasoning_seen = hop_state.reasoning_seen or bool(rreasoning)
        hop_state.finish_reason = "tool_calls"
        return []
    if rtext:
        shown_rescue = turn.link_guard.feed(turn.download_lines.feed(rtext))
        if shown_rescue:
            hop_state.content_emitted = True
            return _route(
                hop_state.held_frames,
                _content_chunk(turn.request_id, turn.workspace_id, shown_rescue),
            )
    return []


def _retry_no_answer_finalizer(
    turn: _StreamToolLoopState, hop_state: _StreamHopState, reasoning_only: bool
) -> bool:
    """Ask once for a visible final answer when a post-tool hop produced none."""
    if turn.no_answer_retried or not turn.calls_dispatched or hop_state.held_frames is not None:
        return False
    turn.no_answer_retried = True
    hop_state.retry_final = True
    turn.finalizer_pending = True
    prepare_toolless_finalizer(turn.current_body, turn.repeat_guard)
    _toolless_synthesis_retried.labels(workspace=turn.workspace_id).inc()
    trace_note(toolless_synthesis_retried=True)
    logger.warning(
        "Tool loop hop %d/%d: workspace=%s produced no visible answer after a tool call "
        "(reasoning_only=%s); asking once for the final answer",
        turn.hop,
        turn.hop_limit,
        turn.workspace_id,
        reasoning_only,
    )
    return True


async def _finalize_hop_stream(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> list[bytes]:
    """Flush buffered filters, run empty-hop rescue if needed, and emit download/empty notices."""
    token_limited = hop_state.finish_reason == "length"
    out = _flush_holdback_and_think_tail(turn, hop_state)
    out.extend(await _maybe_rescue_empty_hop(turn, hop_state))
    if hop_state.finish_reason != "tool_calls":
        dl_tail = turn.link_guard.feed(turn.download_lines.finish()) + turn.link_guard.finish()
        if dl_tail:
            out.extend(
                _route(
                    hop_state.held_frames,
                    _content_chunk(turn.request_id, turn.workspace_id, dl_tail),
                )
            )
            hop_state.content_buf += dl_tail
            hop_state.content_emitted = True
        if not hop_state.tool_calls_buf:
            published = missing_published_suffix(hop_state.content_buf, turn.carry_results)
            if published:
                out.extend(
                    _route(
                        hop_state.held_frames,
                        _content_chunk(turn.request_id, turn.workspace_id, published),
                    )
                )
                hop_state.content_buf += published
                hop_state.content_emitted = True
    if not hop_state.content_emitted and hop_state.finish_reason not in ("tool_calls", "length"):
        reasoning_only = hop_state.reasoning_seen or hop_state.think_filter.removed
        if _retry_no_answer_finalizer(turn, hop_state, reasoning_only):
            return out
        logger.warning(
            "Streaming hop %d/%d completed without answer content "
            "(workspace=%s, finish_reason=%s, backend=%s, model=%s, reasoning_only=%s).",
            turn.hop,
            turn.hop_limit,
            turn.workspace_id,
            hop_state.finish_reason,
            turn.backend_url,
            turn.current_body.get("model", ""),
            reasoning_only,
        )
        _record_error(turn.workspace_id, "reasoning_only" if reasoning_only else "empty_completion")
        out.extend(
            _route(
                hop_state.held_frames,
                _content_chunk(turn.request_id, turn.workspace_id, NO_ANSWER_MESSAGE),
            )
        )
        hop_state.finish_reason = (
            "length" if reasoning_only or hop_state.finish_reason == "length" else "stop"
        )
    if token_limited:
        out.extend(
            _route(
                hop_state.held_frames,
                _content_chunk(turn.request_id, turn.workspace_id, f"\n\n{TOKEN_LIMIT_NOTICE}"),
            )
        )
    return out


def _maybe_retry_ungrounded_answer(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> tuple[bool, list[bytes]]:
    """Retry once when an ungrounded or document-owing answer bypassed tool calls."""
    if hop_state.held_frames is None:
        return False, []
    # A no-answer hop still owes the turn's one tool-call retry (held_frames is armed only then).
    no_answer = not hop_state.content_emitted and not hop_state.tool_calls_buf
    if (
        hop_state.finish_reason != "tool_calls"
        and not hop_state.tool_calls_buf
        and (no_answer or (hop_state.content_emitted and hop_state.finish_reason != "length"))
    ):
        document_stop = bool(turn.pending_documents and turn.repeat_guard.dispatched)
        ask = (
            owed_document_retry(
                turn.repeat_guard,
                turn.pending_documents,
                tools_offered=bool(turn.current_body.get("tools")),
            )
            if document_stop
            else no_tool_call_retry(
                turn.repeat_guard,
                turn.require_tool,
                list(turn.current_body.get("messages") or []),
                draft_text=getattr(hop_state, "content_buf", ""),
            )
        )
        if ask is not None:
            _answer_without_tool_retried.labels(workspace=turn.workspace_id).inc()
            logger.warning(
                "Tool loop hop %d: workspace=%s answered without a tool call; asking once for a %s",
                turn.hop,
                turn.workspace_id,
                "requested document"
                if document_stop
                else "grounded answer"
                if turn.require_tool
                else "tool call first",
            )
            if document_stop:
                pin_owed_document(turn.current_body, turn.offered_tools, turn.pending_documents)
            turn.current_body["messages"] = [*turn.current_body.get("messages", []), ask]
            return True, []
    return False, list(hop_state.held_frames)


def _apply_dispatched_tool_results(
    turn: _StreamToolLoopState,
    hop_state: _StreamHopState,
    action: Any,
    assistant_msg: dict[str, Any],
    dispatch_results: list[dict[str, Any]],
) -> list[bytes]:
    """Append tool history, advance document/byte budgets, and arm finalizer if needed."""
    out: list[bytes] = []
    turn.carry_tool_calls.extend(action.calls)
    turn.carry_results.extend(dispatch_results)
    if turn.quote_filter is not None:
        turn.quote_filter.observe_results(dispatch_results)
    assistant_msg["content"] = hop_state.content_buf if hop_state.content_buf.strip() else None
    if hop_state.thinking_allowed and hop_state.reasoning_buf:
        assistant_msg["reasoning_content"] = hop_state.reasoning_buf
    if not turn.successful_creation and any(
        successful_file_creation(result) for result in dispatch_results
    ):
        turn.successful_creation = True
        released = turn.link_guard.feed(turn.download_lines.mark_successful_creation())
        if released:
            out.append(_content_chunk(turn.request_id, turn.workspace_id, released))
    turn.current_body["messages"] = (
        turn.current_body.get("messages", []) + [assistant_msg] + dispatch_results
    )
    turn.current_body["tools"], turn.current_body["tool_choice"], turn.pending_documents = (
        next_hop_tool_offer(
            turn.offered_tools,
            turn.current_body.get("tool_choice"),
            action.calls,
            turn.pending_documents,
        )
    )
    turn.tool_result_bytes = apply_tool_byte_budget(
        turn.tool_result_bytes,
        dispatch_results,
        turn.tool_byte_budget,
        turn.workspace_id,
    )
    if turn.quote_filter is not None:
        turn.quote_filter.add_results(dispatch_results)
    if tool_results_refused(dispatch_results) or tool_results_terminal_failure(dispatch_results):
        turn.repeat_guard.force_synthesis = True
    if action.cited:
        _arm_final_answer(turn.current_body, turn.repeat_guard, cited=True)
        turn.finalizer_pending = True
    elif turn.repeat_guard.force_synthesis:
        prepare_toolless_finalizer(turn.current_body, turn.repeat_guard)
        turn.finalizer_pending = True
    if turn.exec_audit:
        _append_exec_audit(turn.exec_audit_calls, action.calls, dispatch_results)
    return out


def _resolve_hop_tool_action(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> tuple[Any, list[bytes]]:
    """Extract hop tool calls, guard against parse failure, and return the next action."""
    all_tool_calls = hop_state.tool_calls_buf
    if hop_state.cad_hop:
        all_tool_calls = [
            call
            for call in all_tool_calls
            if (call.get("function") or {}).get("name") == "cad_build"
        ][:1]
    if not all_tool_calls:
        logger.warning(
            "Tool loop hop %d: finish_reason=tool_calls but no tool_calls extracted "
            "(backend=%s workspace=%s). Check backend tool parser compatibility.",
            turn.hop,
            turn.backend_url,
            turn.workspace_id,
        )
        _record_error(turn.workspace_id, "tool_parse_failure")
        return None, _stream_error_frames(
            turn.request_id,
            turn.workspace_id,
            "Tool call could not be parsed from the model response — please retry.",
        )
    _tool_loop_hops.labels(workspace=turn.workspace_id).observe(turn.hop)
    client_owned = not all(
        (tc.get("function") or {}).get("name", "").strip() in turn.effective_tools
        for tc in all_tool_calls
    )
    action = next_tool_action(
        hop=turn.hop,
        hop_limit=turn.hop_limit,
        bite_returns_client=bool(
            turn.bite_hops_supplied and client_owned and turn.hop >= turn.hop_limit
        ),
        synthesis_hop=not turn.current_body.get("tools") and turn.repeat_guard.force_synthesis,
        calls=all_tool_calls,
        repeat_flags=[turn.repeat_guard.would_repeat(tc) for tc in all_tool_calls],
        dispatched=turn.calls_dispatched,
        call_limit=turn.call_limit,
        client_owned=client_owned,
        owned_names=turn.effective_tools,
        client_tools_only=turn.client_tools_only,
    )
    turn.calls_dispatched = action.dispatched
    return action, []


async def _handle_hop_tool_calls(
    turn: _StreamToolLoopState, hop_state: _StreamHopState
) -> AsyncGenerator[bytes, None]:
    """Evaluate tool-hop policy (stop/synthesize/client/dispatch) and run the chosen action."""
    action, err_frames = _resolve_hop_tool_action(turn, hop_state)
    if action is None:
        for frame in err_frames:
            yield frame
        hop_state.terminated = True
        return
    if action.kind == "stop":
        if turn.exec_audit and turn.exec_audit_calls:
            yield _exec_audit_event(turn.exec_audit_calls)
        if not hop_state.content_emitted:
            for frame in _no_answer_frames(turn.request_id, turn.workspace_id, NO_ANSWER_MESSAGE):
                yield frame
        else:
            yield _completion_finish_chunk("stop")
            yield b"data: [DONE]\n\n"
        hop_state.terminated = True
        return
    if action.kind == "synthesize":
        _arm_final_answer(turn.current_body, turn.repeat_guard, cited=action.cited)
        turn.finalizer_pending = True
        return
    if action.kind == "client":
        async for frame in _return_client_owned_calls(
            action.calls,
            turn.effective_tools,
            turn.workspace_id,
            turn.persona,
            turn.request_id,
            turn.hop,
            turn.hop_limit,
            turn.repeat_guard,
            turn.carry_tool_calls,
            turn.carry_results,
            turn.exec_audit,
            turn.exec_audit_calls,
            turn.download_lines,
            turn.successful_creation,
        ):
            yield frame
        hop_state.terminated = True
        return
    cell = turn.tool_wait_cell
    if cell is not None:
        cell["names"] = [
            str((tc.get("function") or {}).get("name", ""))
            for tc in action.calls
            if (tc.get("function") or {}).get("name")
        ]
    try:
        assistant_msg, dispatch_results = await _dispatch_hop_tool_calls(
            action.calls,
            turn.effective_tools,
            turn.workspace_id,
            turn.persona,
            turn.request_id,
            turn.hop,
            turn.hop_limit,
            turn.repeat_guard,
        )
    finally:
        if cell is not None:
            cell.clear()
    for frame in _apply_dispatched_tool_results(
        turn, hop_state, action, assistant_msg, dispatch_results
    ):
        yield frame


def _finish_stream_without_tools(
    turn: _StreamToolLoopState, finish_reason: str | None
) -> list[bytes]:
    """Emit terminal notices, carry/audit frames, finish chunk, and response-time metric."""
    out: list[bytes] = []
    if (
        turn.require_tool
        and turn.current_body.get("tools")
        and not turn.repeat_guard.grounded
        and turn.repeat_guard.grounding_retried
    ):
        out.append(_content_chunk(turn.request_id, turn.workspace_id, UNGROUNDED_NOTICE))
    if turn.exec_audit and turn.exec_audit_calls:
        out.append(_exec_audit_event(turn.exec_audit_calls))
    if carry := format_tool_result_carry(turn.carry_tool_calls, turn.carry_results):
        out.append(_content_chunk(turn.request_id, turn.workspace_id, f"\n\n{carry}"))
    if notice := take_truncation_notice():
        out.append(_content_chunk(turn.request_id, turn.workspace_id, f"\n\n{notice}"))
    out.append(_completion_finish_chunk(finish_reason or "stop"))
    out.append(b"data: [DONE]\n\n")
    if turn.start_time is not None:
        _record_response_time(turn.model, turn.workspace_id, time.monotonic() - turn.start_time)
    return out


async def _tool_loop_frames_impl(
    backend_url: str,
    body: dict[str, Any],
    workspace_id: str,
    model: str,
    persona: str,
    effective_tools: set[str],
    start_time: float | None = None,
    *,
    client_tools_only: bool = False,
    quote_filter: ComplianceQuotes | None = None,
    tool_wait_cell: dict[str, Any] | None = None,
) -> AsyncGenerator[bytes, None]:
    """Stream-and-tool-loop implementation (no semaphore ownership)."""
    turn = _init_stream_tool_loop(
        backend_url,
        body,
        workspace_id,
        model,
        persona,
        effective_tools,
        start_time,
        client_tools_only=client_tools_only,
        quote_filter=quote_filter,
    )
    turn.tool_wait_cell = tool_wait_cell
    while turn.hop < turn.hop_limit or turn.finalizer_pending:
        turn.hop += 1
        turn.finalizer_pending = False
        hop_state = _new_stream_hop_state(turn)
        for frame in _preamble_frames(turn):
            yield frame
        async with _closing_frames(_stream_hop_from_backend(turn, hop_state)) as hop_frames:
            async for frame in hop_frames:
                yield frame
        if hop_state.terminated:
            return
        for frame in await _finalize_hop_stream(turn, hop_state):
            yield frame
        if hop_state.retry_final:
            continue
        should_retry, held_to_yield = _maybe_retry_ungrounded_answer(turn, hop_state)
        for frame in held_to_yield:
            yield frame
        if should_retry:
            continue
        if hop_state.finish_reason != "tool_calls":
            for frame in _finish_stream_without_tools(turn, hop_state.finish_reason):
                yield frame
            return
        async for frame in _handle_hop_tool_calls(turn, hop_state):
            yield frame
        if hop_state.terminated:
            return


async def _stream_with_preamble(
    url: str,
    body: dict[str, Any],
    slot: RequestSlot,
    workspace_id: str = "unknown",
    model: str = "unknown",
    start_time: float | None = None,
) -> AsyncIterator[bytes]:
    """Streaming path without tools; emits preamble + owns the RequestSlot lifecycle.

    **The preamble is a UX fix.** Without it, OWUI shows a frozen
    input box for 10–30s while a cold model loads — entirely silent
    from the user's perspective. The preamble is a zero-content
    OpenAI role chunk that FastAPI flushes to the client before the
    backend connection is even opened. OWUI sees "stream started,
    role=assistant", shows the typing indicator, and the user knows
    something is happening. Actual content streams in normally once
    the model produces tokens.

    If ``_SHOW_ROUTING_STATUS=true`` (operator debug toggle), a
    second chunk shows ``⚡ workspace → model`` at the top of the
    response.

    **Slot ownership boundary.** ``slot.release()`` is called in
    ``finally:``, covering the preamble yields and every later exit.

    Args:
        url: Backend chat URL.
        body: Already-injected request body (Ollama options
            applied at the call site).
        slot: :class:`~portal.platform.inference.router.concurrency.RequestSlot`
            (detached from the handler). ``slot.release()`` called here.
        workspace_id, model: For logging and the
            ``x-portal-route`` header set by the caller.
        start_time: For elapsed-time metrics.

    Yields:
        SSE bytes — preamble role chunk, optional status chunk,
        then whatever ``_stream_from_backend_guarded`` produces.
    """
    ts = int(time.time())
    request_id = f"chatcmpl-p5-{ts}"

    def _make_chunk(delta: dict[str, Any]) -> bytes:
        """Serialise a single OpenAI-compatible SSE chunk."""
        payload = {
            "id": request_id,
            "object": "chat.completion.chunk",
            "created": ts,
            "model": workspace_id,
            "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
        }
        return f"data: {json.dumps(payload)}\n\n".encode()

    outcome = "interrupted"
    try:
        # Empty role chunk — starts Open WebUI typing indicator with zero latency.
        yield _make_chunk({"role": "assistant", "content": ""})

        # Optional routing annotation — shows workspace + model at top of response.
        if _SHOW_ROUTING_STATUS:
            ws_name = WORKSPACES.get(workspace_id, {}).get("name", workspace_id)
            yield _make_chunk({"content": f"`⚡ {ws_name} → {model}`\n\n"})

        async with _closing_frames(
            _stream_from_backend_guarded(
                url,
                body,
                workspace_id=workspace_id,
                model=model,
                start_time=start_time,
                request_id=request_id,
            )
        ) as frames:
            async for chunk in frames:
                yield chunk
        outcome = "complete"
    except Exception:
        outcome = "error"
        raise
    finally:
        trace_note(outcome=outcome)
        trace_span("stream.finished", outcome=outcome)
        slot.release()
        finalize_trace()


async def _stream_from_backend_guarded(
    url: str,
    body: dict[str, Any],
    workspace_id: str = "unknown",
    model: str = "unknown",
    start_time: float | None = None,
    _capacity_retried: bool = False,
    *,
    request_id: str = "",
) -> AsyncIterator[bytes]:
    """The backend stream, closed with the usage frame the client asked for."""
    engine_open: dict[str, bool] = {}
    rid = request_id or f"chatcmpl-p5-{int(time.time())}"
    frames = _with_closing_usage(
        _stream_from_backend_guarded_impl(
            url,
            body,
            workspace_id,
            model,
            start_time,
            _capacity_retried,
            engine_open=engine_open,
        ),
        body,
    )
    async with _closing_frames(
        _with_stream_heartbeats(
            frames,
            engine_open_of=lambda: bool(engine_open.get("open")),
            request_id=rid,
            workspace_id=workspace_id,
        )
    ) as beat_frames:
        async for frame in beat_frames:
            yield frame


async def _require_backend_done(lines: AsyncIterator[str]) -> AsyncIterator[str]:
    """Raise when a backend closes its SSE stream without its terminal marker."""
    done = False
    async for line in lines:
        done = done or (line.startswith("data:") and line[5:].strip() == "[DONE]")
        yield line
    if not done:
        raise httpx.RemoteProtocolError("backend SSE ended before [DONE]")


async def _with_stream_heartbeats(
    frames: AsyncIterator[bytes],
    notice: bytes = b": waiting for model capacity\n\n",
    *,
    tool_of: Callable[[], str] = lambda: "",
    engine_open_of: Callable[[], bool] = lambda: False,
    request_id: str = "",
    workspace_id: str = "",
) -> AsyncIterator[bytes]:
    """Keep a queued stream open with SSE comments while its next frame is pending; on a silent wait emits one reasoning_content progress delta per minute (tool name, or model-working while the engine request is open) -- wire-only, never answer, later-hop context, or stored receipt."""
    iterator = frames.__aiter__()
    ctx = contextvars.copy_context()
    task: asyncio.Task[bytes] | None = None
    beats = 0
    live = _stream_heartbeats_total.labels(workspace=workspace_id or "unknown")

    async def next_frame() -> bytes:
        return await iterator.__anext__()

    def _progress_frame(elapsed_s: int) -> bytes | None:
        """One reasoning_content progress line for a silent wait, else None."""
        if not request_id:
            return None
        name = tool_of()
        if name:
            return _reasoning_chunk(
                request_id, workspace_id, f"\n\nStill working on {name} ({elapsed_s}s)."
            )
        if engine_open_of():
            return _reasoning_chunk(request_id, workspace_id, f"\n\nStill working ({elapsed_s}s).")
        return None

    try:
        while True:
            task = asyncio.create_task(next_frame(), context=ctx)
            while not task.done():
                done, _ = await asyncio.wait({task}, timeout=_STREAM_HEARTBEAT_S)
                if not done:
                    beats += 1
                    live.inc()
                    yield notice
                    if beats % _PROGRESS_EVERY_BEATS == 0:
                        frame = _progress_frame(beats * int(_STREAM_HEARTBEAT_S))
                        if frame is not None:
                            live.inc()
                            yield frame
            try:
                frame = task.result()
            except StopAsyncIteration:
                return
            beats = 0
            live.inc()
            yield frame
    finally:
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                await task
        elif task is not None and not task.cancelled():
            with contextlib.suppress(Exception):
                task.exception()  # mark retrieved (GeneratorExit may skip result())
        close = getattr(iterator, "aclose", None)
        if close is not None:
            await asyncio.create_task(close(), context=ctx)


class _StatusRefusalError(Exception):
    """A non-200 engine response raised out of the stream context so its lease is released."""

    def __init__(self, status: int, body: bytes) -> None:
        super().__init__(status)
        self.status = status
        self.body = body


class _InBandRefusalError(Exception):
    """An error object written in a 200 stream, raised out so its lease is released."""

    def __init__(self, detail: str, line: str = "") -> None:
        super().__init__(detail)
        self.detail = detail
        self.line = line


async def _stream_refusal_action(
    url: str, model: str, status: int | None, detail: str, workspace_id: str
) -> str | None:
    """Classify a stream refusal and wait/free when that can cure it."""
    engine = _backend_type_for_url(url)
    decision = await classify_refusal(
        None, model, status, detail, workspace_id=workspace_id, engine=engine
    )
    log_decision(
        decision.kind,
        decision.evidence,
        workspace_id=workspace_id,
        engine=engine,
        model=model,
        status=status,
    )
    if decision.kind == "transient_contention":
        waited = await wait_engine_idle(engine, model, workspace_id=workspace_id)
        logger.info(
            "stream refusal contention on %s (workspace=%s model=%s waited=%s); retrying primary",
            url,
            workspace_id,
            model,
            waited,
        )
        return "retry"
    if decision.kind == "capacity_freeable":
        if freed := await free_idle_residents():
            logger.info(
                "oMLX capacity refusal on %s (workspace=%s); freed Ollama %s, retrying",
                url,
                workspace_id,
                freed,
            )
            return "retry"
    return None


async def _stream_from_backend_guarded_impl(
    url: str,
    body: dict[str, Any],
    workspace_id: str = "unknown",
    model: str = "unknown",
    start_time: float | None = None,
    _capacity_retried: bool = False,
    *,
    engine_open: dict[str, bool] | None = None,
) -> AsyncIterator[bytes]:
    """Stream from backend; pass-through OpenAI SSE; record metrics.

    The lowest-level streaming function. Connects to ``url``,
    streams the response, yields bytes for OWUI. Handles two
    cases:

    * **OpenAI SSE** (Ollama ``/v1/``, vLLM, etc.):
      ``data: {...}`` lines, mostly pass-through.
    * **Failure** (connect error, HTTP non-200): an HTTP status becomes the
      explicit ``data: {"error": "...", "status": N}`` envelope. A timeout or
      connection error is the same envelope while a fallback wrapper is driving
      the stream (so it cascades); standalone, it ends with
      ``_error_terminal_frames`` (content, one finish chunk, one ``[DONE]``).

    **Line-based fast-path checks** replace the old byte-chunk
    scanning. Each line from ``aiter_lines()`` (which yields ``str``
    per the httpx contract) is checked with fast substring ops
    (``'"done"'``, ``'"reasoning"'``). Only successful matches pay
    the decode-parse cost. Steady-state cost per line is a couple
    of substring checks.

    Args:
        url: Backend chat URL.
        body: Request body; pass-through to the backend.
        workspace_id, model: For logging and metrics.
        start_time: For elapsed-time metrics; ``None`` skips
            response-time recording.

    Yields:
        SSE bytes for OWUI consumption.
    """
    try:
        await fit_context(
            body, workspace_id=workspace_id, model=model, engine=_backend_type_for_url(url)
        )
    except ContextOverflowError as _exc:
        for _f in _context_overflow_frames(workspace_id, _exc):
            yield _f
        return
    from portal.platform.inference.router.power import _record_model_request, _record_usage

    if _http_client is None:
        logger.error("HTTP client not initialised — yielding error chunk")
        for _f in _stream_error_frames(
            f"chatcmpl-{workspace_id}", workspace_id, "Pipeline not ready"
        ):
            yield _f
        return
    _answer_emitted = False
    _tool_calls_emitted = False
    _reasoning_seen = False
    _completion_tokens_seen = 0
    _usage_chunk: bytes | None = None
    _finish_reason: str | None = None
    _think_filter = ThinkTagFilter()
    _attack_filter = AttackIdFilter()
    _line_guard = LineRepetitionGuard()
    _thinking_allowed = _thinking_enabled(body)
    _timing_measurement = StreamMeasurement()
    try:
        _usage_recorded = False  # guard: only record TPS once per request
        trace_capture(backend_request=body)
        note_stream_engine(url, str(body.get("model") or model))
        if engine_open is not None:
            engine_open["open"] = True
        async with _http_client.stream(
            "POST",
            url,
            json=engine_wire_body(body),
            **workspace_request_kwargs(_http_client, workspace_id),
        ) as resp:
            if resp.status_code != 200:
                raise _StatusRefusalError(resp.status_code, await resp.aread())
            async for line in _require_backend_done(resp.aiter_lines()):
                if not line:
                    continue
                _in_band = _in_band_backend_error(line)
                if _in_band is not None:
                    raise _InBandRefusalError(_in_band)
                if line.startswith("data:") and line[5:].strip() == "[DONE]":
                    # The router owns the terminal sequence so it can classify
                    # an empty/reasoning-only turn before finish and [DONE].
                    break
                # Fast-path: detect Ollama native "done" chunk (has eval_count/eval_duration)
                if '"done"' in line and line.startswith("data:") and line != "data: [DONE]":
                    payload = line[5:].strip()
                    if payload and not _usage_recorded:
                        try:
                            usage_data = json.loads(payload)
                            elapsed = (
                                (time.monotonic() - start_time) if start_time is not None else None
                            )
                            _record_usage(
                                model=usage_data.get("model", model),
                                workspace=workspace_id,
                                data=usage_data,
                                elapsed_seconds=elapsed,
                                **usage_metric_kwargs(usage_data, _timing_measurement.result()),
                            )
                            _usage_recorded = True
                        except Exception:
                            logger.debug("Could not parse usage payload from stream")
                # OpenAI usage chunk from Ollama stream_options.include_usage=true:
                # Ollama sends a final data:{...,"usage":{"prompt_tokens":X,"completion_tokens":Y}}
                # chunk before [DONE]. Detect by "completion_tokens" in the line so we parse
                # it once and record TPS for every streaming request (not just the 13% that
                # happen to return Ollama native format with eval_count/eval_duration).
                elif (
                    '"completion_tokens"' in line
                    and line.startswith("data:")
                    and not _usage_recorded
                ):
                    payload = line[5:].strip()
                    if payload:
                        try:
                            usage_data = json.loads(payload)
                            elapsed = (
                                (time.monotonic() - start_time) if start_time is not None else None
                            )
                            _record_usage(
                                model=model,
                                workspace=workspace_id,
                                data=usage_data,
                                elapsed_seconds=elapsed,
                                **usage_metric_kwargs(usage_data, _timing_measurement.result()),
                            )
                            _usage_recorded = True
                            _completion_tokens_seen = usage_data.get("completion_tokens", 0) or 0
                        except Exception:
                            logger.debug("Could not parse OpenAI usage chunk from stream")
                if line.startswith("data:"):
                    try:
                        frame = json.loads(line[5:].strip())
                    except (json.JSONDecodeError, TypeError):
                        yield (line + "\n\n").encode()
                        continue
                    choices = frame.get("choices") or []
                    if choices:
                        choice = choices[0]
                        delta = choice.get("delta") or {}
                        _reasoning_seen = _reasoning_seen or any(
                            delta.get(name)
                            for name in ("reasoning", "reasoning_content", "thinking")
                        )
                        _tool_calls_emitted = _tool_calls_emitted or bool(delta.get("tool_calls"))
                        finish = choice.get("finish_reason")
                        if finish:
                            _finish_reason = str(finish)
                            if not delta and _usage_chunk is None:
                                _usage_chunk = _requested_usage_chunk(body, frame)
                        clean_choice = dict(choice)
                        clean_choice["finish_reason"] = None
                        clean_frame = dict(frame, choices=[clean_choice])
                        rewritten, emitted, _skip, visible, _inline = _apply_reasoning_rewrite(
                            line,
                            delta,
                            clean_choice,
                            clean_frame,
                            _thinking_allowed,
                            _think_filter,
                            _attack_filter,
                        )
                        _reasoning_seen = _reasoning_seen or bool(_inline)
                        _timing_measurement.observe(
                            frame,
                            visible_content=visible,
                            content_override=isinstance(delta.get("content"), str),
                            inline_reasoning=(
                                isinstance(delta.get("content"), str)
                                and visible != delta.get("content")
                            ),
                        )
                        _answer_emitted = _answer_emitted or emitted
                        if isinstance(visible, str) and visible and _line_guard.feed(visible):
                            for _f in _repetition_stop_frames(
                                f"chatcmpl-{workspace_id}", workspace_id, _line_guard
                            ):
                                yield _f
                            return
                        if rewritten is not None:
                            yield rewritten
                        elif finish:
                            # Finish is emitted once after terminal answer
                            # classification, never before a recovered error.
                            if delta:
                                yield f"data: {json.dumps(clean_frame)}\n\n".encode()
                        else:
                            yield (line + "\n\n").encode()
                        continue
                    _timing_measurement.observe(frame)
                    yield (line + "\n\n").encode()
                    continue
                yield (line + "\n\n").encode()

            if not _usage_recorded:
                # Served the turn without a usage frame: still one request for this model.
                _record_model_request(model, workspace_id)
            trace_note(
                portal_timings=add_model_turn(
                    _timing_measurement.engine_data,
                    _timing_measurement.result(),
                )
            )
            tail = _think_filter.feed("", final=True)
            tail = _attack_filter.feed(tail or "", final=True)
            for frame in _tail_reasoning_frames(
                _think_filter, f"chatcmpl-{workspace_id}", workspace_id, _thinking_allowed
            ):
                yield frame
            if tail:
                yield _content_chunk(f"chatcmpl-{workspace_id}", workspace_id, tail)
                _answer_emitted = _answer_emitted or bool(tail.strip())
            token_limited = _finish_reason == "length"
            if not _answer_emitted and not _tool_calls_emitted and not token_limited:
                reasoning_only = _reasoning_seen or _think_filter.removed
                _record_error(
                    workspace_id, "reasoning_only" if reasoning_only else "empty_completion"
                )
                logger.warning(
                    "Backend %s completed without answer content (workspace=%s, model=%s, "
                    "reasoning_only=%s, completion_tokens=%d, finish_reason=%s).",
                    url,
                    workspace_id,
                    model,
                    reasoning_only,
                    _completion_tokens_seen,
                    _finish_reason,
                )
                yield _content_chunk(f"chatcmpl-{workspace_id}", workspace_id, NO_ANSWER_MESSAGE)
                _finish_reason = "length" if reasoning_only else "stop"
            if token_limited:
                notice = f"\n\n{TOKEN_LIMIT_NOTICE}" if _answer_emitted else TOKEN_LIMIT_NOTICE
                yield _content_chunk(f"chatcmpl-{workspace_id}", workspace_id, notice)
            if notice := take_truncation_notice():
                yield _content_chunk(f"chatcmpl-{workspace_id}", workspace_id, f"\n\n{notice}")
            yield _completion_finish_chunk(
                _finish_reason or ("tool_calls" if _tool_calls_emitted else "stop")
            )
            if _usage_chunk is not None:
                yield _usage_chunk
            yield b"data: [DONE]\n\n"
        clear_stream_engine()
    except _StatusRefusalError as refusal:
        if not _capacity_retried:
            action = await _stream_refusal_action(
                url,
                model,
                refusal.status,
                backend_error_detail(refusal.body),
                workspace_id,
            )
            if action == "retry":
                async with _closing_frames(
                    _stream_from_backend_guarded(
                        url,
                        body,
                        workspace_id=workspace_id,
                        model=model,
                        start_time=None,
                        _capacity_retried=True,
                    )
                ) as retry_frames:
                    async for _f in retry_frames:
                        yield _f
                return
        logger.error(
            "Backend %s returned HTTP %d: %s",
            url,
            refusal.status,
            refusal.body[:200].decode(errors="replace"),
        )
        _record_error(workspace_id, f"backend_http_{refusal.status}")
        for _f in await _backend_error_ending(
            refusal.status, refusal.body, f"chatcmpl-{workspace_id}", workspace_id, body
        ):
            yield _f
    except _InBandRefusalError as refusal:
        _output_seen = bool(_answer_emitted or _tool_calls_emitted or _reasoning_seen)
        if not _output_seen and not _capacity_retried:
            action = await _stream_refusal_action(url, model, None, refusal.detail, workspace_id)
            if action == "retry":
                async with _closing_frames(
                    _stream_from_backend_guarded(
                        url,
                        body,
                        workspace_id=workspace_id,
                        model=model,
                        start_time=None,
                        _capacity_retried=True,
                    )
                ) as retry_frames:
                    async for _f in retry_frames:
                        yield _f
                return
        for _frame in _in_band_error_frames(
            f"chatcmpl-{workspace_id}", workspace_id, model, refusal.detail
        ):
            yield _frame
    except httpx.TimeoutException as _timeout:
        logger.warning(
            "Backend %s timed out during stream [%s] (workspace=%s) — probing engine state",
            url,
            type(_timeout).__name__,
            workspace_id,
        )
        from portal.platform.inference.router.backend_introspect import (
            model_still_running as _msr,
        )

        _still_running = await _msr(url, timeout_s=5.0)
        if _still_running:
            logger.warning(
                "Backend %s: a model remains loaded after stream timeout (workspace=%s)",
                url,
                workspace_id,
            )
            _frames = _stream_error_frames(
                f"chatcmpl-{workspace_id}",
                workspace_id,
                "Response timed out — model may still be generating. Please retry.",
            )
        else:
            logger.warning(
                "Backend %s: no loaded model after timeout — backend may be down (workspace=%s)",
                url,
                workspace_id,
            )
            _record_error(workspace_id, "stream_timeout")
            _frames = _stream_error_frames(
                f"chatcmpl-{workspace_id}",
                workspace_id,
                "Backend timed out and no model is loaded. Please retry.",
            )
        for _f in _frames:
            yield _f
    except Exception as e:
        logger.error("Stream error from %s: %s", url, e)
        _record_error(workspace_id, "stream_error")
        for _f in _stream_error_frames(
            f"chatcmpl-{workspace_id}",
            workspace_id,
            "Backend connection error — check server logs",
        ):
            yield _f
    finally:
        if engine_open is not None:
            engine_open.pop("open", None)
        if start_time is not None:
            _record_response_time(model, workspace_id, time.monotonic() - start_time)


def _collect_text(chunk: bytes, parts: list[str]) -> None:
    """Extract content delta from an SSE chunk and append to parts list."""
    if chunk.startswith(b"data:"):
        try:
            obj = json.loads(chunk[5:].strip())
            for choice in obj.get("choices", []):
                text = choice.get("delta", {}).get("content") or ""
                if text:
                    parts.append(text)
        except Exception:
            logger.debug("Skipping malformed SSE chunk in _collect_text", exc_info=True)


class _HopStream:
    """One chain hop: what reached the client, its text, and its error envelope."""

    __slots__ = ("error", "parts", "started")

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.error: bytes | None = None
        self.started = False


async def _hop_frames(
    stream: AsyncIterator[bytes], hop: _HopStream, *, hold_done: bool
) -> AsyncIterator[bytes]:
    """Forward one hop's frames; intermediate finish, ``[DONE]`` and errors belong to the chain."""
    _token = _CASCADE_ERRORS.set(True)
    try:
        async with _closing_frames(stream) as hop_stream:
            async for chunk in hop_stream:
                if hop.error is not None:
                    continue
                if _stream_error(chunk) is not None:
                    hop.error = chunk
                    continue
                if hold_done and chunk == _DONE:
                    continue
                if hold_done and _chunk_has_finish_reason(chunk):
                    continue
                if not hop.started and _chunk_has_output(chunk):
                    hop.started = True
                _collect_text(chunk, hop.parts)
                yield chunk
    finally:
        _CASCADE_ERRORS.reset(_token)


async def _hop_stop_frames(
    hop: _HopStream,
    *,
    cascade_to_candidates: bool,
    request_id: str,
    workspace_id: str,
) -> list[bytes]:
    """End a failed hop; an intermediate hop cannot supply empty context downstream."""
    if hop.error is None:
        return []
    if cascade_to_candidates and not hop.started:
        return [hop.error]
    message = _stream_error_detail(hop.error)
    if not no_answer.chat_ui():
        no_answer.record_api(workspace_id, [message], path="streaming")
        return _error_terminal_frames(request_id, workspace_id, message)
    text = await no_answer.chat_reply(
        workspace_id, no_answer.workspace_model(workspace_id), [message], path="streaming"
    )
    return _no_answer_frames(request_id, workspace_id, text)


async def _stream_with_chain(
    url: str,
    body: dict[str, Any],
    slot: RequestSlot,
    workspace_id: str = "unknown",
    primary_model: str = "unknown",
    chain: list[dict[str, Any]] | None = None,
    start_time: float | None = None,
    persona: str = "unknown",
    primary_tools: set[str] | None = None,
) -> AsyncIterator[bytes]:
    """Multi-hop purple-team chain: primary model followed by any number of follow-on hops.

    A hop that fails before writing output is a candidate, not the end: the next hop
    runs, and only the last one left ends the stream with the error.

    ``primary_tools`` runs hop 0 through the tool loop — a tool-using chain
    workspace (auto-security::purpleteam-exec) used to take the plain tool-loop
    branch in streaming and silently skip every follow-on hop, while the
    non-streaming path ran them.

    Hop 0 is the primary model using ``body`` as-is (system_prompt_append already
    applied by the router). Each subsequent hop is driven by an entry in ``chain``:

        model         — Ollama model ID for this hop
        label         — Markdown string emitted as the visual separator before this hop
        system        — Full system prompt for this hop
        user_template — User message with {hop_0}, {hop_1}, … placeholders referencing
                        prior hops' collected text. Defaults to "{hop_0}".

    All hops' [DONE] tokens are suppressed until the final hop, which closes the SSE
    connection naturally. The slot is held across all hops and released in finally.

    Example chain for auto-purpleteam-deep (4 hops):
        [
          {model: blue_model,   label: "🔵 BLUE TEAM ...",    system: "...", user_template: "{hop_0}"},
          {model: coder_model,  label: "🛡️ DETECTION ...",    system: "...", user_template: "RED:\n{hop_0}\nBLUE:\n{hop_1}"},
          {model: reason_model, label: "📋 IR PLAYBOOK ...",  system: "...", user_template: "RED:\n{hop_0}\nBLUE:\n{hop_1}\nDETECT:\n{hop_2}"},
        ]
    """
    _chain = chain or []
    ts = int(time.time())
    request_id = f"chatcmpl-p5-{ts}"

    def _make_chunk(delta: dict[str, Any], *, chain_label: bool = False) -> bytes:
        payload: dict[str, Any] = {
            "id": request_id,
            "object": "chat.completion.chunk",
            "created": ts,
            "model": workspace_id,
            "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
        }
        if chain_label:
            payload["portal_chain_label"] = True
        return f"data: {json.dumps(payload)}\n\n".encode()

    # collected[i] holds the joined text output of hop i
    collected: list[str] = []
    outcome = "interrupted"
    _cascade_to_candidates = _CASCADE_ERRORS.get()
    try:
        yield _make_chunk({"role": "assistant", "content": ""})

        if _SHOW_ROUTING_STATUS:
            ws_name = WORKSPACES.get(workspace_id, {}).get("name", workspace_id)
            hop_models = [primary_model] + [h["model"] for h in _chain]
            chain_label = " ⟶ ".join(hop_models)
            yield _make_chunk({"content": f"`⚡ {ws_name} → {chain_label}`\n\n"})

        # ── Hop 0: primary model (uses body as-is) ───────────────────────────
        has_more = bool(_chain)
        hop0 = _HopStream()
        hop0_stream = (
            _stream_with_tool_loop_impl(
                url, body, workspace_id, primary_model, persona, primary_tools, start_time
            )
            if primary_tools
            else _stream_from_backend_guarded(
                url, body, workspace_id=workspace_id, model=primary_model, start_time=start_time
            )
        )
        async for chunk in _hop_frames(hop0_stream, hop0, hold_done=has_more):
            yield chunk
        collected.append("".join(hop0.parts))
        _stop = await _hop_stop_frames(
            hop0,
            cascade_to_candidates=_cascade_to_candidates,
            request_id=request_id,
            workspace_id=workspace_id,
        )
        if _stop:
            for _f in _stop:
                yield _f
            outcome = "error"
            return

        # ── Hops 1..N ────────────────────────────────────────────────────────
        previous_failed = hop0.error is not None
        for hop_idx, hop_cfg in enumerate(_chain):
            prior_text = collected[-1]
            if not prior_text and not previous_failed:
                # previous hop produced nothing — abort chain, emit [DONE]
                yield b"data: [DONE]\n\n"
                outcome = "complete"
                return

            hop_model = hop_cfg["model"]
            label = hop_cfg.get("label", "")
            system_prompt = hop_cfg.get("system", "")
            user_tmpl = hop_cfg.get("user_template", "{hop_0}")

            # Format user message using all collected outputs so far
            context_vars = {f"hop_{i}": collected[i] for i in range(len(collected))}
            try:
                user_content = user_tmpl.format(**context_vars)
            except KeyError:
                user_content = prior_text  # safe fallback

            if label:
                yield _make_chunk({"content": f"\n\n---\n\n{label}\n\n"}, chain_label=True)

            hop_tools: list[str] = hop_cfg.get("tools") or []
            is_last_hop = hop_idx == len(_chain) - 1
            hop = _HopStream()

            if hop_tools:
                # Tool-enabled hop — build body without stripping tools, then
                # inject the hop's own tool schema and route through the tool loop.
                from portal.platform.inference.tool_registry import tool_registry  # noqa: PLC0415

                await tool_registry.refresh()
                tools_array = tool_registry.get_openai_tools(hop_tools)
                hop_body = {
                    **{k: v for k, v in body.items() if k not in ("tools", "tool_choice")},
                    "model": hop_model,
                    "stream": True,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                }
                if tools_array:
                    hop_body["tools"] = tools_array
                    hop_body["tool_choice"] = "auto"
                    logger.info(
                        "Chain hop %d tool-loop: workspace=%s model=%s tools=%d",
                        hop_idx + 1,
                        workspace_id,
                        hop_model,
                        len(tools_array),
                    )
                    hop_url, hop_body = resolve_hop_target(workspace_id, hop_model, url, hop_body)
                    async for chunk in _hop_frames(
                        _stream_with_tool_loop_impl(
                            backend_url=hop_url,
                            body=hop_body,
                            workspace_id=workspace_id,
                            model=hop_model,
                            persona=persona,
                            effective_tools=set(hop_tools),
                            start_time=None,
                        ),
                        hop,
                        hold_done=not is_last_hop,
                    ):
                        yield chunk
                else:
                    # Tool registry returned nothing — fall through to no-tools path
                    logger.warning(
                        "Chain hop %d: tools=%s resolved to empty list, falling back to no-tools",
                        hop_idx + 1,
                        hop_tools,
                    )
                    hop_tools = []

            if not hop_tools:
                # No-tools path (original behaviour)
                hop_body = {
                    k: v
                    for k, v in {
                        **body,
                        "model": hop_model,
                        "stream": True,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_content},
                        ],
                        "tools": None,
                        "tool_choice": None,
                    }.items()
                    if v is not None
                }
                hop_url, hop_body = resolve_hop_target(workspace_id, hop_model, url, hop_body)
                async for chunk in _hop_frames(
                    _stream_from_backend_guarded(
                        hop_url,
                        hop_body,
                        workspace_id=workspace_id,
                        model=hop_model,
                        start_time=None,
                    ),
                    hop,
                    hold_done=not is_last_hop,
                ):
                    yield chunk

            collected.append("".join(hop.parts))
            _stop = await _hop_stop_frames(
                hop,
                cascade_to_candidates=_cascade_to_candidates,
                request_id=request_id,
                workspace_id=workspace_id,
            )
            if _stop:
                for _f in _stop:
                    yield _f
                outcome = "error"
                return
            previous_failed = hop.error is not None

        outcome = "complete"
    except Exception:
        outcome = "error"
        raise
    finally:
        trace_note(outcome=outcome)
        trace_span("stream.finished", outcome=outcome)
        slot.release()
        finalize_trace()


# ── Legacy two/three-hop shim (kept for any callers outside this module) ──────


async def _stream_with_secondary_chain(
    url: str,
    body: dict[str, Any],
    slot: RequestSlot,
    workspace_id: str = "unknown",
    model: str = "unknown",
    secondary_model: str = "",
    tertiary_model: str = "",
    start_time: float | None = None,
) -> AsyncIterator[bytes]:
    """Legacy shim — delegates to _stream_with_chain. Do not add new callers."""
    _BLUE = (
        "You are a defensive security analyst. A red team operator has described an attack "
        "technique or scenario. Provide blue team analysis covering:\n"
        "- Detection opportunities and log sources to monitor\n"
        "- IOC signatures and behavioral indicators\n"
        "- MITRE ATT&CK mitigations and D3FEND countermeasures\n"
        "- Prioritized hardening recommendations\n"
        "Be specific and actionable."
    )
    _DETECT = (
        "You are a detection engineer. A purple team exercise has completed. "
        "Generate ready-to-deploy detection artifacts. Output ONLY the detection content.\n\n"
        "1. Sigma rule(s) (YAML) — one per primary technique.\n"
        "2. Wazuh custom rule(s) (XML) with <description>, <group>, <mitre> tags.\n"
        "3. Hunting query (SPL or KQL — label which platform).\n"
        "4. Atomic test command (optional) to validate the detection fires in a lab."
    )
    chain: list[dict[str, Any]] = []
    if secondary_model:
        chain.append(
            {
                "model": secondary_model,
                "label": "🔵 **BLUE TEAM ANALYSIS** *(Foundation-Sec-8B-Reasoning)*",
                "system": _BLUE,
                "user_template": "Analyze the following attack scenario for defensive detection and response:\n\n{hop_0}",
            }
        )
    if tertiary_model:
        chain.append(
            {
                "model": tertiary_model,
                "label": "🛡️ **DETECTION ENGINEERING** *(Qwen3-Coder)*",
                "system": _DETECT,
                "user_template": "## RED TEAM OUTPUT\n\n{hop_0}\n\n## BLUE TEAM ANALYSIS\n\n{hop_1}\n\nGenerate detection artifacts for the above.",
            }
        )
    async for chunk in _stream_with_chain(
        url,
        body,
        slot,
        workspace_id=workspace_id,
        primary_model=model,
        chain=chain,
        start_time=start_time,
    ):
        yield chunk


# ── Streaming dispatch helpers (decomposed from handlers.chat_completions) ────


def _prioritize_hinted_backend(candidates: list[Any], model_hint: str) -> list[Any]:
    """Move the first backend able to serve ``model_hint`` to the front.

    Workspace group priority remains the default. A concrete model hint is
    more specific, though, and streaming previously substituted the first
    backend's default model even when a later eligible backend contained the
    requested one. Non-streaming already skips candidates that cannot satisfy
    the hint; this gives streaming the same served-model behavior.

    Uses ``resolve_model`` rather than a plain ``in candidate.models`` check
    so a backend that serves the hint under an aliased native id (e.g. the
    oMLX entry translating a GGUF hint to its own model directory name)
    still matches — a bare membership check would always skip it in favor
    of the Ollama backend that carries the literal hint string.
    """
    if not model_hint:
        return candidates
    for index, candidate in enumerate(candidates):
        if candidate.resolve_model(model_hint) is not None:
            if index == 0:
                return candidates
            return [candidate, *candidates[:index], *candidates[index + 1 :]]
    return candidates


def _select_streaming_backend(
    workspace_id: str,
    candidates: list[Any],
) -> tuple[Any, str, str, list[dict[str, Any]], str, str]:
    """Pick the streaming backend + target model for a workspace.

    Reads the workspace's ``model_hint`` / ``chain`` / ``secondary_model`` /
    ``tertiary_model`` config, reorders candidates so the first can serve the
    hint, resolves the target model (translating aliases), and returns
    ``(backend, target_model, model_hint, chain, secondary_model,
    tertiary_model)``.
    """
    ws_cfg = WORKSPACES.get(workspace_id, {})
    model_hint = ws_cfg.get("model_hint", "")
    _chain = ws_cfg.get("chain") or []
    _secondary_model = ws_cfg.get("secondary_model", "")
    _tertiary_model = ws_cfg.get("tertiary_model", "")

    # Streaming: prefer the eligible backend that can actually serve the
    # requested model hint. If the stream yields an error chunk early, fall
    # back to non-streaming with the reordered remaining candidates.
    candidates = _prioritize_hinted_backend(candidates, model_hint)
    backend = candidates[0]

    # Pick target model from the workspace's model_hint, translating
    # through the backend's aliases (e.g. GGUF hint -> oMLX native id)
    # when the hint isn't served under its literal name.
    if model_hint:
        resolved_hint = backend.resolve_model(model_hint)
        if resolved_hint is not None:
            target_model = resolved_hint
        else:
            if not backend.models:
                logger.warning(
                    "Backend %s has empty models list — cannot fall back. Skipping.",
                    backend.id,
                )
                raise HTTPException(
                    502,
                    f"Backend {backend.id} has an empty models list — fix config/backends.yaml",
                )
            target_model = backend.models[0]
            logger.warning(
                "model_hint %r not in backend %s models — falling back to %r. "
                "Add it to config/backends.yaml or correct the hint in WORKSPACES.",
                model_hint,
                backend.id,
                target_model,
            )
            _hint_fallback_total.labels(
                workspace=workspace_id,
                hinted=model_hint,
                served=target_model,
                path="streaming",
            ).inc()
            note_hint_mismatch(
                workspace=workspace_id,
                hinted=model_hint,
                served=target_model,
                backend=backend.id,
                path="streaming",
            )
    else:
        if not backend.models:
            logger.warning(
                "Backend %s has empty models list — cannot resolve. Skipping.",
                backend.id,
            )
            raise HTTPException(
                502, f"Backend {backend.id} has an empty models list — fix config/backends.yaml"
            )
        _literal_model = backend.resolve_model(workspace_id)
        target_model = _literal_model if _literal_model is not None else backend.models[0]

    logger.info(
        "Stream routing: workspace=%s backend=%s model=%s (1/%d candidates)",
        workspace_id,
        backend.id,
        target_model,
        len(candidates),
    )

    return backend, target_model, model_hint, _chain, _secondary_model, _tertiary_model


def _validate_bite_max_hops(body: dict[str, Any]) -> None:
    value = body.get("portal_bite_max_hops")
    if "portal_bite_max_hops" in body and (
        isinstance(value, bool) or not isinstance(value, int) or value < 1
    ):
        raise HTTPException(
            status_code=400, detail="portal_bite_max_hops must be a positive integer"
        )


def _resolve_streaming_tool_scope(
    backend_body: dict[str, Any],
    target_model: str,
    workspace_id: str,
    persona: str,
) -> tuple[list[str], set[str] | None, bool, bool, bool]:
    """Resolve effective tools, bite allowlist, and whether tools may be offered."""
    effective_tools = resolve_bite_tool_pool(
        backend_body, persona, workspace_id, _PERSONA_MAP, WORKSPACES, _resolve_persona_tools
    )
    client_tools_only = bool(backend_body.pop("portal_client_tools_only", False))
    if client_tools_only or backend_body.get("tool_choice") == "none":
        effective_tools = []
    effective_tools = apply_eval_scope(backend_body, effective_tools)
    effective_tools, bite_allowlist = apply_bite_tool_scope(backend_body, effective_tools)
    backend_supports_tools = _model_supports_tools(target_model or "")
    if not backend_supports_tools:
        backend_body.pop("tools", None)
        backend_body.pop("tool_choice", None)
    portal_no_tools = bool(backend_body.pop("portal_no_tools", False))
    if portal_no_tools:
        backend_body.pop("tools", None)
        backend_body.pop("tool_choice", None)
        has_tools = False
    else:
        has_tools = backend_supports_tools and (
            bool(effective_tools)
            or (client_tools_only and bool(backend_body.get("tools")))
            or (bite_allowlist is not None and bool(backend_body.get("tools")))
        )
    if effective_tools and not backend_supports_tools:
        logger.info(
            "Tool-call: workspace=%s persona=%s model=%s does not declare "
            "supports_tools — falling back to text-only response (no tools "
            "attached). Set supports_tools=true in config/backends.yaml after "
            "verification via tests/portal5_persona_matrix.py --audit-tools.",
            workspace_id,
            persona,
            target_model,
        )
    return effective_tools, bite_allowlist, has_tools, portal_no_tools, client_tools_only


async def _build_streaming_request(
    body: dict[str, Any],
    backend: Any,
    target_model: str,
    workspace_id: str,
    persona: str,
) -> tuple[dict[str, Any], list[str], bool, bool]:
    """Assemble the backend request body for the streaming path."""
    _validate_bite_max_hops(body)
    backend_body = {**body, "model": target_model}
    if backend.type == "ollama":
        backend_body = _inject_ollama_options(backend_body, workspace_id)
    elif backend.type == "omlx":
        backend_body = _inject_omlx_options(backend_body, workspace_id)

    persona_data: PersonaSpec | dict[str, Any] = _PERSONA_MAP.get(persona, {})
    effective_tools, _bite_allowlist, _has_tools, _portal_no_tools, _client_tools_only = (
        _resolve_streaming_tool_scope(backend_body, target_model, workspace_id, persona)
    )
    if _has_tools and _client_tools_only:
        backend_body["tool_choice"] = backend_body.get("tool_choice") or "auto"
    elif _has_tools:
        # Narrowed schema is passed to the model; effective_tools remains the dispatch whitelist.
        _has_tools = await attach_workspace_tools(
            backend_body,
            effective_tools,
            _bite_allowlist,
            workspace_id,
            persona,
            _resolve_persona_tool_choice(persona_data)
            or WORKSPACES.get(workspace_id, {}).get("tool_choice"),
            select_required_fn=_select_explicit_required_tools,
            log_prefix="Tool-call",
            allow_client_fallback=True,
        )

    if not _has_tools:
        backend_body.pop("portal_bite_max_hops", None)
    note_tools_exposed(backend_body)
    return backend_body, effective_tools, _has_tools, _portal_no_tools


def _select_stream_fn(
    backend: Any,
    backend_body: dict[str, Any],
    slot: RequestSlot,
    workspace_id: str,
    target_model: str,
    persona: str,
    effective_tools: list[str],
    start_time: float,
    chain: list[dict[str, Any]],
    secondary_model: str,
    tertiary_model: str,
    portal_no_tools: bool,
    has_tools: bool,
    *,
    client_tools_only: bool = False,
) -> AsyncIterator[bytes]:
    """Pick the streaming generator for the resolved backend/body.

    Chooses ``_stream_with_chain`` (multi-hop chain, unless theory mode; its
    first hop uses the tool loop when tools apply), ``_stream_with_tool_loop``
    (tools), ``_stream_with_secondary_chain``
    (legacy secondary/tertiary chain), else ``_stream_with_preamble``.
    Detaches the slot for the generator's lifetime.
    """
    if chain and not portal_no_tools:
        # Chain requires tool execution to be meaningful — skip in theory
        # mode (portal_no_tools) so exec models get a plain prose prompt
        # instead of hallucinating the entire multi-hop chain themselves.
        # Checked before has_tools: a tool-using chain runs its first hop
        # through the tool loop rather than dropping the chain.
        return _stream_with_chain(
            backend.chat_url,
            backend_body,
            slot.detach(),
            workspace_id=workspace_id,
            primary_model=target_model,
            chain=chain,
            start_time=start_time,
            persona=persona,
            primary_tools=set(effective_tools) if has_tools else None,
        )
    elif has_tools:
        return _stream_with_tool_loop(
            backend.chat_url,
            backend_body,
            slot.detach(),
            workspace_id,
            target_model,
            persona,
            set(effective_tools),
            start_time,
            client_tools_only=client_tools_only,
        )
    elif secondary_model:
        return _stream_with_secondary_chain(
            backend.chat_url,
            backend_body,
            slot.detach(),
            workspace_id=workspace_id,
            model=target_model,
            secondary_model=secondary_model,
            tertiary_model=tertiary_model,
            start_time=start_time,
        )
    else:
        return _stream_with_preamble(
            backend.chat_url,
            backend_body,
            slot.detach(),
            workspace_id=workspace_id,
            model=target_model,
            start_time=start_time,
        )


@contextlib.asynccontextmanager
async def _closing_frames(
    frames: AsyncIterator[bytes],
) -> AsyncIterator[AsyncIterator[bytes]]:
    try:
        yield frames
    finally:
        from portal.platform.inference.router.handlers import _close_async_iterator

        await _close_async_iterator(frames)


async def _with_room_for_omlx(
    backend: Any,
    body: dict[str, Any],
    frames: AsyncIterator[bytes],
    workspace_id: str = "",
) -> AsyncIterator[bytes]:
    """Free idle Ollama for a large oMLX prompt before the first frame.

    The non-streaming path does this before every attempt; a single-candidate stream used
    to skip it entirely, so its large prompt met the guard instead of avoiding it.
    A parallel seat served here drops its idle Ollama twin once the stream ends."""
    await make_room_for_omlx(backend, body)
    try:
        async with _closing_frames(frames):
            async for chunk in frames:
                yield chunk
    finally:
        await release_omlx_fallback(backend, workspace_id)


def _stream_failure_swallows(exc: BaseException) -> bool:
    """A tool-result refusal is a decision. The outer guard must speak it."""
    from portal.platform.inference.router.safety_guard import ToolResultGuardError

    if isinstance(exc, ToolResultGuardError):
        return False
    logger.warning("stream attempt failed before fallback: %s", type(exc).__name__)
    return True


def _stream_result_frames(result: Any, workspace_id: str, body: dict[str, Any]) -> list[bytes]:
    """Convert a non-streaming JSONResponse into SSE frames for a streamed fallback."""
    data = json.loads(_as_bytes(result.body))
    return list(
        _json_completion_to_sse(
            data,
            workspace_id,
            thinking_enabled=_thinking_enabled(body),
            include_usage=stream_usage_requested(body),
        )
    )


async def _stream_refusal_retry(
    backend: Any,
    target_model: str,
    error_buffer: bytes,
    workspace_id: str,
    waited_without_activity: bool,
) -> tuple[bool, bool]:
    """Classify a failed stream refusal; wait/retry contention or free idle memory once."""
    error_status = _stream_error(error_buffer)
    _detail = _stream_error_detail(error_buffer)
    _decision = await classify_refusal(
        backend,
        target_model,
        error_status,
        _detail,
        workspace_id=workspace_id,
    )
    log_decision(
        _decision.kind,
        _decision.evidence,
        workspace_id=workspace_id,
        engine=getattr(backend, "type", ""),
        model=target_model,
        status=error_status,
    )
    if _decision.kind == "transient_contention":
        _waited = await wait_engine_idle(backend, target_model, workspace_id=workspace_id)
        if not _waited and waited_without_activity:
            return False, waited_without_activity
        logger.info(
            "oMLX contention for workspace=%s model=%s (waited=%s); retrying primary",
            workspace_id,
            target_model,
            _waited,
        )
        return True, not _waited
    if _decision.kind == "capacity_freeable":
        if _freed := await free_idle_residents():
            logger.info(
                "oMLX capacity rejection for workspace=%s; freed Ollama %s, retrying oMLX",
                workspace_id,
                _freed,
            )
            return True, waited_without_activity
    return False, waited_without_activity


async def _retry_primary_after_blocked_stream_fallback(
    primary: Any,
    target_model: str,
    fb: Any,
    fb_model: str,
    evidence: str,
    error_status: int | None,
    workspace_id: str,
    body: dict[str, Any],
    fallback_body: dict[str, Any],
    start_time: float,
    persona: str,
) -> tuple[str, list[bytes] | None]:
    """Retry primary after a transient drain; if it still refuses, allow fallback."""
    await wait_engine_idle(primary, target_model, workspace_id=workspace_id)
    logger.info(
        "fallback %s:%s cannot fit beside primary %s; retrying primary instead (workspace=%s)",
        getattr(fb, "type", ""),
        fb_model,
        target_model,
        workspace_id,
    )
    try:
        result = await _try_non_streaming(
            primary,
            fallback_body,
            workspace_id,
            start_time,
            enforce_hint=True,
            persona=persona,
            tried=None,
            max_hops=_tool_hop_limit(workspace_id, MAX_TOOL_HOPS),
        )
    except BackendRequestError:
        result = None
    if result is None:
        log_decision(
            "fallback_allowed",
            f"primary retry refused after drain: {evidence}",
            workspace_id=workspace_id,
            engine=getattr(fb, "type", ""),
            model=fb_model,
            status=error_status,
        )
        return "try", None
    route_header = result.headers.get("x-portal-route", ";;")
    resolved_model = (
        route_header.split(";")[2] if len(route_header.split(";")) > 2 else target_model
    )
    await release_omlx_fallback(primary, workspace_id)
    _record_response_time(resolved_model, workspace_id, time.monotonic() - start_time)
    _record_persona(persona, resolved_model)
    return "served", _stream_result_frames(result, workspace_id, body)


async def _blocked_stream_fallback_retry(
    primary: Any,
    target_model: str,
    fb: Any,
    workspace_id: str,
    body: dict[str, Any],
    fallback_body: dict[str, Any],
    error_status: int | None,
    error_buffer: bytes | None,
    start_time: float,
    persona: str,
    primary_retried: bool,
) -> tuple[str, list[bytes] | None, bool]:
    """Block a fallback only for unretried transient contention; retry primary first."""
    primary_detail = _stream_error_detail(error_buffer) if error_buffer else ""
    if not _is_capacity_error(primary_detail):
        return "try", None, primary_retried
    decision = await classify_refusal(
        primary,
        target_model,
        error_status,
        primary_detail,
        workspace_id=workspace_id,
    )
    log_decision(
        "fallback_gate",
        f"{decision.kind} {decision.evidence}",
        workspace_id=workspace_id,
        engine=getattr(primary, "type", ""),
        model=target_model,
        status=error_status,
    )
    if decision.kind != "transient_contention" or primary_retried:
        return "try", None, primary_retried
    fb_model = candidate_model(fb, workspace_id)
    blocked, evidence = await fallback_blocked_by_primary(
        primary, target_model, fb, fb_model, workspace_id=workspace_id
    )
    if not blocked:
        return "try", None, primary_retried
    log_decision(
        "fallback_blocked",
        evidence,
        workspace_id=workspace_id,
        engine=getattr(fb, "type", ""),
        model=fb_model,
        status=error_status,
    )
    action, frames = await _retry_primary_after_blocked_stream_fallback(
        primary,
        target_model,
        fb,
        fb_model,
        evidence,
        error_status,
        workspace_id,
        body,
        fallback_body,
        start_time,
        persona,
    )
    return action, frames, True


async def _stream_with_fallback(
    backend: Any,
    body: dict[str, Any],
    workspace_id: str,
    target_model: str,
    persona: str,
    effective_tools: list[str],
    start_time: float,
    has_tools: bool,
    chain: list[dict[str, Any]],
    portal_no_tools: bool,
    secondary_model: str,
    tertiary_model: str,
    remaining: list[Any],
    slot: RequestSlot,
    backend_body: dict[str, Any],
    *,
    client_tools_only: bool = False,
) -> AsyncIterator[bytes]:
    """Streaming wrapper for the multi-candidate path; falls back to non-streaming.

    Formerly a nested closure inside ``chat_completions``; lifted to module
    scope with the ~15 captured locals (backend, body, semaphores,
    target_model, etc.) promoted to explicit parameters.

    Behaviour:

    1. Stream from ``backend`` (first candidate) via either
       ``_stream_with_tool_loop`` or ``_stream_with_preamble``
       depending on ``has_tools``.
    2. Detect failure by either a parsed error envelope
       (``_stream_error``) or an exception from the inner generator.
    3. No fallback when output already reached the client (a second
       answer would be appended to the partial one) or when the backend
       rejected the request as malformed (HTTP 400/413/422 — every
       candidate would reject it alike): the error is reported instead.
    4. Otherwise try the **remaining** candidates non-streaming, skipping
       any ``(engine URL, model)`` pair already attempted — several backend
       groups front one engine, so the same request would just be resent.
       A success is wrapped as SSE (OWUI cannot tolerate a Content-Type
       switch mid-stream — once SSE has started it must stay SSE).

    Semaphore release is delegated to the streaming function
    (``_stream_with_tool_loop`` or ``_stream_with_preamble``) via
    their own ``try/finally``. This generator does not own
    semaphores.
    """
    stream_failed = False
    _error_buffer = None

    def _record_fallback_route(result: Any, candidate: Any) -> None:
        route_parts = result.headers.get("x-portal-route", "").split(";")
        resolved_backend = (
            route_parts[1] if len(route_parts) > 1 and route_parts[1] else candidate.id
        )
        resolved_model = route_parts[2] if len(route_parts) > 2 and route_parts[2] else target_model
        protect_failover(getattr(candidate, "type", ""), resolved_model)  # the seat that served
        _primary_failure_detail = (
            _stream_error_detail(_error_buffer) if _error_buffer else "Backend stream failed"
        )
        trace_span(
            "backend.failed",
            backend=backend.id,
            model=target_model,
            status_code=_error_status,
            error=_primary_failure_detail[:200],
        )
        reduced = result.headers.get("x-portal-context-reduced")
        trace_note(backend=resolved_backend, model=resolved_model, outcome="ok", fallback=True)
        span_fields: dict[str, Any] = {
            "backend": resolved_backend,
            "model": resolved_model,
            "fallback": True,
        }
        if reduced:
            span_fields["context_reduced"] = reduced
        trace_span("backend.selected", **span_fields)

    _output_sent = False  # any content/reasoning/tool call reached the client
    _error_status: int | None = None
    _freed_ollama = _waited_without_activity = False
    await make_room_for_omlx(backend, backend_body)
    while True:
        try:
            _inner_stream = _select_stream_fn(
                backend,
                backend_body,
                slot,
                workspace_id,
                target_model,
                persona,
                effective_tools,
                start_time,
                chain,
                secondary_model,
                tertiary_model,
                portal_no_tools,
                has_tools,
                client_tools_only=client_tools_only,
            )
            _cascade_token = _CASCADE_ERRORS.set(True)
            _closing = False
            try:
                async with _closing_frames(_inner_stream):
                    async for chunk in _inner_stream:
                        if stream_failed:
                            # Drain after an error: a trailing [DONE] forwarded here would
                            # end the client's read before any fallback answer arrives.
                            continue
                        _err = _stream_error(chunk)
                        if _err is not None:
                            stream_failed = True
                            _error_buffer = chunk
                            _error_status = _err
                            continue
                        if not _output_sent and _chunk_has_output(chunk):
                            _output_sent = True
                        try:
                            yield chunk
                        except GeneratorExit:
                            _closing = True
                            raise
            finally:
                _CASCADE_ERRORS.reset(_cascade_token)
        except Exception as exc:
            if _closing or not _stream_failure_swallows(exc):
                raise
            stream_failed = True
        # Memory refusal: wait/retry contention or free idle residents, once, before fallback.
        if stream_failed and not _output_sent and not _freed_ollama and _error_buffer:
            _retry, _waited_without_activity = await _stream_refusal_retry(
                backend, target_model, _error_buffer, workspace_id, _waited_without_activity
            )
            if _retry:
                _freed_ollama = True
                stream_failed = False
                _error_buffer = None
                _error_status = None
                continue
        break

    if not stream_failed and _output_sent:
        # N-30: salient memory write-back, as the non-streaming path does once per turn. Open
        # WebUI streams, so before this it rarely fired. Under a WFE scope it lands in the
        # row's own memory (the scope is copied into the task's context).
        from portal.platform.inference.router.context_inject import schedule_writeback
        from portal.platform.inference.router.correlation import get_correlation_id

        schedule_writeback(workspace_id, body.get("messages", []), get_correlation_id())
        await release_omlx_fallback(backend, workspace_id)

    if stream_failed and (
        _output_sent or _is_noncascadable_stream_error(_error_status, _error_buffer)
    ):
        # Part of an answer is already on screen — a fallback would append a
        # second, different answer to it. A malformed request (4xx, minus an
        # oMLX capacity rejection wearing a 400) fails the same on every
        # candidate. Either way, report the error and stop.
        _message = _stream_error_detail(_error_buffer) if _error_buffer else "Backend stream failed"
        for _f in _error_terminal_frames(f"chatcmpl-{workspace_id}", workspace_id, _message):
            yield _f
        _record_error(workspace_id, "stream_failed_after_output" if _output_sent else "bad_request")
        trace_note(outcome="error")
        finalize_trace()
        return

    if stream_failed:
        if not _is_local_context_refusal(_error_status, _error_buffer):
            note_failure(getattr(backend, "type", ""), target_model)  # evict it first, never pin
        fallback_body = {**body, "stream": False}
        # The streamed (engine, model) pair already failed; several backend
        # groups front the same engine, so resending there is a repeat.
        tried: dict[tuple[str, str], str] = {(backend.chat_url, target_model): ""}
        if remaining:
            _primary_failure_detail = (
                _stream_error_detail(_error_buffer) if _error_buffer else "Backend stream failed"
            )
            logger.warning(
                "Stream from %s failed (status=%s): %s; falling back to remaining backends for workspace=%s",
                backend.id,
                _error_status,
                _primary_failure_detail,
                workspace_id,
            )
            _primary_error_status = _error_status
            _primary_error_buffer = _error_buffer
            _blocked_primary_retried = False
            for j, fb in enumerate(remaining):
                fb_last = j == len(remaining) - 1
                _action, _frames, _blocked_primary_retried = await _blocked_stream_fallback_retry(
                    backend,
                    target_model,
                    fb,
                    workspace_id,
                    body,
                    fallback_body,
                    _primary_error_status,
                    _primary_error_buffer,
                    start_time,
                    persona,
                    _blocked_primary_retried,
                )
                if _action == "served":
                    for frame in _frames or []:
                        yield frame
                    finalize_trace()
                    return
                if _action == "skip":
                    continue
                try:
                    result = await _try_non_streaming(
                        fb,
                        fallback_body,
                        workspace_id,
                        start_time,
                        enforce_hint=True,
                        persona=persona,
                        tried=tried,
                        max_hops=_tool_hop_limit(workspace_id, MAX_TOOL_HOPS),
                    )
                except BackendRequestError as exc:
                    _error_status = exc.status_code
                    _error_buffer = (
                        f"data: {json.dumps({'error': exc.detail, 'status': exc.status_code})}\n\n"
                    ).encode()
                    if not fb_last and is_omlx_capacity_refusal(exc.status_code, exc.detail):
                        # An oMLX capacity refusal is curable on another engine's memory
                        # profile; keep falling back and report it only if none can serve.
                        note_capacity_refusal(fb, workspace_id, fallback_body)
                        continue
                    break
                if result is not None:
                    _record_fallback_route(result, fb)
                    for frame in _stream_result_frames(result, workspace_id, body):
                        yield frame
                    finalize_trace()
                    return

        if _error_buffer:
            _error_buffer = (
                _format_omlx_prefill_error_chunk(
                    _error_status,
                    _error_buffer,
                    backend_body,
                    getattr(backend, "type", "") == "omlx",
                )
                or _error_buffer
            )
        _message = _stream_error_detail(_error_buffer) if _error_buffer else "All backends failed"
        # Stamped BEFORE the ending frames: a capacity fallback served inside
        # _exhausted_frames overwrites outcome/backend/model with the seat that
        # actually answered (try_capacity_fallback), so the record cannot say
        # "error" for a turn a lighter variant served.
        _record_error(workspace_id, "all_backends_failed")
        trace_note(outcome="error")
        trace_span(
            "backend.failed",
            backend=backend.id,
            model=target_model,
            status_code=_error_status,
            error=_message[:200],
        )
        for _f in await _exhausted_frames(workspace_id, body, _message, persona):
            yield _f
        finalize_trace()
