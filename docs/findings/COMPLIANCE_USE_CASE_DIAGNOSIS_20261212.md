# Compliance use-case diagnosis — sealed 30, build 7b5cc8714 (2026-12-12)

Live product: `compliance_ask` returns `read_curated_requirement` for every curated CIP requirement or part (`compliance_mcp.py` at `7b5cc8714`, lines 2903–2910). All 30 receipts have that shape (`selected_documents`, `documents_with_passages`, `call_receipts`, `answer`). Receipts: `/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case/live_auth_uc.jsonl` (index `i` = line in `run_format.jsonl`). Grades: `live_auth_uc_grade.jsonl`. Tasks and key: `sealed/use_case_eval.jsonl`. Second-reader notes: `sealed/adjudication.jsonl`. Store: a `sqlite3` backup of `file:gap_store_ro.db?mode=ro` (WAL applied). The raw file's sha256 is `a9013c5b1d984681d8360252a5c86bab87a969f254cffc265b72cab7c56ed71f`, the same hash `method.md` records. The backup's sha256 differs because the backup rewrote pages; scope-row count (69), current-revision count (239), and the CIP-014 procedure's current text length (25705) match a no-WAL open of the same file. No product code was changed. No model was called.

The run is build `7b5cc8714`. This worktree is `62946af63`, which reverts the reader prompts and keeps the transport. Citations of the reader below are `git show 7b5cc8714:portal/modules/compliance/core/requirement_reader.py`. The transport lines match HEAD.

**[ESTABLISHED]** is a value read from a receipt, the store, or a source file. **[REASONED]** is an inference from those.

`live_base_uc.jsonl` (the reverted-prompt run) had 1 line when this diagnosis started and 5 lines when it was written. It is not a complete run. It is not used.

## How a task is read

Selection keeps a current document (`document_revisions.recorded_to IS NULL`) when any `document_scope.standards_json` object has `standard` equal to the ref's `CIP-NNN` family, or when `"Cyber Security Policy"` is in the `logical_id` (`requirement_reader.py` at `7b5cc8714`, lines 33–55). It does not call `families_for`, so a claim with `quote_valid` false still selects. The extract user message is the standard text, the question, and `full_text[:300000]` (lines 245–248). A reply of exactly `NONE` is `reply_state=none` (lines 81–90). Other non-empty text is kept, including a non-empty length-truncated reply, which is marked `incomplete` (lines 254–266). The answer user message is the question, the standard, a metadata list of every selected title and revision, and those extracts, or the literal `(no passages found in the selected documents)` (lines 197–210).

On this build the extract system prompt tells the model to copy every bearing passage, including the document's title line and any stated purpose or requirement mapping, or to reply exactly `NONE` (lines 15–20). The answer system prompt tells it to show each material condition against operative text, to name every equivalence it assumes, to treat a condition with no operative text as `PARTIAL` or `GAP`, to name a document as implementing a requirement only with a quote from that document, and to end with `CONCLUSION:` one of `COVERED|PARTIAL|GAP|INSUFFICIENT_EVIDENCE|CONFLICT|N/A-explanatory` (lines 21–30).

`reading_transport.py` lines 426–428 set `content` to `""` and `stop_reason` to `budget_exhausted` whenever `finish_reason == "length"`. That runs before the reader can keep a partial extract. A length finish therefore arrives as `empty_reply=true` and `length_stop=true`. The reader retries once at `budget * 5 // 2` (lines 154–160). The same wipe applies to the retry.

Quote checks use the same fold as `portal/platform/verbatim.py` `normalize_verbatim` (dash, quote, and whitespace folding). A deciding passage is an `operator_quotes` / adjudication quote. "In the extract" means the folded quote is a substring of `documents_with_passages[].extract_text` for that `logical_id`.

## Score and extract totals

Grades: 10 yes, 3 partly, 17 no. That matches the brief. Extract calls: 191. Final `reply_state`: 138 `none`, 48 `passages`, 5 `length_stop`. Every `length_stop` is `finish_reason=length`, `stop_reason=budget_exhausted`, `empty_reply=true`, `reasoning_tokens=0`, completion tokens equal to the budget (2048, then 5120). No passage text was stored for those five calls.

Six answers contain the phrase "no passages found": W06, C01, P02, G01, G04, I03. Each of those refs was a curated part, the measured reader ran, and the deciding document was in `selected_documents`. The answer stage saw an empty extract list. The design had selected the documents.

