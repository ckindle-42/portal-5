"""Route handler function bodies — no decorators.

Extracted from router_pipe.py during M6-A finish. Each function
is a route handler body; the ``@app.<method>`` decorators live in
``router/app.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.metadata
import json
import logging
import math
import os
import re
import time
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from typing import Any, cast

import httpx
from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from prometheus_client import generate_latest
from prometheus_client import values as _prom_values

from portal.platform.inference.cluster_backends import BackendRegistry
from portal.platform.inference.config import is_job_workspace, ollama_url
from portal.platform.inference.router import no_answer, placement, safety_guard
from portal.platform.inference.router.anthropic_compat import (
    anthropic_to_openai_body,
    openai_response_to_anthropic,
    openai_stream_to_anthropic_sse,
)
from portal.platform.inference.router.auth import _verify_admin_key, _verify_key
from portal.platform.inference.router.capacity_fallback import try_capacity_fallback
from portal.platform.inference.router.compliance_dates import (
    dated_answer,
    not_in_force,
    question_date,
)
from portal.platform.inference.router.concurrency import (
    RequestSlot,
)
from portal.platform.inference.router.context_budget import note_capacity_refusal
from portal.platform.inference.router.context_inject import (
    _is_owui_task_prompt,
    inject_recalled_memory,
    inject_retrieved_context,
)
from portal.platform.inference.router.correlation import get_correlation_id
from portal.platform.inference.router.council import (
    CouncilConfigError,
    prepare_council_request,
    run_council_review,
    stream_council_review,
)
from portal.platform.inference.router.disconnect import (
    ClosingStreamingResponse,
    cancel_on_disconnect,
)
from portal.platform.inference.router.eval_gate import (
    apply_backend_pin,
    bind_attached_images,
    bind_attached_uploads,
    bind_chat_id,
    bind_conversation_turns,
    bind_eval_scope,
)
from portal.platform.inference.router.lifespan import (
    _startup_time,
)
from portal.platform.inference.router.metrics import (
    _REGISTRY,
    _record_response_time,
    _requests_total,
    _turn_deadline_extended_total,
)
from portal.platform.inference.router.non_streaming import (
    BackendRequestError,
    _is_capacity_error,
    _run_non_streaming_chain,
    _try_non_streaming,
    is_omlx_capacity_refusal,
)
from portal.platform.inference.router.parallel_seat import release_omlx_fallback
from portal.platform.inference.router.preinject import (
    _apply_client_tools_only,
    _apply_no_tools_request,
    _apply_role_slash,
    _capture_current_turn_text,
    _inject_attached_files,
    _inject_requested_prompts,
    _inject_system_prompt_append,
    _inject_temporal_context,
    _inject_workspace_default_prompt,
    _resolve_auto_routing,
    _resolve_model_override,
    _resolve_persona_workspace,
    _resolve_text_seat_image_reroute,
    _resolve_vision_fallback,
    _resolve_workspace_variant,
    _role_variant_for_workspace,
    _selected_variant_name,
    _unpack_synthetic_workspace,
    take_handoff_notice,
)
from portal.platform.inference.router.refusal import (
    candidate_model,
    classify_refusal,
    fallback_blocked_by_primary,
    log_decision,
    wait_engine_idle,
)
from portal.platform.inference.router.state import (
    _record_daily_request,
    _record_error,
    _record_persona,
    _req_count_by_model,
    _request_count,
)
from portal.platform.inference.router.streaming import (
    _STREAM_ACTIVITY,
    _STREAM_ENGINE,
    _build_streaming_request,
    _completion_finish_chunk,
    _content_chunk,
    _EngineRequestRef,
    _error_terminal_frames,
    _prioritize_hinted_backend,  # noqa: F401  (re-exported: tests import it from handlers)
    _select_stream_fn,
    _select_streaming_backend,
    _stream_with_fallback,
    stream_usage_requested,
    terminal_usage_chunk,
)
from portal.platform.inference.router.streaming import (
    _with_room_for_omlx as _room,
)
from portal.platform.inference.router.trace import (
    capture as trace_capture,
)
from portal.platform.inference.router.trace import (
    current_portal_timings,
    finalize_trace,
    read_trace,
    recent_traces,
    start_timings,
    start_trace,
)
from portal.platform.inference.router.trace import (
    note as trace_note,
)
from portal.platform.inference.router.trace import (
    span as trace_span,
)
from portal.platform.inference.router.truncation import set_estimate as set_prompt_estimate
from portal.platform.inference.router.validation import empty_prompt_error, route_headers
from portal.platform.inference.router.workspaces import (
    _PERSONA_MAP,
    WORKSPACES,
    _configured_tool_hops,
)
from portal.platform.mcp_host.logging_config import log_user_content

logger = logging.getLogger(__name__)

# Set by lifespan — pushed in at startup, not captured at import time.
registry: BackendRegistry | None = None
_notification_dispatcher: Any = None


# ── Module constants ──────────────────────────────────────────────────────────
try:
    _PKG_VERSION = importlib.metadata.version("portal-5")
except importlib.metadata.PackageNotFoundError:
    _PKG_VERSION = "dev"

_startup_time_val: float = time.time()
_mp_registry_cache: Any = None
_mp_registry_dir_cache: str | None = None


def _prepend_notice_message(message: dict[str, Any], notice: str) -> None:
    content = message.get("content")
    if isinstance(content, str):
        message["content"] = f"{notice}{content}"
        return
    if isinstance(content, list):
        message["content"] = [{"type": "text", "text": notice}, *content]
        return
    message["content"] = notice.rstrip("\n")


def _prepend_notice_choices(data: dict[str, Any], notice: str) -> None:
    choices = data.get("choices")
    if not isinstance(choices, list):
        return
    for choice in choices:
        if isinstance(choice, dict) and isinstance(choice.get("message"), dict):
            _prepend_notice_message(choice["message"], notice)


def _json_with_handoff_notice(response: JSONResponse, notice: str) -> JSONResponse:
    try:
        data = json.loads(bytes(response.body))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return response
    if isinstance(data, dict):
        _prepend_notice_choices(data, notice)
    headers = {
        key: value
        for key, value in response.headers.items()
        if key.lower() not in {"content-length", "content-type"}
    }
    return JSONResponse(content=data, status_code=response.status_code, headers=headers)


async def _prefix_handoff_stream(
    source: AsyncIterable[str | bytes | memoryview], notice: str
) -> AsyncIterator[bytes]:
    try:
        if notice:
            yield _content_chunk("chatcmpl-handoff", "auto", notice)
        async for chunk in source:
            yield chunk.encode() if isinstance(chunk, str) else bytes(chunk)
    finally:
        await _close_async_iterator(source)


def _response_with_handoff_notice(response: Any) -> Any:
    """Prepend this turn's hand-off redirect to a JSON or SSE chat response."""
    notice = take_handoff_notice()
    if not notice:
        return response
    if isinstance(response, JSONResponse):
        return _json_with_handoff_notice(response, notice)
    if isinstance(response, StreamingResponse):
        response.body_iterator = _prefix_handoff_stream(response.body_iterator, notice)
        return response
    return response


def _stream_with_request_deadline(
    source: AsyncIterable[str | bytes | memoryview],
    timeout_s: float | None,
) -> AsyncIterable[str | bytes | memoryview]:
    if timeout_s is None:
        return source
    return _with_stream_deadline(source, timeout_s)


async def _with_tool_result_guard(
    source: AsyncIterable[str | bytes | memoryview], workspace_id: str, usage_wanted: bool
) -> AsyncIterator[str | bytes | memoryview]:
    try:
        async for frame in source:
            yield frame
    except safety_guard.ToolResultGuardError as exc:
        refusal = safety_guard.SafetyRefusalError(
            exc.hit, model=workspace_id, stream=True, usage_wanted=usage_wanted
        )
        safety_guard.record_refusal(refusal)
        async for frame in safety_guard._refusal_stream(refusal):
            yield frame
    finally:
        await _close_async_iterator(source)


async def _with_portal_timings(
    source: AsyncIterable[str | bytes | memoryview],
    *,
    usage_wanted: bool = False,
    workspace_id: str = "unknown",
    start_time: float | None = None,
    timeout_s: float | None = None,
) -> AsyncIterator[bytes]:
    """Add the closing usage guarantee (when requested) and one metadata-only
    timing frame immediately before the SSE terminator."""
    seen = {"usage": False, "done": False}
    notice = take_handoff_notice()

    def _closing_frames() -> Iterator[bytes]:
        if usage_wanted and not seen["usage"]:
            yield terminal_usage_chunk(None)
        timings = current_portal_timings()
        trace_note(portal_timings=timings)
        payload = {
            "id": get_correlation_id(),
            "object": "chat.completion.chunk",
            "choices": [],
            "portal_timings": timings,
        }
        yield ("data: " + json.dumps(payload, separators=(",", ":")) + "\n\n").encode()

    source_iter = _with_tool_result_guard(
        _stream_with_request_deadline(source, timeout_s), workspace_id, usage_wanted
    )
    try:
        if notice:
            yield _content_chunk("chatcmpl-handoff", "auto", notice)
        try:
            async for frame in _forward_stream_until_done(source_iter, _closing_frames, seen):
                yield frame
        except _TurnDeadlineExceededError as exc:
            async for frame in _turn_timeout_frames(workspace_id, exc.timeout_s, _closing_frames):
                yield frame
            seen["done"] = True
        except asyncio.CancelledError:
            _release_task_cancellation()
            async for frame in _abandoned_terminal_frames(
                workspace_id, "client disconnected", _closing_frames, reason="client_disconnect"
            ):
                yield frame
            seen["done"] = True
        except Exception:
            logger.warning("stream failed before a terminal frame", exc_info=True)
            async for frame in _abandoned_terminal_frames(
                workspace_id, "stream failed", _closing_frames, reason="stream_error"
            ):
                yield frame
            seen["done"] = True
    finally:
        await _close_async_iterator(source_iter)
    if not seen["done"]:
        for frame in _closing_frames():
            yield frame
        yield b"data: [DONE]\n\n"
    finalize_trace()


class _TurnDeadlineExceededError(Exception):
    """The response body exceeded its idle stall window."""

    def __init__(self, timeout_s: float) -> None:
        self.timeout_s = timeout_s


async def _forward_stream_until_done(
    source_iter: AsyncIterable[str | bytes | memoryview],
    closing_frames: Callable[[], Iterator[bytes]],
    seen: dict[str, bool],
) -> AsyncIterator[bytes]:
    """Forward one turn, recording usage and whether ``[DONE]`` was written."""
    async for chunk in source_iter:
        raw = chunk.encode() if isinstance(chunk, str) else bytes(chunk)
        if b'"usage"' in raw:
            seen["usage"] = True
        done_at = _sse_done_index(raw)
        if done_at >= 0:
            marker = b"data: [DONE]"
            before, separator, after = raw[:done_at], marker, raw[done_at + len(marker) :]
            if before:
                yield before
            for frame in closing_frames():
                yield frame
            yield separator + after
            seen["done"] = True
            return
        yield raw


def _release_task_cancellation() -> None:
    task = asyncio.current_task()
    if task is None:
        return
    while task.cancelling():
        task.uncancel()


async def _abandoned_terminal_frames(
    workspace_id: str,
    message: str,
    closing_frames: Callable[[], Iterator[bytes]],
    *,
    reason: str,
) -> AsyncIterator[bytes]:
    """Error content, the timing frame, one finish, one ``[DONE]``."""
    trace_note(outcome="error", turn_end_reason=reason)
    trace_span("stream.finished", outcome="error", reason=reason)
    frames = _error_terminal_frames(
        get_correlation_id() or "chatcmpl-stream-end",
        workspace_id,
        message,
    )
    for frame in frames[:-1]:
        yield frame
    for frame in closing_frames():
        yield frame
    yield frames[-1]


async def _turn_timeout_frames(
    workspace_id: str,
    timeout_s: float | None,
    closing_frames: Callable[[], Iterator[bytes]],
) -> AsyncIterator[bytes]:
    trace_note(outcome="timeout", turn_end_reason="request_timeout")
    trace_span("stream.deadline", reason="request_timeout", timeout_s=timeout_s)
    frames = _error_terminal_frames(
        get_correlation_id() or "chatcmpl-turn-timeout",
        workspace_id,
        f"turn deadline exceeded after {timeout_s:.0f}s",
    )
    for frame in frames[:-1]:
        yield frame
    for frame in closing_frames():
        yield frame
    yield frames[-1]


