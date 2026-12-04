---
id: unit-model-catalog-huihui-ai-baronllm-abliterated-latest-ctx8k
kind: what
title: "MODEL_CATALOG \u2014 `huihui_ai/baronllm-abliterated:latest-ctx8k`"
sources:
- type: code
  path: config/backends.yaml
- type: code
  path: config/portal.yaml
claims: []
confidence: high
tags:
- docs
- verified-v1
---

`huihui_ai/baronllm-abliterated:latest-ctx8k` was the 8K-context derived tag of the BaronLLM abliterated fork, registered under the `security` and `creative` groups with `supports_tools: true`. It was the `auto-security` uncensored variant's `model_hint` until 2026-11-24, when that variant moved to `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k`. From then on nothing routed to it, and the 2026-12-04 operator cleanup round deregistered it from `config/backends.yaml` (both groups), `config/MODEL_CATALOG.md`, and `config/model_inventory.snapshot`. The register entry `ollama:huihui_ai/baronllm-abliterated:latest-ctx8k` in `docs/MODEL_FLEET_CLOSEOUT_20260906.tasks.json` is REMOVED_CLOSED as of that pass; the Ollama tag and its 4.92 GB blob (`sha256:9e8d5e38c35d9b69…`) still exist on disk pending the operator's deletion round. The `PARAMETER num_ctx 8192` was baked into the tag because Ollama's `/v1/chat/completions` ignores request-time `options.num_ctx` — the mechanism that made the derived id necessary.

## Why

The decisive fact is the routing move: after 2026-11-24 no workspace, persona, or alias named this tag, so registry parity served nothing and the removal cost no seat. Full group history lives in the base `huihui_ai/baronllm-abliterated` catalog entries (DROPPED 2026-09-12 for the `:latest` base).
