# Compliance extraction root cause

**Decision:** For this 30-task use-case set, retain the current document selector and remove the per-document `NONE` extraction gate when all selected current document text fits in the answer context. Send the selected documents, standard, and question to one answer call, with the existing requirement to quote source text and identify its document and section. The measured prompt-size estimate puts all 30 task packets below the declared 131,072-token window, but that is not a live fit proof. The orchestrator should verify actual input and applied context before treating this as confirmed. The reader currently selects current revisions by standard scope (plus the cyber security policy exception), sends each selected full text through a separate extract prompt, then answers from only the extracted passages (`portal/modules/compliance/core/requirement_reader.py:28-78,216-256`).

Do not add more prompt instructions as the first fix. A second prompt variant increased passage returns but dropped the overall use-case grade, and changed both the extraction and answer prompts at once, so it does not isolate a causal wording improvement. Preserve the selector: the two applicability cases A01 and A02 lack their deciding source in the selected documents, which a different presentation of those same selected documents cannot repair.

## Evidence and method

I read the 30-row baseline and alternate-run receipts and their grade files from `/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case/`: `live_base_uc.jsonl:1-30`, `live_auth_uc.jsonl:1-30`, `live_base_uc_grade.jsonl:1-30`, and `live_auth_uc_grade.jsonl:1-30`. The source rows wrap the reader output under `result.structuredContent`; counts below use each row's `call_receipts` and match rows to `sealed/use_case_eval.jsonl` by order and task id. I verified deciding operator quotations against the copied current document text after applying the repository's quotation normalization (`portal/platform/verbatim.py:14-68`). The corpus source is `sealed/adjudication.jsonl`; its summary records 30 tasks and the three key disagreements P02, G03, and R02 (`/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case/sealed/adjudication.md:1-17,26-36`).

The SQLite store was copied to `coding_task/scratch/extraction_root_astra/gap_store_ro.db` with its adjacent WAL/SHM files before inspection; the copied database was opened read-only. The source and copied database SHA-256 were both `a9013c5b1d984681d8360252a5c86bab87a969f254cffc265b72cab7c56ed71f`. The store snapshot had 69 scope rows, 239 current revisions, and 231 current texts. The deciding CIP-014 Physical Security Procedure used below is 25,705 characters.

## What separates `NONE` from passages

| Measure | Baseline build `62946af63` | Prompt variant `7b5cc8714` |
| --- | ---: | ---: |
| Tasks / extract calls | 30 / 191 | 30 / 191 |
| Final extract `NONE` | 155 (81.2%) | 138 (72.3%) |
| Final extract passages | 36 (18.8%) | 48 (25.1%) |
| Final extract length stops | 0 | 5 (2.6%) |
| Completion tokens on every `NONE` | 1 (155/155) | 1 (138/138) |
| Overall grade | 14 yes, 14 no, 1 partly, 1 error | 10 yes, 17 no, 3 partly, 0 errors |

Counts in the table are from the baseline/alternate receipts and their matching grade files cited above. The task brief summarizes the baseline procedure as passing on six tasks (`coding_task/generated/BRIEF_EXTRACTION_ROOT_ASTRA_20261212.md:16-17`); the current 30-row `live_base_uc.jsonl` instead records seven passage results and five `NONE` results for this same procedure across 12 task-document pairs. I use the receipt count here.

The baseline had one first-attempt length stop (A02); its 5,120-token retry returned a passage. Thus no final baseline extract miss was a length stop. The prompt variant made 11 extract attempts across six retried calls; five final length-stop task-doc calls exhausted both the 2,048- and 5,120-token attempts (A02, W02, W05, C02, C04). Its raw partial text is unavailable in the reader receipts, so it cannot establish whether those partials contained the deciding quotes.

Among 52 selected task-document pairs whose deciding operator quotation exists in the current document text, baseline returned `NONE` for 23 and passages for 29. Every one of those 23 `NONE` calls returned exactly one completion token and none returned a deciding quote. Of the 29 passage calls, 27 retained every deciding quote. In the prompt variant, 15 of 52 relevant pairs returned `NONE`, 33 returned passages, and four ended on a length stop; 30 of the 33 passage calls retained every deciding quote. These counts show that a passage, when returned, usually carried the needed evidence, while `NONE` was a high-impact exclusion decision.

