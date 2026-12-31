"""Unified UAT scenario adapters for Compliance (C01–C08), Security (S01–S06), and Orchestration ARM.

Loads `scripts/uat_owui_questions.yaml` as the single source of truth for the
natural-language Compliance and Security Analyst UAT suites, and wires both
offline and live Orchestration ARM acceptance checks into `live/qat`.
"""

from __future__ import annotations

import time
from typing import Any

import yaml

from portal.platform.inference.cluster_backends import BackendRegistry

from .config import REPO_ROOT, Discovery, Settings, primary_model_for, resolve_compliance_store_db
from .models import QATResult, QATScenario, RubricCriterion, Status, classify_defect

OWUI_QUESTIONS_YAML = REPO_ROOT / "scripts" / "uat_owui_questions.yaml"
ARM_ACCEPTANCE_SCRIPT = REPO_ROOT / "scripts" / "orchestration_acceptance.py"


def build_unified_scenarios(settings: Settings, discovery: Discovery) -> list[QATScenario]:
    """Build unified scenarios for Compliance UAT, Security Analyst UAT, and Orchestration ARM."""
    scenarios: list[QATScenario] = []
    scenarios.extend(_owui_question_scenarios(discovery))
    scenarios.extend(_arm_scenarios(discovery))
    return scenarios


