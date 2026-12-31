"""The pipeline side of a WFE evaluation scope (root-fix Part 2a); see mcp_host.eval_scope."""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Mapping
from typing import Any

from fastapi import HTTPException

from portal.platform.inference.router.trace import note as trace_note
from portal.platform.inference.router.user_text import own_user_text
from portal.platform.mcp_host import eval_scope


def bind_eval_scope(body: dict[str, Any]) -> None:
    """Bind a `portal_eval` scope before the handler's own tool calls (memory and KB
    injection, write-back) so they run inside it too. The scope stays in the body for
    apply_eval_scope, which narrows the tools later."""
    try:
        scope = eval_scope.parse(body.get("portal_eval"))
    except eval_scope.ScopeError as e:
        raise HTTPException(status_code=400, detail=f"portal_eval: {e}") from e
    if scope is not None:
        eval_scope.EVAL_SCOPE.set(scope)
        trace_note(eval=scope)


def bind_attached_uploads(body: Mapping[str, Any]) -> None:
    """Bind the OWUI attachment ids of this request for MCP forwarding, so the
    code sandbox can mount exactly those uploads and nothing else of the user
    file store. Production carries them in ``portal_attached_files`` (the inlet
    filter's field; OWUI pops ``files`` before the pipeline), direct callers and
    the eval harness in ``files`` — both bind."""
    ids: list[Any] = []
    for key in ("files", "portal_attached_files"):
        items = body.get(key)
        if isinstance(items, list):
            ids.extend(f.get("id") for f in items if isinstance(f, Mapping))
    eval_scope.ATTACHED_UPLOADS.set(eval_scope.upload_ids(ids))


def _data_image_urls_in_content(content: Any) -> list[str]:
    if not isinstance(content, list):
        return []
    urls: list[str] = []
    for part in content:
        if not isinstance(part, Mapping) or part.get("type") != "image_url":
            continue
        image_url = part.get("image_url")
        raw = image_url.get("url") if isinstance(image_url, Mapping) else image_url
        if isinstance(raw, str) and raw.strip().startswith("data:image/") and ";base64," in raw:
            urls.append(raw.strip())
    return urls


def _file_data_image_urls(body: Mapping[str, Any]) -> list[str]:
    urls: list[str] = []
    for key in ("files", "portal_attached_files"):
        items = body.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            raw = item.get("url") if isinstance(item, Mapping) else None
            if isinstance(raw, str) and raw.strip().startswith("data:image/") and ";base64," in raw:
                urls.append(raw.strip())
    return urls


def bind_attached_images(body: Mapping[str, Any]) -> None:
    """Bind inline data:image URLs from the latest user turn that carries any (or body files)."""
    messages = body.get("messages")
    urls: list[str] = []
    if isinstance(messages, list):
        for message in reversed(messages):
            if not isinstance(message, Mapping) or message.get("role") != "user":
                continue
            found = _data_image_urls_in_content(message.get("content"))
            if found:
                urls = found
                break
    if not urls:
        urls = _file_data_image_urls(body)
    eval_scope.ATTACHED_IMAGES.set(eval_scope.attached_images(urls))


def bind_chat_id(body: Mapping[str, Any]) -> None:
    """Bind the originating Open WebUI chat from the inlet filter's ``portal_chat_id``."""
    raw = body.get("portal_chat_id")
    eval_scope.CHAT_ID.set(raw.strip() if isinstance(raw, str) else "")


def bind_conversation_turns(body: Mapping[str, Any]) -> None:
    """Bind this request's prior user turns for MCP forwarding, so kb_search can rewrite a
    follow-up question into a standalone query. The request body is the only source and the
    binding dies with the request — the Pipeline stores no conversation state."""
    messages = body.get("messages")
    if not isinstance(messages, list):
        eval_scope.CONVERSATION_TURNS.set(())
        return
    users = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, dict) and message.get("role") == "user"
    ]
    # The latest user turn is the question itself; the rewrite reads the turns before it.
    prior = users[:-1][-eval_scope.MAX_CONVERSATION_TURNS :]
    turns = [text for text in (own_user_text(messages[: i + 1]) for i in prior) if text]
    eval_scope.CONVERSATION_TURNS.set(eval_scope.conversation_turns(turns))


def apply_eval_scope(body: dict[str, Any], tools: list[str]) -> list[str]:
    """Narrow the workspace's tools to a `portal_eval` scope's allowlist and arm its forwarding
    to every MCP call. A malformed scope is a 400: ignoring it would run unrestricted tools."""
    try:
        scope = eval_scope.parse(body.pop("portal_eval", None))
    except eval_scope.ScopeError as e:
        raise HTTPException(status_code=400, detail=f"portal_eval: {e}") from e
    offered = tools if scope is None else [t for t in tools if t in scope["allow"]]
    if scope is not None:
        eval_scope.EVAL_SCOPE.set(scope)
        trace_note(eval=scope)
    return offered


