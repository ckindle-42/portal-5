"""Fit a prompt to the seat's context window before an engine silently drops its head.

Ollama cuts an over-long prompt from the head to fit the tag's ``num_ctx`` and answers
from the tail: measured live 2026-11-16 on ``granite4.1:8b-ctx8k``, a 112 KB tool
result became a 237-token prompt with the system prompt, the persona and the user's
question gone — no error, no log line. The pipeline carries no tokenizer, so the prompt
is estimated from its own bytes with a per-engine ratio that errs high; the window is
resolved from config (the workspace's declared ``context_limit``, the served tag's
baked ``-ctxNk``, or the model card's documented ceiling for oMLX). When the estimate
does not fit, the oldest tool results are cut first (head plus a marker), then the
oldest assistant and user turns; the system prompt, the tool schemas and the latest
user turn are never touched. A prompt that still cannot fit is refused in band instead
of being sent for the engine to truncate.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from portal.platform.inference.model_addressing import (
    workspace_context_limit,
    workspace_model_hint,
)
from portal.platform.inference.model_cards import card_entry
from portal.platform.inference.router.metrics import _context_fit_total
from portal.platform.inference.router.truncation import note_fit, window_of
from portal.platform.mcp_host.logging_config import log_user_content

logger = logging.getLogger(__name__)

#: Characters per token, per engine, erring high. Ollama cuts silently, so its estimate
#: must never under-count; oMLX/llama.cpp refuses loudly, so 3.5 avoids a needless shrink.
_CHARS_PER_TOKEN = {"ollama": 3.0, "omlx": 3.5}
_DEFAULT_CHARS_PER_TOKEN = 3.0
#: Chat-template scaffolding charged per message.
_PER_MESSAGE_TOKENS = 4
#: Room held back from the window for the answer: at most a quarter of it.
_RESERVE_DIVISOR = 4
#: Smallest head kept when a piece is cut, so the marker is never the whole message.
_MIN_HEAD_CHARS = 400
#: Characters cut beyond the measured overshoot: the marker and template scaffolding.
_CUT_SLACK_CHARS = 512
#: Marker appended to a cut message; a later, tighter fit cuts the head again.
_MARKER = "\n\n[…truncated {removed:,} characters to fit the model's context window…]\n\n"


#: Prefix of the local refusal message; fallback wrappers match it so a refusal
#: that never reached a backend cannot pin that backend (P-2 exemption).
REFUSAL_PREFIX = "⚠️ **The conversation exceeds this workspace's context**"


class ContextOverflowError(Exception):
    """A prompt that cannot be shrunk into the seat's window, so it is never sent."""

    def __init__(
        self,
        workspace: str,
        model: str,
        estimated: int,
        limit: int,
        *,
        tools_narrowed: bool = False,
        oversized: tuple[tuple[str, int], ...] = (),
        budget: int = 0,
    ) -> None:
        self.workspace = workspace
        self.model = model
        self.estimated = estimated
        self.limit = limit
        self.oversized = oversized
        narrowed = (
            " even after narrowing the tool schemas to a working set" if tools_narrowed else ""
        )
        too_big = ""
        if oversized:
            sizes = ", ".join(f"{label} about {tokens:,}" for label, tokens in oversized)
            too_big = f" Too large: {sizes} tokens (prompt budget {budget:,})."
        super().__init__(
            f"{REFUSAL_PREFIX}{narrowed} "
            f"(about {estimated:,} tokens for a {limit:,}-token window), so it was not "
            f"sent.{too_big} Start a new chat, or send less material in one turn."
        )


@dataclass(frozen=True)
class FitReport:
    """What the guard found and did, for the caller's trace and log line."""

    workspace: str
    model: str
    engine: str
    limit: int | None
    budget: int
    estimated: int
    estimated_after: int
    shrunk: tuple[str, ...] = ()

    @property
    def fitted(self) -> bool:
        """True when at least one piece of the prompt was cut."""
        return bool(self.shrunk)


#: The seat this turn was refused for memory, with the window it could have served.
_memory_refusal: ContextVar[tuple[str, int] | None] = ContextVar(
    "portal_memory_refusal", default=None
)


