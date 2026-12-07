---
id: unit-model-catalog-qwen3-vl-32b-ctx8k
kind: what
title: "MODEL_CATALOG \u2014 `qwen3-vl:32b-ctx8k`"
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

`qwen3-vl:32b-ctx8k` was the context-capped derivation of `qwen3-vl:32b` that baked `PARAMETER num_ctx 8192` into the tag so the vision lane would not reserve a full native context window per request. It was the `model_hint` of the `auto-vision` workspace until 2026-11-24, when that workspace moved to the `qwen3-vl:32b-ctx16k` twin (same weights, 0 extra bytes) because image turns plus the five vision tools overflowed the 8k window. From then on nothing routed to it, and the 2026-12-04 operator cleanup round deregistered it from `config/backends.yaml` (`vision` group), `config/MODEL_CATALOG.md`, and `config/model_inventory.snapshot`; its ~21 GB of blobs were separate from `qwen3-vl:32b`'s and their deletion is the operator's round. The `PARAMETER num_ctx` bake-in mechanism matters because Ollama's `/v1/chat/completions` drops request-time `options.num_ctx` — a per-workspace context cap has to be a distinct model id; the same mechanism lives on in the seated `ctx16k` tag.

## Why

The decisive fact is the routing move: after 2026-11-24 no workspace, persona, or alias named this tag, so keeping it registered cost 21 GB of duplicate weights for nothing. Full group history lives in the base `qwen3-vl:32b` catalog unit and the DROPPED entry in `config/MODEL_CATALOG.md`.
