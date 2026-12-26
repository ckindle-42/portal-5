#!/usr/bin/env python3
"""Y23 — aggregate the prompt-sensitivity sweep into an F2 range.

Reads the per-variant debug dirs `scripts/compliance_y23_run.sh` writes and
re-scores them with the probe's own scorer (`rescore_debug_dir` — verbatim raw
responses, no model calls), so this can be re-run after any scorer change and
costs seconds.

Y23's question is NOT "which wording wins". It is whether the headline F2 is a
property of the seat or of the sentence it was asked in: a range at or above
`--threshold` means the number is a prompt artifact and must be reported with
its range attached, never bare.

Ranges and pairwise F2 ordering are checked against the current council roster.

`outdated_rule` ADDS the OUTDATED_LANGUAGE trigger Y21 found missing rather than
rewording an existing rule, so it is reported separately and excluded from the
range — folding a deliberate behaviour change into a wording-noise measurement
would overstate the noise.

    uv run python scripts/compliance_y23_aggregate.py --out <path>.json
"""

from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
from typing import Any

import yaml

probe = importlib.import_module("live.benchmarks.bench_judgment_probe_v6")

REPO = Path(__file__).resolve().parents[1]
RUN = REPO / "coding_task/v9_compliance/private/runs/D0_20260906T185401Z"
DEBUG_ROOT = RUN / "y23_debug"
ROSTER = REPO / "config" / "compliance" / "council.yaml"
NOT_A_PARAPHRASE = {"outdated_rule"}
EXPECTED_PARAPHRASES = {"shipped", "terse", "verbose", "reordered"}
EXPECTED_LINES = 31  # 1 preflight + 30 cases


def _seated_models(path: Path) -> list[str]:
    """The tags the council runs today; empty when the roster file is absent."""
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except Exception:  # noqa: BLE001 - an unreadable roster is reported, not fatal
        return []
    seats = data.get("seats") if isinstance(data, dict) else None
    return [str(s["model"]) for s in seats or [] if isinstance(s, dict) and s.get("model")]


def _rankings(
    variants: dict[str, dict[str, float]], paraphrases: list[str]
) -> dict[str, list[str]]:
    """Seats ordered by F2 within one wording."""
    out: dict[str, list[str]] = {}
    for v in paraphrases:
        vals = {s: f for s, f in variants.get(v, {}).items() if f is not None}
        out[v] = [s for s, _ in sorted(vals.items(), key=lambda kv: (-kv[1], kv[0]))]
    return out


