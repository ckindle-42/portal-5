# Compliance question bank adjudication — 2026-12-10

A second model family adjudicated all 30 sealed CIP items in
`coding_task/scratch/compliance_bank/bank.jsonl` against the curated standard rows and every current
internal operator revision in the store. Result: **30 agree, 0 disagree, 0 ambiguous**. The bank's
expected conclusions hold against the source text as written; no key needs to change on this evidence.

This doc carries the tallies and the method. It deliberately carries no questions, no expected
conclusions and no answers — the items stay sealed for grading.

## Verdicts

| Verdict | Count |
|---|---|
| agree | 30 |
| disagree | 0 |
| ambiguous | 0 |

By question type:

| Type | Items | agree | disagree | ambiguous |
|---|---|---|---|---|
| what-does-it-require | 8 | 8 | 0 | 0 |
| does-our-documentation-meet | 12 | 12 | 0 | 0 |
| which-document-implements | 5 | 5 | 0 | 0 |
| where-is-the-gap | 5 | 5 | 0 | 0 |

By status word, for the 17 items whose key carries one: 12 COVERED (all 12 meet items), 3 FULLY
COVERED, 2 GAP. The five document-identity items name a current internal revision and all five named
documents exist in the store as current revisions of the logical ids given.

By standard:

| Standard | Items | agree | disagree |
|---|---|---|---|
| CIP-002-5.1a | 3 | 3 | 0 |
| CIP-003-9 | 3 | 3 | 0 |
| CIP-004-7 | 3 | 3 | 0 |
| CIP-005-7 | 3 | 3 | 0 |
| CIP-006-6 | 3 | 3 | 0 |
| CIP-007-6 | 4 | 4 | 0 |
| CIP-008-6 | 2 | 2 | 0 |
| CIP-009-6 | 1 | 1 | 0 |
| CIP-010-4 | 2 | 2 | 0 |
| CIP-011-3 | 1 | 1 | 0 |
| CIP-012-2 | 2 | 2 | 0 |
| CIP-013-2 | 1 | 1 | 0 |
| CIP-014-3 | 2 | 2 | 0 |

## What this adjudication does and does not establish

It establishes that each expected conclusion is what the deciding standard row and the operator text
say when read in full — including the applicable-systems set, which is where four items turn (CIP-004-7
Part 1.1, CIP-005-7 Part 1.4, CIP-006-6 Part 1.3, CIP-007-6 Part 4.4) and which was checked against
the source PDF, not only against the curated field.

It does not establish that the compliance assistant answers these items correctly, and it does not set
the pass bar. Those are the live runs the orchestrator owns. Agreement on the key says a wrong grade
will not come from a wrong key; it says nothing about the grader.

## Method

Sources in the brief's order.

1. **Curated standard rows** — `portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json`,
   293 rows, `curated_at` 2026-12-10. Every item's row id was resolved, and the deciding row read with
   its `verbatim_text`, `applicable_systems`, `lead_in_text`, `measure_text` and `effective`.
2. **The source PDFs** — the 14 standard PDFs, read from the live checkout at
   `/Users/chris/projects/portal-5/portal/modules/compliance/data/cip_pdfs/` (that directory is not
   tracked in the repo and does not exist in this worktree). All 14 files match the `source_pdfs`
   sha256 map in the curated file, so the PDFs read are the ones the curation was built from. Used to
   test the curated rows and to read table cells whose applicable-systems column is what decides an
   item. Also the store's own `NERC/<standard>` documents (`jurisdiction = 'US'`,
   `source_kind = 'regulatory_standard'`) as a third reading.
3. **Operator text** — a writable copy of `gap_store_ro.db` (the store is 0444; this sqlite build
   returns error 14 on every read-only open, the same fact recorded at
   `coding_task/scratch/compliance_bank/method.md` lines 25–28). 68 documents at
   `jurisdiction = 'internal'` with `document_revisions.recorded_to` null or empty. Each item's
   deciding document was read past the section the bank cited: 14 documents end to end, the rest
   through their requirements-traceability appendix and at every section a full-text search for that
   item's deciding phrases returned. `document_texts.full_text` and `source_sections[char_start:char_end]` only;
   `relationship_assertions` were not used, as in the bank's method.
4. **Store-wide search** — every item's deciding phrases were searched across all 68 current internal
   revisions, whitespace-normalised, so a phrase split across a line break is still found. This is the
   step that surfaces the operator text a single-document read misses. Examples that matter: the
   "planned to be in service within 24 months" limb (one hit, in a traceability appendix), "dial-up"
   (a second operative prohibition in the OT Electronic Access Controls procedure), "multi-factor"
   (the Zero Trust procedure), and the CIP-008 notification clocks (the incident response plan, not
   only the policy).
5. **Excluded as evidence** — the 61 `derived` documents are prior assistant answers, i.e. the system
   under test, not source text; the 6 `operator_note` documents were read and do not touch any item
   (four are ORCHID-9 project-code noise, one is an unrelated capacity analysis, one is an
   intentional-strictness note on CIP-007-6 R2 Part 2.2, a part no item uses).

