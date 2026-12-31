"""Render only source-backed spans as quotations in compliance answers."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, Iterable, Iterator
from contextlib import aclosing
from typing import Any

from portal.platform.inference.router.tool_repeat import (
    TOOL_RESULT_REFUSED_PREFIX,
    TOOL_RESULT_TRUNCATED_PREFIX,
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
    "compliance_ask",
}
_TEXT_FIELDS = ("text", "verbatim_text", "measure_text")
_LABEL_FIELDS = ("document_title", "document", "logical_id", "title", "path", "headings")
_SCOPE_NOTICE = (
    "\n\nThis comparison is limited to the retrieved evidence and cannot certify compliance."
)
UNVERIFIED_QUOTE_TAG = " [not verified against the retrieved sources]"
_UNVERIFIED_NOTICE = (
    "\n\nQuotations marked [not verified against the retrieved sources] do not appear in any "
    "source retrieved this turn; do not cite them as library text."
)
#: Leaving words out can drop an exception no word list would catch, so the reader is told.
SHORTENED_QUOTE_TAG = " [shortened, see the full text]"
_SHORTENED_NOTICE = (
    "\n\nQuotations marked [shortened, see the full text] leave out words from the source. "
    "Read the full text before relying on them."
)
ECHO_QUOTE_TAG = " [your wording, not confirmed as library text]"
_ECHO_NOTICE = (
    "\n\nQuotations marked [your wording, not confirmed as library text] repeat your own words; "
    "they were not confirmed against this turn's retrieved sources."
)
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
_RANKED_SEARCH_NOTICE = (
    "\n\nA ranked compliance search is not exhaustive and cannot establish that a source is "
    "absent from the library."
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
_TOKEN = re.compile(r"[a-z0-9]+")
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
_ELLIPSIS = re.compile(r"\[\s*(?:\.{3}|…)\s*\]|\.{3}|…")
#: An ellipsis may shorten a quote but not flip it: a gap carrying a negation is never faithful.
_NEGATION = re.compile(r"\b(?:not|no|never|neither|nor|none|nothing|without)\b", re.IGNORECASE)
_CLAUSE_BOUNDARY = re.compile(r"[.!?;:]")
_MIN_ELLIPSIS_FRAGMENT_CHARS = 16
#: An echo may omit words but keeps at least half of a contiguous span of the asker's text.
_ECHO_WINDOW_FACTOR = 2
#: A multi-level section number ("3.5.1.1") is a droppable list marker, not source wording.
_SECTION_MARKER = re.compile(r"(?<![\d.])\d+(?:\.\d+){2,}(?![\d.])")
#: An inline section-id citation is opaque to a reader; rewrite it to the retrieved source's label.
_SECTION_CITE = re.compile(r"\b[ci]section-[0-9a-f]{16,}\b")
#: The short cite token a tool puts on a section's text (addressing.cite_as) is equally opaque.
_CITE_TOKEN = re.compile(r"\b([RO])-([0-9a-f]{6})\b", re.IGNORECASE)
#: The bracketed form the tool header writes (``[cite O-…]``), with any section refs the model adds.
_CITE_BRACKET = re.compile(r"\[cite\s+([RO]-[0-9a-f]{6})\b[^\]]*\]", re.IGNORECASE)
_SECTION_OR_CITE = re.compile(
    f"{_CITE_BRACKET.pattern}|{_SECTION_CITE.pattern}|{_CITE_TOKEN.pattern}", re.IGNORECASE
)
_SECTION_LABEL_DOC_FIELDS = ("document_title", "document", "logical_id")
_SECTION_LABEL_PATH_FIELDS = ("path", "headings", "title", "section")


def _cite_token_key(token: str) -> str:
    letter, _, hex_part = token.strip().partition("-")
    return f"{letter.upper()}-{hex_part.lower()}"


def _section_hash(section_id: str) -> str:
    prefix, _, tail = section_id.strip().partition("-")
    return tail if prefix in {"csection", "isection"} else ""


def _section_label(item: dict[str, Any]) -> str:
    doc = next(
        (str(item[k]).strip() for k in _SECTION_LABEL_DOC_FIELDS if str(item.get(k) or "").strip()),
        "",
    )
    path = next(
        (
            str(item[k]).strip()
            for k in _SECTION_LABEL_PATH_FIELDS
            if str(item.get(k) or "").strip()
        ),
        "",
    )
    return " / ".join(part for part in (doc, path) if part)


def is_compliance_workspace(workspace_id: str) -> bool:
    return workspace_id.split("::", maxsplit=1)[0] == "auto-compliance"


def _canonical_part_id(value: str) -> str:
    return re.sub(r"\s+", " ", value).upper()


def _part_identity(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    match = _PART_ID.fullmatch(value.strip())
    return _canonical_part_id(match.group("part_id")) if match else ""


def _label_of(item: dict[str, Any]) -> str:
    for key in _LABEL_FIELDS:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "retrieved document"


def _part_in_force(part: dict[str, Any], identity: str, valid_at: str) -> bool:
    standard = part.get("standard")
    if isinstance(standard, str) and standard.casefold() != identity.split()[0].casefold():
        return False
    # An undated read serves the text now in force; only a dated query can fall outside it.
    if not valid_at:
        return True
    effectivity = part.get("effectivity")
    if not isinstance(effectivity, dict):
        return True
    valid_from = str(effectivity.get("valid_from") or "")
    valid_to = str(effectivity.get("valid_to") or "")
    return not ((valid_from and valid_at < valid_from) or (valid_to and valid_at >= valid_to))


def _source_entries(payload: Any, *, valid_at: str = "") -> Iterator[tuple[str, str, str, str]]:
    """Every source text in a tool payload; only a Part's own text is Part-bound."""
    if isinstance(payload, list):
        for item in payload:
            yield from _source_entries(item, valid_at=valid_at)
        return
    if not isinstance(payload, dict):
        return
    label = _label_of(payload)
    identity = _part_identity(payload.get("id") or payload.get("requirement_id"))
    for field in _TEXT_FIELDS:
        text = payload.get(field)
        if not isinstance(text, str) or not text:
            continue
        if identity and not _part_in_force(payload, identity, valid_at):
            continue
        if field == "measure_text":
            measure_label = f"{identity or label} — Measures"
            yield "", measure_label, text, field
        elif identity:
            yield identity, identity, text, field
        else:
            yield "", label, text, field
    for key, child in payload.items():
        if key in _TEXT_FIELDS:
            continue
        if isinstance(child, (dict, list)):
            yield from _source_entries(child, valid_at=valid_at)


