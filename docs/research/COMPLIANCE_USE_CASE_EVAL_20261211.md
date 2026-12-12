# Compliance Use-Case Evaluation — 2026-12-11

## Deliverable

The 30-task source-grounded evaluation set and its answer key are in the ignored worktree artifact `coding_task/scratch/compliance_use_case/use_case_eval.jsonl`. This committed pointer records only counts and method; it contains no task answers.

## Task mix

| Type | Count |
| --- | ---: |
| Applicability | 4 |
| Whole-requirement assessment | 6 |
| Cross-document consistency | 5 |
| Partial coverage | 4 |
| Substantive gap | 4 |
| Recommendation | 4 |
| Insufficient evidence | 3 |

| Standard | Count |
| --- | ---: |
| CIP-002-5.1a | 1 |
| CIP-003-9 | 4 |
| CIP-004-7 | 1 |
| CIP-006-6 | 1 |
| CIP-007-6 | 2 |
| CIP-008-6 | 3 |
| CIP-009-6 | 2 |
| CIP-010-4 | 1 |
| CIP-013-2 | 3 |
| CIP-014-3 | 12 |

## Method

Tasks were authored directly from `portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json` and a read-only copy of the 68-document operator store. Full-text and document-scope discovery identified candidate sources; each task records exact standard and operator excerpts, operator document revision and section IDs, expected conclusions, required points, and prohibited claims. The old question bank was inspected only for refs; 30 old refs and the three named canaries were excluded.

Five cross-document pairs were reviewed: one conflict and four consistent pairs. The four substantive-gap tasks and recommendations use source-grounded CIP-014-3 findings; the set also distinguishes a plan-level statement from its linked CIP-013 process documents. All 30 tasks supply refs; current `compliance_ask` takes required `ref: str` ([`portal/modules/compliance/tools/compliance_mcp.py:2846-2859`](../../portal/modules/compliance/tools/compliance_mcp.py#L2846-L2859)).

The local quote validator checked curated-register substrings, operator-document substrings and section spans, refs, and exclusions:

```text
standard_quotes=49 operator_quotes=125
quote_failures=0
excluded_ref_count=33 old_bank_refs=30 canaries=3
```

The answer key remains in the scratch JSONL for second-family adjudication and sealing. No model, Pipeline, service, or live-system call was made; those runs belong to the orchestrator.
