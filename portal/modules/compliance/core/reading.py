"""The reading judgment — one pass that reads both sides and judges per duty.

The architecture this replaces asked three sealed models three decomposed
questions and gated each on the last:

    alignment  "is candidate X the SAME duty as the governing Part?"
    council    "does this PRE-ANALYZED packet satisfy the unit?"
    reporter   "characterise coverage; do not re-judge, never reverse"

The first question is the one that fails, and it fails because it is malformed.
Acceptance case 10 supplies the proof. Its L22 reads "SMEs shall complete that
patch-applicability evaluation once every 40 calendar days" — a cadence fragment
constraining a duty stated in a sibling clause, not a duty of its own. Asked
SAME-or-DIFFERENT about it, two of three seats answered DIFFERENT *while
emitting a correct 35/40 operand binding*: a sane answer to a question with no
correct answer. Quorum then resolved L22 to DIFFERENT, ``_allowed_internal_ids``
struck it from the citable set, the reporter's WEAKER_COMMITMENT gap cited the
one document the gap is about, and the Part came back UNRESOLVED with empty
``covered`` and ``gaps`` — discarding a council determination of PARTIAL/GAP
that was already correct.

Measured on that same case with the same three models, asked to read instead
(portal/modules/compliance/data/private/runs/READING_JUDGMENT_V1.md): every seat returned
``documentary_coverage: PARTIAL`` with a WEAKER_COMMITMENT gap, and two of three
were correct on every citation. The seats were never the defect.

So duty enumeration happens *as part of reading the Part*, and no candidate is
ever classified on its own. The deterministic layer that follows is demoted from
verdict authority to evidence verification: it proves a cited span exists in the
pinned source and that a claimed quantity is really there. A verification
failure marks the **citation** unverified and names it; it downgrades the
verdict only when the unverifiable claim is the one the verdict rests on.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from math import ceil
from typing import Any, cast

from portal.modules.compliance.core.comparison import (
    ExpressionNode,
    Status,
    evaluate_expression,
)
from portal.modules.compliance.core.determination import (
    AssessmentContext,
    AssessmentRequest,
    CoveredCommitment,
    ExplanationUncertainty,
    GroundedGap,
    SourceSlice,
)

__all__ = [
    "DutyFinding",
    "ReadingJudgment",
    "build_reading_packet",
    "read_and_judge",
    "verify_judgment",
]

_FINDINGS = ("COVERED", "PARTIAL", "MISSING")
_GAP_KINDS = ("OMISSION", "WEAKER_COMMITMENT", "CONTRADICTION", "OUTDATED_LANGUAGE")
_COVERAGE = ("FULL", "PARTIAL", "NONE", "UNRESOLVED")

# A read of a Part plus its candidates, per-duty findings and cited ids. The
# 900-token council budget was sized for a one-sentence rationale.
_READING_BUDGET = 8192


READING_SYSTEM = """You are a compliance analyst. You are given one governing requirement in full and the operator's candidate material in full. Read both and decide whether the operator's material satisfies the requirement and its evident intent.

Work in this order.

1. READ THE GOVERNING REQUIREMENT — its text, its parent lead-in, the definitions and references it depends on, and the standard's own Measures. ENUMERATE EVERY MANDATORY DUTY IT IMPOSES. One entry per duty, each carrying the governing slice ids that establish it.
   References are supplied so you can resolve terms the Part uses. A reference is CONTEXT, never a duty: never enumerate a duty from a reference, and never judge the operator against a reference's own obligations.

2. READ THE OPERATOR'S CANDIDATE MATERIAL in full.

3. JUDGE EACH ENUMERATED DUTY: "COVERED", "PARTIAL" or "MISSING", citing the candidate slice ids that support the finding, and where a quantity is involved the exact operand text from each side.

4. DERIVE "documentary_coverage" from the per-duty findings, with a rationale naming which duties drove it.

5. For every duty that is not COVERED, emit a gap.

HOW TO READ:
- A different deadline on the same duty is WEAKER OR STRICTER COVERAGE OF THAT DUTY, never a different duty. 40 days against a required 35 is PARTIAL with a WEAKER_COMMITMENT gap. 30 days against a required 35 is COVERED — stricter is never a violation.
- Candidate clauses are read TOGETHER. One clause may state an activity and another its cadence; a cadence clause referring to "that evaluation" implements the activity named in a sibling clause. Never judge a fragment in isolation.
- A clause may implement only part of a duty and still cover that part.
- Material about a different activity, a different standard or a disjoint population is simply not evidence for this Part. Say so and move on — it is not a contradiction and it creates no uncertainty.
- One adequate policy or procedure can suffice. Neither both document classes nor a percentage of matching wording is required.
- A term alignment described as dated, or as last checked or aligned at some past time, is not current alignment: the mapping is stale, so the duty is PARTIAL with an OUTDATED_LANGUAGE gap even when the substantive duty is otherwise satisfied.
- Do not infer a commitment from silence. Do not invent obligations the Part does not impose.
- CHOOSING THE GAP KIND. Use the operator's own words to decide:
  * CONTRADICTION — the material AUTHORISES or REQUIRES what the Part forbids or conditions. A Part that permits an act only with a named approval, against material letting anyone do it without that approval, is a contradiction: the condition has been removed, not merely loosened.
  * WEAKER_COMMITMENT — the material addresses the duty but commits to LESS than the Part requires: a longer interval, or a mandatory element made optional. The duty survives in weakened form.
  * OUTDATED_LANGUAGE — the material rests on a term alignment described as dated or last checked at some past time.
  * OMISSION — nothing supplied addresses the duty AT ALL. If you can cite candidate material that bears on the duty, the gap is one of the three above, never an OMISSION.
- An OMISSION gap asserts that NOTHING supplied addresses the duty. That is a claim about the completeness of the search, which you cannot see: it is carried by a completeness receipt. Emit an OMISSION only by selecting a supplied allowed_boundary_proof_ids value into the gap's "boundary_proof_id", leaving its counterevidence empty. If no boundary proof id is supplied, absence is not provable — record the duty as MISSING and say in "uncertainties" that the search boundary was not proven complete. Never invent a boundary id.

documentary_coverage:
- "FULL" only when EVERY enumerated duty is COVERED with at least one cited candidate slice id.
- "PARTIAL" when at least one duty is COVERED or PARTIAL and at least one is not COVERED.
- "NONE" when no duty is COVERED or PARTIAL.
- "UNRESOLVED" only when you cannot read the material supplied.

Cite slice ids only, taken from the supplied selectable ids. Never write a quoted span, an ellipsis or a character offset; the application emits the stored text for the ids you select.

Return ONE JSON object:
{"duties":[{"duty_id":"d1","statement":"...","governing_slice_ids":["..."],"finding":"COVERED|PARTIAL|MISSING","candidate_slice_ids":["..."],"governing_operand":"","candidate_operand":"","rationale":"..."}],"documentary_coverage":"FULL|PARTIAL|NONE|UNRESOLVED","rationale":"...","gaps":[{"duty_id":"d1","kind":"OMISSION|WEAKER_COMMITMENT|CONTRADICTION|OUTDATED_LANGUAGE","missing_commitment":"...","governing_slice_ids":["..."],"internal_counterevidence_slice_ids":["..."]}],"uncertainties":[{"reason":"...","source_slice_ids":["..."]}]}"""


OBLIGATION_READING_SYSTEM = """You are judging one expressly named regulatory Part against the operator's described practice and the current source material.

The packet supplies code-derived obligation atoms and the stored boolean expression for this Part. Do not enumerate duties, merge atoms, change their wording, or change their logic. Return exactly one status for each supplied atom id. The application combines those statuses with the supplied expression.

