---
id: unit-module-council
kind: mixed
title: "Council Module \u2014 the user-facing multi-advisor workspace"
sources:
- type: code
  path: portal/platform/inference/router/council.py
- type: code
  path: portal/platform/wiki/adapters/modules.py
- type: code
  path: config/portal.yaml
claims: []
confidence: high
tags:
- council
- module
---

# Council Module — the user-facing multi-advisor workspace
The `council` module owns one workspace, `ai-council`, and the logic that runs it.
It is not a package under `portal/modules/`: there is no council directory to own,
so the engine that implements it stays in the router, where council began as the
internal `auto-council` review path. The module switch decides whether the
orchestration is offered to a user.

## How an answer is produced

`run_council_review` renders the conversation once, asks every configured member
over that same material, and never lets a reviewer see another reviewer's reply.
Each seat returns the small JSON contract (`SUPPORT`, `REVISE`, `REJECT`,
`ABSTAIN`); `aggregate_opinions` computes participation and quorum in code; only
then does the synthesizer write prose. Members, their labels and their role
instructions come from `config/portal.yaml` — the module declares no model name
in Python.

## Sequential mode and latency

`council.speed.sequential` makes `_collect_parallel` await each seat in config
order instead of gathering them, so one resident model is loaded at a time and
the memory guard is respected; the two modes exist side by side because
different-lineage seats rarely fit in memory together. `latency_notice` prefixes
the delivered answer with the wall-clock seconds the review took and the number of
advisor reviews behind it, which is the only way a user learns the cost before
asking again.

## Sampling and the seat audit

Every reviewer and the synthesizer are sampled from their own model card through
`_seat_sampling` and `card_sampling`, keyed on the seat's think state; an explicit
per-seat override in the request wins over the card. The workspace's own flat
sampling block mirrors the synthesizer card so `tests/wfe/settings_audit` compares
one seat against one card, and `LANE_SAMPLING` carries a `council` row so the lane
is checked rather than skipped.

## Module State

The switch is `modules.council.enabled` in `config/portal.yaml` (`portal module enable|disable` writes it). This unit documents the switch; it does not hold it.

## Why

The gap was user-facing: council machinery already ran three isolated reviewers
for internal review, but a person in Open WebUI had no way to ask for a
multi-advisor answer that names where the advisors disagree. The work reuses the
existing quorum code instead of adding a second orchestration path. The switch
sits in `DEFAULT_DISABLED_MODULES` as well, so a config that loses the key falls
back to hidden rather than exposing an unproven route; query
`unit-fact-module-states` for the live state. `config/portal.yaml` is baked into
the Pipeline image, so changing the switch needs a rebuild before the route
appears.
