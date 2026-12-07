---
id: unit-known-limitations-no-built-in-multi-user-rate-limiting
kind: what
title: "KNOWN_LIMITATIONS \u2014 No Built-in Multi-User Rate Limiting"
sources:
- type: code
  path: portal/platform/inference/router/concurrency.py
- type: code
  path: portal/platform/inference/router/streaming.py
claims:
- probe: repo.path.exists
  path: portal/platform/inference/router/concurrency.py
  equals: true
confidence: high
tags:
- docs
- verified-v1
---

- **Status**: OPEN. Per-user concurrency is capped in `portal/platform/inference/router/concurrency.py`. There is no per-user requests-per-minute quota.

- **ID**: P5-ROAD-031
- **Description**: There is no per-user **rate** limiting (requests per minute) in the stack. In-flight concurrency is now namespaced per user: `portal/platform/inference/router/concurrency.py` keeps a per-Open-WebUI-user semaphore (`_user_semaphores`, `PORTAL5_DEFAULT_USER_CONCURRENCY`, default 5 — a quarter of the global cap, `0` turns the tier off) keyed on the SHA-256 of the `X-OpenWebUI-User-Id` header Open WebUI forwards, and `RequestSlot` acquires it between the API-key and workspace tiers. One user therefore cannot hold the fleet: the key tier never could distinguish users, because every Open WebUI chat shares the Pipeline API key. What remains open: a request-rate quota, and the fact that the identity is a forwarded header rather than an authenticated claim (locally that is the trust model; a hostile multi-tenant deployment is not what this platform is for). `streaming.py` documents that a slot is held for the entire multi-hop conversation, not per HTTP request, so the cap bounds concurrent conversations per user, not turns.
- **Mitigation**: For per-minute quotas, deploy behind a reverse proxy (nginx, Traefik) with rate limiting, or use Open WebUI's admin controls. `portal5_user_semaphore_busy_total` counts the rejections the fairness tier produces.

## Why

Concurrency slots protect the backend from oversubscription; the per-user tier gives them a fairness dimension without inventing an identity system, because Open WebUI already forwards whose turn it is. The cap defaults well below the global ceiling so a home deployment's single user never meets it, and it is a semaphore rather than a token bucket: it bounds what one user can hold at a moment, which is the resource that actually exhausts.
