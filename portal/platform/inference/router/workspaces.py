"""Routing policy — workspace catalog, persona map, and tool whitelist resolution.

``WORKSPACES`` is the canonical catalog loaded at import time from
``config/portal.yaml`` via ``get_workspace_dict``; keys must match
``workspace_routing`` in ``config/backends.yaml``. ``bench-*`` workspaces are
user-pickable but excluded from auto-routing. ``_PERSONA_MAP`` maps persona
slugs → PersonaSpec from ``config/personas/``. ``_resolve_persona_tools``
combines persona ``tools_allow``/``tools_deny`` with the workspace default.
The public surface is re-exported from ``router_pipe.py``.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Collection
from typing import Any, TypeVar, overload

from portal.platform.inference.config import (
    PersonaSpec,
    get_workspace_dict,
    load_persona_map,
    load_portal_config,
    resolve_preset_tools,
)

logger = logging.getLogger(__name__)

# ── Persona map (for tool whitelist resolution) ─────────────────────────────
# Loaded at import time; keys are persona slugs, values are PersonaSpec instances.
_PERSONA_MAP: dict[str, PersonaSpec] = {}


def _load_persona_map() -> None:
    """Populate ``_PERSONA_MAP`` from the typed PersonaSpec loader."""
    global _PERSONA_MAP
    _PERSONA_MAP.update(load_persona_map())


_load_persona_map()

# ─── Canonical workspace catalog ─────────────────────────────────────────────
# Keys here MUST match `workspace_routing` in config/backends.yaml exactly
# (consistency is enforced on startup).
#
# Per-entry fields (all optional except `name` and `description`):
#   name                       Display name shown in Open WebUI.
#   description                Open WebUI tooltip / model description.
#   model_hint                 Preferred Ollama tag in the routed backend group.
#   router                     False -> the `auto` router never selects this workspace;
#                              it stays user-selectable and callable by id.
#   router_fallback            Lane an auto-routed request for this workspace is handed to.
#   router_handoff_note        Model instruction on that hand-off. The user sees a pipeline notice.
#   tools                      Default tool-name whitelist (overridable per-persona).
#   predict_limit              Max output tokens (Ollama: num_predict).
#   context_limit              Max context window for this workspace.
#   max_concurrent             Per-workspace concurrency cap (router_pipe semaphore).
#   system_prompt_append       String appended after the persona system prompt.
#   think                      False → disable Qwen3/thinking-mode extended thinking.
#   emits_reasoning            True → model emits reasoning chains (DeepSeek-R1 family).
#   require_tool_before_answer True → an answer with no tool call in the turn is retried once, then noticed.
#
# Workspace ID prefixes:
#   auto       — auto-routable (the LLM intent classifier may route here).
#   auto-*     — user-selectable AND auto-route targets, unless `router: false`.
#   bench-*    — user-selectable only; excluded from auto-routing.
# ─────────────────────────────────────────────────────────────────────────────


class _WorkspaceCatalog(dict[str, dict[str, Any]]):
    """dict that hides synthetic ``"<base>::<variant>"`` entries from
    iteration/len/keys/items/values.

    resolve_workspace_variant() lazily caches merged variant configs under a
    synthetic key so ``WORKSPACES.get(id, {})`` picks them up transparently,
    while iteration-shaped views (lifespan hint validation, metrics workspace
    count, keyword-classifier id list) only see the real catalog.

    Synthetic keys are stored in a side dict (never in the base storage) so
    the inherited ``keys``/``items``/``values``/``len``/``__iter__`` — which
    only see the real catalog by construction — need no type-fighting
    overrides. Reads (``get``/``__getitem__``/``__contains__``) consult both.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._synthetic: dict[str, dict[str, Any]] = {}

    def __setitem__(self, key: str, value: dict[str, Any]) -> None:
        if "::" in key:
            self._synthetic[key] = value
        else:
            super().__setitem__(key, value)

    def __getitem__(self, key: str) -> dict[str, Any]:
        if "::" in key:
            return self._synthetic[key]
        return super().__getitem__(key)

    def __contains__(self, key: object) -> bool:
        if isinstance(key, str) and "::" in key:
            return key in self._synthetic
        return super().__contains__(key)

    @overload
    def get(self, key: str, default: None = None, /) -> dict[str, Any] | None: ...

    @overload
    def get(self, key: str, default: dict[str, Any], /) -> dict[str, Any]: ...

    @overload
    def get(self, key: str, default: _T, /) -> dict[str, Any] | _T: ...

    def get(self, key: str, default: Any = None) -> Any:
        if "::" in key:
            return self._synthetic.get(key, default)
        return super().get(key, default)


