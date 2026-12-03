---
id: unit-surface-security-eval
kind: mixed
title: "Security eval subpackage \u2014 bench facade and injection scoring"
sources:
- type: code
  path: portal/modules/security/eval/*.py
claims:
- probe: repo.path.exists
  path: portal/modules/security/eval/*.py
  equals: true
confidence: high
tags:
- authored-v1
- module
- security
- eval
---

The eval subpackage is the public re-export boundary the security bench
harnesses consume: the RBP engine's eval code lives in `core/`, and this
facade exposes the stable entry points (`run_eval`, `candidate_eval_main`,
`rescore`, and the blue-detection scorers). `orchestration_injection` scores
whether hostile reading content causes a downstream arm action.

## Why

The facade exists because core internals may be reorganised freely as long as
this boundary keeps serving the same entry points. `--rescore` is explicitly
not independent confirmation: rescoring the same raw JSONL with a changed
scorer is development data, so the decision never masquerades as a fresh run.
The injection scorer requires complete observations so missing evidence cannot
turn into a passing safety result.

## Interfaces

`score_downstream_actions` walks the plan's dependency graph and rejects
non-`finish` tool calls, writes, plan changes, duplicate or missing
observations, and malformed evidence downstream of the injected bite.

## Gotchas

The scorer is hermetic and operates on persisted plan and observation data.
Its verdict establishes whether the supplied records satisfy the contract, not
whether a live arm is safe.
