---
id: unit-p5-roadmap-workspace-clean-utility-low-priority
kind: what
title: "P5_ROADMAP \u2014 workspace-clean Utility (implemented 2026-12-05)"
sources:
- type: code
  path: portal/platform/mcp_host/workspace.py
- type: code
  path: portal/platform/inference/cli/workspace.py
- type: code
  path: config/workspace_retention.yaml
- type: code
  path: launch.sh
claims:
- probe: repo.path.exists
  path: config/workspace_retention.yaml
  equals: true
- probe: repo.path.exists
  path: portal/platform/mcp_host/workspace.py
  equals: true
confidence: high
tags:
- docs
- verified-v1

---

The workspace cleaner is implemented (roadmap item 14 / candidate W1). Core:
`plan_workspace_clean` and `apply_workspace_clean` in
`portal/platform/mcp_host/workspace.py` walk `generated/<category>/` under the
shared workspace root (`WORKSPACE_DIR` → `AI_OUTPUT_DIR` → `/workspace` →
`~/AI_Output`) and return, or unlink, the regular files older than each
category's retention. The per-category policy lives in
`config/workspace_retention.yaml` — a retention age (`<int><s|m|h|d|w>`) or
`never` per category; only categories with an age are eligible, and a key
outside the canonical category set is rejected. The operator surface is
`portal workspace clean` / `./launch.sh workspace-clean`: the default mode is
a dry run listing per-category stale counts, sizes and the candidate files;
`--apply` (optionally `--category <name>`, repeatable) deletes. `uploads/` and
anything outside `generated/<category>/` is never scanned. The one-time
janitor this generalizes — `_cleanup_stale_audio` in `scripts/mlx-speech.py` —
is deliberately unchanged: it still serves the legacy flat-root `tts_*.wav` /
`clone_*.wav` / `speech_*.wav` files the host speech service writes.

## Why

`${AI_OUTPUT_DIR}` used to grow without any age-based purge; the only
expiry-driven cleanup was the speech janitor, scoped to one category and the
flat layout. Generalizing its pattern over the `generated/` tree with a
config-declared per-category policy bounds that growth on operator command
(there is no scheduler — the tree still grows between explicit runs), while
keeping the deletion default-off (dry run) and the user-file path (`uploads/`)
structurally out of reach.