_T = TypeVar("_T")


WORKSPACES: dict[str, dict[str, Any]] = _WorkspaceCatalog(get_workspace_dict(load_portal_config()))

# ── Tool-call helpers ───────────────────────────────────────────────────────

# Max iterations of the streaming tool-call loop before the pipeline gives up.
# Environment fallback for workspaces without a max_tool_hops setting.
MAX_TOOL_HOPS = int(os.environ.get("MAX_TOOL_HOPS", "20"))


def _configured_tool_hops(workspace_id: str) -> int | None:
    value = WORKSPACES.get(workspace_id, {}).get("max_tool_hops")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _tool_hop_limit(workspace_id: str, default: int | None = None) -> int:
    configured = _configured_tool_hops(workspace_id)
    if configured is not None:
        return configured
    return MAX_TOOL_HOPS if default is None else default


def _configured_tool_calls(workspace_id: str) -> int | None:
    """Fresh tool-call cap for one turn. ``None`` means the hop cap is the only limit."""
    value = WORKSPACES.get(workspace_id, {}).get("max_tool_calls")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _workspace_tools(workspace_id: str) -> list[str]:
    """Return the default tool whitelist for ``workspace_id``.

    Unknown workspace ids return ``[]`` rather than raising, so a request
    referencing a since-removed workspace still serves without tools.

    Args:
        workspace_id: A ``WORKSPACES`` key. Unknown ids return ``[]``.

    Returns:
        Tool names from the workspace's ``tools`` field, or ``[]``.
    """
    raw = WORKSPACES.get(workspace_id, {}).get("tools", [])
    return list(raw) if isinstance(raw, list) else []


def tool_schema_definition_bytes(tools: list[dict[str, Any]]) -> int:
    """UTF-8 size of an OpenAI ``tools`` array, the payload the model is offered."""
    if not tools:
        return 0
    return len(json.dumps(tools, ensure_ascii=False).encode())


def offered_tool_definition_bytes(names: Collection[str]) -> int:
    """Byte size of the definitions ``names`` assemble to in the tool registry."""
    from portal.platform.inference.tool_registry import tool_registry

    return tool_schema_definition_bytes(
        tool_registry.get_openai_tools([str(name) for name in names])
    )


def _resolve_persona_tools(persona: PersonaSpec | dict[str, Any], workspace_id: str) -> list[str]:
    """Resolve the effective tool list for one persona × workspace pair.

    Delegates to ``config.resolve_preset_tools``; accepts both ``PersonaSpec``
    and legacy ``dict`` callers. Resolution:
    1. ``tools_allow`` absent (``None``) → use workspace default unchanged.
    2. ``tools_allow`` present (even ``[]``) → replaces workspace default.
    3. ``tools_deny`` removes any matching entries.

    Returns sorted, deduplicated tool names.
    """
    ws_tools = _workspace_tools(workspace_id)
    if isinstance(persona, PersonaSpec):
        return resolve_preset_tools(persona, ws_tools)
    # Legacy dict path (still used by router_pipe direct dict lookups)
    raw_allow = persona.get("tools_allow")
    deny = set(persona.get("tools_deny", []) or [])
    effective = set(ws_tools) if raw_allow is None else set(raw_allow)
    return sorted(effective - deny)


def _resolve_persona_tool_choice(persona: PersonaSpec | dict[str, Any]) -> str | None:
    """Return a persona's ``tool_choice`` override, or ``None`` to inherit the
    request default ("auto"). Accepts both ``PersonaSpec`` and legacy ``dict``.
    """
    if isinstance(persona, PersonaSpec):
        return persona.tool_choice
    return persona.get("tool_choice")
