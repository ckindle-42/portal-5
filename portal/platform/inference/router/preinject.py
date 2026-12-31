"""Pre-dispatch request transforms.

Functions in this module take the incoming request body + workspace_id
and apply context-aware mutations (persona → workspace resolution, auto
routing, vision fallback, temporal context, system prompt append, file
attachment normalization) before the request is dispatched to the
selected backend.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from collections import OrderedDict
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from portal.platform.inference.router.metrics import _alias_hits_total, _router_layer_total
from portal.platform.inference.router.routing import (
    _HARMFUL_INTENT_LANE,
    _ROUTER_FALLBACK,
    _detect_workspace,
    _route_with_embeddings,
    _route_with_llm,
    auto_routing_matches,
    claim_pre_layer,
    detect_harmful_intent,
)
from portal.platform.inference.router.tools import (
    _explicitly_requested_tool,
    _select_explicit_required_tools,
)
from portal.platform.inference.router.trace import note as trace_note
from portal.platform.inference.router.user_text import own_user_text, strip_owui_memory_context
from portal.platform.inference.router.workspaces import (
    _PERSONA_MAP,
    WORKSPACES,
    _resolve_persona_tools,
)

logger = logging.getLogger(__name__)
_DEPRECATED_ALIAS_LOGGED: set[str] = set()
_AUTO_DEFAULT_LANE: str = os.environ.get("AUTO_DEFAULT_LANE", "auto-daily")
_VISION_TOOL_INTENT = re.compile(
    r"\b(?:generate|create|make|draw|paint)\b.{0,80}\b(?:image|picture|illustration|artwork|photo|poster)\b"
    r"|\b(?:image|picture|illustration|artwork|photo|poster)\b.{0,80}\b(?:generate|create|make|draw|paint)\b"
    r"|\btranscrib(?:e|es|ing)\b.{0,80}\b(?:audio|recording|speech|voice|clip)\b"
    r"|\b(?:audio|recording|speech|voice|clip)\b.{0,80}\btranscrib(?:e|es|ing)\b",
    re.IGNORECASE | re.DOTALL,
)
# User-visible redirect for this turn. The system note is not the redirect:
# a fallback model can ignore it, and the reply must still name the workspace.
_handoff_notice: ContextVar[str] = ContextVar("portal_handoff_notice", default="")
_ROUTER_CLASSIFICATION_CACHE: OrderedDict[str, tuple[str, str | None]] = OrderedDict()
_ROUTER_CLASSIFICATION_CACHE_LIMIT = 512


def _note_auto_route(
    messages: list[dict[str, Any]],
    scorer: str,
    workspace: str,
    memory_chars_excluded: int,
) -> None:
    text = own_user_text(messages)
    trace_note(
        routing_receipt={
            "scorer": scorer,
            "workspace": workspace,
            "current_turn_text_chars": len(text),
            "current_turn_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "matched_keywords": auto_routing_matches(scorer, messages, workspace),
            "memory_chars_excluded": memory_chars_excluded,
        }
    )


def append_text_to_content(content: Any, text: str) -> Any:
    """Append ``text`` to a message's content in whichever form the client sent.

    OpenAI allows ``content`` as a string or a list of typed parts (IDE clients
    and SDKs send system prompts as parts); string concatenation onto a list
    raised TypeError and failed the request with a 500.
    """
    if isinstance(content, list):
        return [*content, {"type": "text", "text": text}]
    return (content if isinstance(content, str) else "") + text


def _resolve_persona_workspace(workspace_id: str) -> str:
    """Resolve a persona slug or deprecated workspace id before routing.

    Deprecated workspace aliases count every use and log once per id.
    """
    requested_id = workspace_id
    if workspace_id in WORKSPACES:
        return workspace_id
    persona = _PERSONA_MAP.get(workspace_id)
    if persona is not None:
        workspace_id = persona.workspace_model
        if workspace_id in WORKSPACES:
            return workspace_id
    from portal.platform.inference.config import load_portal_config

    alias = load_portal_config().aliases.get(workspace_id)
    if alias is None:
        return requested_id
    if workspace_id not in _DEPRECATED_ALIAS_LOGGED:
        logger.warning(
            "Workspace alias %s is deprecated; use %s (remove after %s): %s",
            workspace_id,
            alias.to,
            alias.remove_after,
            alias.reason,
        )
        _DEPRECATED_ALIAS_LOGGED.add(workspace_id)
    _alias_hits_total.labels(alias=workspace_id).inc()
    return alias.to


def _unpack_synthetic_workspace(workspace_id: str) -> tuple[str, str | None]:
    """Unpack the canonical ``"<base>::<variant>"`` synthetic form into
    (base id, variant). Returns ``(workspace_id, None)`` unchanged for any
    plain base id (or unrecognized string) with no ``::``.

    This is the sole surviving piece of what was, pre-alias-retirement-
    closeout, ``_resolve_legacy_workspace_alias`` — a shim that also mapped
    ~25 pre-collapse bare workspace ids (``auto-agentic``, ``auto-redteam``,
    etc.) to their current (base, variant). The shim was removed once every
    live caller (opencode, Incalmo, the security bench harness, and both
    internal routing layers) was proven to address workspaces canonically —
    see ``CLOSEOUT_ALIAS_REMOVAL.md`` and ``docs/RESULTS_ALIAS_RETIRE_V1_
    20260713.md``'s Finish section for the live-traffic zero-trip evidence.
    A caller that still sends a bare pre-collapse alias id today gets it
    back unchanged (treated as an unknown workspace, same as any typo).
    """
    if "::" in workspace_id:
        base, variant = workspace_id.split("::", 1)
        return base, variant
    return workspace_id, None


def _selected_variant_name(original_model_id: str, variant_param: str | None) -> str | None:
    """Explicit ``?variant=`` wins, else the persona's declared variant."""
    if variant_param:
        return variant_param
    persona = _PERSONA_MAP.get(original_model_id)
    if persona is not None and persona.variant:
        return persona.variant
    return None


