"""The dual-document payload (DATA_TRUTH Amendment 1 DD3).

A question is a DUAL-DOCUMENT request: asking it should return the standard's
normative text AND the operator's own documents for that standard, whole, so
the model can converse about both and state the facts they contain. This
builder is the ONE delivery path both reader-facing tools use:

* ``compliance_context(mode=material, ref)`` resolves by ADDRESS — the named
  requirement, every Part of it (G8: product questions name their requirement;
  similarity missed CIP-004-7 R4 and CIP-007-6 R2);
* ``compliance_search(query)`` with no requirement resolves to the TOP-2
  distinct standards through the governing-anchor lane (G3/G8: remote_access
  resolved to CIP-003 first; the evidence sat in CIP-005 documents).

Payload order (D-DT-8's design): (a) the standard — the resolved
requirements' governing text, Measures, and Guidelines and Technical Basis
from their current anchors, each labelled with its source; (b) the
operator's document set for that standard — the filing folder ∪ documents
whose own traceability appendix names the standard (the DD2 ADDRESSES
assertions make the second half a store lookup) — whole, in document order,
TOC / revision-log / document-control / appendix stripped, every section
labelled ``[<document title> § <heading>] (<section_id>)`` (G6: long-context
attribution failed on every route until the document name rode on every
section); (c) the operator's notes on the standard; (d) traceability facts —
"your document maps Part x to §n" — labelled as the operator's declaration.

Sizing (DD4): the payload is priced against the workspace's declared window
minus the predict budget minus a recorded persona/tools reserve, at the
measured minimum bytes-per-token. A document that does not fit whole is
DEFERRED — listed by title with a ``compliance_read`` instruction. Sections
are never clipped and the engine is never allowed to truncate.
"""

from __future__ import annotations

import re
from typing import Any

#: bytes-per-token measured MINIMUM on this seat (conversation_window's rule:
#: under-counting tokens is the one direction a truncation guard may never err)
BYTES_PER_TOKEN = 3.17

#: persona + tool schemas + conversation overhead on the reading seat,
#: MEASURED at DD4's pipeline turn (CIP-007-6 R2 payload, oMLX): 86,969 real
#: prompt tokens for a payload the 3.17 floor prices at 91,944 — at the 3.28
#: median the payload alone accounts for the whole prompt, so the true
#: overhead is ~0; 2,000 is kept as headroom
PERSONA_TOOLS_RESERVE_TOKENS = 2_000

#: the only ROLE the payload strips outright — the committed
#: table_of_contents_sections exclusion class. Revision-log rows,
#: heading-only fragments and furniture-only bodies are excluded by the
#: projection's shared body rule (section_index.section_body_exclusion), and
#: the traceability appendix + approval/owner blocks are KEPT: they are the
#: operator's own citable content (Amendment 2 F-A2-4, per D-DT-3 + L4)
STRIPPED_ROLES = frozenset({"TABLE_OF_CONTENTS"})

_STD_TOKEN_RE = re.compile(r"CIP-\d{2,3}(?:-\d+(?:\.\d+)?[a-z]?)?")
_ID_STANDARD_RE = re.compile(r"^(CIP-\d{2,3}(?:-\d+(?:\.\d+)?[a-z]?)?)")
_FAMILY_RE = re.compile(r"^(CIP-\d{2,3})")
#: the ``R<n>`` token of a register id; an Attachment node has none
_REQ_NUMBER_RE = re.compile(r"(?:^|\s)R(\d+)(?=\s|$)")
_STANDARD_RELATION_ORDER = {"governing": 0, "measure": 1, "technical_basis": 2}
_STANDARD_RELATION_LABELS = {
    "governing": "Governing text",
    "measure": "Measures (examples, not binding duty)",
    "technical_basis": "Guidelines and Technical Basis / Technical Rationale (interpretive, not duty)",
}


def _standard_of(requirement_id: str) -> str:
    """The standard id ('CIP-010-4') of a register requirement id. Requirement
    ids are not uniformly '... Rn' shaped ('CIP-003-9 Attachment 1 Part 6.1'
    has no R token), so the prefix is matched, never split."""
    match = _ID_STANDARD_RE.match(requirement_id)
    return match.group(1) if match else requirement_id


