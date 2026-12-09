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
from .reader import citation_failures, read_pack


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
        total = sum(float(item["weight"]) for item in explanations)
    except (KeyError, TypeError, ValueError):
        return ["explanation weights were missing or invalid"]
    return [] if abs(total - 1.0) <= 0.02 else [f"explanation weights sum to {total:.3f}, not 1"]


def _narrative(answer: dict[str, Any]) -> str:
    return "\n".join(
        f"- {claim['text']} " + " ".join(f"[{row_id}]" for row_id in claim["row_ids"])
        for claim in answer.get("claims", [])
    )


def _initial_gate(answer: dict[str, Any], packs: list[EvidencePack]) -> list[str]:
    proposed = str(answer.get("verdict", "needs-analyst"))
    sufficient = bool(answer.get("sufficient"))
    return citation_failures(
        answer,
        _row_ids(packs),
        require_claims=proposed != "needs-analyst" or sufficient,
    ) + _weight_failures(answer)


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
    if (bool(first.get("sufficient")) and not _initial_gate(first, packs)) or not followups:
        return first, []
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
        if target is None:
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
    return read_pack(_pack_text(packs), seed, budget, final=True), issues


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
    sufficient = bool(answer.get("sufficient"))
    failures = _initial_gate(answer, packs)
    verdict = proposed if sufficient and not failures else "needs-analyst"
    text = _pack_text(packs)
    pack_size = {"characters": len(text), "tokens_estimate": max(1, (len(text) + 3) // 4)}
    return {
        "status": "complete" if not failures else "citation_gate_failed",
        "index": index,
        "window": {"start": start, "end": end},
        "entity": {"type": entity_type, "value": entity},
        "verdict": verdict,
        "proposed_verdict": proposed,
        "sufficient": sufficient,
        "narrative": _narrative(answer),
        "competing_explanations": answer.get("explanations", []),
        "attack_techniques": answer.get("attack_techniques", []),
        "claims": answer.get("claims", []),
        "missing_evidence": answer.get("missing_evidence", []),
        "followup_notes": issues,
        "citation_gate": {"passed": not failures, "failures": failures},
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
        packs.append(collector.build_pack(entity_type, entity))
        first = read_pack(_pack_text(packs), seed, budget)
        answer, issues = _follow_up_read(first, collector, packs, entity_type, entity, seed, budget)
    except BudgetReachedError as exc:
        return _error_result("partial", index, entity_type, entity, exc, packs, budget)
    except Exception as exc:
        return _error_result("blocked", index, entity_type, entity, exc, packs, budget)
    return _report(answer, issues, packs, index, entity_type, entity, start, end, budget)