def memory_refusal() -> tuple[str, int] | None:
    """``(refused_model, its window)`` when a memory refusal narrowed this turn."""
    return _memory_refusal.get()


def note_capacity_refusal(
    backend: Any, workspace_id: str, body: dict[str, Any] | None = None
) -> None:
    """Record the seat and window a memory refusal cost this turn, for the reduced-context notice."""
    from portal.platform.inference.router import trace
    from portal.platform.inference.router.no_answer import workspace_model

    hint = workspace_model(workspace_id, body)
    try:
        model = str(backend.resolve_model(hint) or hint)
    except Exception:  # noqa: BLE001 — an unresolvable hint still names the window below
        model = hint
    window = context_window(workspace_id, model, str(getattr(backend, "type", "") or ""))
    if not model or not window:
        return
    current = _memory_refusal.get()
    if current is None or window > current[1]:
        _memory_refusal.set((model, int(window)))
    with contextlib.suppress(Exception):
        trace.note(
            context_memory_refused={
                "workspace": workspace_id,
                "model": model,
                "window": int(window),
            }
        )


def context_window(workspace_id: str, model: str, engine: str) -> int | None:
    """The tokens this engine can hold for this request, or ``None`` when undeclared."""
    declared = workspace_context_limit(workspace_id) or None
    baked = window_of(model)
    if engine == "omlx":
        return declared or _card_context(model, workspace_id) or baked
    windows = [window for window in (declared, baked) if window]
    return min(windows) if windows else None


def estimate_tokens(body: dict[str, Any], engine: str) -> int:
    """Prompt tokens from the request's own bytes, erring high on purpose."""
    messages = body.get("messages") or []
    chars = 0
    for message in messages:
        if not isinstance(message, dict):
            continue
        chars += _content_chars(message.get("content"))
        chars += len(str(message.get("role") or "")) + len(str(message.get("name") or ""))
        if message.get("tool_calls"):
            chars += len(json.dumps(message["tool_calls"], default=str))
    if body.get("tools"):
        chars += len(json.dumps(body["tools"], default=str))
    ratio = _CHARS_PER_TOKEN.get(engine, _DEFAULT_CHARS_PER_TOKEN)
    return int(chars / ratio) + len(messages) * _PER_MESSAGE_TOKENS


def check_prompt_fit(
    body: dict[str, Any],
    *,
    workspace_id: str,
    model: str,
    engine: str,
) -> dict[str, Any]:
    """Return token accounting and fit decision matching ``fit_prompt`` without mutating ``body``."""
    limit = context_window(workspace_id, model, engine)
    estimated = estimate_tokens(body, engine)
    if limit is None:
        return {
            "engine": engine,
            "limit": None,
            "budget": None,
            "estimated_tokens": estimated,
            "fits": True,
        }
    budget = _prompt_budget(body, limit)
    return {
        "engine": engine,
        "limit": limit,
        "budget": budget,
        "estimated_tokens": estimated,
        "fits": estimated <= budget,
    }


def _size_split(body: dict[str, Any], engine: str) -> tuple[tuple[str, int], ...]:
    """Estimated tokens per part of the request, largest first — what made it too big."""
    messages = [message for message in (body.get("messages") or []) if isinstance(message, dict)]
    system = next((message for message in messages if message.get("role") == "system"), None)
    tools = estimate_tokens({"tools": body.get("tools") or []}, engine)
    prompt = estimate_tokens({"messages": [system] if system else []}, engine)
    rest = max(0, estimate_tokens(body, engine) - tools - prompt)
    parts = (("tool schemas", tools), ("system prompt", prompt), ("conversation turns", rest))
    return tuple(sorted(parts, key=lambda part: -part[1]))


