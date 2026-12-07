---
id: unit-surface-router
kind: mixed
title: "Router subpackage \u2014 workspace routing, council quorum, request engine,\
  \ observability"
sources:
- type: code
  path: portal/platform/inference/router/*.py
- type: config
  path: config/portal.yaml
- type: code
  path: tests/wfe/settings_audit.py
claims:
- probe: repo.path.exists
  path: portal/platform/inference/router/*.py
  equals: true
confidence: high
tags:
- authored-v1
- platform
- inference
- router
---

The router subpackage is the pipeline's request-handling engine, split from the monolithic `router_pipe` shim into focused modules. The contract: `app` binds the routes and middleware uvicorn serves, `auth` gates chat and admin traffic with distinct bearer keys, and `concurrency` bounds Ollama load through three semaphore tiers inside a single-owner `RequestSlot`. `safety_guard` refuses hard CBRN synthesis and prompt-injection exfiltration requests deterministically before routing or any model call, answering a clean HTTP 200 refusal completion in the requested wire format. Routing policy lives in `routing` with the `workspaces` catalog, `context_inject` grounds requests proactively (its dispatch args are contract-tested against the tool schemas after the recall `k`/`top_k` mismatch shipped — SEAM-V1-AUTORAG-001 class), `preinject` applies persona and vision transforms pre-dispatch, and `state` persists telemetry without storing conversation. A `metrics` registry feeds power, monitor, and correlation observability, scraped by the Grafana stack; Anthropic compatibility, thinking normalisation, and council quorum complete the engine.

## Why

The split is architectural, not stylistic: routing policy, streaming transport, and concurrency are different concerns that a monolith kept tangled, and each module declares an import boundary (never `router_pipe`) so it can be tested in isolation. The load-bearing decisions baked in — admin keys stricter than the pipeline key, a quorum floor where abstentions count against the vote, pre-lowered keyword dictionaries keep fallback cheap, proactive recall behind a short hard timeout, and a startup warmup for the router model — trade latency for a property the serving path depends on.

## Interfaces

`app` re-exports the FastAPI entry; `WORKSPACES` drives routing and persona tool resolution; `_detect_workspace` resolves a message list to a workspace with `_KEYWORD_CACHE` fallback; `aggregate_opinions` enforces council quorum; `anthropic_to_openai_body` and `openai_stream_to_anthropic_sse` translate the Messages API; `strip_think` and `extract_think_inner` manage reasoning blocks; `get_metrics_summary` reads the shared `metrics` registry.

## Council speed

`auto-council` still runs three isolated reviewers in parallel and a synthesizer after the coded quorum, unless `council.speed` says otherwise. Every flag defaults off. `early_quorum` walks seats in config order and skips the tail once `aggregate_opinions` would return the same decision for every possible remaining vote; a skipped seat is recorded and is not a vote. `single_model` keeps each role prompt and a separate call, on `resident_model` or the synthesizer. An authenticated chat request may send `portal_council_config` to override, for that request, the speed flags (`early_quorum`, `single_model`, `single_model_model`, `progress`, `decompose`, `decompose_model`), `synthesizer_model`, and per-seat `model`, `max_tokens`, `reasoning_max_tokens`, or `think` keyed by seat id. Unknown keys are rejected. The effective override is echoed as `portal_council.applied_config`. Production seats leave those per-seat budgets unset. `progress` streams one verdict line per seat before the synthesis. `decompose` asks `decompose_model` whether each claim's evidence is present, contradicted, or stale. A consistent answer settles that claim. `unsure`, or checks that disagree, is the only material sent to the big seats. If every claim escalates or the small model returns no sheet, the original submission is reviewed in full. Per-stage metadata (`portal_council.timings` and a `council.stage` trace span) records the model, cold-load (`load_duration`), prefill, decode, and tokens from `normalize_engine_timings`.

Each reviewer receives a neutral SUPPORT/REVISE/REJECT/ABSTAIN rubric and must align its recommendation with its highest-severity finding. Reviewer and synthesizer sampling comes from the matching model card's profile for the seat's think state; explicit reviewer sampling overrides the card. oMLX requests receive `repeat_penalty` and its `repetition_penalty` alias. The settings audit checks card coverage for auto-council members and the synthesizer, resolves each served model for template checks, and applies baked-stop hygiene on Ollama routes. oMLX template identity is read from its served model directory; the Ollama `PARAMETER stop` check does not apply to oMLX.

The user-facing `ai-council` workspace uses five separately configured advisor models and runs them one at a time before synthesis. Its response reports elapsed council time. The route is gated by the `council` module switch; query `unit-fact-module-states` for its live state.

## Thinking budget and chain-hop settings

Chat completions apply workspace settings in `_inject_ollama_options` and `_inject_omlx_options`, including per-seat `thinking_budget` (client value wins; oMLX receives the integer as a top-level field; Ollama maps it only from card-documented levels). See [[unit-HOWTO-3-workspaces]]. `resolve_hop_target` drops engine-specific keys and runs the injector for the hop's destination backend, on both the streaming and non-streaming chain paths (`be56ac40`). Council builds its own payloads and does not call those injectors. `settings_audit` accepts a positive `thinking_budget` as a bound for `thinking_unbounded`.

## Gotchas

The import boundaries are the contract — importing `router_pipe` breaks the isolation the split exists to create. `WORKSPACES` is built at import time, so config changes need a restart. Semaphore limits are per-process, not fleet-wide. `PROMETHEUS_MULTIPROC_DIR` must be set before `metrics` imports. `purge_memory` precedes the disruptive `restart_ollama`. Streaming stays pure transport with no policy; live-streaming and warmup units keep their own mandates.
