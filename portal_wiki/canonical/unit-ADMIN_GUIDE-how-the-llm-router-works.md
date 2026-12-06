---
id: unit-ADMIN_GUIDE-how-the-llm-router-works
kind: why
title: "ADMIN_GUIDE \u2014 How the LLM Router Works"
sources:
- type: code
  path: portal/platform/inference/router/routing.py
- type: code
  path: portal/platform/inference/router/lifespan.py
- type: code
  path: .env.example
claims:
- probe: repo.symbol.exists
  path: portal/platform/inference/router/routing.py
  symbol: _route_with_llm
  equals: true
confidence: high
tags:
- ADMIN_GUIDE
- docs
- verified-v1

---

Every `auto` request goes through three layers in routing.py, after the deterministic gates. Layer 1.5 `_route_with_embeddings` embeds the message and the workspace descriptions in `config/routing_descriptions.json` through the resident platform embedder (`config/backends.yaml` `platform_embedder`, port 8946) and answers only when the nearest description clears `EMBED_ROUTER_MIN_SCORE` and leads the runner-up by `EMBED_ROUTER_MIN_MARGIN`; `auto` and the `posture: harmful` examples from `routing_examples.json` are never answers, so posture-sensitive or generic text falls through. Layer 1 `_route_with_llm` sends the last user message to Ollama `/api/generate` with `format: _ROUTER_JSON_SCHEMA` — grammar-enforced JSON returning `{"workspace": ..., "confidence": ...}` — and accepts the result only when confidence is at least `LLM_ROUTER_CONFIDENCE_THRESHOLD`. Layer 2 `_detect_workspace` runs weighted keyword scoring over `_WORKSPACE_ROUTING` and fires on timeout, low confidence, or error. Ahead of all layers sits the `router: false` hand-off gate (`detect_router_handoff`): a workspace the operator selects explicitly is never chosen by any layer, and a request that is plainly its work goes to the workspace's `router_fallback` lane, which declines and names the workspace to select — see [[unit-routing-security-operator-selected]]. Variant recovery (`_infer_variant`) applies on Layers 1 and 1.5 and covers `auto-coding`. lifespan.py pre-warms the router model with `keep_alive: -1` and caches the lane's intent prototypes (a failed cache build only costs abstentions).

## Why

The keyword scorer exists so the router model is never a hard dependency of serving — it is the guaranteed-latency path while the LLM layer buys accuracy. The variant asymmetry is a direct consequence: variant vocabulary lives in `_SECURITY_VARIANT_SIGNALS`, which Layer 2's scorer has no entry for, so an outage degrades variant precision rather than correctness. The embedding lane sits between them to make the clear cases cheap: one embedder round-trip instead of a ~1 s constrained decode, on an embedder the platform already keeps resident. It is deliberately conservative (score floor, margin floor, two never-answer classes, a 0.75 s deadline, a 60 s cool-down after a failed build) because its failure mode is invisible to the user: a wrong lane answer misroutes the turn, while an abstention costs nothing. `scripts/routing_regression.py --agreement` is the instrument: it replays the fixed corpus through both lanes and reports coverage, agreement, each lane's accuracy against the labels and each lane's latency — Layer 1's retirement is decided on those numbers, and `EMBED_ROUTER_ENABLED=false` reverts to the pre-lane path without a rebuild.
