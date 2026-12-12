"""Measured per-document reader for curated NERC CIP requirements."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

from portal.modules.compliance.core import curated_corpus
from portal.modules.compliance.core.reading_transport import chat

_WORKSPACE = "compliance-mapping"
_EXTRACT_SYSTEM = (
    "You read ONE organizational document for a compliance question. Copy, verbatim, every passage of THIS document "
    "that bears on the standard requirement given (duties, scope, roles, cadence, records), including this document's "
    "own title line and any stated purpose or requirement mapping when present. Prefix each with its section number. "
    "If nothing in this document bears on it, reply exactly NONE. Do not judge compliance."
)
_ANSWER_SYSTEM = (
    "You are a NERC CIP compliance analyst. Answer only from the STANDARD and OPERATOR DOCUMENTS given. "
    "Quote the exact standard text and the exact operator text you rely on, naming the document and section. "
    "Before concluding COVERED, show each material condition of the requirement against operative text — who, what, "
    "when or trigger, scope — and name every equivalence you assume between documents; a condition without operative "
    "text supporting it means PARTIAL or GAP, and you say which condition. "
    "Name a document as implementing a requirement only with a quote from that document; a title is not evidence. "
    "End with one line 'CONCLUSION: <COVERED|PARTIAL|GAP|INSUFFICIENT_EVIDENCE|CONFLICT|N/A-explanatory>'. "
    "Measures are examples of evidence, not requirements. If the documents do not settle it, say so."
)


def _selected_ids(repo: Any, ref: str) -> list[tuple[str, str | None]]:
    family_match = re.match(r"(CIP-\d{3})", ref.strip())
    if family_match is None:
        return []
    family = family_match.group(1)
    current = {
        str(logical_id): str(revision_id)
        for logical_id, revision_id in repo._conn.execute(
            "SELECT logical_id, revision_id FROM document_revisions WHERE recorded_to IS NULL"
        )
    }
    scopes = [
        (str(logical_id), json.loads(standards_json))
        for logical_id, standards_json in repo._conn.execute(
            "SELECT logical_id, standards_json FROM document_scope"
        )
    ]
    return [
        (logical_id, current.get(logical_id))
        for logical_id, standards in scopes
        if any(scope.get("standard") == family for scope in standards)
        or "Cyber Security Policy" in logical_id
    ]


def select_documents(repo: Any, ref: str) -> list[dict[str, Any]]:
    """Return the measured selector's current documents and their full text."""
    selected: list[dict[str, Any]] = []
    for logical_id, revision_id in _selected_ids(repo, ref):
        title_row = repo._conn.execute(
            "SELECT title FROM source_documents WHERE logical_id = ?", (logical_id,)
        ).fetchone()
        text_row = (
            repo._conn.execute(
                "SELECT full_text FROM document_texts WHERE revision_id = ?", (revision_id,)
            ).fetchone()
            if revision_id
            else None
        )
        full_text = str(text_row[0] or "") if text_row else ""
        selected.append(
            {
                "logical_id": logical_id,
                "title": str(title_row[0] or logical_id) if title_row else logical_id,
                "revision_id": revision_id,
                "characters": len(full_text),
                "full_text_available": text_row is not None,
                "full_text": full_text,
            }
        )
    return selected


def _reply_state(content: str, receipt: dict[str, Any]) -> str:
    if receipt.get("error") or receipt.get("stop_reason") == "stream_error_notice":
        return "transport_error"
    if receipt["length_stop"]:
        return "length_stop"
    if not content.strip():
        return "empty_reply"
    if content.strip().upper() == "NONE":
        return "none"
    return "passages"


def _call_attempt(system: str, user: str, budget: int, stage: str) -> tuple[str, dict[str, Any]]:
    started = time.perf_counter()
    try:
        result = chat(
            _WORKSPACE,
            system,
            user,
            budget=budget,
            fmt=None,
            think=False,
            temperature=0.0,
            timeout=1800,
        )
    except Exception as exc:  # noqa: BLE001 - preserve failed-call receipts
        return "", {
            "stage": stage,
            "workspace": _WORKSPACE,
            "budget": budget,
            "error": str(exc),
            "finish_reason": None,
            "stop_reason": "transport_error",
            "length_stop": False,
            "empty_reply": True,
            "tokens": {"prompt": None, "completion": None, "usage": None},
            "wall_seconds": round(time.perf_counter() - started, 3),
            "prompt_chars": len(user),
        }
    content = result.content
    finish_reason = str(result.get("finish_reason") or "")
    stop_reason = str(result.get("stop_reason") or "")
    usage = result.get("usage") or {}
    prompt_tokens = result.get("prompt_eval_count")
    completion_tokens = result.get("eval_count")
    if isinstance(usage, dict):
        prompt_tokens = prompt_tokens if prompt_tokens is not None else usage.get("prompt_tokens")
        completion_tokens = (
            completion_tokens if completion_tokens is not None else usage.get("completion_tokens")
        )
    receipt = {
        "stage": stage,
        "workspace": _WORKSPACE,
        "budget": budget,
        "finish_reason": finish_reason or None,
        "stop_reason": stop_reason or None,
        "length_stop": finish_reason.casefold() == "length" or "length" in stop_reason.casefold(),
        "empty_reply": not content.strip(),
        "tokens": {
            "prompt": prompt_tokens,
            "completion": completion_tokens,
            "usage": usage,
        },
        "wall_seconds": round(float(result.get("elapsed") or 0), 3),
        "prompt_chars": len(user),
    }
    return content, receipt