def _sse_done_index(raw: bytes) -> int:
    """Index of a protocol ``data: [DONE]`` line, or ``-1`` when the bytes are content."""
    marker = b"data: [DONE]"
    start = 0
    while True:
        idx = raw.find(marker, start)
        if idx < 0:
            return -1
        at_line = idx == 0 or raw[idx - 1] == 0x0A
        rest = raw[idx + len(marker) :]
        ends_line = not rest or rest[:1] in (b"\n", b"\r")
        if at_line and ends_line:
            return idx
        start = idx + 1


async def _close_async_iterator(source: Any) -> None:
    """Close ``source`` without starting an async generator that never ran."""
    close = getattr(source, "aclose", None)
    if close is not None:
        await close()


class _DetachedStreamBody:
    """Release a detached slot even when the response body never starts."""

    def __init__(
        self,
        slot: RequestSlot,
        source: AsyncIterable[str | bytes | memoryview],
    ) -> None:
        self._slot = slot
        self._source = source
        self._iterator: AsyncIterator[str | bytes | memoryview] | None = None
        self._released = False

    def __aiter__(self) -> AsyncIterator[str | bytes | memoryview]:
        if self._iterator is None:
            self._iterator = self._iterate()
        return self._iterator

    async def _iterate(self) -> AsyncIterator[str | bytes | memoryview]:
        try:
            async for chunk in self._source:
                yield chunk
        finally:
            try:
                await _close_async_iterator(self._source)
            finally:
                self._release()

    def _release(self) -> None:
        if self._released:
            return
        self._released = True
        self._slot.release()
        finalize_trace()

    async def aclose(self) -> None:
        if self._released:
            return
        try:
            if self._iterator is not None:
                await _close_async_iterator(self._iterator)
            else:
                await _close_async_iterator(self._source)
        finally:
            self._release()

    def __del__(self) -> None:
        if not self._released:
            self._release()


def _is_sse_comment(chunk: str | bytes | memoryview) -> bool:
    raw = chunk.encode() if isinstance(chunk, str) else bytes(chunk)
    stripped = raw.lstrip()
    return bool(stripped) and stripped.startswith(b":")


async def _with_stream_deadline(
    source: AsyncIterable[str | bytes | memoryview], idle_timeout_s: float
) -> AsyncIterator[str | bytes | memoryview]:
    last_activity = time.monotonic()

    def _touch() -> None:
        nonlocal last_activity
        last_activity = time.monotonic()

    ref = _EngineRequestRef()
    token_activity = _STREAM_ACTIVITY.set(_touch)
    token_engine = _STREAM_ENGINE.set(ref)
    iterator = source.__aiter__()
    queue: asyncio.Queue[Any] = asyncio.Queue()
    pump = asyncio.ensure_future(_pump_stream(iterator, queue))
    try:
        while True:
            remaining = (last_activity + idle_timeout_s) - time.monotonic()
            if remaining <= 0:
                if await _turn_still_working():
                    _touch()
                    continue
                raise _TurnDeadlineExceededError(idle_timeout_s)
            try:
                item = await asyncio.wait_for(queue.get(), remaining)
            except TimeoutError as idle:
                remaining = (last_activity + idle_timeout_s) - time.monotonic()
                if remaining > 0:
                    continue  # mark_stream_activity landed while the wait ran
                if await _turn_still_working():
                    _touch()
                    continue
                raise _TurnDeadlineExceededError(idle_timeout_s) from idle
            if item is None:
                return
            if isinstance(item, BaseException):
                raise item
            if not _is_sse_comment(item):
                _touch()
            yield item
    finally:
        # Releasing the engine stream outranks restoring a context we may not own.
        pump.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await pump
        await _close_async_iterator(iterator)
        with contextlib.suppress(ValueError):
            _STREAM_ACTIVITY.reset(token_activity)
        with contextlib.suppress(ValueError):
            _STREAM_ENGINE.reset(token_engine)


async def _pump_stream(
    iterator: AsyncIterator[str | bytes | memoryview], queue: asyncio.Queue[Any]
) -> None:
    """Drive the turn's stream into ``queue`` so the deadline can wait without
    cancelling it — firing the window into the read would abort the very engine
    request the lapse is supposed to judge."""
    try:
        async for chunk in iterator:
            await queue.put(chunk)
    except Exception as exc:
        await queue.put(exc)
    finally:
        await queue.put(None)


async def _turn_still_working() -> bool:
    """Liveness for a lapsed turn window: a pipeline tool dispatch for this
    request is the turn working (one chained CAD call runs minutes on an engine
    that holds nothing meanwhile), otherwise ask the engine."""
    from portal.platform.inference.tool_registry import dispatch_in_flight

    if dispatch_in_flight(get_correlation_id()):
        await asyncio.sleep(0)  # yield so the stream pump can advance while the tool runs
        return True
    return await _turn_engine_alive()


async def _turn_engine_alive() -> bool:
    """Whether the engine awaiting this turn's silent request still holds it.

    Wire silence cannot tell generating from dead (both engines suppress
    buffered tool-call markup until the call completes), so each lapse of the
    turn idle window asks the engine once; alive extends the window by a full
    ``request_timeout``, dead (or no engine request in flight) stalls as before.
    """
    ref = _STREAM_ENGINE.get()
    engines = tuple(dict.fromkeys(ref.engines.values())) if ref is not None else ()
    if not engines:
        return False
    from portal.platform.inference.router.backend_introspect import (
        _backend_type_for_url,
        turn_engine_alive,
    )

    results = await asyncio.gather(
        *(turn_engine_alive(url, model) for url, model in engines),
        return_exceptions=True,
    )
    for (url, model), alive in zip(engines, results, strict=True):
        if isinstance(alive, BaseException):
            logger.warning("turn deadline liveness probe failed for %s: %s", url, alive)
            continue
        if not alive:
            continue
        engine_type = _backend_type_for_url(url.split("/v1/")[0])
        _turn_deadline_extended_total.labels(engine=engine_type).inc()
        logger.info(
            "turn deadline lapsed but %s still holds the request (model=%s, corr=%s); extending",
            engine_type,
            model,
            get_correlation_id(),
        )
        return True
    return False


def _turn_timeout_s() -> float:
    return float(registry.request_timeout) if registry is not None else 300.0


def _timed_stream_response(
    response: Any,
    *,
    usage_wanted: bool = False,
    workspace_id: str = "unknown",
    start_time: float | None = None,
    timeout_s: float | None = None,
    slot: RequestSlot | None = None,
) -> Any:
    if isinstance(response, StreamingResponse):
        body = _with_portal_timings(
            response.body_iterator,
            usage_wanted=usage_wanted,
            workspace_id=workspace_id,
            start_time=start_time,
            timeout_s=timeout_s,
        )
        response.body_iterator = _DetachedStreamBody(slot, body) if slot is not None else body
    return response


async def health() -> dict[str, Any]:
    """GET /health — fast unauthenticated liveness probe.

    Used by Open WebUI's "test connection" button, Docker healthchecks, and
    Kubernetes readiness probes. ``status`` is ``"ok"`` if at least one backend
    is healthy, else ``"degraded"`` — deliberately not 503, since the problem
    is upstream (Ollama down), not the pipeline.

    Raises:
        HTTPException: 503 only when the backend registry isn't initialised
            yet (lifespan startup race).
    """
    if registry is None:
        raise HTTPException(status_code=503, detail="Backend registry not initialised")
    backends = registry.list_backends()
    healthy = registry.list_healthy_backends()
    return {
        "status": "ok" if healthy else "degraded",
        "version": _PKG_VERSION,
        "build_sha": os.environ.get("PORTAL_BUILD_SHA", "unknown"),
        "build_dirty": int(os.environ.get("PORTAL_BUILD_DIRTY", "-1") or -1),
        "backends_healthy": len(healthy),
        "backends_total": len(backends),
        "backends_checked": registry.health_checked,
        "workspaces": len(WORKSPACES),
    }


async def health_all() -> dict[str, Any]:
    """GET /health/all — aggregate diagnostic check across the full stack.

    Probes the pipeline, Ollama, and every MCP in ``tool_registry.MCP_SERVERS``
    in parallel with a per-probe 3s timeout via one shared
    ``httpx.AsyncClient``. Each value is the component's ``/health`` (or
    ``/api/tags`` for Ollama) JSON if 200, else a status dict.

    Returns:
        Dict keyed by component name.
    """
    from portal.platform.inference.tool_registry import MCP_SERVERS

    async def _probe(url: str, path: str) -> dict[str, Any]:
        try:
            r = await _health_client.get(f"{url}{path}")
            return (
                r.json() if r.status_code == 200 else {"status": "degraded", "code": r.status_code}
            )
        except Exception as e:
            return {"status": "down", "error": str(e)[:100]}

    async with httpx.AsyncClient(timeout=3) as _health_client:
        pipeline_result = {"pipeline": {"status": "ok"}}
        ollama_result = await _probe(
            ollama_url(),
            "/api/tags",
        )
        mcp_probes = {
            f"mcp_{server_id}": _probe(url, "/health") for server_id, url in MCP_SERVERS.items()
        }
        mcp_results_list = await asyncio.gather(*mcp_probes.values(), return_exceptions=True)
        mcp_results = dict(zip(mcp_probes.keys(), mcp_results_list, strict=True))

    return {**pipeline_result, "ollama": ollama_result, **mcp_results}


PORTAL5_ADMIN_KEY = os.environ.get("PORTAL5_ADMIN_KEY", os.environ.get("PIPELINE_API_KEY", ""))


async def admin_load_plan(
    request: Request, authorization: str | None = Header(None)
) -> dict[str, Any]:
    """POST /admin/load-plan — would these models fit in host memory together now?

    Body: ``{"models": [{"engine": "ollama"|"omlx", "model": "<id>"}, ...]}``.
    Batch callers (council, sweeps, eval harnesses) ask before fanning out and run
    in fit-sized waves instead of meeting load refusals. Pure measurement; see
    ``load_guard.LoadGuard.plan``. Regular API key.
    """
    _verify_key(authorization)
    from portal.platform.inference import load_guard

    body = await request.json()
    models = [(str(m.get("engine", "")), str(m.get("model", ""))) for m in body.get("models") or []]
    ollama = (
        next((b.url for b in registry.list_backends() if b.type == "ollama"), None)
        if registry
        else None
    )
    if load_guard.GUARD is None or not ollama:
        raise HTTPException(status_code=503, detail="load guard not initialised")
    return await load_guard.GUARD.plan(ollama.rstrip("/"), models)


async def admin_seat_fit(authorization: str | None = Header(None)) -> dict[str, Any]:
    """POST /admin/seat-fit — every production seat's projected bytes against the budget
    left when only the standard residents remain; flags seats that can never fit.

    Pure measurement (``load_guard.LoadGuard.seat_fit``); seats are listed, never
    changed. Regular API key.
    """
    _verify_key(authorization)
    from portal.platform.inference import load_guard
    from portal.platform.inference.router.seat_fit import annotate, production_seats

    ollama = (
        next((b.url for b in registry.list_backends() if b.type == "ollama"), None)
        if registry
        else None
    )
    if load_guard.GUARD is None or not ollama or registry is None:
        raise HTTPException(status_code=503, detail="load guard not initialised")
    report = await load_guard.GUARD.seat_fit(ollama.rstrip("/"), production_seats(registry))
    return annotate(report)


async def admin_co_resident_lease(
    request: Request, authorization: str | None = Header(None)
) -> Response:
    """POST /admin/co-resident-lease — hold a set's activity locks until the stream closes."""
    _verify_key(authorization)
    from portal.platform.inference import load_guard

    if load_guard.GUARD is None:
        raise HTTPException(status_code=503, detail="load guard not initialised")
    try:
        body = await request.json()
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="workspace_id is required") from None
    workspace_id = str(body.get("workspace_id") or "").strip() if isinstance(body, dict) else ""
    if not workspace_id:
        raise HTTPException(status_code=400, detail="workspace_id is required")
    try:
        end_lease = load_guard.GUARD.begin_co_resident_work(workspace_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    if end_lease is None:
        return PlainTextResponse("", status_code=204)

    async def lease_stream() -> AsyncIterator[bytes]:
        try:
            yield b"lease active\n"
            while not await request.is_disconnected():
                await asyncio.sleep(20)
                if not await request.is_disconnected():
                    yield b": active\n\n"
        finally:
            end_lease()

    return ClosingStreamingResponse(lease_stream(), media_type="text/event-stream")


async def admin_reclaim_idle_memory(
    request: Request, authorization: str | None = Header(None)
) -> dict[str, Any]:
    """Unload enough currently idle models to cover a queued job's memory shortfall.

    A missing or empty body means "reclaim every idle resident" (unbounded).
    ``{"need_gib": <float>}`` unloads up to that many GiB; ``{}`` returns 422.
    ``allow_recent: true`` lets a seat served within the reclaim shield be evicted.
    """
    _verify_key(authorization)
    from portal.platform.inference import load_guard

    raw = await request.body()
    allow_recent = False
    if not raw:
        need_bytes = float("inf")
    else:
        try:
            body = await request.json()
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid JSON body") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Request body must be a JSON object")
        if "need_gib" not in body:
            raise HTTPException(status_code=422, detail="need_gib must be a positive finite number")
        need_gib = body["need_gib"]
        if not isinstance(need_gib, (int, float)) or not math.isfinite(need_gib) or need_gib <= 0:
            raise HTTPException(status_code=422, detail="need_gib must be a positive finite number")
        allow_recent = body.get("allow_recent", False)
        if not isinstance(allow_recent, bool):
            raise HTTPException(status_code=422, detail="allow_recent must be a boolean")
        need_bytes = float(need_gib) * 1024**3
    ollama = (
        next((b.url for b in registry.list_backends() if b.type == "ollama"), None)
        if registry
        else None
    )
    if load_guard.GUARD is None or not ollama:
        raise HTTPException(status_code=503, detail="load guard not initialised")
    try:
        reclaim = await load_guard.GUARD.reclaim_idle_memory(
            ollama.rstrip("/"), need_bytes, allow_recent=allow_recent
        )
    except load_guard.LoadRefusedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="load guard could not inspect model memory"
        ) from exc
    return reclaim


