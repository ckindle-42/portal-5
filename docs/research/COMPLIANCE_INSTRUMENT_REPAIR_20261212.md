# Compliance instrument repair (2026-12-12)

**Decision:** Change the use-case grader's flag schema, and change five answer-key rows (`C03`, `R01`, `A01`, `A04`, `G02`). Keep the sealed `P02` / `G03` / `R02` clock fix already in `coding_task/scratch/compliance_use_case/sealed/use_case_eval.jsonl`. Do not treat grader noise as a reader defect.

The product reader is out of scope. No model call and no Pipeline call were made. The sealed JSONL was not overwritten.

## Where the instrument breaks

`grading_notes` and the flag definitions below are the repair. The old grader prompt does not define `unsupported_claims` at all. `grader_cap_test.py.orig` lines 130–135 only say that `yes` needs a matching conclusion, every must-include element, and no must-not violation. `grade_uc` at `.orig` lines 144–147 sends the key's quote list and not the document text. A citation can be word-for-word in the packet and still be called unsupported because it is absent from that list.

`docs/research/COMPLIANCE_MISSES_ROOT_CAUSE_20261212.md` lines 65–71 counted that failure: 12 clean `yes` rows carry both `unsupported_claims: true` and `must_not_claim_violated: true`, `A01` and `A04` are marked unsupported for in-packet documents, and `C03` and `R01` are false misses. On `C01` the reason says the answer made no prohibited claim and the flag is still true (same doc, line 69).

The replacement prompt is `coding_task/scratch/compliance_use_case/grader_cap_test.py` lines 136–156. `unsupported_claims` means a factual claim that is not traceable to the standard text or the operator document text. Absence from the key is not unsupported. `correct=yes` cannot stand together with a must-not violation. `enforce_uc_grade` (lines 258–328) applies that schema to the model's JSON:

- An unsupported quote shorter than 24 collapsed characters, missing from the answer, or present in the standard-plus-document corpus is dropped. The flag is true only when a quote remains.
- A must-not hit counts only when `claim` is an exact `must_not_claim` string, the answer sentence is in the answer, and that sentence contains a contiguous content bigram from the prohibited claim (words of four letters or more).
- If `correct` is `yes` and a must-not hit survives, `correct` is set to `no` and `yes_must_not_coercion` is recorded.
- The model's original booleans are kept on `grade_raw_flags`.

`grade_uc` (lines 331–376) loads the curated node for each key `row_id` (`standard_block`, lines 173–188) and the current documents the reader would select, plus any key revision outside that set (`packet_and_key_docs`, lines 191–230). Selection matches `portal/modules/compliance/core/requirement_reader.py` lines 31–53: the `CIP-###` family on `document_scope`, plus any logical id containing `Cyber Security Policy`. The prompt includes those texts up to 180,000 characters. The support check uses the full text either way. The store is `UC_STORE`, defaulting to the copied database below, opened `mode=ro`.

Offline check of that function against the copied store and the stored answers (not a re-grade): a bare `yes` with both flags true and empty quote lists becomes `unsupported_claims=false` and `must_not_claim_violated=false`. The A01 Senior Manager sentence is rejected as unsupported with why `traceable to the packet or standard`. The R01 phrase `e.g., via FOIA requests, regulatory filings, or general publication` stays unsupported. The paraphrase `stating the existing NDA requirement is insufficient` is rejected because it is not a key must-not string. A sentence `We recommend public release of the risk assessment.` against `recommend public release of sensitive information` coerces `yes` to `no`.

The bigram rule is conservative. A real violation phrased without two consecutive content words from the prohibited claim is dropped. `grade_raw_flags` and `must_not_rejected` keep that case visible.

## Sources read

