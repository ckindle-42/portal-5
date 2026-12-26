#!/usr/bin/env python3
"""One citation-integrity diagnostic for all three compliance harnesses.

P5 (READING_TRUTH_V1). ``integrity`` works claim-line by claim-line over an
answer against the store:

* **quotes** — double-quoted spans resolved by containment over the whole
  store (``citation_by_quote.resolve_quote``); a span shorter than
  ``min_quote_words`` is ``not_evidence`` (a scare quote or fragment proves
  nothing);
* **tokens** — section identifiers resolved by the one resolver
  (``_resolve_token``, moved unchanged from ``ask_conversational``): full id,
  ``cite_as`` token, unique prefix;
* **fabricated_tokens** — tokens that resolve to nothing; the persona's
  placeholder always counts as fabricated;
* **sides_evidenced** — the store's jurisdiction values mapped to sides as
  the conversational judge maps them (internal/operator_note → operator,
  US → regulatory); a bare address that resolves still evidences its side,
  but an unresolved one evidences nothing;
* **ungrounded_lines**, **n_claims**.

The three harnesses (``ask_conversational._judge``,
``ask_product_questions._ask_one``, ``compliance_acceptance.check_workspace_cell``)
derive their citation booleans from this one result — parity is asserted by
test — and every receipt says ``verdict_basis: "mechanical"``: these are
citation-integrity checks, never correctness verdicts.

``recompute`` (CLI) re-derives integrity for every transcript under one or
more run dirs at a given ``--min-quote-words`` - after the P6.0 calibration,
every run's diagnostics are recomputed with the calibrated value. Output is
local only.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import string
import sys
from typing import Any

#: calibrated on B0 (P6.0 step 2, predeclared rule): the smallest N in
#: {1,2,3,4,5,6,8} at which <=5% of still-resolving spans are scare/question
#: quotes — N=2 gives 2.2% (N=1: 7.7%); N=4 dropped 18 genuine short verbatim
#: quotes, N=2 drops 1. Labels: …/reading_truth/p6/calibration/labels.json.
MIN_QUOTE_WORDS = 2
#: fold extensions adopted by the same calibration: each resolves only
#: capture_artifact spans and no paraphrase, splice or fabricated span —
#: markdown emphasis the model wraps inside a quote, and PDF page furniture
#: the extractor left inside a section ("PRIVATE – FOR INTERNAL USE ONLY Page
#: 9 of 28"). Bullet-glyph and section-boundary folds resolved none and were
#: not adopted. These live in the diagnostic only: the store-write verbatim
#: check is unchanged.
_MARKDOWN_EMPHASIS = re.compile(r"\*+")
_PAGE_FURNITURE = re.compile(
    r"private\s*[-\u2013\u2014]\s*for internal use only\s*page \d+ of \d+", re.I
)
_LIST_MARKER_LINE = re.compile(r"(?m)^\s*(?:\d+(?:\.\d+)+\.?|[•\uf0b7\u25e6\u25cb]|o)\s+")
_INLINE_ENUM = re.compile(
    r"(?:^|(?<=[:;.]))\s*\d+(?:\.\d+)+\.?\s+|(?:^|(?<=[:;]))\s*(?:\d+[.)]|[a-z][.)])\s+"
)
_LIST_SEP = re.compile(r"\s*;\s*")
_LITERAL_ESC_AND_BULLET = re.compile(r"\\[nt]|[•\uf0b7\u25e6\u25cb]")
_INLINE_DASH_BULLET = re.compile(r"(?:^|(?<=\s))[-\u2010-\u2015\u2212\uff0d]\s+")
_TOOL_MESSAGE_KEYS = ("detail", "note", "error", "message", "resolution", "warning")
_FURNITURE_INDEX_ATTR = "_citation_integrity_furniture_index"
_LIST_SEP_INDEX_ATTR = "_citation_integrity_list_sep_index"
_LIST_SEP_REV_INDEX_ATTR = "_citation_integrity_list_sep_rev_index"
_VOCABULARY_ATTR = "_citation_integrity_vocabulary"
_DOC_NAMES_ATTR = "_citation_integrity_doc_names"
#: the persona's literal example tokens (both sides): copying one is never a
#: citation. ``R-a1b2c3`` survived P1's scrub of the operator-side example and
#: B0 measured it copied into answers.
_EDGE_CHARS = string.punctuation + "\u201c\u201d\u2018\u2019"
_PLACEHOLDER = re.compile(r"\b(?:[OR]-xxxxxx|[OR]-a1b2c3)\b", re.I)

__all__ = ["integrity", "MIN_QUOTE_WORDS", "resolve_token"]


def resolve_token(store: Any, raw: str) -> dict[str, Any] | None:
    """Full id → ``cite_as`` token → unique prefix. Ambiguous or absent
    resolves to None — never a guess, never a near neighbour. (Moved
    unchanged from ``ask_conversational._resolve_token``.)"""
    from portal.modules.compliance.core.section_index import parent_section_id, resolve_sections

    parent = parent_section_id(raw)
    full = raw.split("#")[0].lower()
    resolved = parent_section_id(full)
    got = resolve_sections(store, [resolved])
    if got:
        return got.get(resolved)
    if re.fullmatch(r"[OR]-[0-9a-f]{6}", raw or "", re.I) is not None:
        from portal.modules.compliance.core.addressing import resolve_cite_as

        return resolve_cite_as(store, raw)
    stem, _, hex_prefix = full.partition("-")
    if stem.lower() in ("csection", "isection") and len(hex_prefix) >= 6 and hex_prefix.isalnum():
        rows = store._conn.execute(
            "SELECT section_id FROM source_sections WHERE section_id LIKE ?",
            (f"{stem.lower()}-{hex_prefix.lower()}%",),
        ).fetchall()
        if len(rows) == 1:
            got = resolve_sections(store, [str(rows[0][0])])
            return got.get(str(rows[0][0]))
    return None


def _side_of(jurisdiction: str) -> str:
    jur = (jurisdiction or "").strip()
    if jur in ("internal", "operator_note"):
        return "operator"
    if jur == "US":
        return "regulatory"
    return jur or "unknown"


def _section_side(store: Any, section_id: str) -> str | None:
    row = store._conn.execute(
        """SELECT d.jurisdiction FROM source_sections s
           JOIN document_revisions r ON s.revision_id = r.revision_id
           JOIN source_documents d ON d.logical_id = r.logical_id
           WHERE s.section_id = ?""",
        (section_id,),
    ).fetchall()
    return _side_of(str(row[0][0])) if row else None


def integrity(
    store: Any,
    answer: str,
    *,
    min_quote_words: int = MIN_QUOTE_WORDS,
    question: str = "",
    tool_outputs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Claim-line citation integrity of ``answer`` against ``store``."""

    answer = str(answer or "")
    q_fold = _question_fold(question)
    tool_texts = _tool_text_folds(tool_outputs)
    quote_records: list[dict[str, Any]] = []
    token_records: list[dict[str, Any]] = []
    fabricated: list[str] = []
    sides: set[str] = set()
    lines: list[dict[str, Any]] = []
    for raw_line in answer.splitlines():
        measured = _measure_line(store, raw_line, min_quote_words, q_fold, tool_texts)
        if measured is None:
            continue
        quote_records.extend(measured["quotes"])
        if not measured["citing"]:
            continue
        token_records.extend(measured["tokens"])
        fabricated.extend(measured["fabricated"])
        sides.update(measured["sides"])
        lines.append(measured)
    _forgive_mistyped(lines)
    ungrounded = [line["claim"] for line in lines if not line["grounded"]]
    return {
        "quotes": quote_records,
        "quote_classes": {
            status: sum(q["status"] == status for q in quote_records)
            for status in sorted({q["status"] for q in quote_records})
        },
        "near_verbatim_split": {
            kind: sum(q.get("near_kind") == kind for q in quote_records)
            for kind in ("garbled", "altered")
        },
        "tokens": token_records,
        "fabricated_tokens": sorted(set(fabricated)),
        "placeholder_tokens": sorted({t for t in fabricated if _PLACEHOLDER.fullmatch(t)}),
        "sides_evidenced": sorted(sides),
        "ungrounded_lines": ungrounded,
        "n_claims": len(lines),
        "lines": lines,
        "grounded": bool(lines) and not ungrounded,
    }


