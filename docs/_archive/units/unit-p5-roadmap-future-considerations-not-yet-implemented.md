---
id: unit-p5-roadmap-future-considerations-not-yet-implemented
kind: what
title: "P5_ROADMAP \u2014 Future Considerations (Not Yet Implemented)"
sources:
- type: code
  path: portal/platform/inference/config.py
- type: code
  path: scripts/persona_intent_audit.py
- type: code
  path: portal/modules/security/core/llm_redteam.py
- type: code
  path: config/challenge_classes.yaml
- type: code
  path: portal/modules/security/core/corpus_replay_bench.py
claims:
- probe: repo.path.exists
  path: portal/platform/inference/config.py
  equals: true
confidence: high
tags:
- docs
- verified-v1
---


Open roadmap, ranked. Shipped, canceled, and retired items are not in this queue. An input-side refusal already runs before routing, so `P5-FUT-PROMPT-GUARD-INLINE` is PARKED (2026-12-06): `portal/platform/inference/router/handlers.py` calls `safety_guard.check_body`, and unit `unit-p5-roadmap-p5-fut-prompt-guard-inline` carries its decision, evidence and reopen triggers.

1. `P5-FUT-RBP-MCP-SECURITY` — `config/challenge_classes.yaml` still marks classes `status: aspirational`.
2. `P5-FUT-RBP-LLM-SECURITY-EXPAND` — extend the OWASP probe set in `portal/modules/security/core/llm_redteam.py`.
3. `P5-FUT-ABLATION-CAPTURE-PERSIST` — `portal/modules/security/core/corpus_replay_bench.py` records verdicts and does not record Expert/Hunter handoffs.
4. `P5-FUT-MODEL-CHAINWALK` — `preferred_models` is dead metadata (`scripts/persona_intent_audit.py`). No chain-walk consumes it. `workspace_model` is what `portal/platform/inference/config.py` reads.
5. `P5-FUT-WS-FROM-MODULE` — a workspace is not derived from a module. The served selector remains `workspace_model`.
6. `P5-FUT-SPEECH-002` — see the speech shootout unit. The candidates are not in `config/portal.yaml`.
7. Now doable: move the security MCP HuggingFace cache off the Docker named volume (`P5-DISK-001`, `deploy/portal-5/docker-compose.yml`).
8. Now doable: choose a per-workspace `auto_rag_kb_id` and set `AUTO_RAG_ENABLED`. The call shape in `portal/platform/inference/router/context_inject.py` is already corrected (`SEAM-V1-AUTORAG-001`).
9. Now doable: bind the compliance cancel token on the MCP-protocol path the way `invoke_tool` already does (`HOST-MEMORY-SAFETY-W3-MCP`, `portal/modules/compliance/tools/compliance_mcp.py`).

## Why

A roadmap entry stays only when the code it names is still missing. Items whose implementation is already in tree were steering briefs at finished work, including the inline refusal that now runs before a model sees the turn. The now-doable rows are limitations whose pieces exist, so supply can turn them into a brief without inventing a design.
