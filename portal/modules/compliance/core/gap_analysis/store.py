"""Gap reports as typed records carrying both revision ids, and the check that dates them."""

from __future__ import annotations

import json
from typing import Any

from portal.modules.compliance.core.gap_analysis.elements import (
    GapAnalysisError,
    atoms_for,
    elements_for,
    requirement_actors,
    requirement_text,
    text_hash,
)
from portal.modules.compliance.core.gap_analysis.records import (
    CURRENT,
    NEEDS_REVALIDATION,
    ElementRecord,
    Evidence,
    GapReport,
    ObligationRecord,
    Revalidation,
)
from portal.modules.compliance.core.repository import _new_id
from portal.modules.compliance.core.section_index import resolve_sections
from portal.platform.verbatim import normalize_verbatim


def governing_revisions(repo: Any, node_id: str) -> list[str]:
    rows = repo._conn.execute(
        """SELECT DISTINCT revision_id FROM requirement_sections
           WHERE requirement_id = ? AND relation = 'governing' ORDER BY revision_id""",
        (node_id,),
    ).fetchall()
    return [str(row[0]) for row in rows]


def _record_row(
    repo: Any,
    report: GapReport,
    obligation: ObligationRecord,
    element: ElementRecord,
    evidence: Evidence | None,
) -> None:
    bare = {
        "element": element.element,
        "status": element.status,
        "error": element.error,
        "not_addressed": element.not_addressed,
    }
    repo._conn.execute(
        """INSERT INTO gap_records (record_id, report_id, requirement_id,
               standard_revision_id, element, status, obligation_quote, policy_quote,
               policy_section_id, document_revision_id, verifier_score, rationale,
               recommendation, record_json)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            _new_id(),
            report.report_id,
            obligation.requirement_id,
            obligation.standard_revision_id,
            element.element,
            evidence.status if evidence else element.status,
            evidence.obligation_quote if evidence else "",
            evidence.policy_quote if evidence else "",
            evidence.section_id if evidence else "",
            evidence.document_revision_id if evidence else "",
            evidence.verifier.score if evidence else None,
            evidence.rationale if evidence else "",
            element.recommendation,
            evidence.model_dump_json() if evidence else json.dumps(bare, ensure_ascii=False),
        ),
    )


def save(repo: Any, report: GapReport) -> None:
    """Write one report header and one row per evidence item (or per bare element)."""
    with repo._lock, repo._conn:
        repo._conn.execute(
            """INSERT INTO gap_reports (report_id, requirement_ref, standard_revision_id,
                   status, judge_model, verifier_model, generated_at, report_json)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                report.report_id,
                report.requirement_ref,
                report.standard_revision_id,
                report.status,
                report.judge_model,
                report.verifier_model,
                report.generated_at,
                report.model_dump_json(),
            ),
        )
        for obligation in report.obligations:
            for element in obligation.elements:
                rows: list[Evidence | None] = list(element.evidence) or [None]
                for evidence in rows:
                    _record_row(repo, report, obligation, element, evidence)


def load_report(repo: Any, report_id: str) -> GapReport:
    row = repo._conn.execute(
        "SELECT report_json FROM gap_reports WHERE report_id = ?", (report_id,)
    ).fetchone()
    if row is None:
        raise GapAnalysisError(f"the store holds no gap report {report_id!r}")
    return GapReport.model_validate_json(str(row[0]))


def latest_report(repo: Any, requirement_ref: str) -> GapReport | None:
    row = repo._conn.execute(
        """SELECT report_json FROM gap_reports WHERE requirement_ref = ?
           ORDER BY generated_at DESC, rowid DESC LIMIT 1""",
        (requirement_ref,),
    ).fetchone()
    return GapReport.model_validate_json(str(row[0])) if row else None


def _standard_reasons(repo: Any, obligation: ObligationRecord, actors: list[str]) -> list[str]:
    try:
        text = requirement_text(obligation.requirement_id)
        current = text_hash(
            text, elements_for(text, atoms_for(repo, obligation.requirement_id), actors)
        )
    except GapAnalysisError as exc:
        return [str(exc)]
    reasons = []
    if current != obligation.requirement_text_sha256:
        reasons.append("the requirement text or its atoms changed since the report was generated")
    if governing_revisions(repo, obligation.requirement_id) != obligation.governing_revision_ids:
        reasons.append("the requirement's governing document revision changed")
    return reasons


def _document_reasons(repo: Any, evidence: Evidence) -> list[str]:
    row = repo._conn.execute(
        "SELECT logical_id, recorded_to, recorded_from FROM document_revisions WHERE revision_id = ?",
        (evidence.document_revision_id,),
    ).fetchone()
    if row is None:
        return ["the quoted document revision is no longer in the store"]
    reasons = []
    if row["recorded_to"]:
        reasons.append("the quoted document revision was superseded")
    newer = repo._conn.execute(
        """SELECT COUNT(*) FROM document_revisions
           WHERE logical_id = ? AND revision_id <> ? AND recorded_from > ?""",
        (row["logical_id"], evidence.document_revision_id, row["recorded_from"]),
    ).fetchone()[0]
    if newer:
        reasons.append("a newer revision of the quoted document is recorded")
    section = resolve_sections(repo, [evidence.section_id]).get(evidence.section_id) or {}
    span = str(section.get("text") or "")[evidence.policy_quote_start : evidence.policy_quote_end]
    if normalize_verbatim(span) != normalize_verbatim(evidence.policy_quote):
        reasons.append("the policy quote no longer resolves at its recorded offsets")
    return reasons


def revalidate(repo: Any, report: GapReport) -> Revalidation:
    """CURRENT while both revisions of every record still read as they did."""
    records: list[dict[str, Any]] = []
    actors = requirement_actors(repo, [item.requirement_id for item in report.obligations])
    for obligation in report.obligations:
        standard = _standard_reasons(repo, obligation, actors)
        for element in obligation.elements:
            reasons = standard + [
                reason
                for evidence in element.evidence
                if evidence.document_revision_id
                for reason in _document_reasons(repo, evidence)
            ]
            records.append(
                {
                    "requirement_id": obligation.requirement_id,
                    "element": element.element,
                    "status": element.status,
                    "revalidation": NEEDS_REVALIDATION if reasons else CURRENT,
                    "reasons": sorted(set(reasons)),
                }
            )
    status = (
        NEEDS_REVALIDATION
        if any(record["revalidation"] == NEEDS_REVALIDATION for record in records)
        else CURRENT
    )
    return Revalidation(report_id=report.report_id, status=status, records=records)