async def admin_refresh_tools(authorization: str | None = Header(None)) -> dict[str, Any]:
    """POST /admin/refresh-tools — force a tool-registry refresh.

    Operator escape hatch to pick up MCP changes without waiting for the next
    scheduled refresh (bypasses the 1h TTL via ``refresh(force=True)``).
    Requires the admin key (``PORTAL5_ADMIN_KEY``), not the regular API key.

    Returns:
        ``{"refreshed": True, "tools_registered": int, "names": [str, ...]}``.
    """
    _verify_admin_key(authorization)
    from portal.platform.inference.tool_registry import tool_registry

    n = await tool_registry.refresh(force=True)
    return {"refreshed": True, "tools_registered": n, "names": tool_registry.list_tool_names()}


async def test_notifications(authorization: str | None = Header(None)) -> dict[str, Any]:
    """POST /notifications/test — fire a test alert and summary; report status.

    Sanity-check for notification configuration: dispatches one AlertEvent
    (labeled as test) and one SummaryEvent with live data. Requires
    ``NOTIFICATIONS_ENABLED=true`` at process start, else 503. ``channels``
    reports env-var config status; the ``results`` field is authoritative for
    actual deliverability.

    Returns:
        ``{"status": "ok", "results": {...}}``.

    Raises:
        HTTPException: 401 on bad auth, 503 when notifications are disabled.
    """
    _verify_key(authorization)

    if _notification_dispatcher is None:
        raise HTTPException(
            status_code=503,
            detail="Notification dispatcher not initialized (NOTIFICATIONS_ENABLED=false?)",
        )

    from portal.platform.inference.notifications.events import AlertEvent, EventType, SummaryEvent

    results: dict[str, Any] = {}

    # Fire a test alert
    alert = AlertEvent(
        type=EventType.BACKEND_DOWN,
        message="This is a test alert — Portal 5 notification test successful!",
        backend_id="test-backend",
    )
    try:
        await _notification_dispatcher.dispatch(alert)
        results["alert"] = "dispatched"
    except Exception as e:
        results["alert"] = f"error: {e}"

    # Fire a test summary (stats will be zeros/minimal for a test)
    summary = SummaryEvent(
        timestamp=datetime.now(UTC),
        report_date=datetime.now(UTC).strftime("%Y-%m-%d"),
        total_requests=sum(_request_count.values()),
        requests_by_workspace=dict(_request_count),
        healthy_backends=len(registry.list_healthy_backends()) if registry else 0,
        total_backends=len(registry.list_backends()) if registry else 0,
        uptime_seconds=time.time() - _startup_time if _startup_time else 0.0,
        requests_by_model=dict(_req_count_by_model),
        avg_tokens_per_second=0.0,
        total_input_tokens=0,
        total_output_tokens=0,
        avg_response_time_ms=0.0,
    )
    try:
        await _notification_dispatcher.dispatch(summary)
        results["summary"] = "dispatched"
    except Exception as e:
        results["summary"] = f"error: {e}"

    # Report per-channel configuration status
    results["channels"] = {
        "slack": "configured" if os.environ.get("SLACK_ALERT_WEBHOOK_URL") else "not configured",
        "telegram": "configured"
        if os.environ.get("TELEGRAM_ALERT_BOT_TOKEN")
        else "not configured",
        "email": "configured" if os.environ.get("SMTP_HOST") else "not configured",
        "pushover": "configured"
        if (os.environ.get("PUSHOVER_API_TOKEN") and os.environ.get("PUSHOVER_USER_KEY"))
        else "not configured",
        "webhook": "configured" if os.environ.get("WEBHOOK_URL") else "not configured",
    }

    # Report scheduler settings
    results["scheduler"] = {
        "enabled": os.environ.get("ALERT_SUMMARY_ENABLED", "true").lower() in ("true", "1", "yes"),
        "hour": int(os.environ.get("ALERT_SUMMARY_HOUR", "9")),
        "timezone": os.environ.get("ALERT_SUMMARY_TIMEZONE", "UTC"),
    }

    return {"status": "ok", "results": results}


async def admin_daily_summary(authorization: str | None = Header(None)) -> dict[str, Any]:
    """POST /admin/notifications/daily-summary — dispatch today's persisted report."""
    _verify_admin_key(authorization)
    from portal.platform.inference.router.lifespan import _notification_scheduler

    if _notification_scheduler is None:
        raise HTTPException(status_code=503, detail="Daily summary scheduler is not initialized")
    result = await _notification_scheduler._send_daily_summary(force=True, report_today=True)
    return result or {"status": "unavailable"}


async def metrics() -> PlainTextResponse:
    """GET /metrics — Prometheus-compatible exposition.

    Intentionally unauthenticated — metrics expose counts/categories, not
    credentials or message content, and auth would burden Prometheus config.

    Combines hand-rolled gauges (backends healthy/total, uptime, workspaces)
    with the ``prometheus_client`` registry — the in-process ``_REGISTRY``
    (single-worker) or a cached ``MultiProcessCollector`` over the multiproc
    dir (``PROMETHEUS_MULTIPROC_DIR``). The collector reads disk files on each
    call, so caching the registry never serves stale data. ``os.makedirs`` is
    idempotent (prometheus_client doesn't create the parent dir).

    Returns:
        ``PlainTextResponse`` with Prometheus exposition format.

    Raises:
        HTTPException: 503 when the registry isn't yet initialised.
    """
    uptime = time.time() - _startup_time
    if registry is None:
        raise HTTPException(status_code=503, detail="Backend registry not initialised")
    healthy = len(registry.list_healthy_backends())
    total = len(registry.list_backends())

    lines = [
        "# HELP portal_backends_healthy Number of healthy production backends",
        "# TYPE portal_backends_healthy gauge",
        f"portal_backends_healthy {healthy}",
        "# HELP portal_backends_total Total registered production backends",
        "# TYPE portal_backends_total gauge",
        f"portal_backends_total {total}",
        "# HELP portal_uptime_seconds Process uptime in seconds",
        "# TYPE portal_uptime_seconds gauge",
        f"portal_uptime_seconds {uptime:.1f}",
        "# HELP portal_workspaces_total Number of configured workspaces",
        "# TYPE portal_workspaces_total gauge",
        f"portal_workspaces_total {len(WORKSPACES)}",
    ]
    # Refresh oMLX cache gauges before exposition; never break /metrics.
    try:
        from portal.platform.inference.router.backend_introspect import (
            refresh_omlx_cache_metrics,
        )

        await refresh_omlx_cache_metrics()
    except Exception:
        logger.debug("oMLX cache metrics refresh failed", exc_info=True)

    # Hand-rolled gauges + prometheus_client registry; use the multiprocess
    # collector when PROMETHEUS_MULTIPROC_DIR is set. The registry is cached —
    # MultiProcessCollector reads from disk files on each call.
    global _mp_registry_cache, _mp_registry_dir_cache
    mp_dir = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    # Env set after import leaves in-process collectors writing no files: trust the real mode.
    in_process = not getattr(_prom_values.ValueClass, "_multiprocess", False)
    if mp_dir and not in_process:
        # prometheus_client writes per-pid files but doesn't create the parent
        # dir — without this the first scrape after worker fork 500s.
        os.makedirs(mp_dir, exist_ok=True)
        if _mp_registry_cache is None or _mp_registry_dir_cache != mp_dir:
            from prometheus_client import CollectorRegistry as _CollectorRegistry
            from prometheus_client import multiprocess

            _mp_registry_cache = _CollectorRegistry()
            multiprocess.MultiProcessCollector(_mp_registry_cache)  # type: ignore[no-untyped-call]  # prometheus_client stub lacks __init__ annotation
            _mp_registry_dir_cache = mp_dir
        prometheus_output = generate_latest(_mp_registry_cache).decode("utf-8")
    else:
        prometheus_output = generate_latest(_REGISTRY).decode("utf-8")
    return PlainTextResponse("\n".join(lines) + "\n" + prometheus_output)


def _model_entry(
    model_id: str, ws_cfg: dict[str, Any], ts: int, category_id: str | None = None
) -> dict[str, Any]:
    """One /v1/models entry; category derives from ``category_id`` (a synthetic id uses its base)."""
    derive_id = category_id or model_id
    is_benchmark = derive_id.startswith("bench-")
    if is_benchmark:
        category = "benchmark"
    elif derive_id.startswith("auto-"):
        category = derive_id[5:]  # strip "auto-"
    else:
        category = derive_id
    category = ws_cfg.get("category", category)
    return {
        "id": model_id,
        "object": "model",
        "created": ts,
        "owned_by": "portal-5",
        "name": ws_cfg["name"],
        "description": ws_cfg.get("description", ""),
        "category": category,
        "tags": ws_cfg.get("tags", [category]),
        "tools": ws_cfg.get("tools", []),
        "is_benchmark": is_benchmark,
    }


def _exposed_variant_models(
    base_id: str, base_cfg: dict[str, Any], ts: int
) -> list[dict[str, Any]]:
    """One entry per OWUI-exposed variant of ``base_id``, module-gated like the serving path."""
    from portal.platform.inference.config import load_portal_config, merge_workspace_variant
    from portal.platform.modules import is_workspace_disabled

    spec = load_portal_config().workspaces.get(base_id)
    if spec is None:
        return []
    entries = []
    for vid, vcfg in spec.variants.items():
        # Absence of the key on a variant is not a declaration — only an
        # explicit expose_to_owui: true exposes it.
        if vcfg.get("expose_to_owui") is not True:
            continue
        synthetic_id = f"{base_id}::{vid}"
        if is_workspace_disabled(synthetic_id):
            continue
        entries.append(
            _model_entry(
                synthetic_id,
                merge_workspace_variant(base_cfg, vcfg),
                ts,
                category_id=base_id,
            )
        )
    return entries


async def list_models(authorization: str | None = Header(None)) -> dict[str, Any]:
    """GET /v1/models — OpenAI-compatible model catalogue.

    One entry per ``WORKSPACES`` key, one per OWUI-exposed variant under its synthetic
    ``base::variant`` id, plus one entry per IDE-curated persona
    (``ide_expose: true``). Portal 5 is Open WebUI's sole model source — OWUI
    sees workspaces as models, and the user's pick becomes the ``model`` field
    that ``chat_completions`` routes on. Persona entries keep this endpoint
    consistent with ``opencode.jsonc``'s curated picker without exposing the
    full persona catalogue.

    Per-entry fields: ``id`` (workspace key or persona slug), ``name``,
    ``category`` (derived from the id, overridable via ``category:``), ``tags``
    (default ``[category]``), ``tools`` (workspace default whitelist),
    ``is_benchmark`` (``bench-*`` workspaces only), ``is_persona``
    (IDE-curated personas).

    Authenticated because the response reveals operational config.

    Returns:
        ``{"object": "list", "data": [...]}`` — OpenAI-spec shape.

    Raises:
        HTTPException: 401 on bad auth.
    """
    _verify_key(authorization)
    ts = int(time.time())
    models = []
    for ws_id, ws_cfg in WORKSPACES.items():
        models.append(_model_entry(ws_id, ws_cfg, ts))
        models.extend(_exposed_variant_models(ws_id, ws_cfg, ts))
    for slug, persona in _PERSONA_MAP.items():
        if not getattr(persona, "ide_expose", False):
            continue
        models.append(
            {
                "id": slug,
                "object": "model",
                "created": ts,
                "owned_by": "portal-5",
                "name": persona.name,
                "description": f"Portal persona: {persona.name}",
                "category": persona.category,
                "tags": persona.tags or [persona.category],
                "tools": [],
                "is_benchmark": False,
                "is_persona": True,
            }
        )
    return {"object": "list", "data": models}