Length and quote position do not separate the baseline outcomes. For relevant pairs, the source-document character length median was 25,705 for `NONE` versus 30,352 for passages; the respective ranges were 8,266–59,176 and 17,474–75,259. The deciding quote's location in the folded document text had median 52.5% for `NONE` (range 20.6–94.8%) and 56.2% for passages (range 17.4–94.9%). All deciding documents were below the reader's 300,000-character per-document input slice (`portal/modules/compliance/core/requirement_reader.py:224-228`).

The same 25,705-character CIP-014 procedure produced passages for seven tasks and `NONE` for five of its 12 tasks, with deciding quotes mostly around 44–56% of the document (`live_base_uc.jsonl:10-30`). By task type, relevant baseline pairs were mixed: whole-requirement assessment 11 `NONE` / 10 passages; cross-document consistency 4 / 7; insufficient evidence 3 / 0; partial coverage 0 / 6; substantive gap 3 / 1; recommendation 2 / 4; applicability 0 / 1 (`live_base_uc.jsonl:1-30`, joined to `sealed/use_case_eval.jsonl:1-30`). Neither source length, position, repeated exposure to the same document, nor task type explains the split by itself.

I also compared token-set overlap as a rough wording proxy: lowercase word sets of length at least three, after common stop words, with the fraction of deciding-quote words present in the request and standard quote. In the baseline, median request overlap was 10.5% for `NONE` and 12.5% for passages; median standard-text overlap was 41.7% and 48.0%. In the prompt variant, request overlap medians were 0% and 16.7%, while standard-text overlap was 45.5% and 45.2%. This untuned heuristic has no stable threshold and is not evidence that paraphrase is the sole cause.

The added title/purpose extraction instruction raised all-run passage calls by 12, while the use-case grade went from 14/30 to 10/30 and the bank grade from 27/30 to 25/30 (receipt/grade files named above; the brief records the two overall scores at `coding_task/generated/BRIEF_EXTRACTION_ROOT_ASTRA_20261212.md:19-21`). Since that variant changed the extract and answer prompts together, its score movement cannot be attributed to either prompt alone. It is still evidence against simply expanding the prompt as a reliable fix.

## Root causes

1. **Confirmed design failure: a model `NONE` becomes a hard evidence exclusion.** The extraction prompt asks for relevant passages or exactly `NONE` (`requirement_reader.py:15-18`). The reader then omits every `NONE` result from the final answer prompt and marks that document complete rather than incomplete (`requirement_reader.py:230-248,250-268`). In the baseline, 23 of 52 relevant task-document pairs were excluded this way; all 23 had a one-token `NONE`, not a transport error or generation cut-off. The reader's extraction call therefore serves as a fallible classifier and a hard gate before the answer model can see the evidence.

2. **Confirmed separate transport defect: length-stopped content is wiped.** `_finalize_answer` replaces any length-stopped content with an empty string (`portal/modules/compliance/core/reading_transport.py:398-428`). The transport still puts the original response message on `ChatResult.raw_message` (`reading_transport.py:104-128,659-728`), but `_call_attempt` records only the finalized `result.content`, token metadata, and terminal state (`requirement_reader.py:120-147`). `_call` also returns the second attempt's content unconditionally when it retries (`requirement_reader.py:150-162`). This loses usable partial extract text for the five final length stops in the alternate run. It is a real secondary defect, but it does not explain the baseline's 23 relevant `NONE` results: the baseline had zero final extract length stops.

3. **Unproven cause inside the model.** The reader receipt persists workspace, requested budget, finish/stop reason, token counts, elapsed time, and prompt characters, but not the `ChatResult`'s served model/backend, applied context, or correlation id (`requirement_reader.py:131-146`; `reading_transport.py:681-728`). The current workspace config declares a Qwen3.6 model hint and 131,072-token context (`config/portal.yaml:3354-3368`), while Pipeline routing can determine the served backend/model. The saved reader receipts do not prove what actually served these calls. I therefore cannot attribute one-token `NONE` decisions to a particular model, backend, or model context limit.

The evidence supports removing the hard extraction gate for these fitting packets. It does not establish one lexical cause for each model `NONE`, nor show that a bigger extraction budget would help: those `NONE` outputs were completed in one token. The extraction budget is 2,048 with a 2.5× retry only for length/empty responses; the final answer budget is 4,096 (`requirement_reader.py:150-162,228,250-256`).

## Smallest fix and measured cost

### For the measured 30-task set

Keep selection and current-revision lookup; when the full selected packet fits, pass each selected document's title and full text directly to the existing answer call and remove the per-document extract calls for that request. The current answer prompt already has a place for operator evidence and requires exact quotes with document and section (`requirement_reader.py:20-24,250-256`). This removes the false-negative `NONE` gate without adding another retrieval layer.

