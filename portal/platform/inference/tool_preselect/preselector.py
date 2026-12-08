"""Tool preselector — public interface (§3.3) and real logic (§4.2).

Public contract: ``preselect()`` never raises. Every error path falls
back to the full ``effective_tools`` set with an outcome reason —
this is the invariant that guarantees the feature can never regress
worse than "off": in the worst case it's a no-op plus a few ms.
Overflow recovery is the caller's exception: a prompt that already cannot fit
is narrowed deterministically from the outcome instead of keeping everything.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

from portal.platform.inference.tool_preselect.config import (
    default_k,
    preselect_model,
    resolve_workspace_config,
)
from portal.platform.inference.tool_preselect.parser import (
    indices_to_tool_names,
    parse_ranked_indices,
)
from portal.platform.inference.tool_preselect.prompts import build_prompt

logger = logging.getLogger(__name__)

_TIMEOUT_S = float(os.environ.get("PORTAL5_TOOL_PRESELECT_TIMEOUT_S", "2.0"))
# Live 2026-12-08: the cold ranking call burned the full 2.0 s, the warm one answered in 1.13 s.
_COLD_TIMEOUT_S = float(os.environ.get("PORTAL5_TOOL_PRESELECT_COLD_TIMEOUT_S", "8.0"))
_KEEP_ALIVE = "5m"
_MAX_TOKENS = 200
# Caps the warmed runner's reserved KV-cache. Without this, Ollama defaults
# to the model's full context window x OLLAMA_NUM_PARALLEL slots, which can
# reserve tens of GiB and force the scheduler to evict other pinned models
# for the keep_alive window (see P5-ROUTER-EVICTION-001).
_NUM_CTX = 4096

_http_client: httpx.AsyncClient | None = None
_model_warm = False


def _client() -> httpx.AsyncClient:
    """Lazily-created shared client — connection reuse across calls.

    Self-contained (no lifespan wiring dependency) so preselect() is
    callable in isolation for the CLI probe and unit tests, per §4's
    "no pipeline integration yet" Phase 2 scope.
    """
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(max(_TIMEOUT_S, _COLD_TIMEOUT_S) + 1.0)
        )
    return _http_client


@dataclass
class PreselectOutcome:
    """Result metadata from one preselect() call.

    ``reason`` is one of the Prometheus outcome labels from §1.8:
    ok, fallback_timeout, fallback_lowconf, fallback_parse,
    fallback_empty, bypass_low_tools, bypass_disabled, bypass_small_catalog.

    ``ranked`` is the partial ranking the model did return, so a fallback in
    overflow recovery can still order the working set instead of keeping all.
    """

    reason: str
    latency_ms: int
    ranked: tuple[str, ...] = ()


def _recorded_preselect_response(model: str, response: httpx.Response) -> str:
    """Count one served preselector call and return its raw answer text."""
    from portal.platform.inference.router.power import (  # noqa: PLC0415
        INTERNAL_PRESELECT_WORKSPACE,
        _record_engine_call,
    )

    try:
        body = response.json()
    except Exception:
        body = {}
    _record_engine_call(model, INTERNAL_PRESELECT_WORKSPACE, body)
    return str(body.get("response", "")) if isinstance(body, dict) else ""


def _context_limit(workspace_config: dict[str, Any]) -> int | None:
    limit = workspace_config.get("context_limit")
    if isinstance(limit, bool) or not isinstance(limit, int):
        return None
    return limit


def _catalog_bypass_reason(
    effective_tools: set[str],
    workspace_config: dict[str, Any],
    definition_bytes: int | None,
) -> str | None:
    """Why this opted-in catalog must keep the full list, or None to rank it."""
    from portal.platform.inference.tool_preselect.config import catalog_below_threshold

    if len(effective_tools) <= 5:
        return "bypass_low_tools"
    if definition_bytes is None:
        from portal.platform.inference.router.workspaces import offered_tool_definition_bytes

        definition_bytes = offered_tool_definition_bytes(effective_tools)
    if catalog_below_threshold(definition_bytes, _context_limit(workspace_config)):
        return "bypass_small_catalog"
    return None


def _record_outcome(
    workspace_id: str,
    outcome: PreselectOutcome,
    tools_available: int,
    tools_selected: int,
) -> None:
    from portal.platform.inference.tool_preselect.metrics import record_preselect_call

    record_preselect_call(workspace_id, outcome, tools_available, tools_selected)


async def preselect(
    effective_tools: set[str],
    user_turn_content: str,
    workspace_id: str,
    workspace_config: dict[str, Any],
    ollama_url: str = "http://localhost:11434",
    definition_bytes: int | None = None,
    *,
    force: bool = False,
    required_tools: set[str] | None = None,
    tool_descriptions: dict[str, str] | None = None,
) -> tuple[set[str], PreselectOutcome]:
    """Narrow tools to a query subset. A small catalog, or any failure, keeps the full list."""
    start = time.monotonic()
    resolved = resolve_workspace_config(workspace_config, len(effective_tools))
    if resolved is None:
        reason: str | None = "bypass_disabled"
    elif not force:
        reason = _catalog_bypass_reason(effective_tools, workspace_config, definition_bytes)
    else:
        reason = None
    if reason is not None:
        outcome = PreselectOutcome(reason=reason, latency_ms=int((time.monotonic() - start) * 1000))
        _record_outcome(workspace_id, outcome, len(effective_tools), len(effective_tools))
        return effective_tools, outcome
    subset, outcome = await _preselect_ranked(
        effective_tools,
        user_turn_content,
        workspace_id,
        workspace_config,
        ollama_url,
        force=force,
        tool_descriptions=tool_descriptions,
    )
    subset |= (required_tools or set()) & effective_tools
    _record_outcome(workspace_id, outcome, len(effective_tools), len(subset))
    return subset, outcome


def _tool_descriptions(names: list[str], supplied: dict[str, str] | None = None) -> dict[str, str]:
    from portal.platform.inference.tool_registry import tool_registry

    descriptions: dict[str, str] = {}
    for name in names:
        tdef = tool_registry.get(name)
        descriptions[name] = tdef.description if tdef else (supplied or {}).get(name, "")
    return descriptions


def _ranking_payload(prompt: str) -> dict[str, Any]:
    return {
        "model": preselect_model(),
        "prompt": prompt,
        "stream": False,
        "keep_alive": _KEEP_ALIVE,
        "options": {
            "temperature": 0.0,
            "top_p": 1.0,
            "top_k": 1,
            "num_predict": _MAX_TOKENS,
            "num_ctx": _NUM_CTX,
        },
    }


async def _generate_ranking(ollama_url: str, payload: dict[str, Any]) -> str:
    global _model_warm

    async def _guarded_generate() -> httpx.Response:
        from portal.platform.inference import load_guard

        guard = load_guard.GUARD
        release = None
        end = None
        try:
            if guard is not None:
                release = await guard.admit(ollama_url, str(payload["model"]))
                end = guard.begin(load_guard.OLLAMA, str(payload["model"]))
            return await _client().post(f"{ollama_url}/api/generate", json=payload)
        finally:
            if end is not None:
                end()
            if release is not None:
                release()

    resp = await asyncio.wait_for(
        _guarded_generate(), timeout=_TIMEOUT_S if _model_warm else _COLD_TIMEOUT_S
    )
    _model_warm = True
    resp.raise_for_status()
    return _recorded_preselect_response(str(payload["model"]), resp)


def _ranked_subset(
    ranked_names: list[str],
    k: int,
    effective_tools: set[str],
    elapsed_ms: int,
) -> tuple[set[str], PreselectOutcome]:
    if len(ranked_names) < 1:
        return effective_tools, PreselectOutcome(reason="fallback_parse", latency_ms=elapsed_ms)
    if len(ranked_names) < max(1, k // 2):
        return effective_tools, PreselectOutcome(
            reason="fallback_lowconf", latency_ms=elapsed_ms, ranked=tuple(ranked_names)
        )
    return set(ranked_names[:k]), PreselectOutcome(reason="ok", latency_ms=elapsed_ms)


async def _preselect_ranked(
    effective_tools: set[str],
    user_turn_content: str,
    workspace_id: str,
    workspace_config: dict[str, Any],
    ollama_url: str = "http://localhost:11434",
    *,
    force: bool = False,
    tool_descriptions: dict[str, str] | None = None,
) -> tuple[set[str], PreselectOutcome]:
    """Rank an opted-in catalog. Any failure returns the full set."""
    start = time.monotonic()

    def _elapsed_ms() -> int:
        return int((time.monotonic() - start) * 1000)

    resolved = resolve_workspace_config(workspace_config, len(effective_tools))
    if resolved is None:
        return effective_tools, PreselectOutcome(reason="bypass_disabled", latency_ms=_elapsed_ms())
    if len(effective_tools) <= 5 and not force:
        return effective_tools, PreselectOutcome(
            reason="bypass_low_tools", latency_ms=_elapsed_ms()
        )
    try:
        names = sorted(effective_tools)
        k = resolved.k or default_k(len(effective_tools))
        if force and k < 1:
            k = 1
        prompt = build_prompt(
            user_turn_content, names, _tool_descriptions(names, tool_descriptions), k, 3
        )
        raw = await _generate_ranking(ollama_url, _ranking_payload(prompt))
        ranked = indices_to_tool_names(
            parse_ranked_indices(raw, valid_max=len(names)),
            names,
        )
        return _ranked_subset(ranked, k, effective_tools, _elapsed_ms())
    except (TimeoutError, httpx.TimeoutException):
        logger.debug("preselect timeout ws=%s", workspace_id)
        return effective_tools, PreselectOutcome(
            reason="fallback_timeout", latency_ms=_elapsed_ms()
        )
    except httpx.HTTPError as e:
        logger.debug("preselect backend unavailable ws=%s: %s", workspace_id, e)
        return effective_tools, PreselectOutcome(
            reason="fallback_timeout", latency_ms=_elapsed_ms()
        )
    except Exception as e:
        logger.debug("preselect unexpected error ws=%s: %s", workspace_id, e)
        return effective_tools, PreselectOutcome(reason="fallback_parse", latency_ms=_elapsed_ms())