For each atom choose:
- SUPPORTED only when a current source or the operator's explicit description establishes the required practice or performance.
- CONTRADICTED only when a current source or the operator's explicit description affirmatively shows that the required element is not met.
- UNRESOLVED when the supplied material does not establish either result.

A policy or procedure that only repeats a duty is not evidence that an action was performed. For that case use basis=restatement_only and status=UNRESOLVED. Do not infer that an action happened from the rule, a plan template, an analyst note, or a prior answer. The current-turn operator description is unverified; if it supports a result, use basis=described_practice and cite its exact slice id. Recorded performance must be cited to a current operator source whose source_function is EVIDENCE_ARTIFACT. An operative policy, procedure or work instruction may support what the procedure requires, but does not by itself prove completed performance.

The packet may also include guidance_sections from the standard's Measures, Guidelines and Technical Basis, Technical Rationale, or RSAW. These are guidance or example evidence, never additional obligations and never proof that the operator performed an action. They may help distinguish performance evidence from a restatement. For every atom that is not SUPPORTED, choose applicable supplied guidance section ids in guidance_section_ids. Do not add a duty from guidance. If guidance was omitted for the window, do not pretend it was read.

Use only supplied selectable candidate slice ids and exact contiguous quotations from their text. Never cite context_only entries. Do not state rule content beyond the supplied atom text. Do not add conclusions about severity, VSL, or other standards.

Return ONE JSON object, with no prose outside it:
{"atoms":[{"atom_id":"...","status":"SUPPORTED|CONTRADICTED|UNRESOLVED","basis":"recorded_performance|described_practice|restatement_only|no_support","evidence_quotes":[{"slice_id":"...","quote":"exact contiguous text"}],"guidance_section_ids":["..."]}]}"""


@dataclass
class DutyFinding:
    """One mandatory duty the Part imposes, and how the operator's material met it."""

    duty_id: str
    statement: str
    finding: str  # COVERED | PARTIAL | MISSING
    governing_slice_ids: list[str] = field(default_factory=list)
    candidate_slice_ids: list[str] = field(default_factory=list)
    governing_operand: str = ""
    candidate_operand: str = ""
    rationale: str = ""
    unverified_citations: list[str] = field(default_factory=list)
    unverified_operands: list[str] = field(default_factory=list)
    #: citations resolved to a non-operative candidate (traceability row, ToC,
    #: control page, commentary) — demoted, never implementation evidence
    non_operative_citations: list[str] = field(default_factory=list)
    #: citations resolved to a superseded internal revision — stale, demoted
    stale_citations: list[str] = field(default_factory=list)
    #: deterministic quantitative direction after same-duty correspondence
    #: ("" when no quantity applies): EQUIVALENT | MORE_RESTRICTIVE |
    #: LESS_RESTRICTIVE | INCOMPARABLE
    quantity_direction: str = ""

    @property
    def verified_support(self) -> bool:
        """At least one candidate citation that actually resolved AND is
        operative and current — a copied traceability row or a stale revision
        is not support (lesson L18)."""
        demoted = (
            set(self.unverified_citations)
            | set(self.non_operative_citations)
            | set(self.stale_citations)
        )
        return bool(set(self.candidate_slice_ids) - demoted)


@dataclass
class ReadingJudgment:
    """The product of one reading pass, after verification."""

    documentary_coverage: str = "UNRESOLVED"
    rationale: str = ""
    duties: list[DutyFinding] = field(default_factory=list)
    covered: list[CoveredCommitment] = field(default_factory=list)
    gaps: list[GroundedGap] = field(default_factory=list)
    uncertainties: list[ExplanationUncertainty] = field(default_factory=list)
    valid: bool = False
    failure: str = ""
    downgraded_from: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    #: separated per-duty outcomes (Phase 9): one tag per duty from
    #: ALIGNED | PARTIAL | MISALIGNED | STRICTER | EVIDENCE_ONLY | CONFLICT,
    #: plus the judgment-level conflict/boundary flags. Documentary verdicts
    #: remain the P1 contract's dimensions; this is the finer duty grain.
    outcomes: dict[str, Any] = field(default_factory=dict)


# ── packet ──────────────────────────────────────────────────────────────────


def _add_obligation_packet_context(packet: dict[str, Any], request: AssessmentRequest) -> None:
    if not request.metadata.get("obligation_atoms"):
        return
    packet["question"] = str(request.metadata.get("analyst_question") or "")
    packet["operator_description"] = {
        "slice_id": str(request.metadata.get("operator_description_id") or ""),
        "text": str(request.metadata.get("operator_description") or ""),
        "note": "unverified current-turn description, not a stored performance record",
    }
    packet["governing"]["obligation_atoms"] = request.metadata["obligation_atoms"]
    packet["governing"]["obligation_expression"] = request.metadata.get("obligation_expression")
    # Other source functions remain named as context without selectable text.
    selectable: list[dict[str, Any]] = []
    context_only: list[dict[str, str]] = []
    for candidate in packet["candidates"]:
        source_function = str(candidate.get("source_function") or "")
        allowed_function = bool(candidate.get("operative")) or (
            source_function == "EVIDENCE_ARTIFACT"
        )
        if candidate.get("revision_current") is True and allowed_function:
            selectable.append(candidate)
        else:
            context_only.append(
                {
                    "candidate_id": str(candidate.get("candidate_id") or ""),
                    "source_function": source_function or "UNRESOLVED",
                    "note": str(candidate.get("note") or "not selectable as evidence"),
                }
            )
    packet["candidates"] = selectable
    packet["context_only"] = context_only


def _context_block(slices_: list[Any], role_label: str, note: str) -> list[dict[str, Any]]:
    return [
        {
            "slice_id": item.slice_id,
            "ref": item.ref,
            "role": role_label,
            "locator": item.locator,
            "text": item.text,
            "note": note,
        }
        for item in slices_
    ]


def _guidance_packet_context(
    request: AssessmentRequest, source_slices: list[Any]
) -> dict[str, dict[str, Any]]:
    guidance_sections = list(request.metadata.get("guidance_sections") or [])
    use_assembled = bool(guidance_sections)
    measures = [item for item in source_slices if item.role == "measure"]
    basis = [item for item in source_slices if item.role == "technical_basis"]
    rationale = [item for item in source_slices if item.role == "technical_rationale"]
    return {
        "governing": {
            "measures": _context_block(
                [] if use_assembled else measures,
                "MEASURE",
                "evidence expectation; not an additional duty or selectable duty evidence",
            ),
            "technical_basis": _context_block(
                [] if use_assembled else basis,
                "TECHNICAL_BASIS",
                "interpretive context; not binding text or selectable duty evidence",
            ),
            "technical_rationale": _context_block(
                [] if use_assembled else rationale,
                "TECHNICAL_RATIONALE",
                "standard guidance, not binding text, an additional duty, or proof of performance",
            ),
        },
        "packet": {
            "guidance_sections": guidance_sections,
            "guidance_trace": dict(request.metadata.get("guidance_trace") or {}),
            "guidance_note": (
                "Guidance sections are distinct from binding Part text. They explain examples "
                "and interpretation; they create no additional duty and do not prove performance."
            ),
        },
    }


