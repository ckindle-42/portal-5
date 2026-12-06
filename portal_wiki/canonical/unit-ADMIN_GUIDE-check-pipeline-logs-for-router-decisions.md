---
id: unit-ADMIN_GUIDE-check-pipeline-logs-for-router-decisions
kind: why
title: "ADMIN_GUIDE \u2014 Check pipeline logs for router decisions"
sources:
- type: code
  path: launch.sh
- type: code
  path: portal/platform/inference/router/routing.py
- type: code
  path: portal/platform/inference/router/handlers.py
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

Router decisions are logged by the pipeline. The embedding lane logs each answer from `_route_with_embeddings` in routing.py as `Embedding router: workspace='<id>' score=<n> margin=<n>` — score and margin only, never the user's text — and abstentions at DEBUG. The LLM layer logs each confident classification from `_route_with_llm` as `LLM router: '<text>' → workspace='<id>' confidence=<n>`, and every timeout, low-confidence result, or error logs "falling back to keywords". The dispatch layer logs `Routing workspace=<id>` in handlers.py when a request is sent to a backend, and each layer it reached is counted in `portal5_router_layer_total{layer=…}`. `./launch.sh logs` tails the portal-pipeline container by default (the `logs` case runs `docker compose logs -f portal-pipeline`). A practical filter is:

```bash
./launch.sh logs | grep -E "Embedding router|LLM router|Routing workspace|falling back to keywords"
```

## Why

Misrouted requests are decided at a single point, so the router logs are the first place to look when a user reports the wrong workspace. The `confidence` field distinguishes a genuinely low-confidence classification from a timeout, which separates a model-quality problem from a latency problem before any deeper debugging starts.
