"""Compact compliance grader: corpus quote check, rubric call, derived verdict."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

import httpx

from portal.platform.verbatim import QUOTED_SPAN, normalize_verbatim

_DEFAULT_CURATED = (
    Path(__file__).resolve().parents[1] / "data" / "curated" / "nerc_cip_requirements_v1.json"
)
_OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
_PIPELINE_URL = "http://127.0.0.1:9099/v1/chat/completions"
_STANDARD_LABEL = "NERC CIP Standard"
_STANDARD_FIELDS = ("lead_in_text", "verbatim_text", "applicable_systems", "measure_text")
_DOC_SQL = """
SELECT COALESCE(sd.title, dr.logical_id), dr.logical_id, dt.full_text
FROM document_revisions dr
JOIN document_texts dt ON dt.revision_id = dr.revision_id
LEFT JOIN source_documents sd ON sd.logical_id = dr.logical_id
WHERE dr.recorded_to IS NULL AND dt.full_text IS NOT NULL
"""
SHINGLE_N = 5
SHINGLE_FLOOR = 0.70
MIN_QUOTE_ALNUM = 20
MIN_PART_ALNUM = 16
MIN_SENTENCE_ALNUM = 16
_UNVERIFIED_PREVIEW = 5
_TOKEN = re.compile(r"[a-z0-9]+")
_ELLIPSIS = re.compile(r"\.\.\.|\u2026")

GRADE_SYS = (
    "You grade a NERC CIP compliance assistant's answer against an adjudicated answer key. "
    "A deterministic quote verifier has already checked quoted passages against the full "
    "organizational document corpus and the NERC CIP standard text; trust its verification "
    "summary and do not flag a corpus-verified quote as unsupported merely because it is "
    "absent from the key. Evaluate strictly on the rubric.\n"
    "1. conclusion_matches_key: true when the answer's substantive conclusion aligns with "
    "the key's expected_conclusion. Judge the finding, not the label string. GAP and PARTIAL "
    "both match when the answer accurately identifies the covered limb and the missing limb. "
    "GAP does not match insufficient_evidence when the documents simply lack operational "
    "records: a missing record is not a missing control. COVERED matches a key that says the "
    "documents are consistent or aligned. Measures are examples of evidence, not requirements.\n"
    "2. must_include_results: for each numbered must_include item, judge met true or false "
    "with a brief note.\n"
    "3. must_not_violations: list only key must_not_claim items the answer actually makes, "
    "quoting the exact violating sentence from the answer. Empty list if none.\n"
    "4. analytical_overclaims: list substantive unsupported analytical claims or "
    "contradictions, such as treating differing clauses as identical, excusing an omitted "
    "trigger, or claiming a policy proves live operational execution. Empty list if none.\n"
    "Reply with JSON only matching the requested schema."
)


class QuoteCheck(TypedDict):
    total_quotes: int
    verified_count: int
    unverified_count: int
    verified_sources: list[str]
    unverified_quotes: list[str]


@dataclass(frozen=True)
class Body:
    label: str
    folded: str
    grams: frozenset[str]


@dataclass(frozen=True)
class Corpus:
    documents: tuple[Body, ...]
    standard: Body


@dataclass(frozen=True)
class GradeTarget:
    url: str
    api_key: str
    model: str
    ollama_direct: bool


@dataclass(frozen=True)
class GradeCell:
    verdict: str
    conclusion: str
    must_include: str
    reason: str


def _fold_alnum(text: str) -> str:
    """Alphanumeric fold so a verified sentence is not rejected on punctuation."""
    return " ".join(_TOKEN.findall(normalize_verbatim(text)))


def _grams(words: list[str]) -> frozenset[str]:
    if len(words) < SHINGLE_N:
        return frozenset()
    return frozenset(
        " ".join(words[index : index + SHINGLE_N]) for index in range(len(words) - SHINGLE_N + 1)
    )


def _body(label: str, text: str) -> Body:
    folded = normalize_verbatim(text)
    return Body(label, folded, _grams(_TOKEN.findall(folded)))


def grade_schema() -> dict[str, Any]:
    must_include_item = {
        "type": "object",
        "properties": {
            "item": {"type": "string"},
            "met": {"type": "boolean"},
            "note": {"type": "string"},
        },
        "required": ["item", "met", "note"],
        "additionalProperties": False,
    }
    violation = {
        "type": "object",
        "properties": {
            "claim": {"type": "string"},
            "answer_sentence": {"type": "string"},
        },
        "required": ["claim", "answer_sentence"],
        "additionalProperties": False,
    }
    schema = {
        "type": "object",
        "properties": {
            "conclusion_matches_key": {"type": "boolean"},
            "must_include_results": {"type": "array", "items": must_include_item},
            "must_not_violations": {"type": "array", "items": violation},
            "analytical_overclaims": {"type": "array", "items": {"type": "string"}},
            "reason": {"type": "string"},
        },
        "required": [
            "conclusion_matches_key",
            "must_include_results",
            "must_not_violations",
            "analytical_overclaims",
            "reason",
        ],
        "additionalProperties": False,
    }
    return {
        "type": "json_schema",
        "json_schema": {"name": "compliance_grade_v3", "strict": True, "schema": schema},
    }


def _connect_ro(path: Path) -> sqlite3.Connection:
    uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def _as_text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _doc_rows(store: Path) -> list[tuple[str, str, str]]:
    connection = _connect_ro(store)
    try:
        fetched = connection.execute(_DOC_SQL).fetchall()
    finally:
        connection.close()
    rows: list[tuple[str, str, str]] = []
    for title, logical_id, text in fetched:
        body = _as_text(text)
        if not body.strip():
            continue
        label = _as_text(title).strip() or _as_text(logical_id).strip() or "document"
        rows.append((label, _as_text(logical_id), body))
    return rows


def _bodies_from_store(store: Path) -> tuple[Body, ...]:
    rows = _doc_rows(store)
    # Duplicate titles are separate documents; the first keeps the bare title.
    counts = Counter(title for title, _, _ in rows)
    seen: Counter[str] = Counter()
    bodies: list[Body] = []
    for title, logical_id, text in rows:
        seen[title] += 1
        label = title if counts[title] == 1 else f"{title} [{logical_id or seen[title]}]"
        bodies.append(_body(label, text))
    return tuple(bodies)


def _standard_body(curated_path: Path) -> Body:
    payload = json.loads(curated_path.read_text(encoding="utf-8"))
    nodes = payload.get("nodes") if isinstance(payload, dict) else None
    parts: list[str] = []
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict):
            continue
        for field in _STANDARD_FIELDS:
            value = node.get(field)
            if isinstance(value, str) and value.strip():
                parts.append(value)
    return _body(_STANDARD_LABEL, "\n".join(parts))


def load_corpus(store: Path, curated_path: Path) -> Corpus:
    if not store.is_file():
        raise FileNotFoundError(f"store does not exist: {store}")
    if not curated_path.is_file():
        raise FileNotFoundError(f"curated standard text does not exist: {curated_path}")
    return Corpus(_bodies_from_store(store), _standard_body(curated_path))


def extract_quotes(answer: str) -> list[str]:
    found: list[str] = []
    for match in QUOTED_SPAN.finditer(answer or ""):
        quote = (match.group(1) or match.group(2) or "").strip()
        if len(_fold_alnum(quote)) < MIN_QUOTE_ALNUM or quote in found:
            continue
        found.append(quote)
    return found


def _quote_parts(quote: str) -> list[str]:
    parts = [
        part.strip() for part in _ELLIPSIS.split(quote) if len(_fold_alnum(part)) >= MIN_PART_ALNUM
    ]
    return parts or [quote]


def _covers(part: str, body: Body) -> bool:
    folded = normalize_verbatim(part).rstrip(".,")
    if folded and folded in body.folded:
        return True
    grams = _grams(_TOKEN.findall(folded))
    if not grams:
        return False
    return (len(grams & body.grams) / len(grams)) >= SHINGLE_FLOOR


def _locate_quote(quote: str, corpus: Corpus) -> str | None:
    parts = _quote_parts(quote)
    if all(_covers(part, corpus.standard) for part in parts):
        return corpus.standard.label
    for body in corpus.documents:
        if all(_covers(part, body) for part in parts):
            return body.label
    return None


def verify_quotes(answer: str, corpus: Corpus) -> QuoteCheck:
    verified: list[tuple[str, str]] = []
    unverified: list[str] = []
    for quote in extract_quotes(answer):
        source = _locate_quote(quote, corpus)
        if source:
            verified.append((quote[:120], source))
        else:
            unverified.append(quote[:120])
    return {
        "total_quotes": len(verified) + len(unverified),
        "verified_count": len(verified),
        "unverified_count": len(unverified),
        "verified_sources": sorted({source for _, source in verified}),
        "unverified_quotes": unverified[:_UNVERIFIED_PREVIEW],
    }


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _render_value(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _numbered(items: list[str], empty: str) -> str:
    if not items:
        return empty
    return "\n".join(f"  {index}. {item}" for index, item in enumerate(items, start=1))


def _standard_quote_lines(value: object) -> str:
    if not isinstance(value, list):
        return ""
    lines: list[str] = []
    for quote in value:
        if isinstance(quote, dict):
            lines.append(f"  - [{quote.get('row_id', '')}] {quote.get('quote', '')}")
    return "\n".join(lines)


def _operator_quote_lines(value: object) -> str:
    if not isinstance(value, list):
        return ""
    lines: list[str] = []
    for quote in value:
        if not isinstance(quote, dict):
            continue
        label = quote.get("logical_id") or quote.get("document_title") or ""
        lines.append(f"  - [{label} {quote.get('path', '')}] {quote.get('quote', '')}")
    return "\n".join(lines)


def build_prompt(key: dict[str, Any], answer_text: str, quote_check: QuoteCheck) -> str:
    question = key.get("request") or key.get("question") or ""
    must_include = _numbered(_string_list(key.get("must_include")), "  (none)")
    must_not = _numbered(_string_list(key.get("must_not_claim")), "  (none)")
    return (
        f"QUESTION ({key.get('id')}, {key.get('ref', '')}): {question}\n\n"
        f"KEY EXPECTED CONCLUSION: {_render_value(key.get('expected_conclusion'))}\n"
        f"KEY REASONING: {_render_value(key.get('why'))}\n"
        f"KEY MUST-INCLUDE ITEMS:\n{must_include}\n"
        f"KEY MUST-NOT-CLAIM ITEMS:\n{must_not}\n"
        f"KEY STANDARD QUOTES:\n{_standard_quote_lines(key.get('standard_quotes'))}\n"
        f"KEY OPERATOR QUOTES:\n{_operator_quote_lines(key.get('operator_quotes'))}\n\n"
        "DETERMINISTIC CORPUS QUOTE CHECK:\n"
        f"  verified={quote_check['verified_count']}/{quote_check['total_quotes']}, "
        f"sources={quote_check['verified_sources']}, "
        f"unverified={quote_check['unverified_quotes']}\n\n"
        f"ANSWER UNDER TEST:\n{answer_text}"
    )


def _claim_matches(claim: str, key_claims: list[str]) -> bool:
    folded = _fold_alnum(claim)
    if not folded:
        return False
    for key_claim in key_claims:
        key_folded = _fold_alnum(key_claim)
        if key_folded and (folded in key_folded or key_folded in folded):
            return True
    return False


def _kept_violations(
    raw: object, answer_folded: str, key_claims: list[str]
) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    kept: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        sentence = item.get("answer_sentence")
        claim = item.get("claim")
        if not isinstance(sentence, str) or not isinstance(claim, str):
            continue
        sentence_folded = _fold_alnum(sentence)
        if len(sentence_folded) < MIN_SENTENCE_ALNUM or sentence_folded not in answer_folded:
            continue
        if _claim_matches(claim, key_claims):
            kept.append({"claim": claim, "answer_sentence": sentence})
    return kept


def _met_count(results: object) -> int:
    if not isinstance(results, list):
        return 0
    return sum(1 for item in results if isinstance(item, dict) and item.get("met") is True)


def _derive_correct(*, violated: bool, conclusion_ok: bool, n_met: int, n_total: int) -> str:
    if violated or not conclusion_ok:
        return "no"
    if n_total == 0 or n_met >= n_total:
        return "yes"
    if n_met > 0:
        return "partly"
    return "no"


def derive_verdict(
    raw_grade: dict[str, Any], answer_text: str, key: dict[str, Any]
) -> dict[str, Any]:
    grade = dict(raw_grade)
    key_claims = _string_list(key.get("must_not_claim"))
    kept = _kept_violations(grade.get("must_not_violations"), _fold_alnum(answer_text), key_claims)
    must_include = _string_list(key.get("must_include"))
    met = _met_count(grade.get("must_include_results"))
    grade["verified_must_not_violations"] = kept
    grade["must_not_claim_violated"] = bool(kept)
    grade["must_include_met"] = f"{met}/{len(must_include)}"
    grade["correct"] = _derive_correct(
        violated=bool(kept),
        conclusion_ok=bool(grade.get("conclusion_matches_key")),
        n_met=met,
        n_total=len(must_include),
    )
    return grade


def _parse_grade_json(text: str) -> dict[str, Any]:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("grade response did not contain a JSON object")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("grade response JSON was not an object")
    return parsed


def _usage(payload: dict[str, Any], direct: bool) -> dict[str, Any]:
    if direct:
        return {
            "prompt_tokens": payload.get("prompt_eval_count"),
            "completion_tokens": payload.get("eval_count"),
        }
    usage = payload.get("usage")
    return usage if isinstance(usage, dict) else {}


def call_llm(target: GradeTarget, user_prompt: str) -> tuple[str, str, dict[str, Any], float]:
    started = time.time()
    schema = grade_schema()
    messages = [
        {"role": "system", "content": GRADE_SYS},
        {"role": "user", "content": user_prompt},
    ]
    if target.ollama_direct:
        payload: dict[str, Any] = {
            "model": target.model,
            "stream": False,
            "think": False,
            "format": schema["json_schema"]["schema"],
            "options": {"temperature": 0, "num_predict": 1500},
            "messages": messages,
        }
        response = httpx.post(target.url, timeout=300, json=payload)
    else:
        payload = {
            "model": target.model,
            "temperature": 0,
            "max_tokens": 1500,
            "stream": False,
            "think": False,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": schema,
            "messages": messages,
        }
        response = httpx.post(
            target.url,
            headers={"Authorization": f"Bearer {target.api_key}"},
            timeout=300,
            json=payload,
        )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise ValueError("grade endpoint did not return a JSON object")
    wall = round(time.time() - started, 2)
    if target.ollama_direct:
        message = body.get("message")
        content = message.get("content") if isinstance(message, dict) else ""
        finish = body.get("done_reason") or "stop"
        return _as_text(content), _as_text(finish) or "stop", _usage(body, True), wall
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("grade endpoint returned no choices")
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else ""
    finish = choices[0].get("finish_reason") or ""
    return _as_text(content), _as_text(finish), _usage(body, False), wall


def _grade_record(
    answer: dict[str, Any], key: dict[str, Any], corpus: Corpus, target: GradeTarget
) -> dict[str, Any]:
    question_id = str(answer["id"])
    raw_answer = answer.get("answer")
    answer_text = raw_answer if isinstance(raw_answer, str) else ""
    if answer.get("error") or not answer_text.strip():
        return {
            "id": question_id,
            "model": target.model,
            "grade": {"correct": "no", "reason": "no answer"},
        }
    quote_check = verify_quotes(answer_text, corpus)
    prompt = build_prompt(key, answer_text, quote_check)
    try:
        text, finish, usage, wall = call_llm(target, prompt)
        grade = derive_verdict(_parse_grade_json(text), answer_text, key)
    except (
        httpx.HTTPError,
        json.JSONDecodeError,
        KeyError,
        ValueError,
        OSError,
        TypeError,
    ) as exc:
        return {
            "id": question_id,
            "model": target.model,
            "grade_error": repr(exc)[:250],
            "prompt_chars": len(prompt),
            "quote_check": quote_check,
        }
    return {
        "id": question_id,
        "model": target.model,
        "grade": grade,
        "quote_check": quote_check,
        "prompt_chars": len(prompt),
        "usage": usage,
        "finish": finish,
        "wall": wall,
    }


def _print_progress(record: dict[str, Any]) -> None:
    grade = record.get("grade")
    fields = grade if isinstance(grade, dict) else {}
    print(
        f"{str(record.get('id', '')):4} | {str(fields.get('correct', 'ERR')):6} | "
        f"conc={fields.get('conclusion_matches_key')} "
        f"mi={fields.get('must_include_met')} "
        f"mn={fields.get('must_not_claim_violated')} "
        f"pchars={record.get('prompt_chars')} wall={record.get('wall')}s",
        flush=True,
    )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict) or "id" not in item:
            raise ValueError(f"{path}:{line_no} is not an object with id")
        rows.append(item)
    return rows


def _select(rows: list[dict[str, Any]], ids: str | None, only: int | None) -> list[dict[str, Any]]:
    chosen = rows
    if ids:
        want = {part.strip() for part in ids.split(",") if part.strip()}
        chosen = [row for row in chosen if str(row.get("id")) in want]
    if only is not None:
        return chosen[:only]
    return chosen


def _done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {str(row["id"]) for row in read_jsonl(path)}


def _pipeline_key() -> str:
    key = os.environ.get("PIPELINE_API_KEY", "").strip()
    if not key:
        raise ValueError("PIPELINE_API_KEY is required with --pipeline")
    return key


def _target(args: argparse.Namespace) -> GradeTarget:
    model = str(args.model)
    if args.pipeline:
        return GradeTarget(_PIPELINE_URL, _pipeline_key(), model, False)
    return GradeTarget(str(args.url), "", model, True)


def _append(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def cmd_grade(args: argparse.Namespace) -> int:
    target = _target(args)
    store = Path(args.store)
    corpus = load_corpus(store, Path(args.curated))
    print(
        f"corpus documents={len(corpus.documents)} standard_chars={len(corpus.standard.folded)}",
        file=sys.stderr,
    )
    keys = {str(row["id"]): row for row in read_jsonl(Path(args.eval_file))}
    answers = _select(read_jsonl(Path(args.answers)), args.ids, args.only)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = _done_ids(out)
    for answer in answers:
        question_id = str(answer["id"])
        if question_id in done:
            continue
        if question_id not in keys:
            print(f"{question_id}: skip, id not in eval file", file=sys.stderr)
            continue
        record = _grade_record(answer, keys[question_id], corpus, target)
        _append(out, record)
        _print_progress(record)
    return 0


def _by_id(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(row["id"]): row for row in rows}


def _grader_labels(paths: list[Path], files: list[list[dict[str, Any]]]) -> list[str]:
    raw: list[str] = []
    for path, rows in zip(paths, files, strict=True):
        models = {str(row["model"]) for row in rows if isinstance(row.get("model"), str)}
        raw.append(next(iter(models)) if len(models) == 1 else path.stem)
    counts = Counter(raw)
    labels: list[str] = []
    for path, label in zip(paths, raw, strict=True):
        labels.append(f"{label} [{path.stem}]" if counts[label] > 1 else label)
    return labels


def _question_ids(tables: list[dict[str, dict[str, Any]]]) -> list[str]:
    seen: list[str] = []
    have: set[str] = set()
    for table in tables:
        for question_id in table:
            if question_id not in have:
                have.add(question_id)
                seen.append(question_id)
    return seen


def _grade_fields(row: dict[str, Any] | None) -> dict[str, Any]:
    if row is None:
        return {}
    grade = row.get("grade")
    return grade if isinstance(grade, dict) else {}


def _verdict(row: dict[str, Any] | None) -> str:
    if row is None:
        return "missing"
    if row.get("grade_error"):
        return "err"
    correct = _grade_fields(row).get("correct")
    if correct in {"yes", "partly", "no"}:
        return str(correct)
    return "err"


def _cell(row: dict[str, Any] | None) -> GradeCell:
    fields = _grade_fields(row)
    conclusion = fields.get("conclusion_matches_key")
    must_include = fields.get("must_include_met")
    if row is None:
        reason = "missing from this file"
    elif isinstance(row.get("grade_error"), str):
        reason = str(row["grade_error"])
    else:
        reason = str(fields.get("reason") or "")
    conclusion_text = "true" if conclusion is True else "false" if conclusion is False else "-"
    return GradeCell(
        verdict=_verdict(row),
        conclusion=conclusion_text,
        must_include=str(must_include) if isinstance(must_include, str) else "-",
        reason=reason,
    )


def _print_matrix(
    question_ids: list[str], labels: list[str], cells: dict[str, dict[str, GradeCell]]
) -> None:
    width = max([6, *(len(label) for label in labels)])
    header = f"{'id':<8}" + "".join(f"{label:>{width + 2}}" for label in labels)
    print("PER-QUESTION VERDICT MATRIX")
    print(header)
    for question_id in question_ids:
        row = "".join(f"{cells[label][question_id].verdict:>{width + 2}}" for label in labels)
        print(f"{question_id:<8}{row}")


def _print_aggregate(labels: list[str], cells: dict[str, dict[str, GradeCell]]) -> None:
    print("AGGREGATE")
    for label in labels:
        counts = Counter(cell.verdict for cell in cells[label].values())
        print(
            f"{label}  yes={counts['yes']} partly={counts['partly']} "
            f"no={counts['no']} err={counts['err']} missing={counts['missing']} "
            f"n={sum(counts.values())}"
        )


def _print_disagreements(
    question_ids: list[str], labels: list[str], cells: dict[str, dict[str, GradeCell]]
) -> None:
    disagreed = [
        question_id
        for question_id in question_ids
        if len({cells[label][question_id].verdict for label in labels}) > 1
    ]
    print(f"DISAGREEMENTS {len(disagreed)}")
    if not disagreed:
        print("(none)")
        return
    for question_id in disagreed:
        print(question_id)
        for label in labels:
            cell = cells[label][question_id]
            print(
                f"  {label}: verdict={cell.verdict} "
                f"conclusion_matches_key={cell.conclusion} "
                f"must_include_met={cell.must_include}"
            )
            print(f"    reason: {cell.reason}")


def cmd_compare(args: argparse.Namespace) -> int:
    paths = [Path(path) for path in args.files]
    files = [read_jsonl(path) for path in paths]
    labels = _grader_labels(paths, files)
    tables = [_by_id(rows) for rows in files]
    question_ids = _question_ids(tables)
    cells = {
        label: {question_id: _cell(table.get(question_id)) for question_id in question_ids}
        for label, table in zip(labels, tables, strict=True)
    }
    _print_matrix(question_ids, labels, cells)
    print()
    _print_aggregate(labels, cells)
    print()
    _print_disagreements(question_ids, labels, cells)
    return 0


def cmd_quotes(args: argparse.Namespace) -> int:
    corpus = load_corpus(Path(args.store), Path(args.curated))
    print(
        f"corpus documents={len(corpus.documents)} standard_chars={len(corpus.standard.folded)}",
        file=sys.stderr,
    )
    total = 0
    verified = 0
    for answer in read_jsonl(Path(args.answers)):
        raw_answer = answer.get("answer")
        text = raw_answer if isinstance(raw_answer, str) else ""
        check = verify_quotes(text, corpus)
        total += check["total_quotes"]
        verified += check["verified_count"]
        print(
            f"{answer['id']} verified={check['verified_count']}/{check['total_quotes']} "
            f"unverified={check['unverified_count']}"
        )
    rate = verified / total if total else 0.0
    print(f"TOTAL verified={verified}/{total} rate={rate:.4f}")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m portal.modules.compliance.eval.grader_v3",
        description="Compact compliance grader: quote check, rubric grade, verdict compare.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    grade = sub.add_parser("grade", help="grade answers with one model")
    grade.add_argument("--answers", required=True, type=Path)
    grade.add_argument("--out", required=True, type=Path)
    grade.add_argument("--model", required=True)
    grade.add_argument("--eval-file", required=True, type=Path)
    grade.add_argument("--store", required=True, type=Path)
    grade.add_argument("--curated", type=Path, default=_DEFAULT_CURATED)
    grade.add_argument("--url", default=_OLLAMA_URL)
    grade.add_argument(
        "--pipeline",
        action="store_true",
        help="POST to the Pipeline chat endpoint instead of Ollama /api/chat",
    )
    grade.add_argument("--only", type=int, default=None)
    grade.add_argument("--ids", default=None)
    grade.set_defaults(func=cmd_grade)
    compare = sub.add_parser("compare", help="print the verdict matrix and disagreements")
    compare.add_argument("files", nargs="+", type=Path)
    compare.set_defaults(func=cmd_compare)
    quotes = sub.add_parser("quotes", help="deterministic quote-verification rate")
    quotes.add_argument("--answers", required=True, type=Path)
    quotes.add_argument("--store", required=True, type=Path)
    quotes.add_argument("--curated", type=Path, default=_DEFAULT_CURATED)
    quotes.set_defaults(func=cmd_quotes)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, ValueError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(f"grader_v3: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
