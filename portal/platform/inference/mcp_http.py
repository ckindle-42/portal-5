"""Small dual-era MCP Streamable HTTP client for Pipeline tool calls."""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from portal.platform.mcp_host.eval_scope import (
    CHAT_ID_META_KEY,
    EVAL_META_KEY,
    HISTORY_META_KEY,
    REQUEST_ID_META_KEY,
    UPLOADS_META_KEY,
    WORKSPACE_ID_META_KEY,
)

PROTOCOL_VERSION = "2026-07-28"
LEGACY_PROTOCOL_VERSION = "2025-11-25"
_CLIENT_INFO = {"name": "portal-pipeline", "version": "1.0.0"}
_PROTOCOL_KEY = "io.modelcontextprotocol/protocolVersion"
_CLIENT_KEY = "io.modelcontextprotocol/clientInfo"
_CAPABILITIES_KEY = "io.modelcontextprotocol/clientCapabilities"


class MCPHTTPError(RuntimeError):
    """An MCP JSON-RPC or Streamable HTTP response error."""

    def __init__(
        self, message: str, code: int | None = None, status_code: int | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass
class _ServerState:
    era: Literal["modern", "legacy"]
    protocol_version: str | None = None
    session_id: str | None = None


_SERVER_STATES: dict[str, _ServerState] = {}
_SERVER_LOCKS: dict[str, asyncio.Lock] = {}
_SAME_ORIGIN_REDIRECTS = frozenset({307, 308})
_MAX_SAME_ORIGIN_REDIRECTS = 5


def _messages(response: httpx.Response) -> list[dict[str, Any]]:
    """Decode JSON or SSE JSON-RPC messages from one Streamable HTTP response."""
    try:
        if "text/event-stream" in response.headers.get("content-type", ""):
            messages = []
            for event in response.text.replace("\r\n", "\n").split("\n\n"):
                data = [
                    line[5:].lstrip() for line in event.splitlines() if line.startswith("data:")
                ]
                if data:
                    messages.append(json.loads("\n".join(data)))
        else:
            messages = [response.json()]
    except (json.JSONDecodeError, ValueError) as exc:
        detail = response.text[:200] or str(exc)
        raise MCPHTTPError(
            f"MCP returned invalid JSON: {detail}", status_code=response.status_code
        ) from exc
    if not all(isinstance(message, dict) for message in messages):
        raise MCPHTTPError(
            "MCP returned a non-object JSON-RPC message", status_code=response.status_code
        )
    return messages


def _response_result(response: httpx.Response, request_id: str) -> dict[str, Any]:
    """Extract one matching JSON-RPC result or raise its wire error."""
    for message in _messages(response):
        if message.get("id") != request_id:
            continue
        error = message.get("error")
        if isinstance(error, dict):
            code = error.get("code")
            detail = error.get("message", "MCP JSON-RPC error")
            raise MCPHTTPError(
                str(detail), code if isinstance(code, int) else None, response.status_code
            )
        result = message.get("result")
        if isinstance(result, dict):
            if response.status_code >= 400:
                raise MCPHTTPError(
                    f"MCP returned HTTP {response.status_code}", status_code=response.status_code
                )
            return result
        raise MCPHTTPError(
            "MCP response did not contain a result object", status_code=response.status_code
        )
    detail = response.text[:200] or f"HTTP {response.status_code} without a JSON-RPC response"
    raise MCPHTTPError(
        f"MCP response did not match request {request_id}: {detail}",
        status_code=response.status_code,
    )


def _origin(url: httpx.URL) -> tuple[str, str, int | None]:
    """Scheme, host, and port, with the scheme's default port filled in."""
    default = 443 if url.scheme == "https" else 80 if url.scheme == "http" else None
    return (url.scheme, (url.host or "").lower(), url.port or default)


async def _follow_same_origin(
    client: httpx.AsyncClient,
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    idle_timeout_s: float,
    response: httpx.Response,
) -> httpx.Response:
    """Follow 307/308 that stay on the request origin, keeping POST and its body."""
    origin = _origin(httpx.URL(url))
    for _ in range(_MAX_SAME_ORIGIN_REDIRECTS):
        if response.status_code not in _SAME_ORIGIN_REDIRECTS:
            return response
        location = response.headers.get("location")
        if not location:
            return response
        target = httpx.URL(url).join(location)
        if _origin(target) != origin:
            return response
        await response.aclose()
        url = str(target)
        response = await _stream_post(client, url, payload, headers, idle_timeout_s)
    return response


async def _stream_post(
    client: httpx.AsyncClient,
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    idle_timeout_s: float,
) -> httpx.Response:
    timeout = httpx.Timeout(
        idle_timeout_s,
        connect=min(5.0, idle_timeout_s),
        write=min(5.0, idle_timeout_s),
        pool=min(5.0, idle_timeout_s),
    )
    async with client.stream("POST", url, json=payload, headers=headers, timeout=timeout) as source:
        await source.aread()
        return httpx.Response(
            source.status_code,
            headers=source.headers,
            content=source.content,
            request=source.request,
        )


async def _post(
    client: httpx.AsyncClient,
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    idle_timeout_s: float,
) -> httpx.Response:
    """Post one message, letting response bytes reset the read timeout."""
    response = await _stream_post(client, url, payload, headers, idle_timeout_s)
    return await _follow_same_origin(client, url, payload, headers, idle_timeout_s, response)


def _modern_headers(method: str, params: dict[str, Any]) -> dict[str, str]:
    """Headers for one stateless 2026-07-28 request."""
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": PROTOCOL_VERSION,
        "Mcp-Method": method,
    }
    if isinstance(params.get("name"), str):
        headers["Mcp-Name"] = params["name"]
    return headers


