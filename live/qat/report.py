"""QAT report writers: results.jsonl, QAT_REPORT.md, review.html.

The markdown report is the capability-by-capability acceptance matrix with
exposure gaps and categorized defects; review.html is the operator [GATE]
sign-off packet with an exportable verdicts JSON and a screenshot gallery.
"""

from __future__ import annotations

import html
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from .config import Discovery
from .models import QATResult, QATScenario, Status

VERDICT_STATUSES: tuple[Status, ...] = (
    Status.PASS,
    Status.WARN,
    Status.FAIL,
    Status.SKIP,
    Status.BLOCKED,
    Status.UNGRADED,
)


def row_payload(row: QATResult) -> dict[str, object]:
    """Row dict plus top-level lineage copied out of evidence for the jsonl."""
    payload = row.to_dict()
    lineage = row.evidence.get("lineage")
    if isinstance(lineage, dict):
        payload["git_sha"] = str(lineage.get("git_sha") or "")
        payload["portal_sha256"] = str(lineage.get("portal_sha256") or "")
        payload["backends_sha256"] = str(lineage.get("backends_sha256") or "")
        payload["resume_chain"] = list(lineage.get("resume_chain") or [])
    return payload


def write_results_jsonl(run_dir: Path, results: list[QATResult]) -> Path:
    path = run_dir / "results.jsonl"
    with path.open("w", encoding="utf-8") as fh:
        for row in results:
            fh.write(json.dumps(row_payload(row), sort_keys=True) + "\n")
    return path


def plumbing_ids(scenarios: list[QATScenario]) -> set[str]:
    return {scenario.scenario_id for scenario in scenarios if "plumbing-only" in scenario.tags}


def smoke_ids(scenarios: list[QATScenario]) -> set[str]:
    """Rows that prove the turn and the serving model, never the answer."""
    return {scenario.scenario_id for scenario in scenarios if "smoke-only" in scenario.tags}


def tool_intent_ids(scenarios: list[QATScenario]) -> set[str]:
    """Natural-language rows that require a tool call but do not grade the answer."""
    return {scenario.scenario_id for scenario in scenarios if "tool-intent-only" in scenario.tags}


def check_type(scenario: QATScenario) -> str:
    if "plumbing-only" in scenario.tags:
        if scenario.expected_tools or "any-tool" in scenario.tags:
            return "direct tool wiring"
        return "runtime / ungraded"
    if "tool-intent-only" in scenario.tags:
        return "ordinary ask; tool routing only"
    if "smoke-only" in scenario.tags:
        return "turn + serving model"
    return "answer, artifact, or contract"


def cutover_blockers(
    scenarios: list[QATScenario], results: list[QATResult]
) -> list[tuple[str, str, str]]:
    """(id, status, why) for every row a cutover may not ship with.

    FAIL, BLOCKED and UNGRADED always block. SKIP and WARN block unless the scenario carries a
    note saying why that outcome is expected (a disabled module, an absent fixture, a health-probe
    row) — an unannotated skip is a capability nobody proved, which is what a release run is
    supposed to surface rather than count as green. UNGRADED means plumbing ran and the answer
    was not judged.
    """
    by_id = {scenario.scenario_id: scenario for scenario in scenarios}
    out: list[tuple[str, str, str]] = []
    for row in acceptance_results(scenarios, results):
        scenario = by_id.get(row.scenario_id)
        if row.status in (Status.FAIL, Status.BLOCKED, Status.UNGRADED):
            out.append((row.scenario_id, row.status.value, row.detail[:160]))
        elif row.status in (Status.SKIP, Status.WARN):
            annotated = scenario is not None and (bool(scenario.notes) or not scenario.enabled)
            if not annotated:
                out.append(
                    (
                        row.scenario_id,
                        row.status.value,
                        f"unannotated {row.status.value}: {row.detail[:140]}",
                    )
                )
    return out


def gate_ids(results: list[QATResult]) -> set[str]:
    """Gate receipt rows (gate-<stage>-<phase>) report the gate, not acceptance."""
    return {row.scenario_id for row in results if row.scenario_id.startswith("gate-")}


