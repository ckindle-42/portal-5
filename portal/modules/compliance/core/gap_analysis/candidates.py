"""Operator candidate sections for one obligation element, through the existing hybrid search, bounded."""

from __future__ import annotations

from typing import Any

from portal.modules.compliance.core import search_service
from portal.modules.compliance.core.gap_analysis.elements import GapAnalysisError
from portal.modules.compliance.core.gap_analysis.records import Candidate
from portal.modules.compliance.core.jurisdiction import is_operator_side
from portal.modules.compliance.core.section_index import parent_section_id, resolve_sections


def _search(repo: Any, query: str, top_k: int, max_chars: int) -> list[str]:
    result = search_service.search(
        repo, query, jurisdiction="internal", top_k=top_k, max_chars=max_chars
    )
    unavailable = result.get("corpora_unavailable") or []
    if unavailable:
        raise GapAnalysisError(f"operator candidate corpus unavailable: {unavailable}")
    hits = [
        parent_section_id(str(row.get("section_id") or row.get("chunk_id") or ""))
        for row in result.get("results", [])
    ]
    return [hit for hit in dict.fromkeys(hits) if hit]


def candidates_for(
    repo: Any,
    obligation_text: str,
    element_text: str,
    *,
    top_k: int,
    max_chars: int,
) -> tuple[list[Candidate], list[str]]:
    """The sections offered to the judge for one element, and their full text."""
    by_element = _search(repo, element_text, top_k, max_chars)
    by_obligation = (
        [] if element_text == obligation_text else _search(repo, obligation_text, top_k, max_chars)
    )
    ordered = list(dict.fromkeys([*by_element, *by_obligation]))[:top_k]
    resolved = resolve_sections(repo, ordered)
    candidates: list[Candidate] = []
    texts: list[str] = []
    for section_id in ordered:
        entry = resolved.get(section_id)
        if (
            entry is None
            or not entry.get("text")
            or not is_operator_side(entry.get("jurisdiction"))
        ):
            continue
        full = str(entry["text"])
        candidates.append(
            Candidate(
                candidate_index=len(candidates),
                section_id=section_id,
                document_title=str(entry.get("document_title") or entry.get("logical_id") or ""),
                document_logical_id=str(entry.get("logical_id") or ""),
                document_revision_id=str(entry.get("revision_id") or ""),
                path=str(entry.get("path") or ""),
                title=str(entry.get("title") or ""),
                char_start=int(entry.get("char_start") or -1),
                char_end=int(entry.get("char_end") or -1),
                supplied_chars=min(len(full), max_chars),
                truncated=len(full) > max_chars,
                found_by="element" if section_id in by_element else "obligation",
            )
        )
        texts.append(full)
    return candidates, texts