def _token_record(store: Any, token: str) -> dict[str, Any]:
    entry = resolve_token(store, token)
    if entry is None:
        return {"token": token, "resolved": False}
    return {"token": token, "resolved": True, "section_id": entry.get("section_id")}


def _question_fold(question: str) -> str:
    from portal.platform.verbatim import normalize_verbatim as _fold

    return _fold(question) if question.strip() else ""


def _is_question_quote(quote: str, question_fold: str) -> bool:
    """A span that restates the user's own question cites nothing in the store."""
    from portal.platform.verbatim import normalize_verbatim as _fold

    folded = _fold(quote)
    return bool(question_fold and folded and folded in question_fold)


def _doc_names(store: Any) -> frozenset[str]:
    """Folded logical_ids and their basenames from ``source_documents``."""
    from portal.platform.verbatim import normalize_verbatim as _fold

    names: frozenset[str] | None = getattr(store, _DOC_NAMES_ATTR, None)
    if names is not None:
        return names
    collected: set[str] = set()
    try:
        rows = store._conn.execute("SELECT logical_id FROM source_documents").fetchall()
    except Exception:  # noqa: BLE001 - minimal test doubles may omit the table
        rows = []
    for row in rows:
        lid = str(row[0] or "").strip()
        if not lid:
            continue
        folded = _fold(lid)
        if folded:
            collected.add(folded)
        if "/" in lid:
            base = _fold(lid.rsplit("/", 1)[-1])
            if base:
                collected.add(base)
    names = frozenset(collected)
    setattr(store, _DOC_NAMES_ATTR, names)
    return names


