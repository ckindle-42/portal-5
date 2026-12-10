"""Investigation orchestration, controlled follow-ups and citation gating."""

from __future__ import annotations

from typing import Any

from .evidence import (
    ENTITY_TYPES,
    TOOL_NAMES,
    BudgetReachedError,
    EvidenceCollector,
    EvidencePack,
    EvidenceSection,
    QueryBudget,
)
from .reader import citation_failures, ground_claims, read_pack

SUPPORT_THRESHOLD = 0.8


def _seen(value: str, packs: list[EvidencePack]) -> bool:
    return any(
        str(cell) == value
        for pack in packs
        for reference in pack.references.values()
        for key, cell in reference["row"].items()
        if key not in {"index", "sourcetype", "source", "totalCount", "firstTime", "lastTime"}
    )


def _pack_text(packs: list[EvidencePack]) -> str:
    return "\n\n".join(pack.prompt_text() for pack in packs)


def _row_ids(packs: list[EvidencePack]) -> set[str]:
    return {row_id for pack in packs for row_id in pack.references}


def _weight_failures(answer: dict[str, Any]) -> list[str]:
    explanations = answer.get("explanations")
    if not isinstance(explanations, list) or len(explanations) < 2:
        return ["fewer than two competing explanations were returned"]
    try:
        ids = [str(item["id"]) for item in explanations]
        total = sum(float(item["weight"]) for item in explanations)
        assessments_ok = all(item["assessment"] in {"malicious", "benign"} for item in explanations)
    except (KeyError, TypeError, ValueError):
        return ["explanation weights were missing or invalid"]
    failures = []
    if abs(total - 1.0) > 0.02:
        failures.append(f"explanation weights sum to {total:.3f}, not 1")
    if len(ids) != len(set(ids)) or not assessments_ok:
        failures.append("explanation IDs or assessments were invalid")
    return failures


def _narrative(answer: dict[str, Any]) -> str:
    return "\n".join(
        f"- {claim['text']} " + " ".join(f"[{row_id}]" for row_id in claim["row_ids"])
        for claim in answer.get("claims", [])
    )


def _initial_gate(answer: dict[str, Any], packs: list[EvidencePack]) -> list[str]:
    return citation_failures(
        answer,
        _row_ids(packs),
        require_claims=True,
    ) + _weight_failures(answer)


def _supported_weight(answer: dict[str, Any]) -> dict[str, Any]:
    """Count only explanations that still have a grounded narrative claim."""
    claim_ids = {
        explanation_id
        for claim in answer.get("claims", [])
        if isinstance(claim, dict)
        for explanation_id in claim.get("explanation_ids", [])
    }
    weights = {"malicious": 0.0, "benign": 0.0}
    for explanation in answer.get("explanations", []):
        if not isinstance(explanation, dict) or explanation.get("id") not in claim_ids:
            continue
        assessment = explanation.get("assessment")
        if assessment in weights:
            try:
                weights[assessment] += float(explanation.get("weight", 0.0))
            except (TypeError, ValueError):
                continue
    selected = max(weights, key=lambda assessment: weights[assessment])
    return {
        "by_verdict": {key: round(value, 4) for key, value in weights.items()},
        "selected": selected,
        "selected_weight": round(weights[selected], 4),
        "threshold": SUPPORT_THRESHOLD,
        "passed": weights[selected] >= SUPPORT_THRESHOLD,
    }


def _ground_answer(
    answer: dict[str, Any], packs: list[EvidencePack], budget: QueryBudget
) -> dict[str, Any]:
    """Drop unsupported prose before the controller evaluates explanation support."""
    references = {key: value for pack in packs for key, value in pack.references.items()}
    claims, audit = ground_claims(answer, references, budget)
    grounded = dict(answer)
    grounded["claims"] = claims
    grounded["_grounding"] = audit
    return grounded


def _decision_failures(answer: dict[str, Any], packs: list[EvidencePack]) -> list[str]:
    failures = _initial_gate(answer, packs)
    support = _supported_weight(answer)
    if not answer.get("claims"):
        failures.append("no grounded narrative claims remain")
    if not support["passed"]:
        failures.append(
            f"grounded {support['selected']} support {support['selected_weight']:.3f} "
            f"is below {SUPPORT_THRESHOLD:.2f}"
        )
    if support["selected"] == "benign":
        incomplete = [
            section.name
            for pack in packs
            for section in pack.sections
            if section.status in {"partial", "error", "budget_stopped", "no_coverage"}
            or section.truncated
        ]
        if incomplete:
            failures.append(
                "benign is blocked by incomplete evidence sections: " + ", ".join(incomplete)
            )
    return failures


def _validate_request(
    request: Any, packs: list[EvidencePack], root_type: str, root_entity: str
) -> str | None:
    if not isinstance(request, dict):
        return "follow-up request was not an object"
    tool = request.get("tool")
    kind = request.get("entity_type")
    entity = request.get("entity")
    if (
        tool not in TOOL_NAMES
        or kind not in ENTITY_TYPES
        or not isinstance(entity, str)
        or not entity
    ):
        return "follow-up request was outside the fixed menu"
    is_root = kind == root_type and entity == root_entity
    if not is_root and not _seen(entity, packs):
        return f"entity {entity!r} was not present in a cited evidence row"
    if tool == "pivot" and is_root:
        return "pivot must name a new entity"
    return None


