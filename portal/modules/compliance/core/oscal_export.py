"""OSCAL 1.2.3 export of persisted assessment results and approved mappings; derived, deterministic."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

OSCAL_VERSION = "1.2.3"
#: Fixed namespace for every exported UUID — the document identity, not a run.
EXPORT_NAMESPACE = uuid.UUID("5f3c7f2e-9b6a-5c41-8f0d-2b3a4c5d6e7f")
PORTAL_PROP_NS = "urn:portal5:compliance:oscal"
REGISTER_SOURCE = "urn:portal5:compliance:requirement-register"

__all__ = [
    "OSCAL_VERSION",
    "REGISTER_SOURCE",
    "assessment_plan",
    "assessment_results",
    "component_definition",
]


def _uuid(name: str) -> str:
    return str(uuid.uuid5(EXPORT_NAMESPACE, name))


def _ncname(value: str) -> str:
    """A requirement ref as an OSCAL token (NCName): no spaces, no leading digit."""
    token = re.sub(r"[^\w.\-]", "_", str(value or "").strip()) or "_"
    return token if token[0].isalpha() or token[0] == "_" else "_" + token


def _utc(value: str) -> str:
    """An ISO stamp normalised to UTC with an explicit offset, or ``""``."""
    try:
        moment = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _epoch_utc(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds") if seconds > 0 else ""


def _prop(name: str, value: Any) -> dict[str, str]:
    return {"name": name, "ns": PORTAL_PROP_NS, "value": str(value).strip()}


def _prop_list(pairs: list[tuple[str, Any]]) -> list[dict[str, str]]:
    """Properties with an empty value are omitted: OSCAL requires a non-empty value."""
    return [_prop(name, value) for name, value in pairs if str(value or "").strip()]


def _metadata(
    title: str, last_modified: str, version: str, props: list[dict[str, str]]
) -> dict[str, Any]:
    return {
        "title": title,
        "last-modified": last_modified,
        "version": version,
        "oscal-version": OSCAL_VERSION,
        "props": props,
    }


# ── assessment results ──────────────────────────────────────────────────────


def assessment_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """One OSCAL assessment-plan document that imports a real System Security Plan.

    ``plan`` is a persisted repository record (``plan_id``, ``plan_href``,
    ``ssp_href``, ``title``, ``created_at``). The ``import-ssp.href`` names the
    real SSP the plan assesses and must resolve to an actual SSP document -- it
    is never invented here.
    """
    plan_id = str(plan["plan_id"])
    ssp_href = str(plan["ssp_href"])
    title = str(plan.get("title") or "Portal 5 compliance assessment plan")
    last_modified = str(plan.get("created_at") or "")
    props = [
        _prop("export-source", "portal5-compliance"),
        _prop("plan-id", plan_id),
    ]
    document = {
        "uuid": _uuid("assessment-plan:" + plan_id),
        "metadata": _metadata(title, last_modified, "1", props),
        "import-ssp": {
            "href": ssp_href,
            "remarks": (
                "The system security plan this assessment plan imports; its href "
                "must resolve to the assessed system's SSP."
            ),
        },
    }
    return {"assessment-plan": document}


def assessment_results(
    records: list[dict[str, Any]],
    *,
    source: str,
    assessment_plan_href: str = "",
    max_evidence_chars: int = 4000,
) -> dict[str, Any]:
    """One assessment-results document over ``{"result": dict, "created_at": ISO}`` records."""
    if not records:
        raise ValueError("no assessment records to export")
    results = [_result(record, max_evidence_chars) for record in records]
    results.sort(key=lambda r: (r["title"], r["uuid"]))
    version = str((records[0].get("result") or {}).get("engine_version") or "1")
    import_ap_href = assessment_plan_href or source
    if assessment_plan_href:
        ap_remarks = (
            "This reference resolves to the persisted Portal 5 assessment plan "
            + import_ap_href
            + "; the plan imports the assessed system's system security plan."
        )
    else:
        ap_remarks = (
            "Portal records no separate OSCAL assessment plan; this reference "
            "identifies the persisted assessment or run the results came from."
        )
    document = {
        "uuid": _uuid("assessment-results:" + source),
        "metadata": _metadata(
            "Portal 5 compliance assessment results",
            max(r["start"] for r in results),
            version,
            [_prop("export-source", "portal5-compliance")],
        ),
        "import-ap": {
            "href": import_ap_href,
            "remarks": ap_remarks,
        },
        "results": results,
    }
    return {"assessment-results": document}


def _result(record: dict[str, Any], max_evidence_chars: int) -> dict[str, Any]:
    result = record.get("result") or {}
    assessment_id = str(result.get("assessment_id", ""))
    requirement = str(result.get("requirement_id", ""))
    start = _utc(str(record.get("created_at", "")))
    if not assessment_id or not requirement or not start:
        raise ValueError(
            f"assessment record {assessment_id or '?'} has no id, requirement or timestamp"
        )
    coverage = str(result.get("documentary_coverage", "UNRESOLVED"))
    observations = _observations(result, assessment_id, start, max_evidence_chars)
    out: dict[str, Any] = {
        "uuid": _uuid("assessment-result:" + assessment_id),
        "title": requirement,
        "description": _summary(result, coverage),
        "start": start,
        "props": _prop_list(
            [
                ("assessment-id", assessment_id),
                ("requirement-id", requirement),
                ("documentary-coverage", coverage),
                ("applicability", result.get("applicability", "")),
                ("engine-version", result.get("engine_version", "")),
                ("input-fingerprint", result.get("input_fingerprint", "")),
            ]
        ),
        "reviewed-controls": {
            "control-selections": [
                {
                    "props": [_prop("requirement-id", requirement)],
                    "include-controls": [{"control-id": _ncname(requirement)}],
                }
            ]
        },
    }
    if observations:
        out["observations"] = observations
    finding = _finding(result, assessment_id, requirement, coverage, observations)
    if finding:
        out["findings"] = [finding]
    return out


def _summary(result: dict[str, Any], coverage: str) -> str:
    if coverage == "UNRESOLVED":
        return (
            "Portal did not reach a documentary-coverage judgment for this Part "
            f"({result.get('unresolved_code', '')}). No finding is exported."
        )
    return (
        f"Portal judged documentary coverage {coverage} for this Part: "
        f"{len(result.get('covered') or [])} covered commitment(s), "
        f"{len(result.get('gaps') or [])} documented shortfall(s), "
        f"{len(result.get('uncertainties') or [])} uncertainty(ies). "
        "Documentary coverage only; this is not an implementation or certification claim."
    )


def _observations(
    result: dict[str, Any], assessment_id: str, start: str, max_evidence_chars: int
) -> list[dict[str, Any]]:
    slices = {
        str(item.get("slice_id", "")): item
        for item in result.get("selected_source_slices") or []
        if isinstance(item, dict)
    }
    rows: list[tuple[str, str, str, list[str], list[dict[str, str]]]] = []
    for index, item in enumerate(result.get("covered") or []):
        ids = list(item.get("governing_slice_ids") or []) + list(
            item.get("internal_slice_ids") or []
        )
        rows.append(
            (
                f"covered:{index}",
                "Covered commitment",
                str(item.get("commitment", "")),
                ids,
                [_prop("coverage", "covered")],
            )
        )
    for index, item in enumerate(result.get("gaps") or []):
        ids = list(item.get("governing_slice_ids") or []) + list(
            item.get("internal_counterevidence_slice_ids") or []
        )
        props = _prop_list(
            [
                ("coverage", "gap"),
                ("gap-kind", item.get("kind", "")),
                ("gap-id", item.get("gap_id", "")),
                ("boundary-proof-id", item.get("boundary_proof_id", "")),
            ]
        )
        rows.append(
            (
                f"gap:{index}",
                f"Documentary gap ({item.get('kind', '')})",
                str(item.get("missing_commitment", "")),
                ids,
                props,
            )
        )
    for index, item in enumerate(result.get("uncertainties") or []):
        props = _prop_list([("coverage", "uncertainty"), ("code", item.get("code", ""))])
        rows.append(
            (
                f"uncertainty:{index}",
                "Uncertainty",
                str(item.get("reason", "")),
                list(item.get("source_slice_ids") or []),
                props,
            )
        )
    return [_observation(assessment_id, start, *row, slices, max_evidence_chars) for row in rows]


def _observation(
    assessment_id: str,
    start: str,
    key: str,
    title: str,
    description: str,
    slice_ids: list[str],
    props: list[dict[str, str]],
    slices: dict[str, dict[str, Any]],
    max_evidence_chars: int,
) -> dict[str, Any]:
    observation: dict[str, Any] = {
        "uuid": _uuid(f"observation:{assessment_id}:{key}"),
        "title": title,
        "description": description or "(no commitment text recorded)",
        "props": props,
        "methods": ["EXAMINE"],
        "collected": start,
    }
    evidence = _evidence(slice_ids, slices, max_evidence_chars)
    if evidence:
        observation["relevant-evidence"] = evidence
    return observation


def _evidence(
    slice_ids: list[str], slices: dict[str, dict[str, Any]], max_chars: int
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for slice_id in slice_ids:
        item = slices.get(str(slice_id))
        if not item:
            continue
        text = str(item.get("text", ""))
        props = [_prop("slice-id", slice_id)]
        if item.get("ref"):
            props.append(_prop("ref", str(item["ref"])))
        if item.get("locator"):
            props.append(_prop("locator", str(item["locator"])))
        description = text
        if max_chars > 0 and len(text) > max_chars:
            description = text[:max_chars]
            props.append(_prop("evidence-truncated", "true"))
            props.append(_prop("evidence-total-chars", len(text)))
        out.append({"description": description or str(item.get("ref") or slice_id), "props": props})
    return out


def _finding(
    result: dict[str, Any],
    assessment_id: str,
    requirement: str,
    coverage: str,
    observations: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if coverage not in ("FULL", "PARTIAL", "NONE"):
        return None
    satisfied = coverage == "FULL"
    reason = {"FULL": "pass", "PARTIAL": "other", "NONE": "fail"}[coverage]
    finding: dict[str, Any] = {
        "uuid": _uuid("finding:" + assessment_id),
        "title": f"{requirement} — documentary coverage {coverage}",
        "description": _summary(result, coverage),
        "props": [
            _prop("assessment-id", assessment_id),
            _prop("documentary-coverage", coverage),
            _prop("review-required", "true" if result.get("review_required") else "false"),
        ],
        "target": {
            "type": "statement-id",
            "target-id": _ncname(requirement),
            "title": requirement,
            "description": f"Portal documentary coverage: {coverage}.",
            "props": [_prop("requirement-id", requirement)],
            "status": {
                "state": "satisfied" if satisfied else "not-satisfied",
                "reason": reason,
            },
        },
    }
    if result.get("review_required") and result.get("review_reason"):
        finding["props"].append(_prop("review-reason", str(result["review_reason"])))
    if observations:
        finding["related-observations"] = [{"observation-uuid": o["uuid"]} for o in observations]
    return finding


# ── approved mappings ───────────────────────────────────────────────────────


def component_definition(mappings: list[Any]) -> dict[str, Any]:
    """One component-definition over the SME-approved mappings, a component per document."""
    rows = [m for m in mappings if getattr(m, "is_approved", False)]
    if not rows:
        raise ValueError("no approved mappings to export")
    by_document: dict[str, list[Any]] = {}
    for row in rows:
        by_document.setdefault(str(row.internal_document_id), []).append(row)
    components = [_component(doc, by_document[doc]) for doc in sorted(by_document)]
    document = {
        "uuid": _uuid("component-definition:" + _digest(rows)),
        "metadata": _metadata(
            "Portal 5 SME-approved compliance mappings",
            _latest(rows),
            _digest(rows),
            [_prop("export-source", "portal5-compliance")],
        ),
        "components": components,
    }
    return {"component-definition": document}


def _component(document_id: str, rows: list[Any]) -> dict[str, Any]:
    ordered = sorted(rows, key=lambda m: (m.requirement_id, m.section_id, m.id))
    return {
        "uuid": _uuid("component:" + document_id),
        "type": "policy",
        "title": document_id,
        "description": f"SME-approved Portal 5 control mappings for operator document {document_id}.",
        "control-implementations": [
            {
                "uuid": _uuid("control-implementation:" + document_id),
                "source": REGISTER_SOURCE,
                "description": "NERC CIP requirement register maintained by Portal 5.",
                "implemented-requirements": [_implemented_requirement(m) for m in ordered],
            }
        ],
    }


def _implemented_requirement(mapping: Any) -> dict[str, Any]:
    requirement = str(mapping.requirement_id)
    where = _where(mapping)
    props = _prop_list(
        [
            ("mapping-id", mapping.id),
            ("requirement-id", requirement),
            ("document-id", mapping.internal_document_id),
            ("relationship", mapping.relationship),
            ("coverage", mapping.coverage),
            ("approved-by", mapping.approved_by),
            ("source", mapping.source),
        ]
    )
    for name, value in _optional_mapping_props(mapping):
        if str(value or "").strip():
            props.append(_prop(name, value))
    return {
        "uuid": _uuid("implemented-requirement:" + str(mapping.id)),
        "control-id": _ncname(requirement),
        "description": (
            f"{where} {mapping.relationship} {requirement} (coverage {mapping.coverage})."
        ),
        "props": props,
        "remarks": f"SME-approved in Portal 5 on {mapping.approved_date or 'an unrecorded date'}.",
    }


def _where(mapping: Any) -> str:
    section = str(getattr(mapping, "section_id", "") or "")
    return f"Section {section}" if section else "The document"


def _optional_mapping_props(mapping: Any) -> list[tuple[str, Any]]:
    pairs = [
        ("section-id", mapping.section_id),
        ("approved-date", mapping.approved_date),
        ("proposed-coverage", mapping.proposed_coverage),
        ("valid-from", mapping.valid_from),
        ("valid-to", mapping.valid_to),
    ]
    if mapping.confidence:
        pairs.append(("confidence", f"{mapping.confidence:.3f}"))
    return pairs


def _latest(rows: list[Any]) -> str:
    stamps = [_epoch_utc(float(m.recorded_at or 0.0)) for m in rows]
    stamps = [s for s in stamps if s]
    if not stamps:
        raise ValueError("approved mappings carry no recorded timestamp")
    return max(stamps)


def _digest(rows: list[Any]) -> str:
    canonical = [
        [
            m.id,
            m.requirement_id,
            m.internal_document_id,
            m.section_id,
            m.relationship,
            m.coverage,
            m.proposed_coverage,
            m.approved_by,
            m.approved_date,
            m.valid_from,
            m.valid_to,
            f"{m.confidence:.6f}",
        ]
        for m in sorted(rows, key=lambda m: m.id)
    ]
    blob = json.dumps(canonical, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]
