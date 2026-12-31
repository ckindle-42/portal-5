"""MCP tool dispatch for the chat-completion tool loop.

Houses ``_dispatch_tool_call`` and its private helpers. Calls the shared
``tool_registry`` singleton and workspace tool helpers. Depends on
metrics, state, and tool_registry; never imports router_pipe.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

from portal.platform.inference.router import safety_guard
from portal.platform.inference.router.client_tools import merge_client_tools
from portal.platform.inference.router.eval_gate import filter_bite_client_tools
from portal.platform.inference.router.metrics import (
    _tool_call_duration,
    _tool_call_errors,
    _tool_calls_total,
    _tool_repeat_suppressed,
)
from portal.platform.inference.router.state import _record_error
from portal.platform.inference.router.text_tool_calls import (
    RECEIPT_CLOSE,
    RECEIPT_OPEN,
    split_receipts,
)
from portal.platform.inference.router.tool_repeat import ToolRepeatGuard, is_read_only
from portal.platform.inference.router.trace import (
    add_tool_time,
    bounded_tool_result,
    tool_result_failed,
)
from portal.platform.inference.router.trace import (
    capture as trace_capture,
)
from portal.platform.inference.router.trace import note as trace_note
from portal.platform.inference.router.trace import (
    span as trace_span,
)
from portal.platform.inference.router.user_text import own_user_text as _own_user_text
from portal.platform.mcp_host.eval_scope import EVAL_SCOPE

logger = logging.getLogger(__name__)

_TOOL_RESULT_CARRY_ENABLED = os.environ.get("PORTAL_TOOL_RESULT_CARRY", "true").lower() in (
    "1",
    "true",
    "yes",
)
_TOOL_RESULT_CARRY_MAX_CHARS = 2048
_MIN_CALL_ID_LEN = 8
_DEFAULT_HOP_CONCURRENCY = 4

# A turn naming a live knowledge base must search it locally, not the web (31 Dec acceptance run).
named_kb_turn: ContextVar[tuple[frozenset[str], str] | None] = ContextVar(
    "portal_named_kb_turn", default=None
)
_KB_LIST_TTL_S = float(os.environ.get("PORTAL_NAMED_KB_TTL_S", "300"))
_KB_LIST_TIMEOUT_S = 5.0
_KB_LIST_RETRY_S = 30.0
_KB_LIST_CACHE: tuple[float, frozenset[str]] = (0.0, frozenset())
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
# The search verbs of _WEB_SEARCH_RE itself — a KB ask must carry one near the name.
_SEARCH_ASK_RE = re.compile(r"\b(?:search|look up|find)\b")
_KB_ASK_WINDOW = 80


def _spaced(text: str) -> str:
    return _NON_ALNUM_RE.sub(" ", text.casefold()).strip()


async def _known_kb_ids() -> frozenset[str]:
    """Knowledge-base ids from kb_list, TTL-cached; a failure keeps the last set and retries soon."""
    global _KB_LIST_CACHE
    now = time.monotonic()
    scoped = EVAL_SCOPE.get() is not None  # an evaluation sees its own KBs; never share the two
    if not scoped and now - _KB_LIST_CACHE[0] < _KB_LIST_TTL_S:
        return _KB_LIST_CACHE[1]
    from portal.platform.inference.tool_registry import tool_registry

    try:
        result = await asyncio.wait_for(tool_registry.dispatch("kb_list", {}), _KB_LIST_TIMEOUT_S)
        ids = frozenset(
            str(row["kb_id"])
            for row in result["knowledge_bases"]  # dispatch reports failure as {"error": ...}
            if isinstance(row, dict) and row.get("kb_id")
        )
    except Exception:  # noqa: BLE001 — a broken KB fleet must not break the offer
        if scoped:
            return frozenset()
        _KB_LIST_CACHE = (now - _KB_LIST_TTL_S + _KB_LIST_RETRY_S, _KB_LIST_CACHE[1])
        return _KB_LIST_CACHE[1]
    if not scoped:
        _KB_LIST_CACHE = (now, ids)
    return ids


def resolve_named_kb_turn(text: str, kb_ids: frozenset[str]) -> tuple[frozenset[str], str] | None:
    """(named kb ids, text with those names removed) for a turn that asks to search a named KB."""
    spaced = _spaced(text)
    named: set[str] = set()
    spans: list[tuple[int, int]] = []
    for kb_id in sorted(kb_ids, key=len, reverse=True):
        flat = _spaced(kb_id)
        if not flat:
            continue
        for match in re.finditer(rf"(?<!\S){re.escape(flat)}(?!\S)", spaced):
            named.add(kb_id)
            spans.append(match.span())
    if not named or not spans:
        return None
    if not any(
        _SEARCH_ASK_RE.search(spaced[max(0, start - _KB_ASK_WINDOW) : end + _KB_ASK_WINDOW])
        for start, end in spans
    ):
        return None
    stripped = spaced
    for kb_id in sorted(named, key=len, reverse=True):
        stripped = re.sub(rf"(?<!\S){re.escape(_spaced(kb_id))}(?!\S)", " ", stripped)
    return frozenset(named), " ".join(stripped.split())


def _guard_tool_result(result: Any) -> str:
    if isinstance(result, (dict, list)):
        content = json.dumps(result, ensure_ascii=False)
    else:
        content = str(result)
    hit = safety_guard.check_tool_result(content)
    if hit is not None:
        raise safety_guard.ToolResultGuardError(hit)
    return content


def _carry_excerpt(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


def _carry_identifiers(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return ""
    identifiers: list[str] = []

    def collect(item: Any) -> None:
        if len(identifiers) >= 8:
            return
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = str(key).casefold()
                if (
                    normalized in ("id", "index") or normalized.endswith(("_id", "_ids"))
                ) and isinstance(child, (str, int)):
                    identifiers.append(f"{key}={_carry_excerpt(child, 80)}")
                elif (normalized == "indexes" or normalized.endswith("_ids")) and isinstance(
                    child, list
                ):
                    identifiers.extend(
                        f"{key}={_carry_excerpt(identifier, 80)}"
                        for identifier in child[: 8 - len(identifiers)]
                        if isinstance(identifier, (str, int))
                    )
                if isinstance(child, (dict, list)):
                    collect(child)
                if len(identifiers) >= 8:
                    break
        elif isinstance(item, list):
            for child in item:
                collect(child)
                if len(identifiers) >= 8:
                    break

    collect(parsed)
    return _carry_excerpt("; ".join(identifiers), 400)


def _carry_code(text: str) -> str:
    """A markdown code span whose fence outlives any backtick run in text."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _compliance_carry_arguments(arguments: Any) -> str:
    """Compliance call arguments as replayable JSON, with every value bounded."""
    if not isinstance(arguments, dict):
        return "{}"
    payload = {
        str(key): _carry_excerpt(value, 80)
        for key, value in arguments.items()
        if isinstance(value, (str, int, float, bool)) and str(value).strip()
    }
    return json.dumps(payload, ensure_ascii=False, default=str)


