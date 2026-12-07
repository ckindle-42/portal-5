---
id: unit-known-limitations-known-limitations
kind: what
title: "KNOWN_LIMITATIONS \u2014 Known Limitations"
sources:
- type: code
  path: portal/platform/wiki/render.py
claims:
- probe: repo.path.exists
  path: portal/platform/wiki/render.py
  equals: true
confidence: high
tags:
- docs
- verified-v1
---


Canonical limitation register. An entry here is an open constraint in the tree at HEAD. Each surviving entry keeps its ID and a Status line. Resolved, obsolete, and duplicate entries are removed from the body and listed once in the dated audit table at the end of `KNOWN_LIMITATIONS.md`.

`KNOWN_LIMITATIONS.md` is a Tier-1 doc. Each generated block is filled from its `unit-known-limitations-*` unit by `portal/platform/wiki/render.py` (`render_all_generated_blocks`). Prose outside the markers is human-owned.

## Why

Supply builds briefs from this register, so a closed entry steers work the code has already finished. The audit table keeps the decision. The body keeps only what the code at HEAD still supports.