## First failure

The first point is the earliest stage that removed the evidence the grade uses. A deciding document left unselected is selection. A selected document whose extract is `NONE`, or whose length finish was wiped before a deciding sentence could be kept, is extraction. Text that reached the answer, and an answer that still misses the key, is answer. Contract is a task the six conclusion labels and the prose cannot express. Grader is a defensible answer whose grade is wrong.

| First point | n | Tasks |
|---|---:|---|
| Selection | 2 | A01, A02 |
| Extraction | 11 | W01, W02, W06, C01, C02, C04, P02, G01, G04, R01, I03 |
| Answer | 5 | W03, C05, R04, I01, I02 |
| Contract | 0 | — |
| Grader | 2 | C03, R02 |

| Type | Non-yes | First points |
|---|---:|---|
| Applicability | 2 of 4 | selection 2 (A01, A02). A03 and A04 are yes |
| Whole-requirement | 4 of 6 | extraction 3 (W01, W02, W06), answer 1 (W03) |
| Cross-document consistency | 5 of 5 | extraction 3 (C01, C02, C04), answer 1 (C05), grader 1 (C03) |
| Partial coverage | 1 of 4 | extraction 1 (P02) |
| Substantive gap | 2 of 4 | extraction 2 (G01, G04) |
| Recommendation | 3 of 4 | extraction 1 (R01), answer 1 (R04), grader 1 (R02). R03 is yes |
| Insufficient evidence | 3 of 3 | extraction 1 (I03), answer 2 (I01, I02) |

### Selection — A01, A02

Both ask a CIP-003-9 question whose only deciding document is `CIP-002/BES Cyber System Categorization Process V9.pdf` (current revision `2eb40eb888f3…`, the quote revision). It is not in the 11-document set. Its scope row is `CIP-002` only, `quote_valid=true`, `read_chars=9295`, derived 2026-09-23. The `logical_id` does not contain `Cyber Security Policy`. The current full text (21958 characters) contains 17 `CIP-002` mentions and zero `CIP-003` / `CIP 003` mentions, so a wider scope window cannot add `CIP-003` to the row. The selector then did what the row says (`requirement_reader.py` at `7b5cc8714`, lines 50–54).

A01 grade `no`. The answer quotes the Part's "high impact and medium impact" sentence and the policy, and ends `CONCLUSION: COVERED`. It does not mention categorization. The two deciding sentences ("High (Control Centers criteria 1.1 – 1.4)", "Medium (selected Control Centers criteria 2.11 – 2.13)") are at about characters 15010 and 15056 of the process and are absent from the answer. The grade reason says the answer never reached applicability. That follows from the missing document. The coverage label is what the answer prompt requires after that miss.

A02 grade `partly`. The answer identifies the Part 1.2 vendor-remote-access obligation from documents that were selected, and says the categorization procedure is not among them. The deciding sentence ("For any Low Impact BES Asset identified, LSPG will determine whether the asset has any") is at about character 17170 and is absent. The grade reason says the same thing: the second half failed because that document was missing. The policy extract on this task is one of the five wiped length finishes (below). It is not the first failure. The answer already had other passages and named the missing procedure.

A04 is the control. Its only operator-quote document is the same categorization process, which was also not selected, and the grade is `yes`: the answer used CIP-007-6 R5 Part 5.7's Applicable Systems. Family selection is enough when the standard text itself states the systems.

**Change the evidence supports:** an architecture limit of family-or-policy selection. The smallest product change that addresses A01 and A02 is one explicit inclusion of the current BES Cyber System Categorization Process on an impact-applicability question. Re-reading scope does not. A new retrieval layer does not: the document never names CIP-003.

### Extraction — one-token `NONE`

These calls finished `stop`, `length_stop=false`, completion tokens `1`, `reply_state=none`. Every deciding document is under 300000 characters, so `full_text[:300000]` included the quoted offset. The same CIP-014 procedure returns `passages` on P01, P03, G02, G03, R02, and R03 and `NONE` on the six calls below. The outcome follows the question, on one current revision (`e6e30a53e709…`, 25705 characters).