def _follow_up_read(
    first: dict[str, Any],
    collector: EvidenceCollector,
    packs: list[EvidencePack],
    entity_type: str,
    entity: str,
    seed: dict[str, Any] | None,
    budget: QueryBudget,
) -> tuple[dict[str, Any], list[str]]:
    followups = first.get("followups", [])
    grounded_first = _ground_answer(first, packs, budget)
    if not _decision_failures(grounded_first, packs) or not followups:
        grounded_first["_pivot_guard"] = collector.pivot_guard_results
        return grounded_first, []
    issues: list[str] = []
    for request in followups[:3]:
        problem = _validate_request(request, packs, entity_type, entity)
        if problem:
            issues.append(problem)
            continue
        target_type, target_entity = request["entity_type"], request["entity"]
        target = next(
            (
                item
                for item in packs
                if item.entity_type == target_type and item.entity == target_entity
            ),
            None,
        )
        is_root = target_type == entity_type and target_entity == entity
        if target is None:
            if not is_root:
                try:
                    guard = collector.guard_pivot(
                        packs[0], target_type, target_entity, lead_entity=(entity_type, entity)
                    )
                except (BudgetReachedError, ValueError) as exc:
                    issues.append(f"pivot {target_entity!r} was not expanded: {exc}")
                    continue
                if guard["blocked_full_pack"]:
                    issues.append(
                        f"pivot {target_entity!r} met the baseline guard; summary row only"
                    )
                    continue
            target = collector.build_pack(target_type, target_entity)
            packs.append(target)
        if request["tool"] == "pivot":
            continue
        try:
            collector.followup(target, request)
        except (BudgetReachedError, ValueError) as exc:
            issues.append(str(exc))
    for note in issues:
        packs[0].sections.append(EvidenceSection("Follow-up request", "rejected", error=note))
    final = read_pack(_pack_text(packs), seed, budget, final=True)
    grounded_final = _ground_answer(final, packs, budget)
    grounded_final["_pivot_guard"] = collector.pivot_guard_results
    return grounded_final, issues


def _error_result(
    status: str,
    index: str,
    entity_type: str,
    entity: str,
    error: Exception,
    packs: list[EvidencePack],
    budget: QueryBudget,
) -> dict[str, Any]:
    return {
        "status": status,
        "index": index,
        "entity": {"type": entity_type, "value": entity},
        "error": str(error),
        "evidence_packs": [pack.public() for pack in packs],
        "cost": budget.cost(),
    }


def _report(
    answer: dict[str, Any],
    issues: list[str],
    packs: list[EvidencePack],
    index: str,
    entity_type: str,
    entity: str,
    start: float,
    end: float,
    budget: QueryBudget,
) -> dict[str, Any]:
    proposed = str(answer.get("verdict", "needs-analyst"))
    support = _supported_weight(answer)
    citation_failures_found = _initial_gate(answer, packs)
    decision_failures = _decision_failures(answer, packs)
    verdict = support["selected"] if not decision_failures else "needs-analyst"
    text = _pack_text(packs)
    pack_size = {"characters": len(text), "tokens_estimate": max(1, (len(text) + 3) // 4)}
    status = (
        "citation_gate_failed"
        if citation_failures_found
        else "needs_analyst"
        if decision_failures
        else "complete"
    )
    return {
        "status": status,
        "index": index,
        "window": {"start": start, "end": end},
        "entity": {"type": entity_type, "value": entity},
        "verdict": verdict,
        "proposed_verdict": proposed,
        "sufficient": bool(answer.get("sufficient")),
        "controller_decision": support,
        "narrative": _narrative(answer),
        "competing_explanations": answer.get("explanations", []),
        "attack_techniques": answer.get("attack_techniques", []),
        "claims": answer.get("claims", []),
        "missing_evidence": answer.get("missing_evidence", []),
        "followup_notes": issues,
        "pivot_guard": answer.get("_pivot_guard", []),
        "citation_gate": {
            "passed": not citation_failures_found,
            "failures": citation_failures_found,
        },
        "decision_gate": {"passed": not decision_failures, "failures": decision_failures},
        "grounding": answer.get("_grounding", {}),
        "evidence_packs": [pack.public() for pack in packs],
        "pack_size": pack_size,
        "cost": budget.cost(),
        "within_soft_targets": budget.queries <= 20 and budget.elapsed <= 600,
    }


def investigate(
    index: str,
    entity_type: str,
    entity: str,
    start: float,
    end: float,
    seed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Gather one evidence pack, run one follow-up batch, then gate one final reading."""
    budget = QueryBudget()
    collector = EvidenceCollector(index, start, end, budget)
    packs: list[EvidencePack] = []
    try:
        packs.append(collector.build_pack(entity_type, entity, seed))
        first = read_pack(_pack_text(packs), seed, budget)
        answer, issues = _follow_up_read(first, collector, packs, entity_type, entity, seed, budget)
    except BudgetReachedError as exc:
        return _error_result("partial", index, entity_type, entity, exc, packs, budget)
    except Exception as exc:
        return _error_result("blocked", index, entity_type, entity, exc, packs, budget)
    return _report(answer, issues, packs, index, entity_type, entity, start, end, budget)