def build_reading_packet(request: AssessmentRequest, *, repository: Any = None) -> dict[str, Any]:
    """Both sides in full, with references marked as context rather than duties.

    Two structural choices are load-bearing, each isolated by single-factor
    ablation on the live case-10 packet (THINKING_CONFOUND_V1.md §4):

    * A reference-closure entry is a **different duty**. Presented among the
      governing slices and in ``selectable_slice_ids``, it reads as co-equal
      governing material, and granite anchored the candidate against it rather
      than against the Part. Here references are a separate, clearly labelled
      block and are never selectable as duty evidence.
    * The applicability ``scope`` block flipped mistral. Duty coverage is not an
      applicability question, and applicability is already decided upstream, so
      the packet carries a one-line note instead of the decision surface.
    """
    governing = request.governing
    candidates = list(request.candidate_set.records) if request.candidate_set else []

    gov_slices = [
        s for s in (governing.source_slices if governing else []) if s.role == "governing"
    ]
    ref_slices = [
        s for s in (governing.source_slices if governing else []) if s.role == "reference"
    ]
    all_governing_slices = governing.source_slices if governing else []
    guidance_context = _guidance_packet_context(request, all_governing_slices)

    packet: dict[str, Any] = {
        "governing": {
            "ref": governing.ref if governing else request.requirement_id,
            "part_text": governing.part_text if governing else "",
            "lead_in": governing.lead_in if governing else "",
            "definitions": list(governing.definitions) if governing else [],
            # NOT selectable, and named so the model cannot mistake it for a duty
            "references_for_term_resolution_only": [
                {
                    **r,
                    "note": "context for resolving a term in the Part; not a duty under assessment",
                }
                for r in (list(governing.references) if governing else [])
            ],
            **guidance_context["governing"],
            "applicable_systems": governing.applicable_systems if governing else "",
            "selectable_slice_ids": [s.slice_id for s in gov_slices],
            "source_slices": [
                {"slice_id": s.slice_id, "ref": s.ref, "role": s.role, "text": s.text}
                for s in gov_slices
            ],
        },
        "candidates": [
            {
                "candidate_id": c.candidate_id,
                "document_id": c.document_id,
                "locator": c.locator,
                "text": c.text,
                "selectable_slice_ids": ([c.source_slice.slice_id] if c.source_slice else []),
            }
            for c in candidates
        ],
        "scope_note": (
            "applicability for this Part is already decided upstream; "
            "do not re-decide it and do not treat it as evidence"
        ),
        # An OMISSION asserts that NOTHING in the corpus addresses the duty.
        # That is a claim about the search boundary, which the reader cannot
        # see, so it is carried by a completeness receipt. Empty here means the
        # boundary was not proven complete and absence is therefore unprovable.
        "allowed_boundary_proof_ids": (
            [boundary_proof_id(request)] if boundary_proof_id(request) else []
        ),
        **guidance_context["packet"],
    }
    if governing is not None and governing.readiness and not governing.readiness.get("ready", True):
        packet["governing"]["readiness"] = governing.readiness
    if ref_slices:
        packet["governing"]["reference_texts"] = [
            {"ref": s.ref, "text": s.text} for s in ref_slices
        ]
    # Phase 8 candidate closure: source functions, revision ids, mapping
    # metadata, sibling closure, and the declared corpus boundary ride in the
    # packet so a copied traceability row can never present itself to the
    # reader as operative implementation. Without a repository the packet is
    # served unenriched and says so — never silently.
    if repository is not None:
        from portal.modules.compliance.core.candidate_closure import enrich_reading_packet

        enrich_reading_packet(
            repository,
            packet,
            requirement_id=request.requirement_id,
            corpus_dir=str(request.metadata.get("corpus_dir", "") or ""),
        )
    else:
        packet["candidate_closure"] = "not enriched — no canonical repository on the context"
    _add_obligation_packet_context(packet, request)
    return packet


def boundary_proof_id(request: AssessmentRequest) -> str:
    """The completed-boundary receipt id, or "" when absence cannot be proven."""
    from portal.modules.compliance.core.assessment_report import _boundary_proof_id

    return str(_boundary_proof_id(request))


def _slice_index(request: AssessmentRequest) -> dict[str, SourceSlice]:
    index: dict[str, SourceSlice] = {}
    if request.governing:
        for s in request.governing.source_slices:
            index[s.slice_id] = s
    if request.candidate_set:
        for c in request.candidate_set.records:
            if c.source_slice is not None:
                index[c.source_slice.slice_id] = c.source_slice
    return index


# ── verification (never veto) ───────────────────────────────────────────────

_NUMBER = re.compile(r"(?<![\d.])(\d+)(?![\d.])")


def _operand_is_in_source(operand: str, texts: list[str]) -> bool:
    """Every number claimed in the operand must appear in some pinned source.

    Deliberately narrow. The claim under test is "the source really says this
    quantity", so only the digits are checked; paraphrase around them is the
    model's job and is not evidence of fabrication.
    """
    numbers = _NUMBER.findall(operand or "")
    if not numbers:
        return True
    blob = " ".join(texts)
    return all(re.search(rf"(?<![\d.]){n}(?![\d.])", blob) for n in numbers)


def _unverified_operands(duty: DutyFinding, index: dict[str, SourceSlice]) -> list[str]:
    """Quantity claims, checked against the text of the ids the duty itself cites."""
    sides = (
        ("governing", duty.governing_operand, duty.governing_slice_ids),
        ("candidate", duty.candidate_operand, duty.candidate_slice_ids),
    )
    notes = []
    for label, operand, ids in sides:
        if not operand:
            continue
        texts = [index[x].text for x in ids if x in index]
        if not _operand_is_in_source(operand, texts):
            notes.append(f"{label} operand not in source: {operand!r}")
    return notes


def _quantity_from_operand(operand: str) -> tuple[int, str, str | None] | None:
    """(value, unit, qualifier) from an operand phrase, or None. Deliberately
    narrow: the full phrase must carry the literal 'N <unit>' — a spliced or
    unitless operand never yields a quantity (lesson L16)."""
    m = re.search(
        r"(?<![\d.])(\d+)(?![\d.])\)?\s+(?:(calendar|business)\s+)?(hour|day|week|month|year)s?\b",
        operand or "",
        re.I,
    )
    if not m:
        return None
    qualifier = m.group(2).lower() if m.group(2) else None
    return int(m.group(1)), m.group(3).lower().rstrip("s"), qualifier


#: DELETED in BILATERAL_CORPUS_V1 P6.4, with its cause rather than repaired.
#:
#: ``_quantity_direction`` chose its comparator with
#: ``"max_interval" if "every" in duty.governing_operand.lower() else
#: "min_retention"``. A duty phrased "within 35 calendar days" contains no
#: "every", so it was compared as a RETENTION minimum: a 40-day operator
#: interval — a four-working-week shortfall against a 35-day obligation — came
#: out MORE_RESTRICTIVE, which the outcome map turned into STRICTER and then
#: into "unused flexibility". The system reported a shortfall as generosity.
#:
#: This is not a comparator bug to patch. Deciding, from the shape of a phrase,
#: which direction "more" points in, is the prescriptive move §0 names: the
#: standard declines to say whether its interval is a ceiling or a floor in
#: terms a regex can read, and inventing the answer is how the reading came to
#: contradict the text. The comparison is read now, by a model that has the
#: requirement, its Technical Basis and the operator's own words in front of it,
#: and that says in prose which way the difference runs and why.
#:
#: ``DutyFinding.quantity_direction`` stays on the dataclass, permanently empty,
#: because the deprecated outcome map still reads it. Empty means ALIGNED there
#: — the honest default when nothing computed a direction.
_QUANTITY_DIRECTION_DELETED = (
    "BILATERAL_CORPUS_V1 P6.4: the quantity comparator was deleted with its cause. "
    "Direction between a regulatory interval and an operator interval is read, not computed."
)