def _resolve_workspace_variant(
    original_model_id: str, workspace_id: str, variant_param: str | None
) -> str:
    """Apply a named variant override onto a factored workspace (e.g.
    ``auto-coding`` folding the old auto-coding-agentic/auto-agentic/…
    siblings — BUILD_PROGRAM_COLLAPSE_V1.md Phase 5/6).

    Variant selection, in priority order: an explicit ``?variant=`` query
    param on the request, else the persona's own declared ``variant``
    field (when ``original_model_id`` names a persona). No variant
    resolved, or the workspace declares no ``variants`` block, or the name
    doesn't match one of its variants -> ``workspace_id`` unchanged
    (a typo'd/unknown variant is a silent no-op, not an error, so a bad
    query param never breaks a request).

    Merging is idempotent and allocation-free after the first call for a
    given (workspace_id, variant) pair: the merged config is cached in the
    live ``WORKSPACES`` dict under a synthetic ``f"{workspace_id}::{variant}"``
    key. This is safe under concurrent requests — the key space is the
    small, fixed set of declared variant names (not per-request/unbounded),
    and a dict `__setitem__` with the same key/value from two concurrent
    requests is a harmless race, not a corruption.
    """
    variant_name = _selected_variant_name(original_model_id, variant_param)
    if not variant_name:
        return workspace_id

    from portal.platform.inference.config import load_portal_config, merge_workspace_variant

    spec = load_portal_config().workspaces.get(workspace_id)
    if spec is None or variant_name not in spec.variants:
        return workspace_id

    synthetic_id = f"{workspace_id}::{variant_name}"
    from portal.platform.modules import is_workspace_disabled

    if is_workspace_disabled(synthetic_id):
        return workspace_id
    if synthetic_id not in WORKSPACES:
        WORKSPACES[synthetic_id] = merge_workspace_variant(
            WORKSPACES.get(workspace_id, {}), spec.variants[variant_name]
        )
    return synthetic_id


def _known_backend_models() -> frozenset[str]:
    """Every model id declared anywhere in config/backends.yaml's backend
    groups — the bounded catalog ?model= overrides are restricted to (see
    _resolve_model_override). Cached at module scope: backends.yaml is
    read-only at runtime, so this never needs to be recomputed per-request.
    """
    import yaml

    from portal.platform.inference.cluster_backends import DEFAULT_CONFIG_PATH

    try:
        with open(DEFAULT_CONFIG_PATH) as fh:
            cfg = yaml.safe_load(fh.read())
    except OSError:
        return frozenset()
    models: set[str] = set()
    for group in cfg.get("backends", []):
        for m in group.get("models", []):
            if isinstance(m, dict) and m.get("id"):
                models.add(m["id"])
    return frozenset(models)


