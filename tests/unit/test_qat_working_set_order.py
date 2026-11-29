"""Regression: QAT working-set ordering inside gated phases, residency evidence, and rerun-failed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from tests.qat import gate, runner
from tests.qat.config import Discovery, Settings
from tests.qat.models import GateReport, QATResult, QATScenario, Status


def test_working_set_order_residency_and_rerun_failed(tmp_path: Path, monkeypatch: Any) -> None:
    # Preflight + hardening must lead; inside Stage 5 (tiers 301..305), working sets stay contiguous.
    scenarios = [
        QATScenario(
            "s5-c1",
            "c1",
            stage=5,
            phase="human_grade",
            tier=301,
            model_slug="auto-coding",
            kind="chat",
        ),
        QATScenario(
            "s5-r1",
            "r1",
            stage=5,
            phase="human_grade",
            tier=302,
            model_slug="auto-research",
            kind="chat",
        ),
        QATScenario(
            "s5-c2",
            "c2",
            stage=5,
            phase="human_grade",
            tier=303,
            model_slug="auto-compliance",
            kind="chat",
        ),
        QATScenario(
            "s5-r2",
            "r2",
            stage=5,
            phase="human_grade",
            tier=304,
            model_slug="auto-research",
            kind="chat",
        ),
        QATScenario(
            "p0-chk", "p0", stage=0, phase="preflight", tier=0, model_slug="auto", kind="preflight"
        ),
        QATScenario(
            "s1-hrd", "s1", stage=1, phase="hardening", tier=1, model_slug="auto", kind="hardening"
        ),
    ]
    # Simulate shared resolved model across auto-coding and auto-compliance (compliance-interactive).
    scenarios[0].working_set = "compliance-interactive"
    scenarios[0].resolved_model = "m-a"
    scenarios[1].working_set = "research"
    scenarios[1].resolved_model = "m-b"
    scenarios[2].working_set = "compliance-interactive"
    scenarios[2].resolved_model = "m-a"
    scenarios[3].working_set = "research"
    scenarios[3].resolved_model = "m-b"

    ordered = sorted(scenarios, key=lambda s: s.cascade_key())
    assert [s.scenario_id for s in ordered[:2]] == ["p0-chk", "s1-hrd"]

    stage5 = [s for s in ordered if s.stage == 5]
    # Working sets inside Stage 5 must be contiguous (no interleaved A -> B -> A).
    ws_runs: list[str] = []
    for s in stage5:
        if not ws_runs or ws_runs[-1] != s.working_set:
            ws_runs.append(s.working_set)
    assert len(ws_runs) == len(set(ws_runs)) == 2
    assert [s.scenario_id for s in stage5] == ["s5-c1", "s5-c2", "s5-r1", "s5-r2"]

    # Execute with mocked engine/gate: verify residency evidence + rerun-failed skips passed phases.
    gated_phases: list[str] = []
    executed_ids: list[str] = []
    monkeypatch.setattr(
        gate,
        "run_gate",
        lambda _settings, phase: gated_phases.append(phase) or GateReport(phase=phase, ok=True),
    )
    monkeypatch.setattr(runner, "_evict_resident_engines", lambda _settings, _primary: [])
    monkeypatch.setattr(
        runner,
        "_execute_one",
        lambda _settings, sc, _state, _opts: (
            executed_ids.append(sc.scenario_id)
            or QATResult(sc.scenario_id, Status.PASS, "ok", served_model=sc.resolved_model)
        ),
    )

    settings = Settings.load(env_file=tmp_path / ".env")
    discovery = Discovery(frozenset(), {}, {}, (), {}, ())
    opts = runner.RunnerOptions(stages={0, 1, 5}, phases=set(), only_scenarios=set())
    # Pretend p0, s1, and s5-r1 already passed; only s5-c1, s5-c2, s5-r2 should run.
    previous = {
        "p0-chk": QATResult("p0-chk", Status.PASS, "kept"),
        "s1-hrd": QATResult("s1-hrd", Status.PASS, "kept"),
        "s5-r1": QATResult("s5-r1", Status.PASS, "kept"),
    }
    state = runner.RunState(
        settings=settings, run_dir=tmp_path, discovery=discovery, scenarios=ordered
    )
    runner._execute(settings, ordered, state, opts, previous)

    assert gated_phases == ["human_grade"]
    assert executed_ids == ["s5-c1", "s5-c2", "s5-r2"]
    by_id = state.result_map()
    assert by_id["s5-c1"].evidence["model_residency"] == "swapped"
    assert by_id["s5-c2"].evidence["model_residency"] == "resident"
    assert by_id["s5-r2"].evidence["model_residency"] == "swapped"


def test_ollama_handoff_waits_for_headroom_after_residency_release(
    tmp_path: Path, monkeypatch: Any
) -> None:
    gib = 1024**3
    snapshots = iter([14 * gib, 42 * gib])
    reads: list[int] = []

    def engine(request: httpx.Request) -> httpx.Response:
        match request.url.path:
            case "/api/tags":
                return httpx.Response(
                    200, json={"models": [{"name": "research", "size": 20 * gib}]}
                )
            case "/api/show":
                return httpx.Response(200, json={})
            case "/v1/models/status":
                available = next(snapshots)
                reads.append(available)
                return httpx.Response(
                    200, json={"final_ceiling": available, "current_model_memory": 0}
                )
            case _:
                raise AssertionError(request.url.path)

    settings = Settings.load(env_file=tmp_path / ".env")
    monkeypatch.setattr(gate, "_poll_pause", lambda _seconds: None)
    with httpx.Client(transport=httpx.MockTransport(engine)) as client:
        result = gate.wait_for_ollama_headroom(client, settings, "research")

    assert result is not None and result.status is Status.PASS
    assert reads == [14 * gib, 42 * gib]
    assert result.evidence["initial_headroom_gib"] == 14
    assert result.evidence["final_headroom_gib"] == 42
