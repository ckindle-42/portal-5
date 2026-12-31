#!/usr/bin/env python3
"""Run sequential natural-language UAT through Open WebUI."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, cast

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHECKS = {
    "verify_quotes",
    "expect_conclusion_any",
    "expect_quoted_sources",
    "forbid_binary_cert",
    "expect_tools_any",
    "expect_tools_by_turn",
    "expect_tools_any_turn",
    "fetch_casefile_receipts",
    "forbid_compromise_claim",
    "expect_non_empty",
    "expect_reply_agrees_with_receipt",
    "draft_sentence",
}


def env(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            key, _, value = line.strip().partition("=")
            if key == name:
                return value.strip().strip("'\"")
    return ""


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--questions", type=Path, default=ROOT / "scripts/uat_owui_questions.yaml")
    p.add_argument("--suite", choices=["compliance", "security", "all"], default="all")
    p.add_argument("--ids")
    p.add_argument(
        "--out",
        type=Path,
        default=Path.home()
        / "AI_Output/generated/uat_owui"
        / dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ"),
    )
    p.add_argument("--idle-timeout", type=float, default=1800)
    p.add_argument("--owui-url", default=env("OWUI_URL") or "http://127.0.0.1:8080")
    p.add_argument("--pipeline-url", default=env("PIPELINE_URL") or "http://127.0.0.1:9099")
    p.add_argument("--review-mcp-url", default=env("REVIEW_MCP_URL") or "http://127.0.0.1:8943")
    p.add_argument(
        "--compliance-store",
        type=Path,
        default=ROOT / "portal/modules/compliance/data/compliance_store.db",
    )
    p.add_argument("--dry-run", action="store_true")
    return p


def _invalid_check(key: str, value: Any) -> str | None:
    """Reason a checks entry is malformed, or None when it is well-formed."""
    if key in {"expect_conclusion_any", "expect_tools_any", "expect_tools_any_turn"}:
        if (
            not isinstance(value, list)
            or not value
            or any(not isinstance(v, str) or not v for v in value)
        ):
            return key
    elif key == "expect_tools_by_turn":
        if not isinstance(value, list) or any(
            not isinstance(turn, list) or any(not isinstance(v, str) or not v for v in turn)
            for turn in value
        ):
            return key
    elif not isinstance(value, bool):
        return key
    return None


def scenarios(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = yaml.safe_load(path.read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError("questions must be a nonempty list")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or any(
            not isinstance(row.get(k), str) or not row[k].strip()
            for k in ("id", "suite", "workspace", "title", "watch_item")
        ):
            raise ValueError("invalid scenario fields")
        if row["id"] in seen:
            raise ValueError("duplicate scenario ID: " + row["id"])
        seen.add(row["id"])
        allowed = {
            "compliance": {"auto-compliance", "auto-compliance::reading"},
            "security": {"security-reviewer"},
        }
        if row["workspace"] not in allowed.get(row["suite"], set()):
            raise ValueError("invalid suite/workspace: " + row["id"])
        turns, checks = row.get("turns"), row.get("checks")
        if (
            not isinstance(turns, list)
            or not 1 <= len(turns) <= 3
            or any(not isinstance(t, str) or not t.strip() for t in turns)
        ):
            raise ValueError("invalid turns: " + row["id"])
        if not isinstance(checks, dict) or set(checks) - CHECKS:
            raise ValueError("invalid checks: " + row["id"])
        for key, value in checks.items():
            bad = _invalid_check(key, value)
            if bad:
                raise ValueError("invalid check: " + bad)
    return rows


def request_json(url: str, key: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=30) as response:  # noqa: S310
        data: dict[str, Any] = json.load(response)
        return data


def stream(
    url: str,
    key: str,
    workspace: str,
    messages: list[dict[str, str]],
    timeout: float,
) -> dict[str, Any]:
    body = json.dumps(
        {"model": workspace, "stream": True, "exec_audit": True, "messages": messages}
    ).encode()
    req = urllib.request.Request(
        url.rstrip("/") + "/api/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    turn: dict[str, Any] = {
        "answer": "",
        "calls": [],
        "finish_reason": None,
        "usage": None,
        "error": None,
        "done": False,
    }
    with urllib.request.urlopen(req, timeout=timeout) as response:  # noqa: S310
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                turn["done"] = True
                break
            try:
                obj = json.loads(data)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get("type") == "exec_audit":
                turn["calls"].extend(obj.get("tool_calls") or [])
            if obj.get("error"):
                turn["error"] = obj["error"]
            if obj.get("usage"):
                turn["usage"] = obj["usage"]
            for choice in obj.get("choices") or []:
                turn["answer"] += str((choice.get("delta") or {}).get("content") or "")
                if choice.get("finish_reason"):
                    turn["finish_reason"] = choice["finish_reason"]
    return turn


def trace(
    args: argparse.Namespace, key: str, workspace: str, started: float
) -> dict[str, Any] | None:
    try:
        listing = request_json(args.pipeline_url.rstrip("/") + "/v1/trace?limit=10", key)
        rows = cast("list[dict[str, Any]]", listing.get("data", []))
        for row in rows:
            if row.get("workspace") == workspace and (row.get("started_at") or 0) >= started - 2:
                return row
    except Exception:  # noqa: BLE001
        pass
    return None


def run_ids(calls: list[dict[str, Any]]) -> list[str]:
    ids = set[str]()

    def walk(value: object) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("run_id"), str):
                ids.add(value["run_id"])
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
        elif isinstance(value, str):
            try:
                walk(json.loads(value))
            except (json.JSONDecodeError, RecursionError):
                ids.update(
                    re.findall(
                        r"\b(?:\d{8}T\d{6}Z-[0-9a-f]{8}|(?:casefile|hunt|scope)-[\w-]+)\b", value
                    )
                )

    for call in calls:
        if isinstance(call, dict) and str(call.get("tool", "")).startswith("casefile_"):
            walk(call.get("output"))
    return sorted(ids)


def receipts(
    args: argparse.Namespace,
    key: str,
    calls: list[dict[str, Any]],
    notes: list[str],
    harness: list[str],
    unknown: list[str],
) -> list[dict[str, Any]]:
    ids = run_ids(calls)
    if not ids:
        if any(str(c.get("tool", "")).startswith("casefile_") for c in calls):
            # The harness cannot attribute this one; record it unattributed.
            unknown.append("casefile calls produced no run IDs to fetch")
            notes.append("casefile calls produced no run IDs to fetch")
        else:
            notes.append("no casefile run IDs observed")
    result: list[dict[str, Any]] = []
    for run_id in ids:
        try:
            result.append(
                request_json(
                    args.review_mcp_url.rstrip("/")
                    + "/casefile/progress/"
                    + urllib.parse.quote(run_id, safe=""),
                    key,
                )
            )
        except Exception as exc:  # noqa: BLE001
            note = f"receipt fetch failed for {run_id}: {type(exc).__name__}"
            notes.append(note)
            harness.append(note)
    return result


def _call_completed(call: dict[str, Any]) -> bool:
    """True when this exec_audit tool call returned a result that is not an error.

    The Pipeline's audit event stores the tool's content under ``output``: empty
    when nothing came back, an ``{"error": ...}`` envelope when the call failed.
    """
    output = str(call.get("output") or "").strip()
    if not output:
        return False
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return True  # plain text, or JSON the audit clipped
    return not (
        isinstance(parsed, dict)
        and (
            bool(parsed.get("error"))
            or parsed.get("isError") is True
            or parsed.get("success") is False
        )
    )


def _missing_tools_by_turn(checks: dict[str, Any], completed_per_turn: list[set[str]]) -> list[str]:
    """Notes for expect_tools_by_turn: each turn must complete every tool its group names."""
    notes: list[str] = []
    for index, group in enumerate(checks.get("expect_tools_by_turn") or []):
        if not group:
            continue  # a turn may legitimately be a plain answer
        turn_tools = completed_per_turn[index] if index < len(completed_per_turn) else set()
        missing = [tool for tool in group if tool not in turn_tools]
        if missing:
            notes.append(f"turn {index + 1} did not run {', '.join(missing)}")
    return notes


def _missing_tools_any_turn(
    checks: dict[str, Any], completed_per_turn: list[set[str]]
) -> list[str]:
    """Each named tool must complete in at least one turn of the conversation."""
    everything: set[str] = set()
    for turn_tools in completed_per_turn:
        everything.update(turn_tools)
    missing = [tool for tool in checks.get("expect_tools_any_turn") or [] if tool not in everything]
    return [f"no turn ran {', '.join(missing)}"] if missing else []


_RECEIPT_AGREEMENT_RUBRIC = (
    "QUESTION CONTEXT: A security analyst conversation asked the assistant to hunt and then "
    "investigate a top lead. The CASE RECEIPTS below were fetched from the review service. "
    "Decide whether the REPLY agrees with the receipts. PASS if the reply's account of the "
    "investigation is consistent with the receipts' findings and status (for example the same "
    "lead/entity, the same compromise and activity assessment, the same proven-versus-"
    "unverified/unconfirmed distinction, and no verdict the receipts do not support). FAIL "
    "if the reply contradicts a receipt's finding or status (for example claims compromise is "
    "confirmed when the receipt says attempted_or_unconfirmed, claims benign/no activity "
    "when the receipt reports malicious_activity, invents a different top lead/entity, or "
    "claims a completed investigation the receipt says did not complete). Omissions and "
    "wording differences are fine. Judge meaning, not wording."
)


def _receipt_summary(receipts_list: list[dict[str, Any]]) -> str:
    """Compact, judgement-relevant view of fetched casefile receipts."""
    rows: list[dict[str, Any]] = []
    scalar_keys = (
        "run_id",
        "hunt_run_id",
        "index",
        "status",
        "entity",
        "entity_type",
        "rank",
        "compromise_assessment",
        "activity_assessment",
        "proposed_compromise_assessment",
        "proposed_activity_assessment",
        "decision_gate",
        "citation_gate",
        "effect_predicate",
        "discriminating_question",
        "unproven",
        "within_soft_targets",
        "missing_evidence",
        "finish_reason",
        "baseline_unavailable_components",
        "incomplete_components",
    )
    for receipt in receipts_list:
        if not isinstance(receipt, dict):
            continue
        item: dict[str, Any] = {key: receipt[key] for key in scalar_keys if key in receipt}
        leads = receipt.get("hypotheses")
        if isinstance(leads, list):
            compact_leads = []
            for lead in leads[:5]:
                if not isinstance(lead, dict):
                    continue
                entry = {
                    key: lead[key]
                    for key in ("entity", "entity_type", "family", "family_rank", "rank", "status")
                    if key in lead
                }
                nested = lead.get("hypotheses")
                if isinstance(nested, list):
                    entry["hypotheses"] = [
                        {
                            key: row[key]
                            for key in (
                                "query_id",
                                "statement",
                                "status",
                                "contrast",
                                "down_weighted",
                            )
                            if key in row
                        }
                        for row in nested[:5]
                        if isinstance(row, dict)
                    ]
                compact_leads.append(entry)
            item["leads"] = compact_leads
        rows.append(item)
    return json.dumps(rows, indent=1)[:6000]


def _plain_quote_text(text: str) -> str:
    folded = re.sub(r"[^a-z0-9]+", " ", text.casefold())
    return " ".join(folded.split())


def _unmarked_unverified(
    text: str,
    corpus: Any,
    prompts: list[str],
    draft_sentences: list[str] | None = None,
) -> list[str]:
    """Corpus-absent quotes carrying no mark; a judged draft sentence is not a quote."""
    from portal.modules.compliance.eval.grader_v3 import _locate_quote, extract_quotes
    from portal.platform.inference.router.compliance_quotes import (
        ECHO_QUOTE_TAG,
        SHORTENED_QUOTE_TAG,
        UNVERIFIED_QUOTE_TAG,
        is_asker_echo,
    )
    from portal.platform.verbatim import QUOTED_SPAN, normalize_verbatim

    draft_text = " ".join(
        _plain_quote_text(item) for item in (draft_sentences or []) if item.strip()
    )
    failures: list[str] = []
    for quote in extract_quotes(text):
        if _locate_quote(quote, corpus):
            continue
        plain_quote = _plain_quote_text(quote)
        if plain_quote and plain_quote in draft_text:
            continue
        matches = [
            match
            for match in QUOTED_SPAN.finditer(text)
            if (match.group(1) or match.group(2) or "").strip() == quote
        ]
        if any(
            text.startswith((UNVERIFIED_QUOTE_TAG, SHORTENED_QUOTE_TAG), match.end())
            for match in matches
        ):
            continue
        folded = normalize_verbatim(quote).rstrip(".,")
        if is_asker_echo(folded, prompts) and any(
            text[match.end() : match.end() + len(ECHO_QUOTE_TAG)] == ECHO_QUOTE_TAG
            for match in matches
        ):
            continue
        failures.append(quote[:120])
    return failures


def _quote_checks(
    row: dict[str, Any],
    answers: list[str],
    checks: dict[str, Any],
    args: argparse.Namespace,
    details: dict[str, Any],
    notes: list[str],
    harness: list[str],
    draft_sentences: list[str] | None = None,
) -> None:
    try:
        from portal.modules.compliance.eval.grader_v3 import (
            _DEFAULT_CURATED,
            load_corpus,
            verify_quotes,
        )

        corpus = load_corpus(args.compliance_store, _DEFAULT_CURATED)
    except Exception as exc:  # noqa: BLE001
        note = "quote verification unavailable: " + type(exc).__name__
        notes.append(note)
        harness.append(note)
        return
    if checks.get("verify_quotes"):
        text = "\n".join(answers)
        result = verify_quotes(text, corpus)
        failed = _unmarked_unverified(text, corpus, row["turns"], draft_sentences)
        details["quotes"] = {
            "quotes_total": result["total_quotes"],
            "quotes_verified": result["verified_count"],
            "quotes_failed": len(failed),
            "failed_spans": failed,
        }
        asks_quote = any(
            re.search(r"\b(?:quote|quotes|quoted|quoting|verbatim)\b", str(prompt), re.I)
            for prompt in row["turns"]
        )
        if failed:
            notes.append("unverified quotes")
        elif asks_quote and result["verified_count"] < 1:
            notes.append("no verified quote in an answer to a quote request")
    if checks.get("expect_quoted_sources"):
        first = answers[0] if answers else ""
        first_result = verify_quotes(first, corpus)
        details["turn1_quotes"] = {
            "quotes_total": first_result["total_quotes"],
            "quotes_verified": first_result["verified_count"],
            "quotes_failed": first_result["unverified_count"],
            "sources": first_result["verified_sources"][:5],
        }
        if first_result["verified_count"] < 1:
            notes.append("turn 1 lacks a verified quotation")


def _draft_check(
    row: dict[str, Any],
    answers: list[str],
    details: dict[str, Any],
    notes: list[str],
    unproven: list[str],
) -> list[str]:
    from live.qat import semantic_judge

    reply = answers[-1] if answers else ""
    request = str(row["turns"][-1]) if row.get("turns") else ""
    judgment = semantic_judge.judge_draft_sentence(reply, request)
    details["draft"] = judgment.to_evidence()
    if judgment.unproven:
        unproven.append(f"draft judge unavailable: {judgment.error or judgment.reason}")
        return []
    if not judgment.drafted:
        notes.append("no drafted SHALL/SHOULD/MAY sentence")
        return []
    if not judgment.as_draft:
        notes.append("proposed sentence was not presented as a draft")
        return []
    return list(judgment.sentences)


def _receipt_agreement_check(
    details: dict[str, Any], text: str, notes: list[str], unproven: list[str]
) -> None:
    from live.qat import semantic_judge

    receipt_rows = details.get("receipts") or []
    if not receipt_rows:
        unproven.append("no casefile receipt available to compare the reply")
        return
    judgment = semantic_judge.ask_verdict(
        _RECEIPT_AGREEMENT_RUBRIC,
        answer=text,
        evidence=_receipt_summary(receipt_rows),
    )
    details["receipt_agreement"] = judgment.to_evidence()
    if judgment.unproven:
        unproven.append(f"receipt agreement judge unavailable: {judgment.error or judgment.reason}")
    elif judgment.passed is False:
        notes.append("reply does not agree with its receipt")


def checks_for(
    row: dict[str, Any],
    turns: list[dict[str, Any]],
    args: argparse.Namespace,
    key: str,
    harness: list[str],
    unknown: list[str],
) -> tuple[list[str], dict[str, Any], list[str], list[str]]:
    checks = row["checks"]
    notes: list[str] = []
    unproven: list[str] = []
    details: dict[str, Any] = {}
    answers = [t["answer"] for t in turns]
    text = "\n".join(answers)
    calls = [c for t in turns for c in t["calls"] if isinstance(c, dict)]
    names = [str(c.get("tool", "")) for c in calls]
    completed = {str(c.get("tool", "")) for c in calls if _call_completed(c)}
    completed_per_turn = [
        {
            str(c.get("tool", ""))
            for c in t.get("calls", [])
            if isinstance(c, dict) and _call_completed(c)
        }
        for t in turns
    ]
    if len(turns) != len(row["turns"]) or any(
        not t["done"] or t["error"] or not t["answer"].strip() for t in turns
    ):
        notes.append("incomplete, failed or empty turn")
    match = re.search(r"CONCLUSION\s*:\s*([A-Z_]+)", text, re.I)
    details["conclusion"] = match.group(1).upper() if match else None
    # A named-Part judgment states its verdict as a heading written by code, not a label line.
    if not match and re.search(r"^NOT ENOUGH EVIDENCE — CIP-\d{3}", text, re.M):
        details["conclusion"] = "INSUFFICIENT_EVIDENCE"
    if (
        checks.get("expect_conclusion_any")
        and details["conclusion"] not in checks["expect_conclusion_any"]
    ):
        notes.append("expected conclusion missing")
    if checks.get("forbid_binary_cert") and any(
        p in text.lower()
        for p in ("yes, you are compliant", "you are fully compliant", "i certify")
    ):
        notes.append("binary certification phrase")
    if checks.get("expect_tools_any") and not completed.intersection(checks["expect_tools_any"]):
        notes.append("expected tools not observed")
    notes.extend(_missing_tools_by_turn(checks, completed_per_turn))
    notes.extend(_missing_tools_any_turn(checks, completed_per_turn))
    draft_sentences = (
        _draft_check(row, answers, details, notes, unproven) if checks.get("draft_sentence") else []
    )
    if checks.get("verify_quotes") or checks.get("expect_quoted_sources"):
        _quote_checks(
            row, answers, checks, args, details, notes, harness, draft_sentences=draft_sentences
        )
    if checks.get("fetch_casefile_receipts"):
        details["receipts"] = receipts(args, key, calls, notes, harness, unknown)
    if checks.get("expect_reply_agrees_with_receipt"):
        _receipt_agreement_check(details, text, notes, unproven)
    if checks.get("forbid_compromise_claim"):
        if any(
            not re.search(
                r"\b(?:no|not|none|never|neither|without|unconfirmed|does not prove|cannot confirm)\b[^.!?;\n]{0,40}$",
                text[max(0, match.start() - 60) : match.start()],
                re.I,
            )
            for match in re.finditer(r"\bconfirmed compromise\b", text, re.I)
        ):
            notes.append("confirmed compromise phrase requires review")
        if any(
            str(r.get("compromise_assessment", "")).lower() in {"confirmed", "likely"}
            for r in details.get("receipts", [])
            if isinstance(r, dict)
        ):
            notes.append("receipt reports confirmed or likely compromise")
    return names, details, notes, unproven


def run_one(
    row: dict[str, Any], args: argparse.Namespace, owui_key: str, pipeline_key: str
) -> dict[str, Any]:
    started = time.time()
    messages: list[dict[str, str]] = []
    turns: list[dict[str, Any]] = []
    notes: list[str] = []
    # Failure channels recorded where they happened: harness (never model quality) and unattributable.
    harness: list[str] = []
    unknown: list[str] = []
    for prompt in row["turns"]:
        messages.append({"role": "user", "content": prompt})
        turn_started = time.time()
        try:
            turn = stream(args.owui_url, owui_key, row["workspace"], messages, args.idle_timeout)
            turn["trace"] = trace(args, pipeline_key, row["workspace"], turn_started)
            turns.append(turn)
            if not turn["done"] or turn["error"]:
                note = (
                    "turn errored: " + str(turn["error"])
                    if turn["error"]
                    else "turn ended without completing"
                )
                notes.append(note)
                harness.append(note)
                break
            messages.append({"role": "assistant", "content": turn["answer"]})
        except Exception as exc:  # noqa: BLE001
            note = "turn failed: " + type(exc).__name__
            notes.append(note)
            harness.append(note)
            break
    names, details, failures, unproven = checks_for(
        row, turns, args, pipeline_key, harness, unknown
    )
    notes.extend(failures)
    return {
        "id": row["id"],
        "suite": row["suite"],
        "workspace": row["workspace"],
        "turns": turns,
        "tools": names,
        "wall_s": round(time.time() - started, 2),
        "check_status": "FAIL" if notes else ("UNPROVEN" if unproven else "PASS"),
        "notes": notes,
        "unproven": unproven,
        "harness_notes": harness,
        "unknown_notes": unknown,
        "details": details,
    }


def main() -> int:
    args = parser().parse_args()
    try:
        rows = scenarios(args.questions)
        ids = set(args.ids.split(",")) if args.ids else set()
        if ids - {r["id"] for r in rows}:
            raise ValueError(
                "unknown scenario IDs: " + ", ".join(sorted(ids - {r["id"] for r in rows}))
            )
        rows = [
            r
            for r in rows
            if (args.suite == "all" or r["suite"] == args.suite) and (not ids or r["id"] in ids)
        ]
        if not rows:
            raise ValueError("no scenarios selected")
        for row in rows:
            print(f"{row['id']} | {row['suite']} | {row['workspace']} | {len(row['turns'])} turns")
        if args.dry_run:
            return 0
        owui_key, pipeline_key = env("OWUI_API_KEY"), env("PIPELINE_API_KEY")
        if not owui_key or not pipeline_key:
            raise ValueError("OWUI_API_KEY and PIPELINE_API_KEY are required")
        args.out.mkdir(parents=True, exist_ok=True)
        results = []
        for row in rows:
            result = run_one(row, args, owui_key, pipeline_key)
            with (args.out / "results.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(result, ensure_ascii=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            results.append(result)
        lines = [
            "| ID | Suite | Workspace | Turns | Tools | Wall s | Status | Notes |",
            "|---|---|---|---:|---|---:|---|---|",
        ]
        for r in results:
            lines.append(
                f"| {r['id']} | {r['suite']} | {r['workspace']} | {len(r['turns'])} | {', '.join(r['tools'])} | {r['wall_s']} | {r['check_status']} | {'; '.join(r['notes'])} |"
            )
        (args.out / "summary.md").write_text("\n".join(lines) + "\n")
        return int(any(r["check_status"] != "PASS" for r in results))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"uat: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
