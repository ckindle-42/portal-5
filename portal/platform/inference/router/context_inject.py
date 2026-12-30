"""Proactive context injection + salient memory write-back.

All three features reuse ``tool_registry.dispatch`` (never-raises, circuit-broken) to
call tools the model already has — ``recall``, ``kb_search``, ``remember`` — so
grounding and persistence no longer depend on the model choosing to call them.

Design mirrors ``_route_with_llm``: env feature flag + per-workspace opt-in, a short
hard timeout via ``asyncio.wait_for`` (dispatch's own 60s is too long for the hot
path), never-raises, metric-instrumented, graceful no-op on any failure.

  * ``inject_recalled_memory`` / ``inject_retrieved_context`` — read-only, run in the
    request preinject phase (handlers.py), inject a system context block.
  * ``schedule_writeback`` / ``writeback_memory`` — fire-and-forget, run once per turn
    from the non-streaming success path (non_streaming.py). Persists only *salient*
    USER statements (durable facts come from the user), gated by a salience filter so
    the store does not bloat.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from portal.platform.inference.router.metrics import (
    _auto_context_inject_total,
    _auto_context_latency_seconds,
)
from portal.platform.inference.router.preinject import append_text_to_content
from portal.platform.inference.router.trace import note as trace_note
from portal.platform.inference.router.trace import note_routing_memory_chars, tool_result_failed
from portal.platform.inference.router.user_text import is_owui_task_prompt, own_user_text
from portal.platform.inference.router.workspaces import WORKSPACES
from portal.platform.inference.tool_registry import tool_registry
from portal.platform.mcp_host import eval_scope

logger = logging.getLogger(__name__)

_AUTO_MEMORY_ENABLED = os.environ.get("AUTO_MEMORY_ENABLED", "true").lower() != "false"
# Auto-RAG context injection is OFF by default. TASK_RAG_COMPOSITION_SEAM_V1 P1
# [GATE] resolved to option (c): the capability never actually ran (kb_search was
# dispatched without a kb_id and failed silently as a cache miss), and which KB a
# workspace should draw from is not settled. Re-enabling it requires answering the
# gate — either a per-workspace auto_rag_kb_id or a deliberate route to
# kb_search_all — and sending an argument shape _search accepts (kb_id + top_k).
_AUTO_RAG_ENABLED = os.environ.get("AUTO_RAG_ENABLED", "false").lower() == "true"
_AUTO_MEMORY_WRITEBACK_ENABLED = (
    os.environ.get("AUTO_MEMORY_WRITEBACK_ENABLED", "true").lower() != "false"
)
_TIMEOUT_MS = int(os.environ.get("AUTO_CONTEXT_TIMEOUT_MS", "1500"))
_TOP_K = int(os.environ.get("AUTO_CONTEXT_TOP_K", "4"))

# High-precision write-back triggers. A workspace may set memory_writeback_all: true
# to persist every user message instead (aggressive; relies on the memory tool to
# dedup). See DISCOVER & FINISH latitude for upgrading this to a small-model classifier.
_WRITEBACK_MARKERS = (
    "remember that",
    "remember this",
    "remember:",
    "please remember",
    "note that",
    "for future reference",
    "keep in mind",
    "don't forget",
    "make a note",
    "save this",
)

# Keep fire-and-forget write-back tasks referenced so they are not GC'd mid-flight.
_writeback_tasks: set[asyncio.Task[Any]] = set()


def _last_user_text(messages: list[dict[str, Any]], limit: int) -> str:
    return own_user_text(messages, limit)


def _is_owui_task_prompt(messages: list[dict[str, Any]]) -> bool:
    return is_owui_task_prompt(messages)


def _extract_snippets(result: dict[str, Any]) -> list[str]:
    """Defensively pull text snippets from a recall/kb_search result.

    Tolerates the common shapes. Returns [] for an error dict or empty result. If a
    NON-empty, NON-error result cannot be parsed, raises ValueError so the acceptance
    gate surfaces a live-contract mismatch (honest-BLOCKED) rather than silently
    dropping grounding.
    """
    if not isinstance(result, dict) or tool_result_failed(result):
        return []
    for key in ("results", "memories", "matches", "documents", "hits"):
        items = result.get(key)
        if isinstance(items, list):
            out: list[str] = []
            for it in items:
                if isinstance(it, str):
                    out.append(it)
                elif isinstance(it, dict):
                    # O3: a page-image hit carries no readable content — it is a
                    # pointer, not a snippet. Injecting "[page image f.pdf p3]"
                    # (the old placeholder) taught the model nothing and looked
                    # like grounding. Skip anything explicitly content-unavailable.
                    if it.get("content_available") is False:
                        continue
                    txt = it.get("text") or it.get("content") or it.get("snippet")
                    if txt:
                        out.append(str(txt))
            return out
    if isinstance(result.get("text"), str):
        return [result["text"]]
    if not result:
        return []
    raise ValueError(f"unrecognised tool result shape: keys={sorted(result)[:6]}")


def _memory_recall_evidence(result: Any) -> list[dict[str, str | float]]:
    memories = result.get("memories") if isinstance(result, dict) else None
    if not isinstance(memories, list):
        return []
    return [
        {"id": str(memory["id"]), "score": float(memory["similarity"])}
        for memory in memories
        if isinstance(memory, dict)
        and memory.get("id") is not None
        and isinstance(memory.get("similarity"), (int, float))
        and not isinstance(memory.get("similarity"), bool)
    ]


def _dispatch_outcome(source: str, result: dict[str, Any], snippets: list[str]) -> str:
    """Classify an auto-context dispatch for the metric.

    An ``{"error": ...}`` result is a live-contract mismatch or an unreachable
    tool — NOT an empty KB. Record it as a distinct ``error`` outcome and log it,
    so a broken contract is visible on the dashboard instead of reading as "the
    KB had nothing" (the failure mode that hid auto-RAG being dead for months).
    Auto-context is best-effort, so we do not raise into the request path.
    """
    if isinstance(result, dict) and tool_result_failed(result):
        logger.warning(
            "auto-context: %s dispatch returned an error, not a miss: %s",
            source,
            result.get("error"),
        )
        return "error"
    return "hit" if snippets else "miss"


def _inject_context_block(body: dict[str, Any], header: str, items: list[str]) -> dict[str, Any]:
    if not items:
        return body
    block = header + "\n" + "\n".join(f"- {s}" for s in items if s)
    messages = list(body.get("messages", []))
    sys_i = next((i for i, m in enumerate(messages) if m.get("role") == "system"), None)
    if sys_i is not None:
        updated = dict(messages[sys_i])
        content = updated.get("content")
        if isinstance(content, list):
            updated["content"] = append_text_to_content(content, block)
        else:
            updated["content"] = append_text_to_content(content, "\n\n" + block).lstrip()
        messages[sys_i] = updated
    else:
        messages = [{"role": "system", "content": block}] + messages
    return {**body, "messages": messages}


async def _dispatch_bounded(tool: str, args: dict[str, Any], cid: str) -> Any:
    try:
        return await asyncio.wait_for(
            tool_registry.dispatch(tool, args, request_id=cid),
            timeout=_TIMEOUT_MS / 1000.0,
        )
    except TimeoutError:
        logger.debug("auto-context: %s timed out after %dms — no-op", tool, _TIMEOUT_MS)
        return {"error": "timeout"}
    except Exception as e:
        logger.debug("auto-context: %s failed (%s) — no-op", tool, e)
        return {"error": str(e)}


async def inject_recalled_memory(
    workspace_id: str, body: dict[str, Any], cid: str
) -> dict[str, Any]:
    if "portal_bite_tools" in body:
        return body
    if not _AUTO_MEMORY_ENABLED:
        return body
    if not WORKSPACES.get(workspace_id, {}).get("inject_memory", False):
        return body
    if _is_owui_task_prompt(body.get("messages", [])):
        return body
    query = _last_user_text(body.get("messages", []), 500)
    if not query:
        return body
    t0 = asyncio.get_event_loop().time()
    # The recall tool's schema names the limit `top_k` (default 5, max 20); the
    # original `"k"` was silently dropped, so _TOP_K never reached the tool
    # (same contract-mismatch class as SEAM-V1-AUTORAG-001).
    result = await _dispatch_bounded("recall", {"query": query, "top_k": _TOP_K}, cid)
    snippets = _extract_snippets(result)
    trace_note(memory_injected=len(snippets), memory_recall=_memory_recall_evidence(result))
    note_routing_memory_chars(sum(len(snippet) for snippet in snippets))
    _auto_context_latency_seconds.labels(source="memory").observe(
        asyncio.get_event_loop().time() - t0
    )
    _auto_context_inject_total.labels(
        source="memory", outcome=_dispatch_outcome("memory", result, snippets)
    ).inc()
    return _inject_context_block(body, "Relevant context from prior sessions:", snippets)


async def inject_retrieved_context(
    workspace_id: str, body: dict[str, Any], cid: str
) -> dict[str, Any]:
    if not _AUTO_RAG_ENABLED:
        return body
    if not WORKSPACES.get(workspace_id, {}).get("auto_rag", False):
        return body
    query = _last_user_text(body.get("messages", []), 500)
    if not query:
        return body
    t0 = asyncio.get_event_loop().time()
    # kb_search also requires a kb_id — supplied from the workspace once the P1
    # [GATE] is answered. Until then _AUTO_RAG_ENABLED is false and this path is
    # unreachable; the param name is corrected to top_k so it is ready to work.
    kb_id = WORKSPACES.get(workspace_id, {}).get("auto_rag_kb_id")
    args = {"query": query, "top_k": _TOP_K}
    if kb_id:
        args["kb_id"] = kb_id
    # The injector's query is built from the current turn — a single-shot search,
    # never rewritten (the request's conversation history stays out of it).
    turns_token = eval_scope.CONVERSATION_TURNS.set(())
    try:
        result = await _dispatch_bounded("kb_search", args, cid)
    finally:
        eval_scope.CONVERSATION_TURNS.reset(turns_token)
    snippets = _extract_snippets(result)
    trace_note(kb_injected=len(snippets))
    _auto_context_latency_seconds.labels(source="rag").observe(asyncio.get_event_loop().time() - t0)
    _auto_context_inject_total.labels(
        source="rag", outcome=_dispatch_outcome("rag", result, snippets)
    ).inc()
    return _inject_context_block(body, "Relevant information from the knowledge base:", snippets)


def _salient_user_text(messages: list[dict[str, Any]], workspace_id: str) -> str | None:
    """The user text worth persisting, or None. High-precision by default."""
    text = _last_user_text(messages, 2000)
    if not text or _is_owui_task_prompt(messages):
        return None
    if WORKSPACES.get(workspace_id, {}).get("memory_writeback_all", False):
        return text
    low = text.lower()
    if any(mk in low for mk in _WRITEBACK_MARKERS):
        return text
    return None


async def writeback_memory(workspace_id: str, messages: list[dict[str, Any]], cid: str) -> None:
    """Persist a salient user statement via the remember tool. Never raises."""
    if not _AUTO_MEMORY_WRITEBACK_ENABLED:
        return
    if not WORKSPACES.get(workspace_id, {}).get("memory_writeback", False):
        return
    text = _salient_user_text(messages, workspace_id)
    if not text:
        return
    result = await _dispatch_bounded(
        "remember",
        # category must be one of the memory server's enum values
        # (preference|fact|project_context|conversation_summary) — the original
        # "auto_writeback" was never live-tested and is rejected. Provenance is
        # carried by the "auto_writeback" tag instead.
        {"text": text, "category": "fact", "tags": [workspace_id, "auto_writeback"]},
        cid,
    )
    outcome = "error" if tool_result_failed(result) else "stored"
    _auto_context_inject_total.labels(source="writeback", outcome=outcome).inc()


def schedule_writeback(workspace_id: str, messages: list[dict[str, Any]], cid: str) -> None:
    """Kick off write-back without blocking the response path (fire-and-forget)."""
    if not _AUTO_MEMORY_WRITEBACK_ENABLED:
        return
    if not WORKSPACES.get(workspace_id, {}).get("memory_writeback", False):
        return
    try:
        task = asyncio.create_task(writeback_memory(workspace_id, list(messages or []), cid))
    except RuntimeError:
        return  # no running loop — skip silently
    _writeback_tasks.add(task)
    task.add_done_callback(_writeback_tasks.discard)
