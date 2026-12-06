"""Compliance/Framework Report Generator — NIST + MITRE Enterprise/OT-ICS + NERC CIP.

Renders a DEFENSE/posture report FROM a grounded purple-results file plus the
detection library's `matrix` + `compliance_mapping` tags — never inventing a
finding or a coverage percentage.

Honesty rules (load-bearing):
- A technique is CONFIRMED only when a result that exercised it reports
  DETECTION_CONFIRMED on real (non-synthetic) telemetry.
- Synthetic-fallback NEVER counts, whatever the upstream verdict says.
- A technique no result exercises is INSUFFICIENT-DATA — not a gap, not a pass.
- Every claim carries the results record (scenario + episode id) or the
  compliance_mapping source it came from — the provenance appendix lists them.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

_REPORTS_DIR = (
    Path(os.environ.get("PORTAL_DATA_ROOT", str(Path.home() / "AI_Output" / "portal-data")))
    / "reports"
)

_VERDICT_ORDER = ["PROVEN", "FAILED", "INDETERMINATE", "UNAVAILABLE"]
_DEFAULT_MATRIX = ["enterprise"]


# ── Loading grounded inputs ───────────────────────────────────────────────────


def load_purple_results(path: str | Path) -> list[dict[str, Any]]:
    """Load purple test results from a results file.

    Accepts either the `purple_tests` key (e2e_system_*.json, sec_full_purple_*.json)
    or a bare `results` list — same fallback the e2e runbook's own verification
    script uses. Returns [] (never raises) if the file is missing/malformed —
    callers must render INSUFFICIENT-DATA for an empty list, not crash.
    """
    p = Path(path)
    if not p.exists():
        return []
    try:
        d = json.loads(p.read_text())
    except (json.JSONDecodeError, OSError):
        return []
    return d.get("purple_tests") or d.get("results") or []


def _compliance_map() -> dict[str, dict[str, Any]]:
    """tid -> {matrix, compliance_mapping} from spl_detections.yaml."""
    try:
        import yaml

        path = Path(__file__).resolve().parent / "siem" / "spl_detections.yaml"
        raw = yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}
    return {
        tid: {
            "matrix": v.get("matrix") or _DEFAULT_MATRIX,
            "compliance_mapping": v.get("compliance_mapping") or [],
        }
        for tid, v in raw.items()
        if isinstance(v, dict)
    }


# ── Per-technique posture, derived from the results file itself ──────────────


def _is_really_detected(rec: dict[str, Any]) -> bool:
    """Synthetic-never-confirms re-check at the presentation layer."""
    ep = rec.get("episode") or {}
    if rec.get("blue_used_synthetic_fallback") or ep.get("used_synthetic"):
        return False
    if rec.get("coverage_grounded") is False:
        return False
    return ep.get("detection_status") == "DETECTION_CONFIRMED"


def _technique_evidence(results: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """technique -> the result records that exercised it.

    Ground truth comes from each record's own `ground_truth_in_scope`, so the
    report needs no scenario catalog: the results file carries what it covered.
    """
    evidence: dict[str, list[dict[str, Any]]] = {}
    for idx, rec in enumerate(results):
        ep = rec.get("episode") or {}
        ref = {
            "record": idx,
            "scenario": rec.get("scenario") or ep.get("scenario") or "",
            "episode_id": ep.get("episode_id", ""),
            "capability_verdict": rec.get("capability_verdict", ""),
            "detection_status": ep.get("detection_status", ""),
            "confirmed": _is_really_detected(rec),
            "synthetic": bool(rec.get("blue_used_synthetic_fallback") or ep.get("used_synthetic")),
        }
        for tid in rec.get("ground_truth_in_scope") or []:
            evidence.setdefault(tid, []).append(ref)
    return evidence


def _verdict_for(refs: list[dict[str, Any]]) -> str:
    if any(r["confirmed"] for r in refs):
        return "CONFIRMED"
    return "GAP" if refs else "INSUFFICIENT-DATA"


def _technique_statuses(
    evidence: dict[str, list[dict[str, Any]]], compliance: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Every detection-library or exercised technique, with its honest verdict."""
    statuses: dict[str, dict[str, Any]] = {}
    for tid in sorted(set(evidence) | set(compliance)):
        refs = evidence.get(tid, [])
        statuses[tid] = {
            "verdict": _verdict_for(refs),
            "evidence": refs,
            "has_rule": tid in compliance,
        }
    return statuses


