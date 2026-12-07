"""Config-family checks: portal.yaml load + Rule 6 single-source-of-truth."""

from __future__ import annotations

import json
import os
import urllib.request

from ._shared import REPO_ROOT
from .registry import register


@register("config_loads", "C. config round-trip", order=2)
def check_config_loads() -> tuple[str, str, list[dict]]:
    """C. portal.yaml loads via PortalConfig."""
    from portal.platform.inference.config import load_portal_config

    cfg = load_portal_config()
    n_ws = len(cfg.workspaces)
    n_mcp = len(cfg.mcp_fleet)
    n_models = len(cfg.models)
    if n_ws == 0:
        return "FAIL", "PortalConfig.workspaces is empty", []
    if n_mcp == 0:
        return "WARN", "PortalConfig.mcp_fleet is empty (unusual)", []
    return "PASS", f"{n_ws} workspaces · {n_mcp} MCP · {n_models} models", []


@register("co_resident_fit", "K. declared working sets fit the guard budget", order=10)
def check_co_resident_fit() -> tuple[str, str, list[dict]]:
    """K. FAIL a co_resident set over the live guard budget; WARN on yield-over or offline."""
    from portal.platform.inference.config import load_portal_config

    sets = load_portal_config().working_sets
    if not sets:
        return "PASS", "no working sets declared", []
    base = (
        os.environ.get("PORTAL5_WORKING_SET_PREFLIGHT_URL")
        or os.environ.get("PIPELINE_URL")
        or "http://localhost:9099"
    ).rstrip("/")
    key = os.environ.get("PIPELINE_API_KEY") or os.environ.get("PORTAL5_ADMIN_KEY")
    if not key:
        return "WARN", "live fit unavailable: set PIPELINE_API_KEY (or PORTAL5_ADMIN_KEY)", []
    request = urllib.request.Request(  # noqa: S310 - operator-configured localhost URL
        f"{base}/admin/seat-fit",
        data=b"{}",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
            report = json.load(response)
    except Exception as exc:
        return "WARN", f"live fit unavailable: {type(exc).__name__}: {exc}", []
    rows = {str(row.get("working_set")): row for row in report.get("working_sets") or []}
    details: list[dict] = []
    over_co: list[str] = []
    over_yield: list[str] = []
    unknown: list[str] = []
    for set_id in sets:
        row = rows.get(str(set_id))
        mode = str(sets[set_id].mode)  # the declaration being pushed, not the deployed copy
        fits = None if row is None else row.get("fits")
        projected = None if row is None else row.get("projected_gib")
        budget = None if row is None else row.get("budget_gib")
        status = "PASS" if fits is True else "FAIL" if fits is False else "WARN"
        details.append(
            {
                "name": str(set_id),
                "status": status,
                "detail": f"mode={mode} projected={projected} GiB budget={budget} GiB fits={fits}",
            }
        )
        if fits is None:
            unknown.append(str(set_id))
        elif fits is False:
            (over_yield if mode == "yield" else over_co).append(str(set_id))
    if over_co:
        return "FAIL", f"co-resident sets over budget: {', '.join(over_co)}", details
    if over_yield or unknown:
        parts = []
        if over_yield:
            parts.append(f"yield sets over budget (serialize by design): {', '.join(over_yield)}")
        if unknown:
            parts.append(f"projection unknown: {', '.join(unknown)}")
        return "WARN", "; ".join(parts), details
    return "PASS", f"{len(details)} declared working set(s) fit the guard budget", details


def _uncensored_router_violations(workspaces: dict[str, object]) -> list[str]:
    """Return uncensored seats that remain eligible for automatic routing."""
    markers = ("uncensored", "abliterated", "heretic")

    def matches(*values: object) -> bool:
        text = " ".join(str(value) for value in values if value is not None).casefold()
        return any(marker in text for marker in markers)

    violations = []
    for workspace_id, spec in workspaces.items():
        if workspace_id == "auto" or workspace_id.startswith("bench-"):
            continue
        if matches(workspace_id, spec.name, spec.model_hint, spec.guardrail):
            if spec.router is not False:
                violations.append(workspace_id)
        for variant_id, variant in spec.variants.items():
            if not matches(
                variant_id,
                variant.get("name"),
                variant.get("model_hint"),
                variant.get("guardrail"),
            ):
                continue
            if spec.router is not False and variant.get("router") is not False:
                violations.append(f"{workspace_id}::{variant_id}")
    return violations


@register("uncensored_router_targets", "E. uncensored seats explicit only", order=4)
def check_uncensored_router_targets() -> tuple[str, str, list[dict]]:
    """Fail when an uncensored or abliterated seat can be selected by auto."""
    from portal.platform.inference.config import load_portal_config

    violations = _uncensored_router_violations(load_portal_config(include_bench=True).workspaces)
    if violations:
        return "FAIL", f"auto-routable uncensored seats: {', '.join(sorted(violations))}", []
    return "PASS", "all uncensored and abliterated seats require explicit selection", []


@register("rule_6", "D. Rule 6 cross-check", order=3)
def check_rule_6() -> tuple[str, str, list[dict]]:
    """D. portal.yaml workspaces ↔ backends.yaml workspace_routing ↔ WORKSPACES.

    Workspaces owned by a disabled module (bench-* under `eval`, auto-video
    under `video` — both off by default) are gated off WORKSPACES, so
    ws_router is compared against portal.yaml's module-enabled subset (plus
    eval when PORTAL_ENABLE_EVAL is set). workspace_routing is different: it's
    a static backend-group lookup table for every known workspace, NOT gated
    on module-enabled state (see sync_config.emit_workspace_routing's
    docstring — gating it on live enable state made its completeness depend
    on whatever env var happened to be set in whichever shell last ran
    sync-config, found live 2026-07-18), so ws_backends is compared against
    the full set instead.
    """
    import yaml

    from portal.platform.inference.config import (
        TASK_MODEL_WORKSPACE,
        _eval_enabled,
        load_portal_config,
    )
    from portal.platform.inference.router.workspaces import WORKSPACES
    from portal.platform.wiki.adapters.modules import enabled_modules

    cfg = load_portal_config()
    # Check routing against the full catalog regardless of eval state.
    ws_all = set(load_portal_config(include_bench=True).workspaces.keys())
    eval_on = _eval_enabled()
    live_mods = set(enabled_modules()) | ({"eval"} if eval_on else set())
    ws_yaml = {
        wid
        for wid, spec in cfg.workspaces.items()
        if spec.module in live_mods or wid == TASK_MODEL_WORKSPACE
    }
    ws_router = set(WORKSPACES.keys())

    backends_path = REPO_ROOT / "config" / "backends.yaml"
    backends = yaml.safe_load(backends_path.read_text())
    ws_backends = set(backends.get("workspace_routing", {}).keys())

    if ws_yaml != ws_router or ws_all != ws_backends:
        details = []
        if ws_yaml - ws_router:
            details.append(f"yaml extra: {ws_yaml - ws_router}")
        if ws_router - ws_yaml:
            details.append(f"router extra: {ws_router - ws_yaml}")
        if ws_all - ws_backends:
            details.append(f"backends missing: {ws_all - ws_backends}")
        if ws_backends - ws_all:
            details.append(f"backends extra: {ws_backends - ws_all}")
        return "FAIL", "; ".join(details), []
    return (
        "PASS",
        f"WORKSPACES agrees with portal.yaml ({len(ws_yaml)}); workspace_routing covers all {len(ws_all)}",
        [],
    )


@register("pending_verdicts_backlog", "BX. pending model verdicts backlog cap", order=73)
def check_pending_verdicts_backlog() -> tuple[str, str, list[dict]]:
    """BX. WARN when the pending model verdicts ledger grows without operator
    action. The ledger at config/PENDING_MODEL_VERDICTS.md is regenerated by
    scripts/model_cleanup_audit.py and lists every bench-tied model with real
    eval evidence but no promote/decline decision — exactly the backlog
    TASK_MODEL_DISK_RECLAIM_V1 was written to drive down. This check makes
    the backlog visible in the standard gate output so it can't quietly
    re-grow.

    Soft cap (WARN): 25 pending entries OR 300 GB.
    Anything over: PASS with an actionable note.

    Never FAILs — the ledger is an operational-discipline signal, not a
    correctness invariant. Missing ledger is PASS (fresh repo).
    """
    import re

    ledger = REPO_ROOT / "config" / "PENDING_MODEL_VERDICTS.md"
    if not ledger.exists():
        return "PASS", "no pending verdicts ledger present", []

    entry_re = re.compile(r"^- \[ \] `([^`]+)` — ([\d.]+) GB", re.M)
    entries = entry_re.findall(ledger.read_text(encoding="utf-8"))
    n = len(entries)
    gb = sum(float(x[1]) for x in entries)

    soft_n = 25
    soft_gb = 300.0
    if n <= soft_n and gb <= soft_gb:
        return "PASS", f"{n} pending, {gb:.1f} GB — under soft cap ({soft_n} / {soft_gb} GB)", []

    top = sorted(entries, key=lambda x: -float(x[1]))[:5]
    top_txt = ", ".join(f"{t} ({s} GB)" for t, s in top)
    return (
        "PASS",
        (
            f"{n} pending verdicts, {gb:.1f} GB — over soft cap "
            f"({soft_n} / {soft_gb} GB); run scripts/pending_verdicts_evidence.py "
            f"and record decisions in config/PENDING_MODEL_VERDICTS.md. "
            f"Biggest: {top_txt}"
        ),
        [],
    )