def _is_doc_name_or_ref(store: Any, quote: str) -> bool:
    """Quoted store logical_id/filename or bare regulatory ref is not evidence."""
    from portal.modules.compliance.core.reading_assembly import parse_ref
    from portal.platform.verbatim import normalize_verbatim as _fold

    cleaned = str(quote or "").strip().rstrip(".,;:")
    if not cleaned:
        return False
    if parse_ref(cleaned) is not None:
        return True
    folded = _fold(quote)
    if not folded:
        return False
    names = _doc_names(store)
    return folded in names or folded.rstrip(".,;:") in names


def _collect_arg_strings(value: Any, out: list[str]) -> None:
    """Collect string values from parsed tool arguments."""
    if isinstance(value, str):
        if value.strip():
            out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _collect_arg_strings(v, out)
    elif isinstance(value, list):
        for v in value:
            _collect_arg_strings(v, out)


def _collect_tool_messages(out: Any, texts: list[str]) -> None:
    """Collect non-document error/note/metadata strings from one tool output."""
    if isinstance(out, str):
        if not out.strip():
            return
        try:
            out = json.loads(out)
        except ValueError:
            texts.append(out)
            return
    if not isinstance(out, dict):
        return
    sources = [out, out.get("truncation")]
    for src in sources:
        if isinstance(src, dict):
            texts.extend(
                v for k in _TOOL_MESSAGE_KEYS if isinstance(v := src.get(k), str) and v.strip()
            )


