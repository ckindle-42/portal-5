"""Non-streaming request dispatch.

Mirror of router/streaming.py for non-streaming completion requests.
Both modules are called from the chat_completions handler; the
streaming/non-streaming branch is decided by the request body's
``stream`` flag.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from typing import Any, cast

import httpx
from fastapi.responses import JSONResponse

from portal.platform.inference.config import PersonaSpec
from portal.platform.inference.model_addressing import workspace_context_limit
from portal.platform.inference.router import safety_guard
from portal.platform.inference.router.backend_introspect import (
    _approx_prompt_tokens,
    _backend_type_for_url,
)
from portal.platform.inference.router.compliance_quotes import (
    ComplianceQuotes,
    is_compliance_workspace,
)
from portal.platform.inference.router.context_budget import ContextOverflowError
from portal.platform.inference.router.context_budget import fit_prompt_for_request as fit_context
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
    note_tools_exposed,
    resolve_bite_tool_pool,
)
from portal.platform.inference.router.metrics import (
    _answer_without_tool_retried,
    _empty_answer_retried,
    _hint_fallback_total,
    _tool_calls_recovered,
    _toolless_synthesis_retried,
)
from portal.platform.inference.router.power import _record_engine_call, _record_usage
from portal.platform.inference.router.provenance import provenance_footer
from portal.platform.inference.router.refusal import (
    classify_refusal,
    free_idle_residents,
    log_decision,
    wait_engine_idle,
)
from portal.platform.inference.router.state import _record_error
from portal.platform.inference.router.text_tool_calls import (
    drop_unparsed_markup,
    salvage_text_tool_calls,
)
from portal.platform.inference.router.thinking import (
    NO_ANSWER_MESSAGE,
    TOKEN_LIMIT_NOTICE,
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
    clip_fresh_calls,
    next_hop_tool_offer,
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
    route_headers,
)
from portal.platform.inference.router.workspaces import (
    _PERSONA_MAP,
    WORKSPACES,
    _configured_tool_calls,
    _resolve_persona_tool_choice,
    _resolve_persona_tools,
)
from portal.platform.mcp_host.logging_config import log_user_content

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


class BackendInBandError(ValueError):
    """An error object a backend wrote inside an HTTP 200 body instead of a completion."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"backend error instead of a completion: {detail}")
        self.detail = detail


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
    # oMLX 0.9's live preflight wording (docs/findings/QAT2_GROUP_ROOT_20261127.md) matched none.
    "preflight rejected",
    "prefill would require",
    "prefill limit",
    "dynamic ceiling",
    "metal_cap",
    "wired_limit",
)


def is_omlx_capacity_refusal(status: int, detail: bytes | str) -> bool:
    """An oMLX capacity refusal that freeing idle Ollama residents can cure: the 400 prefill
    guard or the 507 load ceiling ("does not fit under the dynamic memory ceiling"). Used by
    every path (streamed, tool-loop, non-streamed), so all three free and retry the same way."""
    return status in (400, 507) and _is_capacity_error(backend_error_detail(detail))


#: The shapes oMLX's prompt-specific prefill refusal takes, including the 0.9 wording.
_PREFILL_REFUSAL_TERMS = (
    "prefill memory guard",
    "preflight rejected",
    "prefill would require",
    "prefill limit",
)


def is_omlx_prefill_refusal(status: int, detail: bytes | str) -> bool:
    """Identify oMLX's prompt-specific prefill guard response."""
    low = backend_error_detail(detail).lower().replace("_", " ")
    return status == 400 and any(term in low for term in _PREFILL_REFUSAL_TERMS)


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
        raise BackendInBandError(detail)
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


def engine_wire_body(body: dict[str, Any]) -> dict[str, Any]:
    """Copy of ``body`` with Pipeline-private keys removed before an engine POST."""
    return {
        key: value
        for key, value in body.items()
        if not (key.startswith("portal_") or key.startswith("_portal_"))
    }


def _with_engine_options(
    body: dict[str, Any], backend_type: str, workspace_id: str
) -> dict[str, Any]:
    """Inject engine-specific sampling and runtime options onto ``body``."""
    if backend_type == "ollama":
        return _inject_ollama_options(body, workspace_id)
    if backend_type == "omlx":
        return _inject_omlx_options(body, workspace_id)
    return body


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
        body = _with_engine_options(body, b.type, workspace_id)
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
            await fit_context(
                hop_body,
                workspace_id=workspace_id,
                model=str(hop_body.get("model") or hop_model),
                engine=_backend_type_for_url(hop_url),
            )
            async with _http_client.stream(
                "POST",
                hop_url,
                json=engine_wire_body(hop_body),
                **workspace_request_kwargs(_http_client, workspace_id),
            ) as resp:
                resp.raise_for_status()
                hop_served = True
                async for line in resp.aiter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    try:
                        d = _json.loads(line[6:])
                    except ValueError:
                        continue
                    if isinstance(d, dict) and d.get("error"):
                        raise RuntimeError(f"engine error: {str(d['error'])[:200]}")
                    try:
                        usage_frame = d.get("usage")
                        if isinstance(usage_frame, dict) and usage_frame:
                            hop_usage = d
                        c = d["choices"][0]["delta"].get("content") or ""
                        if c:
                            hop_parts.append(c)
                    except Exception:
                        pass
            hop_failed = not "".join(hop_parts).strip()
        except Exception as exc:
            hop_failed = True
            logger.warning(
                "Non-streaming chain hop failed for workspace=%s model=%s: %s(%s)",
                workspace_id,
                hop_model,
                type(exc).__name__,
                exc,
            )
        hop_text = "".join(hop_parts)
        if footer := provenance_footer(hop_text, [], []):
            hop_text += footer
        if hop_served:
            _record_engine_call(str(hop_body.get("model") or hop_model), workspace_id, hop_usage)

        collected.append(hop_text)
        sep = f"\n\n---\n\n{label}\n\n" if label else "\n\n---\n\n"
        if hop_failed:
            # A later hop must not build on a missing one; say what is not there and stop.
            combined_parts.append(
                f"{sep}{hop_text}\n\n⚠️ This step failed on {hop_model}, so it and any later "
                "steps are missing or incomplete."
            )
            break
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