async def _modern_request(
    client: httpx.AsyncClient,
    url: str,
    method: str,
    params: dict[str, Any],
    idle_timeout_s: float,
) -> dict[str, Any]:
    """Send one current-revision MCP request."""
    request_id = str(uuid.uuid4())
    extra_meta = params.get("_meta")
    request_meta = dict(extra_meta) if isinstance(extra_meta, dict) else {}
    request_meta.update(
        {
            _PROTOCOL_KEY: PROTOCOL_VERSION,
            _CLIENT_KEY: _CLIENT_INFO,
            _CAPABILITIES_KEY: {},
        }
    )
    request_params = {key: value for key, value in params.items() if key != "_meta"}
    request_params["_meta"] = request_meta
    payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": request_params}
    response = await _post(client, url, payload, _modern_headers(method, params), idle_timeout_s)
    return _response_result(response, request_id)


def _is_legacy_response(error: MCPHTTPError) -> bool:
    """Recognize a response that asks this client to use the legacy lifecycle."""
    if error.code in {-32022, -32600, -32601} or error.status_code == 406:
        return True
    detail = str(error).lower()
    return error.status_code == 400 and any(
        marker in detail
        for marker in ("protocol", "unsupported", "not initialized", "initialize", "session")
    )


def _legacy_headers(state: _ServerState, session: bool = True) -> dict[str, str]:
    """Headers for one negotiated legacy request."""
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": state.protocol_version or LEGACY_PROTOCOL_VERSION,
    }
    if session and state.session_id:
        headers["Mcp-Session-Id"] = state.session_id
    return headers


async def _initialize_legacy(
    client: httpx.AsyncClient, url: str, idle_timeout_s: float
) -> _ServerState:
    """Initialize a 2025-11-25 session and notify the server it is ready."""
    request_id = str(uuid.uuid4())
    params = {
        "protocolVersion": LEGACY_PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": _CLIENT_INFO,
    }
    payload = {"jsonrpc": "2.0", "id": request_id, "method": "initialize", "params": params}
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    response = await _post(client, url, payload, headers, idle_timeout_s)
    result = _response_result(response, request_id)
    protocol_version = result.get("protocolVersion")
    if not isinstance(protocol_version, str):
        raise MCPHTTPError("MCP initialize returned no protocol version")
    state = _ServerState("legacy", protocol_version, response.headers.get("Mcp-Session-Id"))
    notification = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    response = await _post(client, url, notification, _legacy_headers(state), idle_timeout_s)
    if response.status_code >= 400:
        detail = response.text[:200]
        raise MCPHTTPError(
            f"MCP initialized notification returned HTTP {response.status_code}: {detail}",
            status_code=response.status_code,
        )
    return state


async def _legacy_request(
    client: httpx.AsyncClient,
    key: str,
    url: str,
    method: str,
    params: dict[str, Any],
    idle_timeout_s: float,
    state: _ServerState,
    lock: asyncio.Lock,
    retry_expired: bool = True,
) -> dict[str, Any]:
    """Send one legacy request, reinitializing once after a session expiry."""
    request_id = str(uuid.uuid4())
    payload = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": method,
        "params": params,
    }
    response = await _post(client, url, payload, _legacy_headers(state), idle_timeout_s)
    if response.status_code == 404 and retry_expired:
        async with lock:
            current = _SERVER_STATES.get(key)
            if current is None or current.session_id == state.session_id:
                current = await _initialize_legacy(client, url, idle_timeout_s)
                _SERVER_STATES[key] = current
        return await _legacy_request(
            client, key, url, method, params, idle_timeout_s, current, lock, retry_expired=False
        )
    return _response_result(response, request_id)