def _tool_text_folds(tool_outputs: list[dict[str, Any]] | None) -> tuple[str, ...]:
    """Folded tool arguments and non-document tool messages (errors, notes, metadata)."""
    from portal.platform.verbatim import normalize_verbatim as _fold

    if not tool_outputs:
        return ()
    raw_texts: list[str] = []
    for entry in tool_outputs:
        if not isinstance(entry, dict):
            continue
        args = entry.get("arguments") if "arguments" in entry else entry.get("args")
        if isinstance(args, str) and args.strip():
            try:
                _collect_arg_strings(json.loads(args), raw_texts)
            except ValueError:
                raw_texts.append(args)
        elif args is not None:
            _collect_arg_strings(args, raw_texts)
        _collect_tool_messages(
            entry.get("output") if "output" in entry else entry.get("result"), raw_texts
        )
    return tuple(dict.fromkeys(folded for text in raw_texts if (folded := _fold(text))))


def _is_tool_text(quote: str, tool_texts: tuple[str, ...]) -> bool:
    """True when a quote matches this turn's tool arguments or error/note messages."""
    from portal.platform.verbatim import normalize_verbatim as _fold

    folded = _fold(quote)
    return bool(tool_texts and folded and any(folded in text for text in tool_texts))


def _quote_record(
    store: Any,
    quote: str,
    min_quote_words: int,
    question_fold: str = "",
    tool_texts: tuple[str, ...] = (),
) -> dict[str, Any]:
    from portal.modules.compliance.core.citation_by_quote import resolve_quote

    if _is_question_quote(quote, question_fold):
        return {"quote": quote, "status": "question_quote", "sections": []}
    if len(quote.split()) < min_quote_words or _is_doc_name_or_ref(store, quote):
        return {"quote": quote, "status": "not_evidence", "sections": []}
    hits = resolve_quote(store, quote)
    if hits:
        return {"quote": quote, "status": "resolved", "sections": hits}
    stripped = _MARKDOWN_EMPHASIS.sub("", quote)
    hits = resolve_quote(store, stripped) if stripped != quote else []
    if hits:
        return {"quote": quote, "status": "resolved", "sections": hits, "fold": "markdown"}
    hits = _resolve_without_furniture(store, stripped)
    if hits:
        return {"quote": quote, "status": "resolved", "sections": hits, "fold": "page_furniture"}
    hits = _resolve_without_list_separators(store, stripped)
    if hits:
        return {"quote": quote, "status": "resolved", "sections": hits, "fold": "list_separators"}
    if _is_tool_text(quote, tool_texts):
        return {"quote": quote, "status": "not_evidence", "sections": []}
    return _near_quote_record(store, quote)


def _near_quote_record(store: Any, quote: str) -> dict[str, Any]:
    """Whole-source windows first; named list segments at the same budget second."""
    from portal.modules.compliance.core.citation_by_quote import _folded_index, resolve_quote
    from portal.platform.verbatim import normalize_verbatim as _fold
    from scripts.compliance.truth.quote_fidelity import near_verbatim

    matches: list[dict[str, Any]] = []
    for sid, (text, _document) in _folded_index(store).items():
        hit = near_verbatim(quote, text, fold=_fold)
        if hit is not None:
            matches.append(
                {
                    "section_id": sid,
                    "distance": hit.distance,
                    "ratio": hit.ratio,
                    "kind": _edit_kind(store, hit),
                }
            )
    if matches:
        return {
            "quote": quote,
            "status": "near_verbatim",
            "near_kind": _record_kind(matches),
            "sections": [],
            "near_matches": matches,
        }
    # A single quoted list can span several captured sections. Keep the whole
    # quote ungrounded, but identify a corrupted bullet clause at the same
    # fixed edit budget; never claim the whole assembled list matched a source.
    segments = re.split(r"[•\uf0b7]", quote)
    if len(segments) > 1:
        matches = []
        for segment in segments:
            segment = segment.strip().rstrip(",;")
            if resolve_quote(store, segment):
                continue
            for sid, (text, _document) in _folded_index(store).items():
                hit = near_verbatim(segment, text, fold=_fold)
                if hit is not None:
                    matches.append(
                        {
                            "section_id": sid,
                            "distance": hit.distance,
                            "ratio": hit.ratio,
                            "kind": _edit_kind(store, hit),
                            "span": segment,
                        }
                    )
        if matches:
            return {
                "quote": quote,
                "status": "near_verbatim",
                "near_kind": _record_kind(matches),
                "match_scope": "bullet_segment",
                "sections": [],
                "near_matches": matches,
            }
    return {"quote": quote, "status": "unresolved", "sections": []}


