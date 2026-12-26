#!/usr/bin/env python3
"""Portal 5 system validation — fast smoke check before launching the full
QAT / bench passes.

Run from repo root:
    python3 scripts/validate_system.py
    python3 scripts/validate_system.py --verbose
    python3 scripts/validate_system.py --skip-pytest    # skip the unit run
    python3 scripts/validate_system.py --skip-lifespan  # skip lifespan
    python3 scripts/validate_system.py --json           # machine-readable

This harness REPORTS; it never blocks a push or CI. The blocking gates are the
unit suite, ruff lint+format, gitleaks, the test budget (test lines must not
rise), the no-tracked-`coding_task/` check and the raw-run-output guard — see
`.pre-commit-config.yaml` and `.github/workflows/unit-tests.yml`. Every run
still prints its findings and writes a dated JSON report (default
`$PORTAL_DATA_ROOT/reports/validate_system/validate_system_<YYYYMMDD>.json`,
override with `--report-dir`) whose `open_findings.by_check` maps each failing
check to a count an exporter can show on the build board.

Exit codes:
    0   — the run finished (findings, if any, are in the report)
    2   — script setup error (bad arguments); a crash exits non-zero, and
          scripts/prepush_validate.sh swallows both

This script does NOT require a live Ollama / Open WebUI / Docker stack.

The check set is defined by the registry, not by this docstring. An
enumeration here went stale within months of being written — it still
advertised about a dozen checks after the registry had grown past two
hundred. To see the live set:

    uv run python -c "
    import sys; sys.path.insert(0, '.')
    from scripts.validation import all_checks
    for slug, label, _ in all_checks(): print(label)
    "

Designed to run in under 60 seconds on the M4 Pro Mac Mini. Use this as
the gate before kicking off the full long-running suites:

    python3 scripts/validate_system.py && \
    uv run --extra dev python -m live.qat
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# ── Setup ─────────────────────────────────────────────────────────────────────
# Bootstrap the repo root onto sys.path so the scripts.validation package can be
# imported (the package's own _shared.py REPO_ROOT is the same value).
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from scripts.validation import all_checks  # noqa: E402
from scripts.validation.blue_orchestration import (  # noqa: E402, F401
    check_barrier_tools_gate,
    check_benign_alert_fatigue,
    check_blue_orchestration_axis,
    check_budget_backward_compat,
    check_budget_starve_reaches_expert,
    check_challenge_reality,
    check_council_agreement_gate,
    check_council_bench_semantics,
    check_council_participation_floor,
    check_fleet_health_reality,
    check_mentor_discipline,
    check_model_inventory_reality,
    check_multichain_consolidation_gate,
    check_notify_scoreboard_semantics,
    check_perception_lab_scope,
    check_recall_attribution_boundary,
    check_recall_metric,
    check_single_council_quorum,
    check_subtechnique_discriminator_gate,
    check_trajectory_scoring_honesty,
)
from scripts.validation.compliance_acceptance import (  # noqa: E402, F401
    check_compliance_acceptance_currency,
    check_compliance_seat_template_identity,
)
from scripts.validation.compliance_currency import (  # noqa: E402, F401
    check_citation_derivation_singleton,
    check_compliance_corpus_currency,
    check_jurisdiction_domain,
)
from scripts.validation.config import check_config_loads, check_rule_6  # noqa: E402, F401
from scripts.validation.inference import (  # noqa: E402, F401
    check_cli_introspection,
    check_hint_validator,
    check_imports,
    check_lifespan,
    check_pipeline_assembles,
    check_unit_tests,
)
from scripts.validation.lab import (  # noqa: E402, F401
    check_lab_setup_readiness,
    check_lab_target_catalog,
)
from scripts.validation.personas import (  # noqa: E402, F401
    check_alias_ratchet,
    check_eval_workspace_config_hygiene,
    check_mcp_module_tag,
    check_persona_intent,
    check_persona_module_tag,
    check_persona_prompt_uniqueness,
    check_routing_regression,
    check_workspace_module_tag,
)
from scripts.validation.platform import check_agent_core  # noqa: E402, F401
from scripts.validation.security_bench import (  # noqa: E402, F401
    check_bench_parallel_dispatch_safety,
    check_bench_security_catalog,
    check_bench_supervisor_integrity,
    check_candidate_eval_integrity,
    check_capability_graph,
    check_capability_index,
    check_ci_parity,
    check_drift_gate,
    check_goal_decide_dryrun,
    check_kali_rescore_integrity,
    check_labexec_coverage,
    check_live_exec_integrity,
    check_loop_dry_run,
    check_no_undefined_names,
    check_oracle_registry_consistency,
    check_persona_workspace_resolution,
    check_playbook_validation,
    check_rbp_evidence_grounding,
    check_scenario_oracle_matrix,
    check_self_index_integrity,
    check_shim_contract,
    check_stage2_propose_integrity,
    check_telemetry_contracts,
    check_triage_layer2_integrity,
    check_valid_workspaces_resolve,
)
from scripts.validation.telemetry import check_complexity_census  # noqa: E402, F401
from scripts.validation.test_hygiene import check_test_paths_tracked  # noqa: E402, F401
from scripts.validation.wfe import check_wfe_fitness_ledger  # noqa: E402, F401


# ── Result tracking ───────────────────────────────────────────────────────────
@dataclass
class CheckResult:
    name: str
    status: str  # "PASS" | "FAIL" | "SKIP" | "WARN"
    detail: str = ""
    elapsed_ms: int = 0
    sub_results: list[dict[str, Any]] = field(default_factory=list)
    slug: str = ""


def _data_root() -> Path:
    """Raw run output lives outside the checkout (B6/R5); default matches the platform."""
    return Path(os.environ.get("PORTAL_DATA_ROOT", str(Path.home() / "AI_Output" / "portal-data")))


def _git(*args: str) -> str:
    try:
        out = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False, timeout=10
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


class Validator:
    def __init__(
        self, *, verbose: bool = False, emit_json: bool = False, report_dir: Path | None = None
    ):
        self.verbose = verbose
        self.emit_json = emit_json
        self.report_dir = report_dir or (_data_root() / "reports" / "validate_system")
        self.results: list[CheckResult] = []
        self.started_at = time.time()

    def run(
        self, name: str, fn: Callable[[], tuple[str, str, list[dict[str, Any]]]], *, slug: str = ""
    ) -> CheckResult:
        """Run a single check. fn returns (status, detail, sub_results)."""
        t0 = time.time()
        try:
            if self.emit_json:
                # In --json mode the only output must be the JSON document. Some
                # checks (lab-setup readiness, detector self-tests) print to
                # stdout directly; capture and discard it so the emitted JSON is
                # parseable.
                import contextlib
                import io

                with contextlib.redirect_stdout(io.StringIO()):
                    status, detail, sub = fn()
            else:
                status, detail, sub = fn()
        except Exception as e:
            status, detail, sub = "FAIL", f"{type(e).__name__}: {e}", []
        elapsed_ms = int((time.time() - t0) * 1000)
        r = CheckResult(
            name=name,
            status=status,
            detail=detail,
            elapsed_ms=elapsed_ms,
            sub_results=sub,
            slug=slug,
        )
        self.results.append(r)
        if not self.emit_json:
            self._emit(r)
        return r

    def _emit(self, r: CheckResult) -> None:
        icon = {"PASS": "✓", "FAIL": "✗", "SKIP": "○", "WARN": "!"}[r.status]
        timing = f"({r.elapsed_ms:>4d}ms)"
        line = f"  {icon} {r.name:<32s} {timing}"
        if r.detail and (self.verbose or r.status != "PASS"):
            line += f"  — {r.detail}"
        print(line, file=sys.stderr if r.status == "FAIL" else sys.stdout)
        if self.verbose and r.sub_results:
            for sub in r.sub_results:
                sub_icon = {"PASS": "✓", "FAIL": "✗", "SKIP": "○", "WARN": "!"}.get(
                    sub.get("status", ""), "·"
                )
                print(f"      {sub_icon} {sub.get('name', '?')}: {sub.get('detail', '')}")

    def _open_findings(self) -> dict[str, dict[str, Any]]:
        """One entry per failing or warning check — the build board's row set."""
        return {
            (r.slug or r.name): {"label": r.name, "status": r.status, "detail": r.detail}
            for r in self.results
            if r.status in ("FAIL", "WARN")
        }

    def write_report(self, totals_ms: int) -> Path | None:
        """Write the dated JSON report; a write failure is reported, never raised."""
        now = datetime.now(UTC)
        findings = self._open_findings()
        report = {
            "schema": "portal5.validate_system.report/1",
            "generated_at": now.isoformat(timespec="seconds"),
            "date": now.strftime("%Y%m%d"),
            "blocking": False,
            "repo_root": str(REPO_ROOT),
            "commit": _git("rev-parse", "HEAD"),
            "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
            "elapsed_ms": totals_ms,
            "totals": {
                "pass": sum(1 for r in self.results if r.status == "PASS"),
                "fail": sum(1 for r in self.results if r.status == "FAIL"),
                "warn": sum(1 for r in self.results if r.status == "WARN"),
                "skip": sum(1 for r in self.results if r.status == "SKIP"),
            },
            "open_findings": {"total": len(findings), "by_check": findings},
            "checks": [
                {
                    "slug": r.slug,
                    "name": r.name,
                    "status": r.status,
                    "detail": r.detail,
                    "elapsed_ms": r.elapsed_ms,
                    "sub_results": r.sub_results,
                }
                for r in self.results
            ],
        }
        path = self.report_dir / f"validate_system_{report['date']}.json"
        try:
            self.report_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        except OSError as e:
            print(f"  ! report not written ({path}): {e}", file=sys.stderr)
            return None
        return path

    def summary(self) -> int:
        passes = sum(1 for r in self.results if r.status == "PASS")
        fails = sum(1 for r in self.results if r.status == "FAIL")
        warns = sum(1 for r in self.results if r.status == "WARN")
        skips = sum(1 for r in self.results if r.status == "SKIP")
        total_ms = int((time.time() - self.started_at) * 1000)
        report_path = self.write_report(total_ms)

        if self.emit_json:
            print(
                json.dumps(
                    {
                        "elapsed_ms": total_ms,
                        "passes": passes,
                        "fails": fails,
                        "warns": warns,
                        "skips": skips,
                        "report": str(report_path) if report_path else None,
                        "results": [
                            {
                                "slug": r.slug,
                                "name": r.name,
                                "status": r.status,
                                "detail": r.detail,
                                "elapsed_ms": r.elapsed_ms,
                                "sub_results": r.sub_results,
                            }
                            for r in self.results
                        ],
                    },
                    indent=2,
                )
            )
        else:
            print()
            print(
                f"  {passes} pass · {fails} fail · {warns} warn · {skips} skip"
                f"  ({total_ms}ms total)"
            )
            if report_path:
                print(f"  report: {report_path}")
            if fails:
                print(
                    f"  ! {fails} open finding(s) — report only, this does not block a push"
                    f" or CI. Fix what matters; the count is on the report."
                )
            else:
                print("  ✓ no open findings.")

        return 0


