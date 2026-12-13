"""Single-pass multi-axis security investigation with deterministic effect checks."""

from __future__ import annotations

import re
from typing import Any

from .evidence import BudgetReachedError, EvidenceCollector, EvidencePack, QueryBudget
from .reader import citation_failures, read_pack, reader_diagnostics, verify_indicators

_ACTIVITIES = {
    "malicious_activity",
    "suspicious_activity",
    "benign_activity",
    "insufficient_evidence",
}
_COMPROMISE = {
    "confirmed",
    "likely",
    "attempted_or_unconfirmed",
    "none",
    "insufficient",
}
_PROCESS_FIELDS = re.compile(r"(?i)(?:process|image|command|cmdline|executable|^exe$|proctitle)")
_EXECUTION = re.compile(
    r"(?i)(?:process[_ ]?(?:create|start)|processcreate|execve|event(?:id|code)[=: ]+(?:1|4688))"
)
_CREDENTIAL_READ = re.compile(
    r"(?i)\b(?:cat|type|more|less|head|tail|Get-Content|gc|copy|cp)\b.{0,120}"
    r"(?:/etc/(?:shadow|passwd)|\\(?:Windows\\System32\\config\\)?(?:SAM|SECURITY)|"
    r"NTDS\.dit|id_rsa|credentials?)"
)
_FILE_WRITE = re.compile(
    r"(?i)(?:>>?\s*\S|\b(?:Set-Content|Out-File|Add-Content|tee|copy|cp|mv)\b)"
)
_PERSISTENCE = re.compile(
    r"(?i)(?:\\CurrentVersion\\Run(?:Once)?|root\\subscription|"
    r"scheduled.?task|taskname|service.{0,30}(?:install|create)|servicename|"
    r"wmi.{0,30}(?:consumer|binding)|consumer(?:name)?|binding(?:name)?)"
)


def _pack_text(packs: list[EvidencePack]) -> str:
    return "\n\n".join(pack.prompt_text() for pack in packs)


def _references(packs: list[EvidencePack]) -> dict[str, dict[str, Any]]:
    return {row_id: ref for pack in packs for row_id, ref in pack.references.items()}


def _cited_row_ids(answer: dict[str, Any]) -> set[str]:
    raw_indicators = answer.get("indicators_and_techniques", [])
    raw_pivots = answer.get("scope_and_pivots", [])
    row_ids = {
        str(item["source_row_id"])
        for item in (raw_indicators if isinstance(raw_indicators, list) else [])
        if isinstance(item, dict) and item.get("source_row_id")
    }
    for item in raw_pivots if isinstance(raw_pivots, list) else []:
        if isinstance(item, dict) and isinstance(item.get("row_ids"), list):
            row_ids.update(str(row_id) for row_id in item["row_ids"])
    return row_ids


def _rows_text(row: dict[str, Any], decoded: str = "") -> tuple[str, dict[str, str]]:
    fields = {str(key): str(value) for key, value in row.items() if value is not None}
    text = "\n".join(f"{key}={value}" for key, value in fields.items())
    if decoded:
        text += "\n" + decoded
    return text, fields


def _row_has_successful_principal(fields: dict[str, str]) -> bool:
    status_ok = False
    principal = False
    for key, value in fields.items():
        field = re.sub(r"[^a-z]", "", key.casefold())
        clean = value.strip().casefold()
        if field.endswith(("result", "status", "outcome", "success", "action", "response")):
            status_ok |= clean in {
                "success",
                "succeeded",
                "successful",
                "true",
                "allowed",
                "200",
                "201",
            }
        if field.endswith(("errorcode", "returncode", "statuscode")):
            status_ok |= clean in {"0", "0x0", "none", "null"}
        if field.endswith(
            ("principal", "principalid", "user", "username", "account", "accountname", "identity")
        ):
            principal |= bool(value.strip())
    return status_ok and principal