def fit_prompt(
    body: dict[str, Any],
    *,
    workspace_id: str,
    model: str,
    engine: str,
    tools_narrowed: bool = False,
) -> FitReport:
    """Cut ``body``'s oldest content until it fits; raise when it cannot.

    Mutates ``messages`` in ``body`` only (a rebuilt list — the caller's message dicts
    are never touched). No-op when the window is undeclared or the prompt already fits.
    """
    limit = context_window(workspace_id, model, engine)
    estimated = estimate_tokens(body, engine)
    if limit is None:
        report = FitReport(workspace_id, model, engine, None, 0, estimated, estimated)
        _log_body(body, report)
        return report
    budget = _prompt_budget(body, limit)
    if estimated <= budget:
        report = FitReport(workspace_id, model, engine, limit, budget, estimated, estimated)
        _log_body(body, report)
        return report

    before = estimated
    ratio = _CHARS_PER_TOKEN.get(engine, _DEFAULT_CHARS_PER_TOKEN)
    rebuilt = [
        dict(message) if isinstance(message, dict) else message
        for message in (body.get("messages") or [])
    ]
    shrunk: list[str] = []
    cuts: list[tuple[str, int, int, int]] = []
    for index in _candidates(rebuilt):
        if estimated <= budget:
            break
        message = rebuilt[index]
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if not isinstance(content, str):
            continue
        cut = _shrunk_content(content, int((estimated - budget) * ratio) + _CUT_SLACK_CHARS)
        if cut is None:
            continue
        shrunk.append(f"{message.get('role')}[{index}] {len(content):,}→{len(cut):,} chars")
        cuts.append((str(message.get("role")), index, len(content), len(cut)))
        message["content"] = cut
        body["messages"] = rebuilt
        estimated = estimate_tokens(body, engine)

    if estimated > budget:
        oversized = _size_split(body, engine)
        _context_fit_total.labels(workspace=workspace_id, engine=engine, outcome="overflow").inc()
        logger.warning(
            "Context overflow: workspace=%s model=%s engine=%s estimated=%d tokens "
            "limit=%d prompt_budget=%d split=[%s] — refusing the call instead of "
            "a silent truncation",
            workspace_id,
            model,
            engine,
            estimated,
            limit,
            budget,
            ", ".join(f"{label}={tokens}" for label, tokens in oversized),
        )
        raise ContextOverflowError(
            workspace_id,
            model,
            estimated,
            limit,
            tools_narrowed=tools_narrowed,
            oversized=oversized,
            budget=budget,
        )

    if shrunk:
        _context_fit_total.labels(workspace=workspace_id, engine=engine, outcome="shrunk").inc()
        logger.warning(
            "Context fit: workspace=%s model=%s engine=%s estimated=%d→%d tokens "
            "limit=%d prompt_budget=%d shrunk=%s %s",
            workspace_id,
            model,
            engine,
            before,
            estimated,
            limit,
            budget,
            "; ".join(shrunk),
            _system_fingerprint(body, include_preview=False),
        )
        log_user_content(
            logger,
            "Context fit system",
            workspace=workspace_id,
            fingerprint=_system_fingerprint(body, include_preview=True),
        )
        note_fit(model=model, limit=limit, estimate=estimated, cuts=tuple(cuts))
    report = FitReport(workspace_id, model, engine, limit, budget, before, estimated, tuple(shrunk))
    _log_body(body, report)
    return report


def _tool_schemas_push_past_fit(body: dict[str, Any], engine: str, limit: int | None) -> bool:
    return bool(
        limit is not None
        and body.get("tools")
        and estimate_tokens(body, engine) > _prompt_budget(body, limit)
    )


def _conversation_tool_names(messages: Any) -> set[str]:
    names: set[str] = set()
    for message in messages if isinstance(messages, list) else []:
        if not isinstance(message, dict):
            continue
        if message.get("role") == "tool" and isinstance(message.get("name"), str):
            names.add(message["name"])
        for call in message.get("tool_calls") or []:
            function = call.get("function") if isinstance(call, dict) else None
            name = function.get("name") if isinstance(function, dict) else None
            if isinstance(name, str) and name:
                names.add(name)
    return names


def _tool_source(source: str | None, workspace: dict[str, Any], names: set[str]) -> str:
    if source:
        return source
    if workspace.get("client_tools_only"):
        return "client"
    try:
        from portal.platform.inference.tool_registry import tool_registry

        portal_names = set(tool_registry.list_tool_names())
    except Exception:
        portal_names = set(workspace.get("tools") or [])
    has_portal = bool(names & portal_names)
    has_client = bool(names - portal_names)
    if has_portal and has_client:
        return "portal+client"
    return "portal" if has_portal else "client"


