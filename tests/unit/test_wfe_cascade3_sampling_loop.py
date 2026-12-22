"""Operator-authorized proofs: per-arm card sampling + the execute_bash repeat-loop fix."""

from __future__ import annotations

import unittest.mock as mock

import yaml

import live.wfe.campaign as camp
import live.wfe.runner as runner
from live.wfe.schema import Economics
from portal.platform.inference import model_cards

CASCADE = "Nemotron-Labs-Cascade-3-30B-A3B-oQ4e"
LAGUNA = "Laguna-XS-2.1-4bit"
SEAT = "auto-coding::laguna"
ONE_SHOT = "HARD CONSTRAINT — YOUR RESPONSE IS INCOMPLETE"


def test_laguna_prompt_is_agentic_not_one_shot() -> None:
    from portal.platform.inference.config import effective_workspace

    spaces = yaml.safe_load((runner.REPO / "config/portal.yaml").read_text())["workspaces"]
    laguna = effective_workspace(spaces, SEAT)
    base = effective_workspace(spaces, "auto-coding")
    assert ONE_SHOT in base["owui_system_prompt"]
    assert ONE_SHOT not in laguna["owui_system_prompt"]
    assert "STOP" in laguna["owui_system_prompt"]
    assert "STOP CONDITION" in laguna["system_prompt_append"]
    northmini = effective_workspace(spaces, "auto-coding::northmini")
    assert northmini["owui_system_prompt"] == base["owui_system_prompt"]
    assert laguna["model_hint"] == "portal5/laguna-xs21:q4_K_M-ctx128k"
    assert laguna["client_tools_only"] is True
    assert {"explore_repository", "read_text_file", "write_file", "execute_bash"} <= set(
        laguna["tools"]
    )


def test_laguna_workspace_context_serves_agentic_prompt() -> None:
    wsc = runner.workspace_context(SEAT)
    assert ONE_SHOT not in wsc["system_prompt_base"]
    assert ONE_SHOT not in wsc["system_prompt_pipeline"]
    assert "STOP CONDITION" in wsc["system_prompt_append"]
    assert ONE_SHOT in runner.workspace_context("auto-coding")["system_prompt_base"]


def test_cascade_card_sampling_and_incumbent_untouched() -> None:
    assert model_cards.card_entry(CASCADE)[0] == "nemotron-labs-cascade-3"
    card = model_cards.card_sampling(CASCADE, None)
    assert (card["temperature"], card["top_p"]) == (1.0, 0.95)
    # Seat-only keys are neutralized, not inherited (top_k 20 / min_p .05 / repeat 1.05).
    assert (card["top_k"], card["min_p"], card["repeat_penalty"]) == (0, 0.0, 1.0)
    assert model_cards.card_entry(LAGUNA)[0] == "laguna"
    assert model_cards.card_sampling(LAGUNA, None)["top_p"] == 1.0


def test_challenger_card_sampling_replaces_seat_block() -> None:
    spec = camp._with_card_sampling(CASCADE, "challenger", SEAT)
    arm_id, _model, overrides = camp.arm_spec(spec)
    assert arm_id.startswith(CASCADE + "@card-")
    wsc = camp.workspace_context(SEAT)
    with mock.patch.object(camp, "ENGINE", "omlx"):
        served = camp._sampling_for(wsc, 0, overrides)
    assert (served["temperature"], served["top_p"]) == (1.0, 0.95)
    assert (served["top_k"], served["min_p"], served["repeat_penalty"]) == (0, 0.0, 1.0)
    assert served["max_tokens"] == wsc["sampling"]["max_tokens"]
    # Incumbent keeps the seat's own sampling (no override).
    inc = camp._with_card_sampling(LAGUNA, "incumbent", SEAT)
    assert camp.arm_spec(inc)[2] == {}


def _reply(name: str, args: str, content: str = "") -> dict:
    return {
        "message": {
            "role": "assistant",
            "content": content,
            "tool_calls": [
                {"id": "c", "type": "function", "function": {"name": name, "arguments": args}}
            ],
        },
        "finish_reason": "tool_calls",
        "economics": Economics(),
        "served": {},
    }


def _task() -> dict:
    return {
        "id": "code-fix-fizz",
        "instruction": "fix fizz",
        "seed": {"fizz.py": "def fizz(n):\n    return str(n)\n"},
        "checkers": [],
    }


def test_unknown_tool_error_names_offered_surface(tmp_path) -> None:
    out = runner.Sandbox(tmp_path).dispatch("execute_bash", {"command": "pytest", "path": "."})
    assert out.startswith("ERROR: unknown tool execute_bash")
    assert "pytest_run" in out


def test_identical_failing_tool_loop_is_cut(tmp_path) -> None:
    call = _reply("execute_bash", '{"command": "pytest", "path": "."}')
    with mock.patch.object(runner, "chat", return_value=call):
        out = runner.run_task(
            CASCADE, "sys", _task(), runner.Sandbox(tmp_path), 16, 600, use_tools=True
        )
    assert out["outcome"] == "BUDGET_EXHAUSTED"
    assert out["turns"] < 16
    assert any("degenerate_tool_loop" in t for t in out["transcript"])


def test_tool_recovery_after_unknown_tool_completes(tmp_path) -> None:
    seq = [
        _reply("execute_bash", '{"command": "pytest"}'),
        _reply("file_write", '{"path": "fizz.py", "content": "def fizz(n):\n    return str(n)\n"}'),
        {
            "message": {"role": "assistant", "content": "Done.", "tool_calls": []},
            "finish_reason": "stop",
            "economics": Economics(),
            "served": {},
        },
    ]
    with mock.patch.object(runner, "chat", side_effect=seq):
        out = runner.run_task(
            CASCADE, "sys", _task(), runner.Sandbox(tmp_path), 16, 600, use_tools=True
        )
    assert out["outcome"] == "PASS"
    assert not any("degenerate_tool_loop" in t for t in out["transcript"])
