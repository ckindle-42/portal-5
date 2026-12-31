"""Tool registry — discovers model-facing tools from MCP servers and dispatches calls.

Maps ``tool_name → MCP server URL + JSON schema`` for every model-callable tool:
discovery (native MCP ``tools/list``), advertisement (serialize to the OpenAI
``tools:`` array), and dispatch (call the source server).

A module-level singleton ``tool_registry = ToolRegistry()`` is used by
``router_pipe.py``; discovery runs lazily on the first ``refresh()`` and on
demand via ``POST /admin/refresh-tools``.

``MCP_SERVERS`` is not the full fleet — internal infrastructure (browser :8923)
is excluded. Failure isolation is by design: one MCP's discovery
failure doesn't affect others, and ``dispatch`` returns error dicts rather than
raising so a tool failure can't break the SSE stream.

Knobs (env-overridable): ``TOOL_REGISTRY_REFRESH_S`` (3600s refresh interval),
``TOOL_REGISTRY_RETRY_S`` (30s while an MCP is undiscovered),
``TOOL_DISPATCH_TIMEOUT_S`` (300s response-idle timeout, overridable per-tool via
``ToolDefinition.custom_timeout_s``), ``TOOL_DISPATCH_MAX_TIMEOUT_S`` (upper
bound on per-tool ``portal5/timeout_s`` overrides, defaulting to
``portal.yaml`` ``tool_dispatch_max_timeout_s``), and per-server ``MCP_<NAME>_URL``.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

from portal.platform.inference.config import get_pipeline_mcp_servers, load_portal_config
from portal.platform.inference.mcp_http import MCPHTTPError, call_tool, list_tools, map_tool_result
from portal.platform.mcp_host.eval_scope import (
    ATTACHED_IMAGES,
    ATTACHED_UPLOADS,
    CHAT_ID,
    CHAT_ID_META_KEY,
    CONVERSATION_TURNS,
    EVAL_META_KEY,
    EVAL_SCOPE,
    HISTORY_META_KEY,
    IMAGES_META_KEY,
    REQUEST_ID_META_KEY,
    TOOL_TIMEOUT_META_KEY,
    UPLOADS_META_KEY,
    WORKSPACE_ID_META_KEY,
)
from portal.platform.mcp_host.logging_config import log_user_content

logger = logging.getLogger(__name__)


def _chat_tool_lease(workspace_id: str) -> Any | None:
    """Mark a person-facing turn's tool call so nested pipeline job calls run."""
    from portal.platform.inference.config import is_job_workspace
    from portal.platform.inference.router import no_answer
    from portal.platform.inference.router.parallel_seat import hold_chat_tool

    if no_answer.chat_ui() or (workspace_id and not is_job_workspace(workspace_id)):
        return hold_chat_tool()
    return None


# MCP server base URLs — derived from the portal.yaml fleet table; env vars
# MCP_<ID_UPPER>_URL override individual entries.
_PORTAL_CONFIG = load_portal_config()
MCP_SERVERS: dict[str, str] = get_pipeline_mcp_servers(_PORTAL_CONFIG)

TOOL_REGISTRY_REFRESH_S = float(os.environ.get("TOOL_REGISTRY_REFRESH_S", "3600"))
# While any MCP is undiscovered (a partial startup, e.g. memory not up yet), refresh on this
# shorter interval so the missing server is retried, not hidden for the full TTL.
TOOL_REGISTRY_RETRY_S = float(os.environ.get("TOOL_REGISTRY_RETRY_S", "30"))
TOOL_DISCOVERY_TIMEOUT_S = 5.0
TOOL_DISPATCH_TIMEOUT_S = float(os.environ.get("TOOL_DISPATCH_TIMEOUT_S", "300"))
TOOL_DISPATCH_MAX_TIMEOUT_S = float(
    os.environ.get("TOOL_DISPATCH_MAX_TIMEOUT_S", str(_PORTAL_CONFIG.tool_dispatch_max_timeout_s))
)