def _field_value_visible(content: str, field: str, value: str) -> bool:
    key = re.escape(json.dumps(field, ensure_ascii=False))
    for ascii_only in (False, True):
        token = json.dumps(value, ensure_ascii=ascii_only)
        if len(token) > len(content):
            continue
        start = content.find(token)
        while start >= 0:
            prefix = content[max(0, start - len(key) - 8) : start]
            if re.search(key + r"\s*:\s*$", prefix):
                return True
            start = content.find(token, start + len(token))
    return False


def _line_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    return line_start, len(text) if line_end < 0 else line_end


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _blockquote_content(line: str) -> str | None:
    stripped = line.lstrip()
    if not stripped.startswith(">"):
        return None
    return stripped[1:].lstrip()


def _split_trailing_blockquote(lines: str) -> tuple[str, str]:
    """Split off a trailing blockquote run so streaming keeps the whole passage together."""
    parts = lines.split("\n")
    i = len(parts)
    while i > 0 and _blockquote_content(parts[i - 1]) is not None:
        i -= 1
    return "\n".join(parts[:i]), "\n".join(parts[i:])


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
    """Addresses the answer cites in its own words on a line, never one inside quoted text."""
    quoted = [(span.start(), span.end()) for span in QUOTED_SPAN.finditer(line)]
    full = [
        (match.start(), match.end(), {_canonical_part_id(match.group("part_id"))})
        for match in _PART_ID.finditer(line)
        if not _inside(match, quoted)
    ]
    if full:
        return _citations(full, at)
    requirement = [
        (match.start(), match.end(), {_canonical_part_id(match.group(1))})
        for match in _REQUIREMENT_ID.finditer(line)
        if not _inside(match, quoted)
    ]
    if requirement:
        return _citations(requirement, at)
    bare = [
        (match.start(), match.end(), set(_NUMBER.findall(match.group("numbers"))))
        for match in _BARE_PART_ID.finditer(line)
        if not _inside(match, quoted)
    ]
    return _citations([entry for entry in bare if entry[2]], at)


