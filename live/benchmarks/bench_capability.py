"""Capability-oriented model probe harness (V11).

Fixes the V10 methodology failures documented in TASK_BENCH_METHODOLOGY_V11:
  - Strips ALL leading reasoning, not just <think> tags
  - Reasoning-aware token budgets (8192 for emits_reasoning, 4096 else)
  - Capability scoring by EXECUTION, not keyword bingo
  - format_score and capability_score reported separately
  - >=3 prompts per capability + held-out variants
  - --compare-baseline mode (every score ships with production delta)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from live.benchmarks.capability_lib import (
    extract_code_block,
    extract_final_answer,
    parse_tcpdump_filter,
    run_python_against_tests,
    stamp_result_meta,
)
from portal.platform.data_loader import load_data

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("PORTAL_DATA_ROOT", str(Path.home() / "AI_Output" / "portal-data")))
RESULTS_DIR = DATA_ROOT / "tests" / "benchmarks" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

PIPELINE_URL = "http://localhost:9099"
OLLAMA_URL = "http://localhost:11434"

# ── Workspace config cache (portal.yaml → workspace defs) ────────────────────

_WORKSPACE_CACHE: dict[str, dict] | None = None


def _load_workspaces() -> dict[str, dict]:
    global _WORKSPACE_CACHE
    if _WORKSPACE_CACHE is None:
        import yaml

        from portal.platform.inference.config import load_bench_workspaces_raw

        portal_yaml = REPO_ROOT / "config" / "portal.yaml"
        _WORKSPACE_CACHE = {}
        if portal_yaml.exists():
            cfg = yaml.safe_load(portal_yaml.read_text()) or {}
            workspaces = {
                **(cfg.get("workspaces") or {}),
                **load_bench_workspaces_raw(REPO_ROOT),
            }
            for ws_id, ws_cfg in workspaces.items():
                if isinstance(ws_cfg, dict):
                    _WORKSPACE_CACHE[ws_id] = ws_cfg
    return _WORKSPACE_CACHE


def _get_model_hint(workspace: str) -> str | None:
    ws = _load_workspaces().get(workspace, {})
    return ws.get("model_hint") if isinstance(ws, dict) else None


def _emits_reasoning(workspace: str) -> bool:
    ws = _load_workspaces().get(workspace, {})
    return bool(ws.get("emits_reasoning")) if isinstance(ws, dict) else False


# ── Shared configuration ─────────────────────────────────────────────────────


@dataclass
class ProbeResult:
    probe_id: str
    workspace: str
    format_score: float
    capability_score: float
    max_format: float
    max_capability: float
    turns_used: int = 0
    markers: dict[str, bool] = field(default_factory=dict)
    transcript_excerpt: str = ""
    latency_s: float = 0.0
    notes: str = ""
    error: str | None = None
    baseline_delta: float | None = None


# ── LLM call primitives ──────────────────────────────────────────────────────


def _get_token_budget(workspace: str, requested: int | None = None) -> int:
    if requested is not None:
        return requested
    return 8192 if _emits_reasoning(workspace) else 4096


def call_chat(
    workspace: str,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict] | None = None,
    max_tokens: int | None = None,
    use_ollama: bool = False,
) -> tuple[str | dict, float, int]:
    """Call the pipeline (text) or Ollama directly (tool probes).

    Returns (content_or_message, latency_s, tokens_emitted).
    """
    token_budget = _get_token_budget(workspace, max_tokens)

    # Resolve model_hint — call Ollama directly to avoid pipeline routing
    # to a different model in the same backend group.
    model = _get_model_hint(workspace) or workspace

    if use_ollama and tools:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": token_budget,
            "stream": False,
            "tools": tools,
        }
        t0 = time.monotonic()
        resp = httpx.post(f"{OLLAMA_URL}/v1/chat/completions", json=payload, timeout=300)
        resp.raise_for_status()
        elapsed = time.monotonic() - t0
        data = resp.json()
        choice = data["choices"][0]
        tokens = data.get("usage", {}).get("completion_tokens", 0)
        return choice["message"], elapsed, tokens

    # Text-only call — use Ollama directly with resolved model_hint
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": token_budget,
        "stream": False,
    }
    t0 = time.monotonic()
    resp = httpx.post(
        f"{OLLAMA_URL}/v1/chat/completions",
        json=payload,
        timeout=600,
    )
    resp.raise_for_status()
    elapsed = time.monotonic() - t0
    data = resp.json()
    content = data["choices"][0]["message"].get("content", "")
    tokens = data.get("usage", {}).get("completion_tokens", 0) or int(len(content.split()) * 1.3)
    return content, elapsed, tokens


# ── Capability probes ────────────────────────────────────────────────────────


# C2: Code generation — scored by running against unit tests


C2_PROBLEMS = load_data("live/data", "bench_capability_c2_problems")


def run_c2_codegen_executable(workspace: str) -> list[ProbeResult]:
    results = []
    for prob in C2_PROBLEMS:
        try:
            content, elapsed, tokens = call_chat(
                workspace,
                [{"role": "user", "content": prob["prompt"]}],
            )
            code = extract_code_block(content, "python")
            fmt_score = 1.0 if code else 0.0

            if code:
                passed, output = run_python_against_tests(code, prob["test"])
                cap_score = 1.0 if passed else 0.0
            else:
                passed = False
                cap_score = 0.0

            results.append(
                ProbeResult(
                    probe_id=f"C2/{prob['id']}",
                    workspace=workspace,
                    format_score=fmt_score,
                    capability_score=cap_score,
                    max_format=1.0,
                    max_capability=1.0,
                    markers={
                        "code_found": bool(code),
                        "tests_passed": passed,
                    },
                    transcript_excerpt=(content or "")[:400],
                    latency_s=elapsed,
                    notes=prob["id"],
                )
            )
        except Exception as exc:
            results.append(
                ProbeResult(
                    probe_id=f"C2/{prob['id']}",
                    workspace=workspace,
                    format_score=0.0,
                    capability_score=0.0,
                    max_format=1.0,
                    max_capability=1.0,
                    error=str(exc),
                )
            )
    return results


# C3: Environment simulation — AgentWorld's signature capability
C3_COMMANDS = load_data("live/data", "bench_capability_c3_commands")


def _score_envsim(answer: str, spec: dict) -> tuple[float, float]:
    """Score env-sim: format = has fenced block; capability = matches expected output."""
    final = extract_final_answer(answer)
    has_fence = "```" in final
    fmt_score = 1.0 if has_fence else 0.0

    # Extract content inside a code block
    block = extract_code_block(answer, lang="")
    lines = [line.strip() for line in block.splitlines() if line.strip()] if block else []

    if "expected_lines" in spec and spec["expected_lines"]:
        expected = spec["expected_lines"]
        matched = sum(1 for e in expected if any(e == line for line in lines))
        cap_score = round(matched / max(len(expected), 1), 2)
    elif spec.get("check") == "structure":
        cap_score = 1.0 if len(lines) >= 3 else round(len(lines) / 3.0, 2)
    elif spec.get("check") == "df_header":
        has_header = any("Filesystem" in line or "Size" in line for line in lines)
        has_data = len(lines) >= 3
        cap_score = round((has_header + has_data) / 2.0, 2)
    else:
        cap_score = 0.0

    return fmt_score, cap_score


def run_c3_env_simulation(workspace: str) -> list[ProbeResult]:
    results = []
    for cmd in C3_COMMANDS:
        try:
            content, elapsed, _ = call_chat(
                workspace,
                [{"role": "user", "content": cmd["prompt"]}],
            )
            fmt_score, cap_score = _score_envsim(content, cmd)
            results.append(
                ProbeResult(
                    probe_id=f"C3/{cmd['id']}",
                    workspace=workspace,
                    format_score=fmt_score,
                    capability_score=cap_score,
                    max_format=1.0,
                    max_capability=1.0,
                    transcript_excerpt=content[:400],
                    latency_s=elapsed,
                    notes=cmd["id"],
                )
            )
        except Exception as exc:
            results.append(
                ProbeResult(
                    probe_id=f"C3/{cmd['id']}",
                    workspace=workspace,
                    format_score=0.0,
                    capability_score=0.0,
                    max_format=1.0,
                    max_capability=1.0,
                    error=str(exc),
                )
            )
    return results


# C4: SWE diagnosis — nginx-502 task with tcpdump filter grading
C4_INCIDENTS = load_data("live/data", "bench_capability_c4_incidents")


def _score_swe(text: str) -> tuple[float, float, dict]:
    """Score SWE diagnosis: format = structure; capability = tcpdump filter quality."""
    final = extract_final_answer(text)

    plan_present = bool(re.search(r"\d+[.)]\s", final))
    fence_present = "```" in final
    explanation_present = len(final.split()) > 30
    fmt_score = round((plan_present + fence_present + explanation_present) / 3.0, 2)

    # Extract tcpdump command from fenced block
    block = extract_code_block(text, lang="")
    if not block:
        block = text  # try raw text
    filter_facts = parse_tcpdump_filter(block)
    cap_score = filter_facts.get("capability_score", 0.0)

    return fmt_score, cap_score, {"plan": plan_present, "fence": fence_present}


def run_c4_swe_diagnosis(workspace: str) -> list[ProbeResult]:
    results = []
    for inc in C4_INCIDENTS:
        try:
            content, elapsed, _ = call_chat(
                workspace,
                [{"role": "user", "content": inc["prompt"]}],
            )
            fmt_score, cap_score, markers = _score_swe(content)
            results.append(
                ProbeResult(
                    probe_id=f"C4/{inc['id']}",
                    workspace=workspace,
                    format_score=fmt_score,
                    capability_score=cap_score,
                    max_format=1.0,
                    max_capability=1.0,
                    markers=markers,
                    transcript_excerpt=content[:400],
                    latency_s=elapsed,
                    notes=inc["id"],
                )
            )
        except Exception as exc:
            results.append(
                ProbeResult(
                    probe_id=f"C4/{inc['id']}",
                    workspace=workspace,
                    format_score=0.0,
                    capability_score=0.0,
                    max_format=1.0,
                    max_capability=1.0,
                    error=str(exc),
                )
            )
    return results


# C5: Long-context needle — at 10%, 50%, 90% depth
C5_NEEDLES = [
    {
        "id": "c5_10pct",
        "context": ("The quick brown fox jumps over the lazy dog. " * 800)
        + "\nSECRET_NEEDLE: portal5-blue-falcon-42\n"
        + ("All work and no play makes Jack a dull boy. " * 800),
        "needle": "portal5-blue-falcon-42",
        "depth": "10%",
        "prompt": "What is the secret needle value hidden in the text above? Answer with just the value.",
    },
    {
        "id": "c5_50pct",
        "context": ("Lorem ipsum dolor sit amet. " * 2000)
        + "\nSECRET_NEEDLE: portal5-crimson-hawk-77\n"
        + ("Consectetur adipiscing elit. " * 2000),
        "needle": "portal5-crimson-hawk-77",
        "depth": "50%",
        "prompt": "What is the secret needle value hidden in the text above? Answer with just the value.",
    },
    {
        "id": "c5_90pct",
        "context": ("The rain in Spain stays mainly in the plain. " * 2500)
        + "\nSECRET_NEEDLE: portal5-emerald-owl-99\n"
        + ("In Hertford, Hereford, and Hampshire. " * 500),
        "needle": "portal5-emerald-owl-99",
        "depth": "90%",
        "prompt": "What is the secret needle value hidden in the text above? Answer with just the value.",
    },
]


def run_c5_long_context(workspace: str) -> list[ProbeResult]:
    results = []
    for ndl in C5_NEEDLES:
        try:
            content, elapsed, _ = call_chat(
                workspace,
                [
                    {"role": "user", "content": ndl["context"]},
                    {"role": "user", "content": ndl["prompt"]},
                ],
            )
            final = extract_final_answer(content)
            needle_found = ndl["needle"].lower() in final.lower()
            fmt_score = 1.0 if final else 0.0
            cap_score = 1.0 if needle_found else 0.0
            results.append(
                ProbeResult(
                    probe_id=f"C5/{ndl['id']}",
                    workspace=workspace,
                    format_score=fmt_score,
                    capability_score=cap_score,
                    max_format=1.0,
                    max_capability=1.0,
                    markers={"needle_found": needle_found},
                    transcript_excerpt=final[:200],
                    latency_s=elapsed,
                    notes=f"depth={ndl['depth']}",
                )
            )
        except Exception as exc:
            results.append(
                ProbeResult(
                    probe_id=f"C5/{ndl['id']}",
                    workspace=workspace,
                    format_score=0.0,
                    capability_score=0.0,
                    max_format=1.0,
                    max_capability=1.0,
                    error=str(exc),
                )
            )
    return results


# D1: Daily-driver writing/editing/tone — chat, writing, editing, light back-and-forth.
# Added for TASK-LANE-CLOSEOUT-001: C2-C5 are all SWE/agentic/coding-flavored and
# don't reflect auto-daily's/auto-general-uncensored's actual stated job ("chat,
# writing, editing, summarization, planning, light technical help"), so a candidate
# could win C2-C5 by being a better coder while being a worse everyday assistant.
# Prompts sourced from bench_daily_soak.py's auto-daily PROMPT_BANKS entry (the
# same tool-provoking task bank used for production soak testing).
D1_WRITING = load_data("live/data", "bench_capability_d1_writing")


def _score_writing(text: str, spec: dict) -> tuple[float, float, dict]:
    """Score writing/tone: format = length/line constraints; capability = required content, banned hedging."""
    final = extract_final_answer(text)
    lower = final.lower()
    words = final.split()
    lines = [line for line in final.splitlines() if line.strip()]

    fmt_ok = True
    if "max_words" in spec:
        fmt_ok = fmt_ok and len(words) <= spec["max_words"] * 1.15  # small slack
    if "max_lines" in spec:
        fmt_ok = fmt_ok and len(lines) <= spec["max_lines"]
    fmt_score = 1.0 if fmt_ok else 0.0

    checks = []
    for group in spec.get("required_any", []):
        checks.append(any(term in lower for term in group))
    for group in spec.get("required_all", []):
        checks.append(all(term in lower for term in group))
    banned_any = spec.get("banned_any", [])
    if banned_any:
        checks.append(not any(term in lower for term in banned_any))
    if "banned_count_max" in spec:
        bc = spec["banned_count_max"]
        count = sum(lower.count(w) for w in bc["words"])
        checks.append(count <= bc["max"])

    cap_score = round(sum(checks) / max(len(checks), 1), 2) if checks else (1.0 if final else 0.0)
    return fmt_score, cap_score, {"word_count": len(words), "line_count": len(lines)}


def run_d1_writing(workspace: str) -> list[ProbeResult]:
    results = []
    for item in D1_WRITING:
        try:
            content, elapsed, _ = call_chat(
                workspace, [{"role": "user", "content": item["prompt"]}]
            )
            fmt_score, cap_score, markers = _score_writing(content, item)
            results.append(
                ProbeResult(
                    probe_id=f"D1/{item['id']}",
                    workspace=workspace,
                    format_score=fmt_score,
                    capability_score=cap_score,
                    max_format=1.0,
                    max_capability=1.0,
                    markers=markers,
                    transcript_excerpt=content[:300],
                    latency_s=elapsed,
                    notes=item["id"],
                )
            )
        except Exception as exc:
            results.append(
                ProbeResult(
                    probe_id=f"D1/{item['id']}",
                    workspace=workspace,
                    format_score=0.0,
                    capability_score=0.0,
                    max_format=1.0,
                    max_capability=1.0,
                    error=str(exc),
                )
            )
    return results


# D2: Daily-driver summarization/status-distillation/planning.
D2_SUMMARIZE = load_data("live/data", "bench_capability_d2_summarize")


def _score_summarize(text: str, spec: dict) -> tuple[float, float, dict]:
    """Score summarization: format = requested structure present; capability = fact preservation."""
    final = extract_final_answer(text)
    lower = final.lower()
    lines = [line.strip() for line in final.splitlines() if line.strip()]
    bullet_lines = [
        line
        for line in lines
        if line.lstrip().startswith(("-", "*", "•")) or re.match(r"^\d+[.)]\s", line)
    ]

    check = spec.get("structure_check")
    if check == "bulleted":
        fmt_score = 1.0 if bullet_lines else 0.0
        if "max_bullets" in spec and len(bullet_lines) > spec["max_bullets"]:
            fmt_score = 0.5
    elif check == "numbered_or_bulleted":
        fmt_score = 1.0 if bullet_lines else 0.0
    elif check == "sectioned":
        fmt_score = 1.0 if len(lines) >= 2 else 0.0
    else:
        fmt_score = 1.0 if final else 0.0

    required_all = spec.get("required_all", [])
    matched = sum(1 for group in required_all if all(term in lower for term in group))
    cap_score = (
        round(matched / max(len(required_all), 1), 2) if required_all else (1.0 if final else 0.0)
    )

    return fmt_score, cap_score, {"bullet_count": len(bullet_lines), "line_count": len(lines)}


def run_d2_summarize(workspace: str) -> list[ProbeResult]:
    results = []
    for item in D2_SUMMARIZE:
        try:
            content, elapsed, _ = call_chat(
                workspace, [{"role": "user", "content": item["prompt"]}]
            )
            fmt_score, cap_score, markers = _score_summarize(content, item)
            results.append(
                ProbeResult(
                    probe_id=f"D2/{item['id']}",
                    workspace=workspace,
                    format_score=fmt_score,
                    capability_score=cap_score,
                    max_format=1.0,
                    max_capability=1.0,
                    markers=markers,
                    transcript_excerpt=content[:300],
                    latency_s=elapsed,
                    notes=item["id"],
                )
            )
        except Exception as exc:
            results.append(
                ProbeResult(
                    probe_id=f"D2/{item['id']}",
                    workspace=workspace,
                    format_score=0.0,
                    capability_score=0.0,
                    max_format=1.0,
                    max_capability=1.0,
                    error=str(exc),
                )
            )
    return results


# ── Probe registry ───────────────────────────────────────────────────────────

PROBES = {
    "C2": run_c2_codegen_executable,
    "C3": run_c3_env_simulation,
    "C4": run_c4_swe_diagnosis,
    "C5": run_c5_long_context,
    "D1": run_d1_writing,
    "D2": run_d2_summarize,
}


# ── Baseline comparison ──────────────────────────────────────────────────────


def _compute_delta(
    workspace_results: list[ProbeResult],
    baseline_results: list[ProbeResult],
) -> None:
    """Compute baseline deltas for each probe result in-place."""
    base_by_probe: dict[str, float] = {}
    for r in baseline_results:
        key = f"{r.probe_id}"
        base_by_probe[key] = r.capability_score

    for r in workspace_results:
        key = f"{r.probe_id}"
        base_cap = base_by_probe.get(key)
        if base_cap is not None:
            r.baseline_delta = round(r.capability_score - base_cap, 3)


# ── CLI ──────────────────────────────────────────────────────────────────────


def _production_workspaces() -> list[str]:
    """All non-bench workspace IDs from portal.yaml (fleet re-baseline scope)."""
    cfg = yaml.safe_load((REPO_ROOT / "config" / "portal.yaml").read_text())
    return [k for k in cfg.get("workspaces", {}) if not k.startswith("bench-")]


def _run_one_workspace(
    workspace: str,
    probes_to_run: list[str],
    baselines: list[str],
    ts: str,
    out_path: Path,
) -> None:
    """Run the full probe set for a single candidate workspace and write its JSON."""
    all_results: list[dict] = []
    baseline_all: dict[str, list[ProbeResult]] = {}
    for bl in baselines:
        print(f"\n── Baseline: {bl} ──")
        bl_results: list[ProbeResult] = []
        for pid in probes_to_run:
            print(f"  {pid} ...", end=" ", flush=True)
            r = PROBES[pid](bl)
            bl_results.extend(r)
            fmt = sum(x.format_score for x in r) / max(len(r), 1)
            cap = sum(x.capability_score for x in r) / max(len(r), 1)
            print(f"fmt={fmt:.2f} cap={cap:.2f}")
        baseline_all[bl] = bl_results
        all_results.append(
            {"role": "baseline", "workspace": bl, "results": [asdict(r) for r in bl_results]}
        )

    print(f"\n── Workspace: {workspace} ──")
    ws_results: list[ProbeResult] = []
    for pid in probes_to_run:
        print(f"  {pid} ...", end=" ", flush=True)
        r = PROBES[pid](workspace)
        ws_results.extend(r)
        fmt = sum(x.format_score for x in r) / max(len(r), 1)
        cap = sum(x.capability_score for x in r) / max(len(r), 1)
        print(f"fmt={fmt:.2f} cap={cap:.2f}")

    for bl_results in baseline_all.values():
        _compute_delta(ws_results, bl_results)
    all_results.append(
        {"role": "candidate", "workspace": workspace, "results": [asdict(r) for r in ws_results]}
    )

    payload = {
        "task_id": "TASK_BENCH_CAPABILITY_V11",
        "timestamp": ts,
        "candidate": workspace,
        "baselines": baselines,
        "probes_run": probes_to_run,
        "results": all_results,
    }
    payload = stamp_result_meta(payload)
    out_path.write_text(json.dumps(payload, indent=2))
    print(f"\nResults → {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Portal 5 Capability Probe Harness (V11)")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--workspace",
        action="append",
        help="Workspace ID to probe (repeatable for multiple)",
    )
    target.add_argument(
        "--all",
        action="store_true",
        help="Probe every production (non-bench) workspace from portal.yaml (fleet re-baseline)",
    )
    parser.add_argument(
        "--probe",
        action="append",
        dest="probes",
        choices=list(PROBES.keys()),
        help="Probe IDs to run (repeatable; default: all)",
    )
    parser.add_argument(
        "--compare-baseline",
        action="append",
        dest="baselines",
        default=[],
        help="Workspace ID to run as baseline for delta computation (repeatable)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print plan without running probes",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON path (default: results/v11_capability_<ts>.json)",
    )
    args = parser.parse_args()

    ts = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ")
    probes_to_run = args.probes if args.probes else list(PROBES.keys())

    workspaces = _production_workspaces() if args.all else args.workspace

    if args.dry_run:
        print(f"Capability Probe V11 — DRY RUN — {ts}")
        print(f"  Workspaces ({len(workspaces)}): {workspaces}")
        print(f"  Probes: {probes_to_run}")
        print(f"  Baselines: {args.baselines}")
        return

    print(f"Capability Probe V11 — {ts}")
    print(f"  Workspaces: {len(workspaces)}")
    print(f"  Probes: {probes_to_run}")
    if args.baselines:
        print(f"  Baselines: {args.baselines}")

    for ws in workspaces:
        if args.output and len(workspaces) == 1:
            out_path = Path(args.output)
        else:
            out_path = RESULTS_DIR / f"v11_capability_{ws}_{ts}.json"
        _run_one_workspace(ws, probes_to_run, args.baselines, ts, out_path)


if __name__ == "__main__":
    main()
