from __future__ import annotations

from live.qat import model_sections
from live.qat.config import Settings
from live.qat.runner import build_plan
from portal.modules.compliance.core.reading_assembly import parse_ref


def test_unified_plan_groups_models_without_mid_section_thrashing() -> None:
    settings = Settings.load()
    _discovery, plan = build_plan(settings, order="model")
    assert plan, "expected non-empty unified UAT plan"

    # Sections must appear in non-decreasing rank order (S0 -> S9).
    ranks = [model_sections.SECTION_BY_ID[s.section].rank for s in plan]
    assert ranks == sorted(ranks)

    # S0 must never require an LLM model.
    s0_models = [s.resolved_model for s in plan if s.section == "S0" and s.resolved_model]
    assert s0_models == []

    # Within each section, identical resolved models must be contiguous (no bouncing back and forth).
    for sec in model_sections.SECTIONS:
        seen: set[str] = set()
        prev = ""
        for s in plan:
            if s.section != sec.id or not s.resolved_model:
                continue
            if s.resolved_model != prev:
                assert s.resolved_model not in seen, (
                    f"model {s.resolved_model!r} reloaded twice inside section {sec.id}"
                )
                seen.add(s.resolved_model)
                prev = s.resolved_model


def test_unified_plan_includes_compliance_security_and_arm() -> None:
    settings = Settings.load()
    _discovery, plan = build_plan(settings, order="model")
    by_id = {s.scenario_id: s for s in plan}

    # Orchestration ARM offline (S0) and live (S9)
    assert "s0-arm-offline-rig" in by_id
    assert by_id["s0-arm-offline-rig"].section == "S0"
    assert "s9-arm-live-wiring" in by_id
    assert by_id["s9-arm-live-wiring"].section == "S9"

    # Compliance UAT (C01..C08) in S2/S3 and Security Analyst UAT (S01..S06) in S1
    assert by_id["u5-C01_cip004_access_revocation"].section == "S2"
    assert by_id["u5-C04_cip010_change_baseline_reading"].section == "S3"
    assert by_id["u5-C07_cip006_visitor_control_reading"].section == "S3"
    assert by_id["u5-S01_benign_control_estate"].section == "S1"
    assert by_id["u5-S05_cloud_identity_o365_bec"].section == "S1"
    assert by_id["u5-S06_ot_ics_fail_closed"].section == "S1"


def test_parse_ref_handles_multipart_ranges_and_lists() -> None:
    assert str(parse_ref("CIP-006-6 R2 Parts 2.1–2.3")) == "CIP-006-6 R2"
    assert str(parse_ref("CIP-006-6 R2 Parts 2.1-2.3")) == "CIP-006-6 R2"
    assert str(parse_ref("CIP-004-7 R5 Parts 5.1 and 5.2")) == "CIP-004-7 R5"
    assert str(parse_ref("CIP-010-4 R1 Parts 1.1, 1.2")) == "CIP-010-4 R1"
    assert str(parse_ref("CIP-007-6 R2 Part 2.2")) == "CIP-007-6 R2 Part 2.2"
    assert parse_ref("not a regulatory ref") is None


def test_carry_forward_unselected_preserves_prior_section_rows() -> None:
    from pathlib import Path

    from live.qat.models import QATResult, QATScenario, Status
    from live.qat.runner import RunState, _carry_forward_unselected

    settings = Settings.load()
    discovery, _ = build_plan(settings, order="model")
    s4_scenario = QATScenario(
        scenario_id="s2-p1-auto-documents",
        title="S4 doc",
        stage=2,
        phase="smoke_routing",
        tier=10,
        model_slug="auto-documents",
        section="S4",
    )
    previous = {
        "gate-1-section_S1": QATResult("gate-1-section_S1", Status.PASS, "gate ok"),
        "u5-S01_benign_control_estate": QATResult(
            "u5-S01_benign_control_estate", Status.PASS, "ok"
        ),
        "s2-p1-auto-documents": QATResult("s2-p1-auto-documents", Status.PASS, "old"),
    }
    state = RunState(
        settings=settings,
        run_dir=Path("/tmp/test-qat-carry"),
        discovery=discovery,
        scenarios=[s4_scenario],
    )
    _carry_forward_unselected([s4_scenario], state, previous)
    kept_ids = [r.scenario_id for r in state.results]
    assert kept_ids == ["gate-1-section_S1", "u5-S01_benign_control_estate"]
