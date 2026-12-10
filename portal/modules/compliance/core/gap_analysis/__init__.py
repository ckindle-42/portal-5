"""Policy-versus-requirement gap analysis: each Part's elements judged against the operator's documents."""

from __future__ import annotations

import hashlib
import time
import uuid
from collections import Counter
from collections.abc import Callable
from typing import Any

from portal.modules.compliance.core import reading_assembly, requirement_scope
from portal.modules.compliance.core.gap_analysis import store
from portal.modules.compliance.core.gap_analysis.candidates import candidates_for
from portal.modules.compliance.core.gap_analysis.elements import (
    GapAnalysisError,
    atoms_for,
    elements_for,
    requirement_actors,
    requirement_text,
    text_hash,
)
from portal.modules.compliance.core.gap_analysis.records import (
    ELEMENT_STATUSES,
    ELEMENTS,
    NON_COVERED,
    NOT_STATED,
    UNRESOLVED,
    CallReceipt,
    Candidate,
    ConflictClaim,
    DocumentConflict,
    ElementRecord,
    Evidence,
    GapReport,
    Judgement,
    ObligationRecord,
    Revalidation,
    VerifierResult,
)
from portal.modules.compliance.core.gap_analysis.seats import SeatError, Seats, locate
from portal.modules.compliance.core.gap_analysis.settings import Settings, load_settings
from portal.modules.compliance.core.runtime_config import reading_seat

__all__ = ["GapAnalysisError", "analyse", "load_report", "revalidate"]


def _stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _requirement_ref(repo: Any, value: str) -> reading_assembly.Ref:
    parsed = reading_assembly.parse_ref(value)
    if parsed is None or not parsed.requirement:
        raise GapAnalysisError(
            f"{value!r} is not a requirement address; name a requirement such as "
            "'CIP-007-6 R2' or one of its Parts"
        )
    return reading_assembly.canonical_ref(repo, parsed)


def _seats(settings: Settings) -> Seats:
    try:
        judge_model = reading_seat()
    except RuntimeError as exc:
        raise GapAnalysisError(str(exc)) from exc
    return Seats(
        judge_model=judge_model,
        verifier_model=settings.verifier_model,
        threshold=settings.verifier_threshold,
        max_context_tokens=settings.max_context_tokens,
    )


def _evidence(
    seats: Seats,
    element_text: str,
    candidate: Candidate,
    section_text: str,
    judgement: Judgement,
) -> Evidence:
    span = locate(section_text, judgement.policy_quote)
    obligation_span = locate(element_text, judgement.obligation_quote)
    base: dict[str, Any] = {
        "candidate_index": candidate.candidate_index,
        "section_id": candidate.section_id,
        "document_title": candidate.document_title,
        "document_revision_id": candidate.document_revision_id,
        "claimed_status": judgement.status,
        "obligation_quote": (
            element_text[obligation_span[0] : obligation_span[1]]
            if obligation_span
            else element_text
        ),
        "obligation_quote_located": bool(obligation_span),
        "rationale": judgement.rationale,
        "policy_text_sha256": hashlib.sha256(section_text.encode("utf-8")).hexdigest(),
    }
    if span is None:
        return Evidence(
            **base,
            status="PARTIAL",
            grounded=False,
            verifier=VerifierResult(mode="quote_not_located", detail=judgement.policy_quote[:300]),
        )
    quote = section_text[span[0] : span[1]]
    verifier = seats.verify(
        status=str(judgement.status),
        obligation_text=element_text,
        policy_quote=quote,
        rationale=judgement.rationale,
    )
    grounded = verifier.supported is True
    return Evidence(
        **base,
        status=str(judgement.status) if grounded else "PARTIAL",
        grounded=grounded,
        policy_quote=quote,
        policy_quote_start=span[0],
        policy_quote_end=span[1],
        verifier=verifier,
    )


def _conflicts(
    seats: Seats, record: ElementRecord, element_text: str, claims: list[ConflictClaim]
) -> list[DocumentConflict]:
    by_index = {item.candidate_index: item for item in record.evidence}
    out: list[DocumentConflict] = []
    for claim in claims:
        first, second = by_index.get(claim.a), by_index.get(claim.b)
        if not first or not second or not first.policy_quote or not second.policy_quote:
            continue
        verifier = seats.verify_conflict(
            element_text=element_text,
            quote_a=first.policy_quote,
            quote_b=second.policy_quote,
            detail=claim.detail,
        )
        out.append(
            DocumentConflict(
                a=claim.a,
                b=claim.b,
                section_ids=[first.section_id, second.section_id],
                document_titles=[first.document_title, second.document_title],
                cross_document=first.document_revision_id != second.document_revision_id,
                detail=claim.detail,
                status="CONFLICTING" if verifier.supported is True else "UNVERIFIED",
                verifier=verifier,
            )
        )
    return out