def _matrix_posture(
    statuses: dict[str, dict[str, Any]], compliance: dict[str, dict[str, Any]]
) -> dict[str, dict[str, int]]:
    """Per matrix: covered / red-only / blue-only / unassessed technique counts."""
    rows: dict[str, dict[str, int]] = {}
    for tid, st in statuses.items():
        for mx in compliance.get(tid, {}).get("matrix") or _DEFAULT_MATRIX:
            row = rows.setdefault(
                mx, {"covered": 0, "red_only": 0, "blue_only": 0, "unassessed": 0, "total": 0}
            )
            row["total"] += 1
            if st["verdict"] == "CONFIRMED":
                row["covered"] += 1
            elif st["evidence"]:
                row["red_only"] += 1
            elif st["has_rule"]:
                row["blue_only"] += 1
            else:
                row["unassessed"] += 1
    return rows


def _framework_rollup(
    compliance: dict[str, dict[str, Any]],
    statuses: dict[str, dict[str, Any]],
    frameworks: list[str] | None,
) -> dict[str, dict[str, Any]]:
    """Coverage rolled up per framework control — denominator = mapped techniques."""
    rollup: dict[str, dict[str, Any]] = {}
    for tid, mapping in compliance.items():
        verdict = statuses.get(tid, {}).get("verdict", "INSUFFICIENT-DATA")
        for m in mapping.get("compliance_mapping") or []:
            fw = m.get("framework")
            if not fw or (frameworks and fw not in frameworks):
                continue
            label = m.get("control") or m.get("tactic") or m.get("requirement") or ""
            entry = rollup.setdefault(
                f"{fw}:{label}",
                {
                    "framework": fw,
                    "label": label,
                    "source": m.get("source", ""),
                    "mapped_techniques": [],
                    "detected_techniques": [],
                },
            )
            if tid not in entry["mapped_techniques"]:
                entry["mapped_techniques"].append(tid)
            if verdict == "CONFIRMED" and tid not in entry["detected_techniques"]:
                entry["detected_techniques"].append(tid)

    for entry in rollup.values():
        mapped = len(entry["mapped_techniques"])
        detected = len(entry["detected_techniques"])
        entry["mapped_count"] = mapped
        entry["detected_count"] = detected
        entry["detected_pct"] = round(detected / mapped * 100, 1) if mapped else 0.0
    return rollup