def _family_of(requirement_id: str) -> str:
    """Family of a register id or addressed standard (``CIP-003``), version ignored."""
    match = _FAMILY_RE.match(requirement_id)
    return match.group(1).upper() if match else requirement_id


def build(
    repo: Any,
    *,
    requirement_ref: str = "",
    query: str = "",
    context_limit: int = 131_072,
    predict_limit: int = 24_576,
    served_ceiling: int | None = None,
) -> dict[str, Any]:
    """Assemble the dual-document payload for one question.

    Give exactly one of ``requirement_ref`` (an address) or ``query`` (free
    text; the top-2 standards are resolved from the governing-anchor lane).
    ``served_ceiling`` is the minimum window a reachable tier-1 route actually
    serves (runtime_config.reading_route_ceiling); when it is below the
    declared limit the payload is priced under it — the guard refuses or
    routes rather than let any route truncate (DD4).
    """
    if requirement_ref:
        resolution = _resolve_by_address(repo, requirement_ref)
    else:
        resolution = _resolve_by_query(repo, query)
    if resolution.get("error"):
        return resolution
    return _build_from_ids(
        repo,
        requirement_ids=resolution["requirement_ids"],
        standards=resolution["standards"],
        detail=resolution.get("detail", ""),
        context_limit=context_limit,
        predict_limit=predict_limit,
        served_ceiling=served_ceiling,
    )


def build_cross_revision(
    repo: Any,
    ref: str,
    *,
    context_limit: int = 131_072,
    predict_limit: int = 24_576,
    served_ceiling: int | None = None,
) -> dict[str, Any]:
    """The payload for a revision-COMPARISON question (DATA_TRUTH DD3c): part
    (a) carries the normative text of EVERY revision's anchors for the
    addressed requirement — CIP-003-8's Part 1.2.6 beside CIP-003-9's — since
    no current-revision payload can carry a predecessor's words. Falls back to
    the plain address payload when the ref is not a requirement address."""
    from portal.modules.compliance.core.reading_assembly import parse_ref

    parsed = parse_ref(ref)
    if parsed is None or not parsed.requirement:
        return build(
            repo,
            requirement_ref=ref,
            context_limit=context_limit,
            predict_limit=predict_limit,
            served_ceiling=served_ceiling,
        )
    standard = str(parsed)
    family_match = re.match(r"^(CIP-\d{2,3})", standard)
    family = family_match.group(1) if family_match else standard.split("-")[0]
    register = _register_ids(repo)
    requirement_ids = sorted(
        rid
        for rid in register
        if rid.startswith(f"{family}-")
        and re.match(rf"^{re.escape(family)}-\d+[^ ]*\s+R{parsed.requirement}(\s|$| Part )", rid)
    )
    if not requirement_ids:
        return build(
            repo,
            requirement_ref=ref,
            context_limit=context_limit,
            predict_limit=predict_limit,
            served_ceiling=served_ceiling,
        )
    standards: list[str] = []
    for rid in requirement_ids:
        s = _standard_of(rid)
        if s not in standards:
            standards.append(s)
    return _build_from_ids(
        repo,
        requirement_ids=requirement_ids,
        standards=standards[:2],
        detail=f"revision comparison: every revision's R{parsed.requirement}",
        context_limit=context_limit,
        predict_limit=predict_limit,
        served_ceiling=served_ceiling,
    )


