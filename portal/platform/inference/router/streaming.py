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
from typing import TYPE_CHECKING, Any

import httpx
from fastapi import HTTPException

from portal.platform.inference.config import PersonaSpec
from portal.platform.inference.load_guard import note_failure, protect_failover
from portal.platform.inference.model_addressing import workspace_context_limit
from portal.platform.inference.router import no_answer
from portal.platform.inference.router.backend_introspect import (
    _backend_type_for_url,
    free_ollama_for_omlx,
    make_room_for_omlx,
)
from portal.platform.inference.router.cad_conversion import _recover_cad_conversion
from portal.platform.inference.router.client_tools import merge_client_tools
from portal.platform.inference.router.compliance_quotes import ComplianceQuotes
from portal.platform.inference.router.context_budget import REFUSAL_PREFIX, ContextOverflowError
from portal.platform.inference.router.context_budget import fit_prompt as fit_context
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
    filter_bite_client_tools,
    note_tools_exposed,
    offered_tool_names,
    resolve_bite_tool_pool,
)
from portal.platform.inference.router.metrics import (
    _answer_without_tool_retried,
    _hint_fallback_total,
    _record_response_time,
    _tool_calls_recovered,
    _tool_loop_hops,
    _tool_repeat_suppressed,
)
from portal.platform.inference.router.non_streaming import (
    _REQUEST_ERROR_STATUSES,
    BackendRequestError,
    _is_capacity_error,
    _try_non_streaming,
    backend_error_detail,
    format_omlx_prefill_error,
    is_omlx_capacity_refusal,
    is_omlx_prefill_refusal,
    resolve_hop_target,
)
from portal.platform.inference.router.parallel_seat import release_omlx_fallback
from portal.platform.inference.router.state import _record_error
from portal.platform.inference.router.text_repeat import LineRepetitionGuard
from portal.platform.inference.router.text_tool_calls import (
    TextToolCallHoldback,
    drop_unparsed_markup,
    salvage_text_tool_calls,
)
from portal.platform.inference.router.thinking import (
    NO_ANSWER_MESSAGE,
    ThinkTagFilter,
    _reasoning_text,
    _thinking_enabled,
    split_think,
)
from portal.platform.inference.router.tool_repeat import (
    UNGROUNDED_NOTICE,
    ToolRepeatGuard,
    apply_tool_byte_budget,
    choice_after_documents,
    hold_ungrounded_answer,
    next_tool_action,
    no_tool_call_retry,
    owed_document_retry,
    pin_owed_document,
    prepare_cited_synthesis,
    prepare_toolless_finalizer,
    tool_result_byte_budget,
    tools_for_owed_document,
)
from portal.platform.inference.router.tools import (
    _dispatch_tool_call,
    _select_explicit_required_tools,
    explicit_required_offer,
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


async def _free_ollama_for_capacity_retry(
    engine: str, status: int, detail: bytes | str
) -> list[str] | None:
    """Idle Ollama models freed for an oMLX capacity refusal, or None when this is not one.

    Every streamed dispatch recovers the same way: free the memory oMLX cannot reclaim
    from Ollama, then retry the same request once. Return None means "no retry"."""
    if engine != "omlx" or not is_omlx_capacity_refusal(status, detail):
        return None
    freed = await free_ollama_for_omlx()
    return freed or None


async def _free_for_omlx_memory_abort(engine: str, message: str) -> list[str] | None:
    """Idle Ollama models freed for oMLX's mid-prefill abort, or None when this is not one.

    The engine passed its own prefill guard and then crossed the process-memory
    watermark inside the stream (2026-11-19): its ceiling is short of what Ollama holds,
    which a free cures exactly as it cures the pre-dispatch refusal."""
    if engine != "omlx" or not _is_capacity_error(message):
        return None
    freed = await free_ollama_for_omlx()
    return freed or None


async def _retry_after_omlx_abort(
    backend_url: str, message: str, *, already_freed: bool, output_seen: bool, where: str
) -> bool:
    """Whether this mid-prefill abort may be re-issued: once, and only before any output."""
    if already_freed or output_seen:
        return False
    freed = await _free_for_omlx_memory_abort(_backend_type_for_url(backend_url), message)
    if not freed:
        return False
    logger.info("oMLX memory abort (%s); freed Ollama %s, retrying", where, freed)
    return True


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
    """Mutable marker for the engine request this turn currently awaits.

    The turn deadline owns the instance and publishes it through
    ``_STREAM_ENGINE`` before driving the stream. A plain object is the seam
    on purpose: the deadline reads via a pump task whose context is a copy of
    the turn task's, so a contextvar ``set`` inside the stream would be
    invisible to it — attribute writes on a shared object are not.
    """

    __slots__ = ("engine",)

    def __init__(self) -> None:
        self.engine: tuple[str, str] | None = None


_STREAM_ENGINE: contextvars.ContextVar[_EngineRequestRef | None] = contextvars.ContextVar(
    "portal_stream_engine", default=None
)


def note_stream_engine(url: str, model: str) -> None:
    """Record the engine request this turn is awaiting, for deadline liveness."""
    ref = _STREAM_ENGINE.get()
    if ref is not None:
        ref.engine = (url, model)


def clear_stream_engine() -> None:
    """The hop's engine request ended; until the next one opens there is nothing alive."""
    ref = _STREAM_ENGINE.get()
    if ref is not None:
        ref.engine = None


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
        "Repetition guard ended the stream: workspace=%s hop=%s line repeated %dx: %.120r",
        workspace_id,
        hop,
        guard.tripped_count,
        guard.tripped_line,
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
    async for frame in stream:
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
    if not visible.strip() and not tool_calls:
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
        async for chunk in _stream_with_tool_loop_impl(
            backend_url,
            body,
            workspace_id,
            model,
            persona,
            effective_tools,
            start_time,
            client_tools_only=client_tools_only,
        ):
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
            json=rescue_body,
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
    """Dispatch one hop's tool calls in the order the model emitted them, one at a time.

    Sequential on purpose (operator 2026-10-18): a model that batches dependent calls
    (remember then recall, compute then store) must see each one land before the next
    runs. In parallel, recall raced remember and came back empty.

    Returns (assistant_msg, dispatch_results) where assistant_msg is ready to
    append to the message list and dispatch_results is the list of tool result
    messages (one per tool call). With a ``guard``, a call this turn already ran
    is answered from its earlier result instead of running again.
    """
    repeats = [guard is not None and guard.seen(tc) for tc in all_tool_calls]
    fresh: list[dict[str, Any]] = []
    for tc, rep in zip(all_tool_calls, repeats, strict=True):
        if not rep:
            fresh.append(
                await _dispatch_tool_call(tc, effective_tools, workspace_id, persona, request_id)
            )
            mark_stream_activity()
    fresh_iter = iter(fresh)
    dispatch_results: list[dict[str, Any]] = []
    for tc, rep in zip(all_tool_calls, repeats, strict=True):
        if rep and guard is not None:
            dispatch_results.append(guard.repeat_result(tc))
            _tool_repeat_suppressed.labels(workspace=workspace_id).inc()
            logger.warning(
                "Tool loop hop=%d workspace=%s tool=%s repeated with the same arguments; "
                "answered from the earlier result%s",
                hop,
                workspace_id,
                tc["function"]["name"],
                " — tools withheld next hop" if guard.force_synthesis else "",
            )
        else:
            result = next(fresh_iter)
            if guard is not None:
                guard.remember(tc, result)
            dispatch_results.append(result)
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
    # A tool result carrying "error" used to leave only a bare error COUNT in
    # portal5_tool_call_errors_total — the message itself (§P4.2: e.g. the
    # router-narrowing residue from an already-dispatched call) was never
    # logged, so a turn that died at hop 1 was knowable only by re-running it
    # and guessing. Log the body so the first run is enough.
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
            exec_audit_calls.extend(
                [
                    {**tc, "_output": dr.get("content", "")}
                    for tc, dr in zip(owned_calls, results, strict=True)
                ]
            )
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


#: SSE comment keeping the wire alive while a tool hop runs: the pipeline owns
#: tool dispatch and suppresses tool_calls deltas, so a nested call (e.g.
#: compliance_ask's own inference) is otherwise minutes of zero bytes to OWUI.
_TOOL_HOP_HEARTBEAT = b": portal tool hop in progress\n\n"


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
    quotes = ComplianceQuotes() if workspace_id == "auto-compliance" else None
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
    )
    usage_frames = _with_closing_usage(quotes.frames(frames) if quotes else frames, body)
    async for frame in _with_stream_heartbeats(usage_frames, notice=_TOOL_HOP_HEARTBEAT):
        yield frame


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
) -> AsyncGenerator[bytes, None]:
    """Stream-and-tool-loop implementation (no semaphore ownership).

    The most complex function in the file. Wrapped by
    ``_stream_with_tool_loop`` which adds semaphore lifecycle.
    Spans ~300 lines covering multi-hop tool dispatch, OpenAI SSE,
    several backend quirks, and a per-chunk reasoning-content rewriter.

    Per-hop algorithm:

    1. **Emit preamble** on hop 1: OpenAI role chunk plus an
       optional ``⚡ workspace → model`` status when
       ``_SHOW_ROUTING_STATUS=true``.
    2. **POST + stream** from ``backend_url`` with ``current_body``.
    3. **Per-chunk processing** of OpenAI SSE — see "One protocol"
       below.
    4. **After stream completes**, if ``finish_reason ==
       "tool_calls"``:
       - Collect tool_calls from the OpenAI-format buffer.
       - At the hop cap or the fresh-call cap, withhold tools and run one
         synthesis hop instead of returning a partial stub or more calls.
       - Dispatch the hop's tool calls
         one at a time, in emitted order (dependent calls must see each other land).
       - Append assistant turn + tool results to
         ``current_body.messages`` and loop.
    5. **Otherwise** (``"stop"`` or similar): record response time
       and return.

    **One protocol (OpenAI SSE):**

    All backends (Ollama ``/v1/``, vLLM, etc.) speak OpenAI-compatible
    SSE. ``data: {...}`` lines, OpenAI-spec shape.

    **Pipeline-owned tool dispatch — OWUI never sees ``tool_calls``
    deltas.** Every ``delta.get("tool_calls")`` chunk from the
    backend is *suppressed from the OWUI SSE stream*. If OWUI saw
    a ``tool_calls`` event it would trigger its own dispatch loop,
    creating duplicate turns with empty tool results that
    overwrite the pipeline's real answer. The pipeline collects
    ``tool_calls`` into ``tool_calls_buf``, then dispatches them
    itself after the stream completes.

    Reasoning fields stay separate from answer content on every hop. If the
    effective request disables thinking, unexpected reasoning fields are
    suppressed. Inline protocol think blocks are filtered incrementally.

    Args:
        backend_url: Full URL to POST to (chat_url on the
            chosen backend).
        body: Initial request body; copied via ``dict(body)``
            and mutated in place across hops (this is OK
            because the caller already gave us a copy).
        workspace_id, model, persona: For logging, metrics,
            and tool dispatch.
        effective_tools: Tool whitelist from
            ``_resolve_persona_tools``; passed to
            ``_dispatch_tool_call`` for per-call authorization.
        start_time: For elapsed-time metrics; ``None`` skips
            response-time recording.

    Yields:
        SSE bytes for OWUI. Tool-call deltas are suppressed;
        every other delta type is forwarded after applicable
        rewriting.
    """
    request_id = _corr_id() or f"chatcmpl-p5-{int(time.time())}"
    _engine = _backend_type_for_url(backend_url)
    hop = 0
    current_body = dict(body)
    bite_hops_supplied = "portal_bite_max_hops" in current_body
    max_hops = _tool_hop_limit(workspace_id, MAX_TOOL_HOPS)
    requested_hops = current_body.pop("portal_bite_max_hops", max_hops)
    if bite_hops_supplied:
        _validate_bite_max_hops({"portal_bite_max_hops": requested_hops})
    hop_limit = min(requested_hops, max_hops)
    _exec_audit: bool = bool(body.get("exec_audit"))
    _exec_audit_calls: list[
        dict[str, Any]
    ] = []  # accumulates tool calls across all hops when exec_audit=true
    carry_tool_calls: list[dict[str, Any]] = []
    carry_results: list[dict[str, Any]] = []
    _repeat_guard = ToolRepeatGuard()
    _line_guard = LineRepetitionGuard()  # per turn, same no-progress rule the QAT grader imports
    _tool_byte_budget = tool_result_byte_budget(workspace_context_limit(workspace_id))
    _tool_result_bytes = 0
    _call_limit = _configured_tool_calls(workspace_id)
    _calls_dispatched = 0
    finalizer_pending = False
    _download_lines = DownloadLineFilter(prior_office_filenames(body.get("messages")))
    _link_guard = PublishedLinkGuard(lambda: published_url_map(carry_results))
    _successful_creation = False
    if not offers_file_creation(current_body.get("tools")):
        _download_lines.mark_successful_creation()  # no file tools offered: pass through
        _successful_creation = True
    _require_tool = bool(WORKSPACES.get(workspace_id, {}).get("require_tool_before_answer"))
    _required_choice = body.get("tool_choice") == "required"
    _pending_documents = pending_document_creates(
        list(body.get("messages") or []),
        set(effective_tools),
        body.get("tool_choice"),
        _select_explicit_required_tools,
    )
    _offered_tools = current_body.get("tools")

    while hop < hop_limit or finalizer_pending:
        hop += 1
        finalizer_pending = False

        # Accumulators for this iteration
        tool_calls_buf: list[dict[str, Any]] = []
        _content_buf = ""
        _reasoning_buf = ""
        _timing_measurement = StreamMeasurement()
        finish_reason: str | None = None
        _content_emitted: bool = False  # substantive answer bytes reached client
        _reasoning_seen = False
        _think_filter = ThinkTagFilter()
        _thinking_allowed = _thinking_enabled(current_body)
        # Text-written tool calls (P5-OMLX-QWEN3CODER-TOOLTEXT-001): with tools
        # offered, content from a call marker on is withheld until the stream
        # ends, then dispatched if it parses or released as text if it doesn't.
        # A toolless synthesis turn is held back too: a model that still wants a tool writes
        # the call as text, which is never an answer.
        _holdback = (
            TextToolCallHoldback()
            if current_body.get("tools") or _repeat_guard.force_synthesis
            else None
        )

        # A turn that wanted a tool call (required workspace, or tool_choice="required"
        # which Ollama cannot express) has this hop's output held until a tool has run,
        # so an answer given from nothing can be replaced by one retry.
        _held_frames: list[bytes] | None = (
            []
            if hold_ungrounded_answer(
                _repeat_guard,
                _require_tool,
                _required_choice,
                bool(current_body.get("tools")),
                _pending_documents,
            )
            else None
        )

        # Emit preamble (role chunk) on first hop
        if hop == 1:
            ts = int(time.time())
            role_chunk = {
                "id": request_id,
                "object": "chat.completion.chunk",
                "created": ts,
                "model": workspace_id,
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": ""},
                        "finish_reason": None,
                    }
                ],
            }
            yield f"data: {json.dumps(role_chunk)}\n\n".encode()
            if _SHOW_ROUTING_STATUS:
                ws_name = WORKSPACES.get(workspace_id, {}).get("name", workspace_id)
                status_chunk = {
                    "id": request_id,
                    "object": "chat.completion.chunk",
                    "created": ts,
                    "model": workspace_id,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": f"`⚡ {ws_name} → {model}`\n\n"},
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(status_chunk)}\n\n".encode()

        # The hop's tool results grow the prompt; fit it before every engine call.
        try:
            fit_context(current_body, workspace_id=workspace_id, model=model, engine=_engine)
        except ContextOverflowError as _exc:
            for _f in _context_overflow_frames(workspace_id, _exc):
                yield _f
            return

        cad_hop = _single_cad_tool_on_omlx(backend_url, current_body)
        # Keep the pipeline's required-call check, but let oMLX generate the
        # entire envelope instead of starting from its forced partial prefix.
        engine_body = (
            {**current_body, "tool_choice": "auto"}
            if cad_hop and current_body.get("tool_choice") == "required"
            else current_body
        )
        _freed_for_hop = False
        _connect_retried = False
        _hop_output = False
        for _attempt in range(3):
            _hop_output = False
            _retry_hop = False
            try:
                trace_capture(backend_request=engine_body)
                note_stream_engine(backend_url, str(engine_body.get("model") or model))
                async with _http_client.stream(  # type: ignore[union-attr]
                    "POST",
                    backend_url,
                    json=engine_body,
                    **workspace_request_kwargs(_http_client, workspace_id),
                ) as resp:
                    if resp.status_code != 200:
                        err = await resp.aread()
                        if not _freed_for_hop and (
                            _freed := await _free_ollama_for_capacity_retry(
                                _backend_type_for_url(backend_url), resp.status_code, err
                            )
                        ):
                            # oMLX refused the load for memory idle Ollama residents hold.
                            # Free them once and retry this hop before the error reaches the client.
                            _freed_for_hop = True
                            logger.info(
                                "oMLX capacity refusal (workspace=%s, hop=%d); freed Ollama %s, retrying oMLX",
                                workspace_id,
                                hop,
                                _freed,
                            )
                            continue
                        logger.error(
                            "Tool-loop backend returned HTTP %d: %s", resp.status_code, err[:200]
                        )
                        _record_error(workspace_id, f"backend_http_{resp.status_code}")
                        err = _format_omlx_prefill_detail(
                            resp.status_code,
                            err,
                            current_body,
                            _backend_type_for_url(backend_url) == "omlx",
                        )
                        for _f in await _backend_error_ending(
                            resp.status_code, err, request_id, workspace_id
                        ):
                            yield _f
                        return

                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        _in_band = _in_band_backend_error(line)
                        if _in_band is not None:
                            if not _hop_output and (_tool_err := _in_band_tool_call_error(line)):
                                logger.warning(
                                    "Tool loop hop %d: backend reported %s before output; "
                                    "falling through to hop recovery (workspace=%s model=%s)",
                                    hop,
                                    _tool_err,
                                    workspace_id,
                                    current_body.get("model", model),
                                )
                                _record_error(workspace_id, "unparsed_tool_call")
                                break
                            if await _retry_after_omlx_abort(
                                backend_url,
                                _in_band,
                                already_freed=_freed_for_hop,
                                output_seen=_hop_output,
                                where=f"workspace={workspace_id}, hop={hop}",
                            ):
                                _freed_for_hop = True
                                _retry_hop = True
                                break
                            for _f in _in_band_error_frames(
                                request_id,
                                workspace_id,
                                current_body.get("model", model),
                                _in_band,
                            ):
                                yield _f
                            return
                        if not line.startswith("data: "):
                            yield (line + "\n\n").encode()
                            continue
                        data_str = line[6:].strip()
                        if data_str == "[DONE]":
                            # The router decides whether this was a tool hop or a
                            # terminal answer before writing the finish/DONE pair.
                            continue
                        try:
                            obj = json.loads(data_str)
                        except Exception:
                            yield (line + "\n\n").encode()
                            continue
                        timing_frame = obj
                        if isinstance(obj.get("usage"), dict):
                            check_truncation(
                                current_body.get("model", ""),
                                workspace_id,
                                int(obj["usage"].get("prompt_tokens") or 0),
                            )
                        choice = (obj.get("choices") or [{}])[0]
                        delta = choice.get("delta", {})
                        if (
                            delta.get("content")
                            or delta.get("tool_calls")
                            or _reasoning_text(delta)
                        ):
                            mark_stream_activity()
                            _hop_output = True
                        _reasoning_seen = _reasoning_seen or any(
                            delta.get(name)
                            for name in ("reasoning", "reasoning_content", "thinking")
                        )
                        if _thinking_allowed:
                            _reasoning_buf += _reasoning_text(delta)

                        if delta.get("tool_calls"):
                            _timing_measurement.observe(timing_frame)
                            _accumulate_tool_calls(delta["tool_calls"], tool_calls_buf)
                            # Some backends send tool_calls + finish_reason in
                            # the same final chunk — capture finish_reason here
                            # so the dispatch gate fires after the stream ends.
                            if choice.get("finish_reason"):
                                finish_reason = choice["finish_reason"]
                            # Suppress tool_call delta — pipeline owns dispatch
                            continue

                        _frame_finish = choice.get("finish_reason")
                        if _frame_finish:
                            finish_reason = _frame_finish
                            if finish_reason == "tool_calls":
                                # Suppress finish_reason=tool_calls chunk too
                                _timing_measurement.observe(timing_frame)
                                continue
                            # Emit terminal finish only after final content/error.
                            choice = dict(choice, finish_reason=None)
                            obj = dict(obj, choices=[choice])
                            line = f"data: {json.dumps(obj)}"

                        _ct = delta.get("content")
                        if _holdback is not None and _ct and isinstance(_ct, str):
                            _ct = _ct if isinstance(_ct, str) else ""
                            _shown = _holdback.feed(_ct)
                            if _shown != _ct:
                                if not _shown:
                                    _timing_measurement.observe(timing_frame)
                                    continue
                                delta = dict(delta, content=_shown)
                                choice = dict(choice, delta=delta)
                                obj = dict(obj, choices=[choice])
                                line = f"data: {json.dumps(obj)}"

                        if isinstance(_ct, str) and _ct:
                            _shown_download = _link_guard.feed(_download_lines.feed(_ct))
                            if _shown_download != _ct:
                                delta = dict(delta, content=_shown_download)
                                choice = dict(choice, delta=delta)
                                obj = dict(obj, choices=[choice])
                                line = f"data: {json.dumps(obj)}"

                        _rewrite, _emitted, _skip, _visible, _inline = _apply_reasoning_rewrite(
                            line, delta, choice, obj, _thinking_allowed, _think_filter
                        )
                        if isinstance(_visible, str):
                            _content_buf += _visible
                        if isinstance(_visible, str) and _visible and _line_guard.feed(_visible):
                            for _f in _repetition_stop_frames(
                                request_id, workspace_id, _line_guard, hop
                            ):
                                yield _f
                            return
                        if _thinking_allowed and _inline:
                            _reasoning_buf += _inline
                        _timing_measurement.observe(
                            timing_frame,
                            visible_content=_visible,
                            content_override=isinstance(delta.get("content"), str),
                            inline_reasoning=(
                                isinstance(delta.get("content"), str)
                                and _visible != delta.get("content")
                            ),
                        )
                        if _rewrite is not None:
                            for _f in _route(_held_frames, _rewrite):
                                yield _f
                            _content_emitted = _content_emitted or _emitted
                        if _skip:
                            continue
                        if _emitted:
                            _content_emitted = True
                        if delta or not _frame_finish:
                            for _f in _route(_held_frames, (line + "\n\n").encode()):
                                yield _f
                clear_stream_engine()
                if _retry_hop:
                    continue
                break
            except httpx.TimeoutException as _timeout:
                if isinstance(_timeout, httpx.ConnectTimeout) and not _connect_retried:
                    # The connection never opened, so nothing was sent and nothing generated:
                    # retrying the same backend once is safe and keeps one stalled accept from
                    # failing the turn over to an engine that cannot hold the model (a Phase C
                    # granite row: 5.0 s connect timeout -> Ollama fallback -> 507 after 120 s).
                    _connect_retried = True
                    logger.warning(
                        "Tool-loop backend %s connect timed out (workspace=%s, hop=%d); retrying once",
                        backend_url,
                        workspace_id,
                        hop,
                    )
                    continue
                logger.warning(
                    "Tool-loop backend %s timed out [%s] (workspace=%s, hop=%d) — probing engine state",
                    backend_url,
                    type(_timeout).__name__,
                    workspace_id,
                    hop,
                )
                from portal.platform.inference.router.backend_introspect import (
                    model_still_running as _msr,
                )

                _still_running = await _msr(backend_url, timeout_s=5.0)
                if _still_running:
                    logger.warning(
                        "Backend %s: a model remains loaded after stream timeout (workspace=%s)",
                        backend_url,
                        workspace_id,
                    )
                    _frames = _stream_error_frames(
                        request_id,
                        workspace_id,
                        "Response timed out — model may still be generating. Please retry.",
                    )
                else:
                    logger.warning(
                        "Backend %s: no loaded model after timeout — backend may be down (workspace=%s)",
                        backend_url,
                        workspace_id,
                    )
                    _record_error(workspace_id, "stream_timeout")
                    _frames = _stream_error_frames(
                        request_id,
                        workspace_id,
                        "Backend timed out and no model is loaded. Please retry.",
                    )
                for _f in _frames:
                    yield _f
                return
            except Exception as e:
                logger.error("Tool-loop stream error from %s: %s", backend_url, e)
                _record_error(workspace_id, "stream_error")
                for _f in _stream_error_frames(
                    request_id, workspace_id, "Backend connection error"
                ):
                    yield _f
                return

        if _holdback is not None and _holdback.holding:
            _held = _holdback.take()
            _, _salvaged = salvage_text_tool_calls(_held, current_body.get("tools"))
            if _salvaged:
                logger.info(
                    "Tool loop hop %d: recovered %d tool call(s) written as text "
                    "(workspace=%s model=%s)",
                    hop,
                    len(_salvaged),
                    workspace_id,
                    current_body.get("model", ""),
                )
                _tool_calls_recovered.labels(workspace=workspace_id).inc(len(_salvaged))
                tool_calls_buf.extend(_salvaged)
                finish_reason = "tool_calls"
            else:
                # Markup that could not be salvaged is never an answer: log it and
                # let the empty-hop rescue below (then the no-answer notice) handle it.
                logger.warning(
                    "Tool loop hop %d: unparseable tool-call markup withheld "
                    "(workspace=%s model=%s): %.200r",
                    hop,
                    workspace_id,
                    current_body.get("model", ""),
                    _held,
                )
                _record_error(workspace_id, "unparsed_tool_call")
                _visible_held = _think_filter.feed(drop_unparsed_markup(_held))
                _visible_held = _link_guard.feed(_download_lines.feed(_visible_held))
                if _visible_held:
                    _held_chunk = {
                        "id": request_id,
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "model": workspace_id,
                        "choices": [
                            {"index": 0, "delta": {"content": _visible_held}, "finish_reason": None}
                        ],
                    }
                    for _f in _route(_held_frames, f"data: {json.dumps(_held_chunk)}\n\n".encode()):
                        yield _f
                    _content_emitted = _content_emitted or bool(_visible_held.strip())

        _tail = _think_filter.feed("", final=True)
        for _f in _tail_reasoning_frames(
            _think_filter, request_id, workspace_id, _thinking_allowed, _held_frames
        ):
            yield _f
        if _tail:
            _tail_chunk = {
                "id": request_id,
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": workspace_id,
                "choices": [{"index": 0, "delta": {"content": _tail}, "finish_reason": None}],
            }
            for _f in _route(_held_frames, f"data: {json.dumps(_tail_chunk)}\n\n".encode()):
                yield _f
            _content_emitted = _content_emitted or bool(_tail.strip())

        _discarded_answer = (
            _held_frames is not None
            and finish_reason != "tool_calls"
            and not tool_calls_buf
            and _content_emitted
        )
        _record_tool_loop_turn(
            _timing_measurement,
            workspace_id,
            current_body.get("model", model),
            tool_turn=finish_reason == "tool_calls" or bool(tool_calls_buf) or _discarded_answer,
        )

        # P-1: an empty hop with tools offered gets one non-streamed retry before the
        # no-answer placeholder: the streamed parser may have dropped a malformed call.
        if (
            not _content_emitted
            and finish_reason != "tool_calls"
            and current_body.get("tools")
            and not (_reasoning_seen or _think_filter.removed)
        ):
            _rtext, _rcalls, _rreasoning = await _rescue_empty_hop(
                backend_url, current_body, workspace_id, current_body.get("model", model)
            )
            if _rcalls:
                logger.info("Tool loop hop %d: empty stream rescued %d call(s)", hop, len(_rcalls))
                _tool_calls_recovered.labels(workspace=workspace_id).inc(len(_rcalls))
                tool_calls_buf.extend(_rcalls)
                _content_buf += _rtext
                if _thinking_allowed:
                    _reasoning_buf += _rreasoning
                _reasoning_seen = _reasoning_seen or bool(_rreasoning)
                finish_reason = "tool_calls"
            elif _rtext:
                _shown_rescue = _link_guard.feed(_download_lines.feed(_rtext))
                if _shown_rescue:
                    _rescued = {
                        "id": request_id,
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "model": workspace_id,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": _shown_rescue},
                                "finish_reason": None,
                            }
                        ],
                    }
                    for _f in _route(_held_frames, f"data: {json.dumps(_rescued)}\n\n".encode()):
                        yield _f
                    _content_emitted = True

        if finish_reason != "tool_calls":
            _download_tail = _link_guard.feed(_download_lines.finish()) + _link_guard.finish()
            if _download_tail:
                for _f in _route(
                    _held_frames, _content_chunk(request_id, workspace_id, _download_tail)
                ):
                    yield _f
                _content_buf += _download_tail
                _content_emitted = True
            if not tool_calls_buf:
                _published = missing_published_suffix(_content_buf, carry_results)
                if _published:
                    for _f in _route(
                        _held_frames, _content_chunk(request_id, workspace_id, _published)
                    ):
                        yield _f
                    _content_buf += _published
                    _content_emitted = True

        # Empty and reasoning-only terminals are explicit no-answer outcomes.
        # Diagnostics contain only the outcome class and route identity; raw
        # reasoning text is not copied into ordinary logs.
        if not _content_emitted and finish_reason != "tool_calls":
            _reasoning_only = _reasoning_seen or _think_filter.removed
            logger.warning(
                "Streaming hop %d/%d completed without answer content "
                "(workspace=%s, finish_reason=%s, backend=%s, model=%s, "
                "reasoning_only=%s).",
                hop,
                hop_limit,
                workspace_id,
                finish_reason,
                backend_url,
                current_body.get("model", ""),
                _reasoning_only,
            )
            _record_error(workspace_id, "reasoning_only" if _reasoning_only else "empty_completion")
            _empty_chunk = {
                "id": request_id,
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": workspace_id,
                "choices": [
                    {
                        "index": 0,
                        "delta": {"content": NO_ANSWER_MESSAGE},
                        "finish_reason": None,
                    }
                ],
            }
            for _f in _route(_held_frames, f"data: {json.dumps(_empty_chunk)}\n\n".encode()):
                yield _f
            finish_reason = "length" if _reasoning_only or finish_reason == "length" else "stop"

        if _held_frames is not None:
            if finish_reason != "tool_calls" and not tool_calls_buf and _content_emitted:
                # Answered with no tool call although one was wanted: drop the held
                # answer and ask once for a grounded one (tools still offered).
                if _pending_documents and _repeat_guard.dispatched:
                    _ask = owed_document_retry(
                        _repeat_guard,
                        _pending_documents,
                        tools_offered=bool(current_body.get("tools")),
                    )
                else:
                    _ask = no_tool_call_retry(_repeat_guard, _require_tool)
                if _ask is not None:
                    _answer_without_tool_retried.labels(workspace=workspace_id).inc()
                    _document_stop = bool(_pending_documents and _repeat_guard.dispatched)
                    logger.warning(
                        "Tool loop hop %d: workspace=%s answered without a tool call; asking once "
                        "for a %s",
                        hop,
                        workspace_id,
                        "requested document"
                        if _document_stop
                        else "grounded answer"
                        if _require_tool
                        else "tool call first",
                    )
                    if _document_stop:
                        pin_owed_document(current_body, _offered_tools, _pending_documents)
                    current_body["messages"] = [*current_body.get("messages", []), _ask]
                    continue
            for _f in _held_frames:
                yield _f

        # After stream completes, check if tool calls were emitted
        if finish_reason == "tool_calls":
            all_tool_calls = tool_calls_buf
            if cad_hop:
                all_tool_calls = [
                    call
                    for call in all_tool_calls
                    if (call.get("function") or {}).get("name") == "cad_build"
                ][:1]

            if not all_tool_calls:
                logger.warning(
                    "Tool loop hop %d: finish_reason=tool_calls but no tool_calls "
                    "extracted (backend=%s workspace=%s). "
                    "Check backend tool parser compatibility.",
                    hop,
                    backend_url,
                    workspace_id,
                )
                _record_error(workspace_id, "tool_parse_failure")
                for _f in _stream_error_frames(
                    request_id,
                    workspace_id,
                    "Tool call could not be parsed from the model response — please retry.",
                ):
                    yield _f
                return

            _tool_loop_hops.labels(workspace=workspace_id).observe(hop)

            # Client-owned tools remain returnable on a bite's final hop.
            client_owned = not all(
                (tc.get("function") or {}).get("name", "").strip() in effective_tools
                for tc in all_tool_calls
            )
            action = next_tool_action(
                hop=hop,
                hop_limit=hop_limit,
                bite_returns_client=bool(bite_hops_supplied and client_owned and hop >= hop_limit),
                synthesis_hop=not current_body.get("tools") and _repeat_guard.force_synthesis,
                calls=all_tool_calls,
                repeat_flags=[_repeat_guard.would_repeat(tc) for tc in all_tool_calls],
                dispatched=_calls_dispatched,
                call_limit=_call_limit,
                client_owned=client_owned,
                owned_names=effective_tools,
                client_tools_only=client_tools_only,
            )
            _calls_dispatched = action.dispatched
            if action.kind == "stop":
                if _exec_audit and _exec_audit_calls:
                    yield _exec_audit_event(_exec_audit_calls)
                if not _content_emitted:
                    for _f in _no_answer_frames(request_id, workspace_id, NO_ANSWER_MESSAGE):
                        yield _f
                    return
                yield _completion_finish_chunk("stop")
                yield b"data: [DONE]\n\n"
                return
            if action.kind == "synthesize":
                _arm_final_answer(current_body, _repeat_guard, cited=action.cited)
                finalizer_pending = True
                continue
            if action.kind == "client":
                async for _frame in _return_client_owned_calls(
                    action.calls,
                    effective_tools,
                    workspace_id,
                    persona,
                    request_id,
                    hop,
                    hop_limit,
                    _repeat_guard,
                    carry_tool_calls,
                    carry_results,
                    _exec_audit,
                    _exec_audit_calls,
                    _download_lines,
                    _successful_creation,
                ):
                    yield _frame
                return

            # Dispatch the hop's tool calls in emitted order
            assistant_msg, dispatch_results = await _dispatch_hop_tool_calls(
                action.calls,
                effective_tools,
                workspace_id,
                persona,
                request_id,
                hop,
                hop_limit,
                _repeat_guard,
            )
            carry_tool_calls.extend(action.calls)
            carry_results.extend(dispatch_results)
            if quote_filter is not None:
                quote_filter.add_results(dispatch_results)
            assistant_msg["content"] = _content_buf if _content_buf.strip() else None
            if _thinking_allowed and _reasoning_buf:
                # Keep the OpenAI-compatible history field canonical. The
                # OllamaNativeTransport maps it to /api/chat `thinking` once.
                assistant_msg["reasoning_content"] = _reasoning_buf
            if not _successful_creation and any(
                successful_file_creation(result) for result in dispatch_results
            ):
                _successful_creation = True
                _released_downloads = _link_guard.feed(_download_lines.mark_successful_creation())
                if _released_downloads:
                    yield _content_chunk(request_id, workspace_id, _released_downloads)
            current_body["messages"] = (
                current_body.get("messages", []) + [assistant_msg] + dispatch_results
            )
            current_body["tool_choice"], _pending_documents = choice_after_documents(
                current_body.get("tool_choice"), action.calls, _pending_documents
            )
            current_body["tools"] = (
                tools_for_owed_document(
                    _offered_tools, current_body.get("tool_choice"), _pending_documents
                )
                if _pending_documents
                else _offered_tools
            )
            _tool_result_bytes = apply_tool_byte_budget(
                _tool_result_bytes,
                dispatch_results,
                _tool_byte_budget,
                workspace_id,
            )
            if action.cited:
                _arm_final_answer(current_body, _repeat_guard, cited=True)
                finalizer_pending = True
            elif _repeat_guard.force_synthesis:
                prepare_toolless_finalizer(current_body, _repeat_guard)
                finalizer_pending = True
            if _exec_audit:
                _exec_audit_calls.extend(
                    [
                        {**tc, "_output": dr.get("content", "")}
                        for tc, dr in zip(action.calls, dispatch_results, strict=True)
                    ]
                )
            # Continue loop for next iteration
        else:
            # Model finished without tool calls — done
            if (
                _require_tool
                and current_body.get("tools")
                and not _repeat_guard.grounded
                and _repeat_guard.grounding_retried
            ):
                _notice = {
                    "id": request_id,
                    "object": "chat.completion.chunk",
                    "created": int(time.time()),
                    "model": workspace_id,
                    "choices": [
                        {"index": 0, "delta": {"content": UNGROUNDED_NOTICE}, "finish_reason": None}
                    ],
                }
                yield f"data: {json.dumps(_notice)}\n\n".encode()
            if _exec_audit and _exec_audit_calls:
                yield _exec_audit_event(_exec_audit_calls)
            if carry := format_tool_result_carry(carry_tool_calls, carry_results):
                yield _content_chunk(request_id, workspace_id, f"\n\n{carry}")
            if notice := take_truncation_notice():
                yield _content_chunk(request_id, workspace_id, f"\n\n{notice}")
            yield _completion_finish_chunk(finish_reason or "stop")
            yield b"data: [DONE]\n\n"
            if start_time is not None:
                _record_response_time(model, workspace_id, time.monotonic() - start_time)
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
    ``finally:``, which catches client disconnects after the preamble
    yield but before the backend connection starts.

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

    # Empty role chunk — starts Open WebUI typing indicator with zero latency.
    yield _make_chunk({"role": "assistant", "content": ""})

    # Optional routing annotation — shows workspace + model at top of response.
    if _SHOW_ROUTING_STATUS:
        ws_name = WORKSPACES.get(workspace_id, {}).get("name", workspace_id)
        yield _make_chunk({"content": f"`⚡ {ws_name} → {model}`\n\n"})

    # Stream from backend.
    outcome = "interrupted"
    try:
        async with _closing_frames(
            _stream_from_backend_guarded(
                url, body, workspace_id=workspace_id, model=model, start_time=start_time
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
) -> AsyncIterator[bytes]:
    """The backend stream, closed with the usage frame the client asked for."""
    frames = _with_closing_usage(
        _stream_from_backend_guarded_impl(
            url, body, workspace_id, model, start_time, _capacity_retried
        ),
        body,
    )
    async for frame in _with_stream_heartbeats(frames):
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
    frames: AsyncIterator[bytes], notice: bytes = b": waiting for model capacity\n\n"
) -> AsyncIterator[bytes]:
    """Keep a queued stream open with SSE comments while its next frame is pending."""
    iterator = frames.__aiter__()
    ctx = contextvars.copy_context()
    task: asyncio.Task[bytes] | None = None

    async def next_frame() -> bytes:
        return await iterator.__anext__()

    try:
        while True:
            task = asyncio.create_task(next_frame(), context=ctx)
            while not task.done():
                done, _ = await asyncio.wait({task}, timeout=_STREAM_HEARTBEAT_S)
                if not done:
                    yield notice
            try:
                frame = task.result()
            except StopAsyncIteration:
                return
            yield frame
    finally:
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                await task
        close = getattr(iterator, "aclose", None)
        if close is not None:
            await asyncio.create_task(close(), context=ctx)