async def list_registered_tools(authorization: str | None = Header(None)) -> dict[str, Any]:
    """GET /v1/tools — the tool names the registry currently serves, without refreshing it.

    A client that scopes its own tool offer (the personal lane's pre-flight) needs to know
    which tools the Pipeline actually registered, not which disk config lists: an MCP that
    failed discovery is absent here while ``config/portal.yaml`` still names its tools.

    Authenticated because the roster reveals operational config.

    Returns:
        ``{"object": "list", "data": [name, ...]}``.

    Raises:
        HTTPException: 401 on bad auth.
    """
    _verify_key(authorization)
    from portal.platform.inference.tool_registry import tool_registry

    return {"object": "list", "data": tool_registry.list_tool_names()}


async def list_backends_endpoint(authorization: str | None = Header(None)) -> dict[str, Any]:
    """GET /v1/backends — diagnostic view of every registered backend.

    Returns ``{id, type, group, url, models, healthy, last_check}`` per
    backend. Not part of the OpenAI API surface; used by the UAT driver and
    operator tooling. Authenticated via ``_verify_key``.

    Returns:
        ``{"object": "list", "data": [...]}``.

    Raises:
        HTTPException: 401 on bad auth, 503 when the registry isn't
            yet initialised.
    """
    _verify_key(authorization)
    if registry is None:
        raise HTTPException(status_code=503, detail="Backend registry not initialised")
    return {
        "object": "list",
        "data": [
            {
                "id": b.id,
                "type": b.type,
                "group": b.group,
                "url": b.url,
                "models": b.models,
                "healthy": b.healthy,
                "last_check": b.last_check,
            }
            for b in registry.list_backends()
        ],
    }


def _order_candidates(candidates: list[Any], workspace_id: str, registry: Any) -> list[Any]:
    """Hot-seat order, then put a declared parallel seat back on its batching engine."""
    from portal.platform.inference.router.parallel_seat import prefer_batching_engine

    model_hint = WORKSPACES.get(workspace_id, {}).get("model_hint", "")
    ordered = (
        list(candidates)
        if is_job_workspace(workspace_id)
        else placement.protect_hot_seat(
            candidates,
            workspace_id,
            model_hint,
            getattr(registry, "hot_seat_protect_s", 0.0),
        )
    )
    return prefer_batching_engine(
        placement.prefer_ollama_for_compliance_council(
            ordered,
            workspace_id,
            model_hint,
        ),
        workspace_id,
    )


async def _prefer_warm_ollama_if_omlx_busy(
    candidates: list[Any], workspace_id: str, model_hint: str
) -> list[Any]:
    """Reorder only when a serving oMLX peer is busy and Ollama is warm and idle."""
    if not candidates or not model_hint or "::model=" in workspace_id:
        return candidates
    head = next((b for b in candidates if b.resolve_model(model_hint) is not None), None)
    ollama = next(
        (b for b in candidates if b.type == "ollama" and b.resolve_model(model_hint) is not None),
        None,
    )
    if head is None or head.type != "omlx" or ollama is None:
        return candidates

    from portal.platform.inference import load_guard

    guard = load_guard.GUARD
    ollama_model = ollama.resolve_model(model_hint)
    if guard is None or not guard.enabled() or ollama_model is None:
        return candidates
    if not await guard.omlx_engine_busy(timeout_s=0.25):
        return candidates
    try:
        async with httpx.AsyncClient(timeout=0.5) as client:
            response = await client.get(f"{ollama.url.rstrip('/')}/api/ps")
        if response.status_code != 200:
            return candidates
        payload = response.json()
        if not isinstance(payload, dict):
            return candidates
        loaded = payload.get("models") or []
        if not isinstance(loaded, list):
            return candidates
    except Exception:
        return candidates
    from portal.platform.inference.model_names import model_key

    if not any(
        isinstance(model, dict)
        and model_key(str(model.get("name") or "")) == model_key(ollama_model)
        for model in loaded
    ):
        return candidates
    if guard.active(load_guard.OLLAMA, ollama_model):
        return candidates
    reordered = placement.prefer_resident_ollama_when_omlx_busy(
        candidates,
        workspace_id,
        model_hint,
        omlx_busy=True,
        ollama_resident_idle=True,
    )
    if reordered != candidates:
        logger.info(
            "busy-aware routing: workspace=%s omlx=busy ollama=%s model=%s resident=idle",
            workspace_id,
            ollama.id,
            ollama_model,
        )
    return reordered


def _reject_disabled_workspace(workspace_id: str) -> None:
    """Same 404 a disabled workspace gets today, for a workspace or ``engine::variant``."""
    from portal.platform.modules import is_workspace_disabled

    if is_workspace_disabled(workspace_id):
        raise HTTPException(
            status_code=404,
            detail=f"Workspace '{workspace_id}' is disabled (module not enabled).",
        )


def _note_incoming_request(body: dict[str, Any]) -> None:
    """Record the client model before the guard. A refusal never reaches route resolution,
    and an OWUI title/tag task that trips the guard must already be marked ``owui_task``
    or a recency matcher grades the refusal instead of the served turn."""
    model = body.get("model")
    trace_note(requested=str(model) if isinstance(model, str) and model else "auto")
    messages = body.get("messages")
    if isinstance(messages, list) and _is_owui_task_prompt(messages):
        trace_note(owui_task=True)


async def _parse_request_body(request: Request, slot: RequestSlot) -> dict[str, Any]:
    """Parse the body and hold the chat-turn lease before any routing work starts."""
    body = await _parse_and_guard_body(request)
    if no_answer.is_chat_ui(request.headers, body):
        slot.hold_chat_lease()
    return body


async def _parse_and_guard_body(request: Request) -> dict[str, Any]:
    """Parse the chat body: 400 on an empty prompt, SafetyRefusalError on a hard-line hit."""
    try:
        body: dict[str, Any] = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from None
    _empty_prompt = empty_prompt_error(body)
    if _empty_prompt is not None:
        raise HTTPException(status_code=400, detail=_empty_prompt)
    _note_incoming_request(body)
    hit = safety_guard.check_body(body)
    if hit is not None:
        raise safety_guard.SafetyRefusalError(
            hit,
            model=str(body.get("model") or "auto"),
            stream=bool(body.get("stream", False)),
            usage_wanted=stream_usage_requested(body),
        )
    return body


async def _acquire_workspace_slot(
    request: Request, slot: RequestSlot, workspace_id: str, body: dict[str, Any]
) -> None:
    """Hold chat priority for a person-facing turn; background job turns wait."""
    await slot.acquire_workspace(
        workspace_id,
        chat=no_answer.is_chat_ui(request.headers, body) or not is_job_workspace(workspace_id),
        disconnected=request.is_disconnected,
    )


async def _resolve_request_route(
    request: Request,
    slot: RequestSlot,
) -> tuple[str, dict[str, Any], bool, str, list[Any]]:
    """Resolve the request's workspace + context and select backend candidates.

    Phases 2-7 of ``chat_completions``: parse the body, resolve a persona
    slug to its workspace, run auto-routing for ``auto``, apply the
    auto-vision text-only fallback, unpack synthetic ``base::variant`` ids,
    gate on module state, apply variant/model overrides, reroute image turns
    off text-only seats to auto-vision, inject temporal / system-prompt /
    file-attachment / memory context, acquire the per-workspace semaphore,
    record counters, and select healthy backend candidates for the resolved
    workspace.

    Returns:
        ``(workspace_id, body, stream, persona, candidates)``.
    """
    if registry is None:
        raise HTTPException(status_code=503, detail="Backend registry not initialised")

    body = await _parse_request_body(request, slot)
    current_turn_text = _capture_current_turn_text(body)
    workspace_id = body.get("model") or "auto"
    _original_model_id = workspace_id
    _messages = body.get("messages")
    if isinstance(_messages, list) and _is_owui_task_prompt(_messages):
        # OWUI's title/tag/follow-up generation is an ordinary chat turn on the same
        # workspace, seconds after the real one: mark it so a trace matched by
        # workspace + recency (bench_security_qat.newest_trace, qat _trace_row_matches)
        # cannot grade the task call instead of the turn.
        trace_note(owui_task=True)
    # Phase 2: Resolve persona slug → workspace_model (e.g. "dailydriver" → "auto-daily")
    workspace_id = _resolve_persona_workspace(workspace_id)
    stream = body.get("stream", False)

    # Phase 3: Content-aware routing for 'auto' — LLM intent classification,
    # falling back to weighted keyword scoring.
    _route_body, role_slug = _apply_role_slash(body)
    workspace_id = await _resolve_auto_routing(
        workspace_id,
        _route_body.get("messages", []),
        current_turn_text=current_turn_text,
        requested_model=_original_model_id,
        **({"chat_id": body["chat_id"]} if isinstance(body.get("chat_id"), str) else {}),
    )

    # Phase 4: auto-vision text-only fallback — reroute to auto-reasoning when
    # no image_url is present in the request.
    workspace_id, body = _resolve_vision_fallback(workspace_id, body)

    # Phase 4a: unpack the canonical "base::variant" synthetic form before
    # Gate 4 so the gate sees the real workspace's module state.
    workspace_id, _alias_variant = _unpack_synthetic_workspace(workspace_id)

    # Gate 4: disabled engine, then disabled variant. The engine stays up.
    _reject_disabled_workspace(workspace_id)
    _variant_param = (
        request.query_params.get("variant")
        or _alias_variant
        or _role_variant_for_workspace(body, workspace_id)
    )
    _variant = _selected_variant_name(_original_model_id, _variant_param)
    if _variant:
        _reject_disabled_workspace(f"{workspace_id}::{_variant}")

    # Phase 4b: apply a named variant override. Priority: explicit ?variant=
    # query param, else the legacy alias's implied variant, else the persona's
    # declared variant. A variant can only narrow behavior within an
    # already-permitted workspace, never grant access to a disabled one.
    workspace_id = _resolve_workspace_variant(
        _original_model_id,
        workspace_id,
        _variant_param,
    )

    # Phase 4c: explicit ?model=<hint> query param overrides the resolved
    # model_hint, bounded to the known model catalog (unrecognized = silent
    # no-op). A persona's model_pin applies through the same mechanism; an
    # explicit ?model= always wins over the pin.
    _persona_for_pin = _PERSONA_MAP.get(_original_model_id)
    _model_pin = _persona_for_pin.model_pin if _persona_for_pin else None
    workspace_id = _resolve_model_override(
        workspace_id, request.query_params.get("model") or _model_pin
    )

    # Phase 4d: image turns on a text-only seat reroute to auto-vision — the
    # mirror of Phase 4. Deliberately after 4b/4c: the seat check must see the
    # effective model_hint (a text-only variant on a vision base reroutes too).
    workspace_id, body = _resolve_text_seat_image_reroute(workspace_id, body)

    body = await _prepare_request_context(_original_model_id, workspace_id, body)

    # Phase 6b: strict-seat enforcement (TASK_AUTO_COUNCIL_PIPELINE_REVISIT_V1
    # P1.2/P1.3), opt-in per request via portal_strict_seat -- NOT a global
    # default, so ordinary general-chat fallback (a KNOWN workspace's
    # preferred backend being unhealthy, degrading to the general group) is
    # untouched; that still happens below via get_backend_candidates /
    # _try_non_streaming's own ladder. This only closes the specific hole
    # the task's two live probes demonstrated: a `model` value that matches
    # NO known workspace/variant at all. Unchecked, get_backend_candidates
    # silently clamps that to the configured fallback_group's backends, and
    # _try_non_streaming/streaming then serve from that backend's models[0]
    # -- a 200 with a completely unrelated model, not an error. A caller
    # that needs an exact seat sets this flag on every pipeline-mode
    # request (security's agentic_blue_eval._call_model does, alongside its
    # own client-side is_addressable() pre-check -- this is defense in
    # depth, not a replacement for it). Popped here so it never reaches a
    # backend as a stray request field.
    if body.pop("portal_strict_seat", False) and workspace_id not in WORKSPACES:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Unaddressable workspace/seat {workspace_id!r} for a strict-seat "
                "request -- no matching workspace/variant binding in "
                "config/portal.yaml. Refusing to fall back to the routing group's "
                "first model."
            ),
        )

    # Per-workspace semaphore + gauge
    await _acquire_workspace_slot(request, slot, workspace_id, body)

    _request_count[workspace_id] = _request_count.get(workspace_id, 0) + 1
    _record_daily_request(
        workspace_id, "ui" if no_answer.is_chat_ui(request.headers, body) else "api"
    )
    _requests_total.labels(workspace=workspace_id).inc()
    slot.mark_active()

    # A slash-command role is the selected persona within the chosen workspace.
    persona = role_slug or body.get("model") or "auto"

    candidates = registry.get_backend_candidates(workspace_id)
    if not candidates:
        raise HTTPException(
            status_code=503,
            detail=(
                "No healthy backends available. "
                "Ensure Ollama is running and a model is pulled. "
                "Check config/backends.yaml."
            ),
        )

    # Eval arm pin (portal_backend) before hot-seat protection: a pinned arm
    # measures exactly one backend, so the ladder must not widen the list again.
    model_hint = str(WORKSPACES.get(workspace_id, {}).get("model_hint") or "")
    requested_pin = body.get("portal_backend")
    registered = isinstance(requested_pin, str) and any(
        backend.id == requested_pin for backend in registry.list_backends()
    )
    if (
        registered
        and all(candidate.id != requested_pin for candidate in candidates)
        # Another worker may already have probed this engine healthy; this
        # worker's candidate list is only as fresh as its last cycle.
        and await registry.refresh_backend_health(str(requested_pin))
    ):
        candidates = registry.get_backend_candidates(workspace_id)
    candidates = apply_backend_pin(body, candidates, model_hint)

    # Hot-seat prefix-cache protection, then a parallel seat returns to its batching engine.
    candidates = _order_candidates(candidates, workspace_id, registry)
    candidates = await _prefer_warm_ollama_if_omlx_busy(candidates, workspace_id, model_hint)

    trace_span(
        "route.resolved",
        requested=_original_model_id,
        workspace=workspace_id,
        stream=bool(stream),
        candidates=len(candidates),
    )
    trace_note(requested=_original_model_id, workspace=workspace_id, persona=persona)
    trace_capture(messages=body.get("messages", []))
    log_user_content(
        logger,
        "Pipeline chat request",
        workspace=workspace_id,
        requested=_original_model_id,
        stream=bool(stream),
        prompt=current_turn_text,
    )

    return workspace_id, body, stream, persona, candidates