def _resolved(cited: set[str], grounded: Iterable[str]) -> set[str]:
    """Cited addresses resolved against the Parts this turn delivered, sub-items included."""
    resolved: set[str] = set()
    delivered = set(grounded)
    for name in cited:
        if _REQUIREMENT_ID.fullmatch(name):
            resolved |= {part_id for part_id in delivered if part_id.startswith(f"{name} PART ")}
            continue
        while True:
            if name in delivered:
                resolved.add(name)
                break
            hits = {part_id for part_id in delivered if part_id.endswith(f" PART {name}")}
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


def _gap_faithful(gap: str) -> bool:
    return _NEGATION.search(gap) is None and _CLAUSE_BOUNDARY.search(gap) is None


def _quote_in_source(folded: str, source: str) -> bool:
    """The source's own words, whole or shortened; ``_verbatim`` tells the two apart."""
    if not folded:
        return False
    # The quote may leave out a list number the source carries, never change or add one.
    unnumbered = " ".join(_SECTION_MARKER.sub(" ", source).split())
    return _verbatim(folded, source) or any(
        _verbatim(folded, text) or _elided(folded, text) for text in (source, unnumbered)
    )


def _find_words(words: str, source: str, pos: int = 0) -> int:
    """Where whole words of the source start, so a cut inside a word is no match."""
    head = r"(?<!\w)" if words[0].isalnum() else ""
    tail = r"(?!\w)" if words[-1].isalnum() else ""
    match = re.compile(head + re.escape(words) + tail).search(source, pos)
    return match.start() if match else -1


def _verbatim(folded: str, source: str) -> bool:
    return bool(folded) and _find_words(folded, source) >= 0


def _elided(folded: str, source: str) -> bool:
    fragments = [frag.strip() for frag in _ELLIPSIS.split(folded) if frag.strip()]
    if len(fragments) < 2:
        return False
    pos = 0
    for index, frag in enumerate(fragments):
        if len(frag) < _MIN_ELLIPSIS_FRAGMENT_CHARS:
            return False
        start = _find_words(frag, source, pos)
        if start < 0:
            return False
        if index and not _gap_faithful(source[pos:start]):
            return False
        pos = start + len(frag)
    return True


def _is_dense_subsequence(words: list[str], source_words: list[str]) -> bool:
    """Ordered words within a window of at most ``_ECHO_WINDOW_FACTOR`` x the quote length."""
    count = len(words)
    if not count:
        return False
    limit = _ECHO_WINDOW_FACTOR * count
    total = len(source_words)
    for start in range(total):
        if source_words[start] != words[0]:
            continue
        index = 1
        pos = start + 1
        end = min(total, start + limit)
        while index < count and pos < end:
            if source_words[pos] == words[index]:
                index += 1
            pos += 1
        if index == count:
            return True
    return False


def is_asker_echo(folded: str, user_texts: Iterable[str]) -> bool:
    """Whether a folded span repeats the asker's own words densely enough to be an echo."""
    words = _TOKEN.findall(folded)
    return any(
        _is_dense_subsequence(words, _TOKEN.findall(normalize_verbatim(text)))
        for text in user_texts
    )


def _is_address(folded: str) -> bool:
    """A bare requirement/Part address is a label, not a claim about the source's words."""
    return bool(_PART_ID.fullmatch(folded) or _REQUIREMENT_ID.fullmatch(folded))


