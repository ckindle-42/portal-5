"""Measured per-document reader for curated NERC CIP requirements."""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from portal.modules.compliance.core import curated_corpus
from portal.modules.compliance.core.reading_transport import chat
from portal.platform.inference.model_addressing import workspace_engine, workspace_model_hint
from portal.platform.inference.router.context_budget import check_prompt_fit, estimate_tokens

_WORKSPACE = "compliance-mapping"
_ANSWER_BUDGET = 4096
_EXTRACT_SYSTEM = (
    "You read ONE organizational document for a compliance question. Copy, verbatim, every passage of THIS document "
    "that bears on the standard requirement given (duties, scope, roles, cadence, records). Prefix each with its section number. "
    "If nothing in this document bears on it, reply exactly NONE. Do not judge compliance."
)
_ANSWER_SYSTEM = (
    "You are a compliance analyst. Use only the supplied STANDARD and OPERATOR DOCUMENTS. "
    "Quote operative text verbatim from every operator document named in the question and each cross-referenced target section; name document and section. "
    "Inside quotation marks give only exact substrings of the supplied documents: never condense bullet lists, insert bracketed summaries, or splice parentheticals into quotes; summarize lists or multi-part clauses in unquoted prose. "
    "A traceability table or bare cross-reference alone is not proof. Do not call clauses identical or aligned if a required trigger, verb/function, or notification target is omitted or narrower. "
    "Separate documented policy/procedure from site-specific plans, asset configurations, and execution/performance records; name operational record types the packet lacks. "
    "Apply standard conditions literally, including 'if any' and 'where technically feasible'; if the operator prohibits the conditioned asset class, that set is empty and the conditional requirement is COVERED. Do not invent requirements or workflows. "
    "A solely operational question - did events, records, or removals occur; did controls operate effectively - concludes INSUFFICIENT_EVIDENCE when those records are absent from the packet; with policy or scope coverage also asked, it concludes PARTIAL when the packet establishes that limb but not the operational one, stating both limbs. "
    "Answer directly without reasoning aloud or second-guessing the question; recommend only minimal concrete wording changes. If not COVERED or CONSISTENT, state what is missing or conflicting before the final line. "
    "End with exactly one line: CONCLUSION: <COVERED|PARTIAL|GAP|INSUFFICIENT_EVIDENCE|CONFLICT|CONSISTENT|N/A-explanatory>. "
    "Measures are examples of evidence, not requirements."
)


def _name_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{5,}", text.lower()))


def _question_matched_ids(repo: Any, current: dict[str, str], question: str) -> set[str]:
    if not question.strip():
        return set()
    q_tokens = _name_tokens(question)
    if not q_tokens:
        return set()
    doc_tokens: dict[str, set[str]] = {}
    for logical_id, title in repo._conn.execute("SELECT logical_id, title FROM source_documents"):
        lid = str(logical_id)
        if lid not in current:
            continue
        title_str = str(title or "")
        name = title_str if (title_str and len(title_str) < 120) else Path(lid).stem
        doc_tokens[lid] = _name_tokens(name)
    df = Counter(word for tokens in doc_tokens.values() for word in tokens)
    matched: set[str] = set()
    for lid, tokens in doc_tokens.items():
        overlap = q_tokens & tokens
        if not overlap:
            continue
        if sum(1.0 / df[word] for word in overlap) >= 1.2 or any(
            df[word] == 1 and len(word) >= 12 for word in overlap
        ):
            matched.add(lid)
    return matched


def _selected_ids(
    repo: Any, ref: str, *, standard_text: str = "", question: str = ""
) -> list[tuple[str, str | None]]:
    family_match = re.match(r"(CIP-\d{3})", ref.strip())
    if family_match is None:
        return []
    families = {family_match.group(1)} | set(
        re.findall(r"\bCIP-\d{3}\b", f"{standard_text}\n{question}")
    )
    current = {
        str(logical_id): str(revision_id)
        for logical_id, revision_id in repo._conn.execute(
            "SELECT logical_id, revision_id FROM document_revisions WHERE recorded_to IS NULL"
        )
    }
    matched_titles = _question_matched_ids(repo, current, question)
    scopes = [
        (str(logical_id), json.loads(standards_json))
        for logical_id, standards_json in repo._conn.execute(
            "SELECT logical_id, standards_json FROM document_scope"
        )
    ]
    return [
        (logical_id, current.get(logical_id))
        for logical_id, standards in scopes
        if any(scope.get("standard") in families for scope in standards)
        or "Cyber Security Policy" in logical_id
        or logical_id in matched_titles
    ]


