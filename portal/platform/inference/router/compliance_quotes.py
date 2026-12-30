"""Render only source-backed spans as quotations in compliance answers."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, Iterable, Iterator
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
#: A Part named by number alone, as a heading or bullet label writes it: ``(Parts 2.1 & 2.2)``.
_BARE_PART_ID = re.compile(
    r"\bParts?\s+(?P<numbers>\d+(?:\.\d+)*(?:(?:\s*(?:&|/|,)\s*|\s+(?:and|or)\s+)\d+(?:\.\d+)*)*)",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d+(?:\.\d+)*")
_MIN_VERIFIED_QUOTE_CHARS = 4
_MIN_IDENTIFYING_QUOTE_WORDS = 3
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


def _canonical_part_id(value: str) -> str:
    return re.sub(r"\s+", " ", value).upper()


def _requirement_part_sources(payload: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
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
        yield _canonical_part_id(match.group("part_id")), match.group("part_id"), text


def _read_part_sources(payload: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    """``compliance_read`` units, keyed by the address asked for, never by the row's ties."""
    if payload.get("resolved") is not True:
        return
    units = payload.get("units")
    if not isinstance(units, list):
        return
    asked = str(payload.get("address") or payload.get("ref") or "").strip()
    for unit in units:
        if not isinstance(unit, dict):
            continue
        identity = str(unit.get("requirement_id") or asked).strip()
        text = unit.get("text")
        if not isinstance(text, str) or not text:
            continue
        match = _PART_ID.fullmatch(identity)
        if match is not None:
            yield _canonical_part_id(match.group("part_id")), match.group("part_id"), text