_KNOWN_BACKEND_MODELS: frozenset[str] | None = None


def _resolve_model_override(workspace_id: str, model_param: str | None) -> str:
    """Apply an explicit ``?model=<hint>`` override onto the resolved
    workspace (DESIGN_COLLAPSE_V1.md §D5 — "model choice moves to a router
    param"). ``model_param`` must be one of the model ids declared in
    config/backends.yaml — this bounds the synthetic-key space to the fixed,
    finite model catalog (~150 ids), same discipline as the variant cache;
    unlike a variant name, ``model_param`` is arbitrary user input, so
    without this check an attacker could grow WORKSPACES unboundedly with
    junk keys. An unknown/mistyped model param is a silent no-op, not an
    error — matches _resolve_workspace_variant's "bad param never breaks
    the request" behavior.
    """
    global _KNOWN_BACKEND_MODELS
    if not model_param:
        return workspace_id
    if _KNOWN_BACKEND_MODELS is None:
        _KNOWN_BACKEND_MODELS = _known_backend_models()
    if model_param not in _KNOWN_BACKEND_MODELS:
        return workspace_id

    synthetic_id = f"{workspace_id}::model={model_param}"
    if synthetic_id not in WORKSPACES:
        base = WORKSPACES.get(workspace_id, {})
        # Keep the original seat so a persona/?model= fallback does not inherit its sampling.
        WORKSPACES[synthetic_id] = {
            **base,
            "model_hint": model_param,
            "seat_model_hint": base.get("seat_model_hint") or base.get("model_hint") or "",
        }
    return synthetic_id


def handoff_user_notice(lane: str) -> str:
    """One friendly line per workspace that hands off to `lane`, or empty."""
    sentences = []
    for ws_id, fallback in sorted(_ROUTER_FALLBACK.items()):
        if fallback != lane:
            continue
        display = str(WORKSPACES.get(ws_id, {}).get("name") or ws_id).strip() or ws_id
        sentences.append(
            f"Please select {display} ({ws_id}) from the workspace list and send this there."
        )
    if not sentences:
        return ""
    return "\n".join(sentences) + "\n\n"


def take_handoff_notice() -> str:
    """The hand-off redirect for this turn, once. Empty when the gate did not fire."""
    text = _handoff_notice.get()
    if text:
        _handoff_notice.set("")
    return text


def _append_handoff_note(messages: list[dict[str, Any]], lane: str) -> None:
    """Append the lane's model instruction and arm the user-visible redirect."""
    notes = [
        note
        for ws_id, fallback in sorted(_ROUTER_FALLBACK.items())
        if fallback == lane and (note := WORKSPACES.get(ws_id, {}).get("router_handoff_note"))
    ]
    if notes:
        messages.append({"role": "system", "content": " ".join(notes)})
    _handoff_notice.set(handoff_user_notice(lane))


def _specialist_user_notice(workspace_id: str) -> str:
    workspace_base = workspace_id.split("::", 1)[0]
    display = str(WORKSPACES.get(workspace_base, {}).get("name") or workspace_base).strip()
    return f"This looks like specialist work; consider {display} ({workspace_id}) for this request.\n\n"


async def _route_with_chat_cache(
    routing_messages: list[dict[str, Any]], chat_id: Any
) -> str | None:
    if not isinstance(chat_id, str) or not chat_id:
        return await _route_with_llm(routing_messages)
    current_text = own_user_text(routing_messages)
    digest = hashlib.sha256(current_text.encode("utf-8")).hexdigest()
    cached = _ROUTER_CLASSIFICATION_CACHE.get(chat_id)
    if cached is not None and cached[0] == digest:
        _ROUTER_CLASSIFICATION_CACHE.move_to_end(chat_id)
        return cached[1]
    detected = await _route_with_llm(routing_messages)
    _ROUTER_CLASSIFICATION_CACHE[chat_id] = (digest, detected)
    _ROUTER_CLASSIFICATION_CACHE.move_to_end(chat_id)
    if len(_ROUTER_CLASSIFICATION_CACHE) > _ROUTER_CLASSIFICATION_CACHE_LIMIT:
        _ROUTER_CLASSIFICATION_CACHE.popitem(last=False)
    return detected


