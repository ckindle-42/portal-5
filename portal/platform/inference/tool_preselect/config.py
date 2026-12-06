"""Env-var + per-workspace config resolution for the tool preselector.

Two levels of opt-in, both required for the feature to activate on a
given request:

1. Global flag ``PORTAL5_TOOL_PRESELECT`` (default off).
2. Per-workspace ``tool_preselect:`` block in ``config/portal.yaml``
   (absence -> bypassed even when the global flag is on).

A definition-bytes threshold sits beside those: a catalog smaller than
``definition_bytes_threshold`` keeps the full tool list.

See portal/platform/inference/tool_preselect/README.md for the full design.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

DEFAULT_PRESELECT_MODEL = "hf.co/openbmb/MiniCPM5-1B-GGUF:Q4_K_M"
# Below 5% of the context window, ranking costs more than sending the list.
_DEFAULT_CONTEXT_TOKENS = 32768
_CATALOG_CONTEXT_FRACTION = 0.05
_BYTES_PER_TOKEN = 4


@dataclass(frozen=True)
class WorkspacePreselectConfig:
    """Resolved per-workspace preselect settings."""

    enabled: bool
    k: int
    confidence_floor: float


def global_preselect_enabled() -> bool:
    """``PORTAL5_TOOL_PRESELECT`` — global kill switch, default off."""
    return os.environ.get("PORTAL5_TOOL_PRESELECT", "0") == "1"


def preselect_model() -> str:
    """``PORTAL5_TOOL_PRESELECT_MODEL`` — Ollama tag for the preselector."""
    return os.environ.get("PORTAL5_TOOL_PRESELECT_MODEL", DEFAULT_PRESELECT_MODEL)


def default_k(total_tools: int) -> int:
    """K selection per §1.4: bypass at <=5, K=5 for 6-15, else min(8, ceil(0.4*N))."""
    import math

    if total_tools <= 5:
        return 0
    if total_tools <= 15:
        return 5
    return min(8, math.ceil(total_tools * 0.4))


def resolve_workspace_config(
    workspace_config: dict[str, Any], total_tools: int
) -> WorkspacePreselectConfig | None:
    """Resolve a workspace's ``tool_preselect:`` block.

    Returns None if the workspace hasn't opted in (no ``tool_preselect:``
    key, or ``enabled: false``) — the caller must bypass in that case.
    """
    block = workspace_config.get("tool_preselect")
    if not block or not block.get("enabled", False):
        return None
    k = block.get("k", default_k(total_tools))
    confidence_floor = block.get("confidence_floor", 0.5)
    return WorkspacePreselectConfig(enabled=True, k=k, confidence_floor=confidence_floor)


def definition_bytes_threshold(context_limit: int | None = None) -> int:
    """UTF-8 size below which an opted-in catalog keeps every tool. Env override admits all at 0."""
    raw = os.environ.get("PORTAL5_TOOL_PRESELECT_MIN_DEFINITION_BYTES")
    if raw is not None and raw.strip():
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    tokens = _DEFAULT_CONTEXT_TOKENS
    if isinstance(context_limit, int) and not isinstance(context_limit, bool) and context_limit > 0:
        tokens = context_limit
    return int(tokens * _CATALOG_CONTEXT_FRACTION * _BYTES_PER_TOKEN)


def catalog_below_threshold(definition_bytes: int, context_limit: int | None = None) -> bool:
    """True when the offered definitions are too small to be worth narrowing."""
    return definition_bytes < definition_bytes_threshold(context_limit)


def is_preselect_enabled(workspace_id: str, workspace_config: dict[str, Any]) -> bool:
    """True only when both the global flag AND the workspace opt-in are set,
    AND the workspace hasn't been runtime auto-disabled (§5.2)."""
    if not global_preselect_enabled():
        return False
    tools = workspace_config.get("tools", [])
    resolved = resolve_workspace_config(workspace_config, len(tools))
    if resolved is None:
        return False

    from portal.platform.inference.tool_preselect.state import is_auto_disabled

    return not is_auto_disabled(workspace_id)