async def _stream_from_backend_guarded_impl(
    url: str,
    body: dict[str, Any],
    workspace_id: str = "unknown",
    model: str = "unknown",
    start_time: float | None = None,
    _capacity_retried: bool = False,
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
        fit_context(body, workspace_id=workspace_id, model=model, engine=_backend_type_for_url(url))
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
    _line_guard = LineRepetitionGuard()
    _thinking_allowed = _thinking_enabled(body)
    _timing_measurement = StreamMeasurement()
    try:
        _usage_recorded = False  # guard: only record TPS once per request
        trace_capture(backend_request=body)
        note_stream_engine(url, str(body.get("model") or model))
        async with _http_client.stream(
            "POST",
            url,
            json=body,
            **workspace_request_kwargs(_http_client, workspace_id),
        ) as resp:
            if resp.status_code != 200:
                err = await resp.aread()
                if (
                    not _CASCADE_ERRORS.get()
                    and not _capacity_retried
                    and (
                        _freed := await _free_ollama_for_capacity_retry(
                            _backend_type_for_url(url), resp.status_code, err
                        )
                    )
                ):
                    # oMLX refused for memory idle Ollama holds. Nothing has reached the
                    # client yet: free it and re-issue this exact request once, as every
                    # other dispatch (non-streamed, tool loop, chain hop) does.
                    logger.info(
                        "oMLX capacity refusal on %s (workspace=%s); freed Ollama %s, retrying",
                        url,
                        workspace_id,
                        _freed,
                    )
                    async for _f in _stream_from_backend_guarded(
                        url,
                        body,
                        workspace_id=workspace_id,
                        model=model,
                        start_time=None,
                        _capacity_retried=True,
                    ):
                        yield _f
                    return
                logger.error(
                    "Backend %s returned HTTP %d: %s",
                    url,
                    resp.status_code,
                    err[:200].decode(errors="replace"),
                )
                _record_error(
                    workspace_id,
                    f"backend_http_{resp.status_code}",
                )
                for _f in await _backend_error_ending(
                    resp.status_code, err, f"chatcmpl-{workspace_id}", workspace_id, body
                ):
                    yield _f
                return
            async for line in _require_backend_done(resp.aiter_lines()):
                if not line:
                    continue
                _in_band = _in_band_backend_error(line)
                if _in_band is not None:
                    if await _retry_after_omlx_abort(
                        url,
                        _in_band,
                        already_freed=_capacity_retried,
                        output_seen=bool(_answer_emitted or _tool_calls_emitted or _reasoning_seen),
                        where=f"workspace={workspace_id}",
                    ):
                        # Nothing reached the client: free what oMLX cannot reclaim and
                        # re-issue this exact request once, as the prefill guard's 400 does.
                        async for _f in _stream_from_backend_guarded(
                            url,
                            body,
                            workspace_id=workspace_id,
                            model=model,
                            start_time=None,
                            _capacity_retried=True,
                        ):
                            yield _f
                        return
                    for _frame in _in_band_error_frames(
                        f"chatcmpl-{workspace_id}", workspace_id, model, _in_band
                    ):
                        yield _frame
                    return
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
                            line, delta, clean_choice, clean_frame, _thinking_allowed, _think_filter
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
            for frame in _tail_reasoning_frames(
                _think_filter, f"chatcmpl-{workspace_id}", workspace_id, _thinking_allowed
            ):
                yield frame
            if tail:
                yield _content_chunk(f"chatcmpl-{workspace_id}", workspace_id, tail)
                _answer_emitted = _answer_emitted or bool(tail.strip())
            if not _answer_emitted and not _tool_calls_emitted:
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
                _finish_reason = (
                    "length" if reasoning_only or _finish_reason == "length" else "stop"
                )
            if notice := take_truncation_notice():
                yield _content_chunk(f"chatcmpl-{workspace_id}", workspace_id, f"\n\n{notice}")
            yield _completion_finish_chunk(
                _finish_reason or ("tool_calls" if _tool_calls_emitted else "stop")
            )
            if _usage_chunk is not None:
                yield _usage_chunk
            yield b"data: [DONE]\n\n"
        clear_stream_engine()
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
        async for chunk in stream:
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

    yield _make_chunk({"role": "assistant", "content": ""})

    if _SHOW_ROUTING_STATUS:
        ws_name = WORKSPACES.get(workspace_id, {}).get("name", workspace_id)
        hop_models = [primary_model] + [h["model"] for h in _chain]
        chain_label = " ⟶ ".join(hop_models)
        yield _make_chunk({"content": f"`⚡ {ws_name} → {chain_label}`\n\n"})

    # collected[i] holds the joined text output of hop i
    collected: list[str] = []
    outcome = "interrupted"
    _cascade_to_candidates = _CASCADE_ERRORS.get()
    try:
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


async def _build_streaming_request(
    body: dict[str, Any],
    backend: Any,
    target_model: str,
    workspace_id: str,
    persona: str,
) -> tuple[dict[str, Any], list[str], bool, bool]:
    """Assemble the backend request body for the streaming path.

    Injects per-engine options, resolves the effective tool list, strips
    tools for non-tool models / ``portal_no_tools`` theory mode, and
    attaches the merged tool schemas. Returns
    ``(backend_body, effective_tools, _has_tools, _portal_no_tools)``.
    """
    _validate_bite_max_hops(body)
    backend_body = {**body, "model": target_model}

    # Per-engine option injection: keep_alive/num_batch/options for
    # Ollama; plain-OpenAI max_tokens/stream_options for oMLX.
    if backend.type == "ollama":
        backend_body = _inject_ollama_options(backend_body, workspace_id)
    elif backend.type == "omlx":
        backend_body = _inject_omlx_options(backend_body, workspace_id)

    # Resolve effective tool list for this request (M2)
    persona_data: PersonaSpec | dict[str, Any] = _PERSONA_MAP.get(persona, {})
    effective_tools = resolve_bite_tool_pool(
        backend_body, persona, workspace_id, _PERSONA_MAP, WORKSPACES, _resolve_persona_tools
    )
    # portal_client_tools_only: a client that brings its own toolset (an
    # external agent, the WFE harness) is offered exactly those tools. The tool
    # loop still runs, so a call written as text is recovered and passed back
    # to the client; the workspace's MCP tools are neither offered nor dispatched.
    _client_tools_only = bool(backend_body.pop("portal_client_tools_only", False))
    if _client_tools_only or backend_body.get("tool_choice") == "none":
        effective_tools = []  # client-only tools, or a turn that asks for no tools
    effective_tools = apply_eval_scope(backend_body, effective_tools)
    effective_tools, _bite_allowlist = apply_bite_tool_scope(backend_body, effective_tools)
    # Per-model supports_tools lookup for both backend types — see
    # TASK_TOOL_SUPPORT_AUDIT_V1 §A4. The previous Ollama-default-true
    # logic caused tool-using workspaces to error when their fallback
    # chain landed on a non-tool-tagged Ollama model.
    backend_supports_tools = _model_supports_tools(target_model or "")
    # Strip any client-injected tools from the request body when the backend
    # model doesn't support tool calls — without this strip, Ollama returns
    # HTTP 400 "does not support tools" even for non-tool workspaces.
    if not backend_supports_tools:
        backend_body.pop("tools", None)
        backend_body.pop("tool_choice", None)
    # portal_no_tools: bench theory-pass flag — skip tool attachment entirely
    # so the model cannot call tools and must return prose (tool_choice=none
    # alone leaves tool definitions in the request, causing skeletal responses).
    _portal_no_tools = backend_body.pop("portal_no_tools", False)
    if _portal_no_tools:
        backend_body.pop("tools", None)
        backend_body.pop("tool_choice", None)
        _has_tools = False
    else:
        _has_tools = backend_supports_tools and (
            bool(effective_tools)
            or (_client_tools_only and bool(backend_body.get("tools")))
            or (_bite_allowlist is not None and bool(backend_body.get("tools")))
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

    if _has_tools and _client_tools_only:
        backend_body["tool_choice"] = backend_body.get("tool_choice") or "auto"
    elif _has_tools:
        from portal.platform.inference.tool_registry import tool_registry

        # The offer narrows the schema the model sees. effective_tools (returned
        # below) stays the workspace whitelist used to authorize dispatch.
        _offer_tools, _required_tools, _keep_client_tools = explicit_required_offer(
            backend_body.get("messages", []),
            effective_tools,
            backend_body.get("tool_choice"),
            _select_explicit_required_tools,
        )
        if _required_tools:
            backend_body["tool_choice"] = "required"
            logger.info(
                "Tool-call: workspace=%s explicit side-effect intent selected required tools=%s",
                workspace_id,
                _required_tools,
            )
        await tool_registry.refresh()
        filter_bite_client_tools(
            backend_body,
            _bite_allowlist,
            effective_tools,
            tool_registry.list_tool_names(),
        )
        tools_array = tool_registry.get_openai_tools(_offer_tools)
        # Merge client-injected tools with workspace tools — clients
        # (e.g. bench blue/purple) may inject domain-specific tools
        # that complement the workspace tools, not replace them.
        client_tools = backend_body.get("tools", []) if _keep_client_tools else []
        if not tools_array and _bite_allowlist is not None and client_tools:
            tools_array = list(client_tools)
        if tools_array:
            if client_tools:
                merge_client_tools(
                    tools_array,
                    client_tools,
                    tool_registry.list_tool_names(),
                    drop_portal_mirrors=_bite_allowlist is None,
                )
            backend_body["tools"] = tools_array
            backend_body["tool_choice"] = (
                backend_body.get("tool_choice")
                or _resolve_persona_tool_choice(persona_data)
                or WORKSPACES.get(workspace_id, {}).get("tool_choice")
                or "auto"
            )
            logger.info(
                "Tool-call: workspace=%s persona=%s exposed %d tools (merged)",
                workspace_id,
                persona,
                len(tools_array),
            )
        else:
            _has_tools = False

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
        close = getattr(frames, "aclose", None)
        if close is not None:
            await close()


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
        trace_note(backend=resolved_backend, model=resolved_model, outcome="ok", fallback=True)
        trace_span(
            "backend.selected",
            backend=resolved_backend,
            model=resolved_model,
            fallback=True,
        )

    _output_sent = False  # any content/reasoning/tool call reached the client
    _error_status: int | None = None
    _freed_ollama = False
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
        # oMLX rejected the prompt for memory it cannot reclaim from Ollama:
        # free Ollama's idle models and retry oMLX once before cascading to the
        # slower engine. The first attempt has already released the slot, and
        # release is idempotent, so the retry runs unslotted for those moments.
        if stream_failed and not _output_sent and not _freed_ollama and _error_buffer:
            _freed = await _free_ollama_for_capacity_retry(
                getattr(backend, "type", ""), _error_status or 0, _error_buffer
            )
            if _freed:
                _freed_ollama = True
                logger.info(
                    "oMLX capacity rejection for workspace=%s; freed Ollama %s, retrying oMLX",
                    workspace_id,
                    _freed,
                )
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
            for j, fb in enumerate(remaining):
                fb_last = j == len(remaining) - 1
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
                        continue
                    break
                if result is not None:
                    _record_fallback_route(result, fb)
                    data = json.loads(_as_bytes(result.body))
                    for frame in _json_completion_to_sse(
                        data,
                        workspace_id,
                        thinking_enabled=_thinking_enabled(body),
                        include_usage=stream_usage_requested(body),
                    ):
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
