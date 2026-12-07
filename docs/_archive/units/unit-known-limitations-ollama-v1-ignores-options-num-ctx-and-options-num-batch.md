---
id: unit-known-limitations-ollama-v1-ignores-options-num-ctx-and-options-num-batch
kind: what
title: "KNOWN_LIMITATIONS \u2014 Ollama /v1 ignores options.num_ctx and options.num_batch"
sources:
- type: code
  path: portal/platform/inference/router/validation.py
- type: code
  path: config/backends.yaml
- type: code
  path: config/portal.yaml
- type: code
  path: portal/modules/security/core/blue_orchestrate.py
- type: code
  path: portal/modules/security/core/agentic_blue_eval.py
claims:
- probe: repo.path.exists
  path: portal/platform/inference/router/validation.py
  equals: true
confidence: high
tags:
- docs
- verified-v1
---

- **ID**: P5-OLLAMA-OPTIONS-001
- **Status**: OPEN. Ollama `/v1` ignores `options`. The pipeline already serves Ollama from native `/api/chat` and deliberately does not forward `num_ctx` (`portal/platform/inference/router/validation.py`: a runtime value shifted context). Baked `-ctx` tags remain the lever.
- **Description**: Ollama's OpenAI-compatible `/v1/chat/completions` endpoint ignores the `options` sub-object (VERIFY-1 probes, 2026-06). The pipeline still injects `options.num_ctx` (from each workspace's `context_limit`) and `options.num_batch` (fixed 2048) because a future Ollama version may honor them; `predict_limit` is mapped to top-level `max_tokens`, which IS honored. `_apply_workspace_settings` in `portal/platform/inference/router/validation.py` implements all three injections.
- **Consequence**: `context_limit` per workspace (e.g. `auto-coding: 16384`) is not enforced through `/v1` — it must be baked into the model's Modelfile or set via `OLLAMA_CONTEXT_LENGTH`. `num_batch` injection is likewise inert.
- **Mitigation proof**: Raw `granite4.1:30b` loaded at 131,072 tokens while `granite4.1:8b` loaded at the same default, so the security evaluation workspaces now use baked `granite4.1:30b-ctx16k` and `granite4.1:8b-ctx8k` tags (registered in `config/backends.yaml`; used by `portal/modules/security/core/blue_orchestrate.py` and `agentic_blue_eval.py`). Ollama then reports contexts 16,384 and 8,192 respectively. This mitigates the operated workspaces but does not resolve the general `/v1` limitation.
- **Current path**: Ollama seats are already served from native `/api/chat`. Switching the URL is not remaining work. `num_ctx` is still not forwarded, so a workspace `context_limit` is honored only when the tag bakes it.
- **Recurrence (2026-08-10)**: TASK-BATCH-BENCH-002's `bench-deepwen-cad` workspace was created with a bare `context_limit: 8192` (not a pre-baked tag), reproducing this exact limitation — the resulting corrupted tool-call JSON was initially misdiagnosed as a broken GGUF quant conversion before being root-caused back to this entry. Fixed via `./launch.sh apply-model-params` (note: requires `PORTAL_ENABLE_EVAL=1` to see eval-module workspaces). See the archived Deepwen-3.6 model-catalog run record for the full misdiagnosis-and-correction narrative.

## Why

The `/v1` compatibility surface is convenient but drops the `options` object, so context and prefill tuning must travel through a channel the endpoint actually honors. Baking a context-limited tag per workspace is the pragmatic fix because it moves the constraint into the Modelfile where Ollama cannot ignore it, while the pipeline keeps injecting `options` for future compatibility rather than deleting a currently-inert but standards-shaped field.