def _part_sources(payload: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    yield from _requirement_part_sources(payload)
    yield from _read_part_sources(payload)


def _line_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    return line_start, len(text) if line_end < 0 else line_end


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _occurrences(needle: str, haystack: str) -> Iterator[int]:
    start = haystack.find(needle)
    while start >= 0:
        yield start
        start = haystack.find(needle, start + 1)


def _inside(match: re.Match[str], quoted: list[tuple[int, int]]) -> bool:
    return any(start <= match.start() and match.end() <= end for start, end in quoted)


def _citations(matches: list[tuple[int, int, set[str]]], at: int | None) -> set[str] | None:
    """The cited Parts, from the reference nearest the quote; ``at=None`` merges them all."""
    if not matches:
        return None
    if at is None:
        return set().union(*(ids for _, _, ids in matches))
    distances = [min(abs(at - start), abs(at - end)) for start, end, _ in matches]
    tied = [ids for (_, _, ids), d in zip(matches, distances, strict=True) if d == min(distances)]
    return set().union(*tied)


def _line_citations(line: str, at: int | None = None) -> set[str] | None:
    """Parts the answer cites in its own words on a line, never one inside quoted text."""
    quoted = [(span.start(), span.end()) for span in QUOTED_SPAN.finditer(line)]
    full = [
        (match.start(), match.end(), {_canonical_part_id(match.group("part_id"))})
        for match in _PART_ID.finditer(line)
        if not _inside(match, quoted)
    ]
    if full:
        return _citations(full, at)
    bare = [
        (match.start(), match.end(), set(_NUMBER.findall(match.group("numbers"))))
        for match in _BARE_PART_ID.finditer(line)
        if not _inside(match, quoted)
    ]
    return _citations([entry for entry in bare if entry[2]], at)


def _resolved(cited: set[str], grounded: Iterable[str]) -> set[str]:
    """Cited addresses resolved against the Parts this turn delivered, sub-items included."""
    resolved: set[str] = set()
    for name in cited:
        while True:
            if name in grounded:
                resolved.add(name)
                break
            hits = {part_id for part_id in grounded if part_id.endswith(f" PART {name}")}
            if len(hits) == 1:
                resolved |= hits
                break
            if "." not in name:
                break
            name = name.rsplit(".", 1)[0]
    return resolved


def _enclosing_citations(text: str, line_start: int, indent: int) -> set[str] | None:
    """Part references on the heading or bullet label the quoted line sits under."""
    position = line_start
    bound = indent
    while position > 0:
        previous_end = position - 1
        start = text.rfind("\n", 0, previous_end) + 1
        line = text[start:previous_end]
        position = start
        stripped = line.strip()
        if not stripped:
            continue
        heading = stripped.startswith("#")
        if not heading and _indent(line) >= bound:
            continue
        cited = _line_citations(line)
        if cited is not None:
            return cited
        if heading:
            return None
        bound = _indent(line)
    return None


def _attributed_part_ids(text: str, quote: re.Match[str]) -> set[str] | None:
    """The Parts the answer attributes this quote to; ``None`` when it attributes none."""
    line_start, line_end = _line_bounds(text, quote.start(), quote.end())
    line = text[line_start:line_end]
    cited = _line_citations(line, quote.start() - line_start)
    if cited is not None:
        return cited
    return _enclosing_citations(text, line_start, _indent(line))


def _enumeration_lead_in(folded: str, sources: Iterable[str]) -> bool:
    """Whether the Part only ever continues the span with an enumeration the quote drops."""
    for source in sources:
        for start in _occurrences(folded, source):
            end = start + len(folded)
            if source[end : end + 1] != ":":
                return False
    return True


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


def _prior_quotes(messages: Any) -> set[str]:
    spans: set[str] = set()
    if not isinstance(messages, list):
        return spans
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        content = message.get("content")
        if not isinstance(content, str):
            continue
        for match in QUOTED_SPAN.finditer(content):
            folded = normalize_verbatim(match.group(1) or match.group(2) or "").rstrip(".,")
            if len(folded) >= _MIN_VERIFIED_QUOTE_CHARS:
                spans.add(folded)
    return spans


class ComplianceQuotes:
    """Ground displayed quotes against text returned by this turn's source tools."""

    def __init__(self, messages: Any = None) -> None:
        self.part_sources: dict[str, set[str]] = {}
        self.part_labels: dict[str, str] = {}
        self.prior_quotes = _prior_quotes(messages)
        self.requirement_ids: set[str] = set()
        self.changed = False
        self.pending = ""
        self.source_tools_seen = False
        self.positive_result_seen = False
        self.positive_result_with_failed_read = False
        self.requirement_named = False
        self.verified_quote_seen = False
        self.verified_quotes: list[tuple[str, str]] = []
        self.heading_seen = False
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
            for part_id, label, source in _part_sources(payload):
                self.part_sources.setdefault(part_id, set()).add(normalize_verbatim(source))
                self.part_labels.setdefault(part_id, label)

    def add_evidence_packet(self, packet: dict[str, Any]) -> None:
        """Bind one-shot packet text to the Part identities carried with it."""
        units: list[dict[str, str]] = []
        for source in packet.get("sources", []):
            if not isinstance(source, dict) or not isinstance(source.get("text"), str):
                continue
            identities = source.get("requirement_ids") or []
            units.extend(
                {"requirement_id": identity, "text": source["text"]}
                for identity in identities
                if isinstance(identity, str) and identity
            )
        payload = {
            "resolved": bool(units),
            "ref": packet.get("references", []),
            "requirement_ids": packet.get("requirement_ids", []),
            "units": units,
        }
        self.add_results(
            [{"name": "compliance_context", "content": json.dumps(payload, ensure_ascii=False)}]
        )

    def _identifies_one_part(self, folded: str) -> str | None:
        """Unattributed: a Part's own words, enough of them, and not a dropped enumeration."""
        if len(folded.split()) < _MIN_IDENTIFYING_QUOTE_WORDS:
            return None
        bearing = [
            (part_id, sources)
            for part_id, sources in self.part_sources.items()
            if any(folded in source for source in sources)
        ]
        if len(bearing) != 1 or _enumeration_lead_in(folded, bearing[0][1]):
            return None
        return self.part_labels.get(bearing[0][0], bearing[0][0])

    def _verified(self, text: str, quote: re.Match[str], folded: str) -> str | None:
        if any(folded in known for known in self.prior_quotes):
            return "earlier in this conversation"
        cited = _attributed_part_ids(text, quote)
        if cited is None:
            return self._identifies_one_part(folded)
        for part_id in sorted(_resolved(cited, self.part_sources)):
            if any(folded in source for source in self.part_sources.get(part_id, ())):
                return self.part_labels.get(part_id, part_id)
        return None

    def clean(self, text: str) -> str:
        if "quoted sources:" in text.lower():
            self.heading_seen = True
        folded_text = " ".join(normalize_verbatim(text).upper().split())
        if any(requirement_id in folded_text for requirement_id in self.requirement_ids):
            self.requirement_named = True

        def replace(match: re.Match[str]) -> str:
            words = match.group(1) or match.group(2)
            folded = normalize_verbatim(words).rstrip(".,")
            label = (
                self._verified(text, match, folded)
                if len(folded) >= _MIN_VERIFIED_QUOTE_CHARS
                else None
            )
            if label is not None:
                self.verified_quote_seen = True
                if not any(known == words for known, _ in self.verified_quotes):
                    self.verified_quotes.append((words, label))
                return match.group()
            self.changed = True
            return words

        return QUOTED_SPAN.sub(replace, text)

    def _sources_section(self) -> str:
        if not self.verified_quotes or self.heading_seen:
            return ""
        lines = [f'- "{quote}"  ({label})' for quote, label in self.verified_quotes]
        return "\n\nQuoted sources:\n" + "\n".join(lines)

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
        return tail + self._sources_section() + "".join(notices)

    async def frames(self, frames: AsyncGenerator[bytes, None]) -> AsyncGenerator[bytes, None]:
        """Keep complete quote spans together across content deltas."""
        template: dict[str, Any] | None = None
        async with aclosing(frames):
            async for frame in frames:
                event = _read_event(frame)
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