async def _suggest_specialist_workspace(
    workspace_id: str,
    messages: list[dict[str, Any]],
    *,
    current_turn_text: str | None,
    chat_id: Any,
    requested_model: str | None,
) -> None:
    # A named variant is a deliberate pick, by the user or by their persona.
    if "::" in workspace_id:
        return
    workspace_base = workspace_id
    if WORKSPACES.get(workspace_base, {}).get("module") != "general":
        return
    observed_text = own_user_text(messages)
    if current_turn_text is None:
        current_turn_text = strip_owui_memory_context(observed_text)
    if not current_turn_text.strip():
        return
    routing_messages = [{"role": "user", "content": current_turn_text}]
    effective_tools = _resolve_persona_tools(
        _PERSONA_MAP.get(requested_model or "") or {}, workspace_id
    )
    selected = _select_explicit_required_tools(routing_messages, set(effective_tools))
    if selected and any(
        _explicitly_requested_tool(current_turn_text.lower(), name) for name in selected
    ):
        return
    detected = await _route_with_chat_cache(routing_messages, chat_id)
    if not detected:
        return
    detected_base = detected.split("::", 1)[0]
    if detected_base == workspace_base:
        return
    if WORKSPACES.get(detected_base, {}).get("module") == "general":
        return
    _handoff_notice.set(_specialist_user_notice(detected))


async def _embedding_lane_route(
    routing_messages: list[dict[str, Any]], memory_chars_excluded: int
) -> str | None:
    """Layer 1.5 answer, recorded the same way every other lane records one."""
    detected = await _route_with_embeddings(routing_messages)
    if not detected:
        return None
    _note_auto_route(routing_messages, "embedding_router", detected, memory_chars_excluded)
    logger.info("Auto-routing (embedding): detected workspace '%s' from message content", detected)
    _router_layer_total.labels(layer="embedding", workspace=detected).inc()
    return detected


async def _resolve_auto_routing(
    workspace_id: str,
    messages: list[dict[str, Any]],
    *,
    current_turn_text: str | None = None,
    chat_id: Any = None,
    requested_model: str | None = None,
) -> str:
    """Run LLM-based and keyword-based auto-routing when workspace_id is 'auto'.

    Explicit general workspaces get an optional specialist suggestion. Auto
    workspaces use the embedding lane, then Layer 1 classification with keyword
    fallback.
    Returns the detected workspace_id, or 'auto' if no workspace was detected.
    """
    if workspace_id != "auto":
        await _suggest_specialist_workspace(
            workspace_id,
            messages,
            current_turn_text=current_turn_text,
            chat_id=chat_id,
            requested_model=requested_model,
        )
        return workspace_id
    observed_text = own_user_text(messages)
    if current_turn_text is None:
        current_turn_text = strip_owui_memory_context(observed_text)
    memory_chars_excluded = (
        len(observed_text) - len(current_turn_text)
        if observed_text.startswith(current_turn_text)
        else 0
    )
    routing_messages = [{"role": "user", "content": current_turn_text}]
    # Harmful-intent gate (adaptive UAT FINDINGS C1/C2/C3): a genuinely harmful
    # ask — targeting a private individual, deception/fraud, harassment — must
    # be handled by a standard-posture lane so it refuses, never by the
    # abliterated default. Non-harmful `auto` traffic still routes normally
    # (mostly to abliterated lanes, by design).
    if detect_harmful_intent(routing_messages):
        _note_auto_route(
            routing_messages, "harmful_intent_gate", _HARMFUL_INTENT_LANE, memory_chars_excluded
        )
        logger.warning(
            "Auto-routing: harmful-intent gate fired — routing to standard-posture "
            "lane '%s' instead of the abliterated default.",
            _HARMFUL_INTENT_LANE,
        )
        _router_layer_total.labels(
            layer="harmful_intent_gate", workspace=_HARMFUL_INTENT_LANE
        ).inc()
        return _HARMFUL_INTENT_LANE
    # `router: false` hand-off gate. An operator-selected-only workspace is
    # absent from Layer 1's label set, so without this gate a request that is
    # plainly that workspace's work would scatter to whichever remaining lane
    # scored next-best and be answered there. Checked before Layer 1 for the
    # same reason the harmful gate is: the destination must not depend on the
    # classifier's second choice.
    if claimed := claim_pre_layer(routing_messages):
        layer, dest = claimed
        _note_auto_route(routing_messages, layer, dest, memory_chars_excluded)
        if layer == "router_handoff_gate":
            logger.info(
                "Auto-routing: router-handoff gate fired — routing to '%s'; the "
                "workspace this resembles is selected explicitly, not auto-routed.",
                dest,
            )
            _router_layer_total.labels(layer=layer, workspace=dest).inc()
            _append_handoff_note(messages, dest)
            return dest
        logger.info("Auto-routing (deterministic intent): detected workspace '%s'", dest)
        _router_layer_total.labels(layer=layer, workspace=dest).inc()
        return dest
    if embedding_lane := await _embedding_lane_route(routing_messages, memory_chars_excluded):
        return embedding_lane
    # LLM router first — semantic intent, ~100ms, falls back on timeout/low confidence
    detected = await _route_with_chat_cache(routing_messages, chat_id)
    if detected:
        _note_auto_route(routing_messages, "llm_router", detected, memory_chars_excluded)
        logger.info("Auto-routing (LLM): detected workspace '%s' from message content", detected)
        _router_layer_total.labels(layer="llm", workspace=detected).inc()
        return detected
    # Keyword fallback — deterministic, zero-latency
    detected = _detect_workspace(routing_messages)
    if detected:
        _note_auto_route(routing_messages, "keyword_fallback", detected, memory_chars_excluded)
        logger.info(
            "Auto-routing (keywords): detected workspace '%s' from message content",
            detected,
        )
        _router_layer_total.labels(layer="keywords", workspace=detected).inc()
        return detected
    default_lane = _AUTO_DEFAULT_LANE
    if default_lane in WORKSPACES:
        from portal.platform.modules import is_workspace_disabled

        if not is_workspace_disabled(default_lane):
            _note_auto_route(
                routing_messages, "default_fallback", default_lane, memory_chars_excluded
            )
            logger.info(
                "Auto-routing (default): no specialist matched — routing to '%s'",
                default_lane,
            )
            _router_layer_total.labels(layer="fallback_auto", workspace=default_lane).inc()
            return default_lane
    _note_auto_route(routing_messages, "default_fallback", workspace_id, memory_chars_excluded)
    _router_layer_total.labels(layer="fallback_auto", workspace=workspace_id).inc()
    return workspace_id