async def _prepare_request_context(
    original_model_id: str, workspace_id: str, body: dict[str, Any]
) -> dict[str, Any]:
    is_bite = "portal_bite_tools" in body
    if not is_bite:
        body = _apply_no_tools_request(body)
        body = _apply_client_tools_only(workspace_id, body)
        body = _inject_requested_prompts(original_model_id, body)
        body = _inject_temporal_context(workspace_id, body)
        body = _inject_workspace_default_prompt(workspace_id, body)
        body = _inject_system_prompt_append(workspace_id, body)
        body = _inject_attached_files(body)
    bind_eval_scope(body)
    bind_attached_uploads(body)
    bind_attached_images(body)
    bind_chat_id(body)
    bind_conversation_turns(body)
    if is_bite:
        return body
    correlation_id = get_correlation_id()
    body = await inject_recalled_memory(workspace_id, body, correlation_id)
    return await inject_retrieved_context(workspace_id, body, correlation_id)


async def _dispatch_council(
    workspace_id: str,
    body: dict[str, Any],
    stream: bool,
    persona: str,
    slot: RequestSlot,
    start_time: float,
) -> Any | None:
    """Handle the council-routing path for workspaces that declare a council config.

    Returns a streaming or JSON response when the workspace declares a
    ``council`` block, else ``None`` so the caller proceeds to the normal
    non-streaming / streaming branches.
    """
    council_cfg = WORKSPACES.get(workspace_id, {}).get("council")
    if not council_cfg:
        return None
    # This handler is only reached after _verify_key, so a per-request council
    # override is limited to authenticated pipeline callers.
    try:
        council_cfg = prepare_council_request(council_cfg, body)
    except CouncilConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    logger.info(
        "Council routing: workspace=%s reviewers=%d stream=%s",
        workspace_id,
        len(council_cfg.get("members") or []),
        stream,
    )
    synth_model = str(council_cfg.get("synthesizer_model", "council"))
    _record_persona(persona, synth_model)
    if stream:
        return ClosingStreamingResponse(
            stream_council_review(
                body,
                council_cfg,
                slot.detach(),
                registry=registry,
                workspace_id=workspace_id,
            ),
            media_type="text/event-stream",
            headers={"x-portal-route": f"{workspace_id};council;{synth_model}"},
        )

    completion = await run_council_review(
        body,
        council_cfg,
        registry=registry,
        workspace_id=workspace_id,
    )
    _record_response_time(
        completion.model,
        workspace_id,
        time.monotonic() - start_time,
    )
    return JSONResponse(
        content=completion.data,
        headers={"x-portal-route": (f"{workspace_id};{completion.backend_id};{completion.model}")},
    )


async def _give_up(
    workspace_id: str,
    body: dict[str, Any],
    exc: BackendRequestError | None,
    reasons: list[str],
    persona: str = "",
) -> JSONResponse:
    """End a request no candidate could serve: a chat UI gets a completion, a program the status."""
    if not no_answer.chat_ui():
        no_answer.record_api(workspace_id, reasons, path="non_streaming")
        raise HTTPException(
            status_code=exc.status_code if exc else 502,
            detail=(
                exc.detail
                if exc
                else "All backends failed"
                + (f" — {'; '.join(reasons)}" if reasons else " — check server logs")
            ),
        )
    fallback = await try_capacity_fallback(
        workspace_id, body, reasons, persona=persona, dispatch=_try_non_streaming
    )
    if fallback is not None:
        return fallback
    text = await no_answer.chat_reply(
        workspace_id, no_answer.workspace_model(workspace_id, body), reasons, path="non_streaming"
    )
    trace_note(outcome="no_answer")
    return JSONResponse(
        content=no_answer.completion(workspace_id, text),
        headers={"x-portal-route": f"{workspace_id};;"},
    )


def _memory_failure_seen(
    capacity_exc: BackendRequestError | None, tried: dict[tuple[str, str], str]
) -> bool:
    """Whether the primary attempt failed on engine memory rather than request shape."""
    if capacity_exc is not None and _is_capacity_error(capacity_exc.detail):
        return True
    return any(_is_capacity_error(value or "") for value in tried.values())


def _memory_refusal_detail(
    capacity_exc: BackendRequestError | None, tried: dict[tuple[str, str], str]
) -> tuple[int | None, str]:
    """The status and detail of the primary's engine memory refusal."""
    if capacity_exc is not None:
        return capacity_exc.status_code, capacity_exc.detail
    detail = next((value for value in tried.values() if _is_capacity_error(value or "")), "")
    return None, detail


async def _ns_dispatch_success(
    backend: Any,
    result: Any,
    workspace_id: str,
    persona: str,
    start_time: float,
    body: dict[str, Any],
    ns_chain: list[dict[str, Any]],
) -> JSONResponse:
    """Record a successful non-streaming candidate and apply a configured chain."""
    await release_omlx_fallback(backend, workspace_id)
    route_header = result.headers.get("x-portal-route", ";;")
    resolved_model = route_header.split(";")[2] if len(route_header.split(";")) > 2 else "unknown"
    trace_note(backend=backend.id, model=resolved_model, outcome="ok")
    trace_span("backend.selected", backend=backend.id, model=resolved_model)
    _record_response_time(
        resolved_model,
        workspace_id,
        time.monotonic() - start_time,
    )
    _record_persona(persona, resolved_model)
    if ns_chain:
        primary_data = result.body
        if isinstance(primary_data, bytes):
            import json as _json

            primary_data = _json.loads(primary_data)
        elif isinstance(primary_data, memoryview):
            import json as _json

            primary_data = _json.loads(primary_data.tobytes())
        primary_text = str(
            primary_data.get("choices", [{}])[0].get("message", {}).get("content", "")
        )
        return await _run_non_streaming_chain(
            primary_text=primary_text,
            chain=ns_chain,
            backend=backend,
            body=body,
            workspace_id=workspace_id,
            primary_data=primary_data,
            primary_model=resolved_model,
        )
    return cast(JSONResponse, result)


async def _retry_primary_for_blocked_ns_fallback(
    *,
    primary: Any,
    primary_model: str,
    backend: Any,
    fb_model: str,
    evidence: str,
    capacity_exc: BackendRequestError | None,
    refusal_status: int | None,
    workspace_id: str,
    body: dict[str, Any],
    persona: str,
    start_time: float,
    configured_hops: int | None,
    ns_chain: list[dict[str, Any]],
) -> tuple[bool, JSONResponse | None, BackendRequestError | None, bool]:
    """Retry primary after a transient drain; if it still refuses, allow fallback."""
    await wait_engine_idle(primary, primary_model, workspace_id=workspace_id)
    logger.info(
        "fallback %s:%s cannot fit beside primary %s; retrying primary instead (workspace=%s)",
        getattr(backend, "type", ""),
        fb_model,
        primary_model,
        workspace_id,
    )
    try:
        result = await _try_non_streaming(
            primary,
            body,
            workspace_id,
            start_time,
            enforce_hint=True,
            persona=persona,
            tried=None,
            **({"max_hops": configured_hops} if configured_hops is not None else {}),
        )
    except BackendRequestError as retry_exc:
        # Non-capacity failures still allow the fallback (see report: raw raise escapes dispatch).
        if is_omlx_capacity_refusal(retry_exc.status_code, retry_exc.detail):
            capacity_exc = retry_exc
        result = None
    if result is not None:
        response = await _ns_dispatch_success(
            primary,
            result,
            workspace_id,
            persona,
            start_time,
            body,
            ns_chain,
        )
        return True, response, capacity_exc, True
    log_decision(
        "fallback_allowed",
        f"primary retry refused after drain: {evidence}",
        workspace_id=workspace_id,
        engine=getattr(backend, "type", ""),
        model=fb_model,
        status=refusal_status,
    )
    trace_span("backend.attempt", backend=backend.id, outcome="fallback_allowed")
    return False, None, capacity_exc, True


async def _handle_blocked_ns_fallback(
    *,
    primary: Any,
    primary_model: str,
    backend: Any,
    capacity_exc: BackendRequestError | None,
    refusal_status: int | None,
    refusal_detail: str,
    primary_retried: bool,
    workspace_id: str,
    body: dict[str, Any],
    persona: str,
    start_time: float,
    configured_hops: int | None,
    ns_chain: list[dict[str, Any]],
) -> tuple[bool, JSONResponse | None, BackendRequestError | None, bool]:
    """Block a fallback only for unretried transient contention; retry primary first."""
    decision = await classify_refusal(
        primary, primary_model, refusal_status, refusal_detail, workspace_id=workspace_id
    )
    log_decision(
        "fallback_gate",
        f"{decision.kind} {decision.evidence}",
        workspace_id=workspace_id,
        engine=getattr(primary, "type", ""),
        model=primary_model,
        status=refusal_status,
    )
    if decision.kind != "transient_contention" or primary_retried:
        return False, None, capacity_exc, primary_retried
    fb_model = candidate_model(backend, workspace_id)
    blocked, evidence = await fallback_blocked_by_primary(
        primary, primary_model, backend, fb_model, workspace_id=workspace_id
    )
    if not blocked:
        return False, None, capacity_exc, primary_retried
    log_decision(
        "fallback_blocked",
        evidence,
        workspace_id=workspace_id,
        engine=getattr(backend, "type", ""),
        model=fb_model,
        status=refusal_status,
    )
    return await _retry_primary_for_blocked_ns_fallback(
        primary=primary,
        primary_model=primary_model,
        backend=backend,
        fb_model=fb_model,
        evidence=evidence,
        capacity_exc=capacity_exc,
        refusal_status=refusal_status,
        workspace_id=workspace_id,
        body=body,
        persona=persona,
        start_time=start_time,
        configured_hops=configured_hops,
        ns_chain=ns_chain,
    )


