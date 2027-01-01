"""Turn provenance: one closing line that separates looked-up facts from model memory."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from portal.platform.inference.router.tool_repeat import (
    TOOL_RESULT_REFUSED_PREFIX,
    is_read_only,
)
from portal.platform.inference.router.trace import tool_result_failed

_LOOKED_UP_NOTICE = (
    "\n\nProvenance: looked up this turn: {names}. Everything else in this answer "
    "was not looked up in this turn."
)
_MEMORY_NOTICE = (
    "\n\nProvenance: no lookup or source read ran in this turn — the specific facts "
    "and identifiers in this answer are from the model's memory."
)
_FAILED_NOTE = " {n} lookup attempt(s) failed and are not counted as sources."
# Identifier shapes gate only the no-lookup warning; a lookup is reported by execution.
_IDENT = re.compile(
    r"(?<![A-Za-z0-9_])(?:T\d{4}(?:\.\d{3})?|[A-Z]{2,12}-\d{2}[\d.]*)(?![A-Za-z0-9_])"
)
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_URL = re.compile(r"https?://\S+|ftp://\S+", re.IGNORECASE)
_MD_LINK_TARGET = re.compile(r"\]\([^)]*\)")


def _keep_identifier_code(match: re.Match[str]) -> str:
    inner = match.group(1).strip()
    return inner if _IDENT.fullmatch(inner) else " "


def _prose(text: str) -> str:
    """Fenced code, ordinary inline code, URLs, and link targets dropped."""
    kept: list[str] = []
    fence = ""
    for line in text.split("\n"):
        if hit := _FENCE.match(line):
            tok = hit.group(1)
            fence = (
                "" if fence and tok[0] == fence[0] and len(tok) >= len(fence) else (fence or tok)
            )
            continue
        if not fence:
            kept.append(line)
    prose = _INLINE_CODE.sub(_keep_identifier_code, "\n".join(kept))
    return _MD_LINK_TARGET.sub(" ", _URL.sub(" ", prose))


def has_identifier_prose(text: str) -> bool:
    """True when the prose names an identifier-shaped specific fact."""
    return bool(text) and _IDENT.search(_prose(text)) is not None


def _failed(result: dict[str, Any]) -> bool:
    """True when a tool-role message reports a failed lookup; unreadable content does not."""
    content = result.get("content")
    if not isinstance(content, str):
        return False
    if content.startswith(TOOL_RESULT_REFUSED_PREFIX):
        return True
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return False
    return tool_result_failed(parsed)


def _lookup_names(
    calls: Sequence[dict[str, Any]], results: Sequence[dict[str, Any]]
) -> tuple[list[str], int]:
    """Deduped names of read-only lookups that succeeded, and the failed attempts."""
    named: list[str] = []
    failed = 0
    for call, result in zip(calls, results, strict=False):
        name = str((call.get("function") or {}).get("name") or "")
        if not name or not is_read_only(name):
            continue
        if _failed(result):
            failed += 1
        elif name not in named:
            named.append(name)
    return named, failed


def provenance_footer(
    text: str, calls: Sequence[dict[str, Any]], results: Sequence[dict[str, Any]]
) -> str:
    """The turn's provenance line for a finished answer, or '' when nothing needs saying."""
    if not isinstance(text, str) or not text.strip():
        return ""
    named, failed = _lookup_names(calls, results)
    if named:
        footer = _LOOKED_UP_NOTICE.format(names=", ".join(named))
        if failed:
            footer += _FAILED_NOTE.format(n=failed)
        return footer
    if not has_identifier_prose(text):
        return ""
    if failed:
        return _MEMORY_NOTICE + _FAILED_NOTE.format(n=failed)
    return _MEMORY_NOTICE