# ── Main ──────────────────────────────────────────────────────────────────────
# The registry owns the check inventory and its canonical order. F/G/H (lifespan,
# CLI introspection, unit-test suite) are the three checks gated by --skip-* flags;
# they are registered like every other check and wrapped here based on argv so the
# --json output is byte-identical to the pre-registry harness.


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Portal 5 system validation — pre-flight check before "
        "running the full QAT / bench suites.",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Print sub-check details")
    parser.add_argument(
        "--skip-pytest",
        action="store_true",
        help="Skip the pytest tests/unit invocation (saves ~15s)",
    )
    parser.add_argument(
        "--skip-lifespan", action="store_true", help="Skip the lifespan check (saves ~5s)"
    )
    parser.add_argument(
        "--skip-cli", action="store_true", help="Skip CLI subprocess checks (saves ~10s)"
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit JSON instead of human-readable output"
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=None,
        help="Where the dated JSON report lands (default $PORTAL_DATA_ROOT/reports/validate_system)",
    )
    args = parser.parse_args()

    v = Validator(verbose=args.verbose, emit_json=args.json, report_dir=args.report_dir)

    if not args.json:
        print(f"Portal 5 system validation — {REPO_ROOT}")
        print()

    skip = {
        "lifespan": args.skip_lifespan,
        "cli": args.skip_cli,
        "unit_tests": args.skip_pytest,
    }
    skip_detail = {
        "lifespan": "--skip-lifespan",
        "cli": "--skip-cli",
        "unit_tests": "--skip-pytest",
    }
    for slug, label, fn in all_checks():
        if skip.get(slug):
            detail = skip_detail[slug]

            def _skip(detail: str = detail) -> tuple[str, str, list[dict[str, Any]]]:
                return "SKIP", detail, []

            v.run(label, _skip, slug=slug)
        else:
            v.run(label, fn, slug=slug)

    return v.summary()


if __name__ == "__main__":
    sys.exit(main())