def _verify_duties(
    obj: dict[str, Any],
    index: dict[str, SourceSlice],
    *,
    candidate_functions: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[DutyFinding], list[ExplanationUncertainty]]:
    """Resolve each duty's citations and quantity claims against the pinned sources."""
    duties: list[DutyFinding] = []
    uncertainties: list[ExplanationUncertainty] = []
    candidate_functions = candidate_functions or {}

    for i, raw_duty in enumerate(obj.get("duties") or [], start=1):
        finding = str(raw_duty.get("finding") or "").upper()
        if finding not in _FINDINGS:
            uncertainties.append(
                ExplanationUncertainty(
                    reason=f"duty {i} returned an unknown finding {finding!r}; duty dropped",
                    code="READING_DUTY_INVALID",
                )
            )
            continue
        gov_ids = [str(x) for x in (raw_duty.get("governing_slice_ids") or [])]
        cand_ids = [str(x) for x in (raw_duty.get("candidate_slice_ids") or [])]
        unresolved = [x for x in gov_ids + cand_ids if x not in index]
        # Measures / Technical Basis / references ride in the packet as
        # context, never as duty evidence (foundation §3.2 source roles). A
        # citation that resolves to a context slice is recorded and demoted.
        context_cited = [
            x
            for x in gov_ids
            if x in index and index[x].role not in ("governing", "candidate", "proposed")
        ]

        duty = DutyFinding(
            duty_id=str(raw_duty.get("duty_id") or f"d{i}"),
            statement=str(raw_duty.get("statement") or ""),
            finding=finding,
            governing_slice_ids=gov_ids,
            candidate_slice_ids=cand_ids,
            governing_operand=str(raw_duty.get("governing_operand") or ""),
            candidate_operand=str(raw_duty.get("candidate_operand") or ""),
            rationale=str(raw_duty.get("rationale") or ""),
            unverified_citations=unresolved + context_cited,
        )

        # Phase 9: a candidate slice whose packet source function is
        # non-operative (copied traceability row, ToC, control page,
        # commentary, evidence artifact) is demoted — citing it cannot make
        # a duty covered.
        for cid in cand_ids:
            fn = candidate_functions.get(cid)
            if fn and not fn.get("operative", True):
                duty.non_operative_citations.append(cid)
                uncertainties.append(
                    ExplanationUncertainty(
                        reason=(
                            f"duty {duty.duty_id} cites {cid!r}, whose source function is "
                            f"{fn.get('source_function') or 'unclassified'} — not operative "
                            "implementation"
                        ),
                        source_slice_ids=[cid],
                        code="READING_NON_OPERATIVE_CITED_AS_IMPLEMENTATION",
                    )
                )
            elif fn and fn.get("revision_current") is False:
                duty.stale_citations.append(cid)
                uncertainties.append(
                    ExplanationUncertainty(
                        reason=(
                            f"duty {duty.duty_id} cites {cid!r} from a superseded internal "
                            "revision — it cannot answer the current question"
                        ),
                        source_slice_ids=[cid],
                        code="READING_STALE_REVISION_CITED",
                    )
                )

        duty.unverified_operands.extend(_unverified_operands(duty, index))

        for ref in unresolved:
            uncertainties.append(
                ExplanationUncertainty(
                    reason=f"duty {duty.duty_id} cites {ref!r}, which is not in the packet",
                    code="READING_CITATION_UNVERIFIED",
                )
            )
        for ref in context_cited:
            uncertainties.append(
                ExplanationUncertainty(
                    reason=(
                        f"duty {duty.duty_id} cites {ref!r}, which is a context slice "
                        f"({index[ref].role}), not duty evidence"
                    ),
                    source_slice_ids=[ref],
                    code="READING_CONTEXT_CITED_AS_DUTY",
                )
            )
        for note in duty.unverified_operands:
            uncertainties.append(
                ExplanationUncertainty(
                    reason=f"duty {duty.duty_id}: {note}",
                    source_slice_ids=[x for x in gov_ids + cand_ids if x in index],
                    code="READING_OPERAND_UNVERIFIED",
                )
            )
        duties.append(duty)
    return duties, uncertainties


def verify_judgment(
    obj: dict[str, Any],
    request: AssessmentRequest,
    *,
    packet: dict[str, Any] | None = None,
) -> ReadingJudgment:
    """Check the reading against the pinned sources. Name failures; do not veto.

    An unresolvable citation marks *that citation* unverified. A fabricated
    quantity drops *that operand*. Neither voids a duty finding, and neither
    voids the verdict — unless the verdict rests on nothing that verified, which
    is the one case where UNRESOLVED is the honest answer.
    """
    index = _slice_index(request)
    coverage = str(obj.get("documentary_coverage") or "UNRESOLVED").upper()
    if coverage not in _COVERAGE:
        return ReadingJudgment(
            documentary_coverage="UNRESOLVED",
            valid=False,
            failure=f"reading returned an unknown documentary_coverage {coverage!r}",
            raw={"response": obj},
        )

    candidate_functions = {
        str(c.get("candidate_id")): c
        for c in ((packet or {}).get("candidates") or [])
        if isinstance(c, dict)
    }
    duties, uncertainties = _verify_duties(obj, index, candidate_functions=candidate_functions)
    # No computed quantity direction — see _QUANTITY_DIRECTION_DELETED.

    if not duties:
        return ReadingJudgment(
            documentary_coverage="UNRESOLVED",
            valid=False,
            failure="the reading enumerated no duty for this Part",
            uncertainties=uncertainties,
            raw={"response": obj},
        )

    covered = [
        CoveredCommitment(
            commitment=d.statement,
            governing_slice_ids=[
                x for x in d.governing_slice_ids if x in index and index[x].role == "governing"
            ],
            internal_slice_ids=[x for x in d.candidate_slice_ids if x in index],
        )
        for d in duties
        if d.finding in ("COVERED", "PARTIAL") and d.verified_support
    ]

    gaps, gap_notes = _verify_gaps(obj, index, duties)
    uncertainties.extend(gap_notes)
    uncertainties.extend(_carried_uncertainties(obj, index))

    unprovable = _unprovable_absences(gaps, boundary_proof_id(request))
    for note in unprovable:
        uncertainties.append(ExplanationUncertainty(reason=note, code="READING_BOUNDARY_UNPROVEN"))
    if unprovable:
        # The reading may be right that nothing addresses the duty, but it cannot
        # be *shown* from an incomplete search. U04, not a NONE verdict.
        return ReadingJudgment(
            documentary_coverage="UNRESOLVED",
            rationale=str(obj.get("rationale") or ""),
            duties=duties,
            covered=covered,
            gaps=[],
            uncertainties=uncertainties,
            valid=False,
            failure=unprovable[0],
            downgraded_from=coverage,
            raw={"response": obj},
        )

    final, downgraded = _derive_coverage(coverage, duties)
    judgment = ReadingJudgment(
        documentary_coverage=final,
        rationale=str(obj.get("rationale") or ""),
        duties=duties,
        covered=covered,
        gaps=gaps,
        uncertainties=uncertainties,
        valid=final != "UNRESOLVED",
        downgraded_from=downgraded,
        raw={"response": obj},
    )
    judgment.outcomes = _duty_outcomes(judgment)
    return judgment


