"""Render only source-backed spans as quotations in compliance answers."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing
from typing import Any

from portal.platform.verbatim import QUOTED_SPAN, normalize_verbatim

_SOURCE_TOOLS = {
    "compliance_read",
    "compliance_search",
    "compliance_requirement",
    "nerc_cip_requirement",
    "compliance_context",
}
_SOURCE_FIELDS = {"text", "verbatim_text"}
_SCOPE_NOTICE = (
    "\n\nThis comparison is limited to the retrieved evidence and cannot certify compliance."
)
_NOTICE = "\n\nQuotation marks were removed from wording that could not be verified against the retrieved text."


def is_compliance_workspace(workspace_id: str) -> bool:
    return workspace_id.split("::", maxsplit=1)[0] == "auto-compliance"


def _source_texts(payload: Any) -> Iterator[str]:
    if isinstance(payload, dict):
        for key, value in payload.items():
            if key in _SOURCE_FIELDS and isinstance(value, str):
                yield normalize_verbatim(value)
            elif isinstance(value, (dict, list)):
                yield from _source_texts(value)
    elif isinstance(payload, list):
        for item in payload:
            yield from _source_texts(item)


class ComplianceQuotes:
    """Ground displayed quotes against text returned by this turn's source tools."""

    def __init__(self) -> None:
        self.sources: set[str] = set()
        self.changed = False
        self.pending = ""

    def add_results(self, results: list[dict[str, Any]]) -> None:
        for result in results:
            if result.get("name") not in _SOURCE_TOOLS:
                continue
            try:
                payload = json.loads(result.get("content") or "{}")
            except (TypeError, ValueError, RecursionError):
                continue
            if isinstance(payload, dict) and not payload.get("error"):
                self.sources.update(_source_texts(payload))

    def clean(self, text: str) -> str:
        if not self.sources:
            return text

        def replace(match: re.Match[str]) -> str:
            words = match.group(1) or match.group(2)
            folded = normalize_verbatim(words).rstrip(".,")
            if folded and any(folded in source for source in self.sources):
                return match.group()
            self.changed = True
            return words

        return QUOTED_SPAN.sub(replace, text)

    def finish(self) -> str:
        tail = self.clean(self.pending)
        self.pending = ""
        if not self.sources:
            return tail
        return tail + _SCOPE_NOTICE + (_NOTICE if self.changed else "")

    async def frames(self, frames: AsyncGenerator[bytes, None]) -> AsyncGenerator[bytes, None]:
        """Keep complete quote spans together across content deltas."""
        template: dict[str, Any] | None = None
        async with aclosing(frames):
            async for frame in frames:
                event = _read_event(frame) if self.sources else {}
                choices = event.get("choices") or []
                choice = choices[0] if choices else {}
                delta = choice.get("delta") or {}
                content = delta.get("content")
                if isinstance(content, str):
                    del delta["content"]
                    template = event
                    self.pending += content
                    lines, separator, self.pending = self.pending.rpartition("\n")
                    if separator:
                        yield _content_frame(template, self.clean(lines) + separator)
                    if not (delta or choice.get("finish_reason") or event.get("usage")):
                        continue
                    frame = f"data: {json.dumps(event)}\n\n".encode()

                if template is not None and (
                    choice.get("finish_reason") or frame.strip() == b"data: [DONE]"
                ):
                    tail = self.finish()
                    if tail:
                        yield _content_frame(template, tail)
                    template = None
                yield frame
        if template is not None:
            tail = self.finish()
            if tail:
                yield _content_frame(template, tail)


def _read_event(frame: bytes) -> dict[str, Any]:
    if frame.startswith(b"data: {"):
        try:
            event = json.loads(frame[6:])
        except ValueError:
            return {}
        if isinstance(event, dict):
            return event
    return {}


def _content_frame(template: dict[str, Any], text: str) -> bytes:
    envelope: dict[str, Any] = {
        key: template[key] for key in ("id", "object", "created", "model") if key in template
    }
    envelope["choices"] = [{"index": 0, "delta": {"content": text}, "finish_reason": None}]
    return f"data: {json.dumps(envelope)}\n\n".encode()
