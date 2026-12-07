"""Recover explicit conversions of a uniquely identified prior CAD download."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import PurePosixPath
from typing import Any, cast
from urllib.parse import unquote, urlsplit

from portal.platform.inference.router.download_links import _published_urls
from portal.platform.inference.router.tools import _select_explicit_required_tools
from portal.platform.inference.router.user_text import own_user_text

_FORMAT = r"stl|3mf|obj|ply|step|stp"
_FILENAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*")
_SOURCE = re.compile(
    rf"\b({_FORMAT})\s+(?:file(?:name)?\s+)?(?:delivered|published|linked)\s+"
    r"(?:above|earlier|in the previous (?:answer|turn))\b",
    re.IGNORECASE,
)
_TARGET = re.compile(
    r"\b(?:(?:to_format|target_format)\s*=\s*['\"]?|to\s+)(stl|3mf|obj|ply)\b",
    re.IGNORECASE,
)


def _preceding_answer(messages: list[dict[str, Any]]) -> dict[str, Any]:
    seen_user = False
    for message in reversed(messages):
        if message.get("role") == "user":
            if seen_user:
                break
            seen_user = True
        elif seen_user and message.get("role") == "assistant":
            return cast(dict[str, Any], message)
    return {}


def _recover_cad_conversion(body: dict[str, Any], offered: set[str]) -> dict[str, Any] | None:
    """Resolve a conversion only when the user named the tool, source and target."""
    messages = body.get("messages") or []
    if _select_explicit_required_tools(messages, offered) != ["convert_cad"]:
        return None
    request = own_user_text(messages)
    source = _SOURCE.search(request)
    targets = {target.lower() for target in _TARGET.findall(request)}
    if not source or len(targets) != 1:
        return None
    source_suffix = "." + source.group(1).lower()
    names = {
        unquote(PurePosixPath(urlsplit(url).path).name)
        for url in _published_urls([_preceding_answer(messages)])
        if PurePosixPath(urlsplit(url).path).suffix.lower() == source_suffix
    }
    if len(names) != 1:
        return None
    filename = names.pop()
    if not _FILENAME.fullmatch(filename):
        return None
    return {
        "id": f"call_{uuid.uuid4().hex[:12]}",
        "type": "function",
        "function": {
            "name": "convert_cad",
            "arguments": json.dumps({"input_path": filename, "to_format": targets.pop()}),
        },
    }