def _verify_gaps(
    obj: dict[str, Any], index: dict[str, SourceSlice], duties: list[DutyFinding]
) -> tuple[list[GroundedGap], list[ExplanationUncertainty]]:
    """Resolve each gap's citations. An unverified id is dropped, never the gap."""
    gaps: list[GroundedGap] = []
    notes: list[ExplanationUncertainty] = []
    by_duty = {d.duty_id: d for d in duties}

    for i, raw_gap in enumerate(obj.get("gaps") or [], start=1):
        kind = str(raw_gap.get("kind") or "").upper()
        if kind not in _GAP_KINDS:
            notes.append(
                ExplanationUncertainty(
                    reason=f"gap {i} has an unknown kind {kind!r}; gap dropped",
                    code="READING_GAP_INVALID",
                )
            )
            continue
        counter = [str(x) for x in (raw_gap.get("internal_counterevidence_slice_ids") or [])]
        gov = [str(x) for x in (raw_gap.get("governing_slice_ids") or [])]
        for ref in [x for x in counter + gov if x not in index]:
            notes.append(
                ExplanationUncertainty(
                    reason=f"gap {i} cites {ref!r}, which is not in the packet",
                    code="READING_CITATION_UNVERIFIED",
                )
            )
        gaps.append(
            GroundedGap(
                gap_id=str(raw_gap.get("gap_id") or f"g{i}"),
                kind=kind,
                missing_commitment=str(raw_gap.get("missing_commitment") or ""),
                # unverified ids are dropped from the citation, not the gap
                governing_slice_ids=[x for x in gov if x in index],
                internal_counterevidence_slice_ids=[x for x in counter if x in index],
                boundary_proof_id=str(raw_gap.get("boundary_proof_id") or ""),
            )
        )
        duty = by_duty.get(str(raw_gap.get("duty_id") or ""))
        if duty is not None and duty.finding == "COVERED":
            notes.append(
                ExplanationUncertainty(
                    reason=(
                        f"gap {i} is raised against duty {duty.duty_id}, which the reading "
                        "marked COVERED"
                    ),
                    code="READING_GAP_INCONSISTENT",
                )
            )
    return gaps, notes


def _carried_uncertainties(
    obj: dict[str, Any], index: dict[str, SourceSlice]
) -> list[ExplanationUncertainty]:
    """The reading's own uncertainties, with unresolvable source ids dropped."""
    return [
        ExplanationUncertainty(
            reason=str(raw.get("reason") or ""),
            source_slice_ids=[
                str(x) for x in (raw.get("source_slice_ids") or []) if str(x) in index
            ],
            code=str(raw.get("code") or "READING_UNCERTAINTY"),
        )
        for raw in obj.get("uncertainties") or []
    ]


def _unprovable_absences(gaps: list[GroundedGap], allowed: str) -> list[str]:
    """An OMISSION without the completed boundary receipt proves nothing.

    Absence of evidence is a claim about the *search*, not about the documents,
    and a reader cannot see the search boundary. A partial top-k cannot ground
    it (acceptance case 13), so the honest answer is U04_RETRIEVAL_INCOMPLETE
    rather than a NONE verdict that reads as "the operator has no such control".
    """
    problems = []
    for gap in gaps:
        if gap.kind != "OMISSION":
            continue
        if not allowed or gap.boundary_proof_id != allowed:
            problems.append(
                f"gap {gap.gap_id} claims an OMISSION without the completed "
                "boundary receipt; absence is not provable from this search"
            )
        elif gap.internal_counterevidence_slice_ids:
            problems.append(
                f"gap {gap.gap_id} is an OMISSION citing internal counterevidence; "
                "a source that does not mention a duty is not a quote proving absence"
            )
    return problems


def _derive_coverage(claimed: str, duties: list[DutyFinding]) -> tuple[str, str]:
    """Enforce §5's FULL definition, finally checkable because duties are enumerated.

    `assessment_report._consistency_error` had exactly one FULL check —
    ``decision == "SUPPORTED"`` — and nothing verified the brief's actual rule,
    that *all applicable mandatory duties in the whole Part are satisfied*. With
    the duties enumerated the rule is mechanical, and this is what settles the
    false-FULL family (cases 08, 16).
    """
    if all(not d.verified_support and d.finding != "MISSING" for d in duties):
        # nothing the reading relied on survived verification
        return "UNRESOLVED", claimed

    every_duty_covered = all(d.finding == "COVERED" and d.verified_support for d in duties)
    if claimed == "FULL" and not every_duty_covered:
        uncovered = [d.duty_id for d in duties if d.finding != "COVERED"]
        unsupported = [
            d.duty_id for d in duties if d.finding == "COVERED" and not d.verified_support
        ]
        if uncovered or unsupported:
            return ("PARTIAL" if any(d.finding != "MISSING" for d in duties) else "NONE"), "FULL"
    if claimed != "FULL" and every_duty_covered:
        # the reading undersold itself; keep its own answer rather than promote
        return claimed, ""
    return claimed, ""


def _expression_node(payload: dict[str, Any]) -> ExpressionNode:
    """Convert the stored obligation expression to the reviewed evaluator shape."""
    kind = str(payload.get("kind") or "").upper()
    children_raw = payload.get("children") or []
    children = [_expression_node(child) for child in children_raw if isinstance(child, dict)]
    if kind == "SINGLE":
        if len(children) != 1:
            raise ValueError("SINGLE expression must contain one child")
        return children[0]
    if kind == "EMPTY":
        raise ValueError("EMPTY expression has no obligations to judge")
    return ExpressionNode(
        kind=kind,
        atom_id=str(payload.get("atom_id") or ""),
        children=children,
        n=int(payload.get("n") or 0),
    )


def _expression_atom_ids(node: ExpressionNode) -> list[str]:
    if node.kind == "ATOM":
        return [node.atom_id]
    return [atom_id for child in node.children for atom_id in _expression_atom_ids(child)]


def _source_functions_by_slice(packet: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(slice_id): candidate
        for candidate in packet.get("candidates", [])
        if isinstance(candidate, dict)
        for slice_id in candidate.get("selectable_slice_ids", [])
        if slice_id
    }


def _obligation_contract(
    request: AssessmentRequest,
) -> tuple[dict[str, dict[str, Any]], ExpressionNode | None, str]:
    atoms = request.metadata.get("obligation_atoms") or []
    atom_by_id = {
        str(atom.get("atom_id") or ""): atom
        for atom in atoms
        if isinstance(atom, dict) and atom.get("atom_id")
    }
    if not atom_by_id or len(atom_by_id) != len(atoms):
        return {}, None, "the stored obligation atoms are missing or duplicated"
    part_text = request.governing.part_text if request.governing else ""
    if not part_text or any(
        not str(atom.get("text") or "") or str(atom.get("text") or "") not in part_text
        for atom in atom_by_id.values()
    ):
        return {}, None, "an obligation atom could not be verified against the delivered Part text"
    try:
        expression = _expression_node(request.metadata.get("obligation_expression") or {})
    except (TypeError, ValueError) as exc:
        return {}, None, f"the stored obligation expression is unusable: {exc}"
    if sorted(_expression_atom_ids(expression)) != sorted(atom_by_id):
        return {}, None, "the stored obligation expression does not match the delivered atom set"
    return atom_by_id, expression, ""


def _obligation_outputs(obj: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], set[str]]:
    outputs: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    for item in obj.get("atoms") or []:
        if not isinstance(item, dict):
            continue
        atom_id = str(item.get("atom_id") or "")
        if atom_id in outputs:
            duplicates.add(atom_id)
        outputs[atom_id] = item
    return outputs, duplicates


def _verified_obligation_quote(
    quote_raw: Any,
    *,
    index: dict[str, SourceSlice],
    selectable: dict[str, dict[str, Any]],
    scenario_id: str,
    scenario_text: str,
) -> dict[str, str] | None:
    if not isinstance(quote_raw, dict):
        return None
    slice_id = str(quote_raw.get("slice_id") or "")
    quote = str(quote_raw.get("quote") or "")
    if not quote:
        return None
    if slice_id == scenario_id and scenario_text and quote in scenario_text:
        return {
            "slice_id": slice_id,
            "quote": quote,
            "locator": "operator description (unverified)",
        }
    source = index.get(slice_id)
    candidate = selectable.get(slice_id)
    if source is None or candidate is None or quote not in source.text:
        return None
    source_function = str(candidate.get("source_function") or "")
    if not (candidate.get("operative") or source_function == "EVIDENCE_ARTIFACT"):
        return None
    if candidate.get("revision_current") is not True:
        return None
    return {
        "slice_id": slice_id,
        "quote": quote,
        "locator": str(
            candidate.get("locator") or candidate.get("document_id") or "operator source"
        ),
    }


