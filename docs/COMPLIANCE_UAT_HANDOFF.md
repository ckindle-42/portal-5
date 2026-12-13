# Compliance Mapping — UAT Handoff

Handoff date: 2026-12-13. Audience: operators and reviewers about to exercise the
compliance mapping reader in daily use. This document states what is deployed, what it
has been measured to do, what it cannot do, and what to record when it gets something
wrong. It is the entry point for User Acceptance Testing (UAT) of the compliance module.

## Status

Initial development is complete and the module is live on `main`; it is formally
transitioning to UAT as of 2026-12-13. Future refinements are driven by UAT usage and
operator-reported defects, not by planned feature work. The two minor edges observed in
the final development runs — condensed/spliced quotations, and `PARTIAL` vs
`INSUFFICIENT_EVIDENCE` on mixed policy+operational questions — are addressed in the
current prompt (see Prompt below); both fixes are prompt-only and unproven until the
orchestrator's live validation rerun, so they are exactly the behaviours to watch first
in UAT.

## Production configuration

### Workspace: `compliance-mapping` (config/portal.yaml)

The machine seat that serves the module's own calls (sweep map readings, standard
reduce, the batch reader). It exposes no tools (callers bring their own schemas or none)
and is not exposed to Open WebUI. Current production values:

| Setting | Value |
| --- | --- |
| `model_hint` | `Qwen4-35B-A3B-oQ4e-mtp` (oMLX, :8085) |
| `context_limit` | 262144 |
| `predict_limit` | 24576 |
| `think` / `emits_reasoning` | `false` / `false` |
| `temperature` | 0.7 |
| `top_p` / `top_k` / `min_p` | 0.8 / 20 / 0.0 |
| `presence_penalty` / `repeat_penalty` | 1.5 / 1.0 |
| `tools` | `[]` |

The seat shares oMLX residency with `security-investigator`, so compliance reads ride
alongside the security workload without a reload. A variant `qwen38` exists for nested
`compliance_ask` calls from auto-compliance; UAT should exercise the main seat unless
testing that nesting specifically.

### Reader: single-shot curated reader (`portal/modules/compliance/core/requirement_reader.py`)

`read_curated_requirement` reads one curated NERC CIP requirement (requirement or part
granularity) in one answer call. Document selection follows the standard's CIP family
plus every CIP cross-reference found in the standard text and the question, plus
documents whose titles match the question. When the assembled packet fits the workspace
budget (`check_prompt_fit`), the reader makes one direct call with the full documents;
when it does not (or the Pipeline refuses for context), it falls back to per-document
verbatim extraction and then one answer call over the extracted passages. The answer
budget is 4096 tokens; every call returns a receipt (stage, read mode, token counts,
wall seconds, reply state, incomplete list) that travels with the answer.

### Prompt: `_ANSWER_SYSTEM` (same file, Prompt v2 as refined 2026-12-13)

The answer system prompt (1,791 characters) instructs the analyst to use only the
supplied standard and operator documents; to quote operative text verbatim from every
named document and cross-referenced section, naming document and section; to keep text
inside quotation marks an exact substring of the supplied documents (never condense
bullet lists, insert bracketed summaries, or splice parentheticals into quotes —
summarize lists in unquoted prose); to separate documented policy/procedure from
site-specific plans, asset configurations, and execution/performance records; to apply
standard conditions literally (`if any`, `where technically feasible`); to conclude
`INSUFFICIENT_EVIDENCE` when a solely operational question's records are absent from
the packet; and to conclude `PARTIAL`, stating both limbs, when a question asks about
policy/scope coverage and operational evidence and the packet establishes only the
policy or scope limb. The 2026-12-13 refinement added the quotation-integrity sentence
and replaced the one-sided `INSUFFICIENT_EVIDENCE` rule with the two-limb rule; the
char budget stayed under 1,800.

### Grader: in-repo compact grader (`portal/modules/compliance/eval/grader_v3.py`)

Three subcommands, all offline with respect to the module (the `grade` subcommand calls
a grading model; `compare` and `quotes` are deterministic):

```bash
# deterministic quote-verification rate against the store + curated corpus
uv run python -m portal.modules.compliance.eval.grader_v3 quotes \
  --answers ANSWERS.jsonl --store STORE.db

# rubric grade of answers by one model
uv run python -m portal.modules.compliance.eval.grader_v3 grade \
  --answers ANSWERS.jsonl --out GRADES.jsonl --model MODEL \
  --eval-file EVAL.jsonl --store STORE.db [--pipeline]

# verdict matrix and disagreement report across graded files
uv run python -m portal.modules.compliance.eval.grader_v3 compare GRADES1.jsonl GRADES2.jsonl
```

`quotes` verifies each quoted span in an answer against the operator document texts and
the curated standard text; `compare` prints the per-question verdict matrix and the
questions where graders disagree. These are the instruments behind every number below.