def format_tool_result_carry(
    tool_calls: list[dict[str, Any]],
    results: list[dict[str, Any]],
    *,
    force: bool = False,
) -> str | None:
    """Carry bounded identifier receipts; force includes mixed-hop results with the flag off."""
    if (not force and not _TOOL_RESULT_CARRY_ENABLED) or not tool_calls:
        return None

    opening = RECEIPT_OPEN + "\n\n"
    closing = RECEIPT_CLOSE
    items: list[str] = []
    used_chars = len(opening) + len(closing)
    for call, result in zip(tool_calls, results, strict=False):
        function = call.get("function") or {}
        name = _carry_excerpt(function.get("name") or "unknown", 80)
        raw_args = function.get("arguments") or "{}"
        try:
            arguments = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except json.JSONDecodeError:
            arguments = {}
        key_args = (
            {
                key: value
                for key, value in arguments.items()
                if key.casefold().endswith(("path", "id", "ref", "uri"))
                or key.casefold() in ("file", "filename", "index", "indexes")
            }
            if isinstance(arguments, dict)
            else {}
        )
        compliance_receipt = name.startswith(("compliance_", "nerc_cip_"))
        if compliance_receipt:
            args_text = _compliance_carry_arguments(arguments)
            has_args = args_text != "{}"
        else:
            args_text = _carry_excerpt(json.dumps(key_args, ensure_ascii=False, default=str), 160)
            has_args = bool(key_args)
        result_content = result.get("content") or "(empty result)"
        result_ids = _carry_identifiers(result_content)
        if not force and not has_args and not result_ids:
            continue
        item = f"- {_carry_code(html.escape(name))}"
        if has_args:
            item += f" {_carry_code(html.escape(args_text))}"
        if result_ids:
            item += f" {_carry_code(html.escape(result_ids))}"
        if not compliance_receipt:
            item += f" — {_carry_code(html.escape(_carry_excerpt(result_content, 220)))}"
        item += "\n"
        if used_chars + len(item) > _TOOL_RESULT_CARRY_MAX_CHARS:
            omitted = "- Additional tool results omitted.\n"
            if used_chars + len(omitted) <= _TOOL_RESULT_CARRY_MAX_CHARS:
                items.append(omitted)
            break
        items.append(item)
        used_chars += len(item)

    if not items:
        return None
    return opening + "".join(items) + closing


_CARRY_SPAN_RE = re.compile(r"(`+) ?(.*?) ?\1(?!`)")


def _legacy_compliance_arguments(name: str, text: str) -> str:
    """Key=value arguments written before compliance receipts used JSON."""
    if not name.startswith(("compliance_", "nerc_cip_")) or "=" not in text:
        return ""
    parsed: dict[str, str] = {}
    for piece in re.split(r",\s+(?=[A-Za-z_][A-Za-z0-9_]*=)", text):
        key, separator, value = piece.partition("=")
        normalized = key.strip().casefold()
        if (
            not separator
            or not normalized
            or normalized in {"id", "index"}
            or normalized.endswith(("_id", "_ids"))
            or ";" in value
        ):
            continue
        parsed[key.strip()] = value.strip()
    return json.dumps(parsed, ensure_ascii=False) if parsed else ""


def _restore_carried_call(line: str, call_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """One receipt line as the tool call and tool message it was written from."""
    spans = [html.unescape(match.group(2)) for match in _CARRY_SPAN_RE.finditer(line)]
    if not line.startswith("- `") or not spans:
        return None
    name, *rest = spans
    arguments = "{}"
    if rest:
        try:
            parsed = json.loads(rest[0])
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            arguments = rest.pop(0)
        elif legacy := _legacy_compliance_arguments(name, rest[0]):
            arguments = legacy
            rest.pop(0)
    return (
        {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}},
        {
            "role": "tool",
            "tool_call_id": call_id,
            "name": name,
            "content": "Earlier result, shortened: " + "\n".join(rest),
        },
    )


