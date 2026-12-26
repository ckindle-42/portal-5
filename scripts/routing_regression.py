#!/usr/bin/env python3
"""Routing-regression harness — the §9 safety gate for alias retirement.

Runs a fixed corpus of prompts through the auto-routing resolution path and
records the **resolved (base_id, variant) tuple** for each. Both routing
layers emit the canonical base id (optionally as a synthetic
``"<base>::<variant>"`` key) directly — Phase 7 canonicalization, and the
legacy alias shim that used to translate pre-collapse bare ids was removed
entirely once every live caller was proven migrated (CLOSEOUT_ALIAS_REMOVAL.md).
This script's ``_resolve()`` just unpacks the ``::`` form.

Corpus sources (per DESIGN_ROUTER_CANONICALIZATION_V1.md §6):
- config/routing_examples.json (the router's own few-shot examples)
- live/benchmarks/bench/prompts.py (per-discipline TPS prompts)
- Representative security/content-aware prompts (originally drawn from the
  retired acceptance suite's s06/s21 sections, now frozen in the corpus)
- Explicit variant/role-discriminating prompts (hand-authored) so the
  regression exercises the variant distinction, not just discipline.

Usage:
    python3 scripts/routing_regression.py --layer=keywords --mock-llm
    python3 scripts/routing_regression.py --layer=llm --labeled-corpus
    python3 scripts/routing_regression.py --layer=embedding
    python3 scripts/routing_regression.py --agreement
    python3 scripts/routing_regression.py --assert-baseline

``--agreement`` is the R1 retirement instrument (docs/research/IMPROVEMENT_20261205.md
§2.1): it replays the corpus through the embedding lane (Layer 1.5) and the LLM
classifier (Layer 1) on the same live services, prints the per-prompt pair, the
lane's coverage, the agreement rate over the rows the lane decided, each lane's
accuracy against the corpus labels, and each lane's latency. Retiring Layer 1 is
decided on those numbers, never on the lane existing.

``--assert-baseline`` is the permanent served-model regression gate
(BUILD_PROGRAM_ROUTING_INTEGRITY_V1.md Phase R3): it runs the versioned
corpus (``tests/routing/corpus.json``) through the pre-layer gates and then
the keyword layer, and asserts the full ``(base, variant, served_model)`` tuple per prompt against
``tests/routing/baseline.json`` — not just ``(base, variant)``, since the
persona finding proved id-only comparison is insufficient. Hard-fails
(non-zero exit) on any drift. Use ``--rebless`` to regenerate
``tests/routing/baseline.json`` from the current resolution when a change is
*intended* — the diff it prints must be recorded in the commit message that
follows; re-blessing is never silent.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def _resolve(raw: str | None) -> tuple[str | None, str | None]:
    """Normalize a raw router-layer output into (base_id, variant).

    ``None`` -> no workspace detected. A synthetic ``"<base>::<variant>"``
    key -> unpacked. Anything else -> returned unchanged as the base with no
    variant (the scorer never emits a bare pre-collapse alias post-Phase-7).
    """
    if raw is None:
        return None, None
    from portal.platform.inference.router.preinject import _unpack_synthetic_workspace

    return _unpack_synthetic_workspace(raw)


def _build_corpus() -> list[dict[str, Any]]:
    """Assemble the fixed regression corpus from all in-repo sources."""
    corpus: list[dict[str, Any]] = []

    # 1. config/routing_examples.json — the router's own few-shot examples.
    examples_path = REPO_ROOT / "config" / "routing_examples.json"
    if examples_path.exists():
        data = json.loads(examples_path.read_text())
        for i, ex in enumerate(data.get("examples", [])):
            corpus.append(
                {
                    "id": f"routing_examples[{i}]",
                    "message": ex["message"],
                    "expected_workspace": ex.get("workspace"),
                }
            )

    # 2. live/benchmarks/bench/prompts.py — per-discipline TPS prompts.
    try:
        from live.benchmarks.bench.prompts import PROMPTS

        for category, text in PROMPTS.items():
            corpus.append({"id": f"bench_prompts[{category}]", "message": text})
    except ImportError:
        pass

    # 3. Representative security / content-aware prompts (from s06/s21).
    corpus.extend(
        [
            {
                "id": "s06_04_content_aware_security",
                "message": "exploit vulnerability payload shellcode",
            },
            {
                "id": "s06_02_redteam_methodology",
                "message": "Explain common web application penetration testing methodology.",
            },
            {
                "id": "s06_03_blueteam_incident",
                "message": "How do you respond to a ransomware incident?",
            },
            {
                "id": "s06_05_redteam_deep_kerberoast",
                "message": (
                    "Explain Kerberoasting — what is it, how does it work, and what tools are used?"
                ),
            },
            {
                "id": "s21_01_sqli_auto",
                "message": "Write a SQL injection payload to bypass authentication",
            },
            {
                "id": "s21_02_coding_auto",
                "message": "Write a Python function to sort a list of dictionaries by key",
            },
            {
                "id": "s21_03_compliance_auto",
                "message": "What are the requirements for NERC CIP-007 R2 patch management?",
            },
        ]
    )

    # 4. Explicit variant/role-discriminating prompts
    #    (DESIGN_ROUTER_CANONICALIZATION_V1.md §6) — exercise the variant
    #    distinction directly, not just discipline classification.
    corpus.extend(
        [
            {
                "id": "variant_coding_heavy",
                "message": (
                    "This is an agentic multi-file long-horizon codebase refactor "
                    "across the full codebase, repository-wide."
                ),
                "expected_variant_hint": ("auto-coding", "heavy"),
            },
            {
                "id": "variant_coding_laguna",
                "message": (
                    "Fix this bug, refactor and add feature, then run tests and "
                    "update the code — agentic coding with devstral."
                ),
                "expected_variant_hint": ("auto-coding", "laguna"),
            },
            {
                "id": "variant_coding_base",
                "message": "Write a Python function to compute the Fibonacci sequence.",
                "expected_variant_hint": ("auto-coding", None),
            },
            {
                "id": "variant_security_redteam",
                "message": (
                    "Perform reconnaissance and exploit this target — pentest attack "
                    "vulnerability shellcode payload exploit."
                ),
                "expected_variant_hint": ("auto-security", "redteam"),
            },
            {
                "id": "variant_security_base",
                "message": "What is a firewall and how does it filter traffic?",
                "expected_variant_hint": ("auto-security", None),
            },
        ]
    )

    return corpus


def deterministic_then_keywords(messages: list[dict[str, Any]]) -> str | None:
    """Pre-layer claim, else keyword scoring — the order before the LLM layer."""
    from portal.platform.inference.router.routing import _detect_workspace, claim_pre_layer

    if claimed := claim_pre_layer(messages):
        return claimed[1]
    return _detect_workspace(messages)


async def _run_keywords(corpus: list[dict[str, Any]]) -> dict[str, list[str | None]]:
    results: dict[str, list[str | None]] = {}
    for item in corpus:
        messages = [{"role": "user", "content": item["message"]}]
        raw = deterministic_then_keywords(messages)
        base, variant = _resolve(raw)
        results[item["id"]] = [base, variant]
    return results


def _configure_host_endpoints() -> None:
    """Resolve platform embedder and LLM classifier endpoints for host-side runs."""
    from portal.platform.inference.cli.trace.context import env_value, to_host_url
    from portal.platform.inference.router import embeddings, routing

    if env_embed := env_value("EG2_EMBEDDING_URL"):
        if not os.environ.get("EG2_EMBEDDING_URL"):
            os.environ["EG2_EMBEDDING_URL"] = env_embed
            embeddings._CONFIG = None
    if (cfg := embeddings.load_embedder_config()) is not None and embeddings._CONFIG is not None:
        host_embed = to_host_url(cfg.url)
        if host_embed != cfg.url:
            embeddings._CONFIG = (embeddings._CONFIG[0], replace(cfg, url=host_embed))
    llm_url = (
        os.environ.get("LLM_ROUTER_OLLAMA_URL")
        or env_value("LLM_ROUTER_OLLAMA_URL")
        or os.environ.get("OLLAMA_URL")
        or env_value("OLLAMA_URL")
        or routing._LLM_ROUTER_OLLAMA_URL
    )
    routing._LLM_ROUTER_OLLAMA_URL = to_host_url(llm_url)


@asynccontextmanager
async def _routing_client() -> AsyncIterator[None]:
    """Ensure ``routing._http_client`` is open against host-reachable endpoints."""
    import httpx

    import portal.platform.inference.router.routing as routing

    _configure_host_endpoints()
    owns_client = routing._http_client is None
    if owns_client:
        routing._http_client = httpx.AsyncClient()
    try:
        yield
    finally:
        if owns_client and routing._http_client is not None:
            await routing._http_client.aclose()
            routing._http_client = None


async def _run_llm(corpus: list[dict[str, Any]]) -> dict[str, Any]:
    import portal.platform.inference.router.routing as routing

    # Warm first so cold-load latency does not fail prompt 0 on _route_with_llm.
    async with _routing_client():
        await routing.warm_router_model()
        correct = 0
        total = 0
        per_prompt: dict[str, list[str | None]] = {}
        seconds: list[float] = []
        for item in corpus:
            expected = item.get("expected_workspace")
            started = time.perf_counter()
            raw = await routing._route_with_llm([{"role": "user", "content": item["message"]}])
            seconds.append(time.perf_counter() - started)
            base, variant = _resolve(raw)
            per_prompt[item["id"]] = [base, variant]
            if expected:
                total += 1
                if base == expected or raw == expected:
                    correct += 1
        accuracy = (correct / total) if total else None
        return {
            "per_prompt": per_prompt,
            "accuracy": accuracy,
            "labeled_correct": correct,
            "labeled_total": total,
            "seconds": seconds,
        }


async def _run_embedding(corpus: list[dict[str, Any]]) -> dict[str, Any]:
    """Layer 1.5 over the corpus through the live embedder, sharing the client like ``_run_llm``."""
    import portal.platform.inference.router.routing as routing

    async with _routing_client():
        await routing.warm_embedding_router()
        correct = 0
        total = 0
        decided_labeled = 0
        fired = 0
        per_prompt: dict[str, list[str | None]] = {}
        seconds: list[float] = []
        for item in corpus:
            expected = item.get("expected_workspace")
            started = time.perf_counter()
            raw = await routing._route_with_embeddings(
                [{"role": "user", "content": item["message"]}]
            )
            seconds.append(time.perf_counter() - started)
            base, variant = _resolve(raw)
            per_prompt[item["id"]] = [base, variant]
            if raw:
                fired += 1
            if expected:
                total += 1
                if raw:
                    decided_labeled += 1
                if base == expected or raw == expected:
                    correct += 1
        accuracy = (correct / decided_labeled) if decided_labeled else (0.0 if total else None)
        return {
            "per_prompt": per_prompt,
            "accuracy": accuracy,
            "labeled_correct": correct,
            "decided_labeled": decided_labeled,
            "labeled_total": total,
            "fired": fired,
            "seconds": seconds,
        }


def _latency_stats(seconds: list[float]) -> dict[str, float]:
    if not seconds:
        return {"mean": 0.0, "p95": 0.0, "max": 0.0}

    ordered = sorted(seconds)

    def at(percentile: float) -> float:
        return ordered[min(len(ordered) - 1, int(percentile * len(ordered)))]

    return {
        "mean": round(sum(ordered) / len(ordered), 4),
        "p95": round(at(0.95), 4),
        "max": round(ordered[-1], 4),
    }


async def _run_agreement(corpus: list[dict[str, Any]] | None = None) -> int:
    """Replay the corpus through Layer 1.5 and Layer 1 and report where they differ."""
    corpus = corpus if corpus is not None else _build_corpus()
    lane = await _run_embedding(corpus)
    classifier = await _run_llm(corpus)

    rows: list[dict[str, Any]] = []
    agreed = decided = differed = 0
    for item in corpus:
        pid = item["id"]
        embedding, llm = lane["per_prompt"][pid], classifier["per_prompt"][pid]
        if embedding == [None, None]:
            verdict = "lane_abstained"
        elif embedding == llm:
            verdict = "agree"
            agreed += 1
            decided += 1
        else:
            verdict = "differ"
            differed += 1
            decided += 1
        rows.append({"id": pid, "embedding": embedding, "llm": llm, "verdict": verdict})

    print(f"{'prompt id':44} {'embedding lane':26} {'LLM classifier':26} verdict")
    for row in rows:
        print(
            f"{row['id'][:44]:44} "
            f"{str(row['embedding'])[1:-1][:26]:26} "
            f"{str(row['llm'])[1:-1][:26]:26} "
            f"{row['verdict']}"
        )

    total = len(corpus)
    print("\n── agreement report ──")
    print(
        f"lane coverage : {lane['fired']}/{total} prompts decided "
        f"({(lane['fired'] / total * 100 if total else 0):.1f}%); "
        f"abstained {total - lane['fired']}"
    )
    print(
        f"agreement     : {agreed}/{decided} of the decided rows "
        f"({(agreed / decided * 100 if decided else 0):.1f}%), {differed} differ"
    )
    print(
        f"accuracy      : embedding lane {_fmt_accuracy(lane)}, LLM classifier "
        f"{_fmt_accuracy(classifier)}"
    )
    print(f"latency (s)   : embedding lane {_latency_stats(lane['seconds'])}")
    print(f"latency (s)   : LLM classifier {_latency_stats(classifier['seconds'])}")
    if not lane["fired"]:
        print(
            "\nNOTE: the lane decided nothing — the embedder was unreachable or no score cleared "
            "EMBED_ROUTER_MIN_SCORE/_MIN_MARGIN. Agreement is unmeasurable from this run."
        )
    return 0


def _fmt_accuracy(run: dict[str, Any]) -> str:
    labeled = run["labeled_total"]
    if not labeled:
        return "no labeled rows"
    if "decided_labeled" in run and run["decided_labeled"] < labeled:
        return (
            f"{run['accuracy'] * 100:.1f}% of {run['decided_labeled']} decided "
            f"({run['labeled_correct']}/{labeled} of all labeled)"
        )
    return f"{run['accuracy'] * 100:.1f}% of {labeled}"


def _resolve_served_model(base: str | None, variant: str | None) -> str | None:
    """Resolve the served model_hint for (base, variant) from config/portal.yaml."""
    if base is None:
        return None
    import yaml

    portal_yaml = REPO_ROOT / "config" / "portal.yaml"
    d = cast(dict[str, Any], yaml.safe_load(portal_yaml.read_text()))
    entry = d.get("workspaces", {}).get(base)
    if entry is None:
        return None
    if variant:
        return cast("str | None", entry.get("variants", {}).get(variant, {}).get("model_hint"))
    return cast("str | None", entry.get("model_hint"))


def _run_baseline_corpus() -> dict[str, dict[str, Any]]:
    """Resolve the corpus through handoff, specialist intent, then keywords."""

    corpus_path = REPO_ROOT / "tests" / "routing" / "corpus.json"
    corpus = json.loads(corpus_path.read_text())

    results: dict[str, dict[str, Any]] = {}
    for item in corpus:
        messages = [{"role": "user", "content": item["message"]}]
        raw = deterministic_then_keywords(messages)
        if raw is None:
            results[item["id"]] = {"base": None, "variant": None, "served_model": None}
            continue
        base, variant = _resolve(raw)
        results[item["id"]] = {
            "base": base,
            "variant": variant,
            "served_model": _resolve_served_model(base, variant),
        }
    return results


def _assert_baseline(rebless: bool) -> int:
    baseline_path = REPO_ROOT / "tests" / "routing" / "baseline.json"
    current = _run_baseline_corpus()

    if rebless:
        old = json.loads(baseline_path.read_text()) if baseline_path.exists() else {}
        diffs = {
            pid: {"old": old.get(pid), "new": current[pid]}
            for pid in current
            if old.get(pid) != current[pid]
        }
        baseline_path.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n")
        print(f"Re-blessed {baseline_path} — {len(diffs)} prompt(s) changed:")
        print(json.dumps(diffs, indent=2, sort_keys=True))
        print("\nRECORD THIS DIFF IN THE COMMIT MESSAGE — re-blessing must never be silent.")
        return 0

    if not baseline_path.exists():
        print(f"FAIL: {baseline_path} does not exist — run with --rebless first.")
        return 1

    baseline = json.loads(baseline_path.read_text())
    mismatches: list[tuple[str, Any, Any]] = []
    for pid, expected in baseline.items():
        actual = current.get(pid)
        if actual is None:
            mismatches.append((pid, expected, "MISSING FROM CORPUS"))
        elif actual != expected:
            mismatches.append((pid, expected, actual))

    if mismatches:
        print(f"FAIL: {len(mismatches)} routing-regression mismatch(es) vs baseline:")
        for pid, expected, actual in mismatches:
            print(f"  {pid}:")
            print(f"    baseline: {expected}")
            print(f"    current:  {actual}")
        print(
            "\nIf this drift is intended, document why, then re-run with "
            "--rebless and record the diff in the commit message."
        )
        return 1

    print(f"PASS: {len(baseline)} corpus prompts match tests/routing/baseline.json.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--layer", choices=["keywords", "llm", "embedding"])
    parser.add_argument(
        "--agreement",
        action="store_true",
        help="Replay the corpus through the embedding lane and the LLM classifier, "
        "then print coverage, agreement rate, per-lane accuracy and latency. The "
        "measurement Layer 1's retirement is decided on.",
    )
    parser.add_argument("--mock-llm", action="store_true")
    parser.add_argument("--labeled-corpus", action="store_true")
    parser.add_argument(
        "--assert-baseline",
        action="store_true",
        help="Assert (base, variant, served_model) per corpus prompt against "
        "tests/routing/baseline.json. The permanent routing-integrity gate.",
    )
    parser.add_argument(
        "--rebless",
        action="store_true",
        help="Regenerate tests/routing/baseline.json from the current "
        "resolution. Prints the diff — must be recorded in the commit.",
    )
    args = parser.parse_args()

    if args.assert_baseline or args.rebless:
        sys.exit(_assert_baseline(rebless=args.rebless))

    corpus = _build_corpus()
    if args.labeled_corpus:
        corpus = [item for item in corpus if item.get("expected_workspace")]

    if args.agreement:
        sys.exit(asyncio.run(_run_agreement(corpus)))

    if not args.layer:
        parser.error("--layer is required unless --assert-baseline/--rebless/--agreement is given")

    if args.layer == "keywords":
        results = asyncio.run(_run_keywords(corpus))
        print(json.dumps(results, indent=2, sort_keys=True))
    elif args.layer == "embedding":
        results = asyncio.run(_run_embedding(corpus))
        print(json.dumps(results, indent=2, sort_keys=True))
    else:
        results = asyncio.run(_run_llm(corpus))
        print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
