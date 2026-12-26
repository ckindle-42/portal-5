"""Backend introspection seam — timeout disambiguation across engine types.

When a streaming/non-streaming request times out, the router needs to know
whether the backend is *busy* (model still generating → tell the user to
retry) or *down* (no model loaded → record an error and cascade to the next
candidate). Ollama answers this precisely with ``/api/ps`` (a loaded model
mid-generation is listed); other engines need their own probe.

This module is the single place that knows which probe applies to which
backend ``type`` — the streaming/non-streaming paths call
``model_still_running`` instead of hardcoding ``/api/ps`` (P5-FUT-013
Phase 1: Ollama uses ``/api/ps`` and oMLX uses its authenticated
``/v1/models/status`` endpoint).
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

import httpx

from portal.platform.inference.model_names import model_key
from portal.platform.inference.omlx_auth import OmlxKeyAuth

logger = logging.getLogger(__name__)


async def model_still_running(backend_url: str, timeout_s: float = 5.0) -> bool:
    """Return True when the backend at ``backend_url`` should be treated as
    busy (request timed out but generation is likely still in progress),
    False when it should be treated as down/dead.

    ``backend_url`` is the full chat URL used for the request; the base is
    derived by stripping at ``/v1/`` exactly as the legacy call sites did.
    The backend ``type`` is resolved from the registry singleton (set by
    ``lifespan``) so call sites don't have to thread it through the
    streaming signatures; unknown URLs fall back to the legacy Ollama
    probe, preserving pre-seam behavior for every existing path.
    """
    base = backend_url.split("/v1/")[0]
    if _backend_type_for_url(base) == "omlx":
        return await _omlx_model_loaded(base, timeout_s)
    # Ollama and every other type keep the legacy /api/ps semantics.
    return await _ollama_model_loaded(base, timeout_s)


async def turn_engine_alive(backend_url: str, model: str, timeout_s: float = 5.0) -> bool:
    """Whether the engine at ``backend_url`` still holds this turn's request.

    Asked once per request_timeout of wire silence before the turn deadline
    declares a stall: both engines suppress buffered tool-call markup from
    the stream (Ollama's chat tool parser and oMLX's ToolCallStreamFilter
    emit the call only when the envelope completes), so a long tool-call
    generation is zero bytes on the wire and silence alone cannot tell
    generating from dead.

    * oMLX: ``/api/status`` counts ``active_requests`` + ``waiting_requests``;
      this turn holds a load-guard lease on that engine, so any engine-side
      count is engine work (its collector reaper drops dead requests within
      seconds). Zero means the engine no longer holds anything of ours.
    * Ollama: ``/api/ps`` exposes no active-request count (v0.40.18 — resident
      models with ExpiresAt only), so the serving model still resident is the
      only observable "engine holds it" signal: the scheduler unlists a model
      that crashed or was unloaded.

    A probe that fails to answer is not liveness — False.
    """
    base = backend_url.split("/v1/")[0]
    if _backend_type_for_url(base) == "omlx":
        return await _omlx_engine_active(base, timeout_s)
    return await _ollama_model_resident(base, model, timeout_s)


async def _omlx_engine_active(base_url: str, timeout_s: float) -> bool:
    """True while oMLX reports any active or waiting request (authenticated)."""
    try:
        async with httpx.AsyncClient(timeout=timeout_s, auth=OmlxKeyAuth()) as client:
            resp = await client.get(f"{base_url}/api/status")
            if resp.status_code != 200:
                return False
            status = resp.json()
    except Exception:
        return False
    if not isinstance(status, dict):
        return False
    return bool(int(status.get("active_requests") or 0) + int(status.get("waiting_requests") or 0))


async def _ollama_model_resident(base_url: str, model: str, timeout_s: float) -> bool:
    """True while /api/ps still lists ``model`` (same match rule as the guard)."""
    key = model_key(model)
    if not key:
        return False
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.get(f"{base_url}/api/ps")
            if resp.status_code != 200:
                return False
            models = resp.json().get("models") or []
    except Exception:
        return False
    return any(
        isinstance(entry, dict)
        and model_key(str(entry.get("name") or entry.get("model") or "")) == key
        for entry in models
    )


def _backend_type_for_url(base_url: str) -> str:
    """Resolve a backend base URL to its registry ``type`` ("ollama" default).

    Uses the same lifespan-set registry singleton that
    ``validation._model_supports_tools`` already relies on. Matching by URL
    keeps the seam out of the streaming function signatures.
    """
    try:
        from portal.platform.inference.router import validation

        reg = validation.registry
        if reg is not None:
            needle = base_url.rstrip("/")
            for b in reg.list_backends():
                base = b.url.rstrip("/")
                # Exact base URL, or a request URL under it (the tool loop passes the chat path).
                if needle == base or needle.startswith(base + "/"):
                    return b.type
    except Exception:
        pass
    return "ollama"


async def _ollama_model_loaded(base_url: str, timeout_s: float) -> bool:
    """Legacy probe: True when /api/ps still lists a model after the timeout."""
    try:
        from portal.platform.inference.router.monitor import (
            wait_for_model_loaded as _wfml,
        )

        return await _wfml(timeout_s=timeout_s, poll_s=timeout_s, ollama_url=base_url)
    except Exception:
        return False


async def loaded_models(timeout_s: float = 2.0) -> set[str]:
    """Model names resident on the healthy engines right now — a request for one needs no load."""
    from portal.platform.inference.router import validation

    reg = validation.registry
    if reg is None:
        return set()

    async def _resident(client: httpx.AsyncClient, backend: Any) -> set[str]:
        base = backend.url.rstrip("/")
        if backend.type == "omlx":
            status = (await client.get(f"{base}/v1/models/status", auth=OmlxKeyAuth())).json()
            return {str(m.get("id")) for m in status.get("models") or [] if m.get("loaded")}
        ps = (await client.get(f"{base}/api/ps")).json().get("models") or []
        return {str(m.get("name")) for m in ps if m.get("name")}

    names: set[str] = set()
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        results = await asyncio.gather(
            *(_resident(client, backend) for backend in reg.list_healthy_backends()),
            return_exceptions=True,
        )
    for result in results:
        if isinstance(result, set):
            names |= result
        else:
            logger.debug("could not list resident models: %s", result)
    return names


async def _omlx_model_loaded(base_url: str, timeout_s: float) -> bool:
    """Use oMLX's authenticated status endpoint to find a resident model."""
    try:
        async with httpx.AsyncClient(timeout=timeout_s, auth=OmlxKeyAuth()) as client:
            resp = await client.get(f"{base_url}/v1/models/status")
            if resp.status_code != 200:
                return False
            return any(
                isinstance(model, dict) and model.get("loaded")
                for model in (resp.json().get("models") or [])
            )
    except Exception:
        return False