def restore_tool_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Give earlier turns' receipts back to the model as real tool calls and results.

    Open WebUI returns only the text of an earlier answer, so a past call reaches the model as
    prose ending in a receipt. Reading that, it answers the next request with prose too: on six
    live conversations asked for a hunt, it ran one in 2 with the text and in 6 with real calls.
    """
    restored: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or message.get("role") != "assistant":
            restored.append(message)
            continue
        prose, receipts = split_receipts(content)
        lines = "\n".join(receipts).splitlines()
        pairs = [
            pair
            for number, line in enumerate(lines)
            if (pair := _restore_carried_call(line.strip(), f"call_{index}_{number}"))
        ]
        if not pairs:
            restored.append(message)
            continue
        restored.append(
            {"role": "assistant", "content": "", "tool_calls": [call for call, _ in pairs]}
        )
        restored.extend(result for _, result in pairs)
        if prose.strip():
            restored.append({**message, "content": prose.strip()})
    return restored


def partition_tool_calls(
    tool_calls: list[dict[str, Any]], owned_names: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split one model turn into pipeline-owned calls and the client's calls."""
    owned: list[dict[str, Any]] = []
    client: list[dict[str, Any]] = []
    for call in tool_calls:
        name = (call.get("function") or {}).get("name", "").strip()
        (owned if name in owned_names else client).append(call)
    return owned, client


_CREATE_ACTION_RE = re.compile(r"\b(?:build|create|generate|make|produce|save)\b")
_RUN_ACTION_RE = re.compile(r"\b(?:execute|run)\b")
# A prompt that also asks to read a source is a multi-step turn: narrowing it to one create
# tool takes away the read tool it needs first (doc-trip: "Read orders.xlsx … create a Word
# document" was narrowed to create_excel by the ".xlsx" of the source file).
_READ_ACTION_RE = re.compile(r"\b(?:read|open|load|extract|parse|summari[sz]e)\b")
_WEB_SEARCH_RE = re.compile(
    r"\b(?:search|look up|find)\b.{0,80}\b(?:web|online|internet|documentation|docs?|syntax|reference)\b",
    re.DOTALL,
)
# TASK_COMPLIANCE_REASONING_V2 P8-L tried forcing tool_choice=required onto
# nerc_cip_requirement for any message naming a CIP id plus a word like
# "requirement" or "means" — the same mechanism used for
# create_word_document/execute_python below, applied to a lookup instead of
# a side effect. TASK_COMPLIANCE_PROVE_THE_MODULE_V1 §P4.1: that word list
# ("requirement", "requirements", "say", "says", "state", "states", "mean",
# "means", "text", "verbatim") is compliance-reading's own core vocabulary —
# an analyst asking "what does CIP-007-6 R2 require?" matched it, got forced
# onto a single tool, named a different one anyway (per its system prompt),
# had that call dropped by the whitelist gate, and the turn ended unanswered
# with the dispatch counter unmoved. Killed turns in three separate
# measurements (closeout/p8, splash_sweep/p4, contract_and_close/p5); every
# time the recorded workaround was to reword the question. A question is not
# a side effect — the candidate is removed, not just re-tuned.


def _unwrap_tool_name_envelope(arguments: dict[str, Any]) -> dict[str, Any]:
    """Some models (command-r confirmed via WFE 2026-09-11) emit tool-call
    arguments wrapped as {"tool_name": ..., "parameters": {...}} instead of
    the OpenAI tool-call contract's flat kwargs — the function name is
    already known from ``tool_call["function"]["name"]``, so every such call
    dispatched with the wrapper keys instead of real parameters and failed
    every turn. Unwrap it so the call still dispatches.
    """
    params = arguments.get("parameters")
    if set(arguments) <= {"tool_name", "parameters"} and isinstance(params, dict):
        return params
    return arguments


_FOLLOWUP_PRODUCE_RE = re.compile(
    r"\b(?:build|create|generate|make|produce|save|put|redo|revise|update|edit)\b"
    r"|\bnow\s+(?:a|an|the)\b"
)
# Nouns the strict matcher misses ("Word file", "Now a PowerPoint", "Put … into an Excel file").
_FOLLOWUP_ARTIFACTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("create_powerpoint", re.compile(r"\b(?:power\s*points?|\.pptx|slide\s+decks?)\b")),
    ("create_excel", re.compile(r"\b(?:excels?|\.xlsx|spreadsheets?|workbooks?)\b")),
    ("create_word_document", re.compile(r"\b(?:word\s+(?:documents?|files?|docs?)|\.docx)\b")),
)
# A how-to question, an explanation request, or a first-person statement names a file
# without asking the assistant to produce it — never force a tool on those turns.
_NON_PRODUCE_RE = re.compile(
    r"\bhow\s+(?:do|does|can|could|to|would|should)\b"
    r"|\b(?:what|which)\b.{0,40}?\bway\b"
    r"|\b(?:explain|walk\s+me\s+through|show\s+me\s+how)\b"
    r"|\bi'?ll\b|\bi\s+will\b|\bmyself\b"
)


def _prior_turn(messages: list[dict[str, Any]]) -> bool:
    """True when an assistant or tool message precedes the latest user turn."""
    last_user = None
    for index, message in enumerate(messages):
        if message.get("role") == "user":
            last_user = index
    if last_user is None:
        return False
    return any(message.get("role") in {"assistant", "tool"} for message in messages[:last_user])


def _select_followup_artifact(
    messages: list[dict[str, Any]], text: str, effective_tools: set[str]
) -> str | None:
    """One create tool when a later turn asks for a file the strict matcher missed."""
    if not _prior_turn(messages) or _FOLLOWUP_PRODUCE_RE.search(text) is None:
        return None
    matched = [
        name
        for name, pattern in _FOLLOWUP_ARTIFACTS
        if pattern.search(text) and name in effective_tools
    ]
    return matched[0] if len(matched) == 1 else None