async def _request(
    client: httpx.AsyncClient,
    base_url: str,
    method: str,
    params: dict[str, Any],
    timeout_s: float,
) -> dict[str, Any]:
    """Send one request using the protocol era cached for its server URL."""
    key = base_url.rstrip("/")
    url = f"{key}/mcp"
    idle_timeout_s = timeout_s
    lock = _SERVER_LOCKS.setdefault(key, asyncio.Lock())
    state = _SERVER_STATES.get(key)
    if state is None:
        async with lock:
            state = _SERVER_STATES.get(key)
            if state is None:
                try:
                    result = await _modern_request(client, url, method, params, idle_timeout_s)
                except MCPHTTPError as exc:
                    if not _is_legacy_response(exc):
                        raise
                    state = await _initialize_legacy(client, url, idle_timeout_s)
                    _SERVER_STATES[key] = state
                else:
                    _SERVER_STATES[key] = _ServerState("modern")
                    return result
    if state is not None and state.era == "modern":
        try:
            return await _modern_request(client, url, method, params, idle_timeout_s)
        except MCPHTTPError as exc:
            if not _is_legacy_response(exc):
                raise
            async with lock:
                state = _SERVER_STATES.get(key)
                if state is None or state.era == "modern":
                    state = await _initialize_legacy(client, url, idle_timeout_s)
                    _SERVER_STATES[key] = state
    if state is None:
        raise MCPHTTPError("MCP client protocol state is unavailable")
    return await _legacy_request(client, key, url, method, params, idle_timeout_s, state, lock)


async def list_tools(
    client: httpx.AsyncClient, base_url: str, timeout_s: float
) -> list[dict[str, Any]]:
    """List every tool exposed by a Streamable HTTP server."""
    tools: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    while True:
        params = {"cursor": cursor} if cursor else {}
        result = await _request(client, base_url, "tools/list", params, timeout_s)
        page = result.get("tools", [])
        if not isinstance(page, list) or not all(isinstance(tool, dict) for tool in page):
            raise MCPHTTPError("MCP tools/list returned an invalid tools list")
        tools.extend(page)
        next_cursor = result.get("nextCursor")
        if next_cursor is None:
            return tools
        if not isinstance(next_cursor, str) or next_cursor in seen_cursors:
            raise MCPHTTPError("MCP tools/list returned an invalid or repeated cursor")
        seen_cursors.add(next_cursor)
        cursor = next_cursor


async def call_tool(
    client: httpx.AsyncClient,
    base_url: str,
    name: str,
    arguments: dict[str, Any],
    timeout_s: float,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call one MCP tool and preserve its standard result object."""
    params: dict[str, Any] = {"name": name, "arguments": arguments}
    if metadata:
        params["_meta"] = {
            key: value
            for key, value in metadata.items()
            if key
            in {
                EVAL_META_KEY,
                REQUEST_ID_META_KEY,
                WORKSPACE_ID_META_KEY,
                UPLOADS_META_KEY,
                HISTORY_META_KEY,
                CHAT_ID_META_KEY,
            }
        }
    result = await _request(client, base_url, "tools/call", params, timeout_s)
    if result.get("resultType") in {"input_required", "task"}:
        raise MCPHTTPError(f"MCP {result['resultType']} responses are not enabled in this client")
    return result


def _wraps_result(output_schema: dict[str, Any] | None) -> bool:
    """True when the SDK wrapped a non-object return as ``{"result": value}``."""
    if not isinstance(output_schema, dict):
        return False
    properties = output_schema.get("properties")
    return (
        isinstance(properties, dict)
        and set(properties) == {"result"}
        and output_schema.get("required") == ["result"]
    )


def map_tool_result(result: dict[str, Any], output_schema: dict[str, Any] | None = None) -> Any:
    """Map a CallToolResult to the tool's raw JSON value."""
    if "structuredContent" in result:
        structured = result["structuredContent"]
        # A list/scalar return travels as {"result": value} with a matching outputSchema.
        if (
            _wraps_result(output_schema)
            and isinstance(structured, dict)
            and set(structured) == {"result"}
        ):
            return structured["result"]
        return structured
    content = result.get("content")
    if not isinstance(content, list):
        return ""
    texts = [
        item["text"]
        for item in content
        if isinstance(item, dict)
        and item.get("type") == "text"
        and isinstance(item.get("text"), str)
    ]
    if len(content) == 1 and len(texts) == 1:
        try:
            return json.loads(texts[0])
        except json.JSONDecodeError:
            return texts[0]
    return "\n".join(texts)
