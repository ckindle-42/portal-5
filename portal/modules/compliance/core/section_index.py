"""One identity space: the retrieval index as a projection of the section store
(BILATERAL_CORPUS_V1 P4).

Before this, retrieval and the canonical store were **parallel extractions of
the same documents**. 68 internal documents existed as 2,508 classified
``source_sections`` with ``isection-…`` ids, and as 2,636 docling chunks with
sha1 ids, and the intersection of those two id sets was **empty**. A hit could
not be resolved to a section; a section could not be found by search;
``_boundary_proof_id``'s ``set(examined_sections) == {chunk_id}`` check could
never pass, because the two sets came from different worlds.

The fix is not to reconcile them. It is to stop having two: the canonical
``source_sections`` row is the unit of reference for **both** jurisdictions, and
the index is emitted from it, at section granularity, with
``chunk_id = section_id``. No change to the shared Arrow schema — the existing
field carries the identity.

**Splitting is a projection detail, never a new identity.** A section longer
than the embedding window becomes ordered sub-units ``<section_id>#<n>`` that
still resolve to the parent through :func:`parent_section_id`.

**A section is projectable only if its text can be produced verbatim.** That
means a captured coordinate space (``document_texts``) it has a span into.
Pre-P1 sections have neither, so they are reported as unprojectable and named —
an index that silently omits part of the declared population cannot support an
absence claim, which is the whole reason this phase exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: characters per indexable unit. The VL embedder truncates a long input rather
#: than failing, so an unsplit 77k-character section would be indexed as its
#: first few thousand characters with the rest silently unreachable.
MAX_UNIT_CHARS = 6000

#: The predicate columns every projected row carries on top of the base nine
#: (TASK_COMPLIANCE_SUBSTRATE_PROPERTIES_V1 P1). Property 1 — temporal validity
#: filters *before* ranking — was not expressible until the index held something
#: to push a ``.where()`` predicate onto: the projected row carried none of the
#: fields the post-filter read, so every clock and document filter ran as a
#: SQLite lookup *after* retrieval had already returned. Each column is a flat
#: scalar because a LanceDB predicate cannot traverse structure, and each is
#: copied from the canonical store — a second derivation is how the identity
#: spaces diverged before P4 unified them.
#:
#: ``effective_from``/``effective_to``/``recorded_from``/``recorded_to`` are
#: zero-padded ``YYYY-MM-DD`` or ``""`` — never ``None``, never a mixed format —
#: because a ``.where()`` string compares lexicographically and a ``NULL``
#: comparison silently excludes the row. An OPEN bound is ``""``, so a
#: "still in force" predicate is written against ``""`` explicitly; the wrong
#: choice here hides *current* material rather than superseded material.
PREDICATE_COLUMNS: tuple[str, ...] = (
    "jurisdiction",
    "logical_id",
    "revision_id",
    "source_kind",
    "effective_from",
    "effective_to",
    "recorded_from",
    "recorded_to",
    "is_superseded",
    "unit_kind",
    # P4: a document's recorded authority tier, as "0".."4" — or "" when the
    # document carries no recorded tier, which must stay VISIBLE (an untiered
    # document is never silently a Tier 3 or a Tier 4).
    "authority_tier",
)

#: the corpus each jurisdiction projects into. Both sit under the ``compliance_``
#: table prefix, so ``search_all`` spans them.
CORPUS_FOR_JURISDICTION: dict[str, str] = {
    "internal": "operator_corpus",
    "US": "nerc_corpus",
    # P5: an operator note is a source like any other, so it projects like one.
    "operator_note": "operator_notes",
    # P6: a stored answer is one analyst's notes pinned to the revisions it
    # read. Retrievable and contestable, never promoted to a fact.
    "derived": "conversation",
}


@dataclass(frozen=True)
class IndexableUnit:
    """One row destined for the retrieval index, carrying its own identity."""

    chunk_id: str
    section_id: str
    kb_id: str
    source_file: str
    chunk_index: int
    text: str
    headings: str
    page: int
    char_start: int
    char_end: int
    # the predicate columns (P1): the store's own answer to "what is this row",
    # copied verbatim so a filter can run BEFORE ranking.
    jurisdiction: str = ""
    logical_id: str = ""
    revision_id: str = ""
    source_kind: str = ""
    effective_from: str = ""
    effective_to: str = ""
    recorded_from: str = ""
    recorded_to: str = ""
    is_superseded: int = 0
    unit_kind: str = ""
    authority_tier: str = ""

    def as_row(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "kb_id": self.kb_id,
            "source_file": self.source_file,
            "chunk_index": self.chunk_index,
            "text": self.text,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "page": self.page,
            "headings": self.headings,
            **{c: getattr(self, c) for c in PREDICATE_COLUMNS},
        }


@dataclass
class ProjectionPlan:
    """What a projection will index, and what it cannot — all of it named.

    Three populations, kept apart because they mean different things:

    * ``eligible_sections`` — the declared corpus. A revision's CAPTURE is a
      total cover of that revision (100% of its characters, no gap, no overlap),
      so for a captured revision the captured sections ARE the population.
    * ``superseded_sections`` — pre-capture sections on a revision that now has
      a capture. They are a second extraction of the same bytes, which is the
      duplication this phase exists to remove. Not eligible, and counted.
    * ``uncaptured_revisions`` — revisions with no capture at all. Their
      documents are not in the corpus yet. Not eligible, named by document, and
      the corpus cannot be declared whole while any remain.
    """

    kb_id: str
    jurisdiction: str
    units: list[IndexableUnit] = field(default_factory=list)
    eligible_sections: list[str] = field(default_factory=list)
    unprojectable: list[dict[str, str]] = field(default_factory=list)
    superseded_sections: list[str] = field(default_factory=list)
    uncaptured_revisions: list[dict[str, str]] = field(default_factory=list)
    #: DATA_TRUTH D2: how many units were re-cut into identity-bearing,
    #: requirement-first text (the count is a receipt fact, not decoration).
    requirement_first_units: int = 0
    #: DATA_TRUTH D1b/D4: sections deliberately not projected because the
    #: committed exclusion table keeps their class out of the index, by class
    #: id. Distinct from ``unprojectable``: these are decisions, not failures.
    excluded_by_class: dict[str, int] = field(default_factory=dict)
    #: the same population as section ids (class id -> ids), so a coverage
    #: audit can explain the unindexed population from the plan's own receipt.
    excluded_sections: dict[str, list[str]] = field(default_factory=dict)

    @property
    def examined_sections(self) -> list[str]:
        return sorted({u.section_id for u in self.units})


def parent_section_id(chunk_id: str) -> str:
    """The section a hit belongs to. A split sub-unit resolves to its parent."""
    return chunk_id.split("#", 1)[0]


def split_text(text: str, limit: int = MAX_UNIT_CHARS) -> list[str]:
    """Ordered pieces of at most ``limit`` characters, split on a paragraph or
    sentence boundary where one is available so a sub-unit is still readable."""
    if len(text) <= limit:
        return [text]
    pieces: list[str] = []
    rest = text
    while len(rest) > limit:
        window = rest[:limit]
        cut = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(". "))
        if cut < limit // 2:
            cut = limit
        elif window[cut : cut + 2] == ". ":
            cut += 2
        pieces.append(rest[:cut])
        rest = rest[cut:]
    if rest:
        pieces.append(rest)
    return pieces


def _heading_of(row: dict[str, Any]) -> str:
    parts = [
        str(row.get("heading_path") or ""),
        str(row.get("title") or ""),
        str(row.get("path") or ""),
    ]
    seen: list[str] = []
    for part in parts:
        if part and part not in seen:
            seen.append(part)
    return " > ".join(seen)


def _span_of(entry: dict[str, Any]) -> tuple[int, int]:
    """``(char_start, char_end)``, treating an absent value as -1.

    Written out rather than ``int(x or -1)``: the FIRST section of every
    document starts at offset 0, and ``0 or -1`` is -1, which silently
    classified it as unanchored.
    """
    start = entry.get("char_start")
    end = entry.get("char_end")
    return (int(start) if start is not None else -1, int(end) if end is not None else -1)


def _date_of(value: Any) -> str:
    """A clock column as a lexicographically comparable ``YYYY-MM-DD``, or ``""``.

    ``recorded_from`` is a full timestamp in the store (``2026-09-05T13:12:41…``);
    left whole it would never compare ``<=`` to a ``known_at`` date —
    ``"2026-09-05T13:…" <= "2026-09-05"`` is false because the longer string
    sorts after its own prefix. Truncated, every date column is
    ``YYYY-MM-DD`` or empty, which is the only shape a ``.where()`` predicate
    can compare. An absent value is ``""`` (an open bound), never ``None``.
    """
    text = str(value or "")
    return text[:10] if len(text) >= 10 and text[4] == "-" and text[7] == "-" else ""


def _governing_revisions(repo: Any, jurisdiction: str) -> set[str]:
    """The revision_id of each document that governs its document *now*.
    The index holds every captured revision — history is answerable — so the
    row needs a cheap marker for "this revision has been replaced".
    ``plan.superseded_sections`` names pre-capture sections duplicating bytes
    the capture already covers, and those are not projected; the superseded
    population that IS in the index is a document's non-governing revisions
    (the old Glossary revision, a retired lifecycle). The selection rule is
    the store's own, the same one :func:`reading_assembly._revision_for` uses:
    newest live revision by ``(effective_date, retrieved_at)``, else the newest
    revision at all — derived from the store's columns, never re-derived from
    filenames or section text.

    DATA_TRUTH D6 (F5): "governs now" includes currency — a revision whose
    effective_date is in the future does not govern yet, however new it is.
    The pre-D6 rule marked the 2028 future-enforcement revisions governing,
    the index flagged their rows ``is_superseded = 0``, and the default
    search answered future text as current. History and future states stay
    answerable through the explicit clocks.
    """
    return _governing_revisions_at(repo, jurisdiction, valid_at="")


def _governing_revisions_at(repo: Any, jurisdiction: str, *, valid_at: str = "") -> set[str]:
    """Revision ids governing at valid_at (default today); D6: a future effective_date does not govern yet, history/future stay answerable via explicit clocks."""
    from portal.modules.compliance.core.temporal import now_iso

    today = valid_at or now_iso()[:10]
    rows = repo._conn.execute(
        """SELECT r.revision_id, r.logical_id, r.effective_date, r.inactive_date, r.retrieved_at
           FROM document_revisions r
           JOIN source_documents d ON d.logical_id = r.logical_id
           WHERE d.jurisdiction = ?
           ORDER BY r.logical_id, COALESCE(r.effective_date, ''), r.retrieved_at""",
        (jurisdiction,),
    ).fetchall()
    governing: dict[str, str] = {}
    latest: dict[str, str] = {}
    latest_blank: dict[str, str] = {}
    has_dated: set[str] = set()
    live: dict[str, str] = {}
    for row in rows:
        revision_id, logical_id = str(row[0]), str(row[1])
        effective = str(row[2] or "")
        inactive = str(row[3] or "")
        latest[logical_id] = revision_id
        if effective:
            has_dated.add(logical_id)
        else:
            latest_blank[logical_id] = revision_id
        if effective and effective <= today and not (inactive and inactive <= today):
            live[logical_id] = revision_id
        # a blank-dated revision can still be RETIRED (inactive_date set): the
        # CIP-x-7 lifecycle documents carry no effective date and an inactive
        # date of 2026-03-19 — they do not govern now on either clock.
        if not effective and inactive and inactive <= today:
            latest_blank.pop(logical_id, None)
    for logical_id, revision_id in live.items():
        governing[logical_id] = revision_id
    for logical_id, revision_id in latest_blank.items():
        # a document with no RECORDED effective dates anywhere: its newest
        # capture still governs it (a missing date is never read as future).
        # A blank-dated capture of a DATED document (a re-capture that lost
        # its control block) does not govern — the dated revisions decide.
        if logical_id in has_dated:
            continue
        # a blank-dated COMPANION ("<standard> technical rationale",
        # "<standard> implementation plan") inherits its base document's
        # currency: the CIP-010-5 technical rationale carried no dates and
        # answered future-enforcement text as current (F5's own example).
        base = next(
            (
                dated
                for dated in sorted(has_dated, key=len, reverse=True)
                if logical_id.startswith(dated + " ")
            ),
            None,
        )
        if base is not None and base not in live:
            continue
        governing.setdefault(logical_id, revision_id)
    # D6: all future-dated => nothing governs at requested date; use explicit clocks.
    return set(governing.values())


def _governing_revision_ids_for_document(
    repo: Any, logical_id: str, *, valid_at: str = ""
) -> list[str]:
    """Revision ids of logical_id that govern at valid_at (default today)."""
    row = repo._conn.execute(
        "SELECT jurisdiction FROM source_documents WHERE logical_id = ?",
        (logical_id,),
    ).fetchone()
    if row is None:
        return []
    jurisdiction = str(row[0] or "")
    governing = _governing_revisions_at(repo, jurisdiction, valid_at=valid_at)
    rows = repo._conn.execute(
        "SELECT revision_id FROM document_revisions WHERE logical_id = ?",
        (logical_id,),
    ).fetchall()
    return [str(r[0]) for r in rows if str(r[0]) in governing]


def _revisions_for_document(repo: Any, logical_id: str) -> list[dict[str, Any]]:
    """Revisions of a document with dates, for no-governing responses."""
    rows = repo._conn.execute(
        """SELECT revision_id, version, effective_date, inactive_date, lifecycle_status, retrieved_at
           FROM document_revisions WHERE logical_id = ?
           ORDER BY COALESCE(effective_date, ''), retrieved_at""",
        (logical_id,),
    ).fetchall()
    return [
        {
            "revision_id": str(r["revision_id"]),
            "version": str(r["version"] or ""),
            "effective_date": str(r["effective_date"] or ""),
            "inactive_date": str(r["inactive_date"] or ""),
            "lifecycle_status": str(r["lifecycle_status"] or ""),
        }
        for r in rows
    ]


def readable_revision_ids_for_document(
    repo: Any, logical_id: str, *, valid_at: str = ""
) -> tuple[list[str], str, list[dict[str, Any]]]:
    """Revision ids to read for logical_id: governing at valid_at/today, or latest labelled not-yet-in-force/retired when no date given."""
    from portal.modules.compliance.core.temporal import now_iso

    revisions = _revisions_for_document(repo, logical_id)
    if not revisions:
        return [], "", []
    if valid_at:
        gov = _governing_revision_ids_for_document(repo, logical_id, valid_at=valid_at)
        if gov:
            return gov, "", revisions
        return [], f"no revision governs at {valid_at}", revisions
    today = now_iso()[:10]
    gov = _governing_revision_ids_for_document(repo, logical_id, valid_at=today)
    if gov:
        return gov, "", revisions
    # No date given and nothing governs today: keep readable but labelled.
    latest = revisions[-1]
    effective = str(latest.get("effective_date") or "")
    inactive = str(latest.get("inactive_date") or "")
    if effective and effective > today:
        note = f"not yet in force (effective {effective})"
    elif inactive and inactive <= today:
        note = f"retired (inactive from {inactive})"
    else:
        note = "no governing revision as of today"
    return [str(latest["revision_id"])], note, revisions


def _today() -> str:
    from portal.modules.compliance.core.temporal import now_iso

    return now_iso()[:10]


# ── DATA_TRUTH D1b/D4: the committed exclusion table drives the plan ─────────
#
# The plan is "what will be indexed", so the classes deliberately kept out of
# the index live HERE and nowhere else: the same table the integrity check
# audits (scripts/compliance/truth/data_integrity.py). A class whose decision
# is ``excluded`` is out for a recorded reason; ``pending`` means observed but
# undecided (D4 decides from measured recall and decoy behaviour, L12) and
# until then it also stays out — the D2 rebuild must not bundle an undecided
# population change into its text change (L13). Flipping a class to
# ``indexed`` and re-projecting brings it in.


def exclusion_classes() -> list[dict[str, Any]]:
    """The committed index-exclusion classes, as plain dicts."""
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "data" / "index_exclusions.json"
    if not path.is_file():
        return []
    classes: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8")).get("classes", [])
    return classes


def _matching_class(
    classes: list[dict[str, Any]],
    jurisdiction: str,
    logical_id: str,
    unit_kind: str,
    role: str = "",
) -> str:
    """The id of the first class that KEEPS this section out, or ``""``.

    Only ``excluded`` and ``pending`` decisions keep a class out; ``indexed``
    means the class projects like everything else; ``excluded_builtin`` records
    a decision the plan applies through its own built-in rule.
    """
    for entry_class in classes:
        if entry_class.get("decision") not in (None, "excluded", "pending"):
            continue
        applies = entry_class.get("applies") or {}
        if applies.get("jurisdiction") and applies["jurisdiction"] != jurisdiction:
            continue
        pattern = applies.get("logical_id_regex")
        if pattern and not re.search(pattern, logical_id):
            continue
        kinds = applies.get("unit_kind")
        if kinds and unit_kind not in kinds:
            continue
        role_pattern = applies.get("role")
        if role_pattern and not re.search(role_pattern, role):
            continue
        return str(entry_class.get("id", ""))
    return ""


# ── DATA_TRUTH D2: identity-bearing, requirement-first Part units ────────────
#
# F2: a normative Part is stored as a docling table row that opens with the
# applicability column — "5.3 | High Impact BES Cyber Systems … | Identify
# individuals …" — and the embedded text carried no standard, requirement or
# Part identity, so the governing Part of its own topic ranked 12–739 of
# 12,837. The fix composes the Part's EMBEDDED text from canonical fields
# (the ``requirement_sections`` anchors plus the section's own text):
#
#     "<requirement id> — <requirement text>. Applies to: <applicable
#      systems>. Measures: <measures>."
#
# where the requirement id already reads "<standard> <Rn> Part <n.n>". The
# store is untouched (R3): the composition changes only what the index embeds
# and BM25-matches — a hit still resolves to the store's verbatim row, and the
# answer key's section-id citations are unaffected.

_PART_FIELD_SPLIT = " | "

#: DATA_TRUTH D2, measured: the composed unit must keep the requirement
#: sentence dominant. Parts whose requirement is short and whose applicability
#: block is long and SHARED (CIP-003-9 R1's 1.1.x family — five Parts whose
#: only distinctive text is which standard they point at) collapsed to rank
#: 120-261 under their own requirement sentence when the full applicability
#: and Measures text rode along: every Part of the family embedded almost
#: identically. The canonical fields stay in the unit, bounded.
_APPLIES_MAX_CHARS = 400
_MEASURES_MAX_CHARS = 600

#: below this, the requirement sentence is the unit's whole content and the
#: Applies/Measures tails are omitted from the composed embedding (measured,
#: D2: see requirement_first_texts).
SHORT_REQUIREMENT_CHARS = 120

_LEADING_PART_TOKEN = re.compile(r"^(?:R\d+(?:\.\d+)*|\d+(?:\.\d+)*)\.?\s+")

#: a section whose whole text is its own title, under this floor, is a
#: heading-only fragment (see _plan_gate).
FRAGMENT_MAX_CHARS = 120

#: the repeated page-furniture lines (banner, page counter), matched as whole
#: lines — the pre-D3 captures keep them inside section spans.
_FURNITURE_LINE_RE = re.compile(
    r"^\s*(?:PRIVATE\s+[–-]\s+FOR INTERNAL USE ONLY|Page \d+ of \d+)\s*$",
    re.MULTILINE | re.IGNORECASE,
)

#: a revision-log row: a dated change entry ("1.1 <operator name> — Added
#: CIP-002 Visio flow chart process. ... 05/04/2016"). The extractor's revision-history
#: cutoff needs the history heading; documents whose log is a headingless
#: table leak these rows into the operative population (measured, D3: the
#: largest unique-heading miss class). Change logs are document machinery,
#: not governing content.
_REVISION_ROW_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")
_REVISION_ROW_VERB_RE = re.compile(
    r"\b(Added|Removed|Updated|Revised|Changed|Performed|Corrected)\b"
)
_REVISION_ROW_MAX_CHARS = 500


def _bounded(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def normative_field(section_text: str) -> str:
    """The requirement sentence of a Part section's verbatim text.

    Applicability-first table rows carry it as the third pipe field; prose
    requirement units open with the requirement token (``R1. …``) and
    list-item Parts with the part number (``1.2.6. …``) — both are stripped
    so the sentence itself leads. Anything else is returned whole.
    """
    text = section_text.strip()
    if _PART_FIELD_SPLIT in text:
        fields = [f.strip() for f in text.split(_PART_FIELD_SPLIT)]
        if len(fields) >= 3 and fields[2]:
            return fields[2]
    if len(text) > 2 and text[0] == "R" and text[1].isdigit():
        _, _, rest = text.partition(".")
        if rest.strip():
            return rest.strip()
    match = _LEADING_PART_TOKEN.match(text)
    if match:
        rest = text[match.end() :].strip()
        if rest:
            return rest
    return text


def _requirement_anchors(repo: Any) -> tuple[dict[str, str], dict[str, list[str]], dict[str, str]]:
    """The requirement_sections anchors, grouped by relation.

    Returns (governing section per requirement, measure sections per
    requirement, first applicable-systems section per requirement).
    """
    rows = repo._conn.execute(
        """select requirement_id, section_id, relation
           from requirement_sections
           where relation in ('governing', 'measure', 'applicable_systems')"""
    ).fetchall()
    governing: dict[str, str] = {}
    measures: dict[str, list[str]] = {}
    applies: dict[str, str] = {}
    for row in rows:
        requirement_id = str(row["requirement_id"])
        section_id = str(row["section_id"])
        relation = str(row["relation"])
        if relation == "governing":
            governing[requirement_id] = section_id
        elif relation == "measure":
            measures.setdefault(requirement_id, []).append(section_id)
        elif relation == "applicable_systems" and requirement_id not in applies:
            applies[requirement_id] = section_id
    return governing, measures, applies


def _section_spans(repo: Any, section_ids: set[str]) -> dict[str, tuple[str, int, int]]:
    spans: dict[str, tuple[str, int, int]] = {}
    for section_id in section_ids:
        row = repo._conn.execute(
            "select revision_id, char_start, char_end from source_sections where section_id=?",
            (section_id,),
        ).fetchone()
        if row is not None:
            spans[section_id] = (
                str(row["revision_id"]),
                int(row["char_start"] or 0),
                int(row["char_end"] or 0),
            )
    return spans


def requirement_first_texts(repo: Any) -> dict[str, str]:
    """``governing section_id -> composed requirement-first text``.

    One entry per ``requirement_sections`` requirement carrying a governing
    anchor. Measure and applicable-systems anchors join in when present. A
    requirement with no governing anchor cannot be keyed to a section and is
    left out.
    """
    governing, measures, applies = _requirement_anchors(repo)
    wanted = (
        set(governing.values())
        | {s for ids in measures.values() for s in ids}
        | set(applies.values())
    )
    spans = _section_spans(repo, wanted)
    full_cache: dict[str, str] = {}

    def section_text(section_id: str) -> str:
        span = spans.get(section_id)
        if span is None:
            return ""
        revision_id, start, end = span
        if revision_id not in full_cache:
            full_cache[revision_id] = repo.get_document_text(revision_id) or ""
        full = full_cache[revision_id]
        if not full or not (0 <= start < end <= len(full)):
            return ""
        return full[start:end]

    def applicable_of(requirement_id: str, raw: str, governing_id: str) -> str:
        # The Part's OWN applicability column is the canonical field. The
        # applicable_systems anchors are not: on the live store they resolve to
        # other Parts' rows (measured, D2 dry-run — the anchor join names
        # whichever applicability row was anchored first, not this Part's), so
        # the composed text inherited another requirement's systems.
        if _PART_FIELD_SPLIT in raw:
            fields = [f.strip() for f in raw.split(_PART_FIELD_SPLIT)]
            if len(fields) >= 2 and fields[1]:
                return fields[1]
        applies_id = applies.get(requirement_id)
        if applies_id and applies_id != governing_id:
            return section_text(applies_id).strip()
        return ""

    composed: dict[str, str] = {}
    for requirement_id, section_id in governing.items():
        raw = section_text(section_id)
        if not raw:
            continue
        requirement = normative_field(raw)
        parts = [f"{requirement_id} — {requirement}"]
        # DATA_TRUTH D2, measured: when the requirement sentence is short, the
        # Applies/Measures tails bury the unit's only content — Part 1.1.1
        # ("Personnel and training (CIP-004)", 34 chars) scored 0.70 against
        # its own sentence with tails and 0.86 without; the sentence-only
        # clone-chunks score 0.95 and were the only things beating it. A short
        # requirement's identity + sentence IS the unit.
        if len(requirement) >= SHORT_REQUIREMENT_CHARS:
            applicable = applicable_of(requirement_id, raw, section_id)
            if applicable:
                parts.append(f"Applies to: {_bounded(applicable, _APPLIES_MAX_CHARS)}.")
            measure_bits = [
                bit
                for bit in (section_text(m).strip() for m in measures.get(requirement_id, []))
                if bit
            ]
            if measure_bits:
                parts.append(f"Measures: {_bounded(' '.join(measure_bits), _MEASURES_MAX_CHARS)}")
        composed[section_id] = " ".join(parts)
    return composed


def _unit_pieces(body: str, composed: str) -> list[str]:
    """The pieces one section projects as.

    DATA_TRUTH D2: a composed Part's identity replaces the raw body as the
    embedded text. The unit stays keyed to the same canonical section id;
    split sub-units (only for an over-long composition) repeat the identity
    line so no piece embeds as a headless fragment.
    """
    if not composed:
        return split_text(body)
    pieces = split_text(composed)
    if len(pieces) <= 1:
        return pieces
    identity = composed.split(" — ", 1)[0]
    return [
        piece if n == 0 else f"{identity} (continued) {piece}" for n, piece in enumerate(pieces)
    ]


def _unit_row(
    plan: ProjectionPlan,
    entry: dict[str, Any],
    *,
    section_id: str,
    revision_id: str,
    piece: str,
    headings: str,
    piece_start: int,
    piece_end: int,
    single: bool,
    n: int,
    is_governing: bool,
    tier: str,
) -> IndexableUnit:
    """One index row, carrying the store's predicate columns verbatim."""
    return IndexableUnit(
        chunk_id=section_id if single else f"{section_id}#{n}",
        section_id=section_id,
        kb_id=plan.kb_id,
        source_file=str(entry["alias_path"] or entry["logical_id"]),
        chunk_index=len(plan.units),
        text=piece,
        headings=headings,
        page=int(entry["page_start"] or 0),
        char_start=piece_start,
        char_end=piece_end,
        jurisdiction=str(entry["jurisdiction"] or ""),
        logical_id=str(entry["logical_id"] or ""),
        revision_id=revision_id,
        source_kind=str(entry["source_kind"] or ""),
        effective_from=_date_of(entry["effective_date"]),
        effective_to=_date_of(entry["inactive_date"]),
        recorded_from=_date_of(entry["recorded_from"]),
        recorded_to=_date_of(entry["recorded_to"]),
        is_superseded=0 if is_governing else 1,
        unit_kind=str(entry["unit_kind"] or ""),
        authority_tier=tier,
    )