def _vocabulary(store: Any) -> frozenset[str]:
    """Every word of the store's folded text, built once per store."""
    from portal.modules.compliance.core.citation_by_quote import _folded_index

    vocab = getattr(store, _VOCABULARY_ATTR, None)
    if vocab is None:
        vocab = frozenset(
            word
            for text, _doc in _folded_index(store).values()
            for raw in text.split()
            if (word := raw.strip(_EDGE_CHARS))
        )
        setattr(store, _VOCABULARY_ATTR, vocab)
    return vocab


def _edit_kind(store: Any, hit: Any) -> str:
    from portal.platform.verbatim import normalize_verbatim as _fold
    from scripts.compliance.truth.quote_fidelity import edit_kind

    return edit_kind(hit.span, hit.window, _vocabulary(store), fold=_fold)


def _record_kind(matches: list[dict[str, Any]]) -> str:
    """The closest match names the record; a tie with any garbled match is garbled."""
    best = min(m["distance"] for m in matches)
    kinds = {m["kind"] for m in matches if m["distance"] == best}
    return "garbled" if "garbled" in kinds else "altered"


def _resolve_without_furniture(store: Any, quote: str) -> list[str]:
    """Sections whose text, with page furniture removed, holds the folded quote."""
    from portal.modules.compliance.core.citation_by_quote import _folded_index
    from portal.platform.verbatim import normalize_verbatim as _fold

    index: dict[str, str] | None = getattr(store, _FURNITURE_INDEX_ATTR, None)
    if index is None:
        index = {}
        for sid, (text, _doc) in _folded_index(store).items():
            if _PAGE_FURNITURE.search(text):
                index[sid] = " ".join(_PAGE_FURNITURE.sub(" ", text).split())
        setattr(store, _FURNITURE_INDEX_ATTR, index)
    folded = " ".join(_fold(quote).split())
    return [sid for sid, text in index.items() if folded and folded in text]


def _norm_list_sep(text: str) -> str:
    """Fold literal \\n/\\t, bullet glyphs, inline dash bullets, enumerators, ';' and whitespace runs."""
    from portal.platform.verbatim import normalize_verbatim as _fold

    cleaned = _INLINE_DASH_BULLET.sub(" ", _LITERAL_ESC_AND_BULLET.sub(" ", text))
    folded = _INLINE_ENUM.sub(" ", _fold(cleaned))
    return " ".join(_LIST_SEP.sub(" ", folded).split())


def _build_list_sep_rev_index(
    by_rev: dict[str, list[tuple[int, str, str]]],
) -> dict[str, tuple[str, list[tuple[int, int, str]]]]:
    """Join each revision's ordered sections into contiguous normalized text with spans."""
    rev_index: dict[str, tuple[str, list[tuple[int, int, str]]]] = {}
    for rev_id, items in by_rev.items():
        if len(items) < 2:
            continue
        items.sort(key=lambda item: item[0])
        chunks: list[str] = []
        spans: list[tuple[int, int, str]] = []
        pos = 0
        for _ord, sid, cleaned in items:
            if chunks:
                pos += 1
            start = pos
            end = start + len(cleaned)
            chunks.append(cleaned)
            spans.append((start, end, sid))
            pos = end
        rev_index[rev_id] = (" ".join(chunks), spans)
    return rev_index


def _match_contiguous_sections(
    rev_index: dict[str, tuple[str, list[tuple[int, int, str]]]], needle: str
) -> list[str]:
    """Return section ids whose contiguous normalized text in one revision contains ``needle``."""
    hits: list[str] = []
    for joined, spans in rev_index.values():
        pos = joined.find(needle)
        if pos == -1:
            continue
        end = pos + len(needle)
        hits.extend(sid for s, e, sid in spans if e > pos and s < end)
    return hits