def _build_from_ids(
    repo: Any,
    *,
    requirement_ids: list[str],
    standards: list[str],
    detail: str,
    context_limit: int,
    predict_limit: int,
    served_ceiling: int | None,
) -> dict[str, Any]:
    standard_sections = _standard_sections(repo, requirement_ids)
    notes = _notes_side(repo, requirement_ids)
    facts = _traceability_facts(repo, requirement_ids)
    documents = _document_set(repo, standards)

    budget_tokens = max(0, context_limit - predict_limit - PERSONA_TOOLS_RESERVE_TOKENS)
    standard_text, included_standard_count, deferred_standard_sections, used = (
        _price_standard_sections(standard_sections, notes, facts, budget_tokens)
    )
    included: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    # same-standard folder documents first (then traceability-named), keeping
    # operator notes and traceability facts immediately after the standard text
    folder_prefixes = tuple(
        f"{s.rsplit('-', 1)[0] if s.count('-') >= 2 else s}/" for s in standards
    )
    ordered = sorted(
        documents,
        key=lambda doc: (
            0 if doc["logical_id"].startswith(folder_prefixes) else 1,
            0 if doc["origin"] == "traceability" else 1,
            doc["logical_id"],
        ),
    )
    blocks: list[str] = []
    for doc in ordered:
        # whole documents until the budget; a document that does not fit whole
        # is deferred and listed — never clipped, never partially sent
        if used + doc["tokens"] <= budget_tokens:
            blocks.append(doc["text"])
            used += doc["tokens"]
            included.append(
                {k: doc[k] for k in ("logical_id", "title", "origin", "tokens", "sections")}
            )
        else:
            deferred.append({"logical_id": doc["logical_id"], "title": doc["title"]})
    text = "\n\n".join(block for block in (standard_text, notes, facts, *blocks) if block)
    return {
        "mode": "dual_document",
        "resolved": True,
        "requirement_refs": requirement_ids,
        "standards": standards,
        "resolution": detail,
        "text": text,
        "standard_sections_included": included_standard_count,
        "standard_sections_deferred": deferred_standard_sections,
        "documents_included": included,
        "documents_deferred": deferred,
        "notes_count": notes.count("\n[") if notes else 0,
        "window": {
            "context_limit": context_limit,
            "served_ceiling": served_ceiling,
            "predict_limit": predict_limit,
            "persona_tools_reserve": PERSONA_TOOLS_RESERVE_TOKENS,
            "budget_tokens": budget_tokens,
            "estimated_tokens": used,
            "bytes_per_token": BYTES_PER_TOKEN,
            "fits": used <= budget_tokens,
        },
        "note": (
            "the dual-document payload: the standard's governing text, Measures, "
            "and Guidelines and Technical Basis first, each labelled with its source; "
            "then the operator's own documents for that standard, every section labelled "
            "[document § heading] (section id). Named deferred sections were not read; "
            "use compliance_read for their listed section ids. Support each claim by "
            "quoting the exact words it rests on. VSL (Violation Severity Level) tables "
            "are not included here; "
            "if the question asks how bad, how severe, or what the severity/VSL of "
            "gaps are, call compliance_search for the requirement's VSL table "
            "before answering."
        ),
    }


def _estimate(text: str) -> int:
    return int(len(text.encode("utf-8")) / BYTES_PER_TOKEN)


# ── resolution ───────────────────────────────────────────────────────────────


