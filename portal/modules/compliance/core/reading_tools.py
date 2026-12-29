"""The small, core-only tool surface available to an agentic reading.

The declarations and dispatcher live together so an advertised schema cannot
drift from the callable implementation.  Tool results carry the exact section
ids returned to the model; the reader uses those ids for its closure receipt.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

from portal.modules.compliance.core import (
    addressing,
    enumeration,
    graph_queries,
    reading_assembly,
)

MAX_CHARS = 6000


def _result(payload: dict[str, Any], section_ids: list[str] | None = None) -> dict[str, Any]:
    return {"payload": payload, "section_ids": list(dict.fromkeys(section_ids or []))}


def _bounded(value: Any, max_chars: int) -> Any:
    if isinstance(value, str) and len(value) > max_chars:
        return value[:max_chars] + f"\n[truncated: {len(value) - max_chars} characters omitted]"
    if isinstance(value, list):
        return [_bounded(item, max_chars) for item in value]
    if isinstance(value, dict):
        return {key: _bounded(item, max_chars) for key, item in value.items()}
    return value


def revision_status_note(repo: Any, revision_id: str, *, valid_at: str = "") -> str:
    """What the reader must know about this revision's standing, or an empty string."""
    if not revision_id:
        return ""
    from portal.modules.compliance.core.temporal import now_iso

    row = repo._conn.execute(
        """SELECT r.effective_date, r.inactive_date, r.logical_id, r.retrieved_at
           FROM document_revisions r WHERE r.revision_id = ?""",
        (revision_id,),
    ).fetchone()
    if row is None:
        return ""
    effective = str(row["effective_date"] or "")
    inactive = str(row["inactive_date"] or "")
    logical_id = str(row["logical_id"] or "")
    if valid_at:
        if effective or inactive:
            return ""
        captured = str(row["retrieved_at"] or "")[:10] or "an unrecorded date"
        return (
            f"undated: the store records no effective dates for this document; this text was "
            f"captured {captured} and is not confirmed as the text in force at {valid_at}"
        )
    today = now_iso()[:10]
    if effective and effective > today:
        return f"not yet in force (effective {effective})"
    if inactive and inactive <= today:
        from portal.modules.compliance.core.section_index import (
            _governing_revision_ids_for_document,
        )

        gov = _governing_revision_ids_for_document(repo, logical_id, valid_at=today)
        if revision_id not in gov:
            return f"retired (inactive from {inactive})"
    return ""


def no_governing_revision_payload(
    repo: Any, ref: str, *, valid_at: str = ""
) -> dict[str, Any] | None:
    from portal.modules.compliance.core.section_index import (
        _revisions_for_document,
        readable_revision_ids_for_document,
    )

    revisions = _revisions_for_document(repo, ref)
    if not revisions:
        return None
    _, note, revs = readable_revision_ids_for_document(repo, ref, valid_at=valid_at)
    if not note:
        return None
    return {
        "detail": note,
        "revisions": [
            {
                "revision_id": r["revision_id"],
                "effective_date": r.get("effective_date") or None,
                "inactive_date": r.get("inactive_date") or None,
                "version": r.get("version") or "",
            }
            for r in revs
        ],
    }


