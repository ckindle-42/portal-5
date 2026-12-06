"""Pre-flight validation and per-backend option injection.

Pure functions — no module-level state. Imported by lifespan (validation) and
by the non-streaming + streaming dispatch paths (option injection).
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from portal.platform.inference.cluster_backends import BackendRegistry
from portal.platform.inference.model_cards import card_entry, card_sampling, card_thinking_level
from portal.platform.inference.router.workspaces import WORKSPACES

logger = logging.getLogger(__name__)

# Env-overridable Ollama request defaults
_OLLAMA_KEEP_ALIVE: str = os.environ.get("OLLAMA_KEEP_ALIVE_REQUEST", "-1")
#: Bench/eval lanes expire instead of holding memory until the next eviction (2026-12-05).
_EVAL_OLLAMA_KEEP_ALIVE: str = os.environ.get("EVAL_OLLAMA_KEEP_ALIVE", "5m")
_OLLAMA_NUM_BATCH: int = int(os.environ.get("OLLAMA_NUM_BATCH", "2048"))

# Mutable reference set by lifespan
registry: BackendRegistry | None = None


def _validate_workspace_hints(registry: BackendRegistry) -> list[str]:
    """Verify every ``WORKSPACES`` ``model_hint`` resolves.

    Each workspace's ``model_hint`` must be in some backend's ``models`` list
    AND that backend must be in one of the workspace's routing groups per
    ``config/backends.yaml``. Returns failures rather than raising — ``lifespan``
    decides to raise (``STRICT_HINT_VALIDATION=true``) or log-and-continue,
    and the operator sees every misconfigured workspace in one pass.

    Args:
        registry: The pipeline's ``BackendRegistry``, already loaded from YAML.

    Returns:
        Human-readable error strings, one per failed hint; empty = all resolve.
    """
    group_models: dict[str, set[str]] = {}
    for be in registry.list_backends():
        group_models.setdefault(be.group, set()).update(be.models)

    errors: list[str] = []
    for ws_id, ws_cfg in WORKSPACES.items():
        groups = registry.workspace_routes.get(ws_id, [])
        ollama_available: set[str] = set()
        for g in groups:
            ollama_available |= group_models.get(g, set())

        hint = ws_cfg.get("model_hint")
        if not hint:
            continue
        available = ollama_available
        if hint not in available:
            errors.append(
                f"workspace={ws_id!r} model_hint={hint!r} "
                f"not in any backend's models for groups={groups}. "
                f"Add it to config/backends.yaml or correct the WORKSPACES hint."
            )
    return errors


_EMPTY_PROMPT_ERROR = {
    "message": "Empty prompt: provide message content or an attachment.",
    "type": "invalid_request_error",
}


def _part_has_payload(part: Any) -> bool:
    """One content part: non-blank text, or any non-text (media) part."""
    if isinstance(part, str):
        return bool(part.strip())
    if not isinstance(part, dict):
        return True
    if part.get("type") not in (None, "text"):
        return True
    text = part.get("text")
    if isinstance(text, str):
        return bool(text.strip())
    return "text" not in part


def _content_has_payload(content: Any) -> bool:
    """True when content carries non-blank text or any non-text (media) part."""
    if content is None:
        return False
    if isinstance(content, str):
        return bool(content.strip())
    if not isinstance(content, list):
        return True
    return any(_part_has_payload(part) for part in content)


def empty_prompt_error(body: Any) -> dict[str, str] | None:
    """The OpenAI-style 400 error object for a chat request with no prompt, else None."""
    if not isinstance(body, dict):
        return None
    if any(body.get(key) for key in ("files", "attachments", "portal_attached_files")):
        return None
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        return dict(_EMPTY_PROMPT_ERROR)
    for message in messages:
        if isinstance(message, dict) and (
            message.get("files") or message.get("attachments") or message.get("tool_calls")
        ):
            return None
    last = messages[-1]
    if not isinstance(last, dict) or last.get("role") != "user":
        return None
    if _content_has_payload(last.get("content")):
        return None
    return dict(_EMPTY_PROMPT_ERROR)


def _note_applied_options(body: dict[str, Any], workspace_id: str) -> None:
    """Stamp the APPLIED request fields onto the turn's trace (P5-FANOUT-001
    receipt work; TASK_COMPLIANCE_PIPELINE_ALIGNMENT_V1 §P3).

    Called at the END of each ``_inject_*_options`` return path, so the values
    are what the wire body carries after injection — a caller-supplied value and
    a workspace-injected one look identical here, which is the point: a receipt
    must say what actually ran, not what was requested. ``trace_note`` merges by
    key, so on a fallback the later injection (the candidate that served)
    overwrites the earlier one; a body that was never served is recorded only
    when it was also the last one built. The import is lazy because this module
    is imported by lifespan before the trace store exists.

    Never raises: a trace failure must not change the outcome of a turn.
    """
    try:
        from portal.platform.inference.router.trace import note as _trace_note

        options = body.get("options") or {}
        ctk = body.get("chat_template_kwargs") or {}
        ws_cfg = WORKSPACES.get(workspace_id, {}) if workspace_id else {}

        # Ollama seat sampling is injected into `options`; a top-level value wins
        # on the wire (ollama_native.to_native_request), so it wins here too.
        def _applied(key: str, option_key: str | None = None) -> Any:
            top = body.get(key)
            return top if top is not None else options.get(option_key or key)

        _trace_note(
            options_applied={
                "workspace": workspace_id,
                "temperature": _applied("temperature"),
                "top_p": _applied("top_p"),
                "top_k": _applied("top_k"),
                "min_p": _applied("min_p"),
                "presence_penalty": _applied("presence_penalty"),
                "repetition_penalty": _applied("repetition_penalty", "repeat_penalty"),
                "seed": _applied("seed"),
                # Named output_limit, not max_tokens: the trace store's
                # credential redaction substring-matches "token" and would
                # redact the applied output budget out of the receipt.
                "output_limit": body.get("max_tokens"),
                "num_ctx": options.get("num_ctx"),
                "think": body.get("think"),
                "enable_thinking": ctk.get("enable_thinking"),
                # Top-level is popped by _apply_reasoning_effort before this note;
                # the wire truth for oMLX effort tiers is the template kwarg.
                "reasoning_effort": body.get("reasoning_effort") or ctk.get("reasoning_effort"),
                "workspace_context_limit": ws_cfg.get("context_limit"),
            }
        )
    except Exception:  # noqa: BLE001 — tracing never changes an outcome
        pass


# Model families whose chat template opens a `<think>` block by default when
# `enable_thinking` isn't explicitly set (Qwen3.5/3.6/3.8, DeepSeek-R1, GLM-Z1,
# Magistral, olmo-think). A non-reasoning workspace on one of these that leaves
# `think` unset will silently reason — and on hard prompts that degenerates
# into repetition or eats the whole token budget (empty content). Coder
# variants (qwen3-coder) are instruct-only, not thinking.
_THINKING_FAMILY_RE = re.compile(
    r"qwen3\.[568]|qwen3-?next|deepseek-?r1|glm-z1|glm.*think|magistral|olmo.*think|"
    r"phi4-reasoning|qwopus|aeon",
    re.IGNORECASE,
)
_CODER_HINT_RE = re.compile(r"qwen3-coder|coder-next", re.IGNORECASE)


def warn_unset_thinking_mode() -> list[str]:
    """Workspaces on a thinking-capable model that don't set ``think``.

    Advisory only — returns human-readable strings for ``lifespan`` to log at
    WARNING. Not a hard failure: the template default may be what the operator
    wants. See feedback_thinking_model_needs_think_false.
    """
    out: list[str] = []

    def _scan(ws_id: str, cfg: dict[str, Any]) -> None:
        hint = cfg.get("model_hint") or ""
        if (
            hint
            and _THINKING_FAMILY_RE.search(hint)
            and not _CODER_HINT_RE.search(hint)
            and cfg.get("think") is None
        ):
            out.append(
                f"workspace={ws_id!r} model_hint={hint!r} is a thinking-capable "
                f"model but `think` is unset — it will default to the template's "
                f"behavior (usually ON for Qwen3). Set `think: true|false` explicitly."
            )
        for vn, vcfg in (cfg.get("variants") or {}).items():
            merged = {**cfg, **vcfg}
            merged.pop("variants", None)  # a variant has no nested variants
            _scan(f"{ws_id}::{vn}", merged)

    for ws_id, cfg in WORKSPACES.items():
        _scan(ws_id, cfg)
    return out


def _model_supports_tools(model_id: str) -> bool:
    """Return whether ``model_id`` declares ``supports_tools: true``.

    Delegates to ``BackendRegistry.model_supports_tools`` (O(1) against the
    pre-built tool-support map).

    Args:
        model_id: Concrete model id (e.g. ``"qwen3-coder:30b"``). Unknown
            models return ``False``.

    Returns:
        ``True`` if the model's metadata declares ``supports_tools: true``.
    """
    if registry is None or not model_id:
        return False
    return registry.model_supports_tools(model_id)


def _model_reasoning_effort_default(model_id: str) -> str | None:
    """Chat-template parity effort tier for ``model_id`` (per-model
    ``reasoning_effort_default`` in backends.yaml), or ``None``.

    Delegates to ``BackendRegistry.model_reasoning_effort_default``. Unknown
    models return ``None`` — only checkpoints whose chat template defaults a
    reasoning_effort tier carry the key.
    """
    if registry is None or not model_id:
        return None
    return registry.model_reasoning_effort_default(model_id)


_SAMPLING_KEYS = (
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "repeat_penalty",
    "presence_penalty",
    "seed",
)


def _resolve_sampling_values(ws_cfg_local: dict[str, Any]) -> dict[str, Any]:
    """think_profiles wins over flat sampling fields when `think` is set."""
    think_profiles = ws_cfg_local.get("think_profiles")
    ws_think = ws_cfg_local.get("think")
    profile: dict[str, Any] = {}
    if think_profiles and ws_think is not None:
        profile = think_profiles.get("thinking" if ws_think else "instruct") or {}

    resolved = {}
    for key in _SAMPLING_KEYS:
        val = profile.get(key, ws_cfg_local.get(key))
        if val is not None:
            resolved[key] = val
    return resolved


def _served_is_seat(served: str, seat_hint: str) -> bool:
    """True when `served` is the seat tag or the engine id that tag aliases to."""
    if served == seat_hint:
        return True
    if registry is None:
        return False
    return any(backend.resolve_model(seat_hint) == served for backend in registry.list_backends())


def _sampling_for_served_model(body: dict[str, Any], ws_cfg: dict[str, Any]) -> dict[str, Any]:
    """Seat sampling for the seat model; a fallback uses its card (build-provider, else vendor)."""
    served = str(body.get("model") or "")
    seat = str(ws_cfg.get("seat_model_hint") or ws_cfg.get("model_hint") or "")
    if not served or not seat or _served_is_seat(served, seat):
        return _resolve_sampling_values(ws_cfg)
    think = body.get("think", ws_cfg.get("think"))
    ctk = body.get("chat_template_kwargs")
    if "think" not in body and isinstance(ctk, dict) and "enable_thinking" in ctk:
        think = ctk.get("enable_thinking")
    return card_sampling(served, think)


def _resolve_request_sampling_values(
    body: dict[str, Any], ws_cfg_local: dict[str, Any]
) -> dict[str, Any]:
    values = _sampling_for_served_model(body, ws_cfg_local)
    ctk = body.get("chat_template_kwargs") or {}
    if "portal_bite_tools" not in body:
        return values
    if not isinstance(ctk, dict):
        ctk = {}
    think = ctk.get("enable_thinking", ws_cfg_local.get("think"))
    if think is None:
        return values
    model = str(body.get("model") or ws_cfg_local.get("model_hint") or "")
    think_off = think is False or (isinstance(think, str) and think.lower() == "false")
    if think_off:
        profile = card_sampling(model, False, mode="instruct")
    else:
        entry = card_entry(model)
        modes = entry[1].get("recommended_sampling_modes") if entry else {}
        profile = (
            card_sampling(model, True, mode="thinking_precise_coding")
            if isinstance(modes, dict) and "thinking_precise_coding" in modes
            else card_sampling(model, True)
        )
    values.update(profile)
    return values


def _merge_stop_sequences(*values: Any) -> list[str]:
    """Merge string and list stop values in order, without duplicates."""
    merged: list[str] = []
    for value in values:
        candidates = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        for candidate in candidates:
            if isinstance(candidate, str) and candidate not in merged:
                merged.append(candidate)
    return merged


def _inject_stop_sequences(
    body: dict[str, Any], ws_cfg_local: dict[str, Any], engine_options: dict[str, Any] | None = None
) -> None:
    options = body.get("options")
    option_stop = options.get("stop") if isinstance(options, dict) else None
    stops = _merge_stop_sequences(body.get("stop"), option_stop, ws_cfg_local.get("stop"))
    if stops:
        body["stop"] = stops
        if engine_options is not None:
            engine_options["stop"] = stops


def _apply_bite_thinking_budget(body: dict[str, Any], ws_cfg: dict[str, Any]) -> None:
    if "portal_bite_tools" not in body:
        return
    ctk = body.get("chat_template_kwargs") or {}
    think = ctk.get("enable_thinking") if isinstance(ctk, dict) else None
    if think is None:
        think = ws_cfg.get("think")
    if think is False or (isinstance(think, str) and think.lower() == "false"):
        return
    if think is None:
        return
    output_limit = body.get("max_tokens")
    if isinstance(output_limit, bool) or not isinstance(output_limit, int) or output_limit < 2:
        return
    answer_reserve = min(output_limit - 1, max(256, output_limit // 4))
    thinking_limit = output_limit - answer_reserve
    existing = body.get("thinking_budget", ws_cfg.get("thinking_budget"))
    if isinstance(existing, int) and not isinstance(existing, bool) and existing > 0:
        thinking_limit = min(thinking_limit, existing)
    body["thinking_budget"] = thinking_limit


# reasoning_effort -> output-token cap. Explicit request-level override of a
# reasoning lane's fixed predict_limit (A4, TASK_REASONING_GROUP_OVERHAUL_V1 §1).
# Env-overridable so the three tiers retune without a code change.
_REASONING_EFFORT_PREDICT: dict[str, int] = {
    "low": int(os.environ.get("REASONING_EFFORT_LOW", "4096")),
    "medium": int(os.environ.get("REASONING_EFFORT_MEDIUM", "16384")),
    "high": int(os.environ.get("REASONING_EFFORT_HIGH", "49152")),
}


# Output cap for a workspace with no predict_limit. Without one, a model that falls
# into a greedy decode loop streams until the stream hard ceiling (1800 s): seen on
# tools-specialist granite4.1:8b at temperature 0 (34 KB, wfe_tools_20261018). llama.cpp
# context-shifts past num_ctx, so the window does not stop it either. Never above the
# workspace's context_limit.
_DEFAULT_PREDICT_LIMIT = int(os.environ.get("PORTAL_DEFAULT_PREDICT_LIMIT", "8192"))


def _output_cap(ws_cfg_local: dict[str, Any]) -> int:
    """The workspace's predict_limit, else the default capped at its context window."""
    explicit = ws_cfg_local.get("predict_limit")
    if explicit:
        return int(explicit)
    ctx = ws_cfg_local.get("context_limit")
    return min(_DEFAULT_PREDICT_LIMIT, int(ctx)) if ctx else _DEFAULT_PREDICT_LIMIT