def select_documents(
    repo: Any, ref: str, *, standard_text: str = "", question: str = ""
) -> list[dict[str, Any]]:
    """Return the measured selector's current documents and their full text."""
    selected: list[dict[str, Any]] = []
    for logical_id, revision_id in _selected_ids(
        repo, ref, standard_text=standard_text, question=question
    ):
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
            temperature=None,
            presence_penalty=None,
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
        "served_model": str(result.get("served_model") or ""),
        "route_backend": str(result.get("route_backend") or ""),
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
    if stop_reason == "stream_error_notice":
        receipt["stream_notice"] = str((result.get("raw_message") or {}).get("content") or "")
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


def _governing_text(ref: str, node: dict[str, Any], corpus: dict[str, Any]) -> str:
    """The requirement's text; a whole requirement carries the text of every Part under it."""
    text = _standard_text(node)
    if node.get("granularity") != "requirement":
        return text
    prefix = f"{ref} Part "
    parts = [
        (part_id.removeprefix(prefix), part)
        for part_id, part in corpus.items()
        if part_id.startswith(prefix)
    ]
    parts.sort(key=lambda item: [int(number) for number in re.findall(r"\d+", item[0])])
    return "\n\n".join(
        [text]
        + [
            f"Part {number}:\n{_standard_text({**part, 'lead_in_text': None})}"
            for number, part in parts
        ]
    )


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


def _answer_engine() -> str:
    """Engine that will serve ``_WORKSPACE`` and enforce its context budget."""
    if os.environ.get("COMPLIANCE_TRANSPORT") == "ollama-native":
        return "ollama"
    return workspace_engine(_WORKSPACE)