async def refresh_omlx_cache_metrics(timeout_s: float = 2.0) -> dict[str, float] | None:
    """Probe oMLX /api/status and publish session prefix-cache gauges; never raises."""
    try:
        from portal.platform.inference.router import validation
        from portal.platform.inference.router.metrics import record_omlx_cache_status

        reg = validation.registry
        if reg is None:
            return None
        seen: set[str] = set()
        target_base: str | None = None
        for backend in reg.list_healthy_backends():
            if backend.type != "omlx":
                continue
            base = backend.url.rstrip("/")
            if base in seen:
                continue
            seen.add(base)
            target_base = base
            break
        if target_base is None:
            return None
        async with httpx.AsyncClient(timeout=timeout_s, auth=OmlxKeyAuth()) as client:
            resp = await client.get(f"{target_base}/api/status")
            if resp.status_code != 200:
                return None
            status = resp.json()
        if not isinstance(status, dict):
            return None
        cached = float(status.get("total_cached_tokens") or 0)
        prompt = float(status.get("total_prompt_tokens") or 0)
        efficiency = float(status.get("cache_efficiency") or 0)
        record_omlx_cache_status(cached, prompt, efficiency)
        return {
            "total_cached_tokens": cached,
            "total_prompt_tokens": prompt,
            "cache_efficiency": efficiency,
        }
    except Exception:
        return None


def _freeable(names: list[str], router_model: str) -> list[str]:
    """Idle Ollama residents that may be unloaded for oMLX, bench/eval lanes first: not the router, not busy with a
    request in any worker, and not keeper-protected — a failover shield only orders
    eviction last, it never holds memory a request needs (2026-11-26). Protection is
    keyed by engine, so an oMLX failover protection never shields an Ollama model."""
    from portal.platform.inference import load_guard

    guard = load_guard.GUARD
    out: list[str] = []
    for name in names:
        if model_key(name) == model_key(router_model):
            continue
        if guard is not None and (
            model_key(name) in guard.resident_tags()
            or guard.active(load_guard.OLLAMA, name)
            or model_key(name) in guard.keeper_protected(load_guard.OLLAMA)
        ):
            continue
        out.append(name)
    if guard is None:
        return out
    return sorted(
        out,
        key=lambda name: (
            guard.eviction_class(load_guard.OLLAMA, name),
            guard.last_served(load_guard.OLLAMA, name),
        ),
    )