def _apply_reasoning_effort(body: dict[str, Any]) -> tuple[int, str] | None:
    """Pop ``reasoning_effort`` from ``body`` (mutates in place) and, when it is a
    recognised tier, hard-set ``max_tokens`` to the mapped cap.

    An explicit effort is a user override, so it wins over the workspace's fixed
    predict_limit (hard assignment, not setdefault). Returns ``(cap, label)`` when
    applied, else ``None``. Always removes the key so it never reaches the backend.
    """
    effort = body.pop("reasoning_effort", None)
    if not effort:
        return None
    label = str(effort).strip().lower()
    if label == "none":
        # OpenAI semantics: no reasoning. Popping the key would lose that before the
        # backend adapters map it, so carry it as an explicit think-off unless the
        # caller already chose one.
        body.setdefault("think", False)
        return None
    cap = _REASONING_EFFORT_PREDICT.get(label)
    if cap is None:
        return None
    body["max_tokens"] = cap
    return cap, label


def _apply_ollama_thinking_budget(body: dict[str, Any], ws_cfg: dict[str, Any]) -> str | None:
    if "thinking_budget" not in body and ws_cfg.get("thinking_budget") is not None:
        body["thinking_budget"] = ws_cfg["thinking_budget"]
    budget = body.get("thinking_budget")
    model = str(body.get("model") or ws_cfg.get("model_hint") or "")
    level = card_thinking_level(model, budget) if budget is not None else None
    if budget is not None and level is None:
        logger.debug("Ignoring undocumented Ollama thinking_budget=%r for model=%s", budget, model)
    if level is not None and "think" not in body and ws_cfg.get("think") is not False:
        body["think"] = level
    return level