def _resolve_by_address(repo: Any, ref: str) -> dict[str, Any]:
    from portal.modules.compliance.core.reading_assembly import (
        canonical_ref,
        not_an_address,
        parse_ref,
    )

    parsed = parse_ref(ref)
    if parsed is None:
        return {
            "error": not_an_address(ref),
            "resolved": False,
            "requirement_ids": [],
            "standards": [],
        }
    standard = str(canonical_ref(repo, parsed))
    standard_only = _standard_of(standard)
    register = _register_ids(repo)
    register_set = set(register)
    if parsed.part:
        if standard not in register_set:
            matches = _rank_part_matches(register, parsed)
            return {
                "error": _ambiguous_part_message(standard, parsed, matches),
                "resolved": False,
                "requirement_ids": [],
                "standards": [],
                "matching_refs": matches,
            }
        # the Part, and its parent requirement's lead sentence when the
        # register anchors one — every Part depends on it grammatically
        # ("…each of the following"); unanchored ids render nothing
        parent = standard.rsplit(" Part ", 1)[0]
        requirement_ids = [parent] if parent != standard else []
        requirement_ids.append(standard)
        return {
            "requirement_ids": requirement_ids,
            "standards": [standard_only],
            "detail": "addressed Part",
        }
    if parsed.section:
        if standard not in register_set:
            return {
                "error": f"{standard!r} is not in the register",
                "resolved": False,
                "requirement_ids": [],
                "standards": [],
            }
        return {
            "requirement_ids": [standard],
            "standards": [standard_only],
            "detail": "addressed Section",
        }
    if parsed.requirement:
        parts = sorted(rid for rid in register if rid.startswith(f"{standard} "))
        if standard not in register_set and not parts:
            return {
                "error": f"{standard!r} is not in the register",
                "resolved": False,
                "requirement_ids": [],
                "standards": [],
            }
        # the addressed requirement itself — its own governing anchor is the
        # requirement's lead sentence ("R1. Each Responsible Entity shall…"),
        # normative text Amendment 2 F-A2-1 found missing — then its Parts
        requirement_ids = [standard] + parts
        return {
            "requirement_ids": requirement_ids,
            "standards": [standard_only],
            "detail": "addressed requirement: lead + every Part",
        }
    # a whole standard: every register id under it
    requirement_ids = sorted(rid for rid in register if rid.startswith(f"{standard} "))
    if not requirement_ids:
        return {
            "error": f"{standard!r} is not in the register",
            "resolved": False,
            "requirement_ids": [],
            "standards": [],
        }
    return {
        "requirement_ids": requirement_ids,
        "standards": [standard_only],
        "detail": "addressed standard: every requirement",
    }


def _requirement_number(requirement_id: str) -> str:
    """The ``R<n>`` a register id sits under; ``''`` for an Attachment node."""
    match = _REQ_NUMBER_RE.search(requirement_id)
    return match.group(1) if match else ""


def _rank_part_matches(register: list[str], parsed: Any) -> list[str]:
    """Register ids carrying the addressed Part, the request's own family then requirement first."""
    pool = [rid for rid in register if rid.endswith(f" Part {parsed.part}")]
    family = _family_of(parsed.standard)
    requirement = str(parsed.requirement or "")

    def tier(requirement_id: str) -> tuple[int, int]:
        same_requirement = (
            0 if requirement and _requirement_number(requirement_id) == requirement else 1
        )
        return (_family_of(requirement_id) != family, same_requirement)

    return sorted(pool, key=tier)


def _ambiguous_part_message(standard: str, parsed: Any, matches: list[str]) -> str:
    """Rejection for an addressed Part the register lacks: names the ambiguity, states the ranking."""
    part = f"Part {parsed.part}"
    if not matches:
        return f"{standard!r} is not in the register and no requirement in it carries a {part}"
    families: list[str] = []
    for requirement_id in matches:
        family = _family_of(requirement_id)
        if family not in families:
            families.append(family)
    named = _family_of(standard)
    ambiguity = (
        f"{part} is ambiguous across {len(families)} standards ({', '.join(sorted(families))})"
        if len(families) > 1
        else f"{part} is carried only by {families[0]}"
    )
    named_refs = [rid for rid in matches if _family_of(rid) == named]
    if named_refs:
        count = len(named_refs)
        under = ""
        if parsed.requirement:
            hits = [rid for rid in named_refs if _requirement_number(rid) == parsed.requirement]
            under = (
                f", {len(hits)} of them under Requirement {parsed.requirement}"
                if hits
                else f", none of them under Requirement {parsed.requirement}"
            )
        ranked = (
            f"matching_refs is ranked with the {count} {named} {'ref' if count == 1 else 'refs'} "
            f"first{under}, the other standards after"
        )
    else:
        ranked = (
            f"matching_refs holds no {named} ref for it, so it lists the standards that do, "
            "nearest requirement first"
        )
    return (
        f"{standard!r} is not in the register; {ambiguity}. {ranked}. Retry "
        "compliance_context(mode='material', ref=...) with a ref from matching_refs whose "
        "standard the question is about, exactly as listed."
    )