def _row_shows_effect(
    row: dict[str, Any], decoded: str = "", process_create: bool = False
) -> str | None:
    text, fields = _rows_text(row, decoded)
    lower = text.casefold()
    field_names = " ".join(fields)
    if _row_has_successful_principal(fields):
        return "successful_auth_or_api_with_principal"
    if (process_create or _EXECUTION.search(lower)) and _PROCESS_FIELDS.search(field_names):
        command = (
            " ".join(
                value
                for key, value in fields.items()
                if _PROCESS_FIELDS.search(key) and not re.search(r"(?i)parent", key)
            )
            + " "
            + decoded
        )
        if _CREDENTIAL_READ.search(command):
            return "credential_file_read"
        if _FILE_WRITE.search(command):
            return "file_write"
        if command.strip():
            return "process_create_execution"
    event = " ".join(
        f"{key}={value}"
        for key, value in fields.items()
        if re.search(r"(?i)(?:eventid|eventcode|action|operation|recordtype|eventtype)", key)
    )
    object_fields = " ".join(
        f"{key}={value}"
        for key, value in fields.items()
        if re.search(r"(?i)(?:task|service|consumer|binding|registry|object|target|path|key)", key)
    )
    created = bool(
        re.search(r"(?i)(?:create|created|install|installed|new|4698|7045|eventid=12)", event)
    )
    if created and _PERSISTENCE.search(object_fields):
        return "persistence_object_created"
    operation = " ".join(
        value
        for key, value in fields.items()
        if re.search(r"(?i)(?:action|operation|eventtype|eventid|eventcode|accesses?)", key)
    )
    target = " ".join(
        value for key, value in fields.items() if re.search(r"(?i)(?:file|path|target)", key)
    )
    if re.search(r"(?i)(?:write|create|created|modified|\b11\b)", operation) and target:
        return "file_write"
    return None


def effect_predicate(
    answer: dict[str, Any],
    references: dict[str, dict[str, Any]],
    entity_type: str | None = None,
    entity: str | None = None,
) -> dict[str, Any]:
    """Require a cited lead row to show a concrete effect in event cells."""
    checked: list[str] = []
    derived_parents = (
        {
            str(item.get("source_row_id"))
            for item in answer.get("indicators_and_techniques", [])
            if isinstance(item, dict) and item.get("derived") and item.get("source_row_id")
        }
        if isinstance(answer.get("indicators_and_techniques", []), list)
        else set()
    )
    for row_id in sorted(_cited_row_ids(answer)):
        reference = references.get(row_id)
        if not isinstance(reference, dict):
            continue
        if entity_type and reference.get("entity_type") != entity_type:
            continue
        if entity and str(reference.get("entity", "")).casefold() != entity.casefold():
            continue
        row = reference.get("row")
        if not isinstance(row, dict) or row.get("_casefile_summary"):
            continue
        if row_id in derived_parents and not row.get("derived"):
            child = references.get(f"{row_id}.dec")
            if isinstance(child, dict) and isinstance(child.get("row"), dict):
                reference = child
                row = child["row"]
                checked.append(f"{row_id}.dec")
        checked.append(row_id)
        decoded = ""
        source = reference
        if row.get("derived"):
            parent_id = str(row.get("parent_row_id", ""))
            parent = references.get(parent_id)
            if not parent or not isinstance(parent.get("row"), dict):
                continue
            decoded = str(row.get("decoded_text", ""))
            row = parent["row"]
            source = parent
            checked.append(parent_id)
        if (
            source.get("section") != "Endpoint.Processes evidence"
            and not str(source.get("section", "")).startswith("Raw lead sample:")
            and not str(source.get("section", "")).endswith(" evidence")
        ):
            continue
        process_create = str(source.get("section", "")) == "Endpoint.Processes evidence"
        effect = _row_shows_effect(row, decoded, process_create)
        if effect:
            return {"passed": True, "effect": effect, "row_ids": sorted(set(checked))}
    return {"passed": False, "effect": None, "row_ids": sorted(set(checked))}


def _likely_supported(answer: dict[str, Any], references: dict[str, dict[str, Any]]) -> bool:
    by_value: dict[str, set[str]] = {}
    items = answer.get("indicators_and_techniques", [])
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        row_id = str(item.get("source_row_id", ""))
        reference = references.get(row_id, {})
        row = reference.get("row", {})
        if isinstance(row, dict) and row.get("derived"):
            parent = references.get(str(row.get("parent_row_id", "")), {})
            row = parent.get("row", {})
        if isinstance(row, dict) and row.get("sourcetype"):
            by_value.setdefault(str(item.get("value", "")).casefold(), set()).add(
                str(row["sourcetype"])
            )
    return any(len(types) >= 2 for value, types in by_value.items() if value)