def _apply_omlx_thinking_budget(body: dict[str, Any], ws_cfg: dict[str, Any]) -> None:
    if "thinking_budget" not in body and ws_cfg.get("thinking_budget") is not None:
        body["thinking_budget"] = ws_cfg["thinking_budget"]


def _ollama_keep_alive(workspace_id: str, model: str) -> str:
    """Short expiry for a bench/eval lane, the platform default for everything else."""
    if WORKSPACES.get(workspace_id, {}).get("module") != "eval":
        return _OLLAMA_KEEP_ALIVE
    from portal.platform.inference.load_guard import resident_tag_keys
    from portal.platform.inference.model_names import model_key

    if model_key(model or "") in resident_tag_keys():
        return _OLLAMA_KEEP_ALIVE  # classification and retrieval must not cold-start
    return _EVAL_OLLAMA_KEEP_ALIVE


def reduced_context_info(workspace_id: str, model: str) -> tuple[int, int] | None:
    """Return ``(served, declared)`` when a tag's baked window is smaller than declared."""
    from portal.platform.inference.router.truncation import window_of

    ws_cfg = WORKSPACES.get(workspace_id, {}) if workspace_id else {}
    declared = ws_cfg.get("context_limit")
    baked = window_of(model)
    if declared and baked and baked < int(declared):
        return baked, int(declared)
    return None