## Verification of the bank's own quotes

Run independently of the bank's lane, over its 30 records:

- 75 of 75 stored quotes (30 standard, 45 operator) are exact byte substrings of their source text —
  the curated `verbatim_text` for standard quotes, the current revision's `full_text` for operator
  quotes.
- 45 of 45 operator quotes lie inside the `source_sections` slice named in the record, on the current
  revision, with a `section_id` that exists. No quote is attributed to a neighbour section.
- 30 of 30 standard quotes are present in the source PDF text; 28 are contiguous verbatim and 2
  (CIP-004-7 R3 Part 3.2, CIP-014-3 R3) are split by a page break and an interleaved header row, which
  the curated row reflows. Both were read across the break and match.
- 29 of 30 standard quotes are also contiguous verbatim in the store's `NERC/<standard>` text, after
  normalising punctuation; the single exception is the CIP-004-7 R3 Part 3.2 cell above, which the
  store's extraction breaks at the page break.

## Missed operator sections

Zero sections were missed that would change a conclusion. 28 supporting sections were not cited by the
bank, across 23 of the 30 items. The ones worth carrying into the key's provenance:

| Item | Uncited operator section | Why it matters |
|---|---|---|
| CIP-013-2 R1 Part 1.2.1 | Supply Chain Plan 4.6, first bullet | The R1 plan itself names the part as a base procurement expectation; the item was decided from the procurement procedure alone |
| CIP-008-6 R4 Part 4.2 | Incident Response Plan 6.1.7.1–6.1.7.3, 6.1.1 | The operative plan states both notification clocks; the item was decided from the policy |
| CIP-008-6 R2 Part 2.1 | Incident Response Plan 7.1, 7.1.2 | Same: the plan, not only the policy, carries the 15-calendar-month test |
| CIP-014-3 R1 | Physical Security Procedure 1.3 (scope) | Confines the population to "owned and operated" stations — the strongest support for the gap |
| CIP-014-3 R3 | Physical Security Procedure 3.1.5 and 5.1 | 3.1.5 does identify the primary control center and 3.3 never uses it; 5.1 maps R3 to 3.3 |
| CIP-005-7 R1 Part 1.4 | OT Electronic Access Controls 3.1.5, 3.1.5.1 | A second operative prohibition ("shall not install dial-up modems") |
| CIP-005-7 R1 Part 1.3 | OT Electronic Access Controls 3.1.4.1–3.1.4.2 | Second operative statement of permissions-with-justification and default deny |
| CIP-005-7 R2 Part 2.3 | Zero Trust Procedure 3.2.4 | The only text requiring MFA for all interactive logon including RDP |
| CIP-007-6 R4 Part 4.4 | Event Monitoring 3.5.2 | A manual-review path that covers assets outside the CMLAP |

The rest are restatements in the policy or plan of a duty already cited from a procedure, or
mechanism steps (scheduling tasks, evidence storage) that do not bear on the conclusion.

## Operator-document defects noticed while adjudicating

Not bank disagreements — they are defects in the operator corpus, recorded because the same corpus
feeds the assistant's retrieval.

- **CIP-009 recovery procedure, traceability appendix**: R2 Part 2.3 is mapped to "Section 3.8.2",
  which is the method list for the 15-calendar-month test; the 36-calendar-month operational exercise
  is stated in 3.8.3. The mapping is off by one paragraph.
- **CIP-005-7 ESP and IRA procedure, traceability appendix**: Part 1.3 is mapped to "Section 3.1, 3.5";
  the implementing steps are 3.2.1.2 and 3.2.1.3 in section 3.2. Part 1.3 is covered; the appendix
  pointer is not where the rule lives.
- **CIP-006-6 plan, traceability appendix**: Part 2.3 (visitor log retention) is mapped to Section 3.9,
  which only says the visitor program is documented elsewhere. The retention rule lives in the
  Visitor Control Procedure 3.6.1.5 and 3.6.2.6.
- **CIP-003 SENIOR MANAGER PROCESS and the Delegations form**: both cover blocks print
  "Revision 6.0 | 01/31/2026" / "Revision 10.0 | July 10, 2026" and then "Revision: 8.0 / Effective
  Date: 07/08/2025" two lines later. Two revision identities in one header.
- **Effective-date conflict, recorded and not resolved**: curated `effective.valid_from` is 2024-04-01
  for CIP-003-9 and 2025-07-01 for CIP-012-2; the Senior Manager Process says CIP-003-9 effective
  04/01/2026 and CIP-012-2 effective 07/01/2026; the policy header says "Effective Date: April 1,
  2026". Items use the row ids and pick no winner, which is the right posture while the operator's
  own documents disagree.

## Limits

The curated file stands in for the standard text. All 30 quoted rows were checked against the source
PDFs, as were the applicable-systems cells of the four items that turn on them; the other rows of the
293 were not, so a transcription error elsewhere in the file would not have been seen. The store copy
used was taken on 2026-12-10; a document revised after that is not covered. Operator text that exists
only outside this store — a document not yet ingested — is invisible to this adjudication by
construction.