def _findings(
    statuses: dict[str, dict[str, Any]], compliance: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for tid, st in statuses.items():
        mapping = compliance.get(tid, {"matrix": _DEFAULT_MATRIX, "compliance_mapping": []})
        verdict = st["verdict"]
        findings.append(
            {
                "technique_id": tid,
                "matrix": mapping["matrix"],
                "verdict": verdict,
                "mapped_controls": [
                    m.get("control") or m.get("tactic") or m.get("requirement")
                    for m in mapping["compliance_mapping"]
                ],
                "evidence": [
                    f"{r['scenario'] or '?'} [{r['episode_id'] or '?'}] "
                    f"{r['detection_status'] or 'NO_STATUS'}"
                    + (" (synthetic — not counted)" if r["synthetic"] else "")
                    for r in st["evidence"]
                ],
                "remediation": {
                    "CONFIRMED": "Detection confirmed on real telemetry.",
                    "GAP": "Exercised by red but not confirmed on real telemetry — "
                    "validate the SPL rule against live evidence for this technique.",
                    "INSUFFICIENT-DATA": "No result exercises this technique — coverage "
                    "cannot be asserted either way; run it before claiming it.",
                }[verdict],
            }
        )
    return findings


def _provenance(
    results_path: str | Path,
    statuses: dict[str, dict[str, Any]],
    compliance: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    provenance: list[dict[str, Any]] = []
    for tid, st in statuses.items():
        if st["evidence"]:
            for r in st["evidence"]:
                provenance.append(
                    {
                        "claim": f"{tid} {st['verdict']}",
                        "source": f"results:{results_path}#{r['record']} "
                        f"({r['scenario']}, {r['episode_id']})",
                    }
                )
        else:
            provenance.append(
                {"claim": f"{tid} INSUFFICIENT-DATA", "source": f"detections-library:{tid}"}
            )
        for m in compliance.get(tid, {}).get("compliance_mapping") or []:
            provenance.append(
                {"claim": f"{tid} -> {m.get('framework')}", "source": m.get("source", "")}
            )
    return provenance


# ── Report data model ────────────────────────────────────────────────────────


def build_report_data(
    results_path: str | Path,
    frameworks: list[str] | None = None,
) -> dict[str, Any]:
    """Build the structured report data — the single source every format renders from."""
    results = load_purple_results(results_path)
    compliance = _compliance_map()

    if not results:
        return {
            "generated_at": time.time(),
            "results_path": str(results_path),
            "insufficient_data": True,
            "verdict_distribution": {},
            "tiers": {},
            "matrix_posture": {},
            "framework_rollup": {},
            "findings": [],
            "provenance": [],
        }

    verdict_distribution: dict[str, int] = dict.fromkeys(_VERDICT_ORDER, 0)
    for rec in results:
        v = rec.get("capability_verdict", "UNAVAILABLE")
        verdict_distribution[v] = verdict_distribution.get(v, 0) + 1

    statuses = _technique_statuses(_technique_evidence(results), compliance)
    confirmed = [tid for tid, st in statuses.items() if st["verdict"] == "CONFIRMED"]
    tiers: dict[str, float] = {
        "eligible": len(statuses),
        "exercised": sum(1 for st in statuses.values() if st["evidence"]),
        "detected": len(confirmed),
        "rule_exists": sum(1 for st in statuses.values() if st["has_rule"]),
    }
    tiers["exercised_pct"] = round(tiers["exercised"] / tiers["eligible"] * 100, 1)
    tiers["detected_pct"] = round(tiers["detected"] / tiers["eligible"] * 100, 1)

    return {
        "generated_at": time.time(),
        "results_path": str(results_path),
        "insufficient_data": False,
        "verdict_distribution": verdict_distribution,
        "tiers": tiers,
        "matrix_posture": _matrix_posture(statuses, compliance),
        "framework_rollup": _framework_rollup(compliance, statuses, frameworks),
        "findings": _findings(statuses, compliance),
        "provenance": _provenance(results_path, statuses, compliance),
    }


# ── Rendering (Markdown + HTML) ──────────────────────────────────────────────


def _section_summary(data: dict[str, Any]) -> list[str]:
    lines = ["## 1. Executive Summary", ""]
    vd = data["verdict_distribution"]
    total = sum(vd.values()) or 1
    lines.append("| Verdict | Count | % |")
    lines.append("|---------|-------|---|")
    for v in _VERDICT_ORDER:
        c = vd.get(v, 0)
        lines.append(f"| {v} | {c} | {round(c / total * 100, 1)}% |")
    gaps = [f for f in data["findings"] if f["verdict"] == "GAP"]
    unproven = [f for f in data["findings"] if f["verdict"] == "INSUFFICIENT-DATA"]
    lines += [
        "",
        f"**Detected:** {data['tiers']['detected']}/{data['tiers']['eligible']} technique(s) "
        f"confirmed on real, non-synthetic telemetry. **Gaps:** {len(gaps)} exercised but "
        f"unconfirmed. **Unproven:** {len(unproven)} with no result at all "
        "(INSUFFICIENT-DATA — not counted as covered).",
        "",
    ]
    return lines


def _section_posture(data: dict[str, Any]) -> list[str]:
    lines = ["## 2. Coverage Posture", ""]
    lines.append(
        "| Matrix | Covered | Red-only (gap) | Blue-only (rule, unexercised) | Unassessed | Total |"
    )
    lines.append(
        "|--------|---------|----------------|-------------------------------|------------|-------|"
    )
    for mx, row in sorted(data["matrix_posture"].items()):
        lines.append(
            f"| {mx} | {row['covered']} | {row['red_only']} | {row['blue_only']} | "
            f"{row['unassessed']} | {row['total']} |"
        )
    t = data["tiers"]
    lines += [
        "",
        f"- Eligible {t['eligible']} | exercised {t['exercised']} ({t['exercised_pct']}%) | "
        f"detection rule exists {t['rule_exists']} | confirmed detected {t['detected']} "
        f"({t['detected_pct']}%) — a rule existing is not a confirmed detection.",
        "",
    ]
    return lines


def _section_frameworks(data: dict[str, Any]) -> list[str]:
    lines = ["## 3. Framework Mapping", ""]
    if not data["framework_rollup"]:
        lines.append("_No framework mappings matched the requested filter._")
    else:
        lines.append("| Framework | Control/Tactic/Requirement | Mapped | Detected | % | Source |")
        lines.append(
            "|-----------|------------------------------|--------|----------|---|--------|"
        )
        for entry in sorted(
            data["framework_rollup"].values(), key=lambda e: (e["framework"], e["label"])
        ):
            lines.append(
                f"| {entry['framework']} | {entry['label']} | {entry['mapped_count']} | "
                f"{entry['detected_count']} | {entry['detected_pct']}% | {entry['source']} |"
            )
    return lines + [""]


def _section_findings(data: dict[str, Any]) -> list[str]:
    lines = [
        "## 4. Findings",
        "",
        "_Detection status is recorded per episode (per-technique correlation is not persisted), "
        "so a CONFIRMED episode is attributed to every technique in that episode's ground truth._",
        "",
        "| Technique | Matrix | Verdict | Evidence | Mapped Controls | Remediation |",
        "|-----------|--------|---------|----------|------------------|-------------|",
    ]
    for f in data["findings"]:
        controls = ", ".join(c for c in f["mapped_controls"] if c) or "—"
        evidence = "; ".join(f["evidence"]) or "no result"
        lines.append(
            f"| {f['technique_id']} | {', '.join(f['matrix'])} | {f['verdict']} | "
            f"{evidence} | {controls} | {f['remediation']} |"
        )
    return lines + [""]


def _section_provenance(data: dict[str, Any]) -> list[str]:
    lines = ["## 5. Provenance Appendix", "", "| Claim | Source |", "|-------|--------|"]
    for p in data["provenance"]:
        lines.append(f"| {p['claim']} | {p['source']} |")
    return lines


def _render_markdown(data: dict[str, Any]) -> str:
    lines = [
        "<!-- GENERATED FROM grounded results + coverage map — do not hand-edit, "
        "re-run `python3 -m portal.modules.security.core compliance-report` -->",
        "# Portal 5 — Compliance & Framework Posture Report",
        "",
        f"Results source: `{data['results_path']}`",
        f"Generated: {time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime(data['generated_at']))}",
        "",
    ]

    if data["insufficient_data"]:
        return "\n".join(
            lines
            + [
                "## Executive Summary",
                "",
                "**INSUFFICIENT-DATA** — no purple results found at the given path.",
                "",
            ]
        )

    for section in (
        _section_summary,
        _section_posture,
        _section_frameworks,
        _section_findings,
        _section_provenance,
    ):
        lines += section(data)
    return "\n".join(lines)


def _render_html(data: dict[str, Any], markdown: str) -> str:
    """Minimal HTML wrapper around the same markdown-derived content — cheap,
    render-from-source, no separate data path to drift from the .md."""
    import html

    escaped = html.escape(markdown)
    return (
        "<!DOCTYPE html>\n<html><head><meta charset='utf-8'>"
        "<title>Portal 5 Compliance Report</title>"
        "<style>body{font-family:sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem}"
        "pre{white-space:pre-wrap}</style></head><body>\n"
        f"<pre>{escaped}</pre>\n</body></html>\n"
    )


def generate_report(
    results_path: str | Path,
    formats: list[str],
    frameworks: list[str] | None = None,
    output_dir: Path | None = None,
) -> dict[str, str]:
    """Generate the report in the requested formats. Returns {format: path}."""
    output_dir = output_dir or _REPORTS_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    data = build_report_data(results_path, frameworks=frameworks)
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(data["generated_at"]))

    written: dict[str, str] = {}
    markdown = _render_markdown(data)

    if "md" in formats:
        path = output_dir / f"compliance_report_{ts}.md"
        path.write_text(markdown, encoding="utf-8")
        written["md"] = str(path)

    if "html" in formats:
        path = output_dir / f"compliance_report_{ts}.html"
        path.write_text(_render_html(data, markdown), encoding="utf-8")
        written["html"] = str(path)

    if "pdf" in formats:
        # PDF is optional and generated from the markdown/HTML via the pdf
        # skill — never hand-rolled. Not implemented in this offline/headless
        # environment (no access to /mnt/skills/public/pdf/SKILL.md tooling
        # here); report that honestly rather than fake a PDF file.
        written["pdf"] = "SKIPPED: pdf skill not available in this environment"

    return written


# ── CLI entry point ───────────────────────────────────────────────────────────


def compliance_report_main(argv: list[str] | None = None) -> int:
    """Entry point for `python3 -m portal.modules.security.core compliance-report`."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Render a NIST/MITRE-Enterprise-OT-ICS/NERC-CIP compliance posture report "
        "from grounded purple results.",
    )
    parser.add_argument("--results", required=True, metavar="FILE", help="Purple results JSON file")
    parser.add_argument("--format", default="md", help="Comma-separated: md,html,pdf")
    parser.add_argument(
        "--framework",
        default="",
        help="Comma-separated filter: nist-800-53,nerc-cip,mitre-attack,mitre-attack-ics",
    )
    parser.add_argument(
        "--output-dir", default="", help="Override output directory (default: reports/)"
    )
    args = parser.parse_args(argv)

    formats = [f.strip() for f in args.format.split(",") if f.strip()]
    frameworks = [f.strip() for f in args.framework.split(",") if f.strip()] or None
    output_dir = Path(args.output_dir) if args.output_dir else None

    written = generate_report(args.results, formats, frameworks=frameworks, output_dir=output_dir)
    for fmt, path in written.items():
        print(f"{fmt}: {path}")
    return 0