def apply_backend_pin(
    body: dict[str, Any], candidates: list[Any], model_hint: str = ""
) -> list[Any]:
    """Restrict the workspace's candidate backends to a `portal_backend` pin.

    The WFE harness's arm-level `backend` option rides the same eval-override
    surface as `portal_eval`/`portal_strict_seat`: a tag both engines declare
    (the 128k gemma tag resolves on oMLX by alias and on Ollama literally) is
    otherwise served by whichever candidate the ladder reaches first, so an
    engine A/B cannot address "the same tag on the other engine". The pin pops
    here so it never reaches a backend as a stray request field; an unknown or
    unhealthy id is a 400, not a silent fallback — an eval arm that measured
    the wrong engine would be worse than a failed row. A pin whose backend does
    not resolve the workspace hint is also a 400: the last-candidate ladder
    would otherwise serve that backend's ``models[0]``.
    """
    requested = body.pop("portal_backend", None)
    if not requested:
        return candidates
    if not isinstance(requested, str):
        raise HTTPException(status_code=400, detail="portal_backend must be a backend id string")
    pinned = [b for b in candidates if b.id == requested]
    if not pinned:
        known = sorted({b.id for b in candidates})
        raise HTTPException(
            status_code=400,
            detail=(
                f"portal_backend: {requested!r} is not a healthy candidate backend for this "
                f"workspace (healthy candidates: {known or 'none'})"
            ),
        )
    if model_hint and pinned[0].resolve_model(model_hint) is None:
        raise HTTPException(
            status_code=400,
            detail=(f"portal_backend: {requested!r} does not serve model_hint {model_hint!r}"),
        )
    trace_note(portal_backend=requested)
    return pinned


def offered_tool_names(body: Mapping[str, Any]) -> list[str]:
    """Return the tool names present in the backend request schemas."""
    schemas = body.get("tools")
    if not isinstance(schemas, list):
        return []
    names = []
    for schema in schemas:
        if not isinstance(schema, dict) or not isinstance(schema.get("function"), dict):
            continue
        name = schema["function"].get("name")
        if isinstance(name, str) and name:
            names.append(name)
    return sorted(names)


def note_tools_exposed(body: Mapping[str, Any]) -> None:
    """Per-hop exposure trace: offered names, count, and estimated schema tokens.

    The offer is the workspace/persona set for the whole conversation (never a
    per-message guess), so ``tools_exposed`` is the size of that set after the
    config-declared trim; ``tool_schema_tokens_est`` sizes its prefill cost.
    """
    names = offered_tool_names(body)
    schemas = body.get("tools")
    chars = len(json.dumps(schemas, default=str)) if isinstance(schemas, list) and schemas else 0
    trace_note(
        tools_offered=names,
        tools_exposed=len(names),
        # Same err-high chars/3 ratio as context_budget's Ollama estimate.
        tool_schema_tokens_est=int(chars / 3.0),
    )


def resolve_bite_tool_pool(
    body: dict[str, Any],
    default_persona: str,
    workspace_id: str,
    personas: Mapping[str, Any],
    workspaces: Mapping[str, Any],
    resolve_tools: Callable[[Any, str], list[str]],
) -> list[str]:
    """Resolve and remove the bite-only tool persona selector."""
    supplied = "portal_bite_persona" in body
    requested = body.pop("portal_bite_persona", None)
    if "portal_bite_tools" not in body or not supplied:
        return resolve_tools(personas.get(default_persona, {}), workspace_id)
    if not isinstance(requested, str) or (
        requested not in personas and requested not in workspaces
    ):
        raise HTTPException(status_code=400, detail="portal_bite_persona must name a known persona")
    if requested in personas:
        # A persona inherits its tools from its own workspace_model, not the serving seat's.
        persona = personas[requested]
        parent = (
            persona.get("workspace_model")
            if isinstance(persona, Mapping)
            else getattr(persona, "workspace_model", None)
        )
        return resolve_tools(persona, parent or workspace_id)
    return resolve_tools({}, requested)


def filter_bite_client_tools(
    body: dict[str, Any],
    bite_allowlist: set[str] | None,
    effective_tools: Collection[str],
    registered_tools: Collection[str],
) -> None:
    """Remove registered Pipeline schemas outside the bite's effective tool pool."""
    if bite_allowlist is None:
        return
    denied = set(registered_tools) - set(effective_tools)
    client_tools = body.get("tools")
    if isinstance(client_tools, list):
        body["tools"] = [
            tool
            for tool in client_tools
            if not (
                isinstance(tool, dict)
                and isinstance(tool.get("function"), dict)
                and tool["function"].get("name") in denied
            )
        ]


def apply_bite_tool_scope(
    body: dict[str, Any], tools: list[str]
) -> tuple[list[str], set[str] | None]:
    """Intersect pipeline tools with a request's bite allowlist when supplied."""
    if "portal_bite_tools" not in body:
        return tools, None
    requested = body.pop("portal_bite_tools")
    if not isinstance(requested, list) or not all(
        isinstance(name, str) and name for name in requested
    ):
        raise HTTPException(status_code=400, detail="portal_bite_tools must be a list of names")
    allowed = set(requested)
    client_tools = body.get("tools")
    if isinstance(client_tools, list):
        body["tools"] = [
            tool
            for tool in client_tools
            if isinstance(tool, dict) and (tool.get("function") or {}).get("name") in allowed
        ]
    else:
        body.pop("tools", None)
    return [name for name in tools if name in allowed], allowed