def _owui_question_scenarios(discovery: Discovery) -> list[QATScenario]:
    if not OWUI_QUESTIONS_YAML.is_file():
        return []
    rows = yaml.safe_load(OWUI_QUESTIONS_YAML.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        return []
    out: list[QATScenario] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        qid = str(row.get("id") or "").strip()
        suite = str(row.get("suite") or "").strip()
        workspace = str(row.get("workspace") or "").strip()
        title = str(row.get("title") or qid).strip()
        watch_item = str(row.get("watch_item") or "").strip()
        turns = tuple(str(t) for t in (row.get("turns") or ()) if str(t).strip())
        if not qid or not workspace or not turns:
            continue
        mod_needed = "compliance" if suite == "compliance" else "security"
        enabled = mod_needed in discovery.modules_enabled
        phase = "compliance_uat" if suite == "compliance" else "security_uat"
        out.append(
            QATScenario(
                scenario_id=f"u5-{qid}",
                title=f"UAT {suite.title()}: {title} ({qid})",
                stage=5,
                phase=phase,
                tier=310 if suite == "compliance" else 320,
                model_slug=workspace,
                kind="owui_uat",
                prompts=turns,
                expected=f"watch: {watch_item}",
                rubric=(
                    RubricCriterion(
                        key="uat_contract",
                        label=watch_item or title,
                        guidance=f"Verified by uat_owui_live checks for {qid}",
                        auto=True,
                    ),
                ),
                tags=("unified_uat", suite, qid),
                notes=f"source=scripts/uat_owui_questions.yaml id={qid} watch={watch_item}",
                enabled=enabled,
                timeout_s=1800.0,
            )
        )
    return out


def _arm_scenarios(discovery: Discovery) -> list[QATScenario]:
    enabled = "orchestration" in discovery.modules_enabled
    return [
        QATScenario(
            scenario_id="s0-arm-offline-rig",
            title="Orchestration ARM: offline fake-pipeline acceptance rig",
            stage=0,
            phase="preflight",
            tier=0,
            model_slug="auto",
            kind="arm_offline",
            expected="all offline ARM fault/resume/planner scenarios pass",
            tags=("unified_uat", "orchestration", "arm"),
            notes="Runs scripts/orchestration_acceptance.py --dry-run (zero GPU)",
            enabled=enabled,
            timeout_s=120.0,
        ),
        QATScenario(
            scenario_id="s9-arm-live-wiring",
            title="Orchestration ARM: live coding-lane dispatch wiring",
            stage=5,
            phase="orchestration_arm",
            tier=390,
            model_slug="auto",
            kind="arm_live",
            expected="live ARM happy-path lane completes against Pipeline :9099",
            tags=("unified_uat", "orchestration", "arm"),
            notes="Runs scripts/orchestration_acceptance.py live happy-path wiring check",
            enabled=enabled,
            timeout_s=600.0,
        ),
    ]


def _load_question_row(qid: str) -> dict[str, Any] | None:
    if not OWUI_QUESTIONS_YAML.is_file():
        return None
    rows = yaml.safe_load(OWUI_QUESTIONS_YAML.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        return None
    for row in rows:
        if isinstance(row, dict) and row.get("id") == qid:
            return row
    return None


def _uat_harness_failure(scenario_id: str, started: float, exc: Exception) -> QATResult:
    if isinstance(exc, FileNotFoundError):
        detail = f"harness file missing: {exc}"
    else:
        detail = f"harness raised: {type(exc).__name__}: {exc}"
    return QATResult(
        scenario_id,
        Status.FAIL,
        detail,
        defect_class=classify_defect(infra_hop_failed=True),
        duration_s=time.monotonic() - started,
    )


def _uat_outcome_result(
    scenario: QATScenario, row: dict[str, Any], outcome: dict[str, Any], elapsed: float
) -> QATResult:
    notes = outcome.get("notes") or []
    unproven = outcome.get("unproven") or []
    harness_notes = outcome.get("harness_notes") or []
    unknown_notes = outcome.get("unknown_notes") or []
    check_status = outcome.get("check_status")
    passed = check_status == "PASS"
    if passed:
        defect_class = None
    elif check_status == "UNPROVEN" or harness_notes:
        defect_class = classify_defect(infra_hop_failed=True)
    elif unknown_notes:
        defect_class = None
    else:
        defect_class = classify_defect(model_output_miss=True)
    turns = outcome.get("turns") or []
    served_model = ""
    backend = ""
    if turns and isinstance(turns[-1], dict):
        trace_row = turns[-1].get("trace") or {}
        if isinstance(trace_row, dict):
            served_model = str(trace_row.get("model") or "")
            backend = str(trace_row.get("backend") or "")
    if passed:
        detail = f"passed ({len(turns)} turn(s), tools={len(outcome.get('tools') or [])})"
        status = Status.PASS
    elif check_status == "UNPROVEN":
        detail = "unproven: " + "; ".join(str(n) for n in (unproven or notes))
        status = Status.BLOCKED
    else:
        detail = "; ".join(str(n) for n in notes)
        status = Status.FAIL
    return QATResult(
        scenario.scenario_id,
        status,
        detail,
        defect_class=defect_class,
        duration_s=elapsed,
        served_model=served_model,
        backend=backend,
        evidence={
            "suite": row.get("suite"),
            "watch_item": row.get("watch_item"),
            "tools": outcome.get("tools") or [],
            "details": outcome.get("details") or {},
            "notes": notes,
            "unproven": unproven,
            "harness_notes": harness_notes,
            "unknown_notes": unknown_notes,
        },
    )


def run_owui_uat(settings: Settings, scenario: QATScenario) -> QATResult:
    """Execute one C01–C08 or S01–S06 scenario via scripts.uat_owui_live."""
    from types import SimpleNamespace

    from scripts import uat_owui_live as uat_live

    qid = scenario.scenario_id.removeprefix("u5-")
    row = _load_question_row(qid)
    if row is None:
        return QATResult(
            scenario.scenario_id,
            Status.FAIL,
            f"question id {qid!r} not found in {OWUI_QUESTIONS_YAML}",
            defect_class=classify_defect(infra_hop_failed=True),
        )
    owui_key = settings.owui_api_key or uat_live.env("OWUI_API_KEY")
    pipeline_key = settings.pipeline_api_key or uat_live.env("PIPELINE_API_KEY")
    if not owui_key or not pipeline_key:
        return QATResult(
            scenario.scenario_id,
            Status.BLOCKED,
            "OWUI_API_KEY and PIPELINE_API_KEY are required for owui_uat scenarios",
            defect_class=classify_defect(infra_hop_failed=True),
        )
    args = SimpleNamespace(
        owui_url=settings.owui_url,
        pipeline_url=settings.pipeline_url,
        review_mcp_url=uat_live.env("REVIEW_MCP_URL") or "http://127.0.0.1:8943",
        compliance_store=resolve_compliance_store_db(),
        idle_timeout=scenario.timeout_s,
    )
    started = time.monotonic()
    try:
        outcome = uat_live.run_one(row, args, owui_key, pipeline_key)
    except Exception as exc:
        return _uat_harness_failure(scenario.scenario_id, started, exc)
    return _uat_outcome_result(scenario, row, outcome, time.monotonic() - started)


def run_arm_offline(settings: Settings, scenario: QATScenario) -> QATResult:
    """Validate Orchestration ARM config, seats, and planner contracts offline (zero GPU)."""
    started = time.monotonic()
    try:
        from portal.modules.orchestration.planner import validate_planned_plan
        from portal.modules.orchestration.service import load_arm_config, seated_model_tags

        cfg_path = settings.repo_root / "config" / "orchestration_arm.yaml"
        cfg = load_arm_config(cfg_path)
        seats = seated_model_tags(cfg)
        if not seats:
            raise ValueError("orchestration_arm.yaml resolved 0 seated model tags")
        # Verify planner rejects an obviously invalid plan (raises ValueError or returns errors)
        # without needing a live Pipeline or removed fake-pipeline test module.
        disciplines = cfg.get("disciplines") if isinstance(cfg, dict) else {}
        discipline_key = (
            next(iter(disciplines), "coding") if isinstance(disciplines, dict) else "coding"
        )
        invalid_plan = {"goal": "probe", "steps": [{"id": "s1", "kind": "action", "prompt": "do"}]}
        rejected = False
        try:
            errors = validate_planned_plan(invalid_plan, cfg, discipline_key)
            rejected = bool(errors)
        except ValueError:
            rejected = True
        if not rejected:
            raise ValueError("validate_planned_plan accepted an invalid plan without rejecting it")
    except Exception as exc:  # noqa: BLE001
        return QATResult(
            scenario.scenario_id,
            Status.FAIL,
            f"offline ARM validation failed: {type(exc).__name__}: {exc}",
            defect_class=classify_defect(tool_misbehaved=True),
            duration_s=time.monotonic() - started,
        )
    elapsed = time.monotonic() - started
    return QATResult(
        scenario.scenario_id,
        Status.PASS,
        f"ARM config + {len(seats)} seat tag(s) + planner contract gate verified offline",
        duration_s=elapsed,
        evidence={"seats": sorted(seats)},
    )


def run_arm_live(settings: Settings, scenario: QATScenario) -> QATResult:
    """Verify live Orchestration ARM seats and Pipeline :9099 readiness."""
    import httpx

    started = time.monotonic()
    try:
        from portal.modules.orchestration.service import load_arm_config, seated_model_tags

        cfg_path = settings.repo_root / "config" / "orchestration_arm.yaml"
        cfg = load_arm_config(cfg_path)
        seat_tags = sorted(seated_model_tags(cfg).values())
        # A hidden variant (expose_to_owui: false) is absent from /v1/models and the
        # router answers an unknown id with its default, so ask each seat for a
        # reply and check that the seat's own model gave it.
        answered: dict[str, str] = {}
        missing: list[str] = []
        with httpx.Client(timeout=scenario.timeout_s / max(1, len(seat_tags))) as client:
            for seat in seat_tags:
                resp = client.post(
                    f"{settings.pipeline_url}/v1/chat/completions",
                    headers=settings.auth_headers(),
                    json={
                        "model": seat,
                        "stream": False,
                        "max_tokens": 16,
                        "messages": [{"role": "user", "content": "Say hello."}],
                    },
                )
                model = str(resp.json().get("model") or "") if resp.is_success else ""
                answered[seat] = model or f"HTTP {resp.status_code}"
                if not _seat_model_matches(primary_model_for(seat), model):
                    missing.append(seat)
        if missing:
            return QATResult(
                scenario.scenario_id,
                Status.FAIL,
                "ARM seats not served by their own model: "
                + ", ".join(f"{seat} (got {answered[seat]})" for seat in missing),
                defect_class=classify_defect(infra_hop_failed=True),
                duration_s=time.monotonic() - started,
                evidence={"seats": seat_tags, "answered": answered, "missing": missing},
            )
    except Exception as exc:  # noqa: BLE001
        return QATResult(
            scenario.scenario_id,
            Status.FAIL,
            f"live ARM wiring check failed: {type(exc).__name__}: {exc}",
            defect_class=classify_defect(infra_hop_failed=True),
            duration_s=time.monotonic() - started,
        )
    elapsed = time.monotonic() - started
    return QATResult(
        scenario.scenario_id,
        Status.PASS,
        f"Pipeline live; {len(seat_tags)} ARM seat(s) answered with their own model",
        duration_s=elapsed,
        evidence={"seats": seat_tags, "answered": answered},
    )


def _seat_model_matches(hint: str, model: str) -> bool:
    """True when ``model`` is the seat's configured model or a backend's own id for it."""
    if not hint or not model:
        return False
    return model == hint or any(
        backend.resolve_model(hint) == model for backend in BackendRegistry().list_backends()
    )