def memory_context_reduction(
    workspace_id: str, backend: Any, target_model: str
) -> tuple[int, int, str] | None:
    """``(served, refused, refused_model)`` when memory pressure narrowed this turn's seat."""
    from portal.platform.inference.router.context_budget import context_window, memory_refusal

    refused = memory_refusal()
    if refused is None:
        return None
    served = context_window(workspace_id, target_model, str(getattr(backend, "type", "") or ""))
    if served is None or served >= refused[1]:
        return None
    return served, refused[1], refused[0]


def route_headers(workspace_id: str, backend: Any, target_model: str) -> dict[str, str]:
    """Response headers for a served turn, noting any reduced Ollama context window."""
    headers = {"x-portal-route": f"{workspace_id};{backend.id};{target_model}"}
    if getattr(backend, "type", "") == "ollama":
        reduced = reduced_context_info(workspace_id, target_model)
        if reduced is not None:
            headers["x-portal-context-reduced"] = f"{reduced[0]}/{reduced[1]}"
    memory = memory_context_reduction(workspace_id, backend, target_model)
    if memory is not None:
        logger.warning(
            "workspace=%s serving %s after memory refused the wider %s (%d < %d tokens)",
            workspace_id,
            target_model,
            memory[2],
            memory[0],
            memory[1],
        )
        headers["x-portal-context-reduced"] = f"{memory[0]}/{memory[1]}"
        headers["x-portal-context-memory"] = memory[2]
        try:
            from portal.platform.inference.router.trace import note as _trace_note

            _trace_note(
                context_reduced={
                    "workspace": workspace_id,
                    "model": target_model,
                    "served": memory[0],
                    "refused": memory[2],
                    "refused_window": memory[1],
                    "reason": "memory",
                }
            )
        except Exception:  # noqa: BLE001 — tracing never changes an outcome
            pass
    return headers