async def _dispatch_non_streaming(
    candidates: list[Any],
    body: dict[str, Any],
    workspace_id: str,
    persona: str,
    stream: bool,
    start_time: float,
) -> JSONResponse:
    """Iterate healthy candidates and return the first successful non-streaming response.

    Tries each backend in priority order via ``_try_non_streaming``; a declared
    model hint stays enforced across the chain, with backend aliases resolving
    the seat's own fallback. Applies the workspace's
    ``chain`` when configured. An oMLX capacity refusal falls through to the
    remaining candidates and is reported (HTTP 400, with the prompt estimate)
    only when none of them can serve the request; otherwise every candidate
    failing raises HTTPException 502.

    A chat-UI audience (``no_answer.chat_ui()``) is the exception: an error
    status would cost the user their turn, so it gets a completion whose
    assistant message names the model, the reason and what to do. API clients
    keep the real status so they can retry.

    Lives here (not non_streaming.py) so unit tests monkeypatch
    ``handlers._try_non_streaming`` to intercept the dispatch.

    Returns:
        ``JSONResponse`` from the first successful backend, or the chat
        audience's notice when none could serve.
    """
    logger.info(
        "Routing workspace=%s → %d candidate(s) stream=%s",
        workspace_id,
        len(candidates),
        stream,
    )
    _ns_chain = WORKSPACES.get(workspace_id, {}).get("chain") or []
    configured_hops = _configured_tool_hops(workspace_id)
    tried: dict[tuple[str, str], str] = {}
    capacity_exc: BackendRequestError | None = None
    primary = candidates[0] if candidates else None
    primary_model = candidate_model(primary, workspace_id) if primary is not None else ""
    primary_retried = False
    for i, backend in enumerate(candidates):
        is_last = i == len(candidates) - 1
        if i > 0 and primary is not None and _memory_failure_seen(capacity_exc, tried):
            refusal_status, refusal_detail = _memory_refusal_detail(capacity_exc, tried)
            blocked, response, capacity_exc, primary_retried = await _handle_blocked_ns_fallback(
                primary=primary,
                primary_model=primary_model,
                backend=backend,
                capacity_exc=capacity_exc,
                refusal_status=refusal_status,
                refusal_detail=refusal_detail,
                primary_retried=primary_retried,
                workspace_id=workspace_id,
                body=body,
                persona=persona,
                start_time=start_time,
                configured_hops=configured_hops,
                ns_chain=_ns_chain,
            )
            if blocked:
                if response is not None:
                    return response
                continue
        try:
            result = await _try_non_streaming(
                backend,
                body,
                workspace_id,
                start_time,
                enforce_hint=True,
                persona=persona,
                tried=tried,
                **({"max_hops": configured_hops} if configured_hops is not None else {}),
            )
        except BackendRequestError as exc:
            if is_omlx_capacity_refusal(exc.status_code, exc.detail):
                # An oMLX capacity refusal is curable by the next candidate's engine;
                # remember it and report it only if no candidate can serve the request.
                capacity_exc = exc
                note_capacity_refusal(backend, workspace_id, body)
                trace_span("backend.attempt", backend=backend.id, outcome=f"http_{exc.status_code}")
                if not is_last:
                    continue
                break
            _record_error(workspace_id, f"backend_http_{exc.status_code}")
            trace_span("backend.attempt", backend=backend.id, outcome=f"http_{exc.status_code}")
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
        if result is not None:
            return await _ns_dispatch_success(
                backend,
                result,
                workspace_id,
                persona,
                start_time,
                body,
                _ns_chain,
            )
        trace_span("backend.attempt", backend=backend.id, outcome="failed")
    # All backends failed
    if capacity_exc is not None:
        _record_error(workspace_id, f"backend_http_{capacity_exc.status_code}")
        return await _give_up(workspace_id, body, capacity_exc, [capacity_exc.detail], persona)
    _record_error(workspace_id, "all_backends_failed")
    return await _give_up(workspace_id, body, None, [r for r in tried.values() if r], persona)


_PART_ADDRESS_IN_TEXT = re.compile(
    r"\b(?P<standard>CIP-\d{3}(?:-[\w.]+)?)\s+"
    r"(?:Req(?:uirements?)?|R)\.?\s*(?P<req>\d+)"
    r"(?:\s+(?P<label>Parts?)\s+(?P<part>\d+(?:\.\d+)*)|\.(?P<sub>\d+(?:\.\d+)*))?\b",
    re.IGNORECASE,
)
_PART_CONTINUATION = re.compile(
    r"\s*(?:,\s*(?:and\s+)?|and\s+|through\s+|to\s+|[-–—]\s*)"
    r"(?:Parts?\s+)?\d+(?:\.\d+)+\b",
    re.IGNORECASE,
)


def _named_part_addresses(text: str) -> list[str]:
    """Return canonical requirement or part addresses in the current question."""
    refs: dict[str, set[str]] = {}
    for match in _PART_ADDRESS_IN_TEXT.finditer(text):
        standard = re.sub(r"^cip", "CIP", match.group("standard"), flags=re.IGNORECASE)
        req = match.group("req")
        address = f"{standard} R{req}"
        part = match.group("part") or (
            f"{req}.{match.group('sub')}" if match.group("sub") else None
        )
        plural = (match.group("label") or "").lower() == "parts"
        if not part or plural or _PART_CONTINUATION.match(text, match.end()):
            refs[address] = set()
        elif address not in refs or refs[address]:
            refs.setdefault(address, set()).add(f"{address} Part {part}")
    return sorted(ref for address, parts in refs.items() for ref in (parts or {address}))


def _route_seat(response: Any) -> tuple[str, str]:
    """The backend and model named by a response's ``x-portal-route`` header."""
    if response is None:
        return "", ""
    route = str(response.headers.get("x-portal-route", "")).split(";")
    if len(route) >= 3 and route[1] and route[2]:
        return route[1], route[2]
    return "", ""


def _result_seat(result: Any) -> tuple[str, str]:
    """The backend and model that wrote a nested ``compliance_ask`` answer."""
    if not isinstance(result, dict):
        return "", ""
    model = str(result.get("served_model") or result.get("model") or "").strip()
    return str(result.get("route_backend") or "").strip(), model


_COMPLIANCE_JUDGMENT_INTENT_SYSTEM = """Classify the current request for an auto-compliance assistant.
Return one JSON object: {"intent":"judgment"} or {"intent":"conversation"}.
Use judgment only when the user asks whether a described or recorded practice,
procedure, or evidence satisfies an obligation, or asks for gaps in that practice
or evidence against obligations. Use conversation for requests to explain or
compare rules, discuss applicability or implications, or describe evidence to
collect. A Part reference alone does not make a request a judgment. If uncertain,
choose conversation."""


async def _classify_compliance_judgment(
    question: str,
    body: dict[str, Any],
    workspace_id: str,
    persona: str,
    candidates: list[Any],
    start_time: float,
) -> bool:
    """Use the routed seat to classify the current compliance request."""
    if not candidates:
        return False
    classify_body = {
        **body,
        "messages": [
            {"role": "system", "content": _COMPLIANCE_JUDGMENT_INTENT_SYSTEM},
            {"role": "user", "content": question},
        ],
        "stream": False,
        "tools": [],
        "tool_choice": "none",
        "portal_no_tools": True,
        "temperature": 0,
        "max_tokens": 96,
        "response_format": {"type": "json_object"},
    }
    try:
        response = await _try_non_streaming(
            candidates[0],
            classify_body,
            workspace_id,
            start_time,
            persona=persona,
            tried={},
            max_hops=1,
        )
        backend, model = _route_seat(response)
        if model:
            # The code-owned answer has no backend hop; record the seat that served this turn.
            trace_note(backend=backend, model=model)
            trace_span("backend.selected", backend=backend, model=model)
        payload = json.loads(bytes(response.body)) if response is not None else {}
        content = str(payload.get("choices", [{}])[0].get("message", {}).get("content") or "")
        intent = str(json.loads(content).get("intent") or "").strip().lower()
    except Exception as exc:  # noqa: BLE001 - routing uncertainty stays conversational
        trace_span("compliance.judgment.classifier", outcome="unavailable", detail=str(exc)[:120])
        return False
    is_judgment = intent == "judgment"
    trace_span(
        "compliance.judgment.classifier",
        outcome="judgment" if is_judgment else "conversation",
    )
    return is_judgment


_COMPLIANCE_READING_INTENT_SYSTEM = """You route questions for a compliance assistant at an electric utility that must follow the
NERC CIP standards. Its library holds the CIP standards and the utility's own procedures.

Answer READING when the question can be answered by reading that library: what must be done, how
often, how long, by when, by whom, to what it applies, what to keep, what proves it, or what
follows if it is missed. The user often will not name CIP or a standard. If the topic is one CIP
regulates, take it as a CIP question. A follow-up that continues such a question is also READING.

Answer CONVERSATION when the message is only about the conversation itself and asks nothing that
needs the library or another tool: a greeting, an acknowledgement, something the user asked you to
remember, or a question about what was said earlier.

Answer OTHER when it needs something else: a look-up or triage of a specific vulnerability, a list
of which documents are loaded, an export, a document to be written or edited, the wording of a law
or framework outside CIP, a control from another framework such as a NIST SP 800-53 control, or
anything unrelated.

Reply with one word: READING, CONVERSATION, or OTHER."""


def _prior_user_turns(body: dict[str, Any]) -> list[str]:
    """The user turns before the current one, so a follow-up can be resolved in context."""
    from portal.platform.inference.router.user_text import own_user_text
    from portal.platform.mcp_host.eval_scope import MAX_CONVERSATION_TURNS, conversation_turns

    messages = body.get("messages") or []
    users = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, dict) and message.get("role") == "user"
    ]
    prior = users[:-1][-MAX_CONVERSATION_TURNS:]
    turns = [text for text in (own_user_text(messages[: i + 1]) for i in prior) if text]
    return list(conversation_turns(turns))


def _reading_context_block(turns: list[str]) -> str:
    return "\n".join(f"user: {turn}" for turn in turns)


async def _classify_compliance_reading(
    question: str,
    body: dict[str, Any],
    workspace_id: str,
    persona: str,
    candidates: list[Any],
    start_time: float,
) -> str:
    """Whether an address-less turn reads the library, is chat-only, or needs another tool."""
    if not candidates:
        return "OTHER"
    turns = _prior_user_turns(body)
    user_content = question
    if turns:
        user_content = f"Earlier conversation:\n{_reading_context_block(turns)}\n\nCurrent request:\n{question}"
    classify_body = {
        **body,
        "messages": [
            {"role": "system", "content": _COMPLIANCE_READING_INTENT_SYSTEM},
            {"role": "user", "content": user_content},
        ],
        "stream": False,
        "tools": [],
        "tool_choice": "none",
        "portal_no_tools": True,
        "temperature": 0,
        # One word, not JSON: under a JSON constraint this seat returned "[]" for real questions.
        "max_tokens": 12,
    }
    response = None
    try:
        response = await _try_non_streaming(
            candidates[0],
            classify_body,
            workspace_id,
            start_time,
            persona=persona,
            tried={},
            max_hops=1,
        )
        payload = json.loads(bytes(response.body)) if response is not None else {}
        content = str(payload.get("choices", [{}])[0].get("message", {}).get("content") or "")
        verdict = content.strip().strip("*.\"'` ").upper()
        if verdict not in {"READING", "CONVERSATION", "OTHER"}:
            raise ValueError(f"unusable reply {verdict[:40]!r}")
    except Exception as exc:  # noqa: BLE001 - routing uncertainty stays with the tool loop
        trace_span("compliance.reading.classifier", outcome="unavailable", detail=str(exc)[:120])
        return "OTHER"
    backend, model = _route_seat(response)
    if model:
        trace_note(backend=backend, model=model)
        trace_span("backend.selected", backend=backend, model=model)
    trace_span("compliance.reading.classifier", outcome=verdict.lower())
    return verdict


async def _dispatch_code_owned_compliance_judgment(
    question: str, ref: str, workspace_id: str
) -> tuple[str | None, tuple[str, str], str]:
    """Call the structured compliance reader for a code-owned named-Part turn."""
    from portal.platform.inference.tool_registry import tool_registry

    request_id = get_correlation_id()
    tool_call_id = "code-owned-compliance-judgment"
    trace_span("tool.requested", tool="compliance_ask", tool_call_id=tool_call_id, allowed=True)
    started = time.monotonic()
    valid_at = question_date(question)
    params: dict[str, Any] = {
        "question": question,
        "ref": ref,
        "store": False,
        "structured_judgment": True,
    }
    if valid_at:
        params["valid_at"] = valid_at
    result = await tool_registry.dispatch(
        "compliance_ask",
        params,
        request_id=request_id,
        workspace_id=workspace_id,
        trusted_internal=True,
    )
    elapsed_ms = round((time.monotonic() - started) * 1000, 1)
    if not isinstance(result, dict) or result.get("error"):
        if reason := not_in_force(result, valid_at, ref):
            trace_span(
                "tool.completed",
                tool="compliance_ask",
                tool_call_id=tool_call_id,
                outcome="ok",
                duration_ms=elapsed_ms,
                verdict="NOT_IN_FORCE",
            )
            trace_note(compliance_judgment="NOT_IN_FORCE", compliance_judgment_ref=ref)
            return reason, ("", ""), ""
        failure = str(result.get("error") if isinstance(result, dict) else "invalid MCP result")
        trace_span(
            "tool.completed",
            tool="compliance_ask",
            tool_call_id=tool_call_id,
            outcome="error",
            error_type="compliance_judgment_unavailable",
            detail=failure[:120],
            duration_ms=elapsed_ms,
        )
        trace_note(compliance_judgment="unavailable", compliance_judgment_ref=ref)
        return None, ("", ""), failure
    answer = str(result.get("answer") or "").strip()
    verdict = str(result.get("verdict") or "UNRESOLVED")
    insufficient = bool(result.get("insufficient_evidence"))
    if result.get("read_mode") in {"direct", "extract"} and answer and not result.get("failed"):
        conclusion = re.search(r"CONCLUSION:\s*([A-Z0-9_/-]+)", answer)
        verdict = str(
            result.get("verdict") or (conclusion.group(1) if conclusion else "CURATED_READ")
        )
    _trace_compliance_guidance(ref, result.get("guidance_trace"), result.get("window_fit"))
    if not answer or result.get("failed") or (verdict == "UNRESOLVED" and not insufficient):
        reason = str(result.get("failure") or "").strip()
        if not reason:
            reason = (
                "the judgment was unresolved"
                if verdict == "UNRESOLVED"
                else "the structured judgment returned no answer"
            )
        trace_span(
            "tool.completed",
            tool="compliance_ask",
            tool_call_id=tool_call_id,
            outcome="unresolved",
            duration_ms=elapsed_ms,
            verdict=verdict,
        )
        trace_note(compliance_judgment="unresolved", compliance_judgment_ref=ref)
        return None, ("", ""), reason
    trace_span(
        "tool.completed",
        tool="compliance_ask",
        tool_call_id=tool_call_id,
        outcome="ok",
        duration_ms=elapsed_ms,
        verdict=verdict,
    )
    trace_note(compliance_judgment=verdict, compliance_judgment_ref=ref)
    return dated_answer(answer, valid_at), _result_seat(result), ""


