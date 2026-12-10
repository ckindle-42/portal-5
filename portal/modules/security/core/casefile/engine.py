"""Investigation orchestration, controlled follow-ups and citation gating."""

from __future__ import annotations

import ipaddress
import re
from typing import Any

from .evidence import (
    ENTITY_FIELDS,
    ENTITY_TYPES,
    TOOL_NAMES,
    BudgetReachedError,
    EvidenceCollector,
    EvidencePack,
    EvidenceSection,
    QueryBudget,
    casefile_config,
)
from .reader import citation_failures, ground_claims, read_pack

SUPPORT_THRESHOLD = 0.8


def _seen(value: str, packs: list[EvidencePack]) -> bool:
    return any(
        str(cell) == value
        for pack in packs
        for reference in pack.references.values()
        if not reference["row"].get("_casefile_summary")
        for key, cell in reference["row"].items()
        if key not in {"index", "sourcetype", "source", "totalCount", "firstTime", "lastTime"}
    )


def _entity_key(kind: str, value: str) -> tuple[str, str]:
    cleaned = value.strip().rstrip(".")
    if kind in {"host", "ip"}:
        try:
            return "ip", str(ipaddress.ip_address(cleaned))
        except ValueError:
            if kind == "ip":
                return "host", cleaned.casefold()
            return "host", cleaned.casefold()
    return kind, cleaned.casefold()


def _same_lead(kind: str, value: str, root_type: str, root_entity: str) -> bool:
    if _entity_key(kind, value) == _entity_key(root_type, root_entity):
        return True
    if kind == root_type == "host":
        return value.split(".", 1)[0].casefold() == root_entity.split(".", 1)[0].casefold()
    return False


def _claim_mentions(claim: str, entity: str) -> bool:
    if not entity:
        return False
    return (
        re.search(
            rf"(?<![A-Za-z0-9_.-]){re.escape(entity)}(?![A-Za-z0-9_.-])",
            claim,
            flags=re.IGNORECASE,
        )
        is not None
    )


def _row_entities(row: dict[str, Any]) -> list[tuple[str, str, bool]]:
    entities: list[tuple[str, str, bool]] = []
    for fields in ENTITY_FIELDS.values():
        for kind in ("host", "user", "ip", "hash"):
            for field_name in fields.get(kind, ()):
                raw = row.get(field_name)
                if raw is None:
                    continue
                value = str(raw).strip()
                if not value:
                    continue
                detected_kind = kind
                if kind in {"host", "ip"}:
                    detected_kind = _entity_key(kind, value)[0]
                entities.append((detected_kind, value, field_name.endswith(".dest")))
    destination = row.get("destination")
    if destination is not None:
        value = str(destination).strip()
        if value:
            kind = _entity_key("ip", value)[0]
            entities.append((kind, value, True))
    return entities


def _grounded_pivot_candidates(
    answer: dict[str, Any],
    packs: list[EvidencePack],
    root_type: str,
    root_entity: str,
) -> list[dict[str, Any]]:
    references = {key: value for pack in packs for key, value in pack.references.items()}
    malicious_ids = {
        str(item.get("id"))
        for item in answer.get("explanations", [])
        if isinstance(item, dict) and item.get("assessment") == "malicious"
    }
    candidates: dict[tuple[str, str], dict[str, Any]] = {}
    for claim_number, claim in enumerate(answer.get("claims", []), 1):
        if not isinstance(claim, dict):
            continue
        claim_text = str(claim.get("text", ""))
        claim_ids = set(claim.get("explanation_ids", []))
        malicious_claim = bool(claim_ids & malicious_ids)
        for row_id in claim.get("row_ids", []):
            reference = references.get(str(row_id))
            if not reference:
                continue
            row = reference["row"]
            if row.get("_casefile_summary"):
                continue
            section = str(reference.get("section", ""))
            network_row = section.startswith("Network_Traffic evidence") or section in {
                "Network destination first-seen comparison"
            }
            for kind, value, is_destination in _row_entities(row):
                if _same_lead(kind, value, root_type, root_entity):
                    continue
                automatic_destination = (
                    malicious_claim and network_row and is_destination and kind == "ip"
                )
                if not automatic_destination and not _claim_mentions(claim_text, value):
                    continue
                key = _entity_key(kind, value)
                candidate = candidates.setdefault(
                    key,
                    {
                        "entity_type": kind,
                        "entity": value,
                        "claim_numbers": set(),
                        "row_ids": set(),
                        "network_destination_ip": False,
                    },
                )
                candidate["claim_numbers"].add(claim_number)
                candidate["row_ids"].add(str(row_id))
                candidate["network_destination_ip"] = (
                    candidate["network_destination_ip"] or automatic_destination
                )
    ordered = sorted(
        candidates.values(),
        key=lambda candidate: (
            -len(candidate["claim_numbers"]),
            -int(candidate["network_destination_ip"]),
            candidate["entity_type"],
            _entity_key(candidate["entity_type"], candidate["entity"])[1],
        ),
    )
    for candidate in ordered:
        candidate["claim_numbers"] = sorted(candidate["claim_numbers"])
        candidate["row_ids"] = sorted(candidate["row_ids"])
    return ordered


