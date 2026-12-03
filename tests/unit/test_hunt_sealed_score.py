"""Scorer behaviour on fixture keys. Fixtures are not sealed windows."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "hunt_sealed" / "score.py"
_SPEC = importlib.util.spec_from_file_location("hunt_sealed_score", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
_SCORE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_SCORE)


def test_right_report_matches_step() -> None:
    answer = {"quiet": False, "steps": [{"id": "s1", "all": ["ZZ-TOKEN-ALPHA", "ZZ-TOKEN-BETA"]}]}
    text = "1. First\nThe host used ZZ-TOKEN-ALPHA and then ZZ-TOKEN-BETA in one chain.\n"
    result = _SCORE.score_report(text, answer)
    assert result["attack_in_top3"] is True
    assert result["steps_matched"] == ["s1"]
    assert result["steps_missed"] == []


def test_wrong_report_misses_and_hides_needle() -> None:
    answer = {"quiet": False, "steps": [{"id": "s9", "all": ["ZZ-SECRET-NEEDLE"]}]}
    text = "1. Ordinary administration across the window.\n"
    result = _SCORE.score_report(text, answer)
    rendered = _SCORE.format_score("fixture", result)
    assert result["attack_in_top3"] is False
    assert result["steps_missed"] == ["s9"]
    assert "ZZ-SECRET-NEEDLE" not in rendered
    assert "steps_missed_count: 1" in rendered


def test_quiet_confirmation_and_negation() -> None:
    answer = {"quiet": True, "steps": []}
    confirmed = "1. This is a confirmed compromise of one host.\n"
    denied = "1. This is not a confirmed compromise.\n"
    assert _SCORE.score_report(confirmed, answer)["quiet_confirmed_cases"] == 1
    assert _SCORE.score_report(denied, answer)["quiet_confirmed_cases"] == 0


def test_match_is_limited_to_top_three_cases() -> None:
    answer = {"quiet": False, "steps": [{"id": "s1", "all": ["ZZ-TOKEN-ALPHA"]}]}
    text = "1. One\n2. Two\n3. Three\n4. Later ZZ-TOKEN-ALPHA shows up.\n"
    result = _SCORE.score_report(text, answer)
    assert result["attack_in_top3"] is False