def acceptance_results(scenarios: list[QATScenario], results: list[QATResult]) -> list[QATResult]:
    excluded = plumbing_ids(scenarios) | gate_ids(results)
    return [row for row in results if row.scenario_id not in excluded]


def _lineage(row: QATResult) -> dict[str, object]:
    raw = row.evidence.get("lineage")
    return raw if isinstance(raw, dict) else {}


def _lineage_keys(results: list[QATResult]) -> set[tuple[str, str, str]]:
    keys: set[tuple[str, str, str]] = set()
    for row in results:
        lineage = _lineage(row)
        keys.add(
            (
                str(lineage.get("git_sha") or ""),
                str(lineage.get("portal_sha256") or ""),
                str(lineage.get("backends_sha256") or ""),
            )
        )
    return keys


def _one_configuration(results: list[QATResult]) -> tuple[str, str, str] | None:
    """Shared git sha and both config hashes, or None when any row disagrees."""
    if not results:
        return None
    keys = _lineage_keys(results)
    if len(keys) != 1:
        return None
    key = next(iter(keys))
    return key if all(key) else None


def _short(value: str) -> str:
    return value[:12] if value else "absent"


def capability(scenario: QATScenario) -> str:
    """Capability column: stage + phase + workspace family."""
    family = scenario.model_slug.split("::")[0]
    return f"stage {scenario.stage} · {scenario.phase} · {family}"


def _counts_text(rows: list[QATResult]) -> str:
    counts = Counter(row.status.value for row in rows)
    return (
        f"{counts['PASS']} PASS / {counts['WARN']} WARN / {counts['FAIL']} FAIL"
        f" / {counts['SKIP']} SKIP / {counts['BLOCKED']} BLOCKED"
        f" / {counts['UNGRADED']} UNGRADED"
    )


def _verdict_lines(
    acceptance: list[QATResult],
    plumbing_count: int,
    smoke: set[str] | None = None,
    tool_intent: set[str] | None = None,
) -> list[str]:
    smoke = smoke or set()
    tool_intent = tool_intent or set()
    graded = [row for row in acceptance if row.scenario_id not in (smoke | tool_intent)]
    intent_rows = [row for row in acceptance if row.scenario_id in tool_intent]
    smoke_rows = [row for row in acceptance if row.scenario_id in smoke]
    status_line = (
        f"Acceptance status (all non-plumbing checks): **{_counts_text(acceptance)}** "
        f"over {len(acceptance)} scenarios."
    )
    verdict = f"Quality-graded verdict: **{_counts_text(graded)}** over {len(graded)} scenarios."
    if graded and _one_configuration(graded) is None:
        verdict += " Rows do not share one git sha and one pair of config hashes."
    lines = [
        status_line,
        "",
        verdict,
        "",
        f"Intent-only (ordinary request + required tool call; answer unread): {len(intent_rows)} —"
        f" {_counts_text(intent_rows)}. These rows check tool routing, not answer quality.",
        "",
    ]
    if smoke_rows:
        lines += [
            f"Smoke (turn + serving model only; the answer is unread): {len(smoke_rows)} —"
            f" {_counts_text(smoke_rows)}. An operator worksheet score is the only thing"
            " that grades these.",
            "",
        ]
    lines += [
        f"Plumbing-only (runtime or direct tool checks; excluded from the verdict): {plumbing_count}.",
        "",
        f"UNGRADED (plumbing proved; answer content unread): {sum(row.status is Status.UNGRADED for row in acceptance)}.",
        "",
    ]
    return lines


def _read_this_rows(results: list[QATResult]) -> list[tuple[str, str, str]]:
    flagged: list[tuple[str, str, str]] = []
    for row in results:
        raw = row.evidence.get("read_this")
        if isinstance(raw, str) and raw.strip():
            flagged.append((row.scenario_id, row.status.value, raw.strip()))
    return flagged


def _html_detail(row: QATResult) -> str:
    detail = row.detail[:200]
    raw = row.evidence.get("read_this")
    if isinstance(raw, str) and raw.strip() and raw.strip() not in detail:
        return f"{detail} [read_this: {raw.strip()}]"
    return detail


