"""``python3 -m portal.modules.security.core drift-check|model-canary ...``
(TASK_SEC_DRIFT_GATE_V1, Phase 3 — additive, opt-in; never runs by default).
"""

from __future__ import annotations

import json


def drift_check_main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="portal security drift-check",
        description="Rolling-baseline drift gate over the latest purple-test results",
    )
    parser.add_argument("--window", type=int, default=7, help="Trailing baseline window size")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any DRIFT-REGRESSION is found (opt-in; default just informs)",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    from .drift_gate import drift_check, render_drift_markdown

    report = drift_check(window=args.window)

    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(render_drift_markdown(report))

    regressions = [
        (pair["scenario"], pair["blue_model"], m)
        for pair in report["pairs"]
        for m in pair["metrics"]
        if m["status"] == "DRIFT-REGRESSION"
    ]

    if args.strict and regressions:
        print(f"\nSTRICT: {len(regressions)} DRIFT-REGRESSION(s) found")
        return 1
    return 0


def model_canary_main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="portal security model-canary",
        description="Fixed deterministic probe suite — detects the model itself has changed",
    )
    parser.add_argument("--model", required=True, help="Ollama model ID")
    parser.add_argument(
        "--save-baseline", action="store_true", help="Save this run as the new baseline"
    )
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    from .drift_gate import check_model_canary, save_canary_baseline

    if args.save_baseline:
        snapshot = save_canary_baseline(args.model, ollama_url=args.ollama_url)
        if args.json:
            print(json.dumps(snapshot, indent=2, default=str))
        else:
            print(
                f"Baseline saved for {args.model}: {snapshot['pass_count']}/{snapshot['total']} passed"
            )
        return 0

    result = check_model_canary(args.model, ollama_url=args.ollama_url)
    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(f"MODEL-DRIFT: {result['status']}  ({args.model})")
        if result["status"] == "NO-BASELINE":
            print("  no saved baseline — run with --save-baseline first")
        else:
            print(f"  pass rate: {result['pass_count']}/{result['total']}")
            for f in result["flipped"]:
                print(
                    f"  FLIPPED: {f['probe']}  was_passed={f['was_passed']} now_passed={f['now_passed']}"
                )

    return 0