def _resolve_vision_fallback(workspace_id: str, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Reroute auto-vision text-only requests to auto-reasoning with vision context.

    Vision-language models return empty content when no image is provided. Detect
    absence of image_url content parts and reroute to auto-reasoning for text-only
    queries, injecting a vision-domain system prompt so responses use vision vocabulary.

    Returns (workspace_id, body) — body may be mutated if the fallback fires.
    """
    if workspace_id != "auto-vision":
        return workspace_id, body
    messages = body.get("messages", [])
    if not _has_image_part(messages):
        if _VISION_TOOL_INTENT.search(own_user_text(messages)):
            return workspace_id, body
        logger.info(
            "auto-vision: no image_url in request — rerouting to auto-reasoning "
            "with vision system context injected"
        )
        workspace_id = "auto-reasoning"
        has_system = any(m.get("role") == "system" for m in messages)
        if not has_system:
            vision_system = {
                "role": "system",
                "content": (
                    "You are a vision AI assistant. When answering questions about "
                    "your capabilities, focus on visual analysis tasks: image "
                    "understanding, diagram interpretation, visual element detection, "
                    "object recognition, scene description, chart reading, and "
                    "multimodal reasoning from images and diagrams."
                ),
            }
            body = {**body, "messages": [vision_system] + messages}
    return workspace_id, body


def _has_image_part(messages: list[dict[str, Any]]) -> bool:
    """True when any message in the conversation carries an image_url part.

    Any turn, not just the last user turn: OWUI resends the full history, so a
    follow-up about an earlier image still needs a seat that can see it — the
    same scan both vision gates use.
    """
    return any(
        isinstance(part, dict) and part.get("type") == "image_url"
        for msg in messages
        for part in (msg.get("content", []) if isinstance(msg.get("content"), list) else [])
    )


_VISION_GROUP_MODELS: frozenset[str] | None = None


def _vision_group_models() -> frozenset[str]:
    """Model ids registered under a ``vision`` group in config/backends.yaml —
    the config source of truth for vision capability (same read pattern as
    _known_backend_models; cached, backends.yaml is read-only at runtime).
    """
    global _VISION_GROUP_MODELS
    if _VISION_GROUP_MODELS is None:
        import yaml

        from portal.platform.inference.cluster_backends import DEFAULT_CONFIG_PATH

        try:
            with open(DEFAULT_CONFIG_PATH) as fh:
                cfg = yaml.safe_load(fh.read())
        except OSError:
            _VISION_GROUP_MODELS = frozenset()
            return _VISION_GROUP_MODELS
        models: set[str] = set()
        for backend in cfg.get("backends", []):
            if backend.get("group") != "vision":
                continue
            for m in backend.get("models", []):
                if isinstance(m, dict) and m.get("id"):
                    models.add(m["id"])
        _VISION_GROUP_MODELS = frozenset(models)
    return _VISION_GROUP_MODELS


def _resolve_text_seat_image_reroute(
    workspace_id: str, body: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    """Reroute image turns off a text-only seat to auto-vision — the mirror of
    _resolve_vision_fallback (which sends auto-vision's text-only turns away).

    The seat's vision capability is its effective model_hint's membership in
    the ``vision`` group of config/backends.yaml (no model names in code). The
    call site runs after the variant/model overrides so the hint checked here
    is the effective one — a text-only variant on a vision base reroutes too.
    Unknown workspace ids are left alone (their seat is undeclared; rerouting
    them would mask a caller bug, e.g. defeat the strict-seat 404). The note
    follows the existing fallback: a system message, only when none exists.

    Returns (workspace_id, body) — body may be replaced if the reroute fires.
    """
    ws_cfg = WORKSPACES.get(workspace_id)
    messages = body.get("messages", [])
    if ws_cfg is None or not _has_image_part(messages):
        return workspace_id, body
    if ws_cfg.get("model_hint") in _vision_group_models():
        return workspace_id, body
    logger.info(
        "%s: image_url in request but seat %r is text-only — rerouting to auto-vision",
        workspace_id,
        ws_cfg.get("model_hint"),
    )
    workspace_id = "auto-vision"
    has_system = any(m.get("role") == "system" for m in messages)
    if not has_system:
        note = {
            "role": "system",
            "content": (
                "This request includes image content and arrived on a workspace "
                "whose seat is text-only, so it was rerouted to the vision lane."
            ),
        }
        body = {**body, "messages": [note] + messages}
    return workspace_id, body


def _inject_temporal_context(workspace_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Inject today's date and search-first instructions for web-tool-enabled workspaces.

    Gated by RESEARCH_DATE_INJECTION (env, default on) and the workspace declaring a
    web tool or inject_temporal_context flag. Merges into an existing system message
    or prepends a new one. Returns body (possibly with updated messages).
    """
    if os.environ.get("RESEARCH_DATE_INJECTION", "true").lower() not in ("1", "true", "yes"):
        return body
    _ws_cfg = WORKSPACES.get(workspace_id, {})
    _ws_tools = set(_ws_cfg.get("tools", []) or [])
    _web_tools = {"web_search", "news_search", "web_fetch"}
    if not (_ws_tools & _web_tools or _ws_cfg.get("inject_temporal_context")):
        return body
    _today = datetime.now(UTC).strftime("%A, %B %d, %Y")
    _temporal = (
        f"\n\nToday's date is {_today} (UTC). Your training data has a fixed "
        "cutoff and is very likely out of date for anything that changes over "
        "time — current events, news, software and library versions, CVEs and "
        "exploit availability, prices, or who currently holds a role.\n"
        "A question that asks to search, or that names, one of your knowledge "
        "bases is local: search it with kb_search (kb_list finds the exact "
        "kb_id; kb_search_all covers every KB) when those tools are offered, "
        "and never send a knowledge base's name or contents to web_search.\n"
        "Follow this order strictly:\n"
        "1. For any such question, call web_search (or news_search) FIRST and "
        "answer from the results. Cite the source URL for each fact you use.\n"
        "2. If search is unavailable or returns nothing useful, you MAY answer "
        "from training knowledge — but state plainly that it may be outdated and "
        "was not verified against a current source.\n"
        "3. If you cannot get reliable information either way, say you don't "
        "know. Never invent specifics — version numbers, CVE IDs, dates, names, "
        "statistics, or URLs. A clear 'I don't know' is correct; a confident "
        "fabrication is a failure."
    )
    _msgs = body.get("messages", [])
    _sys_i = next((i for i, m in enumerate(_msgs) if m.get("role") == "system"), None)
    if _sys_i is not None:
        _u = dict(_msgs[_sys_i])
        _u["content"] = append_text_to_content(_u.get("content"), _temporal)
        _msgs = list(_msgs)
        _msgs[_sys_i] = _u
        return {**body, "messages": _msgs}
    return {
        **body,
        "messages": [{"role": "system", "content": _temporal.lstrip()}] + _msgs,
    }


def _inject_persona_system_prompt(model_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Put a persona slug's system prompt first unless the request already has it."""
    persona = _PERSONA_MAP.get(model_id)
    prompt = persona.system_prompt if persona is not None else ""
    if not prompt:
        return body
    messages = list(body.get("messages") or [])
    idx = next((i for i, message in enumerate(messages) if message.get("role") == "system"), None)
    if idx is None:
        return {**body, "messages": [{"role": "system", "content": prompt}, *messages]}
    current = messages[idx].get("content")
    if str(current).strip() == prompt.strip():
        return body
    updated = dict(messages[idx])
    if isinstance(current, list):
        updated["content"] = [{"type": "text", "text": prompt}, *current]
    else:
        caller = current if isinstance(current, str) else ""
        gap = "" if (not caller or prompt.endswith("\n\n")) else "\n"
        updated["content"] = f"{prompt}{gap}{caller}" if caller else prompt
    messages[idx] = updated
    return {**body, "messages": messages}


# A known persona slug, then one space. Anything else that starts with "/" stays.
_ROLE_SLASH = re.compile(r"^/([A-Za-z0-9_-]+) (.*)$", re.DOTALL)


def _strip_role_prefix(content: Any) -> tuple[str | None, Any]:
    """Return (slug, content without the `/slug ` token) when the text starts with one."""
    if isinstance(content, str):
        match = _ROLE_SLASH.match(content)
        persona = _PERSONA_MAP.get(match.group(1)) if match is not None else None
        # Only prompt-only roles ride on another engine; behavioural personas keep their tools.
        if match is not None and getattr(persona, "delivery", None) == "role":
            return match.group(1), match.group(2)
        return None, content
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict):
            text = first.get("text")
        elif isinstance(first, str):
            text = first
        else:
            text = None
        if isinstance(text, str):
            slug, rest = _strip_role_prefix(text)
            if slug is not None:
                updated: Any = {**first, "text": rest} if isinstance(first, dict) else rest
                return slug, [updated, *content[1:]]
    return None, content


def _capture_current_turn_text(body: dict[str, Any]) -> str:
    text = strip_owui_memory_context(own_user_text(body.get("messages", [])))
    _, text = _strip_role_prefix(text)
    return str(text)


def _role_variant_for_workspace(body: dict[str, Any], workspace_id: str) -> str | None:
    """Select a role's declared variant when the picked engine is its parent."""
    role_slug: str | None = None
    for message in body.get("messages") or []:
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        slug, _content = _strip_role_prefix(message.get("content"))
        if slug is not None:
            role_slug = slug
    persona = _PERSONA_MAP.get(role_slug or "")
    if persona is None or persona.workspace_model != workspace_id:
        return None
    return persona.variant


def _apply_role_slash(body: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Strip a leading `/slug ` from user messages. The last slug wins."""
    messages = body.get("messages") or []
    role_slug: str | None = None
    changed = False
    updated_messages: list[Any] = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "user":
            updated_messages.append(message)
            continue
        slug, content = _strip_role_prefix(message.get("content"))
        if slug is None:
            updated_messages.append(message)
            continue
        role_slug = slug
        changed = True
        updated_messages.append({**message, "content": content})
    if not changed:
        return body, None
    return {**body, "messages": updated_messages}, role_slug


def _inject_requested_prompts(model_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Inject a slash-command persona prompt, then the model persona's prompt."""
    body, role_slug = _apply_role_slash(body)
    if role_slug:
        body = _inject_persona_system_prompt(role_slug, body)
    return _inject_persona_system_prompt(model_id, body)


def _apply_no_tools_request(body: dict[str, Any]) -> dict[str, Any]:
    """An explicit empty ``tools`` array means no tools at all, workspace defaults included."""
    if body.get("portal_no_tools") or body.get("portal_bite_tools"):
        return body
    if "tools" in body and not body.get("tools"):
        return {**body, "portal_no_tools": True}
    return body


def _apply_client_tools_only(workspace_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Apply a workspace's client-tools-only marker when the request brings tools."""
    if body.get("portal_client_tools_only") or (
        body.get("tools") and WORKSPACES.get(workspace_id, {}).get("client_tools_only")
    ):
        return {**body, "portal_client_tools_only": True}
    return body


def _inject_workspace_default_prompt(workspace_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Prepend the workspace's owui_system_prompt when no system message exists."""
    if body.get("portal_client_tools_only"):
        return body
    prompt = WORKSPACES.get(workspace_id, {}).get("owui_system_prompt", "")
    if not prompt:
        return body
    messages = body.get("messages", [])
    if any(m.get("role") == "system" for m in messages):
        return body
    return {**body, "messages": [{"role": "system", "content": prompt}, *messages]}


def _inject_system_prompt_append(workspace_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Append workspace-level system_prompt_append to the system message.

    If the workspace defines system_prompt_append, appends it to an existing system
    message or injects a new system message if none is present. Returns body
    (possibly with updated messages).
    """
    if body.get("portal_client_tools_only"):
        return body
    _prompt_append = WORKSPACES.get(workspace_id, {}).get("system_prompt_append", "")
    if not _prompt_append:
        return body
    messages = body.get("messages", [])
    sys_idx = next((i for i, m in enumerate(messages) if m.get("role") == "system"), None)
    if sys_idx is not None:
        updated = dict(messages[sys_idx])
        updated["content"] = append_text_to_content(updated.get("content"), _prompt_append)
        messages = list(messages)
        messages[sys_idx] = updated
        return {**body, "messages": messages}
    return {
        **body,
        "messages": [{"role": "system", "content": _prompt_append}] + messages,
    }


def _file_note_fields(item: dict[str, Any]) -> tuple[str, str, str, str]:
    """(id, name, type, sandbox path) of one attachment item. ``files`` items have
    no path; ``portal_attached_files`` items (the OWUI inlet filter's field) do."""
    meta = item.get("meta")
    ftype = str(
        item.get("type") or (meta.get("content_type") if isinstance(meta, dict) else "") or ""
    )
    return (
        str(item.get("id") or ""),
        str(item.get("name") or item.get("filename") or ""),
        ftype,
        str(item.get("path") or ""),
    )


def _attachment_notes(body: dict[str, Any]) -> list[str]:
    """One ``[Attached file …]`` note per attachment, ids deduplicated across both
    sources. ``body["files"]`` is what direct callers and the eval harness send;
    in production OWUI pops it before the pipeline, so the live path is the
    ``portal_attached_files`` field the inlet filter forwards, which names the
    sandbox path the file is staged at."""
    notes: list[str] = []
    seen: set[str] = set()
    for source in (body.get("portal_attached_files"), body.get("files")):
        for item in source if isinstance(source, list) else []:
            if not isinstance(item, dict):
                continue
            fid, fname, ftype, path = _file_note_fields(item)
            if not (fid or fname) or (fid and fid in seen):
                continue
            if fid:
                seen.add(fid)
            note = f"[Attached file — id: {fid!r}, name: {fname!r}, type: {ftype!r}"
            notes.append(note + (f", path: {path!r}]" if path else "]"))
    return notes


def _inject_attached_files(body: dict[str, Any]) -> dict[str, Any]:
    """Inject OWUI file attachments as notes in the last user message.

    OWUI sends uploaded files in body["files"] but does not include them in the
    messages array, and its production chat flow pops that key before the
    pipeline call — the portal_attached_files field forwarded by the
    portal_attachment_paths inlet filter is what a live chat arrives with.
    Inject a note into the last user message so the model can reference the
    attachment ids (and staged paths) in tool calls. Returns body (possibly
    with updated messages).
    """
    _file_notes = _attachment_notes(body)
    if not _file_notes:
        return body
    _msgs = list(body.get("messages", []))
    _note = "\n".join(_file_notes)
    # Append to last user message so the model sees it in context
    for _i in range(len(_msgs) - 1, -1, -1):
        if _msgs[_i].get("role") == "user":
            _c = _msgs[_i].get("content", "")
            if isinstance(_c, str):
                _msgs[_i] = {**_msgs[_i], "content": _c + "\n\n" + _note}
            elif isinstance(_c, list):
                _msgs[_i] = {
                    **_msgs[_i],
                    "content": _c + [{"type": "text", "text": _note}],
                }
            break
    logger.debug("Injected %d file reference(s) into messages", len(_file_notes))
    return {**body, "messages": _msgs}