class ComplianceQuotes:
    """Ground displayed quotes against text returned by this turn's source tools."""

    def __init__(self) -> None:
        self.part_sources: dict[str, set[str]] = {}
        self.part_labels: dict[str, str] = {}
        self.other_sources: dict[str, str] = {}
        self.section_labels: dict[str, str] = {}
        self.cite_labels: dict[str, str] = {}
        self.requirement_ids: set[str] = set()
        self.changed = False
        self.pending = ""
        self.source_tools_seen = False
        self.ranked_search_seen = False
        self.positive_result_seen = False
        self.positive_result_with_failed_read = False
        self.requirement_named = False
        self.requirement_invoked = False
        self.verified_quote_seen = False
        self.echo_marked = False
        self.shortened = False
        self.verified_quotes: list[tuple[str, str]] = []
        self.heading_seen = False
        self._observed: dict[int, tuple[tuple[bool, set[str]], Any]] = {}
        self.omitted_source_labels: set[str] = set()
        self._in_details = False
        self.user_words: list[list[str]] = []

    def add_conversation(self, messages: list[dict[str, Any]]) -> None:
        """The asker's own words are a ground for echoes, never a library source."""
        for message in messages:
            if message.get("role") != "user":
                continue
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                self.user_words.append(_TOKEN.findall(normalize_verbatim(content)))

    def _is_echo(self, folded: str) -> bool:
        words = _TOKEN.findall(folded)
        return any(_is_dense_subsequence(words, source) for source in self.user_words)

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
            self.ranked_search_seen |= result.get("name") == "compliance_search"
            try:
                payload = json.loads(result.get("content") or "{}")
            except (TypeError, ValueError, RecursionError):
                payload = None
            self._observed[id(result)] = (_payload_facts(payload), payload)

    def _remember_visible_sources(self, payload: Any, visible: str) -> list[str]:
        valid_at = payload.get("valid_at") if isinstance(payload, dict) else ""
        omitted: set[str] = set()
        for part_id, label, source, field in _source_entries(
            payload, valid_at=valid_at if isinstance(valid_at, str) else ""
        ):
            if not _field_value_visible(visible, field, source):
                omitted.add(label)
                continue
            folded = normalize_verbatim(source)
            if not folded:
                continue
            if part_id:
                self.part_sources.setdefault(part_id, set()).add(folded)
                self.part_labels.setdefault(part_id, label)
            else:
                self.other_sources.setdefault(folded, label)
        self.omitted_source_labels.update(omitted)
        return sorted(omitted)

    def _annotate_truncated_result(
        self, result: dict[str, Any], content: str, visible: str, omitted: list[str]
    ) -> None:
        marker = content.rsplit("\n", maxsplit=1)[-1]
        if not omitted or not marker.startswith(TOOL_RESULT_TRUNCATED_PREFIX):
            return
        old_omitted = marker[len(TOOL_RESULT_TRUNCATED_PREFIX) : -len(" bytes.]")]
        if not old_omitted.isdigit():
            return
        note = (
            "Source text also omitted: "
            + "; ".join(omitted)
            + ". Read a listed source before quoting it."
        )
        maximum_bytes = len(content.encode("utf-8"))
        visible_bytes = visible.encode("utf-8")
        note_bytes = len(note.encode("utf-8"))
        if note_bytes + 2 >= maximum_bytes:
            return
        prefix_bytes = visible_bytes
        while True:
            prefix = prefix_bytes.decode("utf-8", errors="ignore")
            kept_bytes = prefix.encode("utf-8")
            removed_bytes = len(visible_bytes) - len(kept_bytes)
            updated_marker = (
                f"{TOOL_RESULT_TRUNCATED_PREFIX}{int(old_omitted) + removed_bytes} bytes.]"
            )
            updated = f"{prefix}\n{note}\n{updated_marker}"
            overflow = len(updated.encode("utf-8")) - maximum_bytes
            if overflow <= 0:
                result["content"] = updated
                return
            if not prefix_bytes:
                return
            prefix_bytes = prefix_bytes[: max(0, len(prefix_bytes) - overflow)]

    def _handle_budgeted_result(
        self, result: dict[str, Any], content: str, observed_payload: Any
    ) -> bool:
        if content.startswith(TOOL_RESULT_REFUSED_PREFIX):
            if isinstance(observed_payload, (dict, list)):
                self._remember_visible_sources(observed_payload, "")
            self._failed_read()
            return True
        if not tool_result_was_truncated(content):
            return False
        visible, _, _ = content.rpartition("\n")
        omitted = self._remember_visible_sources(observed_payload, visible)
        self._annotate_truncated_result(result, content, visible, omitted)
        self._failed_read()
        return True

    def add_results(self, results: list[dict[str, Any]]) -> None:
        for result in results:
            if result.get("name") not in _SOURCE_TOOLS:
                continue
            self.source_tools_seen = True
            self.ranked_search_seen |= result.get("name") == "compliance_search"
            observed = self._observed.pop(id(result), None)
            observed_payload = None
            if observed is not None:
                facts, observed_payload = observed
                self._apply_facts(facts)
            content = result.get("content")
            if not isinstance(content, str) or not content:
                self._failed_read()
                continue
            if self._handle_budgeted_result(result, content, observed_payload):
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
            self._remember_sections(payload)
            valid_at = payload.get("valid_at")
            for part_id, label, source, _field in _source_entries(
                payload, valid_at=valid_at if isinstance(valid_at, str) else ""
            ):
                folded = normalize_verbatim(source)
                if not folded:
                    continue
                if part_id:
                    self.part_sources.setdefault(part_id, set()).add(folded)
                    self.part_labels.setdefault(part_id, label)
                else:
                    self.other_sources.setdefault(folded, label)

    def add_evidence_packet(self, packet: dict[str, Any]) -> None:
        """Ground one-shot packet source text; generated prose is never a source."""
        self.source_tools_seen = True
        for source in packet.get("sources", []):
            if not isinstance(source, dict):
                continue
            text = source.get("text")
            if not isinstance(text, str) or not text:
                continue
            parts = [str(source[key]).strip() for key in ("document", "section") if source.get(key)]
            label = " / ".join(parts) or "retrieved document"
            self.other_sources.setdefault(normalize_verbatim(text), label)
            section_hash = _section_hash(str(source.get("section_id") or ""))
            if section_hash:
                self.section_labels.setdefault(section_hash, label)
            cite_token = str(source.get("cite_as") or "").strip()
            if cite_token:
                self.cite_labels.setdefault(_cite_token_key(cite_token), label)
        for identity in packet.get("requirement_ids", []):
            if isinstance(identity, str):
                self.requirement_ids.update(
                    match.group(1).upper() for match in _REQUIREMENT_ID.finditer(identity)
                )

    def _remember_sections(self, payload: Any) -> None:
        """Map each retrieved section id to its document/section label for inline citations."""

        def visit(value: Any) -> None:
            if isinstance(value, dict):
                section_hash = _section_hash(str(value.get("section_id") or ""))
                cite_token = str(value.get("cite_as") or "").strip()
                if section_hash or cite_token:
                    label = _section_label(value)
                    if label:
                        if section_hash:
                            self.section_labels.setdefault(section_hash, label)
                        if cite_token:
                            self.cite_labels.setdefault(_cite_token_key(cite_token), label)
                for child in value.values():
                    if isinstance(child, (dict, list)):
                        visit(child)
            elif isinstance(value, list):
                for item in value:
                    visit(item)

        visit(payload)

    def _rewrite_section_cites(self, text: str) -> str:
        """Replace opaque inline section ids and cite tokens with the source's label, never in a quote."""
        if not self.section_labels and not self.cite_labels:
            return text
        quoted = [(span.start(), span.end()) for span in QUOTED_SPAN.finditer(text)]

        def replace(match: re.Match[str]) -> str:
            if any(start <= match.start() and match.end() <= end for start, end in quoted):
                return match.group()
            token = match.group()
            bracket = _CITE_BRACKET.fullmatch(token)
            if bracket:
                label = self.cite_labels.get(_cite_token_key(bracket.group(1)))
                return f"({label})" if label else token
            if _CITE_TOKEN.fullmatch(token):
                label = self.cite_labels.get(_cite_token_key(token))
            else:
                label = self.section_labels.get(_section_hash(token))
            return label if label else token

        return _SECTION_OR_CITE.sub(replace, text)

    def _identifies_one_part(self, folded: str) -> str | None:
        """Unattributed: a Part's own words, enough of them, and not a dropped enumeration."""
        if len(folded.split()) < _MIN_IDENTIFYING_QUOTE_WORDS:
            return None
        bearing = [
            (part_id, sources)
            for part_id, sources in self.part_sources.items()
            if any(_quote_in_source(folded, source) for source in sources)
        ]
        if len(bearing) != 1 or _enumeration_lead_in(folded, bearing[0][1]):
            return None
        return self.part_labels.get(bearing[0][0], bearing[0][0])

    def _part_bearing(self, folded: str) -> bool:
        return any(
            _quote_in_source(folded, source)
            for sources in self.part_sources.values()
            for source in sources
        )

    def _other_label(self, folded: str) -> str | None:
        for source, label in self.other_sources.items():
            if _quote_in_source(folded, source):
                return label
        return None

    def _source_label(self, folded: str, cited: set[str] | None) -> str | None:
        parts = _resolved(cited, self.part_sources) if cited is not None else set()
        for part_id in sorted(parts):
            if any(
                _quote_in_source(folded, source) for source in self.part_sources.get(part_id, ())
            ):
                return self.part_labels.get(part_id, part_id)
        label = self._identifies_one_part(folded)
        if label is not None:
            return label
        # Real text held by some Part is a library quote even if the prose misattributes it.
        if self._part_bearing(folded):
            for part_id in sorted(self.part_sources):
                if any(_quote_in_source(folded, source) for source in self.part_sources[part_id]):
                    return self.part_labels.get(part_id, part_id)
        return self._other_label(folded)

    def _outside_details(self, text: str) -> str:
        """The answer's own prose, excluding the router's <details>Tool results</details> carry."""
        out: list[str] = []
        cursor = 0
        lowered = text.lower()
        while cursor < len(text):
            if self._in_details:
                end = lowered.find("</details>", cursor)
                if end < 0:
                    return "".join(out)
                self._in_details = False
                cursor = end + len("</details>")
            else:
                start = lowered.find("<details", cursor)
                if start < 0:
                    out.append(text[cursor:])
                    break
                out.append(text[cursor:start])
                self._in_details = True
                cursor = start
        return "".join(out)

    def clean(self, text: str) -> str:
        if "quoted sources:" in text.lower():
            self.heading_seen = True
        body = self._outside_details(text)
        folded_text = " ".join(normalize_verbatim(body).upper().split())
        if any(requirement_id in folded_text for requirement_id in self.requirement_ids):
            self.requirement_named = True
        if _REQUIREMENT_ID.search(body):
            self.requirement_invoked = True

        def replace(match: re.Match[str]) -> str:
            words = match.group(1) or match.group(2)
            folded = normalize_verbatim(words).rstrip(".,")
            if len(folded) < _MIN_VERIFIED_QUOTE_CHARS or _is_address(folded):
                return match.group()
            cited = _attributed_part_ids(text, match)
            label = self._source_label(folded, cited)
            if label is not None:
                self.verified_quote_seen = True
                if not any(known == words for known, _ in self.verified_quotes):
                    self.verified_quotes.append((words, label))
                return match.group() + self._shortened_tag(folded)
            # An ungrounded echo is always labeled as the asker's wording, whatever the attribution.
            if self._is_echo(folded):
                return self._mark_echo(match.group())
            return self._mark_unverified(match.group())

        return self._rewrite_section_cites(self._clean_blockquotes(QUOTED_SPAN.sub(replace, text)))

    def _shortened_tag(self, folded: str) -> str:
        sources = [text for texts in self.part_sources.values() for text in texts]
        sources += self.other_sources
        if any(_verbatim(folded, source) for source in sources):
            return ""
        self.shortened = True
        return SHORTENED_QUOTE_TAG

    def _has_grounding(self) -> bool:
        return bool(self.part_sources or self.other_sources or self.requirement_invoked)

    def _mark_unverified(self, span: str) -> str:
        # Nothing retrieved and no requirement invoked: a correct abstention, nothing to verify against.
        if not self._has_grounding():
            return span
        self.changed = True
        return span + UNVERIFIED_QUOTE_TAG

    def _mark_echo(self, span: str) -> str:
        # A calm, truthful label: these are the asker's words, not confirmed library text.
        if not self._has_grounding():
            return span
        self.echo_marked = True
        return span + ECHO_QUOTE_TAG

    def _clean_blockquotes(self, text: str) -> str:
        if not self._has_grounding():
            return text
        lines = text.split("\n")
        out: list[str] = []
        i = 0
        offset = 0
        while i < len(lines):
            content = _blockquote_content(lines[i])
            if content is None or QUOTED_SPAN.search(lines[i]):
                out.append(lines[i])
                offset += len(lines[i]) + 1
                i += 1
                continue
            run = [content]
            j = i + 1
            while j < len(lines):
                nxt = _blockquote_content(lines[j])
                if nxt is None or QUOTED_SPAN.search(lines[j]):
                    break
                run.append(nxt)
                j += 1
            passage = " ".join(part for part in run if part)
            folded = normalize_verbatim(passage).rstrip(".,")
            if len(folded) >= _MIN_VERIFIED_QUOTE_CHARS and not _is_address(folded):
                cited = _enclosing_citations(text, offset, _indent(lines[i]))
                label = self._source_label(folded, cited)
                if label is None:
                    if self._is_echo(folded):
                        self.echo_marked = True
                        lines[j - 1] += ECHO_QUOTE_TAG
                    else:
                        self.changed = True
                        lines[j - 1] += UNVERIFIED_QUOTE_TAG
                else:
                    self.verified_quote_seen = True
                    if not any(known == passage for known, _ in self.verified_quotes):
                        self.verified_quotes.append((passage, label))
                    lines[j - 1] += self._shortened_tag(folded)
            out.extend(lines[i:j])
            offset += sum(len(lines[k]) + 1 for k in range(i, j))
            i = j
        return "\n".join(out)

    def _sources_section(self) -> str:
        if not self.verified_quotes or self.heading_seen:
            return ""
        lines = [f'- "{quote}"  ({label})' for quote, label in self.verified_quotes]
        return "\n\nQuoted sources:\n" + "\n".join(lines)

    def finish(self) -> str:
        tail = self.clean(self.pending)
        self.pending = ""
        # A turn that engaged no retrieved source makes no source claim; alarming it is a false warning.
        abstained = not (
            self.requirement_named or self.verified_quote_seen or self.changed or self.echo_marked
        )
        notices = []
        if self.source_tools_seen or self.part_sources:
            notices.append(_SCOPE_NOTICE)
        if self.changed:
            notices.append(_UNVERIFIED_NOTICE)
        if self.ranked_search_seen:
            notices.append(_RANKED_SEARCH_NOTICE)
        if self.omitted_source_labels:
            labels = "; ".join(sorted(self.omitted_source_labels))
            notices.append(
                "\n\nSource text omitted by the tool-result byte budget: "
                f"{labels}. Read a listed source before quoting or claiming it is absent."
            )
        if self.shortened:
            notices.append(_SHORTENED_NOTICE)
        if self.echo_marked:
            notices.append(_ECHO_NOTICE)
        if self.positive_result_with_failed_read:
            notices.append(_FAILED_READ_NOTICE)
        elif self.positive_result_seen and not abstained:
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
                        settled, held = _split_trailing_blockquote(lines)
                        if held:
                            self.pending = held + "\n" + self.pending
                            if settled:
                                yield _content_frame(template, self.clean(settled) + "\n")
                        else:
                            yield _content_frame(template, self.clean(settled) + separator)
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