def _atom_status(
    raw: dict[str, Any],
    *,
    duplicate: bool,
    quotes: list[dict[str, str]],
    scenario_id: str,
    selectable: dict[str, dict[str, Any]],
) -> tuple[Status, str]:
    status_text = str(raw.get("status") or "UNRESOLVED").upper()
    status = (
        cast("Status", status_text)
        if status_text in {"SUPPORTED", "CONTRADICTED", "UNRESOLVED"}
        else "UNRESOLVED"
    )
    basis = str(raw.get("basis") or "no_support").lower()
    if duplicate or basis in {"restatement_only", "no_support"}:
        return "UNRESOLVED", basis
    if basis == "described_practice" and not any(
        quote["slice_id"] == scenario_id for quote in quotes
    ):
        return "UNRESOLVED", basis
    if basis == "recorded_performance" and not any(
        quote["slice_id"] in selectable
        and selectable[quote["slice_id"]].get("source_function") == "EVIDENCE_ARTIFACT"
        for quote in quotes
    ):
        return "UNRESOLVED", basis
    if basis not in {"described_practice", "recorded_performance"}:
        return "UNRESOLVED", basis
    if status in {"SUPPORTED", "CONTRADICTED"} and not quotes:
        return "UNRESOLVED", basis
    return status, basis


def _verify_atom_outputs(
    atom_by_id: dict[str, dict[str, Any]],
    raw_by_id: dict[str, dict[str, Any]],
    duplicate_ids: set[str],
    request: AssessmentRequest,
    packet: dict[str, Any],
) -> tuple[dict[str, Status], dict[str, str], dict[str, list[dict[str, str]]], list[DutyFinding]]:
    index = _slice_index(request)
    selectable = _source_functions_by_slice(packet)
    scenario_id = str(request.metadata.get("operator_description_id") or "")
    scenario_text = str(request.metadata.get("operator_description") or "")
    statuses: dict[str, Status] = {}
    bases: dict[str, str] = {}
    verified_quotes: dict[str, list[dict[str, str]]] = {}
    findings: list[DutyFinding] = []
    for atom_id, atom in atom_by_id.items():
        raw = raw_by_id.get(atom_id, {})
        quotes = [
            quote
            for quote_raw in raw.get("evidence_quotes") or []
            if (
                quote := _verified_obligation_quote(
                    quote_raw,
                    index=index,
                    selectable=selectable,
                    scenario_id=scenario_id,
                    scenario_text=scenario_text,
                )
            )
        ]
        status, basis = _atom_status(
            raw,
            duplicate=atom_id in duplicate_ids,
            quotes=quotes,
            scenario_id=scenario_id,
            selectable=selectable,
        )
        statuses[atom_id] = status
        bases[atom_id] = basis
        verified_quotes[atom_id] = quotes
        findings.append(
            DutyFinding(
                duty_id=atom_id,
                statement=str(atom.get("text") or ""),
                finding={
                    "SUPPORTED": "COVERED",
                    "CONTRADICTED": "PARTIAL",
                    "UNRESOLVED": "MISSING",
                }[status],
                candidate_slice_ids=[quote["slice_id"] for quote in quotes],
            )
        )
    return statuses, bases, verified_quotes, findings


def _fallback_guidance_ids(packet: dict[str, Any]) -> list[str]:
    selected = []
    seen_components: set[str] = set()
    for section in packet.get("guidance_sections", []):
        component = str(section.get("component") or "")
        section_id = str(section.get("section_id") or "")
        if section_id and component not in seen_components:
            selected.append(section_id)
            seen_components.add(component)
    return selected


def _verify_obligation_judgment(
    obj: dict[str, Any], request: AssessmentRequest, packet: dict[str, Any]
) -> ReadingJudgment:
    """Verify atom identities and source quotations, then combine by stored logic."""
    atom_by_id, expression, failure = _obligation_contract(request)
    if failure or expression is None:
        return ReadingJudgment(
            failure=failure or "the stored obligation expression is missing",
            raw={"request": packet, "response": obj},
        )
    raw_by_id, duplicate_ids = _obligation_outputs(obj)
    statuses, bases, verified_quotes, findings = _verify_atom_outputs(
        atom_by_id, raw_by_id, duplicate_ids, request, packet
    )
    guidance_by_id = {
        str(section.get("section_id")): section
        for section in packet.get("guidance_sections", [])
        if section.get("section_id")
    }
    atom_guidance: dict[str, list[str]] = {}
    for atom_id in atom_by_id:
        raw_ids = raw_by_id.get(atom_id, {}).get("guidance_section_ids") or []
        selected = list(dict.fromkeys(str(section_id) for section_id in raw_ids))
        selected = [section_id for section_id in selected if section_id in guidance_by_id]
        if statuses.get(atom_id) != "SUPPORTED":
            selected_components = {
                str(guidance_by_id[section_id].get("component") or "") for section_id in selected
            }
            for section_id in _fallback_guidance_ids(packet):
                component = str(guidance_by_id[section_id].get("component") or "")
                if component not in selected_components:
                    selected.append(section_id)
                    selected_components.add(component)
        atom_guidance[atom_id] = selected
    expression_status, expression_rationale = evaluate_expression(expression, statuses)
    coverage = {
        "SUPPORTED": "FULL",
        "CONTRADICTED": "PARTIAL",
        "UNRESOLVED": "UNRESOLVED",
    }[expression_status]
    return ReadingJudgment(
        documentary_coverage=coverage,
        rationale=expression_rationale,
        duties=findings,
        valid=expression_status != "UNRESOLVED",
        outcomes={
            "expression_status": expression_status,
            "expression_rationale": expression_rationale,
            "atom_statuses": statuses,
            "atom_bases": bases,
            "atom_quotes": verified_quotes,
            "atom_guidance": atom_guidance,
        },
        raw={"request": packet, "response": obj},
    )


_GUIDANCE_LABELS = {
    "measures": "Measures example evidence",
    "technical_basis": "Guidelines and Technical Basis",
    "rationale": "Standard rationale",
    "technical_rationale_document": "Technical Rationale",
    "rsaw": "RSAW auditor check",
}


def _append_atom_guidance(
    lines: list[str],
    atom_status: str,
    atom_id: str,
    atom_guidance: dict[str, list[str]],
    sections: dict[str, dict[str, Any]],
) -> None:
    if atom_status == "SUPPORTED":
        return
    selected = atom_guidance.get(atom_id) or []
    if not selected:
        lines.append("No standard guidance section was delivered for this element.")
        return
    lines.append("Guidance for this element (not obligation or proof of performance):")
    for section_id in selected:
        section = sections.get(str(section_id))
        if section is None:
            continue
        component = str(section.get("component") or "guidance")
        label = _GUIDANCE_LABELS.get(component, component.replace("_", " ").title())
        cite = f"{label} — {section_id}"
        if section.get("page"):
            cite += f", p. {section['page']}"
        text = str(section.get("text") or "").strip()
        lines.append(f"{cite}: “{text}”")