- Sealed keys: `coding_task/scratch/compliance_use_case/sealed/use_case_eval.jsonl` (sha256 `aa094d4d3b7863dc8a5156c826184e3e6f8eef76aedbeab1dfc8f59dd7513849`, same bytes as the portal-5 sealed file). Not modified.
- Copied operator store: `coding_task/scratch/compliance_instrument/gap_store_ro_copy.db`, sha256 `a9013c5b1d984681d8360252a5c86bab87a969f254cffc265b72cab7c56ed71f` (the hash in `coding_task/scratch/compliance_use_case` method notes and the portal-5 `gap_store_ro.db`). Opened `mode=ro`.
- Copied canonical store: `coding_task/scratch/compliance_instrument/compliance_store_copy.db`, sha256 `a1a5cb4d60410557fda87aba8e1e3c25ce5b0f7044cee8e55845d51f06dd2580`, from `portal/modules/compliance/data/compliance_store.db`. The four revision ids below are in both copies with the same `full_text` length and the same section spans checked (policy 59,176 chars, plan 75,259, physical security procedure 25,705, categorization 21,958).
- Curated register: `portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json`.
- CIP PDFs read with pypdfium2 from `/Users/chris/projects/portal-5/portal/modules/compliance/data/cip_pdfs/`. Hashes match the curated `source_sha256` fields. This worktree has no `cip_pdfs/` directory.

| PDF | sha256 | page read |
| --- | --- | --- |
| cip-008-6.pdf | `74642c2e4ceb905a719e81f59913aefc7a77a9c33b0022e9cf21bdfa0ac63365` | 9 |
| cip-014-3.pdf | `7a52842db2df75c679af5edcad0a32ec4ded14c21a4a48402535c5a1f884d1bf` | 4 |
| cip-003-9.pdf | `b10f255cf8bf3324b81f0bde686abad4dc7d51b7e2ad6e0291e58007a59b84cb` | 4 |
| cip-007-6.pdf | `5b7820e758467bbdd401ef806def3b91dfd7e5d98145146c36bf8c45a566a8bd` | 25 |

Stored answers read, not re-run: `/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case/live_direct_uc_answers.jsonl` and `live_direct2_uc_answers.jsonl`, with grades in `live_direct_uc_grade.jsonl` and `live_direct2_4_grade.jsonl`.

## Key corrections

Machine-readable copy, quotes included: `coding_task/scratch/compliance_use_case/sealed/key_corrections.jsonl`. Every `exact_text` and every operator source quote in that file was checked as a substring of the named revision and, where a `section_id` is set, of that section span. The sealed file does not contain these edits.

`P02`, `G03`, and `R02` already carry `adjudication_fix` = `2026-12-12 gemini adjudication: R6 Part 6.2 trigger is R5 plan completion only`. That matches curated `CIP-014-3 R6 Part 6.2` `verbatim_text` (`nerc_cip_requirements_v1.json` line 12946): the 90-day clock runs from completing the Requirement R5 security plan(s). No further change. PDF page 7 was not re-read in the extract that returned text.