# Dispatches awaiting their MCP result, keyed by request correlation id. The
# turn deadline (router/handlers) extends while a dispatch for the request is
# in flight: a tool call is the pipeline working, not a stalled stream — a
# single chained CAD call can run minutes on an engine that holds nothing.
# Count, not a timestamp: one request may dispatch several tools at once.
_dispatches_in_flight: dict[str, int] = {}


def note_dispatch_started(request_id: str) -> None:
    if request_id:
        _dispatches_in_flight[request_id] = _dispatches_in_flight.get(request_id, 0) + 1


def note_dispatch_finished(request_id: str) -> None:
    remaining = _dispatches_in_flight.get(request_id, 0) - 1
    if remaining > 0:
        _dispatches_in_flight[request_id] = remaining
    else:
        _dispatches_in_flight.pop(request_id, None)


def dispatch_in_flight(request_id: str) -> bool:
    return request_id in _dispatches_in_flight


async def _fetch_tools(client: httpx.AsyncClient, base_url: str) -> list[dict[str, Any]] | None:
    """Fetch one server's native MCP tool list."""
    return await list_tools(client, base_url, TOOL_DISCOVERY_TIMEOUT_S)


def _native_scope_error(server_id: str) -> dict[str, str] | None:
    """Keep compliance evaluation calls fail-closed when no isolated server is set."""
    if server_id != "compliance" or EVAL_SCOPE.get() is None:
        return None
    if os.environ.get("MCP_COMPLIANCE_EVAL_URL", "").rstrip("/"):
        return None
    return {
        "error": "no compliance evaluation instance is configured "
        "(MCP_COMPLIANCE_EVAL_URL); a scoped call never reaches the operator's store"
    }


def _backoff_seconds(failures: int) -> float:
    """Backoff window in seconds for ``failures`` consecutive errors.

    Schedule: ``30, 120, 300, 900, 3600`` — capped at 1h.

    Args:
        failures: Consecutive-failure count, 1-indexed. Values < 1 return
            the first slot; values beyond the schedule clamp to 1h.

    Returns:
        Backoff window in seconds.
    """
    schedule = [30, 120, 300, 900, 3600]
    return float(schedule[min(failures - 1, len(schedule) - 1)])


def _argument_error(name: str, schema: Any, arguments: Any) -> dict[str, str] | None:
    """Error dict when arguments have unknown keys or omit required ones."""
    if not isinstance(schema, dict) or not isinstance(arguments, dict):
        return None
    properties = schema.get("properties")
    additional = schema.get("additionalProperties", False)
    allow_unknown = additional is True or isinstance(additional, dict)
    if isinstance(properties, dict) and not allow_unknown:
        unknown = sorted(set(arguments) - set(properties))
        if unknown:
            accepted = sorted(properties)
            return {
                "error": f"Tool '{name}' rejected the arguments",
                "detail": f"unexpected keyword argument(s) {unknown}; accepted: {accepted}",
            }
    required = schema.get("required")
    if isinstance(required, list):
        missing = [key for key in required if isinstance(key, str) and key not in arguments]
        if missing:
            return {
                "error": f"Tool '{name}' rejected the arguments",
                "detail": f"missing required argument(s) {missing}",
            }
    return None


def _bash_validation_view(tool_name: str, schema: Any, arguments: Any) -> Any:
    """execute_bash arguments as the advertised schema names them.

    The sandbox's REST manifest (what the model is shown, and `tool.parameters`) calls the
    script `command`; its MCP function takes `code`. Validate either spelling against the
    advertised name; `_alias_bash_command` then hands the server `code`."""
    if tool_name != "execute_bash" or not isinstance(arguments, dict):
        return arguments
    props = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(props, dict):
        return arguments
    view = dict(arguments)
    if "command" in props and "code" not in props and "code" in view:
        view.setdefault("command", view.pop("code"))
        view.pop("code", None)
    elif "code" in props and "command" not in props and "command" in view:
        view.setdefault("code", view.pop("command"))
        view.pop("command", None)
    return view