_MUSIC_NOUN_RE = re.compile(
    r"\b(?:music|songs?|tracks?|jingles?|beats?|instrumentals?|loops?|audio\s+clips?)\b"
)
# "audio clip"/"instrumental clip" are music; a bare "clip" is video.
_VIDEO_NOUN_RE = re.compile(
    r"\b(?:videos?|mp4|animations?)\b|(?<!audio )(?<!instrumental )\bclips?\b"
)


def _media_side_effect_candidates(text: str) -> list[tuple[str, bool]]:
    """Explicit media generation requests; a voice-clone request is not also a music request."""
    clone = "clone_voice" in text or (re.search(r"\bclone\b", text) is not None and "voice" in text)
    create = _CREATE_ACTION_RE.search(text) is not None
    return [
        ("clone_voice", clone),
        (
            "music_start",
            not clone
            and (create or re.search(r"\bcompose\b", text) is not None)
            and _MUSIC_NOUN_RE.search(text) is not None,
        ),
        (
            "video_start",
            (create or re.search(r"\brender\b", text) is not None)
            and _VIDEO_NOUN_RE.search(text) is not None,
        ),
    ]


# These three only write the file. Selecting one of them is not the whole job.
_DOCUMENT_CREATE_TOOLS = frozenset({"create_powerpoint", "create_excel", "create_word_document"})
_Selector = Callable[[list[dict[str, Any]], set[str]], list[str] | None]


def document_producers_only(names: list[str] | None) -> bool:
    """True when every selected tool is an office-file create."""
    if not names:
        return False
    return all(name in _DOCUMENT_CREATE_TOOLS for name in names)


def explicit_required_offer(
    messages: list[dict[str, Any]],
    seat_tools: list[str],
    tool_choice: Any,
    select: _Selector,
) -> tuple[list[str], list[str] | None, bool]:
    """Return (offer names, selected side-effect tools or None, keep client tools)."""
    if tool_choice not in (None, "auto"):
        return list(seat_tools), None, True
    selected = select(messages, set(seat_tools))
    if not selected:
        return list(seat_tools), None, True
    # A file is the deliverable: the seat's other tools stay, and a call is still required.
    if document_producers_only(selected):
        return list(seat_tools), selected, True
    return list(selected), selected, False


def pending_document_creates(
    messages: list[dict[str, Any]],
    seat_tools: set[str],
    tool_choice: Any,
    select: _Selector | None = None,
) -> tuple[str, ...]:
    """Document creates a required turn still owes, else an empty tuple."""
    if tool_choice != "required":
        return ()
    selected = (select or _select_explicit_required_tools)(messages, seat_tools)
    if not document_producers_only(selected):
        return ()
    return tuple(selected or ())


def _select_explicit_required_tool(
    messages: list[dict[str, Any]], effective_tools: set[str]
) -> str | None:
    """Select one allow-listed tool for a clear user action that needs it."""
    text = _own_user_text(messages).lower()
    if not text:
        return None
    if _NON_PRODUCE_RE.search(text) is not None:
        return None
    named_turn = named_kb_turn.get()
    if named_turn is not None:  # the KB's own name carried the web-ish word (e.g. "docs")
        _named, web_text = named_turn
        web_hit = _WEB_SEARCH_RE.search(web_text) is not None
    else:
        web_hit = _WEB_SEARCH_RE.search(text) is not None

    candidates: list[tuple[str, bool]] = [
        (
            "create_powerpoint",
            bool(_CREATE_ACTION_RE.search(text))
            and any(term in text for term in ("powerpoint", "power point", ".pptx", "slide deck")),
        ),
        (
            "create_excel",
            bool(_CREATE_ACTION_RE.search(text))
            and any(term in text for term in ("excel", ".xlsx", "spreadsheet", "workbook")),
        ),
        (
            "create_word_document",
            bool(_CREATE_ACTION_RE.search(text))
            and any(term in text for term in ("word document", ".docx")),
        ),
        (
            "execute_bash",
            bool(_RUN_ACTION_RE.search(text))
            and any(term in text for term in ("bash", "shell command", "```sh", "```shell")),
        ),
        (
            "execute_nodejs",
            bool(_RUN_ACTION_RE.search(text))
            and any(term in text for term in ("node.js", "nodejs", "javascript", "```js")),
        ),
        (
            "execute_python",
            bool(_RUN_ACTION_RE.search(text))
            and (
                "python" in text
                or "```py" in text
                or re.search(r"(?m)^\s*(?:from\s+\S+\s+import|import\s+\S+)", text) is not None
            ),
        ),
        ("web_search", web_hit),
        ("kb_search", named_turn is not None and "kb_search" in effective_tools),
    ]
    candidates.extend(_media_side_effect_candidates(text))
    if _READ_ACTION_RE.search(text) and _WEB_SEARCH_RE.search(text) is None:
        return None
    matched = [name for name, hit in candidates if hit and name in effective_tools]
    # Multiple distinct actions named (or one source and another target): ambiguous.
    if len(matched) == 1:
        return matched[0]
    if not matched:
        return _select_followup_artifact(messages, text, effective_tools)
    return None