def _read_this_lines(results: list[QATResult]) -> list[str]:
    flagged = _read_this_rows(results)
    lines = ["", "## Judge flagged for reading", ""]
    if not flagged:
        lines.append("- none")
        return lines
    lines.append(f"{len(flagged)} row(s) carry read_this.")
    lines += ["", "| Scenario | Status | Reason |", "|---|---|---|"]
    lines += [
        f"| {sid} | {status} | {reason.replace('|', '\\|')} |" for sid, status, reason in flagged
    ]
    return lines


def _cutover_lines(scenarios: list[QATScenario], results: list[QATResult]) -> list[str]:
    blockers = cutover_blockers(scenarios, results)
    lines = ["", "## Cutover blockers", ""]
    if not blockers:
        lines.append("- none: no FAIL, no BLOCKED, no UNGRADED, and every SKIP/WARN is annotated")
        return lines
    lines += ["| Scenario | Status | Why |", "|---|---|---|"]
    lines += [f"| {sid} | {status} | {why} |" for sid, status, why in blockers]
    return lines


def _one_configuration_lines(results: list[QATResult]) -> list[str]:
    agreed = _one_configuration(results)
    if agreed is not None:
        return [
            f"One configuration: git `{agreed[0]}` · portal.yaml `{agreed[1]}`"
            f" · backends.yaml `{agreed[2]}`.",
            "",
        ]
    keys = _lineage_keys(results)
    if len(keys) > 1:
        return [
            f"**Multiple configurations**: these {len(results)} rows span {len(keys)} distinct"
            f" (git sha, portal.yaml, backends.yaml) lineages — the verdict above is not from"
            f" one run; see Per-row lineage.",
            "",
        ]
    if len(keys) == 1:
        return [
            "**Configuration lineage incomplete**: rows do not share one git sha and one pair of config hashes.",
            "",
        ]
    return []


def _provenance_lines(provenance: dict[str, object], result_count: int) -> list[str]:
    sha = str(provenance.get("git_sha") or "")
    lines = [
        "## Run provenance",
        "",
        f"- this run's git sha: {sha or 'unknown (no git metadata)'}",
        f"- portal.yaml sha256: {provenance.get('portal_sha256') or 'absent'}",
        f"- backends.yaml sha256: {provenance.get('backends_sha256') or 'absent'}",
        f"- created: {provenance.get('created_at', '')}",
    ]
    chain = provenance.get("resume_chain") or []
    if isinstance(chain, list) and chain:
        lines.append("- resume chain: " + " -> ".join(str(item) for item in chain))
    refused = provenance.get("refused_keeps") or []
    if isinstance(refused, list):
        for item in refused:
            if isinstance(item, dict):
                lines.append(
                    f"- refused to keep {item.get('scenario_id', '')}: {item.get('reason', '')}"
                )
    resume_dir = str(provenance.get("resume_dir") or "")
    if resume_dir:
        resume_sha = str(provenance.get("resume_sha") or "")
        lines.append(
            f"- stitched rows: {provenance.get('stitched_rows', 0)} of {result_count} "
            f"from {resume_dir} ({provenance.get('resume_mode')}), graded by that run — "
            f"its git sha: {resume_sha or 'unknown (predates provenance records)'}"
        )
    return lines


def _lineage_lines(scenarios: list[QATScenario], by_id: dict[str, QATResult]) -> list[str]:
    lines = ["", "## Per-row lineage", ""]
    if not by_id:
        lines.append("- none")
        return lines
    lines += [
        "| Scenario | Git sha | portal.yaml | backends.yaml | Resume chain |",
        "|---|---|---|---|---|",
    ]
    for scenario in scenarios:
        row = by_id.get(scenario.scenario_id)
        if row is None:
            continue
        lineage = _lineage(row)
        chain = lineage.get("resume_chain") or []
        chain_text = " -> ".join(str(item) for item in chain) if isinstance(chain, list) else ""
        lines.append(
            f"| {scenario.scenario_id} | {_short(str(lineage.get('git_sha') or ''))} "
            f"| {_short(str(lineage.get('portal_sha256') or ''))} "
            f"| {_short(str(lineage.get('backends_sha256') or ''))} "
            f"| {chain_text or '—'} |"
        )
    return lines


