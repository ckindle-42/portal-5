---
id: unit-surface-investigation
kind: mixed
title: "Security investigation subpackage \u2014 immutable evidence and notebook"
sources:
- type: code
  path: portal/modules/security/core/investigation/*.py
claims:
- probe: repo.path.exists
  path: portal/modules/security/core/investigation/*.py
  equals: true
confidence: high
tags:
- authored-v1
- module
- security
- investigation
---

The investigation subpackage contains the immutable evidence store and per-case case notebook. Every tool call during an engagement produces one `EvidenceRecord` in the append-only `EvidenceStore`, graded by `SourceAuthority` so reasoning can weight source trust separately from content.

## Why

The pieces share one discipline: nothing an agent concludes may outlive the evidence behind it, so evidence is immutable and notebook mutations are recorded, never destructive. Promotion to the prior-incident library is analyst-confirm-only, so a case conclusion never silently becomes institutional knowledge.

## Interfaces

The public surface is pinned by `__all__` in the package init: `EvidenceStore`, `EvidenceRecord`, `SourceAuthority`, and `new_evidence_id` from evidence, and `CaseNotebook` from the notebook.

## Gotchas

The authority ladder is deliberately coarse — a low-authority record is never treated as strong just because its content looks credible. Every notebook query is scoped by `case_id`, so one case can never read another's memory.