def _expand_grounded_pivots(
    answer: dict[str, Any],
    collector: EvidenceCollector,
    packs: list[EvidencePack],
    root_type: str,
    root_entity: str,
) -> tuple[dict[str, Any], list[str], bool]:
    limit = int(casefile_config()["investigation"].get("max_auto_pivots", 4))
    candidates = _grounded_pivot_candidates(answer, packs, root_type, root_entity)
    audit: list[dict[str, Any]] = []
    issues: list[str] = []
    changed = False
    selected = candidates[:limit]
    for candidate in selected:
        kind = str(candidate["entity_type"])
        value = str(candidate["entity"])
        existing = next(
            (
                pack
                for pack in packs
                if _entity_key(pack.entity_type, pack.entity) == _entity_key(kind, value)
            ),
            None,
        )
        item = {
            "entity_type": kind,
            "entity": value,
            "grounded_claim_numbers": candidate["claim_numbers"],
            "cited_row_ids": candidate["row_ids"],
            "network_destination_ip": candidate["network_destination_ip"],
        }
        if existing:
            item["status"] = "already_expanded"
            audit.append(item)
            continue
        try:
            guard = collector.guard_pivot(
                packs[0], kind, value, lead_entity=(root_type, root_entity)
            )
            collector.refresh_result_summaries(packs[0])
            changed = True
            item["guard"] = guard
            if guard["blocked_full_pack"]:
                item["status"] = "summary_only"
            else:
                packs.append(collector.build_pack(kind, value))
                item["status"] = "expanded"
        except (BudgetReachedError, ValueError, KeyError) as exc:
            item["status"] = "not_expanded"
            item["error"] = str(exc)
            issues.append(f"automatic pivot {value!r} was not expanded: {exc}")
        audit.append(item)
    answer["_automatic_pivots"] = {
        "configured_limit": limit,
        "grounded_candidates": len(candidates),
        "selected_candidates": len(selected),
        "items": audit,
    }
    return answer, issues, changed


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
    is_root = _same_lead(kind, entity, root_type, root_entity)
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
    grounded_first = _ground_answer(first, packs, budget)
    grounded_first, issues, auto_changed = _expand_grounded_pivots(
        grounded_first, collector, packs, entity_type, entity
    )
    automatic_pivots = grounded_first.get("_automatic_pivots", {})
    current = grounded_first
    if auto_changed:
        reread = read_pack(_pack_text(packs), seed, budget)
        current = _ground_answer(reread, packs, budget)
        current["_automatic_pivots"] = automatic_pivots
    followups = current.get("followups", [])
    if not _decision_failures(current, packs) or not followups:
        current["_pivot_guard"] = collector.pivot_guard_results
        return current, issues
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
                if _entity_key(item.entity_type, item.entity)
                == _entity_key(target_type, target_entity)
            ),
            None,
        )
        is_root = _same_lead(target_type, target_entity, entity_type, entity)
        if target is None:
            if not is_root:
                try:
                    guard = collector.guard_pivot(
                        packs[0], target_type, target_entity, lead_entity=(entity_type, entity)
                    )
                    collector.refresh_result_summaries(packs[0])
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
    grounded_final["_automatic_pivots"] = automatic_pivots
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
        "automatic_pivots": answer.get("_automatic_pivots", {}),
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