def _append_provenance(
    data: dict[str, Any],
    calls: list[dict[str, Any]] | None,
    results: list[dict[str, Any]] | None,
) -> None:
    """Append the turn's provenance line to each finished answer text."""
    for choice in data.get("choices") or []:
        msg = choice.get("message") or {}
        if not isinstance(msg.get("content"), str) or msg.get("tool_calls"):
            continue
        if footer := provenance_footer(msg["content"], calls or [], results or []):
            msg["content"] += footer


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
    quote_filter: ComplianceQuotes | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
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
            if choice.get("finish_reason") == "length" and not msg.get("tool_calls"):
                content = msg.get("content") or ""
                msg["content"] = (
                    f"{content.rstrip()}\n\n{TOKEN_LIMIT_NOTICE}"
                    if isinstance(content, str) and content.strip()
                    else TOKEN_LIMIT_NOTICE
                )
                continue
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

    if is_compliance_workspace(workspace_id):
        quotes = quote_filter or ComplianceQuotes()
        if quote_filter is None:
            quotes.observe_results(published_results or [])
            quotes.add_results(published_results or [])
        for choice in data.get("choices") or []:
            msg = choice.get("message") or {}
            if isinstance(msg.get("content"), str) and not msg.get("tool_calls"):
                msg["content"] = quotes.clean(msg["content"]) + quotes.finish()

    _append_provenance(data, tool_calls, published_results)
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
        headers=route_headers(workspace_id, backend, target_model),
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
    """Run one hop's owned calls, overlapping independent ones, repeats from ``guard``."""
    return await dispatch_guarded_tool_calls(
        calls,
        tools,
        workspace_id,
        persona,
        lambda: f"ns-{int(time.time())}",
        guard,
        dispatch_fn=_dispatch_tool_call,
        on_repeat=lambda call: logger.warning(
            "Non-stream tool loop: workspace=%s tool=%s repeated with the same "
            "arguments; answered from the earlier result",
            workspace_id,
            call["function"]["name"],
        ),
    )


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