def _ordering(per_seat: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Order seats only when their cross-prompt score ranges are disjoint."""
    names = sorted(per_seat)
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            hi, lo = (a, b) if per_seat[a]["f2_mean"] >= per_seat[b]["f2_mean"] else (b, a)
            pairs.append(
                {
                    "seats": [hi, lo],
                    "gap_of_means": round(per_seat[hi]["f2_mean"] - per_seat[lo]["f2_mean"], 4),
                    "worst_case_gap": round(per_seat[hi]["f2_min"] - per_seat[lo]["f2_max"], 4),
                    "orderable": per_seat[hi]["f2_min"] > per_seat[lo]["f2_max"],
                }
            )
    return pairs


def _roster_check(seated: list[str], measured: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "seated": seated,
        "measured": measured,
        "seated_not_measured": sorted(set(seated) - set(measured)),
        "measured_not_seated": sorted(set(measured) - set(seated)),
    }
    out["current"] = (
        bool(seated) and not out["seated_not_measured"] and not out["measured_not_seated"]
    )
    return out


def _cautions(summary: dict[str, Any], rankings: dict[str, Any]) -> list[str]:
    out: list[str] = []
    if not summary["complete"]:
        out.append("incomplete or roster-drifted sweep; no F2 verdict issued")
    if summary["degenerate_sweep"]:
        out.append(
            "every paraphrase scored the identical F2 for every seat — an ignored "
            "parameter looks exactly like one with no effect; confirm the variant "
            "reached the wire before trusting a zero range"
        )
    if summary["ranking_stable_under_paraphrase"] is False:
        out.append(
            f"a paraphrase reorders the seats: {sorted({tuple(v) for v in rankings.values()})}"
        )
    blocked = [p["seats"] for p in summary["pairwise_ordering"] if not p["orderable"]]
    if blocked:
        out.append(f"F2 cannot order these pairs (ranges overlap): {blocked}")
    r = summary["roster"]
    if not r["current"]:
        if r["seated"]:
            out.append(
                f"the sweep does not cover the shipped council: seated but unmeasured "
                f"{r['seated_not_measured']}, measured but superseded {r['measured_not_seated']}"
            )
        else:
            out.append("the shipped council roster could not be read")
    return out


def _summary(
    variants: dict[str, dict[str, float]],
    incomplete: list[Any],
    threshold: float,
    seated: list[str],
) -> dict[str, Any]:
    seats = sorted({m for v in variants.values() for m in v})
    paraphrases = [v for v in variants if v not in NOT_A_PARAPHRASE]
    roster = _roster_check(seated, seats)
    complete = (
        not incomplete
        and set(paraphrases) == EXPECTED_PARAPHRASES
        and all(len(v) == len(seats) for v in variants.values())
        and roster["current"]
    )
    per_seat: dict[str, dict[str, Any]] = {}
    rankings = _rankings(variants, paraphrases) if complete else {}
    if complete:
        for seat in seats:
            vals = {v: variants[v].get(seat) for v in paraphrases}
            got = [x for x in vals.values() if x is not None]
            per_seat[seat] = {
                "by_variant": vals,
                "f2_min": min(got),
                "f2_max": max(got),
                "f2_range": round(max(got) - min(got), 4),
                "f2_mean": round(sum(got) / len(got), 4),
                "non_paraphrase": {
                    v: variants[v].get(seat) for v in variants if v in NOT_A_PARAPHRASE
                },
            }
    ranges = [v["f2_range"] for v in per_seat.values()]
    maxr = max(ranges) if ranges else None
    # Identical F2 maps can indicate that the prompt variant was ignored.
    degenerate = complete and len({tuple(sorted(variants[v].items())) for v in paraphrases}) == 1
    summary: dict[str, Any] = {
        "paraphrase_variants": sorted(paraphrases),
        "non_paraphrase_variants": sorted(v for v in variants if v in NOT_A_PARAPHRASE),
        "seats": seats,
        "per_seat": per_seat,
        "max_f2_range_across_roster": maxr,
        "artifact_threshold": threshold,
        "incomplete_pairs": incomplete,
        "per_variant_ranking": rankings,
        "ranking_stable_under_paraphrase": (
            None
            if not complete or len(rankings) < 2
            else len({tuple(v) for v in rankings.values()}) == 1
        ),
        "pairwise_ordering": _ordering(per_seat),
        "roster": roster,
        "complete": complete,
    }
    summary["verdict"] = (
        None
        if maxr is None or not complete
        else ("PROMPT_ARTIFACT" if maxr >= threshold else "STABLE_UNDER_PARAPHRASE")
    )
    summary["cautions"] = _cautions(summary, rankings)
    return summary


def _print(summary: dict[str, Any]) -> None:
    print(f"variants: {summary['paraphrase_variants'] + summary['non_paraphrase_variants']}")
    for seat, v in summary["per_seat"].items():
        print(
            f"{seat[:50]:52} F2 {v['f2_min']:.3f}-{v['f2_max']:.3f} "
            f"(range {v['f2_range']:.3f}, mean {v['f2_mean']:.3f})  "
            f"non-paraphrase {v['non_paraphrase']}"
        )
    for variant, order in summary["per_variant_ranking"].items():
        print(f"ranking {variant:12}: " + " > ".join(s[-30:] for s in order))
    print(f"ranking stable under paraphrase: {summary['ranking_stable_under_paraphrase']}")
    for p in summary["pairwise_ordering"]:
        how = "orders" if p["orderable"] else "CANNOT ORDER"
        print(
            f"{p['seats'][0][-30:]} vs {p['seats'][1][-30:]}: {how} "
            f"(mean gap {p['gap_of_means']:+.3f}, worst-case gap {p['worst_case_gap']:+.3f})"
        )
    if summary["incomplete_pairs"]:
        print(f"INCOMPLETE pairs: {summary['incomplete_pairs']}")
    r = summary["roster"]
    print(
        f"roster: {'current' if r['current'] else 'DRIFT'} — seated {len(r['seated'])}, "
        f"measured {len(r['measured'])}; unmeasured {r['seated_not_measured']}, "
        f"superseded {r['measured_not_seated']}"
    )
    for c in summary["cautions"]:
        print(f"CAUTION: {c}")
    print(
        f"max range across roster: {summary['max_f2_range_across_roster']} "
        f"(threshold {summary['artifact_threshold']})"
    )
    print(f"verdict: {summary['verdict']}  complete: {summary['complete']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug-root", type=Path, default=DEBUG_ROOT)
    ap.add_argument("--roster", type=Path, default=ROSTER)
    ap.add_argument("--threshold", type=float, default=0.05)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()

    if not a.debug_root.exists():
        raise SystemExit(
            f"no sweep data under {a.debug_root} — collect all expected variants for the current council roster first"
        )

    variants: dict[str, dict[str, float]] = {}
    incomplete: list[str] = []
    for vdir in sorted(p for p in a.debug_root.iterdir() if p.is_dir()):
        for f in vdir.glob("*.debug.jsonl"):
            n = sum(1 for line in f.read_text().splitlines() if line.strip())
            if n != EXPECTED_LINES:
                incomplete.append(f"{vdir.name}/{f.stem} ({n}/{EXPECTED_LINES} rows)")
        rows = probe.rescore_debug_dir(vdir)
        variants[vdir.name] = {
            r["model"]: r["aggregate"]["F2_violation"] for r in rows if r.get("model")
        }

    summary = _summary(variants, incomplete, a.threshold, _seated_models(a.roster))

    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(summary, indent=2))

    _print(summary)
    if not summary["complete"]:
        raise SystemExit("incomplete or roster-drifted Y23 sweep; refusing to score it")


if __name__ == "__main__":
    main()