def _assess(
    answer: dict[str, Any],
    references: dict[str, dict[str, Any]],
    entity_type: str,
    entity: str,
) -> tuple[str, str, dict[str, Any], list[str]]:
    activity = str(answer.get("activity_assessment", "insufficient_evidence"))
    if activity not in _ACTIVITIES:
        activity = "insufficient_evidence"
    compromise = str(answer.get("compromise_assessment", "insufficient"))
    if compromise not in _COMPROMISE:
        compromise = "insufficient"
    effect = effect_predicate(answer, references, entity_type, entity)
    failures: list[str] = []
    if activity == "insufficient_evidence":
        compromise = "insufficient"
    elif activity == "benign_activity":
        compromise = "none"
    elif compromise == "none":
        compromise = "attempted_or_unconfirmed"
    elif compromise == "confirmed" and not effect["passed"]:
        compromise = "attempted_or_unconfirmed"
        failures.append(
            "confirmed was downgraded because cited cells did not show a qualifying effect"
        )
    elif compromise == "likely" and not _likely_supported(answer, references):
        compromise = "attempted_or_unconfirmed"
        failures.append(
            "likely was downgraded because two lead sourcetypes did not cite the same action"
        )
    return activity, compromise, effect, failures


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
        **reader_diagnostics(budget),
    }


def _report(
    answer: dict[str, Any],
    packs: list[EvidencePack],
    index: str,
    entity_type: str,
    entity: str,
    start: float,
    end: float,
    budget: QueryBudget,
) -> dict[str, Any]:
    references = _references(packs)
    indicators, indicator_failures = verify_indicators(answer, references)
    grounded_answer = dict(answer)
    grounded_answer["indicators_and_techniques"] = indicators
    failures = citation_failures(grounded_answer, references)
    failures.extend(indicator_failures)
    activity, compromise, effect, decision_notes = _assess(
        grounded_answer, references, entity_type, entity
    )
    text = _pack_text(packs)
    pack_size = {"characters": len(text), "tokens_estimate": max(1, (len(text) + 3) // 4)}
    return {
        "status": "complete" if not failures else "citation_gate_failed",
        "index": index,
        "window": {"start": start, "end": end},
        "entity": {"type": entity_type, "value": entity},
        "activity_assessment": activity,
        "proposed_activity_assessment": answer.get("activity_assessment"),
        "compromise_assessment": compromise,
        "proposed_compromise_assessment": answer.get("compromise_assessment"),
        "indicators_and_techniques": indicators,
        "scope_and_pivots": answer.get("scope_and_pivots", []),
        "citation_gate": {"passed": not failures, "failures": failures},
        "effect_predicate": effect,
        "decision_gate": {"passed": not decision_notes, "failures": decision_notes},
        "missing_evidence": answer.get("missing_evidence", []),
        "evidence_packs": [pack.public() for pack in packs],
        "pack_size": pack_size,
        "cost": budget.cost(),
        **reader_diagnostics(budget),
        "within_soft_targets": budget.queries <= 20 and budget.elapsed <= 600,
        "scope_command": {
            "available": activity in {"malicious_activity", "suspicious_activity"} and not failures,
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
    """Build one bounded evidence pack and request one multi-axis judgement."""
    budget = QueryBudget()
    collector = EvidenceCollector(index, start, end, budget)
    packs: list[EvidencePack] = []
    try:
        packs.append(collector.build_pack(entity_type, entity, seed))
        answer = read_pack(_pack_text(packs), seed, budget)
    except BudgetReachedError as exc:
        return _error_result("partial", index, entity_type, entity, exc, packs, budget)
    except Exception as exc:
        return _error_result("blocked", index, entity_type, entity, exc, packs, budget)
    return _report(answer, packs, index, entity_type, entity, start, end, budget)