def _resolve_by_query(repo: Any, query: str) -> dict[str, Any]:
    """The top-2 distinct standards through the governing-anchor lane (G3/G8):
    the fused search ranks candidates; only hits on governing-anchor sections
    count; their standards, best rank first, distinct, top two."""
    from portal.modules.compliance.core import search_service

    anchors = _anchor_sections(repo)
    if not anchors:
        return {
            "error": "no governing anchors in the register",
            "resolved": False,
            "requirement_ids": [],
            "standards": [],
        }
    standards: list[str] = []
    try:
        results = search_service.search(repo, query, top_k=50)
    except Exception as exc:  # noqa: BLE001 - a dead index falls back to text
        results = {"results": [], "search_error": str(exc)}
    for row in results.get("results") or []:
        section_id = str(row.get("section_id") or "")
        requirement_id = anchors.get(section_id)
        if not requirement_id:
            continue
        standard = _standard_of(requirement_id)
        if standard not in standards:
            standards.append(standard)
        if len(standards) == 2:
            break
    if not standards:
        # a query that names its standards outright ("CIP-003 and CIP-004")
        seen: list[str] = []
        for match in _STD_TOKEN_RE.finditer(query):
            named = _current_standard(repo, match.group(0))
            if named and named not in seen:
                seen.append(named)
        standards = seen[:2]
    if not standards:
        return {
            "error": f"no governing-anchor standard resolved for {query!r}",
            "resolved": False,
            "requirement_ids": [],
            "standards": [],
        }
    register = _register_ids(repo)
    requirement_ids = sorted(
        rid for rid in register if any(rid.startswith(f"{standard} R") for standard in standards)
    )
    return {
        "requirement_ids": requirement_ids,
        "standards": standards,
        "detail": f"top-{len(standards)} standards from the governing-anchor lane",
    }


def _register_ids(repo: Any) -> list[str]:
    """Every requirement id anchored in the register (any relation), as the
    resolution pool — currency filters the TEXT, not the address space."""
    rows = repo._conn.execute("select distinct requirement_id from requirement_sections").fetchall()
    return sorted(str(row[0]) for row in rows)


def _anchor_sections(repo: Any) -> dict[str, str]:
    """section_id → requirement_id for the CURRENT governing anchors."""
    from portal.modules.compliance.core.section_index import _governing_revisions

    governing = _governing_revisions(repo, "US")
    rows = repo._conn.execute(
        "select section_id, requirement_id, revision_id from requirement_sections"
        " where relation='governing'"
    ).fetchall()
    anchors: dict[str, str] = {}
    for section_id, requirement_id, revision_id in rows:
        if revision_id in governing:
            anchors.setdefault(str(section_id), str(requirement_id))
    return anchors


def _current_standard(repo: Any, standard_number: str) -> str | None:
    """The in-force register standard for 'CIP-010' → 'CIP-010-4', if any."""
    for rid in _register_ids(repo):
        base = _standard_of(rid)
        if base == standard_number or re.match(rf"{re.escape(standard_number)}-\d", base):
            return base
    return None


# ── payload sides ────────────────────────────────────────────────────────────


def _standard_sections(repo: Any, requirement_ids: list[str]) -> list[dict[str, Any]]:
    """Return current governing, Measures, and interpretive spans with source labels."""
    spans: dict[tuple[str, str, int, int], dict[str, Any]] = {}
    for row in _selected_standard_rows(repo, requirement_ids):
        key = (str(row[1]), str(row[3]), int(row[4]), int(row[5]))
        entry = spans.setdefault(
            key,
            {
                "revision_id": key[0],
                "relation": key[1],
                "requirement_ids": [],
                "section_ids": [],
                "sources": [],
                "start": key[2],
                "end": key[3],
            },
        )
        for field, value in (("requirement_ids", str(row[0])), ("section_ids", str(row[2]))):
            if value not in entry[field]:
                entry[field].append(value)
        source = (
            str(row[11] or row[10] or "NERC CIP source"),
            str(row[9] or row[8] or row[10] or "source section"),
        )
        if source not in entry["sources"]:
            entry["sources"].append(source)
    return _render_standard_sections(repo, list(spans.values()), requirement_ids)