_EXPLICIT_TOOL_ACTION_RE = re.compile(r"\b(?:call|invoke|run|use)\b")
_NEGATED_TOOL_PREFIX_RE = re.compile(
    r"(?:\b(?:do\s+not|don't|never|not|without|skip|avoid)\s+"
    r"(?:(?:re-?run|run|call|use|invoke|re-?running|running|calling|using)\s+)?)$"
)
_MAX_EXPLICIT_REQUIRED_TOOLS = 5
# Measure/render/finalize read the request's build123d session, which starts empty.
_CAD_SESSION_TOOLS = frozenset({"cad_measure", "cad_find_holes", "cad_render", "cad_finalize"})
#: The user asked for the built solid as files. "step" alone is a common word, so it needs "file".
_CAD_DELIVERY_RE = re.compile(
    r"\b(?:export|deliver|download|cad_finalize|stl|3mf|step\s+files?)\b|\.step\b"
)
_CAD_NO_DELIVERY_RE = re.compile(
    r"\b(?:do\s+not|don't|never|not|no|without|skip|avoid)\s+(?:\w+\s+){0,2}$"
)


def _explicitly_requested_tool(text: str, name: str) -> bool:
    """True when tool name appears at least once outside a negation phrase."""
    pattern = rf"(?<![a-z0-9_]){re.escape(name.lower())}(?![a-z0-9_])"
    for match in re.finditer(pattern, text):
        prefix = text[max(0, match.start() - 48) : match.start()]
        if not _NEGATED_TOOL_PREFIX_RE.search(prefix):
            return True
    return False


def cad_session_companions(names: list[str], effective_tools: set[str]) -> list[str]:
    """Offer cad_build beside measure/render/finalize; a convert turn is left as named."""
    if "cad_build" in names or "cad_build" not in effective_tools or "convert_cad" in names:
        return names
    if not _CAD_SESSION_TOOLS.intersection(names):
        return names
    return ["cad_build", *names]


def cad_pending_delivery(
    messages: list[dict[str, Any]],
    seat_tools: set[str],
    workspace_id: str,
) -> tuple[str, ...]:
    """``cad_finalize`` a CAD turn still owes when the user asked for files."""
    if not str(workspace_id).endswith("::cad"):
        return ()
    if "cad_finalize" not in seat_tools:
        return ()
    text = _own_user_text(messages).lower()
    if "convert" in text:  # convert_cad writes its own file; there is no build to finalize
        return ()
    wanted = any(
        not _CAD_NO_DELIVERY_RE.search(text[max(0, match.start() - 48) : match.start()])
        for match in _CAD_DELIVERY_RE.finditer(text)
    )
    if not wanted:
        return ()
    # A named cad_build export delivers the files itself; finalize is owed only if also requested.
    if (
        re.search(r"\bexport\b", text)
        and _explicitly_requested_tool(text, "cad_build")
        and not _explicitly_requested_tool(text, "cad_finalize")
        and not _explicitly_requested_tool(text, "cad_render")
    ):
        return ()
    return ("cad_finalize",)


_CASEFILE_WORKFLOW_TOOLS = frozenset({"casefile_hunt", "casefile_investigate", "casefile_scope"})


def casefile_workflow_companions(names: list[str], effective_tools: set[str]) -> list[str]:
    """Offer all Casefile tools present in effective_tools alongside a named one."""
    if not _CASEFILE_WORKFLOW_TOOLS.intersection(names):
        return names
    missing = [
        tool for tool in _CASEFILE_WORKFLOW_TOOLS if tool in effective_tools and tool not in names
    ]
    return list(dict.fromkeys([*names, *missing]))


def _select_explicit_required_tools(
    messages: list[dict[str, Any]], effective_tools: set[str]
) -> list[str] | None:
    """Keep explicitly named allow-listed tools and small execution companions."""
    text = _own_user_text(messages).lower()
    if not text or _NON_PRODUCE_RE.search(text) or not _EXPLICIT_TOOL_ACTION_RE.search(text):
        selected = _select_explicit_required_tool(messages, effective_tools)
        if selected is None:
            return None
        names = [selected]
    else:
        names = [name for name in sorted(effective_tools) if _explicitly_requested_tool(text, name)]
        if not names:
            selected = _select_explicit_required_tool(messages, effective_tools)
            if selected is None:
                return None
            names = [selected]

    if any(name.startswith("execute_") for name in names):
        names.extend(
            name for name in ("sandbox_status", "list_sessions") if name in effective_tools
        )
    selected_names = cad_session_companions(list(dict.fromkeys(names)), effective_tools)
    selected_names = casefile_workflow_companions(selected_names, effective_tools)
    return selected_names if len(selected_names) <= _MAX_EXPLICIT_REQUIRED_TOOLS else None


def split_embedded_call(name: str, arguments: str, offered: set[str]) -> tuple[str, str]:
    """P-3: a model wrote its arguments into the tool name (``compliance_read{"ref": "x"}``,
    ``compliance_read({"ref": "x"})``, ``compliance_read(ref="x")``). When the name is not
    offered but starts with an offered name followed by such a form, and no separate
    arguments were sent, split it. Anything else is returned unchanged, so a name that is
    not offered still fails the authorization gate and goes back to the model as an error."""
    import re

    if name in offered or (arguments or "{}").strip() not in ("", "{}"):
        return name, arguments
    for tool in sorted(offered, key=len, reverse=True):
        if not name.startswith(tool) or len(name) == len(tool):
            continue
        rest = name[len(tool) :].strip()
        if rest.startswith("(") and rest.endswith(")"):
            rest = rest[1:-1].strip()
        try:
            if rest.startswith("{"):
                args = json.loads(rest)
            elif rest and re.fullmatch(r"(\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^,]+)\s*,?\s*)+", rest):
                args = {
                    k: v.strip().strip("\"'")
                    for k, v in re.findall(r"(\w+)\s*=\s*(\"[^\"]*\"|'[^']*'|[^,]+)", rest)
                }
            else:
                continue
        except json.JSONDecodeError:
            continue
        if isinstance(args, dict):
            logger.info("Tool call %r: arguments split out of the tool name (P-3)", tool)
            return tool, json.dumps(args)
    return name, arguments