For context fit, the current `compliance-mapping` configuration declares 131,072 context tokens and a 24,576 prediction ceiling (`config/portal.yaml:3354-3368`); the reader requests a 4,096-token answer (`requirement_reader.py:250-256`). A linear fit to observed extract prompt characters and input tokens (`tokens ≈ -389.18 + 0.244802 × characters`) estimated direct-answer input at 1,347,498 prompt tokens summed over all 30 tasks, with a largest task packet of 115,286 estimated input tokens. Adding the 4,096 output request gives 119,382, about 11,690 below the declared window. This is an estimate from existing prompts, not actual tokenization of the direct prompt, and the reader receipt does not preserve applied context. Verify the actual token count/window on the live route before adopting it as a hard capacity rule. Pipeline's OpenAI-compatible request carries `max_tokens` but not `num_ctx`; its context handling is workspace-addressed (`portal/modules/compliance/core/transport_dialects.py:253-314,487-499,702-719`).

The baseline schedules 191 extract calls plus 30 answer calls (221 stage calls); direct answering reduces that to 30 calls, 191 fewer scheduled calls or 86.4%. The baseline actually made 222 HTTP attempts because one extract retried, so the same no-retry comparison is 192 fewer attempts. The baseline sent 1,357,301 prompt tokens across all stages and generated 38,623 completion tokens; extraction alone generated 16,985 completion tokens. The direct-prompt input estimate is about 0.7% below measured baseline prompt tokens, so input-token cost appears roughly flat while 16,985 extraction completion tokens disappear. Direct-answer completion tokens and any retry cost are unknown until the live measurement.

### For genuine length stops on any retained extraction fallback

Avoid changing global transport behavior. In the extraction caller, recover `result.raw_message["content"]` when the finalized result is length-stopped, and preserve a nonempty first-attempt partial if the retry yields no text. Send that partial as an explicitly incomplete passage and retain the incomplete marker. This is a local recovery path supported by the transport's existing raw message and by the reader's existing incomplete-passage representation (`reading_transport.py:426-428,663-728`; `requirement_reader.py:150-162,233-248`). It costs no extra call beyond the existing retry and does not turn a truncated quote into complete evidence.

## Live confirmation for the orchestrator

Run the same rows in the same order from `/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case/sealed/use_case_eval.jsonl`, with the candidate implementation and `store=False`, using one live MCP call per row:

```text
compliance_ask(question=row["request"], ref=row["ref"], store=False)
```

Save each returned `structuredContent`, the served Pipeline trace, applied context, and actual prompt token count. Compare against the existing baseline receipt and grade each of the 30 rows with the same answer-grade procedure. I found no repository CLI that accepts this arbitrary sealed JSONL: `scripts/compliance/ask_product_questions.py` takes configured standards and `--only` selectors rather than task JSONL (`scripts/compliance/ask_product_questions.py:250-258`). The call above is therefore the exact MCP interface to invoke; it is not a shell command or evidence that the change has been run.

The direct path should be judged on the baseline extraction-miss tasks W01, W02, C01, C02, G01, G02, G04, and R01: each has a selected deciding document whose baseline extract omitted its deciding quote and was graded `no`. Do not count unrelated failures as extraction wins: A01 and A02 have selection misses; W06 and C04 had the deciding quote in their passages but still failed at answer stage; I01's issue was explanation quality. I03 is already graded correct despite a `NONE`, so it is a useful guard against unnecessary changes.

At minimum, protect the 11 undisputed baseline `yes` answers A03, A04, W04, W05, C03, C05, P01, P03, R03, I02, and I03, plus R04's baseline `partly` result. Keep A01 ungraded because its baseline grading receipt is a JSON parse error. Report P02, G03, and R02 separately: the adjudication record marks those keys disputed and says their expected trigger needs correction (`sealed/adjudication.md:26-36`). The overall score should be presented with per-task deltas and these grading caveats, not as a single unqualified pass rate.

## Limits

- No candidate code or live run was made in this research task. The direct-read fit and expected recovery are reasoned from saved receipts, not live confirmation.
- The 131,072 context number is configured, not proven to be the applied context for these saved calls. Record actual served model/backend and applied window on the next live measurement.
- The prompt-token regression and lexical overlap are exploratory estimates; neither demonstrates exact tokenizer fit or causality.
- The alternate prompt run changed two prompts together, so its 14-to-10 grade drop does not identify which prompt change caused each regression.
- The three disputed adjudication rows and the A01 grading error limit how strongly to interpret aggregate correctness.