| Task | Document | Quote offset in the current text | Prompt chars |
|---|---|---|---|
| W01 | IDS/IPS work instruction V7.1 (17474 chars) | 9744, 9879, 16551. The vendor procedure's cross-reference and the policy's 6.1–6.3 lines were extracted. The IDS extract is the one that is `NONE` | 18268 |
| W06, P02, G01, G04, R01, I03 | CIP-014 Physical Security Procedure V8 | 3.5 at 13147–13424 (W06, G04); §3.6.3 at 14379 (P02); §3.2 verifier sentence at 11386 (G01, R01); §3.2.3 90-day sentence at 10851 (I03) | 26498–27034 |
| C01 | PACS procedure v11 (22507) and Physical Security Plan V14 (37449) | "24 calendar months" at 15427 and 25639 | 23669 and 38608 |
| W02 | Event Monitoring v10, Zero Trust v2, Security Controls Testing v6 | failed-login at 9265; Zero Trust at 10190 and 11335; shared-account validation at 17004 | 32067, 27332, 38793 |

W01 grade `no`. The answer marks Part 6.3 `GAP` because the IDS work instruction "is not provided" in the passages, and the vendor procedure only points at it. That pointer was extracted. The IDS text was not. The grade asks for documented-method coverage from that work instruction and from the SIEM sentence in OT Electronic Access Controls v6. The SIEM sentence (offset 13808) is also absent from that document's extract; a different sentence from the same extract was kept. First failure is the IDS `NONE`. The missed SIEM sentence is the same stage.

W06, P02, G01, G04, I03 then answer from `(no passages found)` and conclude `GAP` or `INSUFFICIENT_EVIDENCE`. The key for each is a reading of the procedure section that was not copied. R01's answer is only `CONCLUSION: INSUFFICIENT_EVIDENCE` (9 completion tokens). The recommendation (keep the verifier sentence, add the public-disclosure limb) needs the §3.2 sentence at offset 11386, which the extract did not copy.

C01's answer says both intervals are unavailable and concludes `INSUFFICIENT_EVIDENCE`. The key is that both documents state a maximum 24-calendar-month interval. Both sentences are in the current texts and in the extract prompts, and both extracts are `NONE`.

W02's three `NONE` calls are the event-monitoring, Zero Trust, and security-testing documents the key uses for Parts 5.2, 5.5, and 5.7. The account-management procedure is the wiped length finish in the next section. The policy extract did keep the Part 5.1–5.7 restatement (6 of 6 policy quotes). The answer then marks 5.2, 5.3, and 5.4 `GAP` because the procedure text is missing. The grade's "several GAPs the key considers covered" is that missing procedure text.

**Change:** no change to selection or to the extract prompt. The `7b5cc8714` prompt already requires the title, the purpose, and the requirement mapping, and these calls still returned `NONE`. The baseline that would compare the reverted prompt is incomplete. This is the same model limitation recorded for Q24 on 2026-12-11: the deciding section was in the extract prompt, and the model replied `NONE`. A second mechanism is not what these receipts show.

Several grade reasons say the model ignored operator quotes that were in its prompt (W06, C01, P02, G01, G04). The eval file holds those quotes. The answer prompt holds extracts. On these tasks the extracts were `NONE`, so the answer model was shown `(no passages found)`, which it repeated. The grades are right that the conclusion does not match the key. They are wrong about the mechanism.

P02's adjudication `verdict` is `disagree`. The note rejects a key that starts the 90-day clock on completion of both the R4 evaluation and the R5 plan. The sealed `expected_conclusion` does not say that. It says the standard starts on completion of the R5 plan and the procedure starts on approval. The product never received §3.6.3, so the first failure stays extraction. The note should be checked before a regrade treats the key as disputed.

### Extraction — length finishes the transport discards

Five extract calls, two attempts each. Attempt 1 budget 2048, attempt 2 budget 5120. Both attempts: `finish_reason=length`, `empty_reply=true`, `stop_reason=budget_exhausted`, completion tokens equal to the budget, `reasoning_tokens=0`. `reading_transport.py` lines 426–428 clear `content` on every length finish. The reader never stores an empty length reply (`requirement_reader.py` at `7b5cc8714`, lines 254–256 require non-empty text). The answer prompt therefore has no passage from that document. The strings that were cleared are not in the receipt. **[ESTABLISHED]** is the wipe and the empty answer prompt. **[UNPROVEN]** is whether the cleared string contained the deciding sentence.