def _apply_ollama_context_cap(
    body: dict[str, Any], ws_cfg_local: dict[str, Any], workspace_id: str
) -> None:
    """Apply ``num_ctx`` and record a warning/trace when the served tag has a smaller window."""
    ctx_limit = ws_cfg_local.get("context_limit")
    if not ctx_limit:
        return
    model = str(body.get("model") or "")
    reduced = reduced_context_info(workspace_id, model)
    body["options"].setdefault("num_ctx", reduced[0] if reduced else ctx_limit)
    if reduced is None:
        return
    logger.warning(
        "workspace=%s serving reduced fallback %s (%d < declared %d)",
        workspace_id,
        model,
        reduced[0],
        reduced[1],
    )
    try:
        from portal.platform.inference.router.trace import note as _trace_note

        _trace_note(
            context_reduced={
                "workspace": workspace_id,
                "model": model,
                "served": reduced[0],
                "declared": reduced[1],
            }
        )
    except Exception:  # noqa: BLE001 — tracing never changes an outcome
        pass


def _inject_ollama_options(body: dict[str, Any], workspace_id: str = "") -> dict[str, Any]:
    """Add Ollama-specific tuning to the outgoing request body. Returns a copy.

    Only called for ``type == "ollama"`` backends — vLLM doesn't recognise
    these fields. Body is copied at entry; the ``options`` sub-dict is
    deep-copied so injections never pollute the caller's dict.

    Global tuning: ``keep_alive`` (-1 keeps the model in VRAM; workspace
    override wins via hard assignment), ``num_batch`` (2048 prefill speedup).

    ``num_ctx`` here is belt-and-suspenders, not load-bearing (and
    ``OllamaNativeTransport`` deliberately does not forward it — honouring it
    would reload a resident model on any mismatch): verified live
    (2026-08-05, Ollama 0.32.5) that a runtime ``options.num_ctx`` sent to
    ``/v1/chat/completions`` is silently ignored — the model loads at its full
    trained context regardless. The mechanism that actually works is a
    Modelfile-baked ``PARAMETER num_ctx`` on a dedicated ``-ctxNk`` tagged
    model (see the many such tags in ``config/backends.yaml``); every
    workspace's ``model_hint`` MUST point at one of those tags if
    ``context_limit`` is meant to take effect, not a bare model id.

    Workspace-driven, all via ``setdefault`` so caller values win:
    ``num_ctx`` from ``context_limit``, top-level ``max_tokens`` from
    ``predict_limit``, sampling keys (``temperature``, ``top_p``, ``top_k``,
    ``min_p``, ``repeat_penalty``, ``presence_penalty``, ``seed``),
    ``mirostat``/``mirostat_tau``/``mirostat_eta`` (mutually exclusive with
    top_p/top_k; injected only when the workspace opts in), and the thinking
    toggle as ``think`` (Ollama-native, /api/chat only) plus, for ``think:
    false`` only, ``reasoning_effort: "none"`` — the one form /v1 honours. See
    the thinking block below for why the other direction is not injected.

    Args:
        body: Outgoing request body. Not mutated.
        workspace_id: Workspace key used for per-workspace field lookup.

    Returns:
        Shallow copy of ``body`` with injections applied.
    """
    body = dict(body)
    body["options"] = dict(body.get("options") or {})
    ws_cfg_local = WORKSPACES.get(workspace_id, {}) if workspace_id else {}
    _inject_stop_sequences(body, ws_cfg_local, body["options"])

    _apply_ollama_context_cap(body, ws_cfg_local, workspace_id)

    # reasoning_effort override wins over the workspace's fixed predict_limit
    _effort = _apply_reasoning_effort(body)
    # output token cap — map to top-level max_tokens (OpenAI standard)
    if _effort is None:
        body.setdefault("max_tokens", _output_cap(ws_cfg_local))

    # keep_alive: workspace override wins; hard assignment (not setdefault) so
    # bench workspace lifecycle takes precedence over OWUI's own value.
    ws_keep_alive = ws_cfg_local.get("keep_alive")
    if ws_keep_alive is not None:
        body["keep_alive"] = ws_keep_alive
    else:
        body.setdefault(
            "keep_alive", _ollama_keep_alive(workspace_id, str(body.get("model") or ""))
        )

    # global prefill speedup
    body["options"].setdefault("num_batch", _OLLAMA_NUM_BATCH)

    # usage stats for TPS recording
    if body.get("stream", True):
        body.setdefault("stream_options", {})["include_usage"] = True

    # ── Per-workspace sampling tuning ────────────────────────────────────────
    # setdefault — caller wins. The seat block applies only when this model is the seat.
    # reach the model because Ollama backends are served from native /api/chat
    # (ollama_native.OllamaNativeTransport); Ollama's /v1 silently drops the
    # whole `options` object, so until 2026-09-25 none of this was applied.
    for key, val in _resolve_request_sampling_values(body, ws_cfg_local).items():
        body["options"].setdefault(key, val)

    # mirostat (perplexity-based adaptive sampling) — mutually exclusive with
    # top_p/top_k; only inject when workspace explicitly opts in
    mirostat = ws_cfg_local.get("mirostat")
    if mirostat is not None:
        body["options"].setdefault("mirostat", mirostat)
        for mk in ("mirostat_tau", "mirostat_eta"):
            mv = ws_cfg_local.get(mk)
            if mv is not None:
                body["options"].setdefault(mk, mv)

    _apply_bite_thinking_budget(body, ws_cfg_local)
    budget_level = _apply_ollama_thinking_budget(body, ws_cfg_local)
    ws_think = ws_cfg_local.get("think")

    # extended thinking toggle (Qwen3/DeepSeek).
    #
    # CURRENT (2026-09-25): Ollama backends are served from native /api/chat by
    # ollama_native.OllamaNativeTransport, which forwards `think` in BOTH
    # directions to thinking-capable models (per /api/show capabilities) and
    # omits it for the rest — so a think:true workspace now actually reasons.
    # The /v1-era history below explains the reasoning_effort form.
    #
    # `think` is Ollama's NATIVE knob and works only on /api/chat. We dispatch
    # over /v1/chat/completions (`Backend.chat_url`), whose OpenAI-compat layer
    # silently DROPS it — same failure class as runtime `options.num_ctx` above.
    # Verified live 2026-09-12, Ollama 0.33.2, on qwen3.5-abliterated:9b,
    # Qwen3.8-27B-Uncensored and Huihui-Qwen3.6-35B-A3B: over /v1 a top-level
    # `think:false` is byte-for-byte indistinguishable from sending nothing
    # (~2.2k reasoning chars, 0 content, finish=length), and so are
    # `chat_template_kwargs.enable_thinking:false`, `options.think`, a bare
    # `enable_thinking` and a `/no_think` prompt token. The knob /v1 DOES honour
    # is OpenAI's `reasoning_effort`: "none" suppressed thinking on all three
    # (0 reasoning chars, finish=stop), "medium" preserved it.
    #
    # Only the suppressing direction is injected, deliberately:
    #   think:false -> reasoning_effort "none". Safe on EVERY model — verified
    #     on the non-thinking granite4.1:8b, gemma-4-E4B-OBLITERATED and
    #     command-r, which all answered normally.
    #   think:true  -> nothing. Thinking is already the template default for a
    #     thinking-capable model (the no-param baseline reasons), so the inject
    #     would be a no-op where it works — and a hard failure where it doesn't:
    #     any tier other than "none" on a model without the thinking capability
    #     is rejected `400 ... does not support thinking`, which would break
    #     every think:true workspace seated on a non-thinking model.
    #
    # `reasoning_effort` is free to set here: the inbound-API meaning of that
    # key (a max_tokens tier) was already popped by _apply_reasoning_effort
    # above, so this never overwrites a caller's value — it re-uses the wire key
    # for the only meaning Ollama itself gives it.
    ctk = body.get("chat_template_kwargs") or {}
    bite_thinking = (
        "portal_bite_tools" in body and isinstance(ctk, dict) and ctk.get("enable_thinking") is True
    )
    if bite_thinking:
        body["think"] = budget_level or True
    elif ws_think is not None:
        body.setdefault("think", ws_think)
        if not ws_think:
            body["reasoning_effort"] = "none"

    _note_applied_options(body, workspace_id)

    return body