def _matrix_lines(scenarios: list[QATScenario], by_id: dict[str, QATResult]) -> list[str]:
    lines = [
        "",
        "## Acceptance matrix (capability by capability)",
        "",
        "| Capability | Check type | Scenario | Model | Status | Detail |",
        "|---|---|---|---|---|---|",
    ]
    for scenario in scenarios:
        row = by_id.get(scenario.scenario_id)
        if row is None:
            continue
        detail = row.detail.replace("|", "\\|")[:160]
        model = row.served_model or scenario.model_slug
        lines.append(
            f"| {capability(scenario)} | {check_type(scenario)} | {scenario.scenario_id} | {model} "
            f"| {row.status.value} | {detail} |"
        )
    return lines


def _defect_lines(
    scenarios: list[QATScenario], by_id: dict[str, QATResult], failed_rows: list[QATResult]
) -> list[str]:
    lines = ["", "## Categorized defects (FAIL rows)", ""]
    if not failed_rows:
        lines.append("- none recorded")
        return lines
    defects = Counter(
        row.defect_class.value if row.defect_class else "UNCLASSIFIED" for row in failed_rows
    )
    failed_ids = {row.scenario_id for row in failed_rows}
    lines += [f"- {kind}: {count}" for kind, count in sorted(defects.items())]
    lines += ["", "| Scenario | Defect class | Detail |", "|---|---|---|"]
    for scenario in scenarios:
        row = by_id.get(scenario.scenario_id)
        if row is None or row.scenario_id not in failed_ids:
            continue
        klass = row.defect_class.value if row.defect_class else "UNCLASSIFIED"
        lines.append(f"| {scenario.scenario_id} | {klass} | {row.detail[:120]} |")
    return lines


def _gate_lines(results: list[QATResult]) -> list[str]:
    ids = gate_ids(results)
    rows = [row for row in results if row.scenario_id in ids]
    lines = ["", "## Inter-phase gates", ""]
    if not rows:
        lines.append("- none recorded")
        return lines
    for row in rows:
        meta = row.evidence.get("gate")
        meta = meta if isinstance(meta, dict) else {}
        lines.append(f"### {row.scenario_id} — {row.status.value}")
        lines.append("")
        lines.append(
            f"- memory used {float(meta.get('memory_used_pct') or -1.0):.1f}%"
            f" · resident models {meta.get('resident_models', -1)}"
            f" · waited {float(meta.get('waited_s') or 0.0):.1f}s"
            f" of {float(meta.get('budget_s') or 0.0):.0f}s budget"
        )
        for check in meta.get("checks") or []:
            if isinstance(check, dict):
                lines.append(
                    f"- {check.get('scenario_id', '')} {check.get('status', '')}:"
                    f" {check.get('detail', '')}"
                )
        lines.append("")
    return lines


def write_markdown(
    run_dir: Path,
    discovery: Discovery,
    scenarios: list[QATScenario],
    results: list[QATResult],
    provenance: dict[str, object] | None = None,
) -> Path:
    by_id = {row.scenario_id: row for row in results}
    acceptance = acceptance_results(scenarios, results)
    plumbing = plumbing_ids(scenarios)
    plumbing_count = sum(1 for row in results if row.scenario_id in plumbing)
    failed_rows = [row for row in acceptance if row.status is Status.FAIL]
    lines = [
        "# Portal 5 — Release 1.0 QAT Report",
        "",
        f"Generated: {datetime.now(tz=UTC).isoformat(timespec='seconds')}",
        "",
        *_verdict_lines(
            acceptance,
            plumbing_count,
            smoke_ids(scenarios),
            tool_intent_ids(scenarios),
        ),
        *_one_configuration_lines(acceptance),
        *_read_this_lines(results),
    ]
    if provenance:
        lines += _provenance_lines(provenance, len(results))
    lines += _lineage_lines(scenarios, by_id)
    lines += _matrix_lines(scenarios, by_id)
    lines += ["", "## Exposure gaps (designed vs seeded)", ""]
    if discovery.gaps:
        lines += [f"- {gap}" for gap in discovery.gaps]
    else:
        lines.append("- none: designed roster == OWUI presets")
    lines += _cutover_lines(scenarios, results)
    lines += _defect_lines(scenarios, by_id, failed_rows)
    lines += _gate_lines(results)
    annotations = [
        scenario.notes for scenario in scenarios if scenario.notes and scenario.scenario_id in by_id
    ]
    if annotations:
        lines += ["", "## Annotations", ""]
        lines += [f"- {html.escape(note)}" for note in dict.fromkeys(annotations)]
    path = run_dir / "QAT_REPORT.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _verdicts_json(results: list[QATResult]) -> str:
    payload = [row.to_dict() for row in results]
    return json.dumps(payload, indent=2).replace("</", "<\\/")


