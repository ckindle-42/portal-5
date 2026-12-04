"""Non-streaming request dispatch.

Mirror of router/streaming.py for non-streaming completion requests.
Both modules are called from the chat_completions handler; the
streaming/non-streaming branch is decided by the request body's
``stream`` flag.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Collection
from typing import Any

import httpx
from fastapi.responses import JSONResponse

from portal.platform.inference.config import PersonaSpec
from portal.platform.inference.model_addressing import workspace_context_limit
from portal.platform.inference.router import safety_guard
from portal.platform.inference.router.backend_introspect import (
    _approx_prompt_tokens,
    _backend_type_for_url,
)
from portal.platform.inference.router.client_tools import merge_client_tools
from portal.platform.inference.router.compliance_quotes import ComplianceQuotes
from portal.platform.inference.router.context_budget import ContextOverflowError
from portal.platform.inference.router.context_budget import fit_prompt as fit_context
from portal.platform.inference.router.correlation import (
    get_correlation_id,
    workspace_request_kwargs,
)
from portal.platform.inference.router.download_links import (
    canonicalize_published_links,
    missing_published_suffix,
    offers_file_creation,
    prior_office_filenames,
    strip_unbacked_download_lines,
    successful_file_creation,
)
from portal.platform.inference.router.eval_gate import (
    apply_bite_tool_scope,
    apply_eval_scope,
    filter_bite_client_tools,
    note_tools_exposed,
    resolve_bite_tool_pool,
)
from portal.platform.inference.router.metrics import (
    _answer_without_tool_retried,
    _empty_answer_retried,
    _hint_fallback_total,
    _tool_calls_recovered,
    _tool_repeat_suppressed,
    _toolless_synthesis_retried,
)
from portal.platform.inference.router.power import _record_engine_call, _record_usage
from portal.platform.inference.router.state import _record_error
from portal.platform.inference.router.text_tool_calls import (
    drop_unparsed_markup,
    salvage_text_tool_calls,
)
from portal.platform.inference.router.thinking import (
    NO_ANSWER_MESSAGE,
    _reasoning_text,
    _thinking_enabled,
    split_think,
    strip_think,
)
from portal.platform.inference.router.tool_repeat import (
    FINAL_ANSWER_REQUEST,
    UNGROUNDED_NOTICE,
    ToolRepeatGuard,
    apply_tool_byte_budget,
    choice_after_documents,
    clip_fresh_calls,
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
    add_model_turn,
    current_portal_timings,
    note_hint_mismatch,
    usage_metric_kwargs,
)
from portal.platform.inference.router.trace import capture as trace_capture
from portal.platform.inference.router.trace import note as trace_note
from portal.platform.inference.router.trace import span as trace_span
from portal.platform.inference.router.truncation import take_notice as take_truncation_notice
from portal.platform.inference.router.validation import (
    _inject_ollama_options,
    _inject_omlx_options,
    _model_supports_tools,
)
from portal.platform.inference.router.workspaces import (
    _PERSONA_MAP,
    WORKSPACES,
    _configured_tool_calls,
    _resolve_persona_tool_choice,
    _resolve_persona_tools,
)

# Set by lifespan — same push pattern as streaming.py
_http_client: Any = None
registry: Any = None

logger = logging.getLogger(__name__)


def _tool_result_refusal_response(
    exc: safety_guard.ToolResultGuardError, model: str
) -> JSONResponse:
    refusal = safety_guard.SafetyRefusalError(
        exc.hit, model=model, stream=False, usage_wanted=False
    )
    response = safety_guard.recorded_refusal_response(refusal)
    assert isinstance(response, JSONResponse)
    return response


class BackendRequestError(Exception):
    """The backend rejected the request itself (HTTP 4xx).

    Every other candidate would reject it the same way, so the caller surfaces
    it to the client instead of cascading — a cascade turned a bad parameter
    into an opaque 502 after sending the request to unrelated models.
    """

    def __init__(self, status_code: int, detail: str, raw_body: bytes = b"") -> None:
        super().__init__(f"HTTP {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail
        self.raw_body = raw_body


#: Statuses meaning the request itself is malformed. 404 (model not on this
#: engine), 408 and 429 stay cascadable — another candidate can serve those.
_REQUEST_ERROR_STATUSES = frozenset({400, 413, 422})

#: Substrings identifying oMLX's own capacity rejections (prefill_memory_guard
#: at 400, "cannot load" at 507) rather than a genuinely malformed request.
#: Matched case-insensitively. A false negative just means a capacity error
#: surfaces to the client instead of cascading (the behavior before this
#: distinction existed); a false positive would let a truly bad request loop
#: across every candidate before failing — the narrower match is the safer
#: side to err on.
_CAPACITY_ERROR_MARKERS = (
    "memory guard",
    "prefill memory",
    "would exceed",
    "projected memory",
    "cannot load",
    "does not fit",
    "dynamic memory ceiling",
    "metal_cap",
    "wired_limit",
)


def is_omlx_capacity_refusal(status: int, detail: bytes | str) -> bool:
    """An oMLX capacity refusal that freeing idle Ollama residents can cure: the 400 prefill
    guard or the 507 load ceiling ("does not fit under the dynamic memory ceiling"). Used by
    every path (streamed, tool-loop, non-streamed), so all three free and retry the same way."""
    return status in (400, 507) and _is_capacity_error(backend_error_detail(detail))


def is_omlx_prefill_refusal(status: int, detail: bytes | str) -> bool:
    """Identify oMLX's prompt-specific prefill guard response."""
    low = backend_error_detail(detail).lower().replace("_", " ")
    return status == 400 and "prefill" in low and "memory" in low


def format_omlx_prefill_error(detail: str, body: dict[str, Any]) -> str:
    """Add the shared prompt-size estimate to the engine's capacity detail."""
    prefix = "oMLX prefill memory guard refused"
    if prefix in detail:
        return detail
    return f"{prefix} estimated prompt size ~{_approx_prompt_tokens(body):,} tokens: {detail}"


def _omlx_prefill_refusal_detail(backend: Any, exc: Exception) -> str | None:
    if getattr(backend, "type", "") != "omlx" or not isinstance(exc, httpx.HTTPStatusError):
        return None
    if not is_omlx_prefill_refusal(exc.response.status_code, exc.response.content):
        return None
    return backend_error_detail(exc.response.content)


def _raise_prefill_capacity_error(detail: str | None, body: dict[str, Any]) -> None:
    """Raise the guard refusal, with the estimate, once the caller has no candidate left."""
    if detail is not None:
        raise BackendRequestError(400, format_omlx_prefill_error(detail, body))


def _is_capacity_error(detail: str) -> bool:
    """Whether a 400 is an engine capacity rejection, not a malformed request.

    oMLX's prefill_memory_guard returns HTTP 400 when it predicts a request
    would blow its own memory ceiling right now — a fact about current engine
    state, not the request's shape. Another engine (Ollama has an entirely
    different memory profile) would very likely serve it fine, so unlike a
    genuinely malformed request (bad JSON, an invalid parameter — the same
    failure on every candidate), this one is cascadable.

    The 2026-09-25 hardening pass that introduced ``_REQUEST_ERROR_STATUSES``
    (commit ddd4726c) didn't carry this distinction, which silently broke the
    "automatic Ollama fallback on unhealthy/rejects" pattern the oMLX
    shadow-shift design (P5-FANOUT-001, docs/TASK_FANOUT_CONCURRENCY_V1.md)
    depends on for every priority-10 alias. Found in the P5-FANOUT-001 audit
    follow-up, not yet reproduced as a live incident — the one lane that
    reliably trips the guard (granite-30b ctx98k) was already Ollama-only for
    an unrelated reason, and SWEEP_CONCURRENCY defaults to 1 (opt-in).
    """
    low = detail.lower()
    return any(marker in low for marker in _CAPACITY_ERROR_MARKERS)


def _raise_for_backend_status(resp: httpx.Response) -> None:
    if resp.status_code in _REQUEST_ERROR_STATUSES:
        detail = backend_error_detail(resp.content)
        if resp.status_code == 400 and _is_capacity_error(detail):
            resp.raise_for_status()  # a capacity rejection, not a bad request — cascade
            return
        raise BackendRequestError(resp.status_code, detail, resp.content)
    resp.raise_for_status()


def backend_error_detail(raw: bytes | str) -> str:
    """The message from an OpenAI-style ``{"error": ...}`` body, else the raw text."""
    text = raw.decode(errors="replace") if isinstance(raw, bytes) else raw
    try:
        err = json.loads(text).get("error")
    except Exception:
        return text[:500]
    if isinstance(err, dict):
        err = err.get("message")
    return str(err or text)[:500]


