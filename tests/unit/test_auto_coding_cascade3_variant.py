"""Operator-authorized proofs: cascade3 wiring, omlx-coding routing, byte-parity vs main."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

import live.wfe.runner as runner
from portal.platform.inference.cluster_backends import BackendRegistry
from portal.platform.inference.config import effective_workspace

REPO = Path(__file__).resolve().parents[2]
PORTAL_YAML = REPO / "config" / "portal.yaml"
# sha256 of main's auto-coding block bytes (git show main:config/portal.yaml @ the 2026-12-28 fleet cleanup).
MAIN_BLOCK_SHA256 = "0e17d9cfaec55a34adff5f5044619cd4f426f3735b8aa3fa4116f4835df858a8"
CASCADE = "Nemotron-Labs-Cascade-3-30B-A3B-oQ4e"
SEAT = "auto-coding::cascade3"
ONE_SHOT = "HARD CONSTRAINT — YOUR RESPONSE IS INCOMPLETE"


def _spaces() -> dict:
    return yaml.safe_load(PORTAL_YAML.read_text())["workspaces"]


def test_cascade3_resolves_in_effective_workspace() -> None:
    ws = effective_workspace(_spaces(), SEAT)
    assert ws["model_hint"] == CASCADE
    assert ws["context_limit"] == 262144
    assert ws["predict_limit"] == 16384
    assert ws["keep_alive"] == "15m"
    assert ws["client_tools_only"] is True
    assert ws["mode"] == "agentic" and ws["guardrail"] == "default"
    assert (ws["temperature"], ws["top_p"], ws["top_k"]) == (1.0, 0.95, 0)
    assert (ws["min_p"], ws["repeat_penalty"]) == (0.0, 1.0)
    assert ws["presence_penalty"] is None and ws["think"] is True
    assert ONE_SHOT not in ws["owui_system_prompt"]
    assert "STOP" in ws["owui_system_prompt"]
    assert "STOP CONDITION" in ws["system_prompt_append"]
    laguna = effective_workspace(_spaces(), "auto-coding::laguna")
    for key in ("owui_system_prompt", "system_prompt_append", "tools"):
        assert ws[key] == laguna[key]


def test_cascade3_workspace_context_serves_agentic_prompt() -> None:
    wsc = runner.workspace_context(SEAT)
    assert wsc["model"] == CASCADE
    assert ONE_SHOT not in wsc["system_prompt_base"]
    assert ONE_SHOT not in wsc["system_prompt_pipeline"]
    assert "STOP CONDITION" in wsc["system_prompt_append"]
    sampling = wsc["sampling"]
    assert (sampling["temperature"], sampling["top_p"], sampling["top_k"]) == (1.0, 0.95, 0)
    assert (sampling["min_p"], sampling["repeat_penalty"]) == (0.0, 1.0)
    assert sampling["max_tokens"] == 16384
    assert "presence_penalty" not in sampling


def test_cascade3_hint_resolves_on_omlx_coding() -> None:
    registry = BackendRegistry(str(REPO / "config" / "backends.yaml"))
    backends = {b.id: b for b in registry.list_backends()}
    assert backends["omlx-coding"].resolve_model(CASCADE) == CASCADE
    candidates = registry.get_backend_candidates(SEAT)
    assert candidates and candidates[0].id == "omlx-coding"


def _block(lines: list[str], indent: int, key: str) -> tuple[int, int]:
    start = lines.index(" " * indent + key + ":\n")
    peer = re.compile(rf"^ {{{indent}}}\S")
    end = next(i for i in range(start + 1, len(lines)) if peer.match(lines[i]))
    return start, end


def test_existing_auto_coding_seats_byte_equal_to_main() -> None:
    lines = PORTAL_YAML.read_text().splitlines(keepends=True)
    start, end = _block(lines, 2, "auto-coding")
    block = lines[start:end]
    vstart, vend = _block(block, 6, "cascade3")
    without_cascade3 = "".join(block[:vstart] + block[vend:])
    assert hashlib.sha256(without_cascade3.encode()).hexdigest() == MAIN_BLOCK_SHA256