def section_body_exclusion(title: str, path: str, body: str, *, operator_side: bool) -> str:
    """The eligibility rule for one section's BODY, shared by the projection
    and by delivery-time consumers (the dual-document payload, DATA_TRUTH
    Amendment 2 DD3b): ``""`` when the body is deliverable, otherwise the
    exclusion class that owns it — heading-only fragments (the whole text is
    its own heading line, under the fragment floor), furniture-only bodies
    (nothing survives the furniture strip), or revision-log rows (a dated
    change entry under an operative role).

    The TOC role is not body rule: it is the committed
    ``table_of_contents_sections`` exclusion class, applied by role.
    """
    stripped = body.strip()
    if not stripped:
        return ""
    title = (title or "").strip()
    path = (path or "").strip()
    heading_line = f"{path} {title}".strip()
    if title and len(body) < FRAGMENT_MAX_CHARS and stripped in (title, heading_line):
        return "regulatory_heading_only_fragments"
    if not _FURNITURE_LINE_RE.sub("", body).strip():
        return "regulatory_heading_only_fragments"
    if (
        operator_side
        and len(body) <= _REVISION_ROW_MAX_CHARS
        and _REVISION_ROW_DATE_RE.search(body)
        and _REVISION_ROW_VERB_RE.search(body)
    ):
        return "revision_log_rows"
    return ""