def _dispatch_validation_arguments(
    tool_name: str, arguments: dict[str, Any], trusted_internal: bool
) -> dict[str, Any]:
    """Hide code-owned compliance arguments from public-schema validation."""
    if (
        trusted_internal
        and tool_name == "compliance_ask"
        and (
            arguments.get("structured_judgment") is True
            or arguments.get("store") is False
            or arguments.get("evidence_blend") is True
        )
    ):
        return {
            key: value
            for key, value in arguments.items()
            if key not in {"store", "structured_judgment", "evidence_blend", "conversation_context"}
        }
    return arguments


def _alias_bash_command(tool_name: str, arguments: Any) -> Any:
    """Copy execute_bash `command` onto `code` and drop the alias key."""
    if tool_name != "execute_bash" or not isinstance(arguments, dict):
        return arguments
    if "command" not in arguments:
        return arguments
    aliased = dict(arguments)
    command = aliased.pop("command")
    if "code" not in aliased or aliased.get("code") in (None, ""):
        aliased["code"] = command
    return aliased


# isError text only: CallToolResult has no caller-vs-crash flag.
_CALLER_FAULT_MARKERS = (
    "validation error",
    "field required",
    "unexpected keyword argument",
    "extra inputs are not permitted",
    "input should be a valid",
    "unsupported extension",
    "unsupported mesh extension",
    "unsupported source type",
    "unsupported target",
)
_CALLER_JSONRPC = frozenset({-32700, -32600, -32601, -32602})


def _error_text(detail: Any) -> str:
    """Flatten a tool error body to the text the classifier matches."""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        parts = [detail.get("error"), detail.get("detail"), detail.get("message")]
        return " ".join(str(part) for part in parts if part)
    return "" if detail is None else str(detail)


def _reported_text(error: Any) -> str:
    """Text of the MCP body, not the pipeline's wrapper sentence."""
    if isinstance(error, dict) and error.get("detail") is not None:
        return _error_text(error.get("detail"))
    if isinstance(error, dict):
        return _error_text(error.get("error"))
    return _error_text(error)


def _caller_fault_text(text: str) -> bool:
    """True when the tool rejected the caller's arguments or file type."""
    low = text.lower()
    if any(marker in low for marker in _CALLER_FAULT_MARKERS):
        return True
    return "expected ." in low and "file" in low


def _is_mcp_crash_text(tool_name: str, text: str) -> bool:
    """True for the SDK crash line that withholds the exception text."""
    crash = f"Error executing tool {tool_name}"
    stripped = text.strip()
    return stripped == crash or stripped.startswith(f"{crash}: Error executing tool ")


def _tool_error_is_infra(tool_name: str, error: Any) -> bool:
    """True when an isError result is an MCP crash, not a caller mistake."""
    text = _reported_text(error)
    if _caller_fault_text(text):
        return False
    return _is_mcp_crash_text(tool_name, text)


def _http_failure_is_infra(exc: MCPHTTPError) -> bool:
    """Count 5xx and broken MCP replies. Skip caller JSON-RPC codes and 4xx."""
    if exc.code in _CALLER_JSONRPC:
        return False
    return not (exc.status_code is not None and 400 <= exc.status_code < 500)


def _penalize(tool: Any, now: float) -> None:
    """Record one infra failure and arm the per-tool backoff window."""
    tool.consecutive_failures += 1
    tool.healthy = False
    tool.next_retry_at = now + _backoff_seconds(tool.consecutive_failures)


def _finish_tool_error(tool: Any, mapped: Any, now: float) -> dict[str, Any]:
    """Return an isError payload, penalizing only an MCP crash."""
    if isinstance(mapped, dict) and "error" in mapped:
        error: dict[str, Any] = mapped
    else:
        error = {
            "error": f"Tool '{tool.name}' returned an MCP tool error",
            "detail": mapped,
        }
    if _tool_error_is_infra(tool.name, error):
        _penalize(tool, now)
    return error