def _aggregate(record: ElementRecord) -> str:
    conflicting = any(item.status == "CONFLICTING" for item in record.conflicts) or any(
        item.status == "CONFLICTING" for item in record.evidence
    )
    if conflicting:
        return "CONFLICTING"
    if any(item.status == "COVERED" for item in record.evidence):
        return "COVERED"
    return "PARTIAL" if record.evidence else "MISSING"


def _judge(
    repo: Any,
    seats: Seats,
    settings: Settings,
    obligation: ObligationRecord,
    element: str,
    element_text: str,
    prior_calls: list[CallReceipt] | None = None,
) -> ElementRecord:
    candidates, texts = candidates_for(
        repo, obligation.text, element_text, top_k=settings.top_k, max_chars=settings.max_chars
    )
    record = ElementRecord(
        element=element,
        status=UNRESOLVED,
        obligation_text=element_text,
        standard_revision_id=obligation.standard_revision_id,
        candidates=candidates,
        calls=list(prior_calls or []),
    )
    if not candidates:
        record.error = "no operator candidate section was retrieved"
        return record
    try:
        response, receipt, used = seats.judge(
            requirement_id=obligation.requirement_id,
            obligation_text=obligation.text,
            element=element,
            element_text=element_text,
            candidates=candidates,
            texts=texts,
        )
    except SeatError as exc:
        record.error = str(exc)
        if exc.fatal:
            raise
        return record
    record.calls.append(receipt)
    if not response.judgements:
        record.error = "the judge returned no judgement"
        return record
    candidates, texts = candidates[:used], texts[:used]
    record.candidates = candidates
    by_index = {item.candidate_index: item for item in response.judgements}
    for candidate, section_text in zip(candidates, texts, strict=True):
        judgement = by_index.get(candidate.candidate_index)
        if judgement is None or judgement.status == "MISSING":
            record.not_addressed.append(candidate.candidate_index)
            continue
        record.evidence.append(_evidence(seats, element_text, candidate, section_text, judgement))
    record.conflicts = _conflicts(seats, record, element_text, response.conflicts)
    record.status = _aggregate(record)
    return record


def _recommend(seats: Seats, obligation: ObligationRecord, pending: list[ElementRecord]) -> None:
    payload = [
        {
            "element": item.element,
            "element_text": item.obligation_text,
            "status": item.status,
            "findings": [
                {"status": row.status, "document": row.document_title, "rationale": row.rationale}
                for row in item.evidence[:6]
            ],
            "conflicts": [
                conflict.detail for conflict in item.conflicts if conflict.status == "CONFLICTING"
            ],
        }
        for item in pending
    ]
    try:
        recommendations, receipt = seats.recommend(
            requirement_id=obligation.requirement_id,
            obligation_text=obligation.text,
            elements=payload,
        )
    except SeatError as exc:
        if exc.fatal:
            raise
        for item in pending:
            item.error = str(exc)
        return
    for item in pending:
        item.recommendation = recommendations.get(item.element, "")
        item.calls.append(receipt)


def _timeframe(seats: Seats, obligation_text: str) -> tuple[str, str, list[CallReceipt]]:
    """A Part's timeframe words as a quote verified against its text, plus why none was found."""
    try:
        quote, receipt = seats.quote_timeframe(obligation_text)
    except SeatError as exc:
        if exc.fatal:
            raise
        return "", str(exc), []
    if not quote:
        return "", "", [receipt]
    span = locate(obligation_text, quote)
    if span is None:
        return "", f"timeframe quote not located verbatim: {quote[:200]!r}", [receipt]
    return obligation_text[span[0] : span[1]], "", [receipt]


def _obligation(
    repo: Any,
    seats: Seats,
    settings: Settings,
    node_id: str,
    requirement_actors: list[str],
    progress: Callable[[str], None] | None,
) -> ObligationRecord:
    text = requirement_text(node_id)
    typed = elements_for(text, atoms_for(repo, node_id), requirement_actors)
    elements = dict(typed)
    prior_calls: list[CallReceipt] = []
    note = ""
    if not elements["timeframe"]:
        elements["timeframe"], note, prior_calls = _timeframe(seats, text.verbatim_text)
    record = ObligationRecord(
        requirement_id=node_id,
        standard_revision_id=text.standard_revision_id,
        text=text.verbatim_text,
        text_source=text.source,
        requirement_text_sha256=text_hash(text, typed),
        governing_revision_ids=store.governing_revisions(repo, node_id),
    )
    pending: list[ElementRecord] = []
    for element in ELEMENTS:
        if not elements[element]:
            record.elements.append(
                ElementRecord(
                    element=element,
                    status=NOT_STATED,
                    standard_revision_id=text.standard_revision_id,
                    error=note if element == "timeframe" else "",
                    calls=prior_calls if element == "timeframe" else [],
                )
            )
            continue
        judged = _judge(repo, seats, settings, record, element, elements[element], prior_calls)
        if element == "timeframe" and not typed["timeframe"]:
            judged.obligation_text_source = "extracted"
        record.elements.append(judged)
        if progress:
            progress(
                f"{node_id} {element}: {judged.status} "
                f"({len(judged.evidence)} evidence, {len(judged.conflicts)} conflicts)"
            )
        if judged.status in NON_COVERED:
            pending.append(judged)
    if pending:
        _recommend(seats, record, pending)
    return record