| Row | Old | New | Quote |
| --- | --- | --- | --- |
| C03 | Expected conclusion is "consistent on the 90-day trigger and deadline" with no `COVERED` label. Must-include is "compare both trigger and required actions". The stored grade (`live_direct_uc_grade.jsonl`) is `correct=no` because `CONCLUSION: COVERED` was "not a valid conclusion matching the key", and calls the comparison superficial. | Part 3.1 aligns. `CONCLUSION: COVERED` matches when the answer states the shared trigger, the 90-day deadline, and the three actions. `CONFLICT` or `GAP` does not. Must-include names those three actions. Citing plan §7.2.1 is not unsupported. | Curated Part 3.1, and cip-008-6.pdf page 9: "No later than 90 calendar days after completion of a Cyber Security Incident response plan(s) test or actual Reportable Cyber Security Incident response" through "Notify each person or group with a defined role". Policy revision `64eeb6c8…` §3.5.3.1 uses that trigger and lists 3.1.1–3.1.3. Plan revision `805d6fe7…` §7.3.1–7.3.1.3 uses "ninety (90) calendar days" after a test or Reportable response, documents lessons or their absence, updates the plan, and notifies each defined role. The stored answer quotes both and ends `CONCLUSION: COVERED`. |
| R01 | Must-include requires "preserve the existing NDA safeguard". The stored grade treats "the existing NDA requirement is insufficient" as a must-not hit. The key's must-not list is only public release and a full redesign. | Keep §3.2.5 and add the public-disclosure limb. Saying the non-disclosure sentence alone does not satisfy Part 2.4 is correct. `CONCLUSION: GAP` matches when that change is stated. | cip-014-3.pdf page 4, extractor text: "protecting sensitive or confidential information made available to the unaffiliated third party verifier and to protect or exempt sensitive or confidential information developed pursuant to this Reliability Standard from public disclosure." Curated line 12318 has the same two limbs, with "non-disclosure" hyphenated. Procedure revision `e6e30a53…` §3.2.5: "LSPG shall protect sensitive or confidential information made available to the third-party verifier through the use of non-disclosure agreements and any other controls as deemed necessary by LSPG". That clause has no public-disclosure limb. The only "public disclosure" hits in the 25,705-character text are appendix quotations of the standard, pointed at Section 3.2.5 and Section 3.6.5. The stored answer states the add-the-limb change and does not recommend public release or a redesign. Its FOIA parenthetical is not in the packet or the standard, so it remains an unsupported claim under the new definition. |
| A01 | Medium "applies if categorized…", and the operator quotes are CIP-002 §3.4 "High (Control Centers criteria 1.1 – 1.4)" and "Medium (selected Control Centers criteria 2.11 – 2.13)". The stored grade is `partly` and calls Senior Manager Process and Policy quotes unsupported because they are not in the key. | High applies. Medium applies. Part 1.1 covers both. The question already states the classification. Operator quotes are policy §1.3's high and medium scope bullets. CIP-002 §3.4 is not required. | Curated line 3197 and cip-003-9.pdf page 4: "1.1. For its high impact and medium impact BES Cyber Systems, if any:". `applicable_systems` on that node is empty (line 3198). Policy revision `64eeb6c8…` §1.3: "High impact BES Cyber Systems and their associated Electronic Access Control and Monitoring Systems (EACMS)…" and "Medium impact BES Cyber Systems and their associated EACMS, PACS, and PCAs". The Senior Manager sentence the grade rejected is in revision `1d0e894d…` §2.2.1 and is in the CIP-003 packet. |
| A04 | The only operator quote is the same CIP-002 §3.4 medium Control Center criteria. The stored re-grade (`live_direct2_4_grade.jsonl`) is `correct=yes` and `unsupported_claims=true` because Account Management §5.1 "cannot be verified" / is not in the key. | Applicability conclusion unchanged. Operator quotes are Account Management Procedure v6 §5.1 and §3.5.3.1. | Curated lines 8879–8880 and cip-007-6.pdf page 25: medium impact BES Cyber Systems at Control Centers are in Part 5.7's Applicable Systems; medium impact systems outside Control Centers are not. Procedure revision `e7302489…` §5.1 contains "Medium Impact BCS at Control Centers and their associated CIP Cyber Assets" on the R5 Part 5.7 row, and §3.5.3.1 limits or alerts on unsuccessful authentication attempts "for applicable systems". That document is in the CIP-007 packet (`packet_and_key_docs` returned it). |
| G02 | The gap text is right, but `operator_quotes[0]` cites section 3.2 (`isection-1ca7cd62e9e39956b8e8`) for an R6 Part 6.4 row. The same words at §3.2.5 are the R2 Part 2.4 clause. | Keep the gap and the must-not against confusing R6 Part 6.4 with R2 Part 2.4. Point the quote at section 3.6 (`isection-2a6fc693617d8abbb0bd`). | Procedure revision `e6e30a53…` §3.6.5, inside the 3.6 span 13508–14958: the same non-disclosure sentence as §3.2.5, and no public-disclosure limb in the clause. Prior adjudication noted this section mix-up (`sealed/adjudication.md` in the portal-5 scratch, G02 note). |

Rows checked and not changed: the other 25 sealed tasks. The quote-in-section check on the sealed file found 0 operator quotes outside their `section_id` span. That check does not catch G02, because the §3.2.5 words really are inside section 3.2; the error is citing the R2 clause for an R6 row.

`A01`'s old CIP-002 quotes are true of revision `2eb40eb8…` §3.4. They answer how a Control Center is categorized. They do not answer whether Part 1.1 applies to a BES Cyber System the question already classifies. `_selected_ids` does not select a CIP-002 document for a CIP-003 ref (`requirement_reader.py` lines 31–53), so a key that requires those quotes makes the live packet miss by construction.

## Re-grade

The grade files do not record which model graded them. Run the command twice, once for each grader family. Do not use the answer model as both families.