def _trace_tool_completed(
    tool_name: str,
    tool_call_id: str,
    outcome: str,
    result: Any = None,
    *,
    error_type: str = "",
    duration_ms: float | None = None,
) -> None:
    fields: dict[str, Any] = {
        "tool": tool_name,
        "tool_call_id": tool_call_id,
        "outcome": outcome,
        **bounded_tool_result(result, error_type=error_type),
    }
    if duration_ms is not None:
        fields["duration_ms"] = duration_ms
    trace_span("tool.completed", **fields)


def _apply_tool_model_default(workspace_id: str, tool_name: str, arguments: dict[str, Any]) -> None:
    """Fill a workspace-declared nested-tool seat when the model omitted or defaulted ``model``."""
    from portal.platform.inference.router.workspaces import WORKSPACES

    ws = WORKSPACES.get(workspace_id) or WORKSPACES.get(workspace_id.partition("::")[0]) or {}
    defaults = ws.get("tool_model_defaults")
    if not isinstance(defaults, dict):
        return
    target = defaults.get(tool_name)
    if not isinstance(target, str) or not target:
        return
    current = str(arguments.get("model") or "").strip()
    if not current or current.casefold() == "default":
        arguments["model"] = target


async def _dispatch_tool_call(
    tool_call: dict[str, Any],
    effective_tools: set[str],
    workspace_id: str,
    persona: str,
    request_id: str,
) -> dict[str, Any]:
    """Whitelist-check and dispatch one model-emitted tool call.

    The single chokepoint between the model's ``tool_calls`` array and
    the registry dispatcher. Every tool the model asks for comes
    through here. **Never raises** — every failure path returns a
    ``tool``-role message with an ``{"error": "..."}`` payload that
    the caller appends to ``messages[]`` and the model interprets.
    This is what lets the streaming tool loop in chunk 3 keep its
    SSE stream alive across tool failures.

    Three failure paths, all metric-tagged and returning an error
    message:

    1. **JSON parse fails** on ``tool_call.function.arguments`` →
       error type ``tool_arg_parse``.
    2. **Tool not whitelisted** for this workspace × persona →
       error type ``tool_not_allowed``. This is the least-privilege
       gate. ``effective_tools`` is resolved by
       ``_resolve_persona_tools`` at the call site; a tool absent
       from that set cannot be called even if the registry has it
       healthy. The split between this whitelist and the registry's
       circuit breaker is deliberate: this is "is this combination
       authorized?", the registry is "is this tool reachable?".
    3. **Registry dispatch returns a failed payload** (``error``,
       ``isError``, ``success: false``, timeout) → emitted as the
       tool's content; metrics tag ``tool_call_errors``.

    Records three Prometheus metrics on every dispatch (success or
    error): ``portal5_tool_calls_total``,
    ``portal5_tool_call_duration_seconds``, and
    ``portal5_tool_call_errors_total`` (on error only).

    Lazy-imports the ``tool_registry`` singleton on first call to
    keep test stubbing simple (patch the module attribute before
    any request flows through here).

    Args:
        tool_call: One element of the model's ``tool_calls`` array,
            shaped ``{"id": str, "function": {"name": str,
            "arguments": str (JSON)}}``.
        effective_tools: Authorized tool names for this workspace ×
            persona combination. From ``_resolve_persona_tools``.
        workspace_id: For metric labels and error logging.
        persona: For error-message text and logging.
        request_id: Forwarded to ``tool_registry.dispatch`` for
            cross-log correlation between pipeline and MCP servers.

    Returns:
        A ``tool``-role message dict shaped
        ``{"role": "tool", "tool_call_id": str, "name": str,
        "content": str}`` where ``content`` is JSON-encoded.
    """
    from portal.platform.inference.tool_registry import tool_registry

    fn = tool_call.get("function", {})
    tool_name, arguments_str = split_embedded_call(
        fn.get("name", "").strip(), fn.get("arguments", "{}"), effective_tools
    )
    tool_call_id = tool_call.get("id", "")
    allowed = tool_name in effective_tools
    trace_span(
        "tool.requested",
        tool=tool_name,
        tool_call_id=tool_call_id,
        allowed=allowed,
    )

    # Parse arguments
    raw_arguments = arguments_str if isinstance(arguments_str, str) else json.dumps(arguments_str)
    try:
        arguments = (
            arguments_str
            if isinstance(arguments_str, dict)
            else (json.loads(arguments_str) if arguments_str else {})
        )
    except (json.JSONDecodeError, TypeError):
        arguments = None
    if not isinstance(arguments, dict):
        _record_error(workspace_id, "tool_arg_parse")
        _trace_tool_completed(
            tool_name,
            tool_call_id,
            "invalid_arguments",
            {"error": f"Invalid JSON arguments: {raw_arguments[:200]}"},
            error_type="tool_arg_parse",
        )
        return {
            "role": "tool",
            "tool_call_id": tool_call_id,
            "name": tool_name,
            "content": json.dumps({"error": f"Invalid JSON arguments: {raw_arguments[:200]}"}),
        }
    arguments = _unwrap_tool_name_envelope(arguments)
    _apply_tool_model_default(workspace_id, tool_name, arguments)
    trace_capture(tool_arguments={tool_name: arguments})

    # Whitelist enforcement
    if not allowed:
        _record_error(workspace_id, "tool_not_allowed")
        _trace_tool_completed(
            tool_name,
            tool_call_id,
            "not_allowed",
            {"error": f"Tool '{tool_name}' not available for {persona}"},
            error_type="tool_not_allowed",
        )
        logger.warning(
            "Tool %s called but not in workspace=%s persona=%s whitelist; rejected",
            tool_name,
            workspace_id,
            persona,
        )
        return {
            "role": "tool",
            "tool_call_id": tool_call_id,
            "name": tool_name,
            "content": json.dumps({"error": f"Tool '{tool_name}' not available for {persona}"}),
        }

    # Dispatch via registry
    t0 = time.monotonic()
    from portal.platform.inference.tool_registry import (
        note_dispatch_finished,
        note_dispatch_started,
    )

    note_dispatch_started(request_id)
    try:
        result = await tool_registry.dispatch(
            tool_name, arguments, request_id=request_id, workspace_id=workspace_id
        )
    except Exception as exc:
        elapsed = time.monotonic() - t0
        _trace_tool_completed(
            tool_name,
            tool_call_id,
            "exception",
            {"error": f"{type(exc).__name__}: {exc}"},
            error_type="exception",
            duration_ms=round(elapsed * 1000, 1),
        )
        trace_note(portal_timings=add_tool_time(elapsed))
        raise
    finally:
        note_dispatch_finished(request_id)
    elapsed = time.monotonic() - t0
    dispatch_error = tool_result_failed(result)
    _trace_tool_completed(
        tool_name,
        tool_call_id,
        "error" if dispatch_error else "ok",
        result,
        duration_ms=round(elapsed * 1000, 1),
    )
    trace_note(portal_timings=add_tool_time(elapsed))

    # Metrics
    _tool_calls_total.labels(tool=tool_name, workspace=workspace_id).inc()
    _tool_call_duration.labels(tool=tool_name).observe(elapsed)
    if dispatch_error:
        _tool_call_errors.labels(tool=tool_name, workspace=workspace_id).inc()

    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "name": tool_name,
        "content": _guard_tool_result(result),
    }