def _selected_standard_rows(repo: Any, requirement_ids: list[str]) -> list[Any]:
    """Select current anchored spans, falling back to the latest available revision."""
    if not requirement_ids:
        return []
    from portal.modules.compliance.core.section_index import _governing_revisions

    marks = ",".join("?" for _ in requirement_ids)
    rows = repo._conn.execute(
        """SELECT rs.requirement_id, rs.revision_id, rs.section_id, rs.relation,
                  rs.char_start, rs.char_end, r.effective_date, r.retrieved_at,
                  s.title, s.heading_path, s.path, d.title
           FROM requirement_sections rs
           JOIN document_revisions r ON r.revision_id = rs.revision_id
           JOIN source_documents d ON d.logical_id = r.logical_id
           JOIN source_sections s ON s.section_id = rs.section_id
           WHERE rs.requirement_id IN ("""
        + marks
        + ") AND rs.relation IN ('governing', 'measure', 'technical_basis')"
        " ORDER BY rs.requirement_id, rs.relation, r.effective_date, r.retrieved_at, rs.char_start",
        tuple(requirement_ids),
    ).fetchall()
    current_revisions = _governing_revisions(repo, "US")
    grouped: dict[tuple[str, str], list[Any]] = {}
    for row in rows:
        grouped.setdefault((str(row[0]), str(row[3])), []).append(row)
    selected: list[Any] = []
    for requirement_id in requirement_ids:
        for relation in _STANDARD_RELATION_ORDER:
            candidates = grouped.get((requirement_id, relation), [])
            current = [row for row in candidates if str(row[1]) in current_revisions]
            if current:
                selected.extend(current)
            elif candidates:
                latest = max(candidates, key=lambda row: (str(row[6] or ""), str(row[7] or "")))
                selected.extend(row for row in candidates if row[1] == latest[1])
    return selected


def _continuation_end(carrier: list[dict[str, Any]], end: int) -> int:
    """How far the declared list of the section holding ``end`` reaches, else ``end``."""
    for entry in carrier:
        carried = int(entry.get("continued_to") or 0)
        if carried > end and int(entry.get("char_start") or 0) <= end <= int(
            entry.get("char_end") or 0
        ):
            return carried
    return end


def _render_standard_sections(
    repo: Any, spans: list[dict[str, Any]], requirement_ids: list[str]
) -> list[dict[str, Any]]:
    """Render anchored spans with their relation, address, and source citation."""
    from portal.modules.compliance.core import section_index

    spans.sort(
        key=lambda span: (
            min(requirement_ids.index(ref) for ref in span["requirement_ids"]),
            _STANDARD_RELATION_ORDER[span["relation"]],
            span["start"],
        )
    )
    carrier = [
        entry
        for entry in section_index.resolve_sections(
            repo, [sid for span in spans for sid in span["section_ids"]]
        ).values()
        if entry.get("continued_to")
    ]
    text_cache: dict[str, str] = {}
    sections: list[dict[str, Any]] = []
    for entry in spans:
        revision_id = entry["revision_id"]
        if revision_id not in text_cache:
            text_cache[revision_id] = repo.get_document_text(revision_id) or ""
        held = [row for row in carrier if str(row.get("revision_id") or "") == revision_id]
        source_text = text_cache[revision_id][
            int(entry["start"]) : _continuation_end(held, int(entry["end"]))
        ].strip()
        if not source_text:
            continue
        sources = "; ".join(f"{document} § {heading}" for document, heading in entry["sources"])
        scope = ", ".join(entry["requirement_ids"])
        ids = ", ".join(entry["section_ids"])
        label = _STANDARD_RELATION_LABELS[entry["relation"]]
        block = f"[{label} for {scope}; source: {sources}; section_id: {ids}]\n{source_text}"
        sections.append(
            {
                "relation": entry["relation"],
                "requirement_ids": entry["requirement_ids"],
                "section_ids": entry["section_ids"],
                "document": sources,
                "heading": "; ".join(heading for _, heading in entry["sources"]),
                "tokens": _estimate(block),
                "text": block,
            }
        )
    return sections