def in_force_at(
    resolved: dict[str, dict[str, Any]], valid_at: str
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """The resolved sections in force at ``valid_at``, and why the others are not.

    An address or an exact section id can resolve to a revision outside the date;
    a dated read refuses it rather than return it as the text of that day.
    """
    if not valid_at:
        return resolved, {}
    kept: dict[str, dict[str, Any]] = {}
    reasons: list[str] = []
    for section_id, entry in resolved.items():
        ok, reason = addressing.within_clocks(entry, valid_at, "")
        if ok:
            kept[section_id] = entry
        elif reason not in reasons:
            reasons.append(reason)
    if kept or not reasons:
        return kept, {}
    return {}, {"detail": f"no text in force at {valid_at}: " + "; ".join(reasons)}


def _resolve(repo: Any, ref: str, *, valid_at: str = "") -> dict[str, dict[str, Any]]:
    from portal.modules.compliance.core.section_index import resolve_sections

    resolved = resolve_sections(repo, [ref])
    return resolved or addressing.resolve_by_address(repo, ref, valid_at=valid_at)


def compliance_search(
    repo: Any,
    query: str,
    jurisdiction: str = "",
    requirement: str = "",
    top_k: int = 10,
) -> dict[str, Any]:
    """Find citable material across both corpora.

    This had grown a second implementation: retrieve an unscoped top-k, then
    drop the results that were not joined to ``requirement``. That is the
    keyhole the shared predicate exists to remove, rebuilt beside it — and
    because it filtered against the REGULATORY anchors, passing ``requirement=``
    also discarded every operator hit, in the one tool a bilateral reading uses
    to find the operator's side. It delegates now; there is one composition.
    """
    from portal.modules.compliance.core import search_service

    payload = search_service.search(
        repo,
        query,
        jurisdiction=jurisdiction,
        requirement=requirement,
        relations=",".join(enumeration.ALL_RELATIONS),
        top_k=top_k,
        max_chars=MAX_CHARS,
    )
    return _result(payload, [str(row.get("section_id", "")) for row in payload.get("results", [])])


def compliance_read(
    repo: Any, ref: str, neighbors: bool = False, valid_at: str = ""
) -> dict[str, Any]:
    resolved, outside = in_force_at(_resolve(repo, ref, valid_at=valid_at), valid_at)
    units: list[dict[str, Any]] = []
    for section_id, entry in sorted(resolved.items(), key=lambda item: item[1].get("ordinal", 0)):
        text, note = addressing.clip(entry.get("text", ""), MAX_CHARS)
        units.append(
            {**addressing.provenance(entry), "section_id": section_id, "text": text, **note}
        )
    payload: dict[str, Any] = {"ref": ref, "resolved": bool(units), "units": units}
    revision_id = next((str(u.get("revision_id") or "") for u in units), "")
    if revision_id:
        payload["revision_id"] = revision_id
        status = revision_status_note(repo, revision_id, valid_at=valid_at)
        if status:
            payload["revision_status"] = status
    if not units and valid_at:
        no_gov = no_governing_revision_payload(repo, ref, valid_at=valid_at)
        if no_gov:
            payload.update(no_gov)
        payload.update(outside)
    if neighbors and units:
        payload["neighbors"] = addressing.neighbors(repo, next(iter(resolved.values())), MAX_CHARS)
    return _result(payload, [str(unit["section_id"]) for unit in units])


def compliance_requirement(repo: Any, ref: str) -> dict[str, Any]:
    payload = reading_assembly.assemble(
        repo,
        ref,
        budget_tokens=12_000,
        include=[
            "requirement",
            "measures",
            "technical_basis",
            "rationale",
            "technical_rationale_document",
            "rsaw",
        ],
    )
    guidance = {
        str(component.get("component")): component
        for component in payload.get("components", [])
        if component.get("component")
    }
    names = ("measures", "technical_basis", "rationale", "technical_rationale_document", "rsaw")
    payload["guidance_trace"] = {
        "component_counts": {
            name: len(guidance.get(name, {}).get("sections", [])) for name in names
        },
        "component_section_ids": {
            name: [
                str(section.get("section_id"))
                for section in guidance.get(name, {}).get("sections", [])
                if section.get("section_id")
            ]
            for name in names
        },
        "estimated_tokens": {name: int(guidance.get(name, {}).get("tokens", 0)) for name in names},
        "omitted": [row for row in payload.get("omitted", []) if row.get("component") in names],
        "budget_tokens": payload.get("budget_tokens"),
    }
    ids = [
        str(section["section_id"])
        for component in payload.get("components", [])
        for section in component.get("sections", [])
    ]
    return _result(payload, ids)


def compliance_links(repo: Any, ref: str, direction: str = "both") -> dict[str, Any]:
    payload = graph_queries.links(repo, ref, direction)
    ids = [
        str(edge.get("dst_ref"))
        for edge in payload.get("edges", [])
        if str(edge.get("dst_ref", "")).startswith(("csection-", "isection-"))
    ]
    return _result(payload, ids)


def compliance_timeline(repo: Any, ref: str) -> dict[str, Any]:
    return _result(graph_queries.timeline(repo, ref), [])


def compliance_notes(repo: Any, subject_ref: str = "") -> dict[str, Any]:
    from portal.modules.compliance.core.notes import notes_for

    notes = notes_for(repo, subject_ref)
    return _result(
        {"subject_ref": subject_ref, "notes": notes}, [str(n["section_id"]) for n in notes]
    )


_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "compliance_search",
        "description": "Find citable regulatory or operator material.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "jurisdiction": {"type": "string"},
                "requirement": {"type": "string"},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["query"],
        },
    },
    {
        "name": "compliance_read",
        "description": "Read verbatim text at an address, with optional neighbours.",
        "parameters": {
            "type": "object",
            "properties": {
                "ref": {"type": "string"},
                "neighbors": {"type": "boolean"},
                "valid_at": {"type": "string"},
            },
            "required": ["ref"],
        },
    },
    {
        "name": "compliance_requirement",
        "description": (
            "Read the requirement with its Measures, Guidelines and Technical Basis, "
            "Technical Rationale, and Part-specific RSAW guidance."
        ),
        "parameters": {
            "type": "object",
            "properties": {"ref": {"type": "string"}},
            "required": ["ref"],
        },
    },
    {
        "name": "compliance_links",
        "description": "Follow requirement and operator links; proposals stay labelled.",
        "parameters": {
            "type": "object",
            "properties": {"ref": {"type": "string"}, "direction": {"type": "string"}},
            "required": ["ref"],
        },
    },
    {
        "name": "compliance_timeline",
        "description": "Inspect revision and effective/known-at timelines.",
        "parameters": {
            "type": "object",
            "properties": {"ref": {"type": "string"}},
            "required": ["ref"],
        },
    },
    {
        "name": "compliance_notes",
        "description": "Read operator notes for a subject.",
        "parameters": {"type": "object", "properties": {"subject_ref": {"type": "string"}}},
    },
]