def _plan_gate(entry: dict[str, Any], full: str, classes: list[dict[str, Any]]) -> tuple[str, Any]:
    """Whether a section projects, and if not, which population records it.

    Verdicts: ``uncaptured`` (revision has no capture — the document is not in
    the corpus yet), ``superseded`` (a pre-capture row on a revision that now
    has one: the capture covers the same bytes, so the row is a duplicate, not
    a gap), ``excluded`` (an exclusion class owns it; detail = class id),
    ``unprojectable`` (detail = the recorded reason), ``ok`` (project).
    """
    if not full:
        return "uncaptured", None
    start, end = _span_of(entry)
    if start < 0:
        return "superseded", None
    excluded_class = _matching_class(
        classes,
        str(entry["jurisdiction"] or ""),
        str(entry["logical_id"] or ""),
        str(entry["unit_kind"] or ""),
        role=str(entry["role"] or ""),
    )
    if excluded_class:
        return "excluded", excluded_class
    if end <= start or end > len(full):
        return "unprojectable", f"span [{start}, {end}) does not resolve in the captured text"
    body = full[start:end]
    if not body.strip():
        return "unprojectable", "span is whitespace"
    # DATA_TRUTH D2/D3, measured: heading-only fragments — the section's whole
    # text is its own heading line, under the fragment floor — shadow every
    # real unit at their own heading: a 39-char "1.1.1 Personnel and training
    # (CIP-004)" fragment scored 0.895 against the sentence while the composed
    # Part scored 0.60, and the operator corpus's "1.0 Introduction \n"
    # fragments beat their own documents' body sections. The heading line is
    # number + words ("3.1.3 Shared Accounts") or just the words — match both.
    # D7's eligibility rule applies: the parent document carries the content;
    # the unit duplicates the heading.
    title = str(entry["title"] or "").strip()
    path = str(entry["path"] or "").strip()
    # D2/D3's body rules — heading-only fragments, furniture-only, revision-log
    # rows — live in ONE predicate shared with delivery time (Amendment 2 DD3b)
    from portal.modules.compliance.core.jurisdiction import is_operator_side

    body_class = section_body_exclusion(
        title, path, body, operator_side=is_operator_side(entry["jurisdiction"])
    )
    if body_class:
        return "excluded", body_class
    return "ok", None