def _omlx_history(body: dict[str, Any]) -> None:
    """Render canonical assistant reasoning for templates that read inline history."""
    entry = card_entry(str(body.get("model") or ""))
    if not entry or entry[1].get("omlx_reasoning_history") != "inline_think":
        return
    messages = body.get("messages")
    if not isinstance(messages, list):
        return
    history = []
    for message in messages:
        if isinstance(message, dict) and message.get("role") == "assistant":
            reasoning = message.get("reasoning_content")
            content = message.get("content") or ""
            if isinstance(reasoning, str) and reasoning and isinstance(content, str):
                message = {**message, "content": f"<think>{reasoning}</think>{content}"}
                del message["reasoning_content"]
        history.append(message)
    body["messages"] = history


def _inject_omlx_options(body: dict[str, Any], workspace_id: str = "") -> dict[str, Any]:
    """Per-request injection for ``type == "omlx"`` backends. Verified live
    (2026-08-15): oMLX wires top_k/min_p/presence_penalty/seed, but names
    repeat_penalty "repetition_penalty" and has no bare think (mapped to
    chat_template_kwargs.enable_thinking). All via setdefault so caller wins.
    Also injects the model's chat-template parity ``reasoning_effort``
    (backends.yaml ``reasoning_effort_default``) when neither the request nor
    the seat declared one.
    """
    body = dict(body)
    ws_cfg_local = WORKSPACES.get(workspace_id, {}) if workspace_id else {}
    _inject_stop_sequences(body, ws_cfg_local)

    _omlx_history(body)
    _apply_omlx_thinking_budget(body, ws_cfg_local)

    # Read before _apply_reasoning_effort pops it: an explicit caller effort
    # (any value, including "none") must always beat the template-parity default.
    _inbound_effort = body.get("reasoning_effort")
    _effort = _apply_reasoning_effort(body)
    if _effort is None:
        body.setdefault("max_tokens", _output_cap(ws_cfg_local))
    if _effort is not None:
        _ctk = dict(body.get("chat_template_kwargs") or {})
        _ctk.setdefault("reasoning_effort", _effort[1])
        body["chat_template_kwargs"] = _ctk
    elif ws_cfg_local.get("reasoning_effort"):
        # Seat-declared effort (e.g. Inkling security seats at benchmarked low):
        # lowest precedence — an inbound request effort and a caller-supplied
        # chat_template_kwargs value both win via the branches above / setdefault.
        _ctk = dict(body.get("chat_template_kwargs") or {})
        _ctk.setdefault("reasoning_effort", str(ws_cfg_local["reasoning_effort"]))
        body["chat_template_kwargs"] = _ctk
    elif _inbound_effort is None:
        # Template parity (P5-OMLX-QWEN38-MTP-001): checkpoints whose chat
        # template defaults reasoning_effort=xhigh would otherwise render a
        # preamble their evaluated Ollama arm never sends. Declared per model
        # in backends.yaml — never hardcoded here.
        _parity = _model_reasoning_effort_default(str(body.get("model") or ""))
        if _parity:
            _ctk = dict(body.get("chat_template_kwargs") or {})
            _ctk.setdefault("reasoning_effort", _parity)
            body["chat_template_kwargs"] = _ctk

    if body.get("stream", True):
        body.setdefault("stream_options", {})["include_usage"] = True

    sampling_values = _resolve_request_sampling_values(body, ws_cfg_local)
    for key in ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "seed"):
        val = sampling_values.get(key)
        if val is not None:
            body.setdefault(key, val)

    repeat_penalty = sampling_values.get("repeat_penalty")
    if repeat_penalty is not None:
        body.setdefault("repetition_penalty", repeat_penalty)

    ws_think = ws_cfg_local.get("think")
    if ws_think is not None:
        ctk = dict(body.get("chat_template_kwargs") or {})
        ctk.setdefault("enable_thinking", ws_think)
        body["chat_template_kwargs"] = ctk

    _apply_bite_thinking_budget(body, ws_cfg_local)

    _note_applied_options(body, workspace_id)

    return body