def _completion_body(resp: httpx.Response, workspace_id: str) -> dict[str, Any]:
    """``resp.json()`` for a completion, refusing an error object a backend wrote in its
    place (Ollama's qwen3coder parser abort, ollama#18563, also answers HTTP 200)."""
    data: dict[str, Any] = resp.json()
    if isinstance(data, dict) and "error" in data and not data.get("choices"):
        detail = backend_error_detail(json.dumps(data))
        logger.error(
            "Backend wrote an error inside an HTTP 200 body instead of a completion "
            "(workspace=%s correlation_id=%s): %s",
            workspace_id,
            get_correlation_id() or "-",
            detail,
        )
        _record_error(workspace_id, "backend_in_band_error")
        raise ValueError(f"backend error instead of a completion: {detail}")
    return data


def _note_failed_model(backend: Any, model: str) -> None:
    """Mark the model this hop failed on: the first eviction candidate, never a shield.

    P-2 used to protect the failing source for 300 s instead, so a failed hop pinned its
    own memory and refused the healthy seat (live 2026-11-20: Nemotron 22.9 GiB
    "failover protected" blocked the oMLX seat's 16.6 GiB load).
    """
    from portal.platform.inference import load_guard

    load_guard.note_failure(getattr(backend, "type", ""), model)


def _protect_served_model(backend: Any, model: str) -> None:
    """Keep the seat that served a failover loaded: it holds the answer in front of the user."""
    from portal.platform.inference import load_guard

    load_guard.protect_failover(getattr(backend, "type", ""), model)


#: Keys the primary request carries for its own engine (Ollama native options,
#: oMLX template kwargs, the think control). A chain hop must rebuild them for
#: the backend that actually serves that hop.
_ENGINE_SPECIFIC_KEYS = (
    "options",
    "keep_alive",
    "think",
    "reasoning_effort",
    "chat_template_kwargs",
    "repetition_penalty",
)