def _summary(report: GapReport) -> dict[str, Any]:
    elements = [
        (obligation, item) for obligation in report.obligations for item in obligation.elements
    ]
    counts = Counter(item.status for _obligation, item in elements)
    modes = Counter(row.verifier.mode for _o, item in elements for row in item.evidence)
    return {
        "obligations": len(report.obligations),
        "elements": len(elements),
        "elements_by_status": {status: counts.get(status, 0) for status in ELEMENT_STATUSES},
        "gaps": [
            f"{obligation.requirement_id} {item.element}: {item.status}"
            for obligation, item in elements
            if item.status in NON_COVERED
        ],
        "unresolved": [
            f"{obligation.requirement_id} {item.element}: {item.error}"
            for obligation, item in elements
            if item.status == UNRESOLVED
        ],
        "missing_recommendations": [
            f"{obligation.requirement_id} {item.element}"
            for obligation, item in elements
            if item.status in NON_COVERED and not item.recommendation
        ],
        "verifier_modes": dict(modes),
    }


def _context(report: GapReport, settings: Settings) -> dict[str, Any]:
    calls = [
        call
        for obligation in report.obligations
        for item in obligation.elements
        for call in item.calls
    ]
    actual = [int(call.prompt_tokens) for call in calls if call.prompt_tokens is not None]
    over = sum(
        1
        for call in calls
        if max(call.estimated_context_tokens, int(call.prompt_tokens or 0))
        > settings.max_context_tokens
    )
    return {
        "max_tokens": settings.max_context_tokens,
        "model_calls": len(calls),
        "max_estimated_context_tokens": max(
            (call.estimated_context_tokens for call in calls), default=0
        ),
        "max_prompt_tokens": max(actual, default=None),
        "calls_over_budget": over,
    }


def analyse(
    repo: Any, requirement_ref: str, *, progress: Callable[[str], None] | None = None
) -> GapReport:
    """Judge every Part of one requirement against the operator's documents and store the report."""
    settings = load_settings()
    ref = _requirement_ref(repo, requirement_ref)
    scope = requirement_scope.resolve(repo, str(ref))
    seats = _seats(settings)
    report = GapReport(
        report_id=uuid.uuid4().hex[:16],
        requirement_ref=str(ref),
        standard_revision_id=ref.standard,
        generated_at=_stamp(),
        status="complete",
        judge_model=seats.judge_model,
        verifier_model=seats.verifier_model,
        candidates={"top_k": settings.top_k, "max_chars": settings.max_chars},
    )
    previous = store.latest_report(repo, str(ref))
    if previous is not None:
        report.supersedes = {
            "report_id": previous.report_id,
            "generated_at": previous.generated_at,
            "revalidation": store.revalidate(repo, previous).status,
        }
    nodes = scope.leaves or [str(ref)]
    actors = requirement_actors(repo, nodes)
    errors: list[str] = []
    for node_id in nodes:
        if progress:
            progress(f"judging {node_id}")
        try:
            report.obligations.append(_obligation(repo, seats, settings, node_id, actors, progress))
        except GapAnalysisError as exc:
            errors.append(f"{node_id}: {exc}")
        except SeatError as exc:
            errors.append(f"{node_id}: {type(exc).__name__}: {exc}")
            break
    report.error = "; ".join(errors)
    report.summary = _summary(report)
    report.context = _context(report, settings)
    incomplete = bool(errors) or any(
        report.summary[key] for key in ("unresolved", "missing_recommendations")
    )
    if errors and not report.obligations:
        report.status = "failed"
    elif incomplete or report.context["calls_over_budget"]:
        report.status = "partial"
    store.save(repo, report)
    return report


def load_report(repo: Any, report_id: str) -> GapReport:
    return store.load_report(repo, report_id)


def revalidate(repo: Any, report_id: str) -> Revalidation:
    """Re-read both revisions of every stored record of one report."""
    return store.revalidate(repo, store.load_report(repo, report_id))
