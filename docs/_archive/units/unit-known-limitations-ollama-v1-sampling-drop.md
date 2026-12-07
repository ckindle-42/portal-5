---
id: unit-known-limitations-ollama-v1-sampling-drop
kind: what
title: Ollama /v1 Silently Dropped Workspace Sampling (Resolved; residual limits)
sources:
- type: code
  path: portal/platform/inference/ollama_native.py
- type: code
  path: portal/platform/inference/router/lifespan.py
- type: code
  path: portal/platform/inference/router/validation.py
- type: code
  path: scripts/engine_contract_check.py
claims:
- probe: repo.symbol.exists
  path: portal/platform/inference/ollama_native.py
  symbol: OllamaNativeTransport
  equals: true
confidence: high
tags:
- known-limitations
- ollama
- resolved
- sampling
---

- **ID**: P5-OLLAMA-V1-SAMPLING-001
- **Status**: OPEN residuals. The /v1 sampling drop is closed: `OllamaNativeTransport` in `portal/platform/inference/ollama_native.py` serves Ollama from native `/api/chat`. Still open, in `portal/platform/inference/router/validation.py`: `tool_choice=required` does not force a call on Ollama, `keep_alive` is not forwarded, and production seats that ask for presence 1.5 still carry the `repeat_penalty: 1.05` substitute until a per-seat A/B.
- **Description**: The pipeline sent each workspace's sampling inside `options`, which Ollama's `/v1/chat/completions` ignores entirely; `/v1` also has no field for `top_k`, `min_p` or `repeat_penalty`, and forces `temperature`/`top_p` to 1.0 when a request omits them (`FromChatRequest` in Ollama's `openai.go`). Every Ollama-served workspace therefore ran at temperature 1.0 / top_p 1.0 with the tag's baked top_k/min_p/repeat_penalty, never at its `config/portal.yaml` sampling; a `think: true` was dropped as well. Upstream declined to add the fields (ollama#11325, closed not-planned). Measured 2026-09-25 on 0.34.2 with extreme values (top_k=1 / min_p=1 collapse three seeds to one output only when honoured).
- **Fix**: an httpx transport on the pipeline's shared client answers `/v1/chat/completions` for registered Ollama backends from `/api/chat` and returns the exact `/v1` response shape (parity-verified on text, tools, tool-result turns, non-thinking models and image parts — content, tool calls and prompt tokens identical). `scripts/engine_contract_check.py` re-proves delivery of every key through production's own request builders on each engine version change.
- **Residual limits**: (1) `presence_penalty` was a no-op in Ollama's sampler through 0.34.x; it is applied since 0.35.0 and `scripts/engine_contract_check.py` now requires its delivery (2026-10-07, Ollama 0.40.0). The production Ollama seats whose card asks for presence 1.5 still carry the 2026-09-25 substitute `repeat_penalty: 1.05` (`docs/TASK_SEAT_SAMPLING_AB_V1.md`); the settings auditor now reports that as a card deviation (WARN), and moving a seat back to the card's presence value is a per-seat A/B, not a default; (2) Ollama has no `tool_choice` field: `"none"` and a named function are expressed through the offered tools list (since 2026-09-25), but `tool_choice=required` forcing has never applied on Ollama seats — the single-tool schema is what narrows the call; (3) `keep_alive` is deliberately NOT forwarded: `/v1` never delivered it, so every model has always been released on Ollama's server default, and turning on the pipeline's `-1` default would pin models oMLX cannot reclaim — an operator decision, not a bug fix. Measured 2026-10-21 on this M4 Pro: reuse of a growing prefix does hold when the runner stays resident (Ollama 0.40.5 on a Qwen3.6 hybrid, via llama.cpp context checkpoints; oMLX 0.7.2; the same traffic through the Pipeline; Ollama 0.40.8 MLX on Flint). An Ollama sidecar started with `OLLAMA_KEEP_ALIVE=0` restarts that runner on every request and the cache is gone. The measurement record is the archived 2026-10-21 prefix-cache measurement record.

## Why

The failure returned HTTP 200 on every request, so nothing in the stack could see it; only a behavioural probe can. Recording the residual limits keeps the three keys that still do not behave as configured from being mistaken for a regression of the fix. The 2026-10-21 sidecar result is the same class of silent success: the request completes, and the prefix the engine would have reused was discarded because the runner did not stay up.