def _price_standard_sections(
    sections: list[dict[str, Any]], notes: str, facts: str, budget_tokens: int
) -> tuple[str, int, list[dict[str, Any]], int]:
    """Keep standard spans whole and name any span that exceeds the remaining budget."""
    included: list[str] = []
    deferred: list[dict[str, Any]] = []
    for section in sections:
        candidate = "\n\n".join([*included, section["text"], *[v for v in (notes, facts) if v]])
        if _estimate(candidate) <= budget_tokens:
            included.append(section["text"])
        else:
            deferred.append(_deferred_section(section))
    standard_text = "\n\n".join(included)
    used = _estimate("\n\n".join(block for block in (standard_text, notes, facts) if block))
    return standard_text, len(included), deferred, used


def _deferred_section(section: dict[str, Any]) -> dict[str, Any]:
    """Name a complete standard span omitted by the material budget."""
    return {
        "relation": section["relation"],
        "requirement_ids": section["requirement_ids"],
        "document": section["document"],
        "heading": section["heading"],
        "section_ids": section["section_ids"],
        "estimated_tokens": section["tokens"],
        "read_instruction": "Read each listed section_id with compliance_read; this span was not clipped.",
    }


def _notes_side(repo: Any, requirement_ids: list[str]) -> str:
    """(c) the operator's notes on the resolved requirements."""
    from portal.modules.compliance.core.notes import notes_for

    blocks: list[str] = []
    for requirement_id in requirement_ids:
        for note in notes_for(repo, requirement_id):
            body = str(note.get("text") or "").strip()
            if body:
                blocks.append(f"[operator note on {requirement_id}] {body}")
    return "\n\n".join(blocks)


def _traceability_facts(repo: Any, requirement_ids: list[str]) -> str:
    """(d) 'your <document> maps <Part> to §<heading>' — the DD2 assertions,
    labelled as the operator's declaration."""
    if not requirement_ids:
        return ""
    wanted = set(requirement_ids)
    placeholders = ",".join("?" * len(wanted))
    rows = repo._conn.execute(
        "select src_ref, dst_ref, dst_revision_id, citations_json from relationship_assertions"
        f" where derivation='operator_traceability' and relation_type='IMPLEMENTS'"
        f" and src_ref in ({placeholders})",
        sorted(wanted),
    ).fetchall()
    facts: list[str] = []
    seen: set[tuple[str, str]] = set()
    for src_ref, dst_ref, dst_revision_id, _citations in rows:
        pair = (str(src_ref), str(dst_ref))
        if pair in seen:
            continue
        seen.add(pair)
        heading = _section_heading(repo, str(dst_ref))
        document = _document_title(repo, str(dst_revision_id)) if dst_revision_id else ""
        facts.append(f"your {document or 'document'} maps {src_ref} to §{heading or dst_ref}")
    if not facts:
        return ""
    return (
        "traceability (the operator's own declaration, machine-read from its "
        "appendix):\n" + "\n".join(f"- {fact}" for fact in sorted(facts))
    )


def _document_set(repo: Any, standards: list[str]) -> list[dict[str, Any]]:
    """(b) per standard: the filing folder ∪ the traceability-named documents,
    whole, in document order, structure stripped, sections labelled."""
    documents: dict[str, dict[str, Any]] = {}
    for standard in standards:
        folder = standard.rsplit("-", 1)[0] if standard.count("-") >= 2 else standard
        folder_docs = [
            str(row[0])
            for row in repo._conn.execute(
                "select logical_id from source_documents where logical_id like ?",
                (f"{folder}/%",),
            ).fetchall()
        ]
        named = [
            str(row[0])
            for row in repo._conn.execute(
                "select distinct src_ref from relationship_assertions"
                " where derivation='operator_traceability' and relation_type='ADDRESSES'"
                " and dst_ref like ?",
                (f"{standard} R%",),
            ).fetchall()
        ]
        for logical_id in folder_docs + named:
            origin = "traceability" if logical_id in named else "folder"
            if logical_id in documents:
                if origin == "traceability":
                    documents[logical_id]["origin"] = "traceability"
                continue
            doc = _render_document(repo, logical_id, origin)
            if doc:
                documents[logical_id] = doc
    return list(documents.values())