async def free_ollama_for_omlx(wait_s: float = 15.0) -> list[str]:
    """Unload Ollama's resident models (the intent router excepted); return their names.

    oMLX sizes its prefill ceiling from free memory and cannot reclaim what
    Ollama holds, so a model Ollama is still keeping warm (default 5 min) makes
    oMLX's memory guard reject a long prompt that would otherwise fit — and the
    request then cascades to the slower engine. Called only after such a
    rejection, so the cost (a reload if the user returns to that model) is paid
    only when the alternative is the fallback. The router model stays: it is
    small, pinned on purpose and evicting it breaks auto-routing, and so does the
    platform embedder's tag; a router Ollama dropped on its own for a big load is
    re-pinned by that load (``load_guard._repin_resident_tags``).
    """
    from portal.platform.inference.router import validation
    from portal.platform.inference.router.routing import _LLM_ROUTER_MODEL

    reg = validation.registry
    if reg is None:
        return []
    urls = {b.url.rstrip("/") for b in reg.list_backends() if b.type == "ollama"}
    freed: list[str] = []
    async with httpx.AsyncClient(timeout=10.0) as client:
        for url in sorted(urls):
            try:
                ps = (await client.get(f"{url}/api/ps")).json().get("models", [])
                names = _freeable([m["name"] for m in ps], _LLM_ROUTER_MODEL)
                for name in names:
                    await client.post(f"{url}/api/generate", json={"model": name, "keep_alive": 0})
                deadline = time.monotonic() + wait_s
                while names and time.monotonic() < deadline:
                    ps = (await client.get(f"{url}/api/ps")).json().get("models", [])
                    if not {m["name"] for m in ps} & set(names):
                        break
                    await asyncio.sleep(0.5)
                freed.extend(names)
                if names:
                    _note_cross_engine_free(url, names)
            except Exception as exc:
                logger.warning("Could not free Ollama memory at %s: %s", url, exc)
    return freed


def _note_cross_engine_free(url: str, names: list[str]) -> None:
    """Record in this turn's trace that oMLX's room came out of Ollama's residents."""
    try:
        from portal.platform.inference.router.trace import note as trace_note

        trace_note(cross_engine_free={"engine": "ollama", "url": url, "models": list(names)})
    except Exception:  # noqa: BLE001 — tracing never changes an outcome
        pass


#: Prompts at or above this size free Ollama's idle models before an oMLX
#: dispatch. The two engines share one unified-memory pool and oMLX cannot
#: reclaim what Ollama holds: measured 2026-10-06, an idle Ollama 35B shrank
#: oMLX's prefill ceiling to ~21 GB, so a ~24K-token prompt was rejected and a
#: ~38K one was admitted, then killed mid-prefill by the process-memory
#: enforcer — an error the client has already started receiving, so it cannot
#: be retried. Short prompts leave Ollama's models alone.
_FREE_OLLAMA_ABOVE_TOKENS = int(os.environ.get("OMLX_FREE_OLLAMA_ABOVE_TOKENS", "12000"))


def _approx_prompt_tokens(body: dict[str, Any]) -> int:
    """Cheap token estimate (about 3.5 characters per token, erring high)."""
    chars = 0
    for msg in body.get("messages") or []:
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, str):
            chars += len(content)
        elif isinstance(content, list):
            chars += sum(len(p.get("text", "")) for p in content if isinstance(p, dict))
    return int(chars / 3.5)


async def make_room_for_omlx(backend: Any, body: dict[str, Any]) -> list[str]:
    """Free Ollama's idle models before a large prompt goes to oMLX; return what was freed."""
    if getattr(backend, "type", "") != "omlx":
        return []
    if _approx_prompt_tokens(body) < _FREE_OLLAMA_ABOVE_TOKENS:
        return []
    freed = await free_ollama_for_omlx()
    if freed:
        logger.info("Freed Ollama %s ahead of a large oMLX prompt", freed)
    return freed
