"""Evaluation, request, and workspace context for native MCP tool calls."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from portal.platform.mcp_host.logging_config import (
    configure_service_logging,
    is_debug_logs_enabled,
    log_user_content,
)

_mcp_logger = logging.getLogger(__name__)

TOKEN = re.compile(r"^wfe_[0-9a-f]{16,40}$")
EVAL_SCOPE: ContextVar[dict[str, Any] | None] = ContextVar("portal_eval_scope", default=None)
REQUEST_ID: ContextVar[str] = ContextVar("portal_request_id", default="")
WORKSPACE_ID: ContextVar[str] = ContextVar("portal_workspace_id", default="")
#: OWUI file ids attached to the request (body["files"]), forwarded by the pipeline. The model
#: cannot widen this list: it comes from the authenticated OWUI request, never tool arguments.
ATTACHED_UPLOADS: ContextVar[tuple[str, ...]] = ContextVar("portal_attached_uploads", default=())
MAX_ATTACHED_UPLOADS = 32
#: Inline data:image URLs from this request, forwarded only to image/video tools.
ATTACHED_IMAGES: ContextVar[tuple[str, ...]] = ContextVar("portal_attached_images", default=())
MAX_ATTACHED_IMAGES = 8
MAX_ATTACHED_IMAGE_CHARS = 24 * 1024 * 1024
#: Prior user turns of the current request (body["messages"]), forwarded by the pipeline so
#: kb_search can rewrite a follow-up question. Like ATTACHED_UPLOADS, the model cannot supply
#: this: it comes from the request body, never tool arguments, and it dies with the request.
CONVERSATION_TURNS: ContextVar[tuple[str, ...]] = ContextVar(
    "portal_conversation_turns", default=()
)
MAX_CONVERSATION_TURNS = 4
_TURN_MAX_CHARS = 400
#: Originating Open WebUI chat, forwarded by the pipeline from the inlet filter.
CHAT_ID: ContextVar[str] = ContextVar("portal_chat_id", default="")
EVAL_META_KEY = "portal5/eval"
REQUEST_ID_META_KEY = "portal5/request_id"
WORKSPACE_ID_META_KEY = "portal5/workspace"
UPLOADS_META_KEY = "portal5/uploads"
IMAGES_META_KEY = "portal5/images"
HISTORY_META_KEY = "portal5/history"
CHAT_ID_META_KEY = "portal5/chat_id"
TOOL_TIMEOUT_META_KEY = "portal5/timeout_s"


class ScopeError(ValueError):
    """A malformed scope, or a path outside the run's namespace."""


def bind_native_context(mcp: Any, tool_guard: Callable[[str], bool] | None = None) -> None:
    """Bind native MCP metadata to the evaluation, request, and workspace contextvars."""
    configure_service_logging(mcp=mcp)
    call_tool = mcp.call_tool

    async def dispatch(name: str, arguments: dict[str, Any], context: Any) -> Any:
        if tool_guard is not None and not tool_guard(name):
            raise PermissionError(f"{name} is not served by this MCP instance")
        request = getattr(context, "request_context", None)
        params = getattr(request, "params", None)
        meta = params.get("_meta", {}) if isinstance(params, Mapping) else {}
        if not isinstance(meta, Mapping):
            meta = {}
        scope_token = EVAL_SCOPE.set(parse(meta.get(EVAL_META_KEY)))
        request_id = meta.get(REQUEST_ID_META_KEY)
        request_token = REQUEST_ID.set(request_id if isinstance(request_id, str) else "")
        workspace_id = meta.get(WORKSPACE_ID_META_KEY)
        workspace_token = WORKSPACE_ID.set(workspace_id if isinstance(workspace_id, str) else "")
        uploads_token = ATTACHED_UPLOADS.set(upload_ids(meta.get(UPLOADS_META_KEY)))
        images_token = ATTACHED_IMAGES.set(attached_images(meta.get(IMAGES_META_KEY)))
        turns_token = CONVERSATION_TURNS.set(conversation_turns(meta.get(HISTORY_META_KEY)))
        chat_id = meta.get(CHAT_ID_META_KEY)
        chat_token = CHAT_ID.set(chat_id.strip() if isinstance(chat_id, str) else "")
        try:
            if is_debug_logs_enabled():
                log_user_content(_mcp_logger, "MCP call", tool=name, arguments=arguments)
            result = await call_tool(name, arguments, context)
            if is_debug_logs_enabled():
                log_user_content(_mcp_logger, "MCP result", tool=name, result=result)
            return result
        finally:
            CHAT_ID.reset(chat_token)
            CONVERSATION_TURNS.reset(turns_token)
            ATTACHED_IMAGES.reset(images_token)
            ATTACHED_UPLOADS.reset(uploads_token)
            WORKSPACE_ID.reset(workspace_token)
            REQUEST_ID.reset(request_token)
            EVAL_SCOPE.reset(scope_token)

    mcp.call_tool = dispatch


