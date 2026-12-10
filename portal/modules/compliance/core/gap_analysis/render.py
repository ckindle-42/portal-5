"""Markdown rendering of a gap report and of a revalidation; code renders the quotes."""

from __future__ import annotations

from typing import Any

from portal.modules.compliance.core.gap_analysis.records import (
    CURRENT,
    ELEMENTS,
    NON_COVERED,
    GapReport,
    Revalidation,
)


def _cells(report: GapReport) -> list[list[str]]:
    rows: list[list[str]] = []
    for obligation in report.obligations:
        statuses = {item.element: item.status for item in obligation.elements}
        rows.append(
            [obligation.requirement_id, *(statuses.get(element, "") for element in ELEMENTS)]
        )
    return rows


def _quote_row(row: Any, section: str) -> list[str]:
    score = "" if row.verifier.score is None else f"; verifier score {row.verifier.score}"
    lines = [f"- **{row.status}** (claimed {row.claimed_status}) — {section}{score}"]
    lines.append(f"  - Policy: “{row.policy_quote or 'quote not located in the section'}”")
    lines.append(f"  - Obligation: “{row.obligation_quote}”")
    if row.rationale:
        lines.append(f"  - {row.rationale}")
    return lines


def report_markdown(report: GapReport) -> str:
    lines = [
        f"# Compliance gap report — {report.requirement_ref}",
        "",
        f"Standard revision {report.standard_revision_id} · generated {report.generated_at} · "
        f"judge {report.judge_model} · verifier {report.verifier_model} · status {report.status}",
        "",
    ]
    if report.error:
        lines += [f"Error: {report.error}", ""]
    lines += [
        "## Obligation table",
        "",
        "| Part | " + " | ".join(ELEMENTS) + " |",
        "|---|" + "---|" * len(ELEMENTS),
    ]
    rows = _cells(report)
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    lines += ["", "## Gaps and recommendations", ""]
    gaps = [
        (obligation.requirement_id, item)
        for obligation in report.obligations
        for item in obligation.elements
        if item.status in NON_COVERED
    ]
    if not gaps:
        lines += [
            "No obligation was judged."
            if not report.obligations
            else "No element is PARTIAL, MISSING or CONFLICTING.",
            "",
        ]
    for requirement_id, item in gaps:
        lines.append(f"- **{requirement_id} — {item.element}: {item.status}**")
        if item.recommendation:
            lines.append(f"  - Recommendation: {item.recommendation}")
    lines += ["", "## Obligations in detail", ""]
    for obligation in report.obligations:
        lines += [f"### {obligation.requirement_id}", "", f"> {obligation.text}", ""]
        for item in obligation.elements:
            lines += [f"#### {item.element}: {item.status}", ""]
            if item.obligation_text:
                lines += [f"Obligation: {item.obligation_text}", ""]
            if item.error:
                lines += [f"Error: {item.error}", ""]
            offered = {candidate.candidate_index: candidate for candidate in item.candidates}
            for row in item.evidence:
                candidate = offered.get(row.candidate_index)
                heading = f"{candidate.path} {candidate.title}".strip() if candidate else ""
                section = " — ".join(part for part in (row.document_title, heading) if part)
                lines += _quote_row(row, section)
            for conflict in item.conflicts:
                lines += [
                    f"- Conflict ({conflict.status}) between {conflict.document_titles[0]!r} and "
                    f"{conflict.document_titles[1]!r}: {conflict.detail}"
                ]
            if item.not_addressed:
                lines += [f"- Not addressed by candidate sections {item.not_addressed}."]
    context = report.context
    lines += [
        "",
        "## Context",
        "",
        f"{context.get('model_calls', 0)} model calls; largest estimated context "
        f"{context.get('max_estimated_context_tokens', 0)} tokens; largest reported prompt "
        f"{context.get('max_prompt_tokens')} tokens; budget {context.get('max_tokens')} tokens; "
        f"{context.get('calls_over_budget', 0)} call(s) over budget.",
        "",
    ]
    return "\n".join(lines)


def revalidation_markdown(result: Revalidation) -> str:
    lines = [f"# Revalidation — {result.report_id}: {result.status}", ""]
    if result.status == CURRENT:
        lines += ["Every record still reads as it did when the report was generated.", ""]
        return "\n".join(lines)
    lines += ["| Part | Element | Status | Reasons |", "|---|---|---|---|"]
    for record in result.records:
        if record["revalidation"] == CURRENT:
            continue
        lines.append(
            f"| {record['requirement_id']} | {record['element']} | {record['status']} | "
            + "; ".join(record["reasons"])
            + " |"
        )
    return "\n".join(lines) + "\n"