def _governing_all(repo: Any) -> set[str]:
    """The governing revision of every document, across jurisdictions — the
    operator corpus is jurisdiction 'internal', the register 'US'; both use
    the store's own currency rule."""
    from portal.modules.compliance.core.section_index import _governing_revisions

    jurisdictions = [
        str(row[0])
        for row in repo._conn.execute(
            "select distinct jurisdiction from source_documents"
        ).fetchall()
    ]
    governing: set[str] = set()
    for jurisdiction in jurisdictions:
        governing |= _governing_revisions(repo, jurisdiction)
    return governing


def _render_document(repo: Any, logical_id: str, origin: str) -> dict[str, Any] | None:
    governing = _governing_all(repo)
    row = repo._conn.execute(
        "select title from source_documents where logical_id = ?", (logical_id,)
    ).fetchone()
    title = str(row[0]) if row and row[0] else logical_id
    revision = repo._conn.execute(
        "select revision_id from document_revisions where logical_id = ?",
        (logical_id,),
    ).fetchall()
    live = [str(r[0]) for r in revision if str(r[0]) in governing]
    if not live:
        return None
    sections = repo._conn.execute(
        "select section_id, heading_path, path, role, title, char_start, char_end, ordinal"
        " from source_sections where revision_id = ? order by ordinal",
        (live[0],),
    ).fetchall()
    full = repo.get_document_text(live[0]) or ""
    from portal.modules.compliance.core.jurisdiction import is_operator_side
    from portal.modules.compliance.core.section_index import (
        _FURNITURE_LINE_RE,
        section_body_exclusion,
    )

    jur = repo._conn.execute(
        "select jurisdiction from source_documents where logical_id = ?", (logical_id,)
    ).fetchone()
    operator_side = is_operator_side(str(jur[0]) if jur and jur[0] else "internal")
    blocks: list[str] = []
    for (
        section_id,
        heading_path,
        path,
        role,
        section_title,
        char_start,
        char_end,
        _ordinal,
    ) in sections:
        # Amendment 2 DD3b: the projection's OWN eligibility, one shared rule
        # (TOC by role — the committed table_of_contents_sections class;
        # heading-only fragments, furniture-only, revision-log rows by body)
        if role == "TABLE_OF_CONTENTS":
            continue
        start, end = int(char_start or 0), int(char_end or 0)
        if not (0 <= start < end <= len(full)):
            continue
        body = full[start:end]
        if section_body_exclusion(
            str(section_title or ""), str(path or ""), body, operator_side=operator_side
        ):
            continue
        # furniture LINES inside an otherwise-content span never deliver
        text = _FURNITURE_LINE_RE.sub("", body).strip()
        if not text:
            continue
        heading = str(heading_path or path or "").strip()
        blocks.append(f"[{title} § {heading}] ({section_id})\n{text}")
    if not blocks:
        return None
    return {
        "logical_id": logical_id,
        "title": title,
        "origin": origin,
        "sections": len(blocks),
        "tokens": _estimate("\n\n".join(blocks)),
        "text": f"## {title} ({logical_id})\n\n" + "\n\n".join(blocks),
    }


def _section_heading(repo: Any, section_id: str) -> str:
    row = repo._conn.execute(
        "select heading_path, path from source_sections where section_id = ?",
        (section_id,),
    ).fetchone()
    if not row:
        return ""
    return str(row[0] or row[1] or "").strip()


def _document_title(repo: Any, revision_id: str) -> str:
    row = repo._conn.execute(
        "select d.title from source_documents d join document_revisions r"
        " on r.logical_id = d.logical_id where r.revision_id = ?",
        (revision_id,),
    ).fetchone()
    return str(row[0]) if row and row[0] else ""