async def _dispatch_code_owned_compliance_conversation(
    question: str, ref: str, workspace_id: str, context: list[str] | None = None
) -> tuple[str, tuple[str, str]]:
    """Fetch one assembled evidence packet and answer without a tool loop."""
    from portal.platform.inference.router.tools import _apply_tool_model_default
    from portal.platform.inference.tool_registry import tool_registry

    request_id = get_correlation_id()
    tool_call_id = "code-owned-compliance-reading"
    trace_span("tool.requested", tool="compliance_ask", tool_call_id=tool_call_id, allowed=True)
    started = time.monotonic()
    dated = False
    valid_at = question_date(question)
    params: dict[str, Any] = {
        "question": question,
        "ref": ref,
        "store": False,
        "evidence_blend": True,
    }
    if not ref:
        # With no Part named, the smaller reading seat merged the evaluate and act deadlines.
        _apply_tool_model_default(workspace_id, "compliance_ask", params)
    if context:
        params["conversation_context"] = context
    if valid_at:
        params["valid_at"] = valid_at
    result = await tool_registry.dispatch(
        "compliance_ask",
        params,
        request_id=request_id,
        workspace_id=workspace_id,
        trusted_internal=True,
    )
    elapsed_ms = round((time.monotonic() - started) * 1000, 1)
    if not isinstance(result, dict) or result.get("error"):
        failure = str(result.get("error") if isinstance(result, dict) else "invalid MCP result")
        answer = not_in_force(result, valid_at, ref)
        trace_note(
            compliance_reading="not_in_force" if answer else "unavailable",
            compliance_reading_ref=ref,
            compliance_reading_error=failure[:120],
        )
        answer = answer or "ABSTAIN — the compliance evidence packet could not be assembled."
        packet: dict[str, Any] = {}
    else:
        answer = str(result.get("answer") or "").strip()
        raw_packet = result.get("evidence_packet")
        packet = raw_packet if isinstance(raw_packet, dict) else {}
        if not answer:
            answer = "ABSTAIN — the compliance evidence packet did not produce an answer."
            trace_note(compliance_reading="unavailable", compliance_reading_ref=ref)
        else:
            trace_note(compliance_reading="delivered", compliance_reading_ref=ref)
            answer = dated_answer(answer, valid_at)
            dated = bool(valid_at)

    from portal.platform.inference.router.compliance_quotes import ComplianceQuotes

    quotes = ComplianceQuotes()
    quotes.add_conversation([{"role": "user", "content": question}])
    quotes.add_evidence_packet(packet)
    if dated:
        # A dated read returns no packet; ground its quotes on the text in force that day.
        source = await tool_registry.dispatch(
            "compliance_read",
            {"ref": ref, "valid_at": valid_at},
            request_id=request_id,
            workspace_id=workspace_id,
        )
        quotes.add_results([{"name": "compliance_read", "content": json.dumps(source)}])
    answer = quotes.clean(answer) + quotes.finish()
    retrieval = packet.get("retrieval", {})
    trace_span(
        "compliance.evidence_packet",
        retrieval_sources=retrieval.get("source_count", 0),
        retrieval_complete=retrieval.get("complete", False),
        traceability_complete=packet.get("traceability", {}).get("complete", False),
        traceability_sources=packet.get("traceability", {}).get("source_count", 0),
    )
    trace_span(
        "tool.completed",
        tool="compliance_ask",
        tool_call_id=tool_call_id,
        outcome="ok" if packet or dated else "unavailable",
        duration_ms=elapsed_ms,
    )
    return answer, _result_seat(result)


def _trace_compliance_guidance(ref: str, guidance_trace: Any, window_fit: Any = None) -> None:
    if not isinstance(guidance_trace, dict):
        guidance_trace = {}
    counts = guidance_trace.get("delivered_component_counts") or guidance_trace.get(
        "component_counts", {}
    )
    ids = guidance_trace.get("delivered_section_ids") or guidance_trace.get(
        "component_section_ids", {}
    )
    trace_span(
        "compliance.guidance",
        ref=ref,
        component_counts=counts,
        component_section_ids=ids,
        omitted=guidance_trace.get("omitted", []),
        omitted_for_window=guidance_trace.get("omitted_for_window", []),
        window_fit=window_fit if isinstance(window_fit, dict) else {},
    )
    trace_note(compliance_guidance_counts=counts, compliance_guidance_ref=ref)


async def _code_owned_compliance_stream(
    request_id: str, workspace_id: str, text: str, usage_wanted: bool
) -> AsyncIterator[bytes]:
    yield _content_chunk(request_id, workspace_id, text)
    yield _completion_finish_chunk("stop")
    if usage_wanted:
        yield terminal_usage_chunk(None)
    yield b"data: [DONE]\n\n"


def _set_turn_context(request: Request, body: dict[str, Any]) -> None:
    no_answer.set_chat_ui(request.headers, body)
    set_prompt_estimate(body)


def _explicit_roster_tools(body: dict[str, Any], workspace_id: str, persona: str) -> list[str]:
    """Roster tools the current user turn names with call, use, invoke, or run."""
    from portal.platform.inference.router.tools import _select_explicit_required_tools
    from portal.platform.inference.router.workspaces import _PERSONA_MAP, _resolve_persona_tools

    roster = set(_resolve_persona_tools(_PERSONA_MAP.get(persona, {}), workspace_id))
    return list(_select_explicit_required_tools(body.get("messages") or [], roster) or [])


async def _dispatch_compliance_chat_reply(
    body: dict[str, Any],
    workspace_id: str,
    persona: str,
    candidates: list[Any],
    start_time: float,
) -> tuple[str | None, tuple[str, str]]:
    """One plain seat reply over the conversation: no tools, no library read."""
    if not candidates:
        return None, ("", "")
    reply_body = {
        **body,
        "stream": False,
        "tools": [],
        "tool_choice": "none",
        "portal_no_tools": True,
    }
    try:
        response = await _try_non_streaming(
            candidates[0],
            reply_body,
            workspace_id,
            start_time,
            persona=persona,
            tried={},
            max_hops=1,
        )
        payload = json.loads(bytes(response.body)) if response is not None else {}
        content = str(payload.get("choices", [{}])[0].get("message", {}).get("content") or "")
    except Exception as exc:  # noqa: BLE001 - a failed reply falls back to the normal route
        trace_span("compliance.conversation.reply", outcome="unavailable", detail=str(exc)[:120])
        return None, ("", "")
    if not content.strip():
        trace_span("compliance.conversation.reply", outcome="empty")
        return None, ("", "")
    trace_span("compliance.conversation.reply", outcome="ok")
    return content.strip(), _route_seat(response)


async def _code_owned_judgment_answers(
    request: Request, question: str, refs: list[str], workspace_id: str
) -> tuple[list[str], tuple[str, str]] | Response:
    """Judge each named Part; fall back to a grounded reading where a verdict cannot be made."""
    answers: list[str] = []
    failed: list[str] = []
    failures: dict[str, str] = {}
    seat = ("", "")
    for ref in refs:
        result = await cancel_on_disconnect(
            request,
            _dispatch_code_owned_compliance_judgment(question, ref, workspace_id),
            "compliance_judgment",
        )
        if isinstance(result, Response):
            return result
        answer, answer_seat, failure = result
        if answer_seat[1]:
            seat = answer_seat
        if answer is None:
            failed.append(ref)
            if failure:
                failures[ref] = failure
        else:
            answers.append(answer)
    if not failed:
        return answers, seat
    fallback = await cancel_on_disconnect(
        request,
        _dispatch_code_owned_compliance_conversation(question, failed[0], workspace_id),
        "compliance_reading",
    )
    if isinstance(fallback, Response):
        return fallback
    fallback_answer, fallback_seat = fallback
    if fallback_seat[1]:
        seat = fallback_seat
    detail = "; ".join(dict.fromkeys(failures[ref] for ref in failed if failures.get(ref)))
    note = (
        "A structured judgment could not be produced for "
        + ", ".join(failed)
        + (f": {detail}" if detail else "")
        + "; here is the grounded reading instead."
    )
    answers.append(f"{note}\n\n{fallback_answer}" if fallback_answer else note)
    return answers, seat


def _compares_requirements(text: str) -> bool:
    """Two or more named Parts: the tool loop reads each in full; the one-pass reader does not."""
    return len(set(_named_part_addresses(text))) > 1


async def _compliance_code_owned_route(
    request: Request,
    slot: RequestSlot,
    question: str,
    body: dict[str, Any],
    workspace_id: str,
    persona: str,
    candidates: list[Any],
    start_time: float,
) -> tuple[list[str], str] | Response | None:
    """Refs + route kind for a code-owned turn; None leaves it to the tool loop."""
    refs = _named_part_addresses(question)
    if not refs:
        # An address-less turn may still be a CIP reading; classify it before the tool loop.
        verdict = await cancel_on_disconnect(
            request,
            _classify_compliance_reading(
                question, body, workspace_id, persona, candidates, start_time
            ),
            "compliance_reading_classifier",
        )
        if isinstance(verdict, Response):
            slot.release()
            return verdict
        if verdict == "OTHER":
            return None
        if verdict == "CONVERSATION":
            return [], "conversation"
        if any(_compares_requirements(turn) for turn in _prior_user_turns(body)):
            trace_note(compliance_judgment_route="comparison")
            return None
        trace_note(compliance_judgment_route="conversation")
        return [""], "reading"
    classification = await cancel_on_disconnect(
        request,
        _classify_compliance_judgment(
            question, body, workspace_id, persona, candidates, start_time
        ),
        "compliance_judgment_classifier",
    )
    if isinstance(classification, Response):
        slot.release()
        return classification
    if not classification:
        if _compares_requirements(question):
            trace_note(compliance_judgment_route="comparison")
            return None
        trace_note(compliance_judgment_route="conversation")
        return refs, "reading"
    return refs, "judgment"


def _code_owned_compliance_response(
    body: dict[str, Any],
    workspace_id: str,
    persona: str,
    route: str,
    answer: str,
    seat: tuple[str, str],
    stream: bool,
    start_time: float,
) -> Response:
    """Record the answer's writer and wrap the code-owned answer as a response."""
    backend, model = seat
    if model:
        if backend:
            trace_note(backend=backend, model=model)
            trace_span("backend.selected", backend=backend, model=model)
        else:
            trace_note(model=model)
    trace_note(compliance_route=route)
    label = f"compliance-{route}"
    _record_response_time(model or label, workspace_id, time.monotonic() - start_time)
    _record_persona(persona, model or label)
    route_header = f"{workspace_id};{label};{model}"
    if stream:
        return ClosingStreamingResponse(
            _code_owned_compliance_stream(
                get_correlation_id(),
                workspace_id,
                answer,
                stream_usage_requested(body),
            ),
            media_type="text/event-stream",
            headers={"x-portal-route": route_header},
        )
    return JSONResponse(
        content=no_answer.completion(workspace_id, answer),
        headers={"x-portal-route": route_header},
    )


