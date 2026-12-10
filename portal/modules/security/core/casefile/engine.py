"""Investigation orchestration, controlled follow-ups and citation gating."""

from __future__ import annotations

from typing import Any

from .evidence import (
    ENTITY_TYPES,
    TOOL_NAMES,
    BudgetReachedError,
    EvidenceCollector,
    EvidencePack,
    QueryBudget,
    casefile_config,
)
from .reader import citation_failures, ground_claims, read_pack

SUPPORT_THRESHOLD = 0.8
CORE_MODELS = ("Endpoint.Processes", "Authentication", "Network_Traffic")


def _same_lead(kind: str, value: str, root_type: str, root_entity: str) -> bool:
    if kind != root_type:
        return False
    if value.casefold().rstrip(".") == root_entity.casefold().rstrip("."):
        return True
    return (
        kind == "host"
        and value.split(".", 1)[0].casefold() == root_entity.split(".", 1)[0].casefold()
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
    if answer.get("verdict") == "benign":
        return list(_benign_gate(answer, packs)["failures"])
    if answer.get("verdict") == "insufficient":
        return _initial_gate(answer, packs)
    failures = _initial_gate(answer, packs)
    support = _supported_weight(answer)
    if not answer.get("claims"):
        failures.append("no grounded narrative claims remain")
    if support["selected"] != "malicious" or not support["passed"]:
        failures.append(
            f"grounded malicious support is {support['by_verdict']['malicious']:.3f}; "
            f"requires {SUPPORT_THRESHOLD:.2f} and must be the selected explanation"
        )
    if not any(
        isinstance(claim, dict) and claim.get("behavior_assessment") == "malicious"
        for claim in answer.get("claims", [])
    ):
        failures.append("no grounded claim describes malicious behavior")
    return failures


def _positive_benign_support(
    answer: dict[str, Any], claims: list[Any]
) -> tuple[list[dict[str, Any]], float]:
    explanation_ids = {
        explanation.get("id")
        for explanation in answer.get("explanations", [])
        if isinstance(explanation, dict)
        and explanation.get("assessment") == "benign"
        and str(explanation.get("explanation", "")).strip()
    }
    claims_with_support = [
        claim
        for claim in claims
        if isinstance(claim, dict)
        and claim.get("behavior_assessment") == "benign"
        and set(claim.get("explanation_ids", [])) & explanation_ids
    ]
    support_ids = {
        explanation_id
        for claim in claims_with_support
        for explanation_id in claim.get("explanation_ids", [])
    }
    support = sum(
        float(explanation.get("weight", 0.0))
        for explanation in answer.get("explanations", [])
        if isinstance(explanation, dict)
        and explanation.get("id") in support_ids
        and explanation.get("assessment") == "benign"
    )
    return claims_with_support, support


def _core_coverage(packs: list[EvidencePack]) -> dict[str, bool]:
    coverage = {}
    for model in CORE_MODELS:
        section = next(
            (
                item
                for pack in packs
                for item in pack.sections
                if item.name == f"CIM coverage: {model}"
            ),
            None,
        )
        coverage[model] = bool(
            section
            and section.status in {"ok", "partial"}
            and section.result_rows
            and not section.query_truncated
            and not section.query_error
        )
    return coverage


def _benign_gate(answer: dict[str, Any], packs: list[EvidencePack]) -> dict[str, Any]:
    settings = casefile_config()["investigation"]
    audit = answer.get("_grounding", {})
    checked = int(audit.get("checked_claims", 0))
    grounded = int(audit.get("grounded_claims", 0))
    fraction = grounded / checked if checked else 0.0
    threshold = float(settings.get("benign_min_grounded_fraction", 0.75))
    claims = answer.get("claims", [])
    valid_classes = {"malicious", "benign", "neutral"}
    classifications_valid = all(
        claim.get("behavior_assessment") in valid_classes
        for claim in claims
        if isinstance(claim, dict)
    ) and all(isinstance(claim, dict) for claim in claims)
    malicious_claims = [
        number
        for number, claim in enumerate(claims, 1)
        if isinstance(claim, dict) and claim.get("behavior_assessment") == "malicious"
    ]
    benign_claims, benign_support = _positive_benign_support(answer, claims)
    coverage = _core_coverage(packs)
    failures = _initial_gate(answer, packs)
    if fraction < threshold:
        failures.append(f"grounded claim fraction {fraction:.3f} is below {threshold:.2f}")
    if not benign_claims or benign_support < SUPPORT_THRESHOLD:
        failures.append(
            "positive benign behavior is not supported by a grounded benign claim and "
            f"benign explanation weight of at least {SUPPORT_THRESHOLD:.2f}"
        )
    if not classifications_valid:
        failures.append("grounded claims lack a valid behaviour assessment")
    if malicious_claims:
        failures.append(
            "grounded claims describe malicious behaviour: " + ", ".join(map(str, malicious_claims))
        )
    missing_coverage = [model for model, confirmed in coverage.items() if not confirmed]
    if missing_coverage:
        failures.append("core data-model coverage is unconfirmed: " + ", ".join(missing_coverage))
    return {
        "passed": not failures,
        "grounded_claims": grounded,
        "checked_claims": checked,
        "grounded_fraction": round(fraction, 4),
        "threshold": threshold,
        "malicious_claim_numbers": malicious_claims,
        "positive_benign_claims": len(benign_claims),
        "benign_explanation_support": round(benign_support, 4),
        "claim_classifications_valid": classifications_valid,
        "core_coverage": coverage,
        "failures": failures,
    }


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
    if not _same_lead(kind, entity, root_type, root_entity):
        return f"phase 1 follow-up entity must remain the lead {root_type}"
    if tool == "pivot":
        return "phase 1 does not expand pivots"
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
    grounded_first = _ground_answer(first, packs, budget)
    issues: list[str] = []
    if not _decision_failures(grounded_first, packs):
        return grounded_first, issues
    accepted = 0
    for request in first.get("followups", [])[:3]:
        problem = _validate_request(request, packs, entity_type, entity)
        if problem:
            issues.append(problem)
            continue
        try:
            collector.followup(packs[0], request)
            accepted += 1
        except (BudgetReachedError, ValueError) as exc:
            issues.append(str(exc))
    if not accepted:
        return grounded_first, issues
    try:
        final = read_pack(_pack_text(packs), seed, budget, final=True)
    except BudgetReachedError as exc:
        issues.append(f"phase 1 stopped before its final read: {exc}")
        return grounded_first, issues
    return _ground_answer(final, packs, budget), issues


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
    proposed = str(answer.get("verdict", "insufficient"))
    support = _supported_weight(answer)
    citation_failures_found = _initial_gate(answer, packs)
    benign_acceptance = _benign_gate(answer, packs) if proposed == "benign" else None
    decision_failures = _decision_failures(answer, packs)
    if benign_acceptance:
        decision_failures = list(benign_acceptance["failures"])
    accepted_benign = bool(benign_acceptance and benign_acceptance["passed"])
    verdict = (
        "insufficient"
        if proposed == "insufficient" or decision_failures
        else "benign"
        if accepted_benign
        else "malicious"
    )
    controller_decision = dict(support)
    if benign_acceptance:
        controller_decision["passed"] = benign_acceptance["passed"]
        controller_decision["benign_acceptance"] = benign_acceptance
    text = _pack_text(packs)
    pack_size = {"characters": len(text), "tokens_estimate": max(1, (len(text) + 3) // 4)}
    status = "citation_gate_failed" if citation_failures_found else "complete"
    return {
        "status": status,
        "index": index,
        "window": {"start": start, "end": end},
        "entity": {"type": entity_type, "value": entity},
        "verdict": verdict,
        "proposed_verdict": proposed,
        "sufficient": bool(answer.get("sufficient")),
        "controller_decision": controller_decision,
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
        "decision_gate": {
            "passed": not decision_failures,
            "failures": decision_failures,
            "verdict": verdict,
        },
        "benign_acceptance": benign_acceptance,
        "grounding": answer.get("_grounding", {}),
        "evidence_packs": [pack.public() for pack in packs],
        "pack_size": pack_size,
        "cost": budget.cost(),
        "within_soft_targets": budget.queries <= 20 and budget.elapsed <= 600,
        "scope_command": {
            "available": verdict == "malicious",
            "command": "casefile scope --case <investigation.json>",
        },
    }


def investigate(
    index: str,
    entity_type: str,
    entity: str,
    start: float,
    end: float,
    seed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build and judge evidence for one lead without expanding scope."""
    phase1_budget = QueryBudget()
    collector = EvidenceCollector(index, start, end, phase1_budget)
    packs: list[EvidencePack] = []
    try:
        packs.append(collector.build_pack(entity_type, entity, seed))
        first = read_pack(_pack_text(packs), seed, phase1_budget)
        answer, issues = _follow_up_read(
            first, collector, packs, entity_type, entity, seed, phase1_budget
        )
    except BudgetReachedError as exc:
        result = _error_result("partial", index, entity_type, entity, exc, packs, phase1_budget)
        result["phase_costs"] = {"investigate": phase1_budget.cost()}
        return result
    except Exception as exc:
        result = _error_result("blocked", index, entity_type, entity, exc, packs, phase1_budget)
        result["phase_costs"] = {"investigate": phase1_budget.cost()}
        return result
    report = _report(answer, issues, packs, index, entity_type, entity, start, end, phase1_budget)
    report["phase_costs"] = {"investigate": phase1_budget.cost()}
    return report