def _tool_timeout(tdef: dict[str, Any]) -> float | None:
    timeout_s = tdef.get("timeout_s")
    meta = tdef.get("_meta")
    if timeout_s is None and isinstance(meta, dict):
        timeout_s = meta.get(TOOL_TIMEOUT_META_KEY)
    if isinstance(timeout_s, (int, float)) and not isinstance(timeout_s, bool):
        value = float(timeout_s)
        if math.isfinite(value) and value > 0:
            return min(value, TOOL_DISPATCH_MAX_TIMEOUT_S)
    return None


# Forward inline data:image attachments only to tools that edit or animate a source picture.
_IMAGE_METADATA_TOOLS = frozenset({"edit_image", "image_start", "video_start"})


def _native_call_metadata(
    request_id: str, workspace_id: str, *, include_images: bool = False
) -> dict[str, Any]:
    """Eval, request, workspace, upload, history, and chat metadata for one MCP call."""
    metadata: dict[str, Any] = {}
    scope = EVAL_SCOPE.get()
    if scope is not None:
        metadata[EVAL_META_KEY] = scope
    if request_id:
        metadata[REQUEST_ID_META_KEY] = request_id
    if workspace_id:
        metadata[WORKSPACE_ID_META_KEY] = workspace_id
    if uploads := ATTACHED_UPLOADS.get():
        metadata[UPLOADS_META_KEY] = list(uploads)
    if include_images and (images := ATTACHED_IMAGES.get()):
        metadata[IMAGES_META_KEY] = list(images)
    if turns := CONVERSATION_TURNS.get():
        metadata[HISTORY_META_KEY] = list(turns)
    if chat_id := CHAT_ID.get():
        metadata[CHAT_ID_META_KEY] = chat_id
    return metadata


def _effective_timeout_s(tool: ToolDefinition) -> float:
    """Return the per-tool response-idle timeout, bounded by the configured maximum."""
    custom = tool.custom_timeout_s
    if custom is not None and math.isfinite(custom) and custom > 0:
        return min(float(custom), TOOL_DISPATCH_MAX_TIMEOUT_S)
    return TOOL_DISPATCH_TIMEOUT_S