def _tool_hop_concurrency() -> int:
    """How many independent tool calls of one hop may run at once."""
    raw = os.environ.get("PORTAL_TOOL_HOP_CONCURRENCY", str(_DEFAULT_HOP_CONCURRENCY))
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_HOP_CONCURRENCY


def _call_arguments_text(call: dict[str, Any]) -> str:
    fn = call.get("function")
    if not isinstance(fn, dict):
        return ""
    args = fn.get("arguments", "")
    if isinstance(args, str):
        return args
    try:
        return json.dumps(args, ensure_ascii=False, sort_keys=True)
    except TypeError:
        return ""


def _call_name(call: dict[str, Any]) -> str:
    fn = call.get("function")
    if not isinstance(fn, dict):
        return ""
    return str(fn.get("name") or "")


def _calls_to_wait_for(calls: list[dict[str, Any]], index: int) -> list[int]:
    """Earlier indexes that must finish first: every call before a write, else the latest write and any cited id."""
    if not is_read_only(_call_name(calls[index])):
        return list(range(index))
    text = _call_arguments_text(calls[index])
    waits: list[int] = []
    latest_write: int | None = None
    for earlier in range(index):
        call_id = calls[earlier].get("id")
        if isinstance(call_id, str) and len(call_id) >= _MIN_CALL_ID_LEN and call_id in text:
            waits.append(earlier)
        if not is_read_only(_call_name(calls[earlier])):
            latest_write = earlier
    if latest_write is not None:
        waits.append(latest_write)
    return waits


def _fresh_request_id(request_id: str | Callable[[], str]) -> str:
    return request_id() if callable(request_id) else request_id


async def _dispatch_fresh_sequential(
    pending: list[tuple[int, dict[str, Any]]],
    effective_tools: set[str],
    workspace_id: str,
    persona: str,
    request_id: str | Callable[[], str],
    dispatch_fn: Callable[[dict[str, Any], set[str], str, str, str], Awaitable[dict[str, Any]]],
    on_fresh: Callable[[], None] | None,
) -> list[dict[str, Any]]:
    fresh: list[dict[str, Any]] = []
    for _index, call in pending:
        fresh.append(
            await dispatch_fn(
                call,
                effective_tools,
                workspace_id,
                persona,
                _fresh_request_id(request_id),
            )
        )
        if on_fresh is not None:
            on_fresh()
    return fresh


async def _dispatch_fresh_concurrent(
    calls: list[dict[str, Any]],
    pending: list[tuple[int, dict[str, Any]]],
    effective_tools: set[str],
    workspace_id: str,
    persona: str,
    request_id: str | Callable[[], str],
    dispatch_fn: Callable[[dict[str, Any], set[str], str, str, str], Awaitable[dict[str, Any]]],
    on_fresh: Callable[[], None] | None,
) -> list[dict[str, Any]]:
    """Run independent calls together. Writes and cited ids wait for earlier calls."""
    sem = asyncio.Semaphore(_tool_hop_concurrency())
    tasks: dict[int, asyncio.Task[dict[str, Any]]] = {}

    async def run(index: int, call: dict[str, Any]) -> dict[str, Any]:
        for earlier in _calls_to_wait_for(calls, index):
            if earlier in tasks:
                await tasks[earlier]
        async with sem:
            result = await dispatch_fn(
                call,
                effective_tools,
                workspace_id,
                persona,
                _fresh_request_id(request_id),
            )
        if on_fresh is not None:
            on_fresh()
        return result

    for index, call in pending:
        tasks[index] = asyncio.create_task(run(index, call))
    gathered = await asyncio.gather(*[tasks[index] for index, _call in pending])
    return list(gathered)