def _call(system: str, user: str, budget: int, stage: str) -> tuple[str, dict[str, Any]]:
    content, receipt = _call_attempt(system, user, budget, stage)
    receipt["attempt"] = 1
    attempts = [receipt.copy()]
    if not receipt.get("error") and (receipt["length_stop"] or receipt["empty_reply"]):
        retry_budget = budget * 5 // 2
        content, retry_receipt = _call_attempt(system, user, retry_budget, stage)
        retry_receipt["attempt"] = 2
        attempts.append(retry_receipt.copy())
        retry_receipt["attempts"] = attempts
        return content, retry_receipt
    receipt["attempts"] = attempts
    return content, receipt


def _standard_text(node: dict[str, Any]) -> str:
    pieces = [node.get("lead_in_text"), node.get("verbatim_text")]
    systems = node.get("applicable_systems")
    if systems:
        pieces.append("Applicable systems: " + str(systems))
    return "\n".join(str(piece) for piece in pieces if piece)


def _report_document_progress(
    report_progress: Callable[[float, float, str], None],
    index: int,
    document: dict[str, Any],
    selected: list[dict[str, Any]],
) -> None:
    selected_count = len(selected)
    report_progress(
        index, selected_count + 1, f"read {index} of {selected_count}: {document['title']}"
    )


def _report_answer_progress(
    report_progress: Callable[[float, float, str], None], selected_count: int
) -> None:
    total = selected_count + 1
    report_progress(total, total, f"all {selected_count} selected documents read; preparing answer")


def _answer_input(
    question: str, ref: str, standard: str, selected: list[dict[str, Any]], passages: list[str]
) -> str:
    metadata = "\n".join(
        f"- {doc['logical_id']}: title {doc['title']!r}, revision {doc['revision_id'] or 'unknown'}"
        for doc in selected
    )
    return (
        f"QUESTION: {question}\n\nSTANDARD ({ref}):\n{standard}\n\n"
        "SELECTED DOCUMENT METADATA (current titles and revisions; identity candidates, not evidence):\n"
        f"{metadata}\n\n"
        "OPERATOR PASSAGES (extracted verbatim, by document):\n"
        + ("\n\n".join(passages) or "(no passages found in the selected documents)")
    )


def read_curated_requirement(
    repo: Any,
    question: str,
    ref: str,
    *,
    report_progress: Callable[[float, float, str], None],
) -> dict[str, Any] | None:
    """Read a curated requirement with the measured selection and prompt sequence."""
    node = curated_corpus._corpus().get(ref.strip())
    if (
        node is None
        or node.get("granularity") not in {"requirement", "part"}
        or not str(node.get("standard") or "").startswith("CIP-")
    ):
        return None
    standard = _standard_text(node)
    selected = select_documents(repo, ref)
    public_docs = [
        {key: value for key, value in doc.items() if key != "full_text"} for doc in selected
    ]
    passages: list[str] = []
    documents_with_passages: list[dict[str, Any]] = []
    call_receipts: list[dict[str, Any]] = []
    incomplete: list[dict[str, str]] = []
    for index, document in enumerate(selected, start=1):
        logical_id = document["logical_id"]
        if not document["full_text_available"]:
            incomplete.append(
                {"stage": "extract", "logical_id": logical_id, "reason": "missing_document_text"}
            )
            _report_document_progress(report_progress, index, document, selected)
            continue
        user = (
            f"STANDARD ({ref}):\n{standard}\n\nQUESTION: {question}\n\n"
            f"=== DOCUMENT: {logical_id} ===\n{document['full_text'][:300000]}"
        )
        content, receipt = _call(_EXTRACT_SYSTEM, user, 2048, "extract")
        receipt["logical_id"] = logical_id
        state = _reply_state(content, receipt)
        receipt["reply_state"] = state
        call_receipts.append(receipt)
        if state == "passages" or (
            state == "length_stop" and content.strip() and content.strip().upper() != "NONE"
        ):
            passages.append(f"=== FROM {logical_id} ===\n{content.strip()}")
            documents_with_passages.append(
                {
                    "logical_id": logical_id,
                    "title": document["title"],
                    "revision_id": document["revision_id"],
                    "passage_characters": len(content.strip()),
                    "extract_text": content.strip(),
                    "incomplete": state == "length_stop",
                }
            )
        if state in {"transport_error", "empty_reply", "length_stop"}:
            incomplete.append({"stage": "extract", "logical_id": logical_id, "reason": state})
        _report_document_progress(report_progress, index, document, selected)
    answer_user = _answer_input(question, ref, standard, selected, passages)
    _report_answer_progress(report_progress, len(selected))
    answer, receipt = _call(_ANSWER_SYSTEM, answer_user, 4096, "answer")
    answer_state = _reply_state(answer, receipt)
    receipt["reply_state"] = answer_state
    call_receipts.append(receipt)
    if answer_state in {"transport_error", "empty_reply", "length_stop"}:
        incomplete.append({"stage": "answer", "reason": answer_state})
    return {
        "ref": ref,
        "question": question,
        "answer": answer,
        "complete": not incomplete,
        "selected_documents": public_docs,
        "documents_with_passages": documents_with_passages,
        "call_receipts": call_receipts,
        "incomplete": incomplete,
    }