@dataclass
class ToolDefinition:
    """One discovered tool, with attached circuit-breaker state.

    Constructed by ``ToolRegistry.refresh`` from native MCP metadata.
    The first five fields describe the tool; the rest track dispatch history so
    the registry can apply backoff. State lives on this object so ``refresh``
    can preserve it with a field copy when a tool re-appears — without that, a
    flapping MCP would escape its penalty box every refresh.

    Attributes:
        name: Unique tool name; matches the key in ``ToolRegistry._tools``.
        description: Human-readable description fed verbatim to models via
            ``to_openai_tool``.
        parameters: OpenAI/JSON-Schema-shaped parameters object.
        server_id: Stable id of the source MCP (a key in ``MCP_SERVERS``).
        server_url: Base URL the tool is dispatched against.
        last_seen: Monotonic time of the last successful discovery.
        healthy: ``False`` after an infra failure. Re-set to ``True``
            on the next successful dispatch. Caller argument errors leave it.
        custom_timeout_s: Per-tool dispatch timeout from native MCP ``_meta``.
        next_retry_at: Epoch seconds. While ``healthy`` is False and
            ``time.time() < next_retry_at``, the tool is filtered out of
            ``get_openai_tools`` and ``dispatch`` returns an error
            without contacting the MCP.
        consecutive_failures: Drives the ``_backoff_seconds`` lookup.
    """

    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema
    server_id: str
    server_url: str
    last_seen: float = 0.0
    healthy: bool = True
    custom_timeout_s: float | None = None  # override TOOL_DISPATCH_TIMEOUT_S
    next_retry_at: float = 0.0  # epoch seconds; 0 = retry allowed immediately
    consecutive_failures: int = 0  # for exponential backoff calc
    output_schema: dict[str, Any] | None = None  # native MCP outputSchema, for result unwrapping

    def to_openai_tool(self) -> dict[str, Any]:
        """Render as one entry of an OpenAI-format ``tools`` array.

        Returns ``{"type": "function", "function": {...}}`` with only the
        model-facing fields (``name``, ``description``, ``parameters``);
        circuit-breaker state is dropped.
        """
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    """Discovers tools from MCP servers and dispatches calls to them.

    Singleton by convention — the module-level ``tool_registry`` instance is the
    only one used by ``router_pipe.py``.

    Concurrency: ``_refresh_lock`` serializes ``refresh()`` so a manual refresh
    racing a lazy refresh can't lose circuit-breaker state. One shared
    ``httpx.AsyncClient`` (lazily created in ``_client``) serves discovery and
    dispatch; close it via ``close()`` on shutdown.

    Failure isolation: one MCP's discovery failure doesn't affect others
    (``asyncio.gather(..., return_exceptions=True)``); dispatch never raises —
    every failure path returns an error dict so the SSE stream feeding the model
    survives.
    """

    def __init__(self) -> None:
        """Initialize an empty registry; no network calls.

        Side-effect-free construction — the first ``refresh()`` discovers
        tools — makes the import-time ``tool_registry = ToolRegistry()`` safe in
        tests and CI where MCP servers may not be reachable.
        """
        self._tools: dict[str, ToolDefinition] = {}
        self._last_refresh: float = 0.0
        self._partial: bool = False  # last refresh had a server that failed discovery
        self._last_miss_refresh: float = 0.0  # last dispatch-miss forced refresh
        self._refresh_lock = asyncio.Lock()
        self._http: httpx.AsyncClient | None = None

    async def _client(self) -> httpx.AsyncClient:
        """Return the shared HTTP client, creating it if missing or closed.

        Recovers transparently if ``close()`` was called and the registry is
        reused (test teardown). Client timeout defaults to
        ``TOOL_DISCOVERY_TIMEOUT_S``; ``dispatch`` overrides per-call.
        """
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(timeout=TOOL_DISCOVERY_TIMEOUT_S)
        return self._http

    async def refresh(self, force: bool = False) -> int:
        """Rediscover tools from every MCP in ``MCP_SERVERS``.

        Rate-limited: refreshes are no-ops within ``TOOL_REGISTRY_REFRESH_S`` of
        the last one (checked lockless, re-checked under ``_refresh_lock``);
        ``force=True`` bypasses the TTL. Discovery is parallel via
        ``asyncio.gather(..., return_exceptions=True)``. Circuit-breaker state is
        preserved across refreshes for tools that re-appear; new tools start
        healthy; tools that disappear from a server's successful ``tools/list``
        — an empty list included — are dropped (only a failed discovery retains;
        a later dispatch forces one rate-limited refresh before reporting
        ``"Tool '...' not in registry"``).

        Args:
            force: When ``True``, run discovery regardless of the TTL.

        Returns:
            Number of tools currently registered after the refresh.
        """
        # Lockless fast path — TTL check without acquiring _refresh_lock.
        # Under CPython the GIL guarantees a coherent read of _last_refresh
        # and _tools; both are only mutated together at successful-refresh
        # finish under the lock, so a stale-but-consistent read is safe.
        if not force and time.time() - self._last_refresh < self._ttl():
            return len(self._tools)

        async with self._refresh_lock:
            # Re-check under the lock: concurrent callers can both pass the
            # lockless check; only the first should do the work.
            now = time.time()
            if not force and now - self._last_refresh < self._ttl():
                return len(self._tools)

            client = await self._client()
            # Fleet order encodes tool-precedence: a later fleet entry wins over
            # an earlier one when two servers advertise the same tool name. This
            # makes the winner explicit (no reliance on asyncio.gather completion
            # order) and matches the operator's intent in config/portal.yaml.
            _fleet_order = {sid: idx for idx, sid in enumerate(MCP_SERVERS)}

            new_tools: dict[str, ToolDefinition] = {}
            succeeded_servers: set[str] = set()
            # Collect every candidate so we can pick the winner after all servers
            # have responded; gather is parallel so no single server's latency
            # decides the outcome.
            _candidates: dict[str, list[tuple[str, ToolDefinition]]] = {}

            async def _discover_one(server_id: str, base_url: str) -> None:
                """Fetch and parse one server's native tool list."""
                try:
                    tools = await _fetch_tools(client, base_url)
                    if tools is None:
                        return
                    succeeded_servers.add(server_id)
                    for tdef in tools:
                        name = tdef.get("name")
                        if not name:
                            continue
                        candidate = ToolDefinition(
                            name=name,
                            description=tdef.get("description", ""),
                            parameters=tdef.get("inputSchema", {}),
                            server_id=server_id,
                            server_url=base_url,
                            last_seen=now,
                            custom_timeout_s=_tool_timeout(tdef),
                            output_schema=tdef.get("outputSchema"),
                        )
                        _candidates.setdefault(name, []).append((server_id, candidate))
                except Exception as e:
                    logger.warning("Tool discovery for %s failed: %s", server_id, e)

            await asyncio.gather(
                *[_discover_one(sid, url) for sid, url in MCP_SERVERS.items()],
                return_exceptions=True,
            )

            # Resolve duplicates: pick the candidate from the highest-fleet-order
            # server; log a warning when there is ambiguity.
            self._resolve_duplicates(_candidates, _fleet_order, new_tools)

            # Preserve tools from servers that failed discovery. A successful
            # empty tools/list is authoritative — it drops, never retains.
            for sid in MCP_SERVERS:
                if sid not in succeeded_servers:
                    carried = 0
                    for name, tool in self._tools.items():
                        if tool.server_id == sid:
                            new_tools[name] = ToolDefinition(
                                name=tool.name,
                                description=tool.description,
                                parameters=tool.parameters,
                                server_id=tool.server_id,
                                server_url=tool.server_url,
                                last_seen=tool.last_seen,
                                healthy=tool.healthy,
                                custom_timeout_s=tool.custom_timeout_s,
                                output_schema=tool.output_schema,
                                next_retry_at=tool.next_retry_at,
                                consecutive_failures=tool.consecutive_failures,
                            )
                            carried += 1
                    if carried:
                        logger.warning(
                            "discovery failed for %s — retaining %d previously-known tools",
                            sid,
                            carried,
                        )

            # Preserve backoff state from previous tools that re-appeared
            for name, tool in new_tools.items():
                if name in self._tools:
                    prev = self._tools[name]
                    tool.healthy = prev.healthy
                    tool.consecutive_failures = prev.consecutive_failures
                    tool.next_retry_at = prev.next_retry_at

            self._tools = new_tools
            self._last_refresh = now
            self._partial = any(sid not in succeeded_servers for sid in MCP_SERVERS)
            logger.info(
                "Tool registry refreshed: %d tools across %d servers",
                len(self._tools),
                len(MCP_SERVERS),
            )
            return len(self._tools)

    def _resolve_duplicates(
        self,
        candidates: dict[str, list[tuple[str, ToolDefinition]]],
        fleet_order: dict[str, int],
        new_tools: dict[str, ToolDefinition],
    ) -> None:
        """Pick the highest-fleet-order candidate per tool name; log warnings.

        See ``refresh`` for the duplicate-resolution narrative.
        """
        for name, entries in candidates.items():
            if len(entries) > 1:
                losers = sorted(
                    [(sid, fleet_order.get(sid, 0)) for sid, _ in entries],
                    key=lambda x: x[1],
                )
                winner_sid = losers[-1][0]
                logger.warning(
                    "Duplicate tool %r advertised by %s — selecting %s (fleet precedence)",
                    name,
                    [sid for sid, _ in losers],
                    winner_sid,
                )
                new_tools[name] = next(t for sid, t in entries if sid == winner_sid)
            else:
                new_tools[name] = entries[0][1]

    def _ttl(self) -> float:
        """Refresh interval: the retry interval while discovery is partial, else the full TTL."""
        return TOOL_REGISTRY_RETRY_S if self._partial else TOOL_REGISTRY_REFRESH_S

    def get(self, name: str) -> ToolDefinition | None:
        """Look up a tool by name; ``None`` if not in the registry."""
        return self._tools.get(name)

    def list_tool_names(self) -> list[str]:
        """Return every registered tool name, sorted alphabetically."""
        return sorted(self._tools.keys())

    def get_openai_tools(self, names: list[str]) -> list[dict[str, Any]]:
        """Build the OpenAI ``tools:[]`` array from ``names``, skipping cool-down tools.

        Include a tool only if healthy or its backoff window has elapsed.
        Re-admission while ``healthy == False`` is intentional: the next
        ``dispatch`` flips it back to healthy on success. Unknown names are
        silently skipped — the persona is still advertised, just without those
        tools.

        Args:
            names: Tool names to advertise. Order is preserved in the output.

        Returns:
            List of OpenAI-format tool dicts. May be shorter than ``names``.
        """
        now = time.time()
        result = []
        for n in names:
            t = self._tools.get(n)
            if t is None:
                continue
            if t.healthy or now >= t.next_retry_at:
                result.append(t.to_openai_tool())
        return result

    async def _refresh_on_miss(self) -> None:
        """One rate-limited forced refresh when a dispatch misses a name."""
        now = time.time()
        if now - self._last_miss_refresh < self._ttl():
            return
        # Reserved synchronously before the await: atomic under asyncio, so
        # concurrent misses trigger a single refresh per TTL window.
        self._last_miss_refresh = now
        # Shielded so a caller's short timeout (auto-context's 1.5s cap)
        # cancels the wait, not the discovery.
        await asyncio.shield(self.refresh(force=True))

    async def dispatch(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        request_id: str = "",
        workspace_id: str = "",
        trusted_internal: bool = False,
    ) -> Any:
        """Dispatch a tool call to its source MCP; return the result or an error dict.

        Never raises — every failure path (unknown tool, cool-down, MCP
        protocol error, timeout, network error, JSON decode failure) returns
        ``{"error": "..."}``. The caller JSON-encodes the result into a
        ``tool`` role message streamed back to the model, so a raised
        exception would break the SSE stream.

        Circuit-breaker behaviour: tools in cool-down (``healthy=False`` AND
        ``time.time() < next_retry_at``) return an error without a network
        call; a successful call resets ``healthy=True``,
        ``consecutive_failures=0``, ``next_retry_at=0``. Only transport
        failures and MCP crashes increment ``consecutive_failures`` (see
        ``_penalize``). Caller argument and file-type errors do not. The
        window stays per tool name: an MCP that is down is down for every
        caller. Timeout: ``tool.custom_timeout_s`` if set, else
        ``TOOL_DISPATCH_TIMEOUT_S``.

        Args:
            tool_name: Must match a key in ``self._tools``. A missing name
                triggers one rate-limited forced refresh and a re-lookup;
                still-missing names return an error dict.
            arguments: JSON-serialisable kwargs. Unknown keys and missing
                required keys are rejected before the call so the model sees
                the error instead of the SDK dropping them.
            request_id: Opaque request correlator forwarded as
                ``portal5/request_id`` metadata so MCP logs can be
                cross-referenced with pipeline logs. May be empty.
            workspace_id: Resolved pipeline workspace forwarded as
                ``portal5/workspace`` metadata. May be empty for internal calls.
            trusted_internal: Permit code-owned compliance-only arguments.

        Returns:
            The MCP's parsed JSON response (success) or an error dict.
        """
        from portal.platform.inference.router.parallel_seat import release_priority_lock

        lease = _chat_tool_lease(workspace_id)
        try:
            return await self._dispatch_scoped(
                tool_name, arguments, request_id, workspace_id, trusted_internal
            )
        finally:
            release_priority_lock(lease)

    async def _dispatch_scoped(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        request_id: str,
        workspace_id: str,
        trusted_internal: bool,
    ) -> Any:
        tool = self.get(tool_name)
        if tool is None:
            await self._refresh_on_miss()
            tool = self.get(tool_name)
            if tool is None:
                return {"error": f"Tool '{tool_name}' not in registry — call ignored"}

        now = time.time()
        if not tool.healthy and now < tool.next_retry_at:
            remaining = int(tool.next_retry_at - now)
            return {
                "error": f"Tool '{tool_name}' in backoff (retry in {remaining}s after "
                f"{tool.consecutive_failures} consecutive failures)"
            }

        timeout_s = _effective_timeout_s(tool)
        scope_error = _native_scope_error(tool.server_id)
        if scope_error is not None:
            return scope_error
        validation_arguments = _dispatch_validation_arguments(
            tool_name, arguments, trusted_internal
        )
        argument_error = _argument_error(
            tool.name,
            tool.parameters,
            _bash_validation_view(tool.name, tool.parameters, validation_arguments),
        )
        if argument_error is not None:
            return argument_error
        arguments = _alias_bash_command(tool.name, arguments)
        return await self._dispatch_native_mcp(
            tool, arguments, timeout_s, now, request_id, workspace_id
        )

    async def _dispatch_native_mcp(
        self,
        tool: ToolDefinition,
        arguments: dict[str, Any],
        timeout_s: float,
        now: float,
        request_id: str,
        workspace_id: str,
    ) -> Any:
        """Dispatch through native MCP while applying the registry's breaker rules."""
        server_url = tool.server_url
        if tool.server_id == "compliance" and EVAL_SCOPE.get() is not None:
            server_url = os.environ.get("MCP_COMPLIANCE_EVAL_URL", "").rstrip("/")
        metadata = _native_call_metadata(
            request_id, workspace_id, include_images=tool.name in _IMAGE_METADATA_TOOLS
        )
        if not server_url:
            return {
                "error": "no compliance evaluation instance is configured "
                "(MCP_COMPLIANCE_EVAL_URL); a scoped call never reaches the operator's store"
            }
        try:
            log_user_content(
                logger,
                "Pipeline MCP call",
                server=tool.server_id,
                tool=tool.name,
                arguments=arguments,
            )
            result = await call_tool(
                await self._client(),
                server_url,
                tool.name,
                arguments,
                timeout_s,
                metadata=metadata,
            )
            mapped = map_tool_result(result, tool.output_schema)
            log_user_content(
                logger,
                "Pipeline MCP result",
                server=tool.server_id,
                tool=tool.name,
                result=mapped,
            )
            if result.get("isError") is True:
                return _finish_tool_error(tool, mapped, now)
            tool.healthy = True
            tool.consecutive_failures = 0
            tool.next_retry_at = 0.0
            return mapped
        except MCPHTTPError as exc:
            if not _http_failure_is_infra(exc):
                return {"error": f"Tool '{tool.name}' rejected the MCP request", "detail": str(exc)}
            detail = str(exc)
        except (TimeoutError, httpx.TimeoutException):
            detail = f"stalled for {timeout_s}s without new response bytes"
            logger.warning(
                "MCP tool %s stalled after %.1fs without response bytes (workspace=%s)",
                tool.name,
                timeout_s,
                workspace_id or "unknown",
            )
        except Exception as exc:
            detail = f"dispatch failed: {exc}"
        _penalize(tool, now)
        return {"error": f"Tool '{tool.name}' {detail}"}

    async def close(self) -> None:
        """Close the shared HTTP client; safe to call multiple times.

        Idempotent via the ``is_closed`` guard so multiple shutdown hooks can
        call it. After close, ``_client`` lazily creates a fresh client if the
        registry is reused (test pattern; in production close happens at exit).
        """
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()
            self._http = None


# Module-level singleton — pipeline imports this and uses it
tool_registry = ToolRegistry()