async def _dispatch_fresh_calls(
    calls: list[dict[str, Any]],
    repeats: list[bool],
    effective_tools: set[str],
    workspace_id: str,
    persona: str,
    request_id: str | Callable[[], str],
    dispatch_fn: Callable[[dict[str, Any], set[str], str, str, str], Awaitable[dict[str, Any]]],
    on_fresh: Callable[[], None] | None,
) -> list[dict[str, Any]]:
    pending = [(i, tc) for i, (tc, rep) in enumerate(zip(calls, repeats, strict=True)) if not rep]
    if not pending:
        return []
    if _tool_hop_concurrency() == 1:
        return await _dispatch_fresh_sequential(
            pending,
            effective_tools,
            workspace_id,
            persona,
            request_id,
            dispatch_fn,
            on_fresh,
        )
    return await _dispatch_fresh_concurrent(
        calls,
        pending,
        effective_tools,
        workspace_id,
        persona,
        request_id,
        dispatch_fn,
        on_fresh,
    )


async def dispatch_guarded_tool_calls(
    calls: list[dict[str, Any]],
    effective_tools: set[str],
    workspace_id: str,
    persona: str,
    request_id: str | Callable[[], str],
    guard: ToolRepeatGuard | None,
    *,
    dispatch_fn: Callable[
        [dict[str, Any], set[str], str, str, str], Awaitable[dict[str, Any]]
    ] = _dispatch_tool_call,
    on_fresh: Callable[[], None] | None = None,
    on_repeat: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run one hop. Independent reads overlap; writes wait; results stay in call order."""
    repeats = [guard is not None and guard.seen(tc) for tc in calls]
    fresh = await _dispatch_fresh_calls(
        calls,
        repeats,
        effective_tools,
        workspace_id,
        persona,
        request_id,
        dispatch_fn,
        on_fresh,
    )
    fresh_iter = iter(fresh)
    results: list[dict[str, Any]] = []
    for tc, rep in zip(calls, repeats, strict=True):
        if rep and guard is not None:
            results.append(guard.repeat_result(tc))
            _tool_repeat_suppressed.labels(workspace=workspace_id).inc()
            if on_repeat is not None:
                on_repeat(tc)
        else:
            result = next(fresh_iter)
            if guard is not None:
                guard.remember(tc, result)
            results.append(result)
    return results


async def attach_workspace_tools(
    req_body: dict[str, Any],
    effective_tools: list[str],
    bite_allowlist: set[str] | None,
    workspace_id: str,
    persona: str,
    default_tool_choice: Any,
    *,
    select_required_fn: Callable[[list[dict[str, Any]], set[str]], list[str] | None],
    log_prefix: str,
    target_model: str | None = None,
    allow_client_fallback: bool = False,
) -> bool:
    """Resolve, filter, and merge workspace + client tool schemas onto ``req_body``."""
    from portal.platform.inference.tool_registry import tool_registry  # noqa: PLC0415

    kb_turn: tuple[frozenset[str], str] | None = None
    if "kb_search" in effective_tools:
        kb_turn = resolve_named_kb_turn(
            _own_user_text(req_body.get("messages") or []).lower(), await _known_kb_ids()
        )
    kb_token = named_kb_turn.set(kb_turn) if kb_turn is not None else None
    try:
        offer_tools, required_tools, keep_client_tools = explicit_required_offer(
            req_body.get("messages", []),
            effective_tools,
            req_body.get("tool_choice"),
            select_required_fn,
        )
    finally:
        if kb_token is not None:
            named_kb_turn.reset(kb_token)
    owed_cad = cad_pending_delivery(
        req_body.get("messages", []), set(effective_tools), workspace_id
    )
    if owed_cad:
        offer_tools = list(dict.fromkeys([*offer_tools, *owed_cad]))
    if required_tools:
        req_body["tool_choice"] = "required"
        logger.info(
            "%s: workspace=%s explicit side-effect intent selected required tools=%s",
            log_prefix,
            workspace_id,
            required_tools,
        )
    await tool_registry.refresh()
    filter_bite_client_tools(
        req_body,
        bite_allowlist,
        effective_tools,
        tool_registry.list_tool_names(),
    )
    tools_array = tool_registry.get_openai_tools(offer_tools)
    client_tools = req_body.get("tools", []) if keep_client_tools else []
    if allow_client_fallback and not tools_array and bite_allowlist is not None and client_tools:
        tools_array = list(client_tools)
    if not tools_array:
        return False
    if client_tools:
        merge_client_tools(
            tools_array,
            client_tools,
            tool_registry.list_tool_names(),
            drop_portal_mirrors=bite_allowlist is None,
        )
    req_body["tools"] = tools_array
    req_body["messages"] = restore_tool_history(req_body.get("messages") or [])
    req_body["tool_choice"] = req_body.get("tool_choice") or default_tool_choice or "auto"
    choice = req_body["tool_choice"]
    if isinstance(choice, dict):
        named = (choice.get("function") or {}).get("name")
        if named not in {(tool.get("function") or {}).get("name") for tool in tools_array}:
            req_body["tool_choice"] = "required"
    if target_model is not None:
        logger.info(
            "%s: workspace=%s persona=%s model=%s exposed %d tools (merged)",
            log_prefix,
            workspace_id,
            persona or "(none)",
            target_model,
            len(tools_array),
        )
    else:
        logger.info(
            "%s: workspace=%s persona=%s exposed %d tools (merged)",
            log_prefix,
            workspace_id,
            persona,
            len(tools_array),
        )
    return True