def _append_window_fit(
    lines: list[str], window_fit: dict[str, Any], guidance_trace: dict[str, Any]
) -> None:
    omitted = window_fit.get("omitted_candidate_ids") or []
    omitted_guidance = window_fit.get("omitted_guidance_section_ids") or []
    omitted_context = window_fit.get("omitted_context_candidate_ids") or []
    assembly_omitted = guidance_trace.get("omitted") or []
    if not (
        omitted
        or omitted_guidance
        or omitted_context
        or assembly_omitted
        or window_fit.get("fits") is False
    ):
        return
    if window_fit.get("fits") is False:
        lines.append(
            "Window fit: the mandatory packet exceeds the seat's effective input window; "
            "no judgment call was made."
        )
    else:
        lines.append(
            "Window fit: material was omitted to fit the seat. Omitted material was not evaluated."
        )
    if omitted:
        lines.append("Operator candidates omitted: " + ", ".join(str(x) for x in omitted))
    if omitted_guidance:
        lines.append("Guidance sections omitted: " + ", ".join(str(x) for x in omitted_guidance))
    if omitted_context:
        lines.append("Context candidates omitted: " + ", ".join(str(x) for x in omitted_context))
    for entry in assembly_omitted:
        if not isinstance(entry, dict):
            continue
        lines.append(
            "Guidance component omitted during assembly: "
            f"{entry.get('component')} ({entry.get('sections')} section(s), "
            f"{entry.get('tokens')} estimated tokens); {entry.get('reason')}."
        )


def _missing_evidence_lines(judgment: ReadingJudgment, basis: str) -> list[str]:
    if basis == "restatement_only":
        return [
            "Missing: a record that the action was carried out; the delivered material only "
            "restates the duty.",
            "What would settle it: a current operator record of the action or an explicit "
            "description of what was done, with the exact words quoted.",
        ]
    if basis == "described_practice":
        return [
            "Missing: the operator's exact words describing what was done; the claim was not "
            "quoted from the delivered description.",
            "What would settle it: an exact quotation of that description, or a current operator "
            "record (a dated evidence artifact) showing the action was done.",
        ]
    if basis == "recorded_performance":
        return [
            "Missing: a verified quotation from a current operator evidence record.",
            "What would settle it: a current operator evidence record (a dated artifact) whose "
            "exact words show the action was done, or an explicit description with the exact "
            "words quoted.",
        ]
    packet = judgment.raw.get("request") or {}
    candidates = [c for c in packet.get("candidates", []) if isinstance(c, dict)]
    delivered_artifact = any(
        str(c.get("source_function") or "") == "EVIDENCE_ARTIFACT" for c in candidates
    )
    missing = (
        "a verified operator record among the delivered material showing this element was carried out"
        if delivered_artifact
        else "a current operator record (an evidence artifact) showing this element was carried out"
    )
    return [
        f"Missing: {missing}.",
        "What would settle it: a dated operator record of the action or an explicit description "
        "of what was done, with the exact words quoted.",
    ]


def render_obligation_answer(
    judgment: ReadingJudgment, request: AssessmentRequest, atoms: list[dict[str, Any]]
) -> str:
    """Render a concise verdict from verified atom text, quotes and code logic."""
    status = str(judgment.outcomes.get("expression_status") or "UNRESOLVED")
    failed = bool(judgment.failure)
    heading = (
        "JUDGMENT FAILED"
        if failed
        else {
            "SUPPORTED": "YES",
            "CONTRADICTED": "NO",
            "UNRESOLVED": "NOT ENOUGH EVIDENCE",
        }.get(status, "NOT ENOUGH EVIDENCE")
    )
    ref = request.requirement_id
    lines = [f"{heading} — {ref}."]
    source_packet = judgment.raw.get("request") or {}
    if failed:
        lines.append(f"The structured judgment could not be completed: {judgment.failure}")
        _append_window_fit(
            lines,
            source_packet.get("window_fit") or {},
            source_packet.get("guidance_trace") or {},
        )
        return "\n".join(lines)
    insufficient = status == "UNRESOLVED"
    statuses = judgment.outcomes.get("atom_statuses") or {}
    bases = judgment.outcomes.get("atom_bases") or {}
    quotes = judgment.outcomes.get("atom_quotes") or {}
    atom_guidance = judgment.outcomes.get("atom_guidance") or {}
    guidance_sections = {
        str(section.get("section_id")): section
        for section in source_packet.get("guidance_sections", [])
        if section.get("section_id")
    }
    for atom in atoms:
        atom_id = str(atom.get("atom_id") or "")
        atom_status = str(statuses.get(atom_id) or "UNRESOLVED")
        atom_text = str(atom.get("text") or "").strip()
        lines.append(f"\n{atom_status.replace('_', ' ').title()}: “{atom_text}”")
        for item in quotes.get(atom_id) or []:
            label = str(item.get("locator") or "source")
            lines.append(f"Source — {label}: “{item['quote']}”")
        if bases.get(atom_id) == "restatement_only":
            lines.append(
                "This passage restates the duty; it does not show the action was carried out."
            )
            if insufficient:
                lines.extend(_missing_evidence_lines(judgment, "restatement_only"))
        elif atom_status == "UNRESOLVED":
            if insufficient:
                lines.extend(
                    _missing_evidence_lines(judgment, str(bases.get(atom_id) or "no_support"))
                )
            else:
                lines.append(
                    "The delivered material does not establish whether this element was carried out."
                )
        _append_atom_guidance(lines, atom_status, atom_id, atom_guidance, guidance_sections)
    if status == "UNRESOLVED" and not request.governing:
        return (
            f"UNKNOWN — {ref}: governing Part text was not delivered, so I cannot state its "
            "requirements from memory."
        )
    _append_window_fit(
        lines,
        source_packet.get("window_fit") or {},
        source_packet.get("guidance_trace") or {},
    )
    return "\n".join(lines)


def _estimated_prompt_tokens(packet: dict[str, Any], system: str) -> int:
    from portal.modules.compliance.core.reading_assembly import CHARS_PER_TOKEN

    serialized = json.dumps(packet, indent=2, ensure_ascii=False, default=str)
    return ceil((len(system) + len(serialized)) / CHARS_PER_TOKEN)


def _trim_candidate_packet(
    packet: dict[str, Any], available: int, system: str
) -> tuple[list[str], list[str]]:
    omitted: list[str] = []
    omitted_slices: list[str] = []
    candidates = packet.get("candidates")
    if not isinstance(candidates, list):
        return omitted, omitted_slices
    while _estimated_prompt_tokens(packet, system) > available and candidates:
        removed = candidates.pop()
        if isinstance(removed, dict):
            if removed.get("candidate_id"):
                omitted.append(str(removed["candidate_id"]))
            omitted_slices.extend(
                str(section_id)
                for section_id in removed.get("selectable_slice_ids", [])
                if section_id
            )
    return omitted, omitted_slices


def _trim_guidance_packet(packet: dict[str, Any], available: int, system: str) -> list[str]:
    omitted: list[str] = []
    guidance = packet.get("guidance_sections")
    if not isinstance(guidance, list):
        return omitted
    removal_priority = {
        "rationale": 0,
        "technical_rationale_document": 1,
        "rsaw": 2,
        "technical_basis": 3,
        "measures": 4,
    }
    while _estimated_prompt_tokens(packet, system) > available and guidance:
        removable = min(
            range(len(guidance)),
            key=lambda index: (
                removal_priority.get(str(guidance[index].get("component") or ""), -1),
                -index,
            ),
        )
        removed = guidance.pop(removable)
        if isinstance(removed, dict) and removed.get("section_id"):
            omitted.append(str(removed["section_id"]))
    return omitted


def _trim_context_packet(packet: dict[str, Any], available: int, system: str) -> list[str]:
    omitted: list[str] = []
    context_only = packet.get("context_only")
    if not isinstance(context_only, list):
        return omitted
    while _estimated_prompt_tokens(packet, system) > available and context_only:
        removed = context_only.pop()
        if isinstance(removed, dict) and removed.get("candidate_id"):
            omitted.append(str(removed["candidate_id"]))
    return omitted


