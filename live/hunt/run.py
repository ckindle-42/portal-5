"""Run the product investigator and write a held, provenance-bearing receipt."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import httpx
import yaml

from portal.modules.security.core.investigator import jobs, replay
from portal.modules.security.core.review.model_client import _default_base_url, _setting

REPO_ROOT = Path(__file__).resolve().parents[2]
_KEY_ITEM = re.compile(r"^\s*(\d+)\.\s+(.+?)\s*$")
_TOKEN = re.compile(r"[a-z0-9]+(?:[._@/-][a-z0-9]+)*", re.IGNORECASE)
_SEAT_KEYS = (
    "context_limit",
    "predict_limit",
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "reasoning_effort",
    "think",
    "sampling_override",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--indexes", required=True, help="comma-separated Splunk indexes")
    parser.add_argument("--start", required=True, help="window start in UTC date or epoch form")
    parser.add_argument(
        "--end", required=True, help="exclusive window end in UTC date or epoch form"
    )
    parser.add_argument("--key", type=Path, help="Markdown key with numbered items to score")
    parser.add_argument("--out", required=True, type=Path, help="JSON receipt output path")
    parser.add_argument("--temperature", type=float, help="per-run investigator temperature")
    parser.add_argument("--top-p", type=float, help="per-run investigator top_p")
    parser.add_argument("--top-k", type=int, help="per-run investigator top_k")
    parser.add_argument("--min-p", type=float, help="per-run investigator min_p")
    return parser


def _tokens(text: str) -> set[str]:
    return {match.group(0).lower() for match in _TOKEN.finditer(text)}


def _key_items(path: Path | None) -> list[dict[str, str]]:
    if path is None:
        return []
    items = [
        {"id": match.group(1), "text": match.group(2)}
        for line in path.read_text(encoding="utf-8").splitlines()
        if (match := _KEY_ITEM.match(line))
    ]
    if not items:
        raise ValueError(f"No numbered Markdown key items found in {path}")
    return items


def _key_score(record: dict[str, Any], items: list[dict[str, str]]) -> dict[str, Any] | None:
    if not items:
        return None
    cases = {int(case["number"]): case for case in record.get("cases") or []}
    results = {int(result["number"]): result for result in record.get("results") or []}
    verdicts = [v for v in record.get("verdicts") or [] if v.get("where") == "act"]
    by_case = {int(v["case"]): 0 for v in verdicts}
    scores = []
    for item in items:
        terms = _tokens(item["text"])
        choices = []
        for verdict in verdicts:
            number = int(verdict["case"])
            case = cases.get(number)
            if case is None:
                continue
            rows, row_count = [], 0
            for result_id in case.get("results") or []:
                result = results.get(int(result_id)) or {}
                answer = result.get("answer") or {}
                shown = int(result.get("shown", len(answer.get("rows") or [])))
                cited = (answer.get("rows") or [])[:shown]
                rows.extend(cited)
                row_count += len(cited)
            row_terms = terms & _tokens(json.dumps(rows, ensure_ascii=False, default=str))
            case_text = " ".join(
                [
                    str(case.get(k) or "")
                    for k in ("claim", "statement", "where", "who", "when", "open")
                ]
                + [
                    str(step.get(k) or "")
                    for step in case.get("steps") or []
                    for k in ("when", "where", "what")
                ]
            )
            case_terms = terms & _tokens(case_text)
            choices.append(
                {
                    "case": number,
                    "results": case.get("results") or [],
                    "cited_rows": row_count,
                    "row_terms": sorted(row_terms),
                    "row_term_recall": round(len(row_terms) / len(terms), 3) if terms else 0.0,
                    "case_terms": sorted(case_terms),
                    "case_term_recall": round(len(case_terms) / len(terms), 3) if terms else 0.0,
                }
            )
        best = max(
            choices,
            key=lambda c: (c["row_term_recall"], c["case_term_recall"], -c["case"]),
            default=None,
        )
        if best and best["cited_rows"] and best["row_terms"]:
            by_case[best["case"]] += 1
        scores.append({"item": item["id"], "best_act_case": best})
    return {
        "method": "Exact case-insensitive token overlap; diagnostic only, inspect cited rows manually.",
        "key_items": len(items),
        "items_with_row_overlap_in_an_act_case": sum(
            bool(
                s["best_act_case"]
                and s["best_act_case"]["cited_rows"]
                and s["best_act_case"]["row_terms"]
            )
            for s in scores
        ),
        "max_overlapping_items_in_one_act_case": max(by_case.values(), default=0),
        "act_case_overlap_counts": by_case,
        "items": scores,
    }


def _profile() -> tuple[str, str, dict[str, Any]]:
    config = yaml.safe_load((REPO_ROOT / "config/portal.yaml").read_text(encoding="utf-8"))
    workspace = jobs._workspace()
    seat = (config.get("workspaces") or {}).get(workspace) or {}
    return (
        workspace,
        str(seat.get("model_hint") or ""),
        {k: seat[k] for k in _SEAT_KEYS if k in seat},
    )


def _backend(backend_id: str) -> dict[str, Any]:
    key = _setting("PIPELINE_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    response = httpx.get(
        f"{_default_base_url()}/v1/backends", headers=headers, timeout=httpx.Timeout(15)
    )
    response.raise_for_status()
    data = response.json().get("data") or []
    match = next((b for b in data if isinstance(b, dict) and b.get("id") == backend_id), None)
    if match is None:
        raise RuntimeError(f"Pinned backend {backend_id!r} is absent from /v1/backends")
    return {k: match.get(k) for k in ("id", "type", "group", "url", "models")}


def _execute(
    start: str,
    end: str,
    indexes: tuple[str, ...],
    workspace: str,
    sampling: dict[str, float | int] | None = None,
) -> tuple[str | None, dict[str, Any], list[dict[str, Any]], str | None]:
    pins: list[dict[str, Any]] = []
    original_pin = jobs._seat_pin

    def capture_pin(seat_id: str) -> tuple[str | None, str | None]:
        backend_id, engine = original_pin(seat_id)
        if backend_id:
            pins.append(_backend(backend_id))
        return backend_id, engine

    run_id = None
    error = None
    jobs._seat_pin = capture_pin
    try:
        run_id = jobs.create(
            None,
            jobs.window_of(start, end),
            budget=25,
            model=workspace,
            parts=6,
            parallel=4,
            lead_budget=40,
            indexes=indexes,
            sampling=sampling,
        )
        jobs.resume(run_id)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        jobs._seat_pin = original_pin
        if run_id:
            try:
                jobs.hold(run_id)
            except Exception as exc:
                error = error or f"hold failed: {type(exc).__name__}: {exc}"

    return run_id, jobs.load(run_id) if run_id else {}, pins, error


def _run(args: argparse.Namespace, items: list[dict[str, str]]) -> dict[str, Any]:
    workspace, configured_model, seat = _profile()
    sampling = {
        key: value
        for key, value in {
            "temperature": args.temperature,
            "top_p": args.top_p,
            "top_k": args.top_k,
            "min_p": args.min_p,
        }.items()
        if value is not None
    }
    indexes = tuple(dict.fromkeys(i.strip() for i in args.indexes.split(",") if i.strip()))
    if not indexes:
        raise ValueError("--indexes must name at least one Splunk index")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    started = dt.datetime.now(dt.UTC).isoformat()
    run_id, record, pins, error = _execute(
        args.start, args.end, indexes, workspace, sampling or None
    )
    replay_result = None
    if record.get("status") == "complete":
        try:
            replay_result = replay.replay(record)
        except Exception as exc:
            replay_result = {"error": f"{type(exc).__name__}: {exc}"}
    engine_types = {str(pin.get("type") or "unknown") for pin in pins}
    verdicts = record.get("verdicts") or []
    receipt = {
        "schema": 1,
        "id": run_id,
        "record": str(jobs.directory(run_id) / "record.json") if run_id else None,
        "status": record.get("status", "failed" if error else "not_started"),
        "hold": bool(record.get("hold")),
        "code": commit,
        "model": str(record.get("model") or configured_model),
        "engine": next(iter(engine_types))
        if len(engine_types) == 1
        else ("mixed" if engine_types else None),
        "pinned_backends": pins,
        "seat_settings": {"workspace": workspace, "configured_model": configured_model, **seat},
        "run_settings": {
            k: record.get(k)
            for k in (
                "source",
                "window",
                "budget",
                "lead_budget",
                "max_parts",
                "parallel",
                "challenge",
                "sampling",
            )
        },
        "verdict_counts": {
            where: sum(v.get("where") == where for v in verdicts)
            for where in ("act", "decide", "ordinary", "unchallenged", "context")
        },
        "cases": [
            {
                key: verdict.get(key)
                for key in ("case", "claim", "says", "where", "results", "cited_nothing")
            }
            for verdict in verdicts
        ],
        "key_file": str(args.key.resolve()) if args.key else None,
        "replay": replay_result,
        "key_score": _key_score(record, items),
        "started_at": started,
        "finished_at": dt.datetime.now(dt.UTC).isoformat(),
    }
    if error or record.get("error"):
        receipt["error"] = error or record["error"]
    return receipt


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        items = _key_items(args.key)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        receipt = _run(args, items)
        args.out.write_text(
            json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError, RuntimeError, httpx.HTTPError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    replay_ok = (receipt.get("replay") or {}).get("replay") == "re-derived consistently"
    provenance_ok = bool(receipt.get("pinned_backends")) and bool(receipt.get("engine"))
    return int(
        not (receipt["status"] == "complete" and receipt["hold"] and replay_ok and provenance_ok)
    )


if __name__ == "__main__":
    raise SystemExit(main())