```bash
WT=/Users/chris/projects/portal-5-compliance-instrument-20261212
SRC=/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case
SCRATCH=$WT/coding_task/scratch/compliance_instrument
mkdir -p "$SCRATCH"
python3 - << 'PY'
import json
from pathlib import Path
wt = Path("/Users/chris/projects/portal-5-compliance-instrument-20261212")
src = Path("/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case")
sealed = [json.loads(l) for l in (wt/"coding_task/scratch/compliance_use_case/sealed/use_case_eval.jsonl").read_text().splitlines()]
fixes = {json.loads(l)["id"]: json.loads(l) for l in (wt/"coding_task/scratch/compliance_use_case/sealed/key_corrections.jsonl").read_text().splitlines()}
out = []
for row in sealed:
    fix = fixes.get(row["id"])
    if fix:
        for field, change in fix["fields"].items():
            row[field] = change["new"]
    out.append(row)
overlay = wt/"coding_task/scratch/compliance_instrument/use_case_eval_overlaid.jsonl"
overlay.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in out))
assert not (wt/"coding_task/scratch/compliance_use_case/sealed/use_case_eval.jsonl").read_text().count("grading_notes")
answers = {json.loads(l)["id"]: json.loads(l) for l in (src/"live_direct_uc_answers.jsonl").read_text().splitlines()}
for line in (src/"live_direct2_uc_answers.jsonl").read_text().splitlines():
    row = json.loads(line)
    if row["id"] in {"A04", "W02", "W04", "C04"} and row.get("answer"):
        answers[row["id"]] = row
order = [json.loads(l)["id"] for l in (wt/"coding_task/scratch/compliance_use_case/sealed/use_case_eval.jsonl").read_text().splitlines()]
merged = wt/"coding_task/scratch/compliance_instrument/uc_answers_merged.jsonl"
merged.write_text("".join(json.dumps(answers[i], ensure_ascii=False)+"\n" for i in order))
print(overlay, merged, "answers", len(order))
PY
export BANK="$SCRATCH/use_case_eval_overlaid.jsonl"
export UC_STORE="$SCRATCH/gap_store_ro_copy.db"
# MODEL is one grader-family id. Repeat the next line for the second family.
python3 "$WT/coding_task/scratch/compliance_use_case/grader_cap_test.py" \
  grade_uc "$SCRATCH/regrade_${MODEL}.jsonl" \
  "$SCRATCH/uc_answers_merged.jsonl" \
  "$MODEL"
```

The script reads `PIPELINE_API_KEY` from `/Users/chris/projects/portal-5/.env` and posts to `http://localhost:9099/v1/chat/completions`. That is the orchestrator's call. A comparison against the unedited sealed bank is the same command with `BANK` set to `coding_task/scratch/compliance_use_case/sealed/use_case_eval.jsonl`.

What shows the schema held: no output row has `grade.correct=="yes"` and `grade.must_not_claim_violated==true`. On `A03`, `W04`, `W05`, `C05`, `P01`, `P02`, `P03`, `G03`, `G04`, `R02`, `R03`, `I02`, and `C01`, in-packet quotes are under `unsupported_rejected` with why `traceable to the packet or standard`, and both enforced flags are false when no quote remains. `A01` and `A04` do not keep `unsupported_claims=true` for a Senior Manager, Policy, or Account Management sentence that the corpus contains. `R01` does not keep a must-not hit whose `claim` is outside `must_not_claim`. `support_corpus_chars` is greater than the key-quote length.

What shows it did not hold: `correct=yes` beside `must_not_claim_violated=true`, or `unsupported_claims=true` for a quote whose `unsupported_rejected.why` is `traceable to the packet or standard`. A `grade_error` on a CIP-007 row means the prompt was refused; the support check never ran for that row.

`conclusion_matches_key` is still the grader model's judgment. The coercion rule does not flip a `no` to a `yes`. A `C03` or `R01` row that stays `no` after this key overlay is a model judgment of the new must-include text, not proof that the flags are inconsistent.

## Limits

Verified: the sealed and stored texts cited above, the PDF pages in the table, the offline `enforce_uc_grade` cases, and that the five corrections' quotes are substrings of the copied gap store. Not verified: a live two-family re-grade, and the pypdfium2 hyphen in "nondisclosure" on cip-014-3.pdf page 4 against the curated "non-disclosure". The curated node records `reconciliation: page text agrees verbatim` (line 12354).