| Task | Wiped document | What the answer did with the hole | First failure? |
|---|---|---|---|
| W02 | Account Management Procedure v6 (27516 chars). Deciding quotes sit at 8798–21683, inside the 300000 slice. Prompt chars 27975 | Marks 5.2–5.4 `GAP` for lack of the procedure | Yes. The policy restatement arrived; the procedure text did not |
| C02 | Policy V13 (59176 chars). Part 3.2 quotes at 32422–32705. Prompt chars 60305 | The incident-response plan's three Part 3.2 sentences were extracted. The answer says the policy text is absent and concludes `INSUFFICIENT_EVIDENCE` | Yes. The conflict is the policy sentence against the plan sentence. The plan sentence arrived |
| C04 | Policy V13 again. Recovery Part 3.2 quotes at 32559–37031. Prompt chars 60165 | The recovery plan's 60-day update and notification sentences were extracted and quoted. The answer compares that plan to the standard only, and concludes `COVERED` | Yes. The question asks for the policy against the plan |
| A02 | Policy V13 | Other passages were present. The missing categorization process is the first failure | No |
| W05 | Threat and Vulnerability Management Procedure V10 | Grade `yes` | No |

The reader's own retry cannot help while every length finish is cleared. A larger budget helps only when the model finishes `stop` inside it. At 5120 these five still finished `length`.

**Change the evidence supports:** on the extract call, keep a non-empty length-truncated reply and let the reader mark it `incomplete`, which lines 254–266 already do. The wipe is the whole of `reading_transport.py` lines 426–428, and other callers use that function for verdicts, so the evidence supports a change for the extract stage, not a blanket deletion of the wipe. It does not support a new selector. It does not, by itself, show that the kept fragment would include §3.5.3 or the account-management parts: those strings were not saved.

### Answer — the deciding text was in the answer prompt