TOOL_SCHEMAS = [
    {"type": "function", "function": {**declaration, "parameters": declaration["parameters"]}}
    for declaration in _DECLARATIONS
]
_FUNCTIONS: dict[str, Callable[..., dict[str, Any]]] = {
    "compliance_search": compliance_search,
    "compliance_read": compliance_read,
    "compliance_requirement": compliance_requirement,
    "compliance_links": compliance_links,
    "compliance_timeline": compliance_timeline,
    "compliance_notes": compliance_notes,
}


def dispatch(
    repo: Any, name: str, arguments: dict[str, Any] | None = None, *, max_chars: int = MAX_CHARS
) -> dict[str, Any]:
    """Dispatch one model call without allowing a bad call to kill the loop."""
    fn = _FUNCTIONS.get(name)
    if fn is None:
        return {"payload": {"error": f"unknown tool: {name}"}, "section_ids": [], "error": True}
    args = dict(arguments or {})
    try:
        signature = inspect.signature(fn)
        missing = [
            parameter.name
            for parameter in list(signature.parameters.values())[1:]
            if parameter.default is inspect.Parameter.empty and parameter.name not in args
        ]
        if missing:
            return {
                "payload": {"error": f"missing required argument(s): {', '.join(missing)}"},
                "section_ids": [],
                "error": True,
            }
        result = fn(repo, **args)
        result["payload"] = _bounded(result.get("payload", {}), max_chars)
        result["truncation"] = {"max_chars": max_chars, "stated": True}
        return result
    except Exception as exc:  # noqa: BLE001 - a malformed model call is recoverable
        return {
            "payload": {"error": f"tool {name} failed: {exc}"},
            "section_ids": [],
            "error": True,
        }


__all__ = ["TOOL_SCHEMAS", "dispatch"]