def _named_tool_schemas(tools: list[Any]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    schemas: dict[str, dict[str, Any]] = {}
    descriptions: dict[str, str] = {}
    for schema in tools:
        if not isinstance(schema, dict):
            continue
        function = schema.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if not isinstance(name, str) or not name:
            continue
        schemas[name] = schema
        description = function.get("description")
        if isinstance(description, str):
            descriptions[name] = description
    return schemas, descriptions


def _schema_bytes(schema: Any) -> int:
    """UTF-8 size of one tool schema — the unit the deterministic order packs by."""
    return len(json.dumps(schema, default=str))


def _fallback_tool_order(
    schemas: dict[str, dict[str, Any]],
    *,
    pinned: set[str],
    ranked: tuple[str, ...],
    turn_text: str,
) -> list[str]:
    """Overflow order: pinned, the ranker's order, turn mentions, then the smallest schemas."""
    turn = turn_text.casefold()
    ranked_names = [name for name in ranked if name in schemas and name not in pinned]
    ranked_set = set(ranked_names)
    mentioned = [
        name
        for name in schemas
        if name not in pinned and name not in ranked_set and name.casefold() in turn
    ]
    mentioned_set = set(mentioned)
    smallest = sorted(
        (
            name
            for name in schemas
            if name not in pinned and name not in ranked_set and name not in mentioned_set
        ),
        key=lambda name: (_schema_bytes(schemas[name]), name),
    )
    return [*sorted(pinned), *ranked_names, *mentioned, *smallest]


def _fallback_working_set(
    body: dict[str, Any],
    schemas: dict[str, dict[str, Any]],
    *,
    pinned: set[str],
    ranked: tuple[str, ...],
    workspace_id: str,
    model: str,
    engine: str,
) -> set[str]:
    """Deterministic overflow working set: add tools in order while the fit holds."""
    from portal.platform.inference.router.user_text import own_user_text

    limit = context_window(workspace_id, model, engine)
    if limit is None:
        return set(schemas)
    budget = _prompt_budget(body, limit)
    order = _fallback_tool_order(
        schemas,
        pinned=pinned,
        ranked=ranked,
        turn_text=own_user_text(body.get("messages") or []),
    )
    kept = sorted(pinned)  # dropping one would orphan a call the conversation already made
    for name in order:
        if name in pinned:
            continue
        candidate = [*kept, name]
        tools = [schemas[key] for key in candidate]
        if estimate_tokens({**body, "tools": tools}, engine) <= budget:
            kept = candidate
    return set(kept)


def _protected_tool_names(body: dict[str, Any], names: set[str]) -> set[str]:
    """Tools already called, plus tools the current user turn names."""
    from portal.platform.inference.router.tools import _explicitly_requested_tool
    from portal.platform.inference.router.user_text import own_user_text

    text = own_user_text(body.get("messages") or []).lower()
    named = {name for name in names if text and _explicitly_requested_tool(text, name)}
    return (_conversation_tool_names(body.get("messages")) | named) & names


def _working_set(
    body: dict[str, Any],
    schemas: dict[str, dict[str, Any]],
    subset: set[str],
    outcome: Any,
    *,
    workspace_id: str,
    model: str,
    engine: str,
    fit_required: bool,
) -> tuple[set[str], str, int]:
    """The tools to send, how they were chosen, and how many the conversation pins."""
    names = set(schemas)
    pinned = _protected_tool_names(body, names)
    if subset < names:
        return subset, "ranked", len(pinned)
    if not fit_required:
        return subset, "kept_all", len(pinned)
    # Overflow recovery never keeps everything: the full set is what just failed to fit.
    subset = _fallback_working_set(
        body,
        schemas,
        pinned=pinned,
        ranked=outcome.ranked,
        workspace_id=workspace_id,
        model=model,
        engine=engine,
    )
    return subset, f"deterministic:{outcome.reason}", len(pinned)


def _tool_preselection_policy(
    *,
    workspace_id: str,
    model: str,
    engine: str,
    body: dict[str, Any],
    definition_bytes: int,
) -> tuple[dict[str, Any], bool, bool] | None:
    from portal.platform.inference.router.workspaces import WORKSPACES
    from portal.platform.inference.tool_preselect.config import (
        catalog_below_threshold,
        is_preselect_enabled,
    )
    from portal.platform.inference.tool_preselect.state import is_auto_disabled

    workspace = WORKSPACES.get(workspace_id) or {}
    limit = context_window(workspace_id, model, engine)
    fit_required = _tool_schemas_push_past_fit(body, engine, limit)
    above_threshold = not catalog_below_threshold(definition_bytes, workspace.get("context_limit"))
    opted_in = is_preselect_enabled(workspace_id, workspace)
    raw_global = os.environ.get("PORTAL5_TOOL_PRESELECT")
    block = workspace.get("tool_preselect")
    workspace_disabled = "tool_preselect" in workspace and not (
        isinstance(block, dict) and block.get("enabled") is True
    )
    fit_policy_enabled = (
        raw_global in (None, "1") and not workspace_disabled and not is_auto_disabled(workspace_id)
    )
    if not ((opted_in and above_threshold) or (fit_required and fit_policy_enabled)):
        return None
    return workspace, fit_required, opted_in


async def _rank_request_tools(
    body: dict[str, Any],
    *,
    names: set[str],
    descriptions: dict[str, str],
    workspace: dict[str, Any],
    workspace_id: str,
    definition_bytes: int,
    fit_required: bool,
    opted_in: bool,
) -> tuple[set[str], Any]:
    from portal.platform.inference.config import ollama_url
    from portal.platform.inference.router.user_text import own_user_text
    from portal.platform.inference.tool_preselect.preselector import preselect

    preselect_config = workspace
    if fit_required and not opted_in and "tool_preselect" not in workspace:
        preselect_config = {**workspace, "tool_preselect": {"enabled": True}}
    subset, outcome = await preselect(
        names,
        own_user_text(body.get("messages") or []),
        workspace_id,
        preselect_config,
        ollama_url(),
        definition_bytes=definition_bytes,
        force=fit_required,
        required_tools=_protected_tool_names(body, names),
        tool_descriptions=descriptions,
    )
    return subset, outcome


async def _preselect_tool_schemas(
    body: dict[str, Any],
    *,
    workspace_id: str,
    model: str,
    engine: str,
    source: str | None,
) -> bool:
    tools = body.get("tools")
    if not isinstance(tools, list) or not tools:
        return False
    schemas, descriptions = _named_tool_schemas(tools)
    names = set(schemas)
    if not names:
        return False

    from portal.platform.inference.router.workspaces import tool_schema_definition_bytes

    definition_bytes = tool_schema_definition_bytes(tools)
    policy = _tool_preselection_policy(
        workspace_id=workspace_id,
        model=model,
        engine=engine,
        body=body,
        definition_bytes=definition_bytes,
    )
    if policy is None:
        return False
    workspace, fit_required, opted_in = policy
    subset, outcome = await _rank_request_tools(
        body,
        names=names,
        descriptions=descriptions,
        workspace=workspace,
        workspace_id=workspace_id,
        definition_bytes=definition_bytes,
        fit_required=fit_required,
        opted_in=opted_in,
    )
    subset, kind, pinned = _working_set(
        body,
        schemas,
        subset,
        outcome,
        workspace_id=workspace_id,
        model=model,
        engine=engine,
        fit_required=fit_required,
    )
    if subset >= names:
        return False

    narrowed = [
        schema
        for schema in tools
        if not isinstance(schema, dict)
        or not isinstance(schema.get("function"), dict)
        or schema["function"].get("name") in subset
    ]
    before_bytes = definition_bytes
    after_bytes = tool_schema_definition_bytes(narrowed)
    body["tools"] = narrowed
    logger.info(
        "Tool preselect narrowed workspace=%s source=%s tools=%d→%d bytes=%d→%d "
        "reason=%s outcome=%s kind=%s pinned=%d",
        workspace_id,
        _tool_source(source or body.get("_portal_tool_source"), workspace, names),
        len(tools),
        len(narrowed),
        before_bytes,
        after_bytes,
        "fit_overflow" if fit_required else "byte_threshold",
        outcome.reason,
        kind,
        pinned,
    )
    return True


def log_tools_sent(body: dict[str, Any], workspace_id: str) -> None:
    """One INFO line: schemas about to be sent, after any narrowing."""
    tools = body.get("tools")
    if not isinstance(tools, list) or not tools:
        logger.info("Tool offer: workspace=%s count=0 sha256=- names=-", workspace_id)
        return
    names = list(_named_tool_schemas(tools)[0])
    digest = hashlib.sha256(",".join(names).encode()).hexdigest()[:12]
    logger.info(
        "Tool offer: workspace=%s count=%d sha256=%s names=%s",
        workspace_id,
        len(tools),
        digest,
        ",".join(names) if names else "-",
    )


async def fit_prompt_for_request(
    body: dict[str, Any],
    *,
    workspace_id: str,
    model: str,
    engine: str,
    source: str | None = None,
) -> FitReport:
    tools_narrowed = await _preselect_tool_schemas(
        body,
        workspace_id=workspace_id,
        model=model,
        engine=engine,
        source=source,
    )
    log_tools_sent(body, workspace_id)
    return fit_prompt(
        body,
        workspace_id=workspace_id,
        model=model,
        engine=engine,
        tools_narrowed=tools_narrowed,
    )


def _system_text(message: Any) -> str:
    """The system message's text as the engine receives it."""
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, default=str) if content else ""