def build_plan(repo: Any, *, jurisdiction: str, kb_id: str = "") -> ProjectionPlan:
    """Every canonical section of one jurisdiction, as indexable units.

    The eligible population is every section of every document in the
    jurisdiction. The examined population is those actually projected. A section
    that cannot yield verbatim text is in the first and not the second, and the
    reason is recorded — never dropped silently.

    Every unit carries the predicate columns (P1): the jurisdiction, document,
    revision, source kind, both clocks, supersession and unit kind, copied from
    the canonical store so a query can filter BEFORE ranking instead of sieving
    the results afterwards.
    """
    kb_id = kb_id or CORPUS_FOR_JURISDICTION.get(jurisdiction, jurisdiction)
    plan = ProjectionPlan(kb_id=kb_id, jurisdiction=jurisdiction)
    governing = _governing_revisions(repo, jurisdiction)
    requirement_first: dict[str, str] = (
        requirement_first_texts(repo) if jurisdiction == "US" else {}
    )
    classes = exclusion_classes()
    from portal.modules.compliance.core.tiers import recorded_tier

    tier_of: dict[str, str] = {}

    def _tier(logical_id: str, source_kind: str) -> str:
        if logical_id not in tier_of:
            tier_of[logical_id] = recorded_tier(logical_id, source_kind)
        return tier_of[logical_id]

    rows = repo._conn.execute(
        """SELECT s.section_id, s.revision_id, s.path, s.title, s.heading_path, s.role,
                  s.page_start, s.char_start, s.char_end, s.unit_kind, s.ordinal,
                  r.alias_path, r.effective_date, r.inactive_date,
                  r.recorded_from, r.recorded_to,
                  d.logical_id, d.source_kind, d.jurisdiction, d.title AS document_title
           FROM source_sections s
           JOIN document_revisions r ON r.revision_id = s.revision_id
           JOIN source_documents d ON d.logical_id = r.logical_id
           WHERE d.jurisdiction = ?
           ORDER BY d.logical_id, r.revision_id, s.ordinal, s.section_id""",
        (jurisdiction,),
    ).fetchall()

    texts: dict[str, str] = {}
    uncaptured: dict[str, str] = {}
    for row in rows:
        entry = dict(row)
        section_id = str(entry["section_id"])
        revision_id = str(entry["revision_id"])
        if revision_id not in texts:
            texts[revision_id] = repo.get_document_text(revision_id) or ""
        verdict, detail = _plan_gate(entry, texts[revision_id], classes)
        if verdict == "uncaptured":
            uncaptured[revision_id] = str(entry["logical_id"])
        elif verdict == "superseded":
            plan.superseded_sections.append(section_id)
        elif verdict == "excluded":
            plan.excluded_by_class[detail] = plan.excluded_by_class.get(detail, 0) + 1
            plan.excluded_sections.setdefault(detail, []).append(section_id)
        else:
            _plan_ok(
                plan,
                entry,
                section_id,
                revision_id,
                texts[revision_id],
                verdict,
                detail,
                governing,
                requirement_first,
            )
    plan.uncaptured_revisions = [
        {"revision_id": rid, "logical_id": logical} for rid, logical in sorted(uncaptured.items())
    ]
    return plan