def write_review_html(
    run_dir: Path,
    scenarios: list[QATScenario],
    results: list[QATResult],
    shots_dir: Path | None = None,
) -> Path:
    by_id = {r.scenario_id: r for r in results}
    rows: list[str] = []
    for scenario in scenarios:
        row = by_id.get(scenario.scenario_id)
        if row is None:
            continue
        rows.append(
            f"<tr class='{row.status.value.lower()}'><td>{html.escape(scenario.scenario_id)}"
            f"</td><td>{html.escape(check_type(scenario))}</td>"
            f"<td>{html.escape(scenario.model_slug)}</td>"
            f"<td>{row.status.value}</td><td>{html.escape(_html_detail(row))}</td>"
            f"<td><select data-sid='{html.escape(scenario.scenario_id)}'>"
            + "<option selected>PENDING</option>"
            + "".join(f"<option>{s.value}</option>" for s in VERDICT_STATUSES)
            + "</select></td></tr>"
        )
    shots: list[str] = []
    if shots_dir is not None and shots_dir.is_dir():
        shots = [
            f"<figure><img src='screenshots/{html.escape(p.name)}' "
            f"alt='{html.escape(p.stem)}'><figcaption>{html.escape(p.stem)}</figcaption></figure>"
            for p in sorted(shots_dir.glob("*.png"))
        ]
    body = f"""<!doctype html>
<html><head><meta charset='utf-8'><title>QAT Release 1.0 — Gate sign-off</title>
<style>
body{{font-family:monospace;margin:2rem}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:.3rem .5rem;text-align:left}}
tr.fail{{background:#fdd}}tr.blocked{{background:#fbb}}tr.warn{{background:#ffd}}
tr.pass{{background:#dfd}}tr.skip{{background:#eee}}tr.ungraded{{background:#def}}
select{{width:7rem}}figure{{margin:.5rem;display:inline-block}}
img{{max-width:320px;border:1px solid #999}}
</style></head><body>
<h1>QAT Release 1.0 — operator [GATE] sign-off packet</h1>
<p>Set each verdict, then export. Exported verdicts JSON drops next to this file.</p>
<table><thead><tr><th>Scenario</th><th>Check type</th><th>Model</th><th>Runner status</th>
<th>Detail</th><th>Operator verdict</th></tr></thead><tbody>
{"".join(rows)}
</tbody></table>
<h2>Screenshot gallery</h2>
<div id='gallery'>{"".join(shots) or "<p>(no screenshots in this run)</p>"}</div>
<button onclick='exportVerdicts()'>Export verdicts JSON</button>
<script id='verdicts' type='application/json'>{_verdicts_json(results)}</script>
<script>
function exportVerdicts() {{
  const rows = document.querySelectorAll('tbody tr');
  const verdicts = {{}};
  rows.forEach(r => {{
    const sel = r.querySelector('select');
    if (sel) verdicts[sel.dataset.sid] = sel.value;
  }});
  const blob = new Blob([JSON.stringify(verdicts, null, 2)], {{type: 'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'gate_verdicts.json';
  a.click();
}}
</script></body></html>
"""
    path = run_dir / "review.html"
    path.write_text(body, encoding="utf-8")
    return path


def write_reports(
    run_dir: Path,
    discovery: Discovery,
    scenarios: list[QATScenario],
    results: list[QATResult],
    shots_dir: Path | None = None,
    provenance: dict[str, object] | None = None,
) -> dict[str, Path]:
    run_dir.mkdir(parents=True, exist_ok=True)
    return {
        "jsonl": write_results_jsonl(run_dir, results),
        "markdown": write_markdown(run_dir, discovery, scenarios, results, provenance),
        "html": write_review_html(run_dir, scenarios, results, shots_dir),
    }