def _completion_hit_token_limit(data: dict[str, Any]) -> bool:
    """Whether any choice ended because its completion token budget ran out."""
    return any(choice.get("finish_reason") == "length" for choice in data.get("choices") or [])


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
    if _completion_hit_token_limit(data):
        logger.warning(
            "Non-stream: workspace=%s model=%s reached its completion token limit; "
            "preserving the partial response",
            workspace_id,
            target_model,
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
    await fit_context(
        body,
        workspace_id=workspace_id,
        model=str(body.get("model") or ""),
        engine=_backend_type_for_url(url),
    )
    return await _post_with_liveness(client, url, engine_wire_body(body), timeout, workspace_id)


#: Last-resort safeguard for a non-streamed socket the engine still reports active (hung-socket).
_HUNG_SOCKET_S = 6 * 3600.0


class _NonStreamTimeout(httpx.Timeout):
    """Connect timeout plus the idle window of the non-stream liveness loop."""

    def __init__(self, idle_s: float, connect_s: float = 5.0) -> None:
        super().__init__(None, connect=connect_s, write=idle_s, pool=idle_s)
        self.idle_s = idle_s


async def _post_with_liveness(
    client: Any,
    url: str,
    body: dict[str, Any],
    timeout: httpx.Timeout,
    workspace_id: str,
) -> httpx.Response:
    """POST without a fixed read cap; extend while the engine reports the request active."""
    idle_s = float(getattr(timeout, "idle_s", None) or timeout.read or timeout.write or 300.0)
    model = str(body.get("model") or "")
    task = asyncio.ensure_future(
        client.post(
            url,
            json=body,
            timeout=timeout,
            **workspace_request_kwargs(client, workspace_id),
        )
    )
    started = time.monotonic()
    try:
        while True:
            elapsed = time.monotonic() - started
            remaining = _HUNG_SOCKET_S - elapsed
            if remaining <= 0:
                raise httpx.ReadTimeout(
                    f"non-stream request to {url} still open after {elapsed:.0f}s "
                    "(hung-socket safeguard)"
                )
            done, _ = await asyncio.wait({task}, timeout=min(idle_s, remaining))
            if task in done:
                return cast(httpx.Response, task.result())
            from portal.platform.inference.router.backend_introspect import turn_engine_alive

            alive = await turn_engine_alive(url, model)
            elapsed = time.monotonic() - started
            if not alive:
                raise httpx.ReadTimeout(
                    f"non-stream request to {url} idle {elapsed:.0f}s; "
                    "engine reports no active request"
                )
            logger.info(
                "non-stream request to %s still held by engine after %.0fs "
                "(model=%s workspace=%s); extending liveness window",
                url,
                elapsed,
                model,
                workspace_id,
            )
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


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
    """Idle window before a non-streamed engine request's liveness is probed again."""
    timeout = getattr(registry, "request_timeout", 300.0)
    if workspace_config.get("emits_reasoning") or backend.type == "omlx":
        timeout = max(timeout, 600.0)
    return timeout


@dataclass
class _NonStreamAttemptResult:
    response: JSONResponse | None = None
    prefill_refusal: str | None = None
    local_refusal: bool = False
    last_request_body: dict[str, Any] = field(default_factory=dict)
    refusal_status: int | None = None
    refusal_detail: str = ""


@dataclass
class _NonStreamLoopState:
    messages: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    dispatchable: bool
    guard: ToolRepeatGuard
    call_limit: int | None
    tool_byte_budget: int
    creation_succeeded: bool
    keep_names: frozenset[str]
    require_tool: bool
    pending_documents: tuple[str, ...]
    quote_filter: ComplianceQuotes | None
    carry_tool_calls: list[dict[str, Any]] = field(default_factory=list)
    carry_results: list[dict[str, Any]] = field(default_factory=list)
    hops: int = 0
    fresh_total: int = 0
    close_for_budget: bool = False
    tool_result_bytes: int = 0


def _resolve_ns_fallback_model(
    backend: Any,
    workspace_id: str,
    model_hint: str,
    tried: dict[tuple[str, str], str] | None,
) -> str | None:
    """Resolve a fallback model when ``model_hint`` is absent or unmatched on ``backend``."""
    if not backend.models:
        logger.warning(
            "Backend %s has empty models list — cannot resolve fallback. Skipping.",
            backend.id,
        )
        return None
    if model_hint and tried:
        logger.warning(
            "workspace=%s: hinted model %s failed on every backend that serves it — "
            "not substituting a different model",
            workspace_id,
            model_hint,
        )
        return None
    literal_model = backend.resolve_model(workspace_id)
    target_model = literal_model if literal_model is not None else backend.models[0]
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
    return str(target_model)


def _select_ns_target_model(
    backend: Any,
    workspace_id: str,
    ws_cfg: dict[str, Any],
    enforce_hint: bool,
    tried: dict[tuple[str, str], str] | None,
) -> str | None:
    """Select ``target_model`` for ``backend`` and skip candidates already recorded in ``tried``."""
    model_hint = ws_cfg.get("model_hint", "")
    resolved_hint = backend.resolve_model(model_hint) if model_hint else None
    if model_hint and resolved_hint is not None:
        target_model: str | None = resolved_hint
    elif model_hint and enforce_hint:
        logger.debug(
            "Backend %s lacks hinted model %s for workspace=%s — skipping",
            backend.id,
            model_hint,
            workspace_id,
        )
        return None
    else:
        target_model = _resolve_ns_fallback_model(backend, workspace_id, model_hint, tried)
    if target_model is None:
        return None
    if tried is not None:
        attempt = (backend.chat_url, target_model)
        if attempt in tried:
            logger.debug(
                "Backend %s: %s on %s already attempted for this request — skipping",
                backend.id,
                target_model,
                backend.chat_url,
            )
            return None
        tried[attempt] = ""
    if enforce_hint:
        logger.info(
            "Non-stream routing: workspace=%s backend=%s model=%s",
            workspace_id,
            backend.id,
            target_model,
        )
    return target_model


async def _prepare_ns_request_body(
    body: dict[str, Any],
    backend: Any,
    target_model: str,
    workspace_id: str,
    persona: str,
) -> tuple[dict[str, Any], list[str], bool, bool]:
    """Build the non-streaming request body, inject engine options, and attach tools."""
    req_body = {**body, "model": target_model, "stream": False}
    req_body.pop("portal_bite_max_hops", None)
    req_body = _with_engine_options(req_body, backend.type, workspace_id)
    thinking_allowed = _thinking_enabled(req_body)

    persona_data: PersonaSpec | dict[str, Any] = _PERSONA_MAP.get(persona, {}) if persona else {}
    ns_tools = resolve_bite_tool_pool(
        req_body, persona, workspace_id, _PERSONA_MAP, WORKSPACES, _resolve_persona_tools
    )
    ns_tools = apply_eval_scope(req_body, ns_tools)
    ns_tools, bite_allowlist = apply_bite_tool_scope(req_body, ns_tools)
    client_tools_only = bool(req_body.pop("portal_client_tools_only", False))
    if client_tools_only:
        req_body["_portal_tool_source"] = "client"
    if client_tools_only or req_body.get("tool_choice") == "none":
        ns_tools = []
    supports_tools = _model_supports_tools(target_model)
    if req_body.pop("portal_no_tools", False) or not supports_tools:
        req_body.pop("tools", None)
        req_body.pop("tool_choice", None)
        ns_tools = []
    if ns_tools and supports_tools:
        await attach_workspace_tools(
            req_body,
            ns_tools,
            bite_allowlist,
            workspace_id,
            persona,
            _resolve_persona_tool_choice(persona_data)
            or WORKSPACES.get(workspace_id, {}).get("tool_choice"),
            select_required_fn=_select_explicit_required_tools,
            log_prefix="Tool-call (non-stream)",
            target_model=target_model,
            allow_client_fallback=False,
        )
    note_tools_exposed(req_body)
    return req_body, ns_tools, client_tools_only, thinking_allowed


async def _post_first_ns_hop(
    backend: Any,
    req_body: dict[str, Any],
    workspace_id: str,
    target_model: str,
    timeout_obj: httpx.Timeout,
    tried: dict[tuple[str, str], str] | None,
    attempt: _NonStreamAttemptResult,
) -> tuple[dict[str, Any] | None, float]:
    """POST the first non-streaming hop and reject an empty completion."""
    logger.info(
        "NON-STREAM POST → %s | model=%s %d msgs, %d tools | timeout=%s",
        backend.chat_url,
        req_body.get("model", "?"),
        len(req_body.get("messages", [])),
        len(req_body.get("tools", [])),
        timeout_obj,
    )
    tool_names = [t.get("function", {}).get("name", "?") for t in req_body.get("tools", [])]
    logger.info("NON-STREAM tools: %s", tool_names)
    trace_capture(backend_request=req_body)
    model_started = time.monotonic()
    data, model_started, attempt.last_request_body = await _first_answer(
        _http_client,
        backend.chat_url,
        timeout_obj,
        req_body,
        workspace_id,
        target_model,
        model_started,
    )
    resp_tc = _collect_tool_calls(data)
    resp_content = ""
    for choice in data.get("choices") or []:
        resp_content = ((choice.get("message") or {}).get("content") or "")[:200]
    logger.info(
        "NON-STREAM ← %s | %d tool_calls, content_len=%d",
        backend.chat_url,
        len(resp_tc),
        len(resp_content),
    )
    log_user_content(
        logger, "NON-STREAM response", backend=backend.chat_url, content=resp_content[:200]
    )
    if _completion_hit_token_limit(data):
        return data, model_started
    if not resp_tc and _empty_completion(data):
        reason = _empty_reply_reason(data, req_body.get("max_tokens"))
        _record_error(workspace_id, "empty_completion")
        if tried is not None:
            tried[(backend.chat_url, target_model)] = f"{target_model}: empty completion ({reason})"
        logger.warning(
            "Non-stream: workspace=%s model=%s returned an empty completion (%s); "
            "treating it as a failed hop",
            workspace_id,
            target_model,
            reason,
        )
        return None, model_started
    return data, model_started


def _init_ns_loop_state(
    req_body: dict[str, Any],
    data: dict[str, Any],
    ns_tools: list[str],
    workspace_id: str,
) -> _NonStreamLoopState:
    """Initialise per-turn guards, budgets, and dispatch state for the non-stream tool loop."""
    tool_calls = _collect_tool_calls(data)
    dispatchable = bool(ns_tools) and _all_offered(tool_calls, ns_tools)
    quote_filter = ComplianceQuotes() if is_compliance_workspace(workspace_id) else None
    if quote_filter is not None:
        quote_filter.add_conversation(list(req_body.get("messages") or []))
    return _NonStreamLoopState(
        messages=list(req_body.get("messages") or []),
        tool_calls=tool_calls,
        dispatchable=dispatchable,
        guard=ToolRepeatGuard(),
        call_limit=_configured_tool_calls(workspace_id),
        tool_byte_budget=tool_result_byte_budget(workspace_context_limit(workspace_id)),
        creation_succeeded=not offers_file_creation(req_body.get("tools")),
        keep_names=prior_office_filenames(req_body.get("messages")),
        require_tool=bool(WORKSPACES.get(workspace_id, {}).get("require_tool_before_answer")),
        pending_documents=pending_document_creates(
            list(req_body.get("messages") or []),
            set(ns_tools),
            req_body.get("tool_choice"),
            _select_explicit_required_tools,
        )
        + cad_pending_delivery(list(req_body.get("messages") or []), set(ns_tools), workspace_id),
        quote_filter=quote_filter,
    )


async def _maybe_retry_ungrounded_ns(
    backend: Any,
    req_body: dict[str, Any],
    data: dict[str, Any],
    loop: _NonStreamLoopState,
    workspace_id: str,
    target_model: str,
    model_started: float,
    timeout_obj: httpx.Timeout,
    ns_tools: list[str],
    attempt: _NonStreamAttemptResult,
) -> tuple[dict[str, Any], float]:
    """Retry once when an answer bypassed required tools or a require-tool workspace."""
    if (
        not (loop.require_tool or req_body.get("tool_choice") == "required")
        or not req_body.get("tools")
        or loop.tool_calls
        or not any((c.get("message") or {}).get("content") for c in data.get("choices") or [])
    ):
        return data, model_started
    draft_text = next(
        (
            (c.get("message") or {}).get("content") or ""
            for c in data.get("choices") or []
            if (c.get("message") or {}).get("content")
        ),
        "",
    )
    ask = no_tool_call_retry(
        loop.guard,
        loop.require_tool,
        list(loop.messages or []),
        draft_text=draft_text,
    )
    if ask is None:
        return data, model_started
    _answer_without_tool_retried.labels(workspace=workspace_id).inc()
    logger.warning(
        "Non-stream: workspace=%s answered without a tool call; asking once for a %s",
        workspace_id,
        "grounded answer" if loop.require_tool else "tool call first",
    )
    loop.messages = [*loop.messages, ask]
    _record_intermediate_model(data, target_model, workspace_id, model_started)
    model_started = time.monotonic()
    attempt.last_request_body = {**req_body, "messages": loop.messages}
    retry_resp = await _post_fitted(
        _http_client, backend.chat_url, attempt.last_request_body, timeout_obj, workspace_id
    )
    _raise_for_backend_status(retry_resp)
    data = _completion_body(retry_resp, workspace_id)
    _recover_or_withhold_markup(
        data, req_body.get("tools"), req_body.get("model", ""), workspace_id
    )
    loop.tool_calls = _collect_tool_calls(data)
    loop.dispatchable = bool(ns_tools) and _all_offered(loop.tool_calls, ns_tools)
    return data, model_started


def _build_ns_synthesis_body(
    req_body: dict[str, Any],
    loop: _NonStreamLoopState,
    last_hop: bool,
    spent_batch: bool,
) -> tuple[dict[str, Any], Any]:
    """Build the follow-up request body after dispatching a non-streaming tool batch."""
    if (
        loop.guard.force_synthesis
        and not spent_batch
        and (not loop.messages or loop.messages[-1] != FINAL_ANSWER_REQUEST)
    ):
        loop.messages = [*loop.messages, FINAL_ANSWER_REQUEST]
    hop_tools, synth_choice, loop.pending_documents = next_hop_tool_offer(
        req_body.get("tools"), req_body.get("tool_choice"), loop.tool_calls, loop.pending_documents
    )
    synth_body = {
        **req_body,
        "messages": loop.messages,
        "tools": None if last_hop else hop_tools,
        "tool_choice": None if last_hop else synth_choice,
    }
    if spent_batch:
        prepare_cited_synthesis(synth_body, loop.guard)
    elif loop.guard.force_synthesis:
        prepare_toolless_finalizer(synth_body, loop.guard)
    return synth_body, synth_choice


async def _post_ns_synthesis_hop(
    backend: Any,
    req_body: dict[str, Any],
    loop: _NonStreamLoopState,
    synth_body: dict[str, Any],
    synth_choice: Any,
    last_hop: bool,
    workspace_id: str,
    target_model: str,
    timeout_obj: httpx.Timeout,
    ns_tools: list[str],
    attempt: _NonStreamAttemptResult,
) -> tuple[dict[str, Any], float]:
    """POST the follow-up synthesis hop, retry empty toolless synthesis, and check owed docs."""
    attempt.last_request_body = synth_body
    model_started = time.monotonic()
    synth_resp = await _post_fitted(
        _http_client, backend.chat_url, synth_body, timeout_obj, workspace_id
    )
    _raise_for_backend_status(synth_resp)
    data = _completion_body(synth_resp, workspace_id)
    _recover_or_withhold_markup(
        data, synth_body.get("tools"), req_body.get("model", ""), workspace_id
    )
    if _completion_hit_token_limit(data):
        _strip_tool_calls(data)
        loop.tool_calls = []
        loop.dispatchable = False
        return data, model_started
    if last_hop:
        data, model_started, retry_body = await _retry_empty_toolless_synthesis(
            _http_client,
            backend.chat_url,
            timeout_obj,
            req_body,
            loop.messages,
            data,
            workspace_id,
            target_model,
            model_started,
        )
        if retry_body is not None:
            attempt.last_request_body = retry_body
    logger.info(
        "Non-stream tool loop: workspace=%s hop %d dispatched %d tool(s)",
        workspace_id,
        loop.hops,
        len(loop.tool_calls),
    )
    loop.tool_calls = _collect_tool_calls(data)
    loop.dispatchable = (
        not last_hop and bool(loop.tool_calls) and _all_offered(loop.tool_calls, ns_tools)
    )
    owed = await _ask_for_owed_document(
        messages=loop.messages,
        pending=loop.pending_documents,
        guard=loop.guard,
        last_hop=last_hop,
        req_body=req_body,
        choice=synth_choice,
        url=backend.chat_url,
        timeout=timeout_obj,
        workspace_id=workspace_id,
        offered=set(ns_tools),
    )
    if owed is not None:
        data, loop.messages, loop.tool_calls, loop.dispatchable, attempt.last_request_body = owed
    return data, model_started


async def _run_ns_tool_hop(
    backend: Any,
    req_body: dict[str, Any],
    data: dict[str, Any],
    loop: _NonStreamLoopState,
    workspace_id: str,
    target_model: str,
    persona: str,
    model_started: float,
    timeout_obj: httpx.Timeout,
    ns_tools: list[str],
    thinking_allowed: bool,
    max_hops: int,
    attempt: _NonStreamAttemptResult,
) -> tuple[dict[str, Any], float, bool]:
    """Dispatch one non-streaming tool hop and run the follow-up model call."""
    _record_intermediate_model(data, target_model, workspace_id, model_started)
    kept, loop.fresh_total, spent_batch = _clip_ns_batch(
        loop.tool_calls, loop.guard, loop.fresh_total, loop.call_limit
    )
    if not kept:
        loop.close_for_budget = True
        return data, model_started, False
    loop.tool_calls = kept
    loop.hops += 1
    dispatched = await _dispatch_owned_for_carry(
        loop.tool_calls, set(ns_tools), workspace_id, persona, loop.guard
    )
    if loop.quote_filter is not None:
        loop.quote_filter.observe_results(dispatched)
    loop.creation_succeeded = loop.creation_succeeded or any(
        successful_file_creation(result) for result in dispatched
    )
    loop.carry_tool_calls.extend(loop.tool_calls)
    loop.carry_results.extend(dispatched)
    assistant_msg = _assistant_turn(
        data,
        loop.tool_calls,
        thinking_allowed,
        loop.creation_succeeded,
        keep_names=loop.keep_names,
    )
    loop.messages = loop.messages + [assistant_msg] + list(dispatched)
    loop.tool_result_bytes = apply_tool_byte_budget(
        loop.tool_result_bytes, dispatched, loop.tool_byte_budget, workspace_id
    )
    if loop.quote_filter is not None:
        loop.quote_filter.add_results(dispatched)
    if tool_results_refused(dispatched) or tool_results_terminal_failure(dispatched):
        loop.guard.force_synthesis = True
    last_hop = loop.hops >= max_hops or loop.guard.force_synthesis or spent_batch
    synth_body, synth_choice = _build_ns_synthesis_body(req_body, loop, last_hop, spent_batch)
    data, model_started = await _post_ns_synthesis_hop(
        backend,
        req_body,
        loop,
        synth_body,
        synth_choice,
        last_hop,
        workspace_id,
        target_model,
        timeout_obj,
        ns_tools,
        attempt,
    )
    return data, model_started, True


async def _finalize_ns_response(
    backend: Any,
    body: dict[str, Any],
    req_body: dict[str, Any],
    data: dict[str, Any],
    loop: _NonStreamLoopState,
    workspace_id: str,
    target_model: str,
    persona: str,
    start_time: float,
    model_started: float,
    timeout_obj: httpx.Timeout,
    ns_tools: list[str],
    client_tools_only: bool,
    thinking_allowed: bool,
) -> JSONResponse:
    """Seal budget/client exits, emit grounding notice, schedule write-back, and wrap JSONResponse."""
    if loop.close_for_budget:
        data, model_started = await _replace_with_cited_answer(
            _http_client,
            backend.chat_url,
            timeout_obj,
            req_body,
            loop.messages,
            loop.guard,
            workspace_id,
        )
        loop.tool_calls = []
    data, model_started, loop.creation_succeeded, ns_carry = await _settle_client_owned_turn(
        data,
        loop.tool_calls,
        set(ns_tools or ()),
        body.get("tools"),
        workspace_id,
        persona,
        loop.guard,
        loop.carry_tool_calls,
        loop.carry_results,
        loop.creation_succeeded,
        client=_http_client,
        url=backend.chat_url,
        timeout=timeout_obj,
        req_body=req_body,
        messages=loop.messages,
        hops=loop.hops,
        thinking_allowed=thinking_allowed,
        target_model=target_model,
        model_started=model_started,
        seal_client_calls=loop.call_limit is not None and not client_tools_only,
    )
    if loop.guard.grounding_retried and not loop.guard.grounded:
        for choice in data.get("choices") or []:
            msg = choice.get("message") or {}
            msg["content"] = (msg.get("content") or "") + UNGROUNDED_NOTICE
    from portal.platform.inference.router.context_inject import schedule_writeback

    schedule_writeback(workspace_id, body.get("messages", []), get_correlation_id())
    return _apply_non_stream_response(
        data,
        backend,
        workspace_id,
        target_model,
        start_time,
        successful_creation=loop.creation_succeeded,
        keep_names=loop.keep_names,
        model_elapsed_s=max(0.0, time.monotonic() - model_started),
        tool_result_carry=ns_carry,
        thinking_allowed=thinking_allowed,
        published_results=loop.carry_results,
        quote_filter=loop.quote_filter,
        tool_calls=loop.carry_tool_calls,
    )


def _record_ns_attempt_failure(
    exc: Exception,
    backend: Any,
    workspace_id: str,
    target_model: str,
    tried: dict[tuple[str, str], str] | None,
    last_request_body: dict[str, Any],
) -> _NonStreamAttemptResult:
    """Record a failed non-streaming attempt, surfacing in-band capacity refusals."""
    if isinstance(exc, httpx.HTTPStatusError):
        status: int | None = exc.response.status_code
        raw_body = exc.response.content
        detail = backend_error_detail(raw_body)
    elif isinstance(exc, BackendInBandError):
        detail = exc.detail
        status = (
            400 if getattr(backend, "type", "") == "omlx" and _is_capacity_error(detail) else None
        )
        raw_body = b""
    else:
        status = None
        raw_body = b""
        detail = str(exc)
    prefill_refusal = _omlx_prefill_refusal_detail(backend, exc)
    if (
        prefill_refusal is None
        and getattr(backend, "type", "") == "omlx"
        and status == 400
        and is_omlx_prefill_refusal(400, detail)
    ):
        prefill_refusal = detail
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
        raise BackendRequestError(400, detail) from None
    return _NonStreamAttemptResult(
        response=None,
        prefill_refusal=prefill_refusal,
        last_request_body=last_request_body,
        refusal_status=status,
        refusal_detail=detail,
    )


async def _run_ns_tool_loop(
    backend: Any,
    req_body: dict[str, Any],
    data: dict[str, Any],
    loop: _NonStreamLoopState,
    workspace_id: str,
    target_model: str,
    persona: str,
    model_started: float,
    timeout_obj: httpx.Timeout,
    ns_tools: list[str],
    thinking_allowed: bool,
    max_hops: int,
    attempt: _NonStreamAttemptResult,
) -> tuple[dict[str, Any], float]:
    """Run non-streaming tool hops until no dispatchable calls remain or budget closes."""
    while loop.tool_calls and loop.dispatchable:
        data, model_started, keep_looping = await _run_ns_tool_hop(
            backend,
            req_body,
            data,
            loop,
            workspace_id,
            target_model,
            persona,
            model_started,
            timeout_obj,
            ns_tools,
            thinking_allowed,
            max_hops,
            attempt,
        )
        if not keep_looping:
            break
    return data, model_started


def _record_ns_context_overflow(
    exc: ContextOverflowError,
    backend: Any,
    workspace_id: str,
    target_model: str,
    tried: dict[tuple[str, str], str] | None,
    last_request_body: dict[str, Any],
) -> _NonStreamAttemptResult:
    """Record a local prompt-overflow refusal without pinning a backend failure."""
    if tried is not None:
        tried[(backend.chat_url, target_model)] = f"{target_model}: {exc}"
    logger.warning(
        "Backend %s refused locally for workspace=%s model=%s: %s",
        backend.id,
        workspace_id,
        target_model,
        str(exc)[:300],
    )
    return _NonStreamAttemptResult(
        response=None, local_refusal=True, last_request_body=last_request_body
    )


async def _run_ns_pipeline(
    backend: Any,
    body: dict[str, Any],
    req_body: dict[str, Any],
    workspace_id: str,
    target_model: str,
    persona: str,
    start_time: float,
    timeout_obj: httpx.Timeout,
    ns_tools: list[str],
    client_tools_only: bool,
    thinking_allowed: bool,
    tried: dict[tuple[str, str], str] | None,
    max_hops: int,
    attempt: _NonStreamAttemptResult,
) -> JSONResponse | None:
    """Run first hop, optional ungrounded retry, tool loop, and finalization."""
    data, model_started = await _post_first_ns_hop(
        backend, req_body, workspace_id, target_model, timeout_obj, tried, attempt
    )
    if data is None:
        return None
    token_limited = _completion_hit_token_limit(data)
    if token_limited:
        _strip_tool_calls(data)
    loop = _init_ns_loop_state(req_body, data, ns_tools, workspace_id)
    if not token_limited:
        data, model_started = await _maybe_retry_ungrounded_ns(
            backend,
            req_body,
            data,
            loop,
            workspace_id,
            target_model,
            model_started,
            timeout_obj,
            ns_tools,
            attempt,
        )
        token_limited = _completion_hit_token_limit(data)
        if token_limited:
            _strip_tool_calls(data)
            loop.tool_calls = []
            loop.dispatchable = False
        else:
            data, model_started = await _run_ns_tool_loop(
                backend,
                req_body,
                data,
                loop,
                workspace_id,
                target_model,
                persona,
                model_started,
                timeout_obj,
                ns_tools,
                thinking_allowed,
                max_hops,
                attempt,
            )
    return await _finalize_ns_response(
        backend,
        body,
        req_body,
        data,
        loop,
        workspace_id,
        target_model,
        persona,
        start_time,
        model_started,
        timeout_obj,
        ns_tools,
        client_tools_only,
        thinking_allowed,
    )


async def _execute_ns_attempt(
    backend: Any,
    body: dict[str, Any],
    req_body: dict[str, Any],
    workspace_id: str,
    target_model: str,
    persona: str,
    start_time: float,
    timeout_obj: httpx.Timeout,
    ns_tools: list[str],
    client_tools_only: bool,
    thinking_allowed: bool,
    tried: dict[tuple[str, str], str] | None,
    max_hops: int,
) -> _NonStreamAttemptResult:
    """POST -> tool loop -> normalise -> return a ``_NonStreamAttemptResult``."""
    attempt = _NonStreamAttemptResult(last_request_body=req_body)
    try:
        attempt.response = await _run_ns_pipeline(
            backend,
            body,
            req_body,
            workspace_id,
            target_model,
            persona,
            start_time,
            timeout_obj,
            ns_tools,
            client_tools_only,
            thinking_allowed,
            tried,
            max_hops,
            attempt,
        )
        return attempt
    except safety_guard.ToolResultGuardError as exc:
        attempt.response = _tool_result_refusal_response(exc, target_model)
        return attempt
    except (httpx.TimeoutException, BackendRequestError):
        raise
    except ContextOverflowError as exc:
        return _record_ns_context_overflow(
            exc, backend, workspace_id, target_model, tried, attempt.last_request_body
        )
    except Exception as exc:
        return _record_ns_attempt_failure(
            exc, backend, workspace_id, target_model, tried, attempt.last_request_body
        )


async def _retry_ns_on_timeout(
    timeout_exc: httpx.TimeoutException,
    req_timeout: float,
    backend: Any,
    workspace_id: str,
    target_model: str,
    failover_hop: bool,
    tried: dict[tuple[str, str], str] | None,
    retry_fn: Callable[[], Awaitable[_NonStreamAttemptResult]],
) -> JSONResponse | None:
    """Probe engine state after a timeout; retry once if the model is still running."""
    logger.warning(
        "Backend %s timed out [%s] for workspace=%s (%.0fs idle window; "
        "engine reports no active request) — probing engine state",
        backend.id,
        type(timeout_exc).__name__,
        workspace_id,
        req_timeout,
    )
    from portal.platform.inference.router.backend_introspect import (
        model_still_running as _msr,
    )

    still_running = await _msr(backend.chat_url, timeout_s=60.0)
    if still_running:
        logger.warning(
            "Backend %s: engine reports model still running — retrying once with %.0fs timeout",
            backend.id,
            req_timeout,
        )
        try:
            attempt = await retry_fn()
        except httpx.TimeoutException:
            attempt = _NonStreamAttemptResult()
        if attempt.response is not None:
            if failover_hop:
                _protect_served_model(backend, target_model)
            return attempt.response
    if tried is not None:
        tried[(backend.chat_url, target_model)] = (
            f"{target_model}: timed out after {req_timeout:.0f}s"
        )
    if still_running:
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


async def _maybe_retry_omlx_capacity(
    attempt: _NonStreamAttemptResult,
    backend: Any,
    workspace_id: str,
    target_model: str,
    tried: dict[tuple[str, str], str] | None,
    retry_fn: Callable[[], Awaitable[_NonStreamAttemptResult]],
) -> _NonStreamAttemptResult:
    """Classify an oMLX refusal, then wait/retry contention or free idle memory and retry."""
    if attempt.response is not None or getattr(backend, "type", "") != "omlx":
        return attempt
    detail = attempt.refusal_detail or (tried or {}).get((backend.chat_url, target_model), "")
    if not detail or not _is_capacity_error(detail):
        return attempt
    freed_once = False
    waited_without_activity = False
    drain_wait_done = False
    while True:
        decision = await classify_refusal(
            backend,
            target_model,
            attempt.refusal_status,
            detail,
            workspace_id=workspace_id,
        )
        log_decision(
            decision.kind,
            decision.evidence,
            workspace_id=workspace_id,
            engine=getattr(backend, "type", ""),
            model=target_model,
            status=attempt.refusal_status,
        )
        if decision.kind == "transient_contention":
            if drain_wait_done:
                return attempt
            waited = await wait_engine_idle(backend, target_model, workspace_id=workspace_id)
            if not waited and waited_without_activity:
                return attempt
            waited_without_activity = not waited
            logger.info(
                "oMLX contention for workspace=%s model=%s (waited=%s); retrying primary",
                workspace_id,
                target_model,
                waited,
            )
            attempt = await retry_fn()
            drain_wait_done = True
            if attempt.response is not None or not _is_capacity_error(attempt.refusal_detail):
                return attempt
            detail = attempt.refusal_detail
            continue
        if decision.kind == "capacity_freeable" and not freed_once:
            freed_once = True
            if freed := await free_idle_residents():
                logger.info(
                    "oMLX capacity rejection for workspace=%s; freed Ollama %s, retrying oMLX",
                    workspace_id,
                    freed,
                )
                attempt = await retry_fn()
                if attempt.response is not None or not _is_capacity_error(attempt.refusal_detail):
                    return attempt
                detail = attempt.refusal_detail
                continue
        return attempt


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
    """Attempt one non-streaming completion against ``backend``; ``None`` on failure."""
    if _http_client is None:
        return None
    ws_cfg = WORKSPACES.get(workspace_id, {})
    failover_hop = bool(tried)
    target_model = _select_ns_target_model(backend, workspace_id, ws_cfg, enforce_hint, tried)
    if target_model is None:
        return None

    req_timeout = _request_timeout_for(backend, ws_cfg)
    timeout_obj = _NonStreamTimeout(req_timeout, connect_s=5.0)
    req_body, ns_tools, client_tools_only, thinking_allowed = await _prepare_ns_request_body(
        body, backend, target_model, workspace_id, persona
    )

    async def _run_once() -> _NonStreamAttemptResult:
        return await _execute_ns_attempt(
            backend,
            body,
            req_body,
            workspace_id,
            target_model,
            persona,
            start_time,
            timeout_obj,
            ns_tools,
            client_tools_only,
            thinking_allowed,
            tried,
            max_hops,
        )

    try:
        from portal.platform.inference.router.backend_introspect import make_room_for_omlx

        await make_room_for_omlx(backend, body)
        attempt = await _maybe_retry_omlx_capacity(
            await _run_once(), backend, workspace_id, target_model, tried, _run_once
        )
        if attempt.response is not None:
            if failover_hop:
                _protect_served_model(backend, target_model)
            return attempt.response
        _raise_prefill_capacity_error(attempt.prefill_refusal, attempt.last_request_body)
        if not attempt.local_refusal:
            _note_failed_model(backend, target_model)
        logger.warning(
            "Backend %s failed for workspace=%s — trying next candidate", backend.id, workspace_id
        )
        return None
    except httpx.TimeoutException as timeout_exc:
        return await _retry_ns_on_timeout(
            timeout_exc,
            req_timeout,
            backend,
            workspace_id,
            target_model,
            failover_hop,
            tried,
            _run_once,
        )
