"""Investigation orchestration, controlled follow-ups and citation gating."""

from __future__ import annotations

import ipaddress
import re
from typing import Any, cast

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
from .reader import citation_failures, ground_claims, read_pack, read_scope

SUPPORT_THRESHOLD = 0.8
SCOPE_PIVOT_LIMIT = 4
CORE_MODELS = ("Endpoint.Processes", "Authentication", "Network_Traffic")
_HOSTNAME = re.compile(
    r"(?i)^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))+\.?$"
)
_URL_HOST = re.compile(r"(?i)\bhttps?://([^/:\s]+)")
_IP_LITERAL = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")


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


def _ip_entity(value: str, ipv4_prefix: int) -> str | None:
    try:
        address = ipaddress.ip_address(value.strip().strip("[]"))
    except ValueError:
        return None
    if (
        address.is_multicast
        or address.is_unspecified
        or address.is_loopback
        or address.is_link_local
    ):
        return None
    if address.is_reserved:
        return None
    if isinstance(address, ipaddress.IPv4Address):
        network = ipaddress.ip_network(f"{address}/{ipv4_prefix}", strict=False)
        if ipv4_prefix <= 30 and address in {network.network_address, network.broadcast_address}:
            return None
    return str(address)


def _typed_entity(kind: str, value: str, ipv4_prefix: int) -> tuple[str, str] | None:
    cleaned = value.strip().strip("[]").rstrip(".")
    if not cleaned:
        return None
    if kind in {"host", "ip"}:
        try:
            ipaddress.ip_address(cleaned)
        except ValueError:
            pass
        else:
            address = _ip_entity(cleaned, ipv4_prefix)
            return ("ip", address) if address else None
        if _IP_LITERAL.fullmatch(cleaned):
            return None
        if kind == "host" or _HOSTNAME.fullmatch(cleaned):
            return "host", cleaned
        return None
    if kind == "user":
        return "user", cleaned
    return None


def _row_entities(
    row: dict[str, Any], model: str | None, ipv4_prefix: int
) -> list[tuple[str, str, str, bool]]:
    entities: list[tuple[str, str, str, bool]] = []
    for kind in ("host", "user", "ip"):
        for field_name in ENTITY_FIELDS.get(model or "", {}).get(kind, ()):
            raw = row.get(field_name)
            if raw is None:
                continue
            value = str(raw).strip()
            typed = _typed_entity(kind, value, ipv4_prefix)
            if not typed:
                continue
            entities.append((model or "", *typed, field_name.endswith(".dest")))
    if model == "Endpoint.Processes":
        for field_name in (
            "process",
            "Processes.process",
            "parent_process",
            "Processes.parent_process",
        ):
            raw = row.get(field_name)
            if raw is None:
                continue
            value = str(raw)
            targets = [match.group(0) for match in _IP_LITERAL.finditer(value)]
            targets.extend(match.group(1) for match in _URL_HOST.finditer(value))
            for target in targets:
                typed = _typed_entity("ip", target, ipv4_prefix)
                if typed:
                    entities.append((model, *typed, True))
    destination = row.get("destination") if model == "Network_Traffic" else None
    if destination is not None:
        typed = _typed_entity("ip", str(destination), ipv4_prefix)
        if typed:
            entities.append(("Network_Traffic", *typed, True))
    return entities


def _authentication_domains(packs: list[EvidencePack]) -> set[str]:
    domains: set[str] = set()
    for pack in packs:
        rows = [
            row
            for section in pack.sections
            if section.name == "Authentication evidence"
            for row in section.query_rows
        ]
        rows.extend(
            reference["row"]
            for reference in pack.references.values()
            if str(reference.get("section", "")) == "Authentication evidence"
        )
        for row in rows:
            for key in (
                "Authentication.dest_nt_domain",
                "Authentication.src_nt_domain",
                "dest_nt_domain",
                "src_nt_domain",
            ):
                raw = row.get(key)
                values = (
                    raw
                    if isinstance(raw, (list, tuple, set))
                    else re.split(r"[,;]", str(raw or ""))
                )
                domains.update(
                    str(value).strip().rstrip(".").casefold()
                    for value in values
                    if str(value).strip()
                )
    return domains


def _reference_model(section: str) -> str | None:
    if section == "Network destination first-seen comparison":
        return "Network_Traffic"
    return next((model for model in ENTITY_FIELDS if section.startswith(model)), None)