def resolve_hop_target(
    workspace_id: str, hop_model: str, primary_url: str, hop_body: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    """``(chat_url, body)`` for one chain hop.

    Chain hops used to be posted to the primary backend's URL with the hop's
    raw model id. With the primary on oMLX (priority seats) every hop naming an
    Ollama tag 404'd — the purple-team chains silently lost their blue-team,
    detection and IR hops. The hop now goes to the first healthy backend that
    serves its model (workspace groups first, then any), under that backend's
    native id.
    """
    if registry is None:
        return primary_url, hop_body
    ordered = list(registry.get_backend_candidates(workspace_id))
    seen = {b.id for b in ordered}
    extra = [b for b in registry.list_healthy_backends() if b.id not in seen]
    for b in [*ordered, *extra]:
        native = b.resolve_model(hop_model)
        if native is None:
            continue
        body = {**hop_body, "model": native}
        for key in _ENGINE_SPECIFIC_KEYS:
            body.pop(key, None)
        if b.type == "ollama":
            body = _inject_ollama_options(body, workspace_id)
        elif b.type == "omlx":
            body = _inject_omlx_options(body, workspace_id)
        # The hop's served engine and model, so the turn's record does not leave the
        # later hops attributed to the primary seat alone.
        trace_span("chain.hop", requested=hop_model, backend=b.id, model=native)
        return b.chat_url, body
    logger.warning(
        "Chain hop model %s is not served by any healthy backend (workspace=%s)",
        hop_model,
        workspace_id,
    )
    trace_span("chain.hop", requested=hop_model, backend=None, model=hop_model, unresolved=True)
    return primary_url, hop_body


async def _run_non_streaming_chain(
    primary_text: str,
    chain: list[dict[str, Any]],
    backend: Any,
    body: dict[str, Any],
    workspace_id: str,
    primary_data: dict[str, Any],
    primary_model: str,
) -> JSONResponse:
    """Run the N additional hops for a non-streaming chain request.

    Each hop uses SSE streaming internally so completion is event-driven
    (we finish when [DONE] arrives, not when a fixed timer fires). Results
    are concatenated with separator headers and returned as a single
    non-streaming JSONResponse.
    """
    import json as _json

    collected: list[str] = [primary_text]
    combined_parts: list[str] = [primary_text]

    for hop_cfg in chain:
        hop_model = hop_cfg["model"]
        label = hop_cfg.get("label", "")
        system_prompt = hop_cfg.get("system", "")
        user_tmpl = hop_cfg.get("user_template", "{hop_0}")
        context_vars = {f"hop_{i}": collected[i] for i in range(len(collected))}
        try:
            user_content = user_tmpl.format(**context_vars)
        except (KeyError, IndexError):
            user_content = collected[-1]  # same fallback as the streaming chain

        hop_body = {
            **body,
            "model": hop_model,
            "stream": True,  # stream internally — event-driven, no read timeout
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "tools": None,
            "tool_choice": None,
        }
        hop_body = {k: v for k, v in hop_body.items() if v is not None}
        hop_url, hop_body = resolve_hop_target(workspace_id, hop_model, backend.chat_url, hop_body)

        hop_parts: list[str] = []
        hop_usage: dict[str, Any] | None = None
        hop_served = False
        try:
            fit_context(
                hop_body,
                workspace_id=workspace_id,
                model=str(hop_body.get("model") or hop_model),
                engine=_backend_type_for_url(hop_url),
            )
            async with _http_client.stream(
                "POST",
                hop_url,
                json=hop_body,
                **workspace_request_kwargs(_http_client, workspace_id),
            ) as resp:
                resp.raise_for_status()
                hop_served = True
                async for line in resp.aiter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    try:
                        d = _json.loads(line[6:])
                        usage_frame = d.get("usage")
                        if isinstance(usage_frame, dict) and usage_frame:
                            hop_usage = d
                        c = d["choices"][0]["delta"].get("content") or ""
                        if c:
                            hop_parts.append(c)
                    except Exception:
                        pass
            hop_text = "".join(hop_parts)
        except Exception as exc:
            logger.warning(
                "Non-streaming chain hop failed for workspace=%s model=%s: %s(%s)",
                workspace_id,
                hop_model,
                type(exc).__name__,
                exc,
            )
            hop_text = ""
        if hop_served:
            _record_engine_call(str(hop_body.get("model") or hop_model), workspace_id, hop_usage)

        collected.append(hop_text)
        if hop_text:
            sep = f"\n\n---\n\n{label}\n\n" if label else "\n\n---\n\n"
            combined_parts.append(sep + hop_text)

    full_content = "".join(combined_parts)
    primary_data["choices"][0]["message"]["content"] = full_content
    return JSONResponse(
        content=primary_data,
        headers={"x-portal-route": f"{workspace_id};{backend.id};{primary_model}"},
    )


def _attach_published_links(data: dict[str, Any], results: list[dict[str, Any]] | None) -> None:
    """Canonicalise echoed links to the tool's URLs; append any the answer omitted."""
    if not results:
        return
    for choice in data.get("choices") or []:
        msg = choice.get("message") or {}
        if msg.get("tool_calls") or not isinstance(msg.get("content"), str):
            continue
        msg["content"] = canonicalize_published_links(msg["content"], results)
        msg["content"] += missing_published_suffix(msg["content"], results)


def _apply_non_stream_response(
    data: dict[str, Any],
    backend: Any,
    workspace_id: str,
    target_model: str,
    start_time: float,
    *,
    successful_creation: bool = False,
    keep_names: frozenset[str] = frozenset(),
    model_elapsed_s: float | None = None,
    tool_result_carry: str | None = None,
    thinking_allowed: bool = True,
    published_results: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    """Normalise + record + wrap a completed non-streaming response dict.

    Called from both the normal path and the timeout-retry path in
    ``_try_non_streaming`` to avoid duplicating ~60 lines of post-processing.
    Pure sync — no awaits.
    """
    if not successful_creation:
        for choice in data.get("choices") or []:
            msg = choice.get("message") or {}
            if isinstance(msg.get("content"), str):
                msg["content"] = strip_unbacked_download_lines(msg["content"], keep_names)

    try:
        from portal.platform.inference.router.thinking import (
            NO_ANSWER_MESSAGE,
            normalize_think_message,
        )

        for choice in data.get("choices") or []:
            msg = choice.get("message") or {}
            reasoning_only = normalize_think_message(
                msg,
                workspace_id=workspace_id,
                backend_id=backend.id,
                thinking_allowed=thinking_allowed,
            )
            empty_answer = not str(msg.get("content") or "").strip()
            if (reasoning_only or empty_answer) and not msg.get("tool_calls"):
                # Keep a concise, non-verdict failure visible to ordinary
                # clients. The finish reason gives machine callers a stable
                # way to reject this response without parsing the warning.
                msg["content"] = NO_ANSWER_MESSAGE
                choice["finish_reason"] = (
                    "length"
                    if reasoning_only or choice.get("finish_reason") == "length"
                    else "stop"
                )

    except Exception:
        pass  # Never let normalisation break a valid response

    if workspace_id == "auto-compliance" and published_results:
        for choice in data.get("choices") or []:
            msg = choice.get("message") or {}
            if isinstance(msg.get("content"), str) and not msg.get("tool_calls"):
                quotes = ComplianceQuotes()
                quotes.add_results(published_results)
                msg["content"] = quotes.clean(msg["content"]) + quotes.finish()

    if tool_result_carry:
        for choice in data.get("choices") or []:
            msg = choice.get("message") or {}
            content = str(msg.get("content") or "")
            msg["content"] = f"{content}\n\n{tool_result_carry}" if content else tool_result_carry
    _attach_published_links(data, published_results)

    _elapsed = time.monotonic() - start_time
    _model_total_s = (
        max(0.0, model_elapsed_s)
        if model_elapsed_s is not None
        else max(0.0, _elapsed - (current_portal_timings().get("tool_s") or 0.0))
    )
    _record_usage(
        model=target_model,
        workspace=workspace_id,
        data=data,
        elapsed_seconds=_elapsed,
        **usage_metric_kwargs(data, {"total_s": _model_total_s}),
    )
    data["portal_timings"] = add_model_turn(
        data,
        measured={"total_s": _model_total_s},
    )
    trace_note(portal_timings=data["portal_timings"])
    if "model" not in data or not data["model"]:
        data["model"] = target_model
    if notice := take_truncation_notice():
        for choice in data.get("choices") or []:
            msg = choice.get("message") or {}
            if msg.get("content") is not None and not msg.get("tool_calls"):
                msg["content"] = f"{notice}\n\n{msg['content']}"
    logger.info(
        "Backend %s succeeded for workspace=%s model=%s",
        backend.id,
        workspace_id,
        target_model,
    )
    return JSONResponse(
        content=data,
        headers={"x-portal-route": f"{workspace_id};{backend.id};{target_model}"},
    )


def _recover_or_withhold_markup(
    data: dict[str, Any], tools: list[dict[str, Any]] | None, model: str, workspace_id: str
) -> None:
    """Turn a tool call the model wrote as text into a real ``tool_calls`` entry, or withhold it.

    A reply that carries call markup but no offered tool (a synthesis turn runs with none)
    is call syntax, never an answer: it is cut from the content, not delivered."""
    for choice in data.get("choices") or []:
        msg = choice.get("message") or {}
        if msg.get("tool_calls"):
            continue
        text, salvaged = salvage_text_tool_calls(msg.get("content") or "", tools)
        if salvaged and choice.get("finish_reason") != "length":
            logger.info(
                "NON-STREAM: recovered %d tool call(s) written as text (model=%s)",
                len(salvaged),
                model,
            )
            _tool_calls_recovered.labels(workspace=workspace_id).inc(len(salvaged))
            msg.update(content=text, tool_calls=salvaged)
            choice["finish_reason"] = "tool_calls"
        elif (
            msg.get("content") and (clean := drop_unparsed_markup(msg["content"])) != msg["content"]
        ):
            logger.warning("NON-STREAM: unparseable tool-call markup withheld (model=%s)", model)
            _record_error(workspace_id, "unparsed_tool_call")
            msg["content"] = clean


def _collect_tool_calls(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Every tool call across a response's choices."""
    return [
        tc
        for c in data.get("choices") or []
        for tc in (c.get("message") or {}).get("tool_calls") or []
    ]


def _all_offered(tool_calls: list[dict[str, Any]], offered: Collection[str]) -> bool:
    """True when every call names a tool this request offered (else it is not dispatchable)."""
    return all((tc.get("function") or {}).get("name", "").strip() in offered for tc in tool_calls)


async def _ask_for_owed_document(
    *,
    messages: list[dict[str, Any]],
    pending: tuple[str, ...],
    guard: ToolRepeatGuard,
    last_hop: bool,
    req_body: dict[str, Any],
    choice: Any,
    url: str,
    timeout: httpx.Timeout,
    workspace_id: str,
    offered: Collection[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], bool, dict[str, Any]] | None:
    """One more completion when the turn stopped short of its document create."""
    ask = owed_document_retry(
        guard, pending, tools_offered=not last_hop and bool(req_body.get("tools"))
    )
    if ask is None:
        return None
    messages = [*messages, ask]
    _answer_without_tool_retried.labels(workspace=workspace_id).inc()
    logger.warning(
        "Non-stream: workspace=%s stopped before the requested document; asking once",
        workspace_id,
    )
    request = {**req_body, "messages": messages, "tool_choice": choice}
    pin_owed_document(request, req_body.get("tools"), pending)
    resp = await _post_fitted(_http_client, url, request, timeout, workspace_id)
    _raise_for_backend_status(resp)
    data = _completion_body(resp, workspace_id)
    _recover_or_withhold_markup(
        data, request.get("tools"), str(req_body.get("model", "")), workspace_id
    )
    calls = _collect_tool_calls(data)
    return (
        data,
        messages,
        calls,
        not last_hop and bool(calls) and _all_offered(calls, offered),
        request,
    )


def _retain_client_tool_calls(data: dict[str, Any], client_calls: list[dict[str, Any]]) -> None:
    """Leave only ``client_calls`` on the response, preserving their order."""
    keep = {id(call) for call in client_calls}
    for choice in data.get("choices") or []:
        message = choice.get("message") or {}
        calls = message.get("tool_calls")
        if not isinstance(calls, list):
            continue
        kept = [call for call in calls if id(call) in keep]
        if kept:
            message["tool_calls"] = kept
        else:
            message.pop("tool_calls", None)
            if choice.get("finish_reason") == "tool_calls":
                choice["finish_reason"] = "stop"


async def _dispatch_owned_for_carry(
    calls: list[dict[str, Any]],
    tools: set[str],
    workspace_id: str,
    persona: str,
    guard: ToolRepeatGuard,
) -> list[dict[str, Any]]:
    """Run pipeline-owned calls from a mixed turn, in the order the model emitted them."""
    repeats = [guard.seen(call) for call in calls]
    fresh = iter(
        [
            await _dispatch_tool_call(call, tools, workspace_id, persona, f"ns-{int(time.time())}")
            for call, repeated in zip(calls, repeats, strict=True)
            if not repeated
        ]
    )
    results: list[dict[str, Any]] = []
    for call, repeated in zip(calls, repeats, strict=True):
        if repeated:
            results.append(guard.repeat_result(call))
            _tool_repeat_suppressed.labels(workspace=workspace_id).inc()
            logger.warning(
                "Non-stream tool loop: workspace=%s tool=%s repeated with the same "
                "arguments; answered from the earlier result",
                workspace_id,
                call["function"]["name"],
            )
        else:
            result = next(fresh)
            guard.remember(call, result)
            results.append(result)
    return results


async def _seal_capped_client_calls(
    data: dict[str, Any],
    seal: bool,
    mixed: bool,
    owned: list[dict[str, Any]],
    client_calls: list[dict[str, Any]],
    results: list[dict[str, Any]],
    client: Any,
    url: str,
    timeout: httpx.Timeout,
    req_body: dict[str, Any],
    messages: list[dict[str, Any]],
    guard: ToolRepeatGuard,
    workspace_id: str,
    thinking_allowed: bool,
    creation_succeeded: bool,
    model_started: float,
    carry_tool_calls: list[dict[str, Any]],
    carry_results: list[dict[str, Any]],
) -> tuple[dict[str, Any], float, bool, str | None] | None:
    """A capped workspace answers instead of handing calls back to Open WebUI."""
    if not seal:
        return None
    if mixed:
        history = [
            *messages,
            _assistant_turn(data, owned, thinking_allowed, creation_succeeded),
            *results,
        ]
        data, model_started = await _replace_with_cited_answer(
            client, url, timeout, req_body, history, guard, workspace_id
        )
        return (
            data,
            model_started,
            creation_succeeded,
            format_tool_result_carry(carry_tool_calls, carry_results, force=True),
        )
    if client_calls:
        data, model_started = await _replace_with_cited_answer(
            client, url, timeout, req_body, messages, guard, workspace_id
        )
        return data, model_started, creation_succeeded, None
    return None


async def _settle_client_owned_turn(
    data: dict[str, Any],
    tool_calls: list[dict[str, Any]],
    pipeline_tools: Collection[str],
    request_tools: list[Any] | None,
    workspace_id: str,
    persona: str,
    guard: ToolRepeatGuard,
    carry_tool_calls: list[dict[str, Any]],
    carry_results: list[dict[str, Any]],
    creation_succeeded: bool,
    *,
    client: Any,
    url: str,
    timeout: httpx.Timeout,
    req_body: dict[str, Any],
    messages: list[dict[str, Any]],
    hops: int,
    thinking_allowed: bool,
    target_model: str,
    model_started: float,
    seal_client_calls: bool = False,
) -> tuple[dict[str, Any], float, bool, str | None]:
    """Dispatch owned calls on a mixed turn, then keep the all-client and all-owned exits."""
    owned_names = set(pipeline_tools or ())
    owned, client_calls = partition_tool_calls(tool_calls, owned_names)
    mixed = bool(owned and client_calls)
    results: list[dict[str, Any]] = []
    if mixed:
        results = await _dispatch_owned_for_carry(owned, owned_names, workspace_id, persona, guard)
        creation_succeeded = creation_succeeded or any(
            successful_file_creation(result) for result in results
        )
        carry_tool_calls.extend(owned)
        carry_results.extend(results)
    head = (data, seal_client_calls, mixed, owned, client_calls, results, client, url)
    mid = (timeout, req_body, messages, guard, workspace_id, thinking_allowed)
    tail = (creation_succeeded, model_started, carry_tool_calls, carry_results)
    sealed = await _seal_capped_client_calls(*head, *mid, *tail)
    if sealed is not None:
        return sealed
    if mixed:
        _retain_client_tool_calls(data, client_calls)
        tool_calls = client_calls
    client_owned = {
        (tool.get("function") or {}).get("name") for tool in request_tools or []
    } - owned_names
    if (
        tool_calls
        and not mixed
        and not any((call.get("function") or {}).get("name") in client_owned for call in tool_calls)
    ):
        data, model_started = await _final_toolless_answer(
            client,
            url,
            timeout,
            req_body,
            messages,
            data,
            tool_calls,
            hops,
            thinking_allowed,
            creation_succeeded,
            workspace_id,
            target_model,
            model_started,
        )
    return (
        data,
        model_started,
        creation_succeeded,
        format_tool_result_carry(carry_tool_calls, carry_results, force=mixed),
    )


def _assistant_turn(
    data: dict[str, Any],
    tool_calls: list[dict[str, Any]],
    thinking_allowed: bool,
    creation_succeeded: bool,
    keep_names: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """The model's tool-calling turn as history for the next hop: visible prose and, when
    thinking is on, its reasoning, so an interleaved-thinking model keeps its plan.
    `reasoning_content` is canonical; OllamaNativeTransport maps it to /api/chat `thinking`."""
    content: list[str] = []
    reasoning: list[str] = []
    for choice in data.get("choices") or []:
        message = choice.get("message") or {}
        text = message.get("content")
        inline = ""
        if isinstance(text, str):
            visible, inline = split_think(text)
            if not creation_succeeded:
                visible = strip_unbacked_download_lines(visible, keep_names)
            if visible:
                content.append(visible)
        if thinking_allowed:
            if r := _reasoning_text(message):
                reasoning.append(r)
            if inline:
                reasoning.append(inline)
    turn: dict[str, Any] = {
        "role": "assistant",
        "content": "".join(content) or None,
        "tool_calls": tool_calls,
    }
    if reasoning:
        turn["reasoning_content"] = "".join(reasoning)
    return turn


def _record_intermediate_model(
    data: dict[str, Any], model: str, workspace_id: str, started: float
) -> None:
    """Count tool/grounding hops as model time, excluding discarded prose."""
    timing_data = dict(data)
    if isinstance(data.get("choices"), list):
        timing_data["choices"] = []
        for choice in data["choices"]:
            if isinstance(choice, dict):
                copied = dict(choice)
                copied["message"] = {**(choice.get("message") or {}), "content": ""}
                timing_data["choices"].append(copied)
    if isinstance(data.get("message"), dict):
        timing_data["message"] = {**data["message"], "content": ""}
    timing_data["portal_timings"] = {
        **(data.get("portal_timings") or {}),
        "answer_tokens": 0,
        "answer_s": 0,
    }
    _record_usage(
        model=data.get("model") or model,
        workspace=workspace_id,
        data=timing_data,
        **usage_metric_kwargs(timing_data),
    )
    add_model_turn(timing_data, measured={"total_s": max(0.0, time.monotonic() - started)})
    trace_note(portal_timings=current_portal_timings())


def _clip_ns_batch(
    calls: list[dict[str, Any]], guard: ToolRepeatGuard, dispatched: int, limit: int | None
) -> tuple[list[dict[str, Any]], int, bool]:
    """Fresh-call prefix that still fits the workspace cap."""
    return clip_fresh_calls(calls, [guard.would_repeat(call) for call in calls], dispatched, limit)


async def _replace_with_cited_answer(
    client: Any,
    url: str,
    timeout: httpx.Timeout,
    req_body: dict[str, Any],
    messages: list[dict[str, Any]],
    guard: ToolRepeatGuard,
    workspace_id: str,
) -> tuple[dict[str, Any], float]:
    """One toolless cited answer. Leftover calls are stripped, not returned."""
    body = {**req_body, "messages": list(messages)}
    prepare_cited_synthesis(body, guard)
    started = time.monotonic()
    resp = await _post_fitted(client, url, body, timeout, workspace_id)
    _raise_for_backend_status(resp)
    data = _completion_body(resp, workspace_id)
    _recover_or_withhold_markup(data, None, str(req_body.get("model", "")), workspace_id)
    _strip_emitted_tool_markup(data)
    if not any(
        _visible_answer(choice.get("message") or {}) for choice in data.get("choices") or []
    ):
        for choice in data.get("choices") or []:
            message = choice.setdefault("message", {})
            message["content"] = NO_ANSWER_MESSAGE
            choice["finish_reason"] = "stop"
    return data, started


def _strip_tool_calls(data: dict[str, Any]) -> list[str]:
    dropped: list[str] = []
    for choice in data.get("choices") or []:
        message = choice.get("message") or {}
        for call in message.pop("tool_calls", None) or []:
            dropped.append(str((call.get("function") or {}).get("name", "?")))
        if choice.get("finish_reason") == "tool_calls":
            choice["finish_reason"] = "stop"
    return dropped


def _visible_answer(message: dict[str, Any]) -> str:
    """Answer text a client can read: think blocks and call markup do not count."""
    content = message.get("content")
    if not isinstance(content, str):
        return ""
    return drop_unparsed_markup(strip_think(content)).strip()


def _empty_completion(data: dict[str, Any]) -> bool:
    """No visible answer and no tool call: the engine produced nothing to send."""
    for choice in data.get("choices") or []:
        message = choice.get("message") or {}
        if message.get("tool_calls") or _visible_answer(message):
            return False
    return True


def _reasoning_present(message: dict[str, Any]) -> bool:
    return any(
        isinstance(message.get(name), str) and message.get(name)
        for name in ("reasoning", "reasoning_content", "thinking")
    )


def _budget_spent_on_reasoning(data: dict[str, Any]) -> bool:
    """An empty reply whose whole completion budget went to the reasoning channel."""
    if not _empty_completion(data):
        return False
    choice = (data.get("choices") or [{}])[0] or {}
    return choice.get("finish_reason") == "length" and _reasoning_present(
        choice.get("message") or {}
    )


def _empty_reply_reason(data: dict[str, Any], max_tokens: Any = None) -> str:
    """Why an empty reply is empty, naming a reasoning-spent budget as that cause rather
    than as a model that returns nothing (live 2026-11-20: Nemotron, max_tokens=16)."""
    choice = (data.get("choices") or [{}])[0] or {}
    finish = choice.get("finish_reason")
    reasoning = _reasoning_present(choice.get("message") or {})
    budget = f"max_tokens={max_tokens}" if max_tokens else "the completion budget"
    if finish == "length" and reasoning:
        return f"{budget} ran out on reasoning before any answer (finish_reason='length')"
    if finish == "length":
        return f"{budget} ran out before any answer (finish_reason='length', no reasoning)"
    if reasoning:
        return f"reasoning only, no answer (finish_reason={finish!r})"
    return f"content empty, no tool_calls, finish_reason={finish!r}"


def _strip_emitted_tool_markup(data: dict[str, Any]) -> None:
    """Drop structured calls and textual ``<tool_call>`` wrappers from a toolless reply."""
    _strip_tool_calls(data)
    for choice in data.get("choices") or []:
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            message["content"] = drop_unparsed_markup(content)


def _needs_toolless_first_answer(
    req_body: dict[str, Any], data: dict[str, Any], workspace_id: str
) -> bool:
    """A tool-carrying first turn whose answer the engine swallowed: no text, no call."""
    if not req_body.get("tools") or req_body.get("tool_choice") not in (None, "auto"):
        return False
    if WORKSPACES.get(workspace_id, {}).get("require_tool_before_answer"):
        return False
    if _collect_tool_calls(data):
        return False
    return not any(
        _visible_answer(choice.get("message") or {}) for choice in data.get("choices") or []
    )


async def _retry_empty_toolless_first_answer(
    client: Any,
    url: str,
    timeout: httpx.Timeout,
    req_body: dict[str, Any],
    data: dict[str, Any],
    workspace_id: str,
    target_model: str,
    model_started: float,
) -> tuple[dict[str, Any], float, dict[str, Any]]:
    """One toolless retry when tools swallowed the answer; returns the body actually sent."""
    if not _needs_toolless_first_answer(req_body, data, workspace_id):
        return data, model_started, req_body
    if _budget_spent_on_reasoning(data):
        # The budget, not the tools, swallowed the answer: another 16-token turn cannot help.
        logger.warning(
            "Non-stream: workspace=%s model=%s answered nothing because %s; asking with "
            "tools off cannot help, treating it as a failed hop",
            workspace_id,
            target_model,
            _empty_reply_reason(data, req_body.get("max_tokens")),
        )
        return data, model_started, req_body
    _record_intermediate_model(data, target_model, workspace_id, model_started)
    _empty_answer_retried.labels(workspace=workspace_id).inc()
    trace_note(empty_answer_retried=True)
    logger.warning(
        "Non-stream: workspace=%s model=%s answered nothing with tools attached; "
        "asking once with tools off",
        workspace_id,
        target_model,
    )
    retry_body = {**req_body, "tools": None, "tool_choice": None}
    started = time.monotonic()
    retry_resp = await _post_fitted(client, url, retry_body, timeout, workspace_id)
    _raise_for_backend_status(retry_resp)
    data = _completion_body(retry_resp, workspace_id)
    _recover_or_withhold_markup(data, None, str(req_body.get("model", "")), workspace_id)
    _strip_emitted_tool_markup(data)
    return data, started, retry_body


async def _post_fitted(
    client: Any, url: str, body: dict[str, Any], timeout: httpx.Timeout, workspace_id: str
) -> httpx.Response:
    """POST with the prompt fitted to the seat's window; an unfit prompt raises instead."""
    fit_context(
        body,
        workspace_id=workspace_id,
        model=str(body.get("model") or ""),
        engine=_backend_type_for_url(url),
    )
    response: httpx.Response = await client.post(
        url,
        json=body,
        timeout=timeout,
        **workspace_request_kwargs(client, workspace_id),
    )
    return response


async def _first_answer(
    client: Any,
    url: str,
    timeout: httpx.Timeout,
    req_body: dict[str, Any],
    workspace_id: str,
    target_model: str,
    model_started: float,
) -> tuple[dict[str, Any], float, dict[str, Any]]:
    """POST the turn, recover call markup, then retry once without tools if it came back empty."""
    resp = await _post_fitted(client, url, req_body, timeout, workspace_id)
    _raise_for_backend_status(resp)
    data = _completion_body(resp, workspace_id)
    # P5-OMLX-QWEN3CODER-TOOLTEXT-001: a call the engine's parser missed arrives as content.
    _recover_or_withhold_markup(
        data, req_body.get("tools"), req_body.get("model", ""), workspace_id
    )
    return await _retry_empty_toolless_first_answer(
        client, url, timeout, req_body, data, workspace_id, target_model, model_started
    )


async def _retry_empty_toolless_synthesis(
    client: Any,
    url: str,
    timeout: httpx.Timeout,
    req_body: dict[str, Any],
    messages: list[dict[str, Any]],
    data: dict[str, Any],
    workspace_id: str,
    target_model: str,
    model_started: float,
) -> tuple[dict[str, Any], float, dict[str, Any] | None]:
    """One toolless retry when the synthesis has no visible answer. ``None`` means it was not retried."""
    if any(_visible_answer(choice.get("message") or {}) for choice in data.get("choices") or []):
        return data, model_started, None
    _record_intermediate_model(data, target_model, workspace_id, model_started)
    retry_messages = list(messages)
    if not retry_messages or retry_messages[-1] != FINAL_ANSWER_REQUEST:
        retry_messages.append(FINAL_ANSWER_REQUEST)
    _toolless_synthesis_retried.labels(workspace=workspace_id).inc()
    trace_note(toolless_synthesis_retried=True)
    logger.warning(
        "Non-stream tool loop: workspace=%s model=%s toolless synthesis had no visible "
        "answer; asking once for the final answer",
        workspace_id,
        target_model,
    )
    retry_body = {**req_body, "messages": retry_messages, "tools": None, "tool_choice": None}
    started = time.monotonic()
    retry_resp = await _post_fitted(client, url, retry_body, timeout, workspace_id)
    _raise_for_backend_status(retry_resp)
    data = _completion_body(retry_resp, workspace_id)
    _recover_or_withhold_markup(data, None, str(req_body.get("model", "")), workspace_id)
    _strip_emitted_tool_markup(data)
    return data, started, retry_body


async def _final_toolless_answer(
    client: Any,
    url: str,
    timeout: httpx.Timeout,
    req_body: dict[str, Any],
    messages: list[dict[str, Any]],
    data: dict[str, Any],
    tool_calls: list[dict[str, Any]],
    hops: int,
    thinking_allowed: bool,
    creation_succeeded: bool,
    workspace_id: str,
    target_model: str,
    model_started: float,
) -> tuple[dict[str, Any], float]:
    _record_intermediate_model(data, target_model, workspace_id, model_started)
    dropped = _strip_tool_calls(data)
    logger.info(
        "Non-stream tool loop: workspace=%s model=%s dropping undispatchable tool call(s): %s",
        workspace_id,
        target_model,
        ", ".join(dropped),
    )
    visible = [
        str((c.get("message") or {}).get("content") or "") for c in data.get("choices") or []
    ]
    if any(text.strip() for text in visible):
        return data, time.monotonic()
    final_messages = list(messages)
    if hops == 0:
        final_messages.append(
            _assistant_turn(
                data,
                tool_calls,
                thinking_allowed,
                creation_succeeded,
                keep_names=prior_office_filenames(messages),
            )
        )
    final_messages.append(FINAL_ANSWER_REQUEST)
    final_body = {**req_body, "messages": final_messages, "tools": None, "tool_choice": None}
    started = time.monotonic()
    final_resp = await _post_fitted(client, url, final_body, timeout, workspace_id)
    _raise_for_backend_status(final_resp)
    data = _completion_body(final_resp, workspace_id)
    _recover_or_withhold_markup(data, None, req_body.get("model", ""), workspace_id)
    late = _collect_tool_calls(data)
    if late:
        late_names = _strip_tool_calls(data)
        logger.info(
            "Non-stream tool loop: workspace=%s model=%s final toolless turn still called: %s — "
            "returning the no-answer notice",
            workspace_id,
            target_model,
            ", ".join(late_names),
        )
        for choice in data.get("choices") or []:
            message = choice.get("message") or {}
            if not str(message.get("content") or "").strip():
                message["content"] = NO_ANSWER_MESSAGE
    return data, started


def _request_timeout_for(backend: Any, workspace_config: dict[str, Any]) -> float:
    timeout = getattr(registry, "request_timeout", 300.0)
    if workspace_config.get("emits_reasoning") or backend.type == "omlx":
        timeout = max(timeout, 600.0)
    # stream:false does not expose token chunks while the backend generates, so
    # its read-idle timeout is also the only available external safety ceiling.
    # Keep it aligned with the router's streaming ceiling and log it if reached.
    return max(timeout, 900.0)


async def _try_non_streaming(
    backend: Any,
    body: dict[str, Any],
    workspace_id: str,
    start_time: float,
    *,
    enforce_hint: bool = True,
    persona: str = "",
    tried: dict[tuple[str, str], str] | None = None,
    max_hops: int = 1,
) -> JSONResponse | None:
    """Attempt one non-streaming completion against ``backend``; ``None`` on failure.

    This is the **fallback engine**. It runs in two distinct
    callers:

    1. ``handlers._dispatch_non_streaming`` — iterates candidates until
       one succeeds.
    2. ``streaming._stream_with_fallback`` — when a stream fails before
       any output reached the client, the remaining candidates are tried.

    Every failure path returns ``None`` so the caller's loop can try the
    next candidate — except a request the backend rejects as malformed
    (``BackendRequestError``, HTTP 400/413/422), which every candidate would
    reject alike and which the caller surfaces instead of cascading, and an
    oMLX prefill refusal that survives the free/retry, which the caller may
    still cascade past to a candidate with a different memory profile.
    ``tried`` (shared across one request's attempts) maps each
    ``(chat_url, model)`` pair already attempted to its failure reason:
    several backend groups front the same engine, and resending an identical
    request to it is a repeat, not a fallback. The reasons let the caller
    tell the client why every attempt failed.

    Major steps in order:

    1. **Pick target model** from ``model_hint``.
       Return ``None`` if ``enforce_hint=True`` and the hint isn't
       satisfied.
    2. **Inject Ollama options** via ``_inject_ollama_options``.
    3. **Inject tool schemas** when the persona has effective tools
       AND ``_model_supports_tools(target_model)``.
    4. **POST**, parse JSON.
    5. **Non-streaming tool loop**: dispatch tool calls and synthesize
       up to ``max_hops``; the default is one hop.
     6. **Reasoning normalisation**: keep reasoning in its separate field,
       filter inline protocol wrappers, and classify a reasoning-only result
       as an incomplete answer.
     7. **Record metrics** + **emit ``x-portal-route`` header** so
       callers and operators can see which workspace × backend ×
       model served.

    The streaming variant uses the workspace ``max_tool_hops`` cap, falling
    back to ``MAX_TOOL_HOPS`` when unset. Non-streaming callers default to one
    hop, but a workspace cap also applies to chat requests; undispatched
    end-of-turn calls are stripped and answered by one final toolless turn.
    This path serves callers that own their answer capture
    rather than an interactive stream — API clients, the channels/Telegram
    bot, the Anthropic-compat endpoint, and OWUI task calls. When the final
    toolless turn has no visible answer, the router retries once via
    ``FINAL_ANSWER_REQUEST`` (counter ``portal5_toolless_synthesis_retried_total``).

    Args:
        backend: A ``Backend`` instance from the registry.
        body: The user's full request body. Not mutated.
        workspace_id: For metric labels and config lookup.
        start_time: ``time.monotonic()`` of the original request;
            used for elapsed-time metrics.
        enforce_hint: When ``True``, return ``None`` if the
            backend doesn't carry the hinted model. The caller
            sets this to ``False`` on the last candidate so the
            last shot accepts any model as fallback.
        persona: Persona slug; resolves to ``_PERSONA_MAP`` entry
            for tool authorization. Empty string falls back to
            the workspace-level tool list.

    Returns:
        ``JSONResponse`` on success (200 from the backend, well-formed
        JSON, normalisations applied), ``None`` on any failure mode
        the caller should treat as "try next candidate".
    """
    if _http_client is None:
        return None
    ws_cfg = WORKSPACES.get(workspace_id, {})
    model_hint = ws_cfg.get("model_hint", "")

    # Pick target model from the workspace's model_hint, translating through
    # the backend's aliases (e.g. GGUF hint -> oMLX native id) when the hint
    # isn't served under its literal name.
    _resolved_hint = backend.resolve_model(model_hint) if model_hint else None
    if model_hint and _resolved_hint is not None:
        target_model = _resolved_hint
    elif model_hint and enforce_hint:
        logger.debug(
            "Backend %s lacks hinted model %s for workspace=%s — skipping",
            backend.id,
            model_hint,
            workspace_id,
        )
        return None
    else:
        if not backend.models:
            logger.warning(
                "Backend %s has empty models list — cannot resolve fallback. Skipping.",
                backend.id,
            )
            return None
        if model_hint and tried:
            # The hinted model was reached and failed (error or timeout).
            # Substituting an unrelated model loads it under the same memory
            # pressure and answers with a model the user didn't pick; the
            # any-model last resort is for a hint no healthy backend serves.
            logger.warning(
                "workspace=%s: hinted model %s failed on every backend that serves it — "
                "not substituting a different model",
                workspace_id,
                model_hint,
            )
            return None
        _literal_model = backend.resolve_model(workspace_id)
        target_model = _literal_model if _literal_model is not None else backend.models[0]
        if model_hint and target_model != model_hint:
            logger.warning(
                "workspace=%s: model_hint mismatch — wanted %s, serving %s via %s "
                "(all preferred backends exhausted; response may be from wrong model)",
                workspace_id,
                model_hint,
                target_model,
                backend.id,
            )
            _hint_fallback_total.labels(
                workspace=workspace_id,
                hinted=model_hint,
                served=target_model,
                path="non_streaming",
            ).inc()
            note_hint_mismatch(
                workspace=workspace_id,
                hinted=model_hint,
                served=target_model,
                backend=backend.id,
                path="non_streaming",
            )

    _failover_hop = bool(tried)  # an earlier attempt for this request already failed
    if tried is not None:
        _attempt = (backend.chat_url, target_model)
        if _attempt in tried:
            logger.debug(
                "Backend %s: %s on %s already attempted for this request — skipping",
                backend.id,
                target_model,
                backend.chat_url,
            )
            return None
        tried[_attempt] = ""

    if enforce_hint:
        logger.info(
            "Non-stream routing: workspace=%s backend=%s model=%s",
            workspace_id,
            backend.id,
            target_model,
        )

    # oMLX prefill and reasoning requests get at least 600s; others use the registry timeout.
    _req_timeout = _request_timeout_for(backend, ws_cfg)
    _timeout_obj = httpx.Timeout(_req_timeout, connect=5.0)

    req_body = {**body, "model": target_model, "stream": False}
    req_body.pop("portal_bite_max_hops", None)
    if backend.type == "ollama":
        req_body = _inject_ollama_options(req_body, workspace_id)
    elif backend.type == "omlx":
        req_body = _inject_omlx_options(req_body, workspace_id)
    _ns_thinking_allowed = _thinking_enabled(req_body)

    # Inject tool schemas — same logic as the streaming path. Required when
    # _try_non_streaming is used as a fallback after a streaming attempt fails
    # (empty streaming chunks indicate a streaming/non-streaming shape
    # mismatch), so the tool schemas aren't silently dropped in the fallback.
    _persona_data: PersonaSpec | dict[str, Any] = _PERSONA_MAP.get(persona, {}) if persona else {}
    _ns_tools = resolve_bite_tool_pool(
        req_body, persona, workspace_id, _PERSONA_MAP, WORKSPACES, _resolve_persona_tools
    )
    # portal_client_tools_only / portal_no_tools / the non-tool-model strip:
    # same contract as streaming._build_streaming_request, so a request (or a
    # stream's non-streaming fallback) behaves the same in either mode.
    _ns_tools = apply_eval_scope(req_body, _ns_tools)
    _ns_tools, _bite_allowlist = apply_bite_tool_scope(req_body, _ns_tools)
    _ns_client_tools_only = bool(req_body.pop("portal_client_tools_only", False))
    if _ns_client_tools_only or req_body.get("tool_choice") == "none":
        _ns_tools = []  # client-only tools, or an explicit no-tool turn
    _supports_tools = _model_supports_tools(target_model)
    if req_body.pop("portal_no_tools", False) or not _supports_tools:
        req_body.pop("tools", None)
        req_body.pop("tool_choice", None)
        _ns_tools = []
    if _ns_tools and _supports_tools:
        from portal.platform.inference.tool_registry import tool_registry  # noqa: PLC0415

        # Same offer rule as streaming: a document-only selection stays wide.
        _ns_offer_tools, _required_tools, _keep_client_tools = explicit_required_offer(
            req_body.get("messages", []),
            _ns_tools,
            req_body.get("tool_choice"),
            _select_explicit_required_tools,
        )
        if _required_tools:
            req_body["tool_choice"] = "required"
            logger.info(
                "Tool-call (non-stream): workspace=%s explicit side-effect intent "
                "selected required tools=%s",
                workspace_id,
                _required_tools,
            )
        await tool_registry.refresh()
        filter_bite_client_tools(
            req_body,
            _bite_allowlist,
            _ns_tools,
            tool_registry.list_tool_names(),
        )
        _tools_arr = tool_registry.get_openai_tools(_ns_offer_tools)
        # Merge client-injected tools with workspace tools — same logic as the
        # streaming path (handlers.py). Without this, clients (e.g. bench
        # blue/purple) that inject domain-specific tools via body["tools"]
        # had them silently discarded and replaced with only the workspace's
        # own registered tools (found 2026-07-05).
        _client_tools = req_body.get("tools", []) if _keep_client_tools else []
        if _tools_arr:
            if _client_tools:
                merge_client_tools(
                    _tools_arr,
                    _client_tools,
                    tool_registry.list_tool_names(),
                    drop_portal_mirrors=_bite_allowlist is None,
                )
            req_body["tools"] = _tools_arr
            req_body["tool_choice"] = (
                req_body.get("tool_choice")
                or _resolve_persona_tool_choice(_persona_data)
                or WORKSPACES.get(workspace_id, {}).get("tool_choice")
                or "auto"
            )
            logger.info(
                "Tool-call (non-stream): workspace=%s persona=%s model=%s exposed %d tools (merged)",
                workspace_id,
                persona or "(none)",
                target_model,
                len(_tools_arr),
            )

    note_tools_exposed(req_body)

    _prefill_refusal: str | None = None
    _local_refusal = False
    _last_request_body: dict[str, Any] = req_body

    async def _run_request() -> JSONResponse | None:
        """POST → tool loop → normalise → return. None on any failure."""

        nonlocal _prefill_refusal, _last_request_body, _local_refusal
        carry_tool_calls: list[dict[str, Any]] = []
        carry_results: list[dict[str, Any]] = []
        _prefill_refusal = None
        _local_refusal = False
        _last_request_body = req_body
        try:
            _req_tools = len(req_body.get("tools", []))
            _req_msgs = len(req_body.get("messages", []))
            _req_model = req_body.get("model", "?")
            logger.info(
                "NON-STREAM POST → %s | model=%s %d msgs, %d tools | timeout=%s",
                backend.chat_url,
                _req_model,
                _req_msgs,
                _req_tools,
                _timeout_obj,
            )
            # Log tool names so we can see what's exposed
            _tool_names = [
                t.get("function", {}).get("name", "?") for t in req_body.get("tools", [])
            ]
            logger.info("NON-STREAM tools: %s", _tool_names)
            trace_capture(backend_request=req_body)
            _model_started = time.monotonic()
            data, _model_started, _last_request_body = await _first_answer(
                _http_client,
                backend.chat_url,
                _timeout_obj,
                req_body,
                workspace_id,
                target_model,
                _model_started,
            )
            _resp_tc: list[dict[str, Any]] = []
            for _c in data.get("choices") or []:
                _resp_tc.extend((_c.get("message") or {}).get("tool_calls") or [])
            _resp_content = ""
            for _c in data.get("choices") or []:
                # content is null on a tool-call reply from OpenAI-shaped
                # engines; slicing None failed every such response.
                _resp_content = ((_c.get("message") or {}).get("content") or "")[:200]
            logger.info(
                "NON-STREAM ← %s | %d tool_calls, content=%r",
                backend.chat_url,
                len(_resp_tc),
                _resp_content[:100],
            )

            # Non-streaming tool loop: if the model returned tool_calls, dispatch them
            # and call the model once more for synthesis. This handles OWUI's second
            # non-streaming request (which it always sends when workspace tools are enabled)
            # so that the committed DB response contains the recalled content, not a stub.
            _ns_tool_calls: list[dict[str, Any]] = []
            for _c in data.get("choices") or []:
                _ns_tool_calls.extend((_c.get("message") or {}).get("tool_calls") or [])

            if not _ns_tool_calls and _empty_completion(data):
                # 200 with no content and no call is not an answer (2026-11-20: a
                # one-token thinking warm-up was logged as success, then the seat's
                # fallback copy was loaded and the oMLX copy evicted).
                reason = _empty_reply_reason(data, req_body.get("max_tokens"))
                _record_error(
                    workspace_id,
                    "empty_completion_budget"
                    if _budget_spent_on_reasoning(data)
                    else "empty_completion",
                )
                if tried is not None:
                    tried[(backend.chat_url, target_model)] = (
                        f"{target_model}: empty completion ({reason})"
                    )
                logger.warning(
                    "Non-stream: workspace=%s model=%s returned an empty completion (%s); "
                    "treating it as a failed hop",
                    workspace_id,
                    target_model,
                    reason,
                )
                return None

            # Only auto-dispatch when every requested call belongs to the
            # workspace's own whitelist. A client-injected tool (e.g. bench
            # blue/purple's synthetic query_windows_events) has no real MCP
            # registry entry — _dispatch_tool_call correctly rejects it, but
            # that consumes the tool_calls and forces a synthesis reply
            # instead of returning them to the caller to handle itself
            # (found 2026-07-05: auto-blueteam's own tools mixed with
            # client-injected ones caused every client tool call to be
            # silently rejected and turned into a prose "unavailable" answer).
            _ns_dispatchable = bool(_ns_tools) and all(
                (tc.get("function") or {}).get("name", "").strip() in _ns_tools
                for tc in _ns_tool_calls
            )
            _ns_messages = list(req_body.get("messages") or [])
            _ns_hops = 0
            _ns_guard = ToolRepeatGuard()
            _ns_call_limit = _configured_tool_calls(workspace_id)
            _ns_fresh_total = 0
            _close_for_budget = False
            _ns_tool_byte_budget = tool_result_byte_budget(workspace_context_limit(workspace_id))
            _ns_tool_result_bytes = 0
            # no file tools offered: nothing to filter
            _ns_creation_succeeded = not offers_file_creation(req_body.get("tools"))
            _ns_keep_names = prior_office_filenames(req_body.get("messages"))
            _ns_require_tool = bool(
                WORKSPACES.get(workspace_id, {}).get("require_tool_before_answer")
            )
            _pending_documents = pending_document_creates(
                list(req_body.get("messages") or []),
                set(_ns_tools),
                req_body.get("tool_choice"),
                _select_explicit_required_tools,
            )
            if (
                (_ns_require_tool or req_body.get("tool_choice") == "required")
                and req_body.get("tools")
                and not _ns_tool_calls
                and any(
                    (_c.get("message") or {}).get("content") for _c in data.get("choices") or []
                )
            ):
                # Answered with no tool call although one was wanted (a require_tool
                # workspace, or tool_choice="required" that Ollama cannot express): ask
                # once for the call (tools still offered); an answer that is still
                # ungrounded on a require_tool workspace is delivered with a notice.
                _ask = no_tool_call_retry(_ns_guard, _ns_require_tool)
                if _ask is not None:
                    _answer_without_tool_retried.labels(workspace=workspace_id).inc()
                    logger.warning(
                        "Non-stream: workspace=%s answered without a tool call; asking once for a %s",
                        workspace_id,
                        "grounded answer" if _ns_require_tool else "tool call first",
                    )
                    _ns_messages = [*_ns_messages, _ask]
                    _record_intermediate_model(data, target_model, workspace_id, _model_started)
                    _model_started = time.monotonic()
                    _last_request_body = {**req_body, "messages": _ns_messages}
                    _ns_retry = await _post_fitted(
                        _http_client,
                        backend.chat_url,
                        _last_request_body,
                        _timeout_obj,
                        workspace_id,
                    )
                    _raise_for_backend_status(_ns_retry)
                    data = _completion_body(_ns_retry, workspace_id)
                    _recover_or_withhold_markup(
                        data, req_body.get("tools"), req_body.get("model", ""), workspace_id
                    )
                    _ns_tool_calls = _collect_tool_calls(data)
                    _ns_dispatchable = bool(_ns_tools) and _all_offered(_ns_tool_calls, _ns_tools)
            while _ns_tool_calls and _ns_dispatchable:
                _record_intermediate_model(data, target_model, workspace_id, _model_started)
                _kept, _ns_fresh_total, _spent_batch = _clip_ns_batch(
                    _ns_tool_calls, _ns_guard, _ns_fresh_total, _ns_call_limit
                )
                if not _kept:
                    _close_for_budget = True
                    break
                _ns_tool_calls = _kept
                _ns_hops += 1
                _ns_repeats = [_ns_guard.seen(tc) for tc in _ns_tool_calls]
                # In emitted order, one at a time: dependent calls must see each other land.
                _ns_fresh = iter(
                    [
                        await _dispatch_tool_call(
                            tc, set(_ns_tools), workspace_id, persona, f"ns-{int(time.time())}"
                        )
                        for tc, rep in zip(_ns_tool_calls, _ns_repeats, strict=True)
                        if not rep
                    ]
                )
                _ns_dispatch = []
                for tc, rep in zip(_ns_tool_calls, _ns_repeats, strict=True):
                    if rep:
                        _ns_dispatch.append(_ns_guard.repeat_result(tc))
                        _tool_repeat_suppressed.labels(workspace=workspace_id).inc()
                        logger.warning(
                            "Non-stream tool loop: workspace=%s tool=%s repeated with the same "
                            "arguments; answered from the earlier result",
                            workspace_id,
                            tc["function"]["name"],
                        )
                    else:
                        _ns_result = next(_ns_fresh)
                        _ns_guard.remember(tc, _ns_result)
                        _ns_dispatch.append(_ns_result)
                _ns_creation_succeeded = _ns_creation_succeeded or any(
                    successful_file_creation(result) for result in _ns_dispatch
                )
                carry_tool_calls.extend(_ns_tool_calls)
                carry_results.extend(_ns_dispatch)
                _ns_assistant_msg = _assistant_turn(
                    data,
                    _ns_tool_calls,
                    _ns_thinking_allowed,
                    _ns_creation_succeeded,
                    keep_names=_ns_keep_names,
                )
                _ns_messages = _ns_messages + [_ns_assistant_msg] + list(_ns_dispatch)
                _ns_tool_result_bytes = apply_tool_byte_budget(
                    _ns_tool_result_bytes,
                    _ns_dispatch,
                    _ns_tool_byte_budget,
                    workspace_id,
                )
                # Every turn but the last keeps the tools, so a turn that needs a second
                # lookup gets it; the last is the synthesis, run with none.
                _ns_last = _ns_hops >= max_hops or _ns_guard.force_synthesis or _spent_batch
                if (
                    _ns_guard.force_synthesis
                    and not _spent_batch
                    and (not _ns_messages or _ns_messages[-1] != FINAL_ANSWER_REQUEST)
                ):
                    _ns_messages = [*_ns_messages, FINAL_ANSWER_REQUEST]
                _ns_synth_choice, _pending_documents = choice_after_documents(
                    req_body.get("tool_choice"), _ns_tool_calls, _pending_documents
                )
                _hop_tools = (
                    tools_for_owed_document(
                        req_body.get("tools"), _ns_synth_choice, _pending_documents
                    )
                    if _pending_documents
                    else req_body.get("tools")
                )
                _synth_body = {
                    **req_body,
                    "messages": _ns_messages,
                    "tools": None if _ns_last else _hop_tools,
                    "tool_choice": None if _ns_last else _ns_synth_choice,
                }
                if _spent_batch:
                    prepare_cited_synthesis(_synth_body, _ns_guard)
                elif _ns_guard.force_synthesis:
                    prepare_toolless_finalizer(_synth_body, _ns_guard)
                _last_request_body = _synth_body
                _model_started = time.monotonic()
                _synth_resp = await _post_fitted(
                    _http_client, backend.chat_url, _synth_body, _timeout_obj, workspace_id
                )
                _raise_for_backend_status(_synth_resp)
                data = _completion_body(_synth_resp, workspace_id)
                _recover_or_withhold_markup(
                    data, _synth_body.get("tools"), req_body.get("model", ""), workspace_id
                )
                if _ns_last:
                    data, _model_started, _retry_body = await _retry_empty_toolless_synthesis(
                        _http_client,
                        backend.chat_url,
                        _timeout_obj,
                        req_body,
                        _ns_messages,
                        data,
                        workspace_id,
                        target_model,
                        _model_started,
                    )
                    if _retry_body is not None:
                        _last_request_body = _retry_body
                logger.info(
                    "Non-stream tool loop: workspace=%s hop %d dispatched %d tool(s)",
                    workspace_id,
                    _ns_hops,
                    len(_ns_tool_calls),
                )
                _ns_tool_calls = _collect_tool_calls(data)
                _ns_dispatchable = (
                    not _ns_last
                    and bool(_ns_tool_calls)
                    and _all_offered(_ns_tool_calls, _ns_tools)
                )
                _owed = await _ask_for_owed_document(
                    messages=_ns_messages,
                    pending=_pending_documents,
                    guard=_ns_guard,
                    last_hop=_ns_last,
                    req_body=req_body,
                    choice=_ns_synth_choice,
                    url=backend.chat_url,
                    timeout=_timeout_obj,
                    workspace_id=workspace_id,
                    offered=set(_ns_tools),
                )
                if _owed is not None:
                    (
                        data,
                        _ns_messages,
                        _ns_tool_calls,
                        _ns_dispatchable,
                        _last_request_body,
                    ) = _owed

            if _close_for_budget:
                data, _model_started = await _replace_with_cited_answer(
                    _http_client,
                    backend.chat_url,
                    _timeout_obj,
                    req_body,
                    _ns_messages,
                    _ns_guard,
                    workspace_id,
                )
                _ns_tool_calls = []

            # Client calls go back to the caller. Owned calls in that turn are dispatched first.
            (
                data,
                _model_started,
                _ns_creation_succeeded,
                _ns_carry,
            ) = await _settle_client_owned_turn(
                data,
                _ns_tool_calls,
                set(_ns_tools or ()),
                body.get("tools"),
                workspace_id,
                persona,
                _ns_guard,
                carry_tool_calls,
                carry_results,
                _ns_creation_succeeded,
                client=_http_client,
                url=backend.chat_url,
                timeout=_timeout_obj,
                req_body=req_body,
                messages=_ns_messages,
                hops=_ns_hops,
                thinking_allowed=_ns_thinking_allowed,
                target_model=target_model,
                model_started=_model_started,
                # Client-only callers run their own loop; the cap seals workspace turns only.
                seal_client_calls=_ns_call_limit is not None and not _ns_client_tools_only,
            )

            if _ns_guard.grounding_retried and not _ns_guard.grounded:
                for _c in data.get("choices") or []:
                    _m = _c.get("message") or {}
                    _m["content"] = (_m.get("content") or "") + UNGROUNDED_NOTICE

            # Salient memory write-back (fire-and-forget; once per OWUI turn).
            # Persists only salient USER statements; no-op unless the workspace
            # sets memory_writeback. Never blocks or fails the response.
            from portal.platform.inference.router.context_inject import schedule_writeback

            schedule_writeback(workspace_id, body.get("messages", []), get_correlation_id())

            return _apply_non_stream_response(
                data,
                backend,
                workspace_id,
                target_model,
                start_time,
                successful_creation=_ns_creation_succeeded,
                keep_names=_ns_keep_names,
                model_elapsed_s=max(0.0, time.monotonic() - _model_started),
                tool_result_carry=_ns_carry,
                thinking_allowed=_ns_thinking_allowed,
                published_results=carry_results,
            )
        except safety_guard.ToolResultGuardError as exc:
            return _tool_result_refusal_response(exc, target_model)
        except (httpx.TimeoutException, BackendRequestError):
            raise  # timeout: outer handler checks /api/ps; 4xx: caller surfaces it
        except ContextOverflowError as exc:
            # A local refusal: nothing was sent, so the backend did not fail —
            # record and cascade without a P-2 pin (the pin blocked later loads,
            # 2026-11-20 bench cascade).
            _local_refusal = True
            if tried is not None:
                tried[(backend.chat_url, target_model)] = f"{target_model}: {exc}"
            logger.warning(
                "Backend %s refused locally for workspace=%s model=%s: %s",
                backend.id,
                workspace_id,
                target_model,
                str(exc)[:300],
            )
            return None
        except Exception as exc:
            # The cause used to be swallowed: a cascade to the next candidate
            # left only "Backend X failed" in the log.
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            raw_body = exc.response.content if isinstance(exc, httpx.HTTPStatusError) else b""
            detail = backend_error_detail(raw_body) if status is not None else str(exc)
            _prefill_refusal = _omlx_prefill_refusal_detail(backend, exc)
            if tried is not None:
                tried[(backend.chat_url, target_model)] = f"{target_model}: {detail[:300]}"
            logger.warning(
                "Backend %s request failed for workspace=%s model=%s: %s: %s",
                backend.id,
                workspace_id,
                target_model,
                type(exc).__name__,
                detail[:300],
            )
            trace_span(
                "backend.failed",
                backend=backend.id,
                model=target_model,
                status_code=status,
                error=detail[:200],
            )
            if status is None and _is_capacity_error(detail):
                # An engine's memory refusal written inside an HTTP 200 body is a
                # capacity refusal, not a malformed request: the caller may cascade,
                # and an API client is told what it was, not "all backends failed".
                raise BackendRequestError(400, detail) from None
            return None

    try:
        from portal.platform.inference.router.backend_introspect import make_room_for_omlx

        await make_room_for_omlx(backend, body)
        result = await _run_request()
        if (
            result is None
            and getattr(backend, "type", "") == "omlx"
            and _is_capacity_error((tried or {}).get((backend.chat_url, target_model), ""))
        ):
            # oMLX rejected the prompt for memory held by idle Ollama models it
            # cannot reclaim: free them and retry oMLX once before cascading.
            from portal.platform.inference.router.backend_introspect import free_ollama_for_omlx

            freed = await free_ollama_for_omlx()
            if freed:
                logger.info(
                    "oMLX capacity rejection for workspace=%s; freed Ollama %s, retrying oMLX",
                    workspace_id,
                    freed,
                )
                result = await _run_request()
        if result is not None:
            if _failover_hop:
                _protect_served_model(backend, target_model)
            return result
        _raise_prefill_capacity_error(_prefill_refusal, _last_request_body)
        # Non-timeout failure (HTTP error, JSON parse, etc.) — cascade immediately.
        if not _local_refusal:  # a local refusal is not a backend failure (P-2)
            _note_failed_model(backend, target_model)
        logger.warning(
            "Backend %s failed for workspace=%s — trying next candidate",
            backend.id,
            workspace_id,
        )
        return None
    except httpx.TimeoutException as timeout_exc:
        # Before cascading, check whether the engine is still running the model.
        # A timeout on a reasoning model mid-generation is not a backend failure.
        logger.warning(
            "Backend %s timed out [%s] for workspace=%s (%.0fs; non-stream external safety/read-idle limit) — probing engine state",
            backend.id,
            type(timeout_exc).__name__,
            workspace_id,
            _req_timeout,
        )
        from portal.platform.inference.router.backend_introspect import (
            model_still_running as _msr,
        )

        _model_still_running = await _msr(backend.chat_url, timeout_s=60.0)

        if _model_still_running:
            logger.warning(
                "Backend %s: engine reports model still running — retrying once with %.0fs timeout",
                backend.id,
                _req_timeout,
            )
            try:
                result = await _run_request()
            except httpx.TimeoutException:
                result = None  # a second timeout must cascade, not escape
            if result is not None:
                if _failover_hop:
                    _protect_served_model(backend, target_model)
                return result
        if tried is not None:
            tried[(backend.chat_url, target_model)] = (
                f"{target_model}: timed out after {_req_timeout:.0f}s"
            )
        if _model_still_running:
            logger.warning(
                "Backend %s retry also failed for workspace=%s — cascading",
                backend.id,
                workspace_id,
            )
        else:
            logger.warning(
                "Backend %s: engine unreachable or no model running — cascading to next candidate",
                backend.id,
            )
        _note_failed_model(backend, target_model)
        return None