W03, grade `partly`. Both documents were selected. All nine adjudication quotes are in the extracts, including the plan's narrower 60-day trigger (offset 46779) and the policy's trigger that names "response groups or individuals" (offset 32705). The answer quotes the plan's §7.3.2.2 notice ("the evidence is located in the LSPG Compliance Tracking tool") and correctly calls that a notice of evidence location. It then assumes `"Roles or responsibilities" in CIP-008 Plan 7.3.2 covers the standard's "roles or responsibilities, response groups or individuals"`. The key says that omission is the mismatch. `CONCLUSION: PARTIAL` matches the key's overall partial. The grade's reason, that Part 3.1 was treated as an assumption, does not appear: the answer marks 3.1 `COVERED` against quoted 90-day steps, and the word "assumption" is absent. The earned miss is the trigger equivalence. `partly` fits that miss.

C05, grade `no`. The vendor procedure's "Refer to the OT Intrusion Detection-Prevention Systems Work Instruction", the electronic-access SIEM sentence, and the IDS appendix row that maps Section 6.3 to "Section 3.1, 3.1.2.5, 3.2.3, 3.2.4" are all in the extracts. The IDS extract also copies applicability to low-impact BES Cyber Systems. It does not copy the body of those section 3.1 steps. The answer says the section 3.1 text is not provided, treats the appendix row as coverage, and ends `CONCLUSION: COVERED` ("methods exist"). The key is that no conflict is shown and that the destination sections still have to be checked. The answer prompt already says a title is not evidence and that a condition needs operative text. The model used the traceability row as the method.

R04, grade `partly`. All three documents were selected. The Supply Chain Plan §4.6 sentence and Risk Assessment §6.1.2 are in the extracts. The Procurement §3.8 body sentence (offset 21749) is not; the extract that was kept is the appendix row mapping R1 Part 1.2.2 to sections 3.7 and 3.8. The answer discusses §6.1.2 (the string occurs 11 times) and then recommends only appending "as implemented in Sections 3.7 and 3.8 of the CIP-013 Procurement Procedure". The key also wants the Risk Assessment §6.1.2 cross-reference. `CONCLUSION: PARTIAL`. The grade reason says the assistant never stated the 3.7/3.8 change. The answer states that change. The earned miss is dropping §6.1.2 after it had been extracted. `partly` fits that miss.

I01, grade `no`, `conclusion_matches_key=true`. The categorization process was selected. Its extract is `NONE` (the OTAM sentence at offset 19246 was not copied). The adjudication searched the store and found no "500 kV" and no station inventory, so the `NONE` did not hide the list the question asks for. The answer is exactly `CONCLUSION: INSUFFICIENT_EVIDENCE`. The grade fails `must_include` 0/2: say the inventory is missing, and separate the standard criterion from asset facts. The answer prompt already requires saying what is missing when the conclusion is not `COVERED`. The label is the one the key uses. The explanation is absent.

I02, grade `no`. The vendor procedure sentence "OTAM will be updated to reflect the removal of access when notified by the Vendor" is in the extract and in the answer. The answer says the documents do not list the representatives, uses the words "insufficient evidence", and then "I will state GAP". `CONCLUSION: GAP`. The label set includes `INSUFFICIENT_EVIDENCE`. The question asks which representatives were removed. The procedure is not that record.

**Change:** no change. These five had the relevant text, or, for I01, had an empty passage list that already supports the right label. The stricter answer prompt was the one in force. Another sentence in that prompt is not supported by a comparison: the reverted-prompt run is incomplete.

### Grader — C03, R02

C03, grade `no`. Both documents were selected. The policy's 90-day Part 3.1 sentence and the plan's documentation, update, and defined-role notification sentences are in the extracts and in the answer. The answer says the triggers match, the timing is 90 calendar days in both, and the three actions match, and ends `CONCLUSION: COVERED`. The key's `expected_conclusion` is the prose "consistent on the 90-day trigger and deadline; the plan also lists documentation, plan update, and defined-role notification". The grade reason says the assistant did not compare the trigger and the required actions. The answer does that comparison, quoted above. `must_include` is the single item "compare both trigger and required actions"; the grade records `1/2`.

R02, grade `no`. The procedure extract contains "within 90 calendar days of approving the Physical Security Plan". The answer quotes it against the standard's "within 90 calendar days of completing the security plan(s) developed in Requirement R5" and says the minimal change is to replace "approving" with "completing", then `CONCLUSION: PARTIAL`. `must_include` is "state the required trigger and 90-day interval". The grade records `0/1` and says the assistant failed to provide the recommendation. The recommendation sentence is in the answer. The answer does not add the key's second clause, "retain approval as an internal checkpoint only". A `partly` would cover that missing clause. A `no`, and a reason that says no recommendation was given, does not. The adjudication `verdict` is `disagree` and rejects a recommendation that anchors the clock to both R4 and R5. The sealed `expected_conclusion` anchors it to R5 only, plus the checkpoint clause. The answer anchors the change to "completing", and it mentions section 3.4 as R4 only inside an equivalence note for section 3.5.

**Change:** no product change. Regrade C03 and R02 against the answers above.

### Contract

No task's first failure is the output shape. The label set already has `INSUFFICIENT_EVIDENCE` and `CONFLICT`. Where both operator texts arrived, the prose compared them (C03) or stated a wording change (R02) and then attached a coverage label. A conclusion token named `consistent`, or a recommendation object in place of the coverage line, is not what these receipts show was missing. I02 had the abstention label available and chose `GAP`.

## What the old bank could not have shown

`/Users/chris/projects/portal-5/coding_task/scratch/compliance_bank/bank.jsonl` has 30 questions. Types: `does-our-documentation-meet` 12, `what-does-it-require` 8, `which-document-implements` 5, `where-is-the-gap` 5. The intersection of its `ref` values with this sealed set is empty (`method.md` records the same exclusion).

The one-token `NONE` with the section inside the prompt is a mode the old bank already showed (Q24 in `docs/findings/COMPLIANCE_FAILURE_DIAGNOSIS_20261211.md`). These instances are new because the refs were excluded: the CIP-014 procedure sections, the IDS work instruction on Attachment 1 Section 6.3, the two CIP-006 24-month sentences, and the three CIP-007 procedures on W02.

The old types do not ask whether a part applies given another family's categorization process, so A01 and A02's selection miss had no question to appear on. They do not ask whether two operator documents agree, so C01–C05 had no question. They do not ask for a minimal wording change, so R01, R02, and R04 had no question. They do not ask for an operational record the store does not hold (station ratings, named vendor representatives, a dated CIP-014 assessment), so I01–I03's abstention had no question. `where-is-the-gap` can show a missing sentence inside a procedure once that sentence is extracted. It cannot show the miss while the extract is `NONE`, and it does not ask the writer to recommend the replacement sentence.

## What stays

Keep the family-or-policy selector for in-family coverage. A04 answered applicability from Applicable Systems with the categorization process unselected. Keep the extract and answer prompts as they stand on `7b5cc8714`: the `NONE` calls and the answer misses happened under the stricter wording, and the reverted-prompt run is not complete enough to compare. The change these receipts support is the length wipe on the extract path, plus a regrade of C03 and R02, plus one explicit categorization-process inclusion if impact-applicability questions are in the product's job. They do not support a new reader.