def _grounded_pivot_candidates(
    answer: dict[str, Any],
    packs: list[EvidencePack],
    root_type: str,
    root_entity: str,
) -> list[dict[str, Any]]:
    references = {key: value for pack in packs for key, value in pack.references.items()}
    auth_domains = _authentication_domains(packs)
    ipv4_prefix = int(casefile_config()["investigation"].get("scope_ipv4_default_prefix", 24))
    candidates: dict[tuple[str, str], dict[str, Any]] = {}
    for claim_number, claim in enumerate(answer.get("claims", []), 1):
        if not isinstance(claim, dict):
            continue
        for row_id in claim.get("row_ids", []):
            reference = references.get(str(row_id))
            if not reference:
                continue
            row = reference["row"]
            if row.get("_casefile_summary"):
                continue
            section = str(reference.get("section", ""))
            source_model = _reference_model(section)
            for model, kind, value, is_destination in _row_entities(row, source_model, ipv4_prefix):
                if _same_lead(kind, value, root_type, root_entity):
                    continue
                if kind == "host" and value.casefold().rstrip(".") in auth_domains:
                    continue
                key = _entity_key(kind, value)
                candidate = candidates.setdefault(
                    key,
                    {
                        "entity_type": kind,
                        "entity": value,
                        "claim_numbers": set(),
                        "row_ids": set(),
                        "model_row_ids": {},
                        "network_destination_ip": False,
                    },
                )
                candidate["claim_numbers"].add(claim_number)
                candidate["row_ids"].add(str(row_id))
                candidate["model_row_ids"].setdefault(model, set()).add(str(row_id))
                candidate["network_destination_ip"] = candidate["network_destination_ip"] or (
                    kind == "ip" and (is_destination or model == "Endpoint.Processes")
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
        candidate["source_model"] = max(
            candidate["model_row_ids"],
            key=lambda model: (len(candidate["model_row_ids"][model]), model),
        )
        candidate["source_models"] = sorted(candidate["model_row_ids"])
        candidate.pop("model_row_ids")
    return ordered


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
        return cast(list[str], _benign_gate(answer, packs)["failures"])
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
    coverage: dict[str, bool] = {}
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
    failures = _initial_gate(answer, packs)
    if fraction < threshold:
        failures.append(f"grounded claim fraction {fraction:.3f} is below {threshold:.2f}")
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
    issues: list[str] = []
    if not _decision_failures(grounded_first, packs):
        return grounded_first, issues
    accepted = 0
    for request in first.get("followups", [])[:3]:
        problem = _validate_request(request, packs, entity_type, entity)
        if problem:
            issues.append(problem)
            continue
        if request["tool"] == "pivot":
            issues.append("phase 1 does not expand pivots")
            continue
        if not _same_lead(request["entity_type"], request["entity"], entity_type, entity):
            issues.append("phase 1 follow-ups must stay on the lead entity")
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


def _unknown_scope(candidate: dict[str, Any], reason: str) -> dict[str, Any]:
    return {
        "entity_type": candidate["entity_type"],
        "entity": candidate["entity"],
        "model": candidate.get("source_model"),
        "status": "unknown",
        "reason": reason,
        "row_ids": candidate["row_ids"],
        "grounded_claim_numbers": candidate["claim_numbers"],
    }


def _scope_result(
    candidate: dict[str, Any],
    pack: EvidencePack,
    prevalence: dict[str, Any],
    answer: dict[str, Any],
    lead_packs: list[EvidencePack],
    budget: QueryBudget,
) -> dict[str, Any]:
    model = str(candidate["source_model"])
    section, summary_id, query_complete = _scope_query_state(pack, model)
    model_answer, grounded_claims, grounding, invalid_citations, activity = _read_scope_claims(
        candidate, pack, answer, lead_packs, budget
    )
    pivot_rows = set(section.row_ids if section else ())
    malicious_rows = {
        row_id for item in activity if item["malicious_activity"] for row_id in item["row_ids"]
    }
    has_mini_check = grounding.get("mode") == "bespoke_minicheck_ollama"
    linked_claim = any(
        pivot_rows.intersection(claim.get("row_ids", []))
        and malicious_rows.intersection(claim.get("row_ids", []))
        for claim in grounded_claims
    )
    proposal = model_answer.get("status")
    status = "unknown"
    reason = "The phase-two read did not establish a grounded relationship to phase-one activity."
    if invalid_citations:
        reason = "The phase-two read returned missing or out-of-pack citations."
    elif not has_mini_check:
        reason = "MiniCheck did not ground the phase-two claims."
    elif proposal == "affected" and linked_claim:
        status = "affected"
        reason = "MiniCheck grounded a claim linking compact entity evidence to cited phase-one activity."
    elif proposal == "not_affected" and query_complete and grounded_claims and summary_id:
        cited_summary = any(summary_id in claim.get("row_ids", []) for claim in grounded_claims)
        if cited_summary:
            status = "not_affected"
            reason = "MiniCheck grounded the model's no-link assessment against complete scoped evidence."
        else:
            reason = "The no-link assessment did not cite the complete scoped-query summary."
    elif not query_complete:
        reason = "The compact query or its coverage was incomplete, so scope remains unknown."
    return {
        "entity_type": candidate["entity_type"],
        "entity": candidate["entity"],
        "model": model,
        "status": status,
        "reason": reason,
        "proposed_status": proposal,
        "claims": grounded_claims,
        "row_ids": sorted(
            {row_id for claim in grounded_claims for row_id in claim.get("row_ids", [])}
        ),
        "grounded_claim_numbers": candidate["claim_numbers"],
        "prevalence": prevalence,
        "query_complete": query_complete,
        "grounding": grounding,
    }


def _scope_query_state(
    pack: EvidencePack, model: str
) -> tuple[EvidenceSection | None, str | None, bool]:
    section = next((item for item in pack.sections if item.name == f"{model} evidence"), None)
    summary_id, summary = next(
        (
            (row_id, reference["row"])
            for row_id, reference in pack.references.items()
            if reference["row"].get("_casefile_summary")
            and reference["row"].get("target_section") == (section.name if section else "")
        ),
        (None, None),
    )
    denominators = summary.get("coverage_denominators", []) if summary else []
    complete = bool(
        section
        and section.status in {"ok", "empty"}
        and not section.query_truncated
        and not section.query_error
        and any(item.get("coverage_complete") for item in denominators)
    )
    return section, summary_id, complete


def _read_scope_claims(
    candidate: dict[str, Any],
    pack: EvidencePack,
    answer: dict[str, Any],
    lead_packs: list[EvidencePack],
    budget: QueryBudget,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], bool, list[dict[str, Any]]]:
    references = {key: value for item in lead_packs for key, value in item.references.items()}
    references.update(pack.references)
    activity = _scope_activity(answer, candidate, references)
    model_answer = read_scope(
        candidate["entity_type"], candidate["entity"], activity, pack.prompt_text(), budget
    )
    raw_claims = model_answer.get("claims", [])
    invalid_citations = not isinstance(raw_claims, list)
    valid_claims: list[dict[str, Any]] = []
    for claim in raw_claims if isinstance(raw_claims, list) else []:
        if (
            not isinstance(claim, dict)
            or not isinstance(claim.get("text"), str)
            or not claim["text"].strip()
            or not isinstance(claim.get("row_ids"), list)
            or not claim["row_ids"]
            or any(row_id not in references for row_id in claim["row_ids"])
        ):
            invalid_citations = True
            continue
        valid_claims.append(claim)
    grounded, grounding = ground_claims({"claims": valid_claims}, references, budget)
    return model_answer, grounded, grounding, invalid_citations, activity