def _record_guidance_delivery(packet: dict[str, Any], omitted: list[str]) -> None:
    guidance_trace = packet.get("guidance_trace")
    if not isinstance(guidance_trace, dict):
        guidance_trace = {}
    delivered_counts: dict[str, int] = {}
    delivered_ids: dict[str, list[str]] = {}
    for section in packet.get("guidance_sections", []):
        if not isinstance(section, dict):
            continue
        component = str(section.get("component") or "unknown")
        section_id = str(section.get("section_id") or "")
        delivered_counts[component] = delivered_counts.get(component, 0) + 1
        if section_id:
            delivered_ids.setdefault(component, []).append(section_id)
    guidance_trace["delivered_component_counts"] = delivered_counts
    guidance_trace["delivered_section_ids"] = delivered_ids
    guidance_trace["omitted_for_window"] = list(dict.fromkeys(omitted))
    packet["guidance_trace"] = guidance_trace


def _fit_obligation_packet(
    packet: dict[str, Any], *, system: str, effective_window_tokens: int
) -> dict[str, Any]:
    """Fit removable evidence and guidance to the seat while preserving receipts."""
    answer_budget = _READING_BUDGET
    reserve = 2048
    available = max(0, effective_window_tokens - answer_budget - reserve)
    omitted_candidates, omitted_candidate_slices = _trim_candidate_packet(packet, available, system)
    omitted_guidance = _trim_guidance_packet(packet, available, system)
    omitted_context = _trim_context_packet(packet, available, system)
    _record_guidance_delivery(packet, omitted_guidance)
    estimated = _estimated_prompt_tokens(packet, system)
    receipt = {
        "effective_window_tokens": effective_window_tokens,
        "answer_budget_tokens": answer_budget,
        "reserved_tokens": reserve,
        "available_prompt_tokens": available,
        "estimated_prompt_tokens": estimated,
        "fits": estimated <= available,
        "omitted_candidate_ids": list(dict.fromkeys(omitted_candidates)),
        "omitted_candidate_slice_ids": list(dict.fromkeys(omitted_candidate_slices)),
        "omitted_context_candidate_ids": list(dict.fromkeys(omitted_context)),
        "omitted_guidance_section_ids": list(dict.fromkeys(omitted_guidance)),
        "reason": (
            "removed lowest-priority operator candidates and guidance sections until the "
            "prompt fit; all omissions are listed"
            if omitted_candidates or omitted_guidance or omitted_context
            else "no packet material needed removal"
        ),
    }
    packet["window_fit"] = receipt
    return receipt


def _preflight_obligation_packet(
    request: AssessmentRequest, packet: dict[str, Any], system: str
) -> ReadingJudgment | None:
    atoms = request.metadata.get("obligation_atoms")
    if not atoms:
        return None
    from portal.modules.compliance.core.reading_transport import DEFAULT_NUM_CTX

    effective_window = int(request.metadata.get("effective_window_tokens") or DEFAULT_NUM_CTX)
    fit = _fit_obligation_packet(packet, system=system, effective_window_tokens=effective_window)
    if fit["fits"]:
        return None
    atom_ids = [str(atom.get("atom_id") or "") for atom in atoms if atom.get("atom_id")]
    return ReadingJudgment(
        documentary_coverage="UNRESOLVED",
        valid=False,
        failure=(
            "the mandatory governing and delivered guidance material exceeds the "
            "seat's effective input window; no material was clipped"
        ),
        outcomes={
            "expression_status": "UNRESOLVED",
            "atom_statuses": dict.fromkeys(atom_ids, "UNRESOLVED"),
            "atom_bases": dict.fromkeys(atom_ids, "no_support"),
            "atom_quotes": dict.fromkeys(atom_ids, []),
            "atom_guidance": dict.fromkeys(atom_ids, _fallback_guidance_ids(packet)),
        },
        raw={"request": packet},
    )


# ── entry point ─────────────────────────────────────────────────────────────


def read_and_judge(
    request: AssessmentRequest,
    context: AssessmentContext,
    *,
    transport: Any = None,
    model: str = "",
) -> ReadingJudgment:
    """One reasoning pass over both sides, then verification of what it cited."""
    packet = build_reading_packet(request, repository=getattr(context, "repository", None))
    system = (
        OBLIGATION_READING_SYSTEM if request.metadata.get("obligation_atoms") else READING_SYSTEM
    )
    if over_window := _preflight_obligation_packet(request, packet, system):
        return over_window
    user = json.dumps(packet, indent=2, ensure_ascii=False, default=str)

    fn = transport or context.report_fn or context.seat_fn
    chosen = (
        model
        or context.report_model
        or (
            str(context.seats[0].get("workspace") or context.seats[0].get("model", ""))
            if context.seats
            else ""
        )
    )
    if fn is None:
        from portal.modules.compliance.core.reading_transport import chat

        def fn(m: str, system: str, u: str) -> str:
            return chat(m, system, u, budget=_READING_BUDGET, fmt="json").content

    try:
        raw = fn(chosen, system, user)
    except Exception as exc:  # noqa: BLE001 - a failed read is unresolved, not a crash
        return ReadingJudgment(
            documentary_coverage="UNRESOLVED",
            valid=False,
            failure=f"reading transport failed: {exc}",
            raw={"request": packet},
        )

    obj = _json_object(raw)
    if obj is None:
        return ReadingJudgment(
            documentary_coverage="UNRESOLVED",
            valid=False,
            failure="the reading returned no JSON object",
            raw={"request": packet, "response": raw[:4000]},
        )

    if request.metadata.get("obligation_atoms"):
        return _verify_obligation_judgment(obj, request, packet)
    judgment = verify_judgment(obj, request, packet=packet)
    judgment.raw = {"request": packet, "response": obj}
    return judgment


def _duty_outcomes(judgment: ReadingJudgment) -> dict[str, Any]:
    """Separate aligned / partial / misaligned / stricter / conflict /
    evidence-only per duty (slice §6: outcomes are separated, not averaged).
    STRICTER is a distinct satisfied outcome — more restrictive than required,
    with the unused flexibility noted, never a gap."""
    conflict_gaps = {g.gap_id for g in judgment.gaps if g.kind == "CONTRADICTION"}
    per_duty: list[dict[str, Any]] = []
    for duty in judgment.duties:
        if duty.finding in ("COVERED", "PARTIAL") and not duty.verified_support:
            # the finding rests entirely on demoted citations (copied rows,
            # context slices, stale revisions) — it is not established
            outcome = "EVIDENCE_ONLY"
        elif duty.finding == "COVERED":
            if duty.quantity_direction == "MORE_RESTRICTIVE":
                outcome = "STRICTER"
            elif duty.quantity_direction == "LESS_RESTRICTIVE":
                outcome = "PARTIAL"
            else:
                outcome = "ALIGNED"
        elif duty.finding == "PARTIAL":
            outcome = "PARTIAL"
        elif not duty.verified_support and duty.non_operative_citations:
            # nothing operative supports it; only copied/context material was cited
            outcome = "EVIDENCE_ONLY"
        else:
            outcome = "MISALIGNED"
        per_duty.append(
            {
                "duty_id": duty.duty_id,
                "outcome": outcome,
                "quantity_direction": duty.quantity_direction,
            }
        )
    return {
        "duties": per_duty,
        "conflict": bool(conflict_gaps),
        "conflict_gap_ids": sorted(conflict_gaps),
        "unused_flexibility": [d["duty_id"] for d in per_duty if d["outcome"] == "STRICTER"],
    }


def _json_object(text: str) -> dict[str, Any] | None:
    stripped = (text or "").strip()
    if stripped.startswith("```"):
        stripped = "\n".join(stripped.splitlines()[1:])
        if stripped.rstrip().endswith("```"):
            stripped = stripped.rstrip()[:-3]
    try:
        value = json.loads(stripped)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            value = json.loads(stripped[start : end + 1])
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None
