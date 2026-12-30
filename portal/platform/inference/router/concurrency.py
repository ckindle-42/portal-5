"""Request-concurrency machinery — semaphores, limits, and RequestSlot.

Owns the four semaphores (global request, per-workspace, per-API-key, per-user)
and :class:`RequestSlot`, which provides single-owner lifecycle for all of them
within one request.

Mutable singletons (``_request_semaphore``, ``_workspace_semaphores``,
``_api_key_semaphores``, ``_user_semaphores``) live here and are never
facade-re-exported from ``router_pipe.py``; ``lifespan`` sets
``_request_semaphore`` directly on this module.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import HTTPException

logger = logging.getLogger(__name__)

# ── Limits ────────────────────────────────────────────────────────────────────

_MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT_REQUESTS", "20"))

# Memory gate — updated by BackendRegistry.health_check_all() every ~30s.
# acquire_global() rejects requests before the semaphore when memory is critical,
# preventing work from being queued that would OOM mid-stream.
# Primary source: host headroom from the load guard (oMLX's live ceiling minus
# its resident memory, plus idle Ollama residents). MEMORY_GATE_PCT is the
# vm_stat used% and only applies where vm_stat exists (a natively run pipeline).
# Unmeasurable (None) fails open.
_MEMORY_GATE_THRESHOLD = float(os.environ.get("MEMORY_GATE_PCT", "90.0"))
_MEMORY_GATE_MIN_FREE_GB = float(os.environ.get("MEMORY_GATE_MIN_FREE_GB", "1.5"))
_last_memory_pct: float = 0.0  # pushed here by cluster_backends.py health cycle
_last_free_gb: float | None = None  # ditto; None = headroom not measurable

try:
    _SEMAPHORE_TIMEOUT = float(os.environ.get("SEMAPHORE_TIMEOUT_MS", "50")) / 1000.0
except ValueError:
    _SEMAPHORE_TIMEOUT = 0.050
    logger.warning("Invalid SEMAPHORE_TIMEOUT_MS value — must be a number. Using default: 50ms")

# ── Module-level mutable singletons (set by lifespan) ────────────────────────

_request_semaphore: asyncio.Semaphore | None = None

_workspace_semaphores: dict[str, asyncio.Semaphore] = {}
_workspace_sem_lock = asyncio.Lock()
_api_key_semaphores: dict[str, asyncio.Semaphore] = {}
_api_key_sem_lock = asyncio.Lock()
_user_semaphores: dict[str, asyncio.Semaphore] = {}
_user_sem_lock = asyncio.Lock()


# ── Per-workspace semaphore helpers ───────────────────────────────────────────


def _get_workspace_concurrency_limit(workspace_id: str) -> int:
    """Resolve the per-workspace concurrent-request cap.

    Override chain (highest priority first): ``WORKSPACE_CONCURRENCY_<ID>`` env
    var (kebab-case id → UPPER_SNAKE), then the workspace's ``max_concurrent``
    field, then ``PORTAL5_DEFAULT_WORKSPACE_CONCURRENCY`` or the fallback 5
    (25% of the default global cap of 20). Bursts beyond the cap return HTTP
    429 and increment ``portal5_workspace_semaphore_busy_total``.

    Args:
        workspace_id: Workspace id from the request (kebab case).

    Returns:
        Concurrent-request cap, ≥ 1.
    """
    from portal.platform.inference.router.workspaces import WORKSPACES

    env_key = f"WORKSPACE_CONCURRENCY_{workspace_id.upper().replace('-', '_')}"
    if env_key in os.environ:
        return int(os.environ[env_key])
    ws = WORKSPACES.get(workspace_id, {})
    max_concurrent = ws.get("max_concurrent")
    if isinstance(max_concurrent, int):
        return max_concurrent
    return int(os.environ.get("PORTAL5_DEFAULT_WORKSPACE_CONCURRENCY", "5"))


async def _acquire_workspace_sem(workspace_id: str) -> asyncio.Semaphore:
    """Return the workspace's semaphore, creating it on first access.

    Lazy creation: the first request builds ``asyncio.Semaphore(limit)`` from
    ``_get_workspace_concurrency_limit`` and caches it. Race-safe via
    ``_workspace_sem_lock`` — without it, two concurrent creations would double
    the effective cap. Semaphores live for the process lifetime (no eviction; a
    removed workspace leaves a stranded, never-used semaphore).

    Args:
        workspace_id: The workspace key. Unknown ids still get a semaphore
            sized by the default cap.

    Returns:
        The workspace's ``asyncio.Semaphore``. Caller acquires it with
        ``asyncio.wait_for`` and handles timeout as HTTP 429.
    """
    from portal.platform.inference.router.workspaces import WORKSPACES

    async with _workspace_sem_lock:
        sem_key = workspace_id if workspace_id in WORKSPACES else "_unknown"
        sem = _workspace_semaphores.get(sem_key)
        if sem is None:
            limit = _get_workspace_concurrency_limit(workspace_id)
            sem = asyncio.Semaphore(limit)
            _workspace_semaphores[sem_key] = sem
            logger.info("Workspace semaphore created: %s limit=%d", sem_key, limit)
        return sem


# ── Per-API-key semaphore helpers ─────────────────────────────────────────────


def _api_key_limit(key_hash: str) -> int:
    """Resolve the per-API-key concurrent-request cap.

    Override chain: ``API_KEY_CONCURRENCY_<PREFIX>`` env var (prefix = first 8
    hex chars of the key's SHA-256, uppercased — never the raw key, so env vars
    don't leak secrets), then ``PORTAL5_DEFAULT_API_KEY_CONCURRENCY`` or the
    fallback 10 (twice the workspace cap, so a service account can fan out
    across workspaces without hitting the per-key limit first).

    Args:
        key_hash: Full SHA-256 hex digest of the API key; only the first 8
            chars are used for the env-var key.

    Returns:
        Concurrent-request cap for this API key, ≥ 1.
    """
    prefix = key_hash[:8]
    env_key = f"API_KEY_CONCURRENCY_{prefix.upper()}"
    if env_key in os.environ:
        return int(os.environ[env_key])
    return int(os.environ.get("PORTAL5_DEFAULT_API_KEY_CONCURRENCY", "10"))


async def _acquire_api_key_sem(api_key: str) -> asyncio.Semaphore | None:
    """Return the per-API-key semaphore, creating it on first access.

    Keyed by SHA-256 of the API key so raw credentials never sit in memory as
    dict keys. ``hashlib`` is imported lazily so keyless tests don't pay the
    import cost. Returns ``None`` for an empty ``api_key`` (single-user
    deployments, malformed-auth edge cases). Race-safe via ``_api_key_sem_lock``.

    Args:
        api_key: Raw API key from the ``Authorization`` header (Bearer token,
            prefix stripped). Empty string yields ``None``.

    Returns:
        The per-key ``asyncio.Semaphore``, or ``None`` for empty input.
    """
    if not api_key:
        return None
    import hashlib

    key_hash = hashlib.sha256(api_key.encode()).hexdigest()
    async with _api_key_sem_lock:
        sem = _api_key_semaphores.get(key_hash)
        if sem is None:
            limit = _api_key_limit(key_hash)
            sem = asyncio.Semaphore(limit)
            _api_key_semaphores[key_hash] = sem
        return sem


# ── Per-Open-WebUI-user semaphore helpers (P5-ROAD-031 fairness) ──────────────


def _user_limit(user_hash: str) -> int:
    """Per-user concurrent-request cap; ``USER_CONCURRENCY_<PREFIX>`` then the default 5, ``<= 0`` off."""
    prefix = user_hash[:8]
    env_key = f"USER_CONCURRENCY_{prefix.upper()}"
    if env_key in os.environ:
        return int(os.environ[env_key])
    return int(os.environ.get("PORTAL5_DEFAULT_USER_CONCURRENCY", "5"))


async def _acquire_user_sem(user_id: str) -> asyncio.Semaphore | None:
    """The user's semaphore keyed by SHA-256 of the forwarded id; ``None`` without one or when off."""
    if not user_id:
        return None
    user_hash = hashlib.sha256(user_id.encode()).hexdigest()
    limit = _user_limit(user_hash)
    if limit <= 0:
        return None
    async with _user_sem_lock:
        sem = _user_semaphores.get(user_hash)
        if sem is None:
            sem = asyncio.Semaphore(limit)
            _user_semaphores[user_hash] = sem
            logger.info("User semaphore created: %s limit=%d", user_hash[:8], limit)
        return sem


# ── RequestSlot ───────────────────────────────────────────────────────────────


class RequestSlot:
    """Owns the request semaphores and the concurrent-requests gauge for one request.

    Acquisition is staged (global → api-key → user → workspace → mark_active)
    because the workspace is unknown until routing resolves. Release is one
    idempotent method: reverse-order semaphore release + gauge dec if held.
    """

    def __init__(self) -> None:
        self._held: list[asyncio.Semaphore] = []
        self._chat_lease: Any | None = None
        self._gauge_held = False
        self._workspace = ""
        self._detached = False
        self._released = False

    async def acquire_global(self) -> None:
        """Acquire the global request semaphore.

        Raises:
            HTTPException 503: memory critical, semaphore not initialised, or timeout.
        """
        if _last_free_gb is not None and _last_free_gb < _MEMORY_GATE_MIN_FREE_GB:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Host memory headroom {_last_free_gb:.1f} GiB is below "
                    f"{_MEMORY_GATE_MIN_FREE_GB:.1f} GiB — please retry in a moment."
                ),
                headers={"Retry-After": "30"},
            )
        if _last_memory_pct >= _MEMORY_GATE_THRESHOLD:
            raise HTTPException(
                status_code=503,
                detail=f"Server memory critical ({_last_memory_pct:.0f}%) — please retry in a moment.",
                headers={"Retry-After": "30"},
            )
        if _request_semaphore is None:
            raise HTTPException(status_code=503, detail="Request semaphore not initialised")
        try:
            await asyncio.wait_for(_request_semaphore.acquire(), timeout=_SEMAPHORE_TIMEOUT)
        except TimeoutError:
            raise HTTPException(
                status_code=503,
                detail="Server busy — too many concurrent requests. Please retry.",
                headers={"Retry-After": "5"},
            ) from None
        self._held.append(_request_semaphore)

    async def acquire_api_key(self, raw_key: str) -> None:
        """Acquire the per-API-key semaphore (no-op for empty key).

        Raises:
            HTTPException 429: timeout.
        """
        sem = await _acquire_api_key_sem(raw_key)
        if sem is None:
            return
        try:
            await asyncio.wait_for(sem.acquire(), timeout=_SEMAPHORE_TIMEOUT)
        except TimeoutError:
            raise HTTPException(
                status_code=429,
                detail="API key at concurrency limit. Please retry.",
                headers={"Retry-After": "5"},
            ) from None
        self._held.append(sem)

    async def acquire_user(self, user_id: str) -> None:
        """Acquire the per-user semaphore; no-op without a forwarded id."""
        from portal.platform.inference.router.metrics import _user_semaphore_busy_total

        sem = await _acquire_user_sem(user_id)
        if sem is None:
            return
        try:
            await asyncio.wait_for(sem.acquire(), timeout=_SEMAPHORE_TIMEOUT)
        except TimeoutError:
            _user_semaphore_busy_total.inc()
            raise HTTPException(
                status_code=429,
                detail="Too many requests in flight for this user. Please retry.",
                headers={"Retry-After": "5"},
            ) from None
        self._held.append(sem)

    def hold_chat_lease(self) -> None:
        """Hold the shared chat-turn lease (idempotent) for this slot's lifetime."""
        if self._chat_lease is not None:
            return
        from portal.platform.inference.router.parallel_seat import hold_chat_turn

        self._chat_lease = hold_chat_turn()

    async def _wait_for_chat_priority(
        self,
        workspace_id: str,
        disconnected: Callable[[], Awaitable[bool]] | None,
    ) -> None:
        """Hold a background workspace's next turn while a person's chat turn is active."""
        from portal.platform.inference.config import is_job_workspace
        from portal.platform.inference.router.parallel_seat import (
            CHAT_PRIORITY_WAIT_S,
            chat_tool_active,
            chat_turn_active,
        )

        if not is_job_workspace(workspace_id):
            return
        if not chat_turn_active() or chat_tool_active():
            return
        logger.info(
            "chat priority: holding background workspace %s while a chat turn is active",
            workspace_id,
        )
        # A parked request must not occupy the shared slots the chat turn needs.
        parked, self._held = self._held, []
        for sem in reversed(parked):
            sem.release()
        await self._wait_while_chatting(
            workspace_id, disconnected, CHAT_PRIORITY_WAIT_S, chat_turn_active, chat_tool_active
        )
        # Narrowest cap first, so a request waiting on its own cap never holds a global slot.
        for sem in reversed(parked):
            while True:
                try:
                    await asyncio.wait_for(sem.acquire(), timeout=_SEMAPHORE_TIMEOUT)
                    break
                except TimeoutError:
                    if disconnected is not None and await disconnected():
                        raise HTTPException(status_code=499, detail="Client disconnected") from None
            self._held.append(sem)

    @staticmethod
    async def _wait_while_chatting(
        workspace_id: str,
        disconnected: Callable[[], Awaitable[bool]] | None,
        limit_s: float,
        chat_turn_active: Callable[[], bool],
        chat_tool_active: Callable[[], bool],
    ) -> None:
        started = time.monotonic()
        deadline = started + max(0.0, limit_s)
        while chat_turn_active() and not chat_tool_active():
            if disconnected is not None and await disconnected():
                raise HTTPException(status_code=499, detail="Client disconnected")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning(
                    "chat priority: %s waited %.1fs with a chat turn active; proceeding",
                    workspace_id,
                    time.monotonic() - started,
                )
                return
            await asyncio.sleep(min(0.25, remaining))

    async def acquire_workspace(
        self,
        workspace_id: str,
        *,
        chat: bool = False,
        disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        """Acquire the per-workspace semaphore.

        Raises:
            HTTPException 429: timeout.
        """
        from portal.platform.inference.load_guard import load_wait_s
        from portal.platform.inference.router.metrics import _workspace_semaphore_busy_total
        from portal.platform.inference.router.parallel_seat import YIELD

        if chat:
            self.hold_chat_lease()
        else:
            await self._wait_for_chat_priority(workspace_id, disconnected)
        if YIELD.holding(workspace_id):
            await YIELD.wait(workspace_id, load_wait_s())
        sem = await _acquire_workspace_sem(workspace_id)
        try:
            await asyncio.wait_for(sem.acquire(), timeout=_SEMAPHORE_TIMEOUT)
        except TimeoutError:
            if _workspace_semaphore_busy_total is not None:
                _workspace_semaphore_busy_total.labels(workspace=workspace_id).inc()
            raise HTTPException(
                status_code=429,
                detail=f"Workspace '{workspace_id}' at concurrency limit. Try again shortly.",
                headers={"Retry-After": "5"},
            ) from None
        self._held.append(sem)
        self._workspace = workspace_id

    def mark_active(self) -> None:
        """Increment the concurrent-requests gauge, update peak tracking, start the energy interval."""
        import portal.platform.inference.router.energy as _energy_mod
        import portal.platform.inference.router.metrics as _metrics_mod
        import portal.platform.inference.router.state as _state_mod

        _metrics_mod._concurrent_requests.inc()
        self._gauge_held = True
        _energy_mod.begin(id(self), self._workspace)
        _state_mod._peak_concurrent = max(
            _state_mod._peak_concurrent,
            int(_metrics_mod._concurrent_requests._value.get()),
        )

    def detach(self) -> RequestSlot:
        """Transfer ownership to a streaming generator; return self for chaining."""
        self._detached = True
        return self

    def release(self) -> None:
        """Release all held semaphores in reverse order; dec gauge if held. Idempotent."""
        if not self._released:
            self._released = True
            import portal.platform.inference.router.energy as _energy_mod
            import portal.platform.inference.router.metrics as _metrics_mod

            if self._gauge_held:
                _energy_mod.end(id(self))
                _metrics_mod._concurrent_requests.dec()
                self._gauge_held = False
            for sem in reversed(self._held):
                sem.release()
            self._held.clear()
        self._release_chat_lease()

    def release_for_nested(self) -> None:
        """Free semaphores for a nested internal call but keep the chat-turn lease."""
        if self._released:
            return
        self._released = True
        import portal.platform.inference.router.energy as _energy_mod
        import portal.platform.inference.router.metrics as _metrics_mod

        if self._gauge_held:
            _energy_mod.end(id(self))
            _metrics_mod._concurrent_requests.dec()
            self._gauge_held = False
        for sem in reversed(self._held):
            sem.release()
        self._held.clear()

    def _release_chat_lease(self) -> None:
        if self._chat_lease is None:
            return
        from portal.platform.inference.router.parallel_seat import release_priority_lock

        release_priority_lock(self._chat_lease)
        self._chat_lease = None

    def release_if_attached(self) -> None:
        """No-op when detached; otherwise release. Called from handler finally."""
        if not self._detached:
            self.release()

    async def reacquire(self, raw_key: str, user_id: str, workspace_id: str) -> None:
        """Restore this request's slots after a nested internal call."""
        if not self._released or self._held:
            raise RuntimeError("request slots can only be reacquired after release")
        self._released = False
        try:
            await self.acquire_global()
            await self.acquire_api_key(raw_key)
            await self.acquire_user(user_id)
            await self.acquire_workspace(workspace_id)
            self.mark_active()
        except BaseException:
            self.release()
            raise