def _plan_ok(
    plan: ProjectionPlan,
    entry: dict[str, Any],
    section_id: str,
    revision_id: str,
    full: str,
    verdict: str,
    detail: str,
    governing: set[str],
    requirement_first: dict[str, str],
) -> None:
    """Project one section that passed the gate ('ok') or record why not ('unprojectable')."""
    if verdict == "unprojectable":
        plan.unprojectable.append({"section_id": section_id, "reason": detail})
        return
    plan.eligible_sections.append(section_id)
    start, end = _span_of(entry)
    body = full[start:end]
    headings = _heading_of(entry)
    # DATA_TRUTH D3 (F3): the operator corpus's embedded text carried no
    # document title — sections embed as bare heading paths, so "Shared
    # Accounts" from one procedure competes with every other document's
    # identically-titled section and the document itself is unretrievable.
    from portal.modules.compliance.core.jurisdiction import is_operator_side

    if is_operator_side(entry["jurisdiction"]):
        document_title = str(entry.get("document_title") or "").strip()
        if document_title:
            headings = f"{document_title} > {headings}" if headings else document_title
    composed = requirement_first.get(section_id, "")
    pieces = _unit_pieces(body, composed)
    if composed:
        plan.requirement_first_units += 1
    from portal.modules.compliance.core.tiers import recorded_tier

    tier = recorded_tier(str(entry["logical_id"] or ""), str(entry["source_kind"] or ""))
    for n, piece in enumerate(pieces):
        if composed:
            # the composition is not store text: the span stays the
            # section's real store coordinates, never the composed piece's
            piece_start, piece_end = start, end
        else:
            offset = sum(len(p) for p in pieces[:n])
            piece_start, piece_end = start + offset, start + offset + len(piece)
        plan.units.append(
            _unit_row(
                plan,
                entry,
                section_id=section_id,
                revision_id=revision_id,
                piece=piece,
                headings=headings,
                piece_start=piece_start,
                piece_end=piece_end,
                single=len(pieces) == 1,
                n=n,
                is_governing=revision_id in governing,
                tier=tier,
            )
        )


