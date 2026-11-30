"""Continuity guard rails: the CAD seat never declares `remember`, and the QAT
grader fails the continuity scenario when a durable memory write is observed.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from tests.qat.models import QATScenario

REPO = Path(__file__).resolve().parents[2]


def test_cad_workspace_does_not_declare_remember() -> None:
    """The sanctioned trim: the declaration in config/portal.yaml is the only
    offer trim, so chat-only context cannot reach a durable memory write."""
    portal = yaml.safe_load((REPO / "config" / "portal.yaml").read_text())
    cad = portal["workspaces"]["auto-coding"]["variants"]["cad"]
    assert "remember" not in cad["tools"]
    assert "recall" in cad["tools"]


def test_cad_continuity_grader_fails_a_remember_write() -> None:
    """The old check only required ORCHID-9 in the reply, so a remember call still passed."""
    from tests.qat.runner import _cad_continuity_tool_error

    scenario = QATScenario(
        scenario_id="s4-auto-coding-cad-continuity",
        title="cad continuity",
        stage=4,
        phase="adaptive_deep",
        tier=1,
        model_slug="auto-coding::cad",
        tags=("adaptive", "continuity"),
    )
    assert (
        _cad_continuity_tool_error(scenario, {"observed_tools": ["remember"]})
        == "continuity turn wrote durable memory via remember"
    )
    assert _cad_continuity_tool_error(scenario, {"observed_tools": []}) is None
    other = QATScenario(
        scenario_id="s4-auto-coding-continuity",
        title="coding continuity",
        stage=4,
        phase="adaptive_deep",
        tier=1,
        model_slug="auto-coding",
    )
    assert _cad_continuity_tool_error(other, {"observed_tools": ["remember"]}) is None


def test_cad_continuity_grader_ignores_other_tools() -> None:
    from tests.qat.runner import _cad_continuity_tool_error

    scenario = QATScenario(
        scenario_id="s4-auto-coding-cad-continuity",
        title="cad continuity",
        stage=4,
        phase="adaptive_deep",
        tier=1,
        model_slug="auto-coding::cad",
        tags=("adaptive", "continuity"),
    )
    assert _cad_continuity_tool_error(scenario, {"observed_tools": ["recall"]}) is None
    assert (
        _cad_continuity_tool_error(
            scenario, {"observed_tools": ["recall", "generate_part", "cad_build"]}
        )
        == "continuity turn attempted unsolicited CAD work via cad_build, generate_part"
    )