def _resolve_without_list_separators(store: Any, quote: str) -> list[str]:
    """Sections matching after stripping line-leading outline markers and ';' separators."""
    from portal.modules.compliance.core.citation_by_quote import (
        _ELLIPSIS,
        _MIN_PART_CHARS,
        _TRAILING_ABSORBED,
    )
    from portal.modules.compliance.core.section_index import resolve_sections
    from portal.platform.verbatim import normalize_verbatim as _fold

    index = getattr(store, _LIST_SEP_INDEX_ATTR, None)
    rev_index = getattr(store, _LIST_SEP_REV_INDEX_ATTR, None)
    if index is None or rev_index is None:
        ids = [
            str(row[0])
            for row in store._conn.execute("SELECT section_id FROM source_sections").fetchall()
        ]
        index = {}
        by_rev: dict[str, list[tuple[int, str, str]]] = {}
        for sid, entry in resolve_sections(store, ids).items():
            raw = str(entry.get("text", ""))
            if not raw:
                continue
            cleaned = _norm_list_sep(_LIST_MARKER_LINE.sub(" ", raw))
            if cleaned:
                index[sid] = (cleaned, _fold(str(entry.get("logical_id", ""))))
                rev_id = str(entry.get("revision_id") or "")
                if rev_id:
                    by_rev.setdefault(rev_id, []).append(
                        (int(entry.get("ordinal") or 0), sid, cleaned)
                    )
        rev_index = _build_list_sep_rev_index(by_rev)
        setattr(store, _LIST_SEP_INDEX_ATTR, index)
        setattr(store, _LIST_SEP_REV_INDEX_ATTR, rev_index)

    folded = _TRAILING_ABSORBED.sub("", _norm_list_sep(str(quote or "")))
    if not folded:
        return []
    parts = [p for p in _ELLIPSIS.split(folded) if len(p) >= _MIN_PART_CHARS]
    if not parts:
        return []
    if len(parts) == 1:
        hits = [sid for sid, (text, _doc) in index.items() if parts[0] in text]
        return hits or _match_contiguous_sections(rev_index, parts[0])
    part_docs: list[set[str]] = []
    part_sections: set[str] = set()
    for part in parts:
        docs: set[str] = set()
        for sid, (text, doc) in index.items():
            if part in text:
                docs.add(doc)
                part_sections.add(sid)
        part_docs.append(docs)
    hosting = set.intersection(*part_docs)
    return [sid for sid, (_t, doc) in index.items() if doc in hosting and sid in part_sections]


def _forgive_mistyped(lines: list[dict[str, Any]]) -> None:
    """A line whose only support is an id that is a small-edit copy of an id
    that DID resolve elsewhere in the answer restates present support, so it
    stays grounded (the token itself stays reported as fabricated, as typed).
    Moved from ``ask_conversational._grounding`` so all three harnesses apply
    the same rule."""
    from portal.modules.compliance.core.answer_contract import _mistyped_variant_of

    resolving = [t["token"] for line in lines for t in line["tokens"] if t["resolved"]]
    for line in lines:
        if not line["grounded"]:
            unresolved = [t["token"] for t in line["tokens"] if not t["resolved"]]
            line["grounded"] = any(_mistyped_variant_of(raw, resolving) for raw in unresolved)