def boundary_receipt(
    repo: Any,
    plan: ProjectionPlan,
    *,
    scope_sections: list[str] | None = None,
    index_generation: str = "",
) -> dict[str, Any]:
    """The boundary, as a fact rather than as a fixture (P4.6).

    ``eligible_sections`` is every section in the declared corpus;
    ``examined_sections`` is those projected and searchable;
    ``document_revision_hashes`` come from the store. ``complete`` is true only
    when the two sets are equal — which is exactly the claim an absence rests
    on, and which was previously unprovable because no production code path ever
    emitted this at all.

    ``scope_sections`` narrows the declared population to a requested subset
    (one standard, one requirement's neighbourhood); the receipt is complete
    when every section in THAT population was examined.
    """
    eligible = set(plan.eligible_sections)
    examined = set(plan.examined_sections)
    if scope_sections is not None:
        scope = set(scope_sections)
        eligible &= scope
        examined &= scope
    omissions = sorted(eligible - examined)
    revision_hashes = {
        str(row[0]): str(row[1])
        for row in repo._conn.execute(
            """SELECT DISTINCT r.logical_id, r.revision_id
               FROM document_revisions r
               JOIN source_documents d ON d.logical_id = r.logical_id
               WHERE d.jurisdiction = ?""",
            (plan.jurisdiction,),
        ).fetchall()
    }
    return {
        "kb_id": plan.kb_id,
        "jurisdiction": plan.jurisdiction,
        "acquisition_mode": "RETRIEVAL",
        "index_generation": index_generation,
        "eligible_sections": sorted(eligible),
        "examined_sections": sorted(examined),
        "document_revision_hashes": revision_hashes,
        "omissions": omissions,
        "omission_reasons": [
            entry for entry in plan.unprojectable if entry["section_id"] in set(omissions)
        ],
        "superseded_sections": len(plan.superseded_sections),
        "documents_not_captured": sorted({r["logical_id"] for r in plan.uncaptured_revisions}),
        # whole means: every eligible section examined, AND no document of this
        # jurisdiction still waiting to be captured. A corpus missing a document
        # cannot carry an absence claim about the jurisdiction, only about the
        # documents it does hold.
        "complete": bool(eligible) and not omissions,
        "corpus_whole": bool(eligible) and not omissions and not plan.uncaptured_revisions,
    }


