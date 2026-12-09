"""Render only source-backed spans as quotations in compliance answers."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing
from typing import Any

from portal.platform.inference.router.tool_repeat import (
    TOOL_RESULT_REFUSED_PREFIX,
    tool_result_was_truncated,
)
from portal.platform.inference.router.trace import note as trace_note
from portal.platform.verbatim import QUOTED_SPAN, normalize_verbatim

_SOURCE_TOOLS = {
    "compliance_read",
    "compliance_search",
    "compliance_requirement",
    "nerc_cip_requirement",
    "compliance_context",
}
_SCOPE_NOTICE = (
    "\n\nThis comparison is limited to the retrieved evidence and cannot certify compliance."
)
_NOTICE = "\n\nQuotation marks were removed from wording that could not be verified against the retrieved text."
_FAILED_READ_NOTICE = (
    "\n\nA source payload reported found/resolved=true, and a source read was cut or refused. "
    "Treat any no-results claim as unverified."
)
_POSITIVE_RESULT_NOTICE = (
    "\n\nThis turn's source results include found/resolved=true; any statement that nothing was "
    "found must account for that evidence."
)
_QUOTE_REQUIRED_NOTICE = (
    "\n\nCitation missing: this answer names a requirement but has no quoted span verified "
    "against this turn's tool text."
)
_REQUIREMENT_ID = re.compile(r"\b(CIP-\d{3}-[\w.]+\s+R\d+)\b", re.IGNORECASE)
_PART_ID = re.compile(
    r"\b(?P<part_id>CIP-\d{3}-[\w.]+\s+R\d+\s+Part\s+\d+(?:\.\d+)*)\b",
    re.IGNORECASE,
)
_MIN_VERIFIED_QUOTE_CHARS = 4
_IDENTITY_FIELDS = frozenset(
    {
        "id",
        "ref",
        "req_id",
        "requirement",
        "requirement_id",
        "requirement_ids",
        "leaves",
        "section_id",
    }
)


def is_compliance_workspace(workspace_id: str) -> bool:
    return workspace_id.split("::", maxsplit=1)[0] == "auto-compliance"


def _part_sources(payload: dict[str, Any]) -> Iterator[tuple[str, str]]:
    valid_at = payload.get("valid_at")
    if not isinstance(valid_at, str) or not valid_at:
        return
    parts = payload.get("parts")
    candidates = parts if isinstance(parts, list) else []
    if not candidates and payload.get("verbatim_text"):
        candidates = [payload]
    for part in candidates:
        if not isinstance(part, dict):
            continue
        identity = str(part.get("id") or part.get("req_id") or part.get("part_id") or "")
        match = _PART_ID.fullmatch(identity.strip())
        text = part.get("verbatim_text")
        if match is None or not isinstance(text, str) or not text:
            continue
        standard = part.get("standard")
        if (
            isinstance(standard, str)
            and standard.casefold() != match.group("part_id").split()[0].casefold()
        ):
            continue
        effectivity = part.get("effectivity")
        if isinstance(effectivity, dict):
            valid_from = str(effectivity.get("valid_from") or "")
            valid_to = str(effectivity.get("valid_to") or "")
            if valid_from and valid_at < valid_from:
                continue
            if valid_to and valid_at >= valid_to:
                continue
        yield re.sub(r"\s+", " ", match.group("part_id")).upper(), text


def _attributed_part_id(text: str, quote: re.Match[str]) -> str:
    line_start = text.rfind("\n", 0, quote.start()) + 1
    line_end = text.find("\n", quote.end())
    if line_end < 0:
        line_end = len(text)
    line = text[line_start:line_end]
    citations = list(_PART_ID.finditer(line))
    if not citations:
        return ""
    quote_start = quote.start() - line_start
    distances = [min(abs(quote_start - c.start()), abs(quote_start - c.end())) for c in citations]
    nearest = min(distances)
    identities = {
        re.sub(r"\s+", " ", citation.group("part_id")).upper()
        for citation, distance in zip(citations, distances, strict=True)
        if distance == nearest
    }
    return next(iter(identities)) if len(identities) == 1 else ""


def _payload_facts(payload: Any) -> tuple[bool, set[str]]:
    positive = False
    requirement_ids: set[str] = set()

    def visit(value: Any) -> None:
        nonlocal positive
        if isinstance(value, dict):
            standard = value.get("standard")
            requirement = value.get("requirement")
            if isinstance(standard, str) and isinstance(requirement, str):
                requirement_ids.update(
                    match.group(1).upper()
                    for match in _REQUIREMENT_ID.finditer(f"{standard} {requirement}")
                )
            for key, child in value.items():
                lowered = str(key).casefold()
                if lowered in {"found", "resolved"} and child is True:
                    positive = True
                if lowered in _IDENTITY_FIELDS:
                    for item in _strings(child):
                        requirement_ids.update(
                            match.group(1).upper() for match in _REQUIREMENT_ID.finditer(item)
                        )
                visit(child)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(payload)
    return positive, requirement_ids


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


class ComplianceQuotes:
    """Ground displayed quotes against text returned by this turn's source tools."""

    def __init__(self) -> None:
        self.part_sources: dict[str, set[str]] = {}
        self.requirement_ids: set[str] = set()
        self.changed = False
        self.pending = ""
        self.source_tools_seen = False
        self.positive_result_seen = False
        self.positive_result_with_failed_read = False
        self.requirement_named = False
        self.verified_quote_seen = False
        self._observed: dict[int, tuple[bool, set[str]]] = {}

    def _apply_facts(self, facts: tuple[bool, set[str]]) -> None:
        positive, requirement_ids = facts
        if positive and not self.positive_result_seen:
            trace_note(compliance_positive_source_result=True)
        self.positive_result_seen |= positive
        self.requirement_ids.update(requirement_ids)

    def _failed_read(self) -> None:
        self.positive_result_with_failed_read |= self.positive_result_seen
        trace_note(compliance_source_read_failed=True)
        if self.positive_result_with_failed_read:
            trace_note(compliance_positive_result_with_failed_read=True)

    def observe_results(self, results: list[dict[str, Any]]) -> None:
        """Keep source facts before budgeting without grounding against hidden text."""
        for result in results:
            if result.get("name") not in _SOURCE_TOOLS:
                continue
            self.source_tools_seen = True
            try:
                payload = json.loads(result.get("content") or "{}")
            except (TypeError, ValueError, RecursionError):
                payload = None
            self._observed[id(result)] = _payload_facts(payload)

    def add_results(self, results: list[dict[str, Any]]) -> None:
        for result in results:
            if result.get("name") not in _SOURCE_TOOLS:
                continue
            self.source_tools_seen = True
            observed = self._observed.pop(id(result), None)
            if observed is not None:
                self._apply_facts(observed)
            content = result.get("content")
            if not isinstance(content, str) or not content:
                self._failed_read()
                continue
            if content.startswith(TOOL_RESULT_REFUSED_PREFIX) or tool_result_was_truncated(content):
                self._failed_read()
                continue
            try:
                payload = json.loads(content)
            except (TypeError, ValueError, RecursionError):
                self._failed_read()
                continue
            if not isinstance(payload, dict):
                self._failed_read()
                continue
            self._apply_facts(_payload_facts(payload))
            if payload.get("error"):
                self._failed_read()
                continue
            for part_id, source in _part_sources(payload):
                self.part_sources.setdefault(part_id, set()).add(normalize_verbatim(source))

    def clean(self, text: str) -> str:
        folded_text = " ".join(normalize_verbatim(text).upper().split())
        if any(requirement_id in folded_text for requirement_id in self.requirement_ids):
            self.requirement_named = True

        def replace(match: re.Match[str]) -> str:
            words = match.group(1) or match.group(2)
            folded = normalize_verbatim(words).rstrip(".,")
            part_id = _attributed_part_id(text, match)
            if (
                len(folded) >= _MIN_VERIFIED_QUOTE_CHARS
                and part_id in self.part_sources
                and any(folded in source for source in self.part_sources[part_id])
            ):
                self.verified_quote_seen = True
                return match.group()
            self.changed = True
            return words

        return QUOTED_SPAN.sub(replace, text)

    def finish(self) -> str:
        tail = self.clean(self.pending)
        self.pending = ""
        notices = []
        if self.source_tools_seen or self.part_sources:
            notices.append(_SCOPE_NOTICE)
        if self.changed:
            notices.append(_NOTICE)
        if self.positive_result_with_failed_read:
            notices.append(_FAILED_READ_NOTICE)
        elif self.positive_result_seen:
            notices.append(_POSITIVE_RESULT_NOTICE)
        if self.requirement_named and not self.verified_quote_seen:
            trace_note(compliance_requirement_quote_missing=True)
            notices.append(_QUOTE_REQUIRED_NOTICE)
        return tail + "".join(notices)

    async def frames(self, frames: AsyncGenerator[bytes, None]) -> AsyncGenerator[bytes, None]:
        """Keep complete quote spans together across content deltas."""
        template: dict[str, Any] | None = None
        async with aclosing(frames):
            async for frame in frames:
                event = _read_event(frame) if self.source_tools_seen or self.part_sources else {}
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