def _measure_line(
    store: Any,
    raw_line: str,
    min_quote_words: int,
    question_fold: str = "",
    tool_texts: tuple[str, ...] = (),
) -> dict[str, Any] | None:
    """One line's integrity, or None when it carries no token and no quote.

    A line whose only quoted spans are under ``min_quote_words`` and which
    carries no token is NOT a citing line (``citing: False``): its spans are
    reported as ``not_evidence`` but it is neither a claim nor ungrounded — a
    scare-quoted term ("stricter", "need to know") cites nothing, so it cannot
    fail to ground. B0 measured 9 lines failed on exactly that. A span that
    restates the user's question (``question``) is ``question_quote`` and
    likewise cites nothing."""
    from portal.modules.compliance.core.answer_contract import SECTION_ID_PATTERN
    from portal.modules.compliance.core.citation_by_quote import quoted_spans

    stripped = raw_line.strip()
    if not stripped:
        return None
    tokens_here = re.findall(rf"\b{SECTION_ID_PATTERN}\b", stripped, re.I)
    tokens_here += re.findall(r"\b[OR]-[0-9a-f]{6}\b", stripped, re.I)
    tokens_here += _PLACEHOLDER.findall(stripped)  # the placeholder always counts as fabricated
    tokens_here = list(dict.fromkeys(tokens_here))
    quotes_here = quoted_spans(stripped)
    if not tokens_here and not quotes_here:
        return None
    line_quotes = [
        _quote_record(store, quote, min_quote_words, question_fold, tool_texts)
        for quote in quotes_here
    ]
    if not tokens_here and all(
        q["status"] in ("not_evidence", "question_quote") for q in line_quotes
    ):
        return {"claim": stripped, "citing": False, "quotes": line_quotes}

    tokens = [_token_record(store, token) for token in tokens_here]
    line_ids = [str(t["section_id"]) for t in tokens if t["resolved"]]
    line_ids += [sid for q in line_quotes for sid in q["sections"]]
    line_sides = {side for sid in line_ids if (side := _section_side(store, sid))}
    resolved_tokens = [t["token"] for t in tokens if t["resolved"]]
    fabricated = [t["token"] for t in tokens if not t["resolved"]]

    grounded = bool(line_ids)
    return {
        "claim": stripped,
        "citing": True,
        "resolved_tokens": sorted(set(resolved_tokens)),
        "quotes": line_quotes,
        "tokens": tokens,
        "fabricated": fabricated,
        "section_ids": sorted(set(line_ids)),
        "sides": sorted(line_sides),
        "grounded": grounded,
    }


def recompute(
    store: Any, run_dirs: list[pathlib.Path], min_quote_words: int
) -> list[dict[str, Any]]:
    """Integrity for every ``transcripts/*.json`` answer under ``run_dirs``."""
    rows: list[dict[str, Any]] = []
    for run_dir in run_dirs:
        for transcript in sorted((run_dir / "transcripts").glob("*.json")):
            try:
                data = json.loads(transcript.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            result = integrity(
                store,
                str(data.get("answer") or ""),
                min_quote_words=min_quote_words,
                question=str(data.get("question") or ""),
                tool_outputs=data.get("tool_outputs")
                or (data.get("turn") or {}).get("tool_outputs"),
            )
            result.pop("lines", None)
            rows.append({"run_dir": str(run_dir), "transcript": transcript.name, **result})
    return rows


def main(argv: list[str] | None = None) -> int:
    from scripts.compliance.truth import _local

    ap = argparse.ArgumentParser(description="Recompute citation integrity over run dirs.")
    ap.add_argument("run_dirs", nargs="+", type=pathlib.Path)
    ap.add_argument("--min-quote-words", type=int, default=MIN_QUOTE_WORDS)
    ap.add_argument("--out", type=pathlib.Path, required=True, help="a .jsonl file (local only)")
    args = ap.parse_args(argv)
    refused = _local.refusal(args.out, "recomputed integrity")
    if refused:
        print(refused, file=sys.stderr)
        return 2
    from portal.modules.compliance.core.repository import Repository

    repo = Repository()
    try:
        rows = recompute(repo, args.run_dirs, args.min_quote_words)
    finally:
        repo.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"WROTE {args.out} ({len(rows)} transcripts, min_quote_words={args.min_quote_words})")
    return 0


if __name__ == "__main__":
    if __package__ in (None, ""):
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
    raise SystemExit(main())