def section_population_fingerprint(repo: Any, jurisdiction: str = "") -> str:
    """A hash over the section population the index is a projection OF.

    ``projections.canonical_fingerprint`` hashes ``section_id || role``, which
    does not change when a section's TEXT changes. The retrieval manifest needs
    the stronger statement: this covers each section's identity, its span and
    its revision, so a re-capture that moves a boundary marks the index STALE.

    Fingerprinted **per jurisdiction** by default, because the corpora are
    projected independently. A store-wide hash makes writing one operator note
    mark the regulatory index stale, which is false and trains people to ignore
    the signal. Pass no jurisdiction for the whole population.
    """
    import hashlib
    import json

    clause = "WHERE d.jurisdiction = ?" if jurisdiction else ""
    params = (jurisdiction,) if jurisdiction else ()
    rows = repo._conn.execute(
        f"""SELECT s.section_id, s.revision_id, s.char_start, s.char_end, s.unit_kind
            FROM source_sections s
            JOIN document_revisions r ON r.revision_id = s.revision_id
            JOIN source_documents d ON d.logical_id = r.logical_id
            {clause}
            ORDER BY s.section_id""",  # noqa: S608 - fixed clause, parameterised value
        params,
    ).fetchall()
    digest = hashlib.sha256()
    digest.update(json.dumps([list(map(str, r)) for r in rows], separators=(",", ":")).encode())
    return digest.hexdigest()


# ── resolution: a section id back to its verbatim text and provenance ───────

#: a colon-declaring lead-in; bracketed VRF/Time-Horizon trailers are metadata, not prose
_LEADIN_TAIL = re.compile(r":\s*(?:\[[^\]]*\]\s*)*$")

#: the unit's own number, from the dotted section path or the text it opens with
_PATH_NUMBER = re.compile(r"\d+(?:\.\d+)*")
_TEXT_NUMBER = re.compile(r"^\s*(?:(\d+(?:\.\d+)*)|R(\d+))\.?(?:\s|\.)")


def _unit_number(entry: dict[str, Any], text: str) -> str:
    """The number the document gives this unit, or '' when it has none."""
    path = str(entry.get("path") or "").strip()
    if _PATH_NUMBER.fullmatch(path):
        return path
    match = _TEXT_NUMBER.match(text or "")
    if match is None:
        return ""
    return match.group(1) or match.group(2) or ""


def _ordered_units(repo: Any, revision_id: str) -> list[dict[str, Any]]:
    """Every unit of a revision in reading order."""
    return [
        dict(row)
        for row in repo._conn.execute(
            "SELECT section_id, path, ordinal, char_start, char_end FROM source_sections"
            " WHERE revision_id = ? AND char_start >= 0 ORDER BY ordinal",
            (revision_id,),
        ).fetchall()
    ]


def _declared_list_end(full: str, units: list[dict[str, Any]], at: int, number: str) -> int:
    """Exclusive char end of the unbroken run of descendants of ``number``; -1 if none."""
    end = -1
    for unit in units[at + 1 :]:
        child = _unit_number(unit, full[int(unit["char_start"]) : int(unit["char_end"])])
        if not child.startswith(f"{number}."):
            break
        end = int(unit["char_end"])
    return end


def _attach_declared_lists(
    repo: Any, entries: dict[str, dict[str, Any]], texts: dict[str, str]
) -> None:
    """Hand a colon-terminated lead-in the list it declares, naming the source ids."""
    leadins = [
        entry
        for entry in entries.values()
        if _LEADIN_TAIL.search((entry.get("text") or "").rstrip("\n"))
    ]
    for revision_id in {str(entry.get("revision_id") or "") for entry in leadins}:
        full = texts.get(revision_id) or ""
        units = _ordered_units(repo, revision_id) if full else []
        position = {str(unit["section_id"]): i for i, unit in enumerate(units)}
        for entry in leadins:
            if str(entry.get("revision_id") or "") != revision_id:
                continue
            at = position.get(str(entry.get("section_id")), -1)
            number = _unit_number(entry, entry.get("text", ""))
            if at < 0 or not number:
                continue
            end = _declared_list_end(full, units, at, number)
            if end < 0:
                continue
            entry["text"] = full[int(entry["char_start"]) : end]
            entry["continued_to"] = end
            entry["continued_by"] = [
                str(unit["section_id"]) for unit in units[at + 1 :] if int(unit["char_start"]) < end
            ]