def _estimated_tokens(system: str, user: str, engine: str) -> int:
    return estimate_tokens(
        {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        engine,
    )


def _direct_user(ref: str, question: str, standard: str, selected: list[dict[str, Any]]) -> str:
    parts = [
        f"QUESTION: {question}\n\nSTANDARD ({ref}):\n{standard}\n\n"
        "OPERATOR DOCUMENTS (full text, by document):"
    ]
    parts.extend(
        f"=== DOCUMENT: {document['logical_id']} ===\n{document['full_text'][:300000]}"
        for document in selected
        if document["full_text_available"]
    )
    return "\n\n".join(parts)


#: The Pipeline's context refusal, streamed back inside its stream-error notice.
_CONTEXT_REFUSAL = "exceeds this workspace's context"


def _context_refused(receipt: dict[str, Any]) -> bool:
    """The Pipeline refused the direct call for context size — not a plain transport error."""
    return receipt.get("stop_reason") == "stream_error_notice" and _CONTEXT_REFUSAL in str(
        receipt.get("stream_notice") or ""
    )


def _read_direct(
    ref: str,
    question: str,
    standard: str,
    selected: list[dict[str, Any]],
    public_docs: list[dict[str, Any]],
    direct_user: str,
    fit: dict[str, Any],
    report_progress: Callable[[float, float, str], None],
) -> dict[str, Any]:
    included = [document["logical_id"] for document in selected if document["full_text_available"]]
    incomplete = [
        {"stage": "direct", "logical_id": document["logical_id"], "reason": "missing_document_text"}
        for document in selected
        if not document["full_text_available"]
    ]
    _report_answer_progress(report_progress, len(selected))
    answer, receipt = _call(_ANSWER_SYSTEM, direct_user, _ANSWER_BUDGET, "answer")
    answer_state = _reply_state(answer, receipt)
    receipt["reply_state"] = answer_state
    receipt["read_mode"] = "direct"
    receipt["estimated_prompt_tokens"] = fit["estimated_tokens"]
    receipt["documents"] = included
    if _context_refused(receipt):
        return _read_extract(
            ref,
            question,
            standard,
            selected,
            public_docs,
            report_progress,
            direct_refused="context",
        )
    if answer_state in {"transport_error", "empty_reply", "length_stop"}:
        incomplete.append({"stage": "answer", "reason": answer_state})
    return {
        "ref": ref,
        "question": question,
        "answer": answer,
        "read_mode": "direct",
        "served_model": receipt.get("served_model", ""),
        "route_backend": receipt.get("route_backend", ""),
        "complete": not incomplete,
        "selected_documents": public_docs,
        "documents_with_passages": [],
        "call_receipts": [receipt],
        "incomplete": incomplete,
    }


def _read_extract(
    ref: str,
    question: str,
    standard: str,
    selected: list[dict[str, Any]],
    public_docs: list[dict[str, Any]],
    report_progress: Callable[[float, float, str], None],
    direct_refused: str | None = None,
) -> dict[str, Any]:
    passages: list[str] = []
    documents_with_passages: list[dict[str, Any]] = []
    call_receipts: list[dict[str, Any]] = []
    incomplete: list[dict[str, str]] = []
    engine = _answer_engine()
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
        receipt["read_mode"] = "extract"
        receipt["estimated_prompt_tokens"] = _estimated_tokens(_EXTRACT_SYSTEM, user, engine)
        receipt["documents"] = [logical_id]
        if direct_refused:
            receipt["direct_refused"] = direct_refused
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
    answer_user = (
        f"QUESTION: {question}\n\nSTANDARD ({ref}):\n{standard}\n\n"
        "OPERATOR PASSAGES (extracted verbatim, by document):\n"
        + ("\n\n".join(passages) or "(no passages found in the selected documents)")
    )
    _report_answer_progress(report_progress, len(selected))
    answer, receipt = _call(_ANSWER_SYSTEM, answer_user, _ANSWER_BUDGET, "answer")
    answer_state = _reply_state(answer, receipt)
    receipt["reply_state"] = answer_state
    receipt["read_mode"] = "extract"
    receipt["estimated_prompt_tokens"] = _estimated_tokens(_ANSWER_SYSTEM, answer_user, engine)
    receipt["documents"] = [doc["logical_id"] for doc in documents_with_passages]
    if direct_refused:
        receipt["direct_refused"] = direct_refused
    call_receipts.append(receipt)
    if answer_state in {"transport_error", "empty_reply", "length_stop"}:
        incomplete.append({"stage": "answer", "reason": answer_state})
    return {
        "ref": ref,
        "question": question,
        "answer": answer,
        "read_mode": "extract",
        "served_model": receipt.get("served_model", ""),
        "route_backend": receipt.get("route_backend", ""),
        "complete": not incomplete,
        "selected_documents": public_docs,
        "documents_with_passages": documents_with_passages,
        "call_receipts": call_receipts,
        "incomplete": incomplete,
    }


def read_curated_requirement(
    repo: Any,
    question: str,
    ref: str,
    *,
    report_progress: Callable[[float, float, str], None],
) -> dict[str, Any] | None:
    """Read a curated requirement with the measured selection and prompt sequence."""
    corpus = curated_corpus._corpus()
    node = corpus.get(ref.strip())
    if (
        node is None
        or node.get("granularity") not in {"requirement", "part"}
        or not str(node.get("standard") or "").startswith("CIP-")
    ):
        return None
    standard = _governing_text(ref.strip(), node, corpus)
    # Selected on the requirement's own text: a Part's passing mention of another standard
    # would pull that whole family in (CIP-003-8 R1: 11 documents became 60).
    selected = select_documents(repo, ref, standard_text=_standard_text(node), question=question)
    public_docs = [
        {key: value for key, value in doc.items() if key != "full_text"} for doc in selected
    ]
    direct_user = _direct_user(ref, question, standard, selected)
    engine = _answer_engine()
    model = workspace_model_hint(_WORKSPACE) or _WORKSPACE
    fit = check_prompt_fit(
        {
            "messages": [
                {"role": "system", "content": _ANSWER_SYSTEM},
                {"role": "user", "content": direct_user},
            ],
            "max_tokens": _ANSWER_BUDGET,
        },
        workspace_id=_WORKSPACE,
        model=model,
        engine=engine,
    )
    if fit["fits"]:
        return _read_direct(
            ref, question, standard, selected, public_docs, direct_user, fit, report_progress
        )
    return _read_extract(ref, question, standard, selected, public_docs, report_progress)