def _scope_activity(
    answer: dict[str, Any],
    candidate: dict[str, Any],
    references: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    malicious_ids = {
        item.get("id")
        for item in answer.get("explanations", [])
        if isinstance(item, dict) and item.get("assessment") == "malicious"
    }
    result = []
    for number, claim in enumerate(answer.get("claims", []), 1):
        if not isinstance(claim, dict):
            continue
        row_ids = [str(row_id) for row_id in claim.get("row_ids", []) if row_id in references]
        if not row_ids:
            continue
        related = bool(
            set(claim.get("explanation_ids", [])) & malicious_ids
            or claim.get("behavior_assessment") == "malicious"
        )
        is_candidate_claim = number in candidate["claim_numbers"]
        if related or is_candidate_claim:
            result.append(
                {
                    "claim_number": number,
                    "text": claim.get("text", ""),
                    "behavior_assessment": claim.get("behavior_assessment", "neutral"),
                    "malicious_activity": related,
                    "row_ids": row_ids,
                    "rows": [references[row_id]["row"] for row_id in row_ids],
                }
            )
    return result


def _scope_candidate(
    candidate: dict[str, Any],
    collector: EvidenceCollector,
    answer: dict[str, Any],
    lead_packs: list[EvidencePack],
    budget: QueryBudget,
) -> tuple[EvidencePack | None, dict[str, Any]]:
    prevalence = collector.scope_prevalence(
        candidate["entity_type"], candidate["entity"], candidate["source_model"]
    )
    if prevalence["status"] == "common":
        return None, {
            **_unknown_scope(candidate, "prevalence reached the common-entity threshold"),
            "status": "skipped_common",
            "prevalence": prevalence,
        }
    pack = collector.build_scope_pack(
        candidate["entity_type"], candidate["entity"], candidate["source_model"]
    )
    return pack, _scope_result(candidate, pack, prevalence, answer, lead_packs, budget)


def _run_scope_phase(
    index: str,
    start: float,
    end: float,
    answer: dict[str, Any],
    lead_packs: list[EvidencePack],
    budget: QueryBudget,
) -> dict[str, Any]:
    first_reference = (
        max(
            (int(row_id[1:]) for pack in lead_packs for row_id in pack.references),
            default=0,
        )
        + 1
    )
    collector = EvidenceCollector(index, start, end, budget, first_reference)
    candidates = _grounded_pivot_candidates(
        answer,
        lead_packs,
        str(lead_packs[0].entity_type),
        str(lead_packs[0].entity),
    )
    assessed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    packs: list[EvidencePack] = []
    notes: list[str] = []
    stopped = False
    omitted: list[dict[str, Any]] = []
    for number, candidate in enumerate(candidates):
        if len(packs) >= SCOPE_PIVOT_LIMIT:
            omitted = candidates[number:]
            break
        if stopped:
            assessed.append(_unknown_scope(candidate, "phase 2 budget was exhausted"))
            continue
        try:
            pack, result = _scope_candidate(candidate, collector, answer, lead_packs, budget)
            (assessed if pack else skipped).append(result)
            if pack:
                packs.append(pack)
        except Exception as exc:
            assessed.append(_unknown_scope(candidate, f"phase 2 stopped: {exc}"))
            notes.append(f"phase 2 stopped at candidate {number + 1}: {exc}")
            stopped = True
    for candidate in omitted:
        skipped.append(
            {
                **_unknown_scope(candidate, "candidate exceeded the four-pivot scope limit"),
                "status": "not_assessed_limit",
            }
        )
    return {
        "status": "partial"
        if stopped or omitted
        else "complete"
        if candidates
        else "no_candidates",
        "candidate_count": len(candidates),
        "pivot_limit": SCOPE_PIVOT_LIMIT,
        "pivots_attempted": len(packs),
        "affected_entities": assessed,
        "skipped_entities": skipped,
        "evidence_packs": [pack.public() for pack in packs],
        "notes": notes,
        "cost": budget.cost(),
    }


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
    benign_acceptance = _benign_gate(answer, packs) if proposed == "benign" else None
    decision_failures = (
        benign_acceptance["failures"] if benign_acceptance else _decision_failures(answer, packs)
    )
    verdict = (
        "benign"
        if benign_acceptance and benign_acceptance["passed"]
        else support["selected"]
        if not decision_failures
        else "needs-analyst"
    )
    controller_decision = dict(support)
    if benign_acceptance:
        controller_decision["passed"] = benign_acceptance["passed"]
        controller_decision["benign_acceptance"] = benign_acceptance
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
        "decision_gate": {"passed": not decision_failures, "failures": decision_failures},
        "benign_acceptance": benign_acceptance,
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
    """Decide the lead first, then spend an independent budget on scope."""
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
        result["phase_costs"] = {"phase1": phase1_budget.cost(), "phase2": None}
        return result
    except Exception as exc:
        result = _error_result("blocked", index, entity_type, entity, exc, packs, phase1_budget)
        result["phase_costs"] = {"phase1": phase1_budget.cost(), "phase2": None}
        return result
    report = _report(answer, issues, packs, index, entity_type, entity, start, end, phase1_budget)
    report["phase_costs"] = {"phase1": phase1_budget.cost(), "phase2": None}
    report["affected_entities"] = []
    report["phase2_evidence_packs"] = []
    if report["verdict"] != "malicious":
        report["scope_expansion"] = {
            "status": "not_run",
            "reason": "phase 1 did not produce a grounded malicious verdict",
        }
        return report

    settings = casefile_config()["investigation"]
    phase2_budget = QueryBudget(
        query_limit=int(settings.get("phase2_max_queries", 30)),
        wall_limit_seconds=float(settings.get("phase2_max_seconds", 600)),
    )
    try:
        scope = _run_scope_phase(index, start, end, answer, packs, phase2_budget)
    except Exception as exc:
        scope = {
            "status": "failed",
            "affected_entities": [],
            "skipped_entities": [],
            "evidence_packs": [],
            "notes": [f"phase 2 could not run: {type(exc).__name__}: {exc}"],
            "cost": phase2_budget.cost(),
        }
    report["scope_expansion"] = scope
    report["affected_entities"] = scope["affected_entities"]
    report["phase2_evidence_packs"] = scope["evidence_packs"]
    report["phase_costs"]["phase2"] = scope["cost"]
    return report