def upload_ids(raw: Any) -> tuple[str, ...]:
    """Attached-upload ids from forwarded metadata: non-empty strings, deduplicated, capped."""
    if not isinstance(raw, (list, tuple)):
        return ()
    ids: list[str] = []
    for item in raw:
        if isinstance(item, str) and item.strip() and item not in ids:
            ids.append(item.strip())
    return tuple(ids[:MAX_ATTACHED_UPLOADS])


def attached_images(raw: Any) -> tuple[str, ...]:
    """Validated inline data:image base64 URLs from forwarded metadata, deduplicated and capped."""
    if not isinstance(raw, (list, tuple)):
        return ()
    images: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        url = item.strip()
        if (
            url.startswith("data:image/")
            and ";base64," in url
            and len(url) <= MAX_ATTACHED_IMAGE_CHARS
            and url not in images
        ):
            images.append(url)
            if len(images) >= MAX_ATTACHED_IMAGES:
                break
    return tuple(images)


def conversation_turns(raw: Any) -> tuple[str, ...]:
    """Prior user turns from forwarded metadata: non-empty strings, each capped, last N kept."""
    if not isinstance(raw, (list, tuple)):
        return ()
    turns = [
        item.strip()[:_TURN_MAX_CHARS] for item in raw if isinstance(item, str) and item.strip()
    ]
    return tuple(turns[-MAX_CONVERSATION_TURNS:])


def parse(raw: Any) -> dict[str, Any] | None:
    """A validated scope from a body's `portal_eval` (pipeline) or `eval` (MCP) field."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ScopeError("eval scope must be an object")
    camp, run, allow = raw.get("campaign"), raw.get("run"), raw.get("allow")
    if not (
        isinstance(camp, str) and TOKEN.match(camp) and isinstance(run, str) and TOKEN.match(run)
    ):
        raise ScopeError("eval scope campaign and run must match wfe_<hex>")
    # An empty allowlist is a sandbox row: no workspace tools, but injection still scoped.
    if not (isinstance(allow, list) and all(isinstance(t, str) and t for t in allow)):
        raise ScopeError("eval scope allow must be a list of tool names")
    return {"campaign": camp, "run": run, "allow": sorted(set(allow))}


def bind_route(handler: Any) -> Any:
    """Wrap a Starlette route handler so the request body's `eval` scope is bound while it
    runs. A malformed scope is a 400; a body that is not JSON is left to the handler."""

    async def run(request: Any) -> Any:
        from starlette.responses import JSONResponse  # noqa: PLC0415

        try:
            body = await request.json()
            scope = parse(body.get("eval")) if isinstance(body, dict) else None
        except ScopeError as e:
            return JSONResponse({"error": f"eval scope: {e}"}, status_code=400)
        except Exception:  # noqa: BLE001
            scope = None
        token = EVAL_SCOPE.set(scope)
        try:
            return await handler(request)
        finally:
            EVAL_SCOPE.reset(token)

    return run


def run_root(base: Path | str, scope: dict[str, Any]) -> Path:
    """`<base>/wfe/<campaign>/<run>`, created with an `in/` directory if either is absent."""
    root = Path(base).resolve() / "wfe" / scope["campaign"] / scope["run"]
    (root / "in").mkdir(parents=True, exist_ok=True)
    return Path(root)


WORKSPACE_MOUNTS = ("/workspace/uploads", "/workspace")


def unmount_workspace_path(path: str | Path) -> str:
    """Strip the longest configured workspace mount prefix from a path."""
    text = str(path).replace("\\", "/")
    for mount in WORKSPACE_MOUNTS:
        if text == mount or text.startswith(mount + "/"):
            return text[len(mount) :].lstrip("/") or "."
    return str(path)


def _row_path(path: str | Path) -> Path:
    """Map workspace mounts onto the row-relative input tree."""
    text = str(path).replace("\\", "/")
    relative = unmount_workspace_path(text)
    if relative == text:
        return Path(path)
    if any(part in {".", ".."} for part in Path(relative).parts):
        raise ScopeError(f"path outside the evaluation namespace: {path}")
    return Path(relative)


def confine(base: Path | str, scope: dict[str, Any], path: str | Path, sub: str = "") -> Path:
    """`path` resolved inside the run root (relative paths under `sub`); escapes refused."""
    root = run_root(base, scope)
    p = _row_path(path)
    cand = (p if p.is_absolute() else root / sub / p).resolve()
    if cand != root and root not in cand.parents:
        raise ScopeError(f"path outside the evaluation namespace: {path}")
    return cand


def receipt(base: Path | str, scope: dict[str, Any], tool: str, path: Path | str) -> dict[str, Any]:
    """Append a creation receipt to `<run root>/.receipts.jsonl` and return it."""
    p = confine(base, scope, path)
    data = p.read_bytes()
    # `rel` is what the harness resolves: an MCP in a container sees the run root under its own
    # mount (/app/data/generated/...), the harness under the host's (~/AI_Output/...).
    rec = {
        "tool": tool,
        "path": str(p),
        "rel": str(p.relative_to(run_root(base, scope))),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "utc": time.time(),
    }
    with (run_root(base, scope) / ".receipts.jsonl").open("a") as fh:
        fh.write(json.dumps(rec) + "\n")
    return rec