def _system_fingerprint(body: dict[str, Any], *, include_preview: bool = False) -> str:
    """The system prompt that will reach the engine: size, hash, and optional preview."""
    messages = [m for m in (body.get("messages") or []) if isinstance(m, dict)]
    system = _system_text(next((m for m in messages if m.get("role") == "system"), None))
    digest = hashlib.sha256(system.encode()).hexdigest()[:12]
    base = f"system={len(system)} chars sha256={digest}"
    return f"{base} first={system[:80]!r}" if include_preview else base


def _log_body(body: dict[str, Any], report: FitReport) -> None:
    """DEBUG: the body the caller is about to POST, message sizes included."""
    messages = [m for m in (body.get("messages") or []) if isinstance(m, dict)]
    logger.debug(
        "Context body: workspace=%s model=%s limit=%s estimate=%d roles=[%s] %s",
        report.workspace,
        report.model,
        report.limit,
        report.estimated_after,
        ", ".join(f"{m.get('role')}:{len(str(m.get('content') or ''))}" for m in messages),
        _system_fingerprint(body, include_preview=True),
    )


def _card_context(model: str, workspace_id: str) -> int | None:
    """The model card's documented context ceiling, for an oMLX-served model."""
    for tag in (model, workspace_model_hint(workspace_id) or ""):
        hit = card_entry(tag) if tag else None
        value = hit[1].get("max_context") if hit else None
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _content_chars(content: Any) -> int:
    """Text characters in a message's content; an image/audio part is charged flat."""
    if isinstance(content, str):
        return len(content)
    if not isinstance(content, list):
        return 0
    total = 0
    for part in content:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            total += len(part["text"])
        else:
            total += 4 * 1024  # a non-text part: no tokenizer, so a per-attachment cost
    return total


def _prompt_budget(body: dict[str, Any], limit: int) -> int:
    """The window left for the prompt once the requested answer budget is held back."""
    reserve = limit // _RESERVE_DIVISOR
    for key in ("max_tokens", "max_completion_tokens"):
        value = body.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            reserve = min(value, reserve)
            break
    return max(0, limit - reserve)


def _candidates(messages: list[Any]) -> list[int]:
    """Message indices to cut, in the order the guard gives them up."""
    last_user = max(
        (
            index
            for index, message in enumerate(messages)
            if isinstance(message, dict) and message.get("role") == "user"
        ),
        default=-1,
    )
    tool_results = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, dict) and message.get("role") == "tool"
    ]
    turns = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, dict)
        and message.get("role") in ("assistant", "user")
        and index != last_user
    ]
    return tool_results + turns


def _shrunk_content(content: str, cut_chars: int) -> str | None:
    """The piece's head plus the marker, or ``None`` when there is nothing worth cutting."""
    keep = max(_MIN_HEAD_CHARS, len(content) - cut_chars)
    if keep >= len(content):
        return None
    return content[:keep].rstrip() + _MARKER.format(removed=len(content) - keep)