## Demonstrated capabilities (measured 2026-12-13)

All runs were live two-family gradings through the Pipeline into the resident oMLX
seat, graded with `grader_v3`; results are the orchestrator's runs of that date.

### 30-question compliance use-case bank

| Arm | Bank (30 Q) | Hard slice (14 Q) |
| --- | --- | --- |
| Granite 4.1 30B grader (ctx16k) | 26/30 yes | 12/14 (was 6/14 before Prompt v2) |
| Gemma 4 26B grader (ctx64k) | 28/30 yes | 13/14 |
| Unanimous | 25/30 yes | — |

Zero context refusals on the 105k-token CIP-007 packets (bank rows `W02`, `A04`).
Quote verification over the bank: 8 of 225 quoted spans failed exact substring match
(the model condensed bullet lists or spliced parentheticals inside quotation marks) —
the failure mode the quotation-integrity sentence now prohibits.

### I02 — missing execution records

The sole unanimous bank miss (`I02`) previously concluded `COVERED` after correctly
listing the missing vendor notification/removal execution records. After the
`INSUFFICIENT_EVIDENCE` rule was added, `I02` returns `INSUFFICIENT_EVIDENCE` live.

### Six unseen NERC CIP scenarios (U01–U06)

Graded by the same two families, unseen during development: 5/6 yes (Granite 4.1) and
6/6 yes (Gemma 4), 100% `must_include` adherence, zero `must_not_claim` violations, and
53/58 (91.4%) quoted spans verified deterministically by `grader_v3 quotes`. `U01` (a
mixed policy+operational question) returned `INSUFFICIENT_EVIDENCE` where `PARTIAL` was
more precise (policy/scope covered, operational evidence absent) — the case the new
two-limb rule resolves.

### Latency and context

Live reads ran ~47–164 seconds end to end on prompts up to ~105k tokens with the seat
resident in oMLX. Expect roughly one to three minutes for long-packet reads on this
host; the receipt in each answer carries the measured wall seconds and token counts.

## Known limitations and UAT expectations

- **Documented text only.** The reader evaluates the documented policies, procedures,
  and standards in the ingested corpus. It cannot prove live asset configurations,
  site-specific practice, or operational execution without records in the packet; the
  correct answer to such questions is `INSUFFICIENT_EVIDENCE` with the missing record
  types named, not a gap in the product.
- **Borderline conclusions.** When an answer says `PARTIAL` or
  `INSUFFICIENT_EVIDENCE`, read the missing-evidence list in the answer body before
  judging the label: the label is a conclusion about which limb failed, and the list is
  the justification. U01-style mixed questions should now return `PARTIAL` with both
  limbs stated; a solely operational question with no records should return
  `INSUFFICIENT_EVIDENCE`.
- **Quotation fidelity.** Quoted spans should be exact substrings of the ingested
  documents. Any quote that fails an exact substring check is a defect worth reporting
  (the condensation/splice modes are the known prior offenders).
- **Long reads are slow.** 105k-token packets take minutes, not seconds; this is the
  expected shape, not a hang. The 1800s call timeout bounds the worst case.
- **Recommendations need SME review.** The reader's minimal wording-change
  recommendations are model-drafted; an SME must review any wording before it is
  adopted into an operator document.
- **Sampling is non-deterministic.** The seat runs at temperature 0.7 with presence
  penalty 1.5; two identical questions can differ in phrasing. Judge conclusions and
  citations, not wording.

## Rollback

The reader prompt and the workspace seat are separately reversible:

- Prompt revert: `git revert` the prompt commit touching
  `portal/modules/compliance/core/requirement_reader.py` (the refinement is one string
  constant; no other behaviour rides on it).
- Seat revert: restore the previous `model_hint`/sampling values on `compliance-mapping`
  in `config/portal.yaml`, then `./launch.sh rebuild && ./launch.sh up` (the config is
  baked into the Pipeline image). Verify inside the container afterwards.

## UAT defect reporting checklist

Record all of the following so a defect is reproducible without the reporter present:

1. **Question and ref:** the exact question text and the CIP address asked
   (e.g. `CIP-007-6 R2 Part 2.2`).
2. **Packet:** which documents the reader selected (the `documents` list on the
   receipt) and the ingested revision dates of those documents.
3. **Returned vs expected:** the returned `CONCLUSION:` line and the expected
   conclusion, with one sentence on why the expected one is right.
4. **Quote defects:** for a misquote, the answer's quoted span and the exact passage
   from the operator document it should have matched; for a missed clause, the passage
   and its section id.
5. **Receipt facts:** read mode (`direct`/`extract`), reply state, `incomplete` entries,
   wall seconds and prompt token count from the receipt.
6. **Grader cross-check (when available):** output of
   `grader_v3 quotes --answers ... --store ...` over the saved answer, so quote
   failures are counted, not remembered.