def resolve_sections(repo: Any, section_ids: list[str]) -> dict[str, dict[str, Any]]:
    """``section_id -> verbatim text plus everything needed to cite it``.

    This is the other half of one identity space: a search hit, a boundary
    receipt entry, a stored answer's citation and an operator's note all name a
    ``section_id``, and all of them resolve here. A sub-unit id
    (``<section_id>#<n>``) resolves to its parent section — splitting is a
    projection detail.

    An id that does not resolve is simply absent from the result. The caller
    reports it as unresolvable; this function never invents a row.
    """
    wanted = {parent_section_id(str(s)) for s in section_ids if s}
    if not wanted:
        return {}
    out: dict[str, dict[str, Any]] = {}
    texts: dict[str, str] = {}
    marks = ",".join("?" for _ in wanted)
    rows = repo._conn.execute(
        f"""SELECT s.section_id, s.revision_id, s.path, s.title, s.heading_path, s.role,
                   s.unit_kind, s.ordinal, s.page_start, s.page_end, s.char_start, s.char_end,
                   s.table_ref, s.extractor,
                   r.alias_path, r.logical_id, r.effective_date, r.approved_date,
                   r.inactive_date, r.version, r.document_number, r.lifecycle_status,
                   r.recorded_from, r.recorded_to,
                   d.title AS document_title, d.source_kind, d.jurisdiction, d.issuer
            FROM source_sections s
            JOIN document_revisions r ON r.revision_id = s.revision_id
            JOIN source_documents d ON d.logical_id = r.logical_id
            WHERE s.section_id IN ({marks})""",  # noqa: S608 - placeholders only
        tuple(sorted(wanted)),
    ).fetchall()
    for row in rows:
        entry = dict(row)
        revision_id = str(entry["revision_id"])
        if revision_id not in texts:
            texts[revision_id] = repo.get_document_text(revision_id) or ""
        full = texts[revision_id]
        start, end = _span_of(entry)
        entry["text"] = full[start:end] if full and 0 <= start < end <= len(full) else ""
        entry["headings"] = _heading_of(entry)
        entry["resolvable"] = bool(entry["text"])
        # P4: a section always arrives labelled with its authority — "" is
        # untiered and stays visible as untiered.
        from portal.modules.compliance.core.tiers import recorded_tier

        entry["authority_tier"] = recorded_tier(
            str(entry["logical_id"] or ""), str(entry["source_kind"] or "")
        )
        _attach_register_facts(repo, entry)
        out[str(entry["section_id"])] = entry
    _attach_declared_lists(repo, out, texts)
    return out


#: The Register facts a section inherits from the requirement it carries. Each
#: is READ from the register node, never re-derived here: SUBSTRATE_PROPERTIES_V1
#: P1 re-derived tier and both clocks as projection columns only because the
#: graph was unreachable, and where the Register carries a fact it is the source
#: and the projected column is its carrier.
REGISTER_FACTS: tuple[str, ...] = (
    "vrf",
    "time_horizon",
    "applicable_systems",
    "lifecycle_state",
)


def _attach_register_facts(repo: Any, entry: dict[str, Any]) -> None:
    """Ride the Register's per-requirement facts in on the join.

    A section with a ``governing`` join carries the requirement's identity and
    the facts that requirement already holds. Nothing is attached to a section
    with no join — an unanchored section stays exactly as resolved, rather than
    acquiring a plausible-looking blank.

    Where the Register's ``authority_tier`` and the document-derived
    ``authority_tier`` disagree, the disagreement is REPORTED on the entry
    (``authority_tier_disagreement``) and neither value is overwritten. Two
    derivations of one fact silently differing is the identity-space failure
    this module has already had twice; the one thing that must not happen is
    for one to quietly win.
    """
    entry["requirement_ids"] = []
    entry["relations"] = []
    try:
        pairs = repo.requirements_for_section(str(entry["section_id"]))
    except Exception:  # noqa: BLE001 — the join is an enrichment, never a gate
        return
    if not pairs:
        return
    entry["requirement_ids"] = sorted({rid for rid, _ in pairs})
    entry["relations"] = sorted({rel for _, rel in pairs})
    governing = [rid for rid, rel in pairs if rel == "governing"]
    if not governing:
        return
    from portal.modules.compliance.core.cip_register import node_index

    node = node_index().get(governing[0])
    if node is None:
        return
    entry["requirement_id"] = node.id
    for fact in REGISTER_FACTS:
        entry[fact] = getattr(node, fact, "") or ""
    register_tier = "" if node.authority_tier is None else str(node.authority_tier)
    entry["register_authority_tier"] = register_tier
    projected = str(entry.get("authority_tier") or "")
    if projected and register_tier and projected != register_tier:
        entry["authority_tier_disagreement"] = (
            f"register says tier {register_tier} for {node.id}, "
            f"the document projection says tier {projected}"
        )


def sections_in_scope(
    repo: Any,
    *,
    jurisdiction: str = "",
    logical_id: str = "",
    revision_id: str = "",
    path_prefix: str = "",
    valid_at: str = "",
) -> list[str]:
    """Every section id matching a declared scope, in reading order.

    This is what makes a boundary receipt a claim about something: the scope is
    stated as a query over the store, the population is whatever that query
    returns, and the receipt says so.

    When ``valid_at`` is provided the function returns only sections of the
    revision that governed at that date (the same rule :func:`_governing_revisions_at`
    uses).  Without it the function returns every revision — the caller can
    then pick or the caller can pass ``valid_at`` to get a single revision.
    """
    clauses, params = ["s.char_start >= 0"], []
    if jurisdiction:
        clauses.append("d.jurisdiction = ?")
        params.append(jurisdiction)
    if logical_id:
        clauses.append("d.logical_id = ?")
        params.append(logical_id)
    if revision_id:
        clauses.append("s.revision_id = ?")
        params.append(revision_id)
    if path_prefix:
        clauses.append("(s.path LIKE ? OR s.heading_path LIKE ? OR s.title LIKE ?)")
        params.extend([f"%{path_prefix}%"] * 3)
    if valid_at and logical_id:
        gov = _governing_revision_ids_for_document(repo, logical_id, valid_at=valid_at)
        if gov:
            clauses.append("s.revision_id IN (" + ",".join("?" for _ in gov) + ")")
            params.extend(gov)
        else:
            return []
    rows = repo._conn.execute(
        f"""SELECT s.section_id FROM source_sections s
            JOIN document_revisions r ON r.revision_id = s.revision_id
            JOIN source_documents d ON d.logical_id = r.logical_id
            WHERE {" AND ".join(clauses)}
            ORDER BY d.logical_id, s.revision_id, s.ordinal, s.section_id""",  # noqa: S608
        tuple(params),
    ).fetchall()
    return [str(r[0]) for r in rows]