async def _maybe_dispatch_compliance_judgment(
    request: Request,
    slot: RequestSlot,
    body: dict[str, Any],
    workspace_id: str,
    persona: str,
    candidates: list[Any],
    stream: bool,
    start_time: float,
) -> Response | None:
    internal = bool(body.pop("portal_compliance_judgment", False))
    if (
        internal
        or workspace_id != "auto-compliance"
        or "portal_bite_tools" in body
        or body.get("tool_choice") not in (None, "auto")
    ):
        return None
    question = _capture_current_turn_text(body)
    named = _explicit_roster_tools(body, workspace_id, persona)
    if named:
        # Skip the code-owned compliance_ask dispatch so this tool reaches the model.
        trace_note(compliance_explicit_tools=named)
        return None
    owned = await _compliance_code_owned_route(
        request, slot, question, body, workspace_id, persona, candidates, start_time
    )
    if owned is None or isinstance(owned, Response):
        return owned
    refs, route = owned

    if route == "conversation":
        reply = await cancel_on_disconnect(
            request,
            _dispatch_compliance_chat_reply(body, workspace_id, persona, candidates, start_time),
            "compliance_conversation",
        )
        if isinstance(reply, Response):
            return reply
        answer, seat = reply
        if answer is None:
            return None
        return _code_owned_compliance_response(
            body, workspace_id, persona, route, str(answer), seat, stream, start_time
        )
    # The MCP reader calls this pipeline again for its pinned seat.
    slot.release_for_nested()
    if route == "judgment":
        resolved = await _code_owned_judgment_answers(request, question, refs, workspace_id)
        if isinstance(resolved, Response):
            return resolved
        answers, seat = resolved
    else:
        ref = refs[0]
        # An address-less reading may be a follow-up; ground it in the prior user turns.
        context = _prior_user_turns(body) if not ref else None
        result = await cancel_on_disconnect(
            request,
            _dispatch_code_owned_compliance_conversation(question, ref, workspace_id, context),
            "compliance_reading",
        )
        if isinstance(result, Response):
            return result
        answer, seat = result
        answers = [answer or "ABSTAIN — the compliance evidence packet could not be assembled."]
    return _code_owned_compliance_response(
        body, workspace_id, persona, route, "\n\n".join(answers), seat, stream, start_time
    )


async def chat_completions(
    request: Request,
    authorization: str | None = Header(None),
) -> Any:
    """POST /v1/chat/completions — primary OpenAI-compatible chat endpoint.

    Routes, applies policy, dispatches to a backend, and streams (or returns)
    the response. Phases, in order:
    1. Auth + size limit + four-tier semaphore acquisition (global, per-API-key,
       per-user, per-workspace; timeout → HTTP 429 with Retry-After).
    2. Persona-to-workspace resolution (``_PERSONA_MAP[slug].workspace_model``).
    3. Auto-routing for ``auto`` (LLM intent classifier → keyword fallback).
    4. auto-vision text-only fallback (no image → reroute to auto-reasoning).
    5. Persona system prompt, then ``system_prompt_append``.
    6. File attachment injection (OWUI uploads live in ``body["files"]``).
    7. Candidate selection (``registry.get_backend_candidates``).
    8. Non-streaming branch: iterate candidates, first success or 502.
    9. Streaming branch: single candidate → direct stream; multiple candidates →
       ``_stream_with_fallback`` (stream, falling back to non-streaming retries).

    Semaphore lifecycle — two release sites: ``chat_completions.finally`` →
    ``slot.release_if_attached()`` (no-op for detached streaming paths); the
    streaming helper's finally → ``slot.release()`` after the stream is consumed
    or the client disconnects. ``RequestSlot`` owns all three semaphores and
    the concurrent-requests gauge for the request's lifetime.

    Raises:
        HTTPException: 400 (invalid JSON, empty prompt), 401 (bad auth), 413 (body too
            large), 429 (semaphore timeout), 502 (all backends failed), 503
            (registry not initialised; no healthy backends).
    """
    from portal.platform.inference.load_guard import set_load_wait

    # How long this request's cold model loads may queue for memory (load_guard).
    set_load_wait(request.headers.get("x-portal-load-wait"))
    _verify_key(authorization)

    start_trace(get_correlation_id())
    start_timings()

    slot = RequestSlot()
    workspace_id: str = "unknown"
    start_time = time.monotonic()
    try:
        # Every tier inside the try: a 429 must hand back what was already taken.
        await slot.acquire_global()

        # Per-API-key semaphore
        _api_key_raw = authorization.removeprefix("Bearer ").strip() if authorization else ""
        await slot.acquire_api_key(_api_key_raw)

        # Per-user semaphore: the key tier cannot distinguish users (P5-ROAD-031).
        await slot.acquire_user(no_answer.user_id(request.headers))

        workspace_id, body, stream, persona, candidates = await _resolve_request_route(
            request, slot
        )
        _set_turn_context(request, body)
        if (
            judgment_response := await _maybe_dispatch_compliance_judgment(
                request, slot, body, workspace_id, persona, candidates, stream, start_time
            )
        ) is not None:
            return judgment_response

        if not stream:
            # Non-streaming: try each backend until one succeeds; keep the
            # model hint enforced through the last candidate. A client disconnect
            # cancels the work (W3.1).
            async def _non_streaming() -> Any:
                council_resp = await _dispatch_council(
                    workspace_id, body, stream, persona, slot, start_time
                )
                if council_resp is not None:
                    return _response_with_handoff_notice(council_resp)
                return _response_with_handoff_notice(
                    await _dispatch_non_streaming(
                        candidates, body, workspace_id, persona, stream, start_time
                    )
                )

            return await cancel_on_disconnect(request, _non_streaming(), "chat_completions")

        council_resp = await _dispatch_council(
            workspace_id, body, stream, persona, slot, start_time
        )
        if council_resp is not None:
            return _timed_stream_response(
                council_resp,
                usage_wanted=stream_usage_requested(body),
                workspace_id=workspace_id,
                start_time=start_time,
                timeout_s=_turn_timeout_s(),
                slot=slot,
            )

        backend, target_model, _model_hint, _chain, _secondary_model, _tertiary_model = (
            _select_streaming_backend(workspace_id, candidates)
        )
        trace_note(backend=backend.id, model=target_model)
        trace_span("backend.selected", backend=backend.id, model=target_model)
        (
            backend_body,
            effective_tools,
            _has_tools,
            _portal_no_tools,
        ) = await _build_streaming_request(body, backend, target_model, workspace_id, persona)
        # The builder strips the flag from the engine body; the tool loop still needs the intent.
        _client_tools_only = bool(body.get("portal_client_tools_only", False))

        logger.info(
            "Routing workspace=%s → backend=%s model=%s stream=%s (1/%d candidates)",
            workspace_id,
            backend.id,
            target_model,
            stream,
            len(candidates),
        )

        if len(candidates) == 1:
            # Single candidate — no fallback possible, return streaming directly.
            # Room for a large oMLX prompt is made here: _stream_with_fallback does it
            # for the multi-candidate path, and the non-streaming path before every attempt.
            _record_persona(persona, target_model)
            _stream_fn = _select_stream_fn(
                backend,
                backend_body,
                slot,
                workspace_id,
                target_model,
                persona,
                effective_tools,
                start_time,
                _chain,
                _secondary_model,
                _tertiary_model,
                _portal_no_tools,
                _has_tools,
                client_tools_only=_client_tools_only,
            )
            _streaming_response = ClosingStreamingResponse(
                _DetachedStreamBody(
                    slot,
                    _with_portal_timings(
                        _room(backend, backend_body, _stream_fn, workspace_id),
                        usage_wanted=stream_usage_requested(body),
                        workspace_id=workspace_id,
                        start_time=start_time,
                        timeout_s=_turn_timeout_s(),
                    ),
                ),
                media_type="text/event-stream",
                headers=route_headers(workspace_id, backend, target_model),
            )
            return _streaming_response

        # Multiple candidates — stream from the first; fall back to non-streaming
        # retries of the remaining.
        # _select_streaming_backend may have moved a later candidate to the
        # front; candidates[1:] then re-listed the one being streamed from.
        remaining = [c for c in candidates if c is not backend]

        slot.detach()
        _streaming_response = ClosingStreamingResponse(
            _DetachedStreamBody(
                slot,
                _with_portal_timings(
                    _stream_with_fallback(
                        backend,
                        body,
                        workspace_id,
                        target_model,
                        persona,
                        effective_tools,
                        start_time,
                        _has_tools,
                        _chain,
                        _portal_no_tools,
                        _secondary_model,
                        _tertiary_model,
                        remaining,
                        slot,
                        backend_body,
                        client_tools_only=_client_tools_only,
                    ),
                    usage_wanted=stream_usage_requested(body),
                    workspace_id=workspace_id,
                    start_time=start_time,
                    timeout_s=_turn_timeout_s(),
                ),
            ),
            media_type="text/event-stream",
            headers=route_headers(workspace_id, backend, target_model),
        )
        _record_persona(persona, target_model)
        return _streaming_response
    except safety_guard.SafetyRefusalError as refusal:
        return safety_guard.recorded_refusal_response(refusal)
    except HTTPException as exc:
        trace_note(outcome=f"http_{exc.status_code}")
        raise
    except Exception:
        trace_note(outcome="error")
        _record_error(workspace_id, "unexpected_error")
        raise
    finally:
        slot.release_if_attached()
        finalize_trace()


async def list_traces(
    limit: int = 20,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """GET /v1/trace — summaries of the most recent turns, newest first.

    Operational telemetry, not conversation state (Ground Rule 4): nothing here
    is read back into a routing decision, and the store is discarded when the
    container restarts. Authenticated because a summary names the workspace,
    persona, backend and model a turn resolved to.
    """
    _verify_key(authorization)
    return {"object": "list", "data": recent_traces(limit)}


async def get_trace(
    correlation_id: str,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """GET /v1/trace/{correlation_id} — one turn's full span record.

    The id is the ``X-Correlation-ID`` echoed on the chat response, so an
    operator reading a failed turn goes straight from the response header to
    the routing decision, the backend chosen, and every tool dispatch with its
    duration and outcome — including a call the whitelist gate refused, which
    is otherwise visible only as a turn that ended without an answer.

    Raises:
        HTTPException: 401 on bad auth, 404 when the turn has aged out of the
            bounded store, was never traced, or tracing is disabled.
    """
    _verify_key(authorization)
    record = read_trace(correlation_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail=f"No trace for correlation id {correlation_id!r}.",
        )
    return record


async def anthropic_messages(
    request: Request,
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None),
) -> Any:
    """POST /v1/messages — Anthropic Messages API compatibility endpoint.

    Translates Anthropic SDK requests (Claude Code, ``anthropic`` Python SDK)
    into the pipeline's OpenAI-compatible format, routes them through the same
    workspace logic as ``/v1/chat/completions``, and returns responses in
    Anthropic wire format. Makes Claude Code usable as a local-model IDE (see
    ``scripts/cc-local.sh``).

    Implementation: translates the body and calls ``chat_completions``
    in-process on a synthetic request (same routing stack, its own semaphore
    slot, the caller's correlation id and query string). The previous
    ``httpx.ASGITransport`` loopback buffered the whole response body, so a
    "streamed" reply arrived in one piece at the end of generation, under a
    300s cap that long agentic turns exceeded.
    """
    # Anthropic SDKs (Claude Code with ANTHROPIC_API_KEY, as cc-local.sh sets
    # it) authenticate with x-api-key, not Authorization — accepting only the
    # latter rejected every Claude Code request with 401.
    authorization = authorization or x_api_key
    _verify_key(authorization)

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from None

    model_id = body.get("model", "auto")
    openai_body = anthropic_to_openai_body(body)
    stream = openai_body.get("stream", False)
    msg_id = f"msg_{__import__('uuid').uuid4().hex[:24]}"

    payload = json.dumps(openai_body).encode()

    async def _receive() -> dict[str, Any]:
        return {"type": "http.request", "body": payload, "more_body": False}

    inner_request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/v1/chat/completions",
            "query_string": request.scope.get("query_string", b""),
            "headers": [(b"content-type", b"application/json")],
        },
        _receive,
    )
    resp = await chat_completions(inner_request, authorization)

    if stream and isinstance(resp, StreamingResponse):
        body_iter = resp.body_iterator

        async def _generate() -> AsyncIterator[str]:
            # aclosing: a client disconnect must reach the inner stream's
            # finally, which releases its semaphore slot.
            async with contextlib.aclosing(body_iter) as chunks:  # type: ignore[type-var]

                async def _lines() -> AsyncIterator[str]:
                    async for chunk in chunks:
                        text = chunk.decode() if isinstance(chunk, bytes) else str(chunk)
                        for line in text.splitlines():
                            yield line

                async for event in openai_stream_to_anthropic_sse(_lines(), msg_id, model_id):
                    yield event

        return ClosingStreamingResponse(_generate(), media_type="text/event-stream")

    return openai_response_to_anthropic(json.loads(resp.body), model_id)
