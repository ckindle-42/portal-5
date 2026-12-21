# Compliance model fit — the eight interpretation misses (2026-12-12)

**Decision.** Keep the direct-read path and the Qwen3.6-35B-A3B seat. Remove the `_ANSWER_SYSTEM` rewrite from the candidate set: it was run live and did not fix these misses. Do not add a second model pass. Two arms remain besides the think-on run the orchestrator already owns, in this order: (1) the same model at its instruct-card sampling, think off; (2) Qwen4-35B-A3B at its non-thinking card, only if arm 1 fails the slice and only after think-on has released the machine. A tie or a void keeps Qwen3.6 (`docs/MODEL_SEAT_PROCESS.md` rule 9).

## What is already decided

The eight rows are the ones where every deciding document was in the direct packet (`docs/research/COMPLIANCE_MISSES_ROOT_CAUSE_20261212.md` §2): `W01`, `W03`, `W06`, `C02`, `C04`, `P04`, `R04`, bank `Q29`. The reader is one call, `think=False`, `temperature=0.0` (`portal/modules/compliance/core/requirement_reader.py:23-28`, `:105-106`). The seat is `compliance-mapping`, `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k`, `context_limit: 131072`, workspace `think: false`, workspace sampling temperature 1.0 / top_p 0.95 / top_k 64 / repeat_penalty 1.1 (`config/portal.yaml:3354-3377`).

On the pipeline path the reader's `reasoning_effort` is stripped, so workspace `think` is what the call actually uses (`portal/modules/compliance/core/transport_dialects.py:543-550`). Temperature and presence are sent on the request and win by `setdefault` (`portal/platform/inference/router/validation.py:658-659`, `:747-755`). Top-k and repeat penalty are not on that request, so the workspace's 64 and 1.1 fill in. A portal.yaml-only temperature edit does not change this reader. A workspace `think: true` does.

The rewrite that added analytical rules to `_ANSWER_SYSTEM` is `live_prompt_uc_grade.jsonl` (30 rows, graded the same way as `live_direct_uc_grade.jsonl`). Yes-count moved 18 → 14. The seven use-case interpretation misses stayed `no`. Four direct `yes` rows became `no` (`C05`, `P03`, `R02`, `R03`). `P02` went `yes` → `partly`. `C03` went `no` → `yes`. Final lines on the seven: `W01`/`W03`/`W06` still `COVERED`, `C02` `INSUFFICIENT_EVIDENCE`, `C04` `CONSISTENT`, `P04` `COVERED`, `R04` `CONSISTENT` (`live_prompt_uc_answers.jsonl`). That arm is closed.

## 1. What each of the eight needed

Classified from the direct answers (`live_direct_uc_answers.jsonl`, `live_direct2_uc_answers.jsonl` for `C04`, `live_direct_answers.jsonl` for `Q29`) and the root-cause quotes. A row can need more than one.

| Row | Final line | Needs | What the answer did |
| --- | --- | --- | --- |
| `W01` | `COVERED` | Element coverage of Parts 6.1–6.3; policy text versus execution evidence; compare the cross-referenced procedures with the IDS work instruction | Marked each part covered from bare cross-references. Did not separate a documented method from a deployed path or an event record. |
| `W03` | `COVERED` | Compare policy and plan; find the contradiction | Quoted both the wider trigger and the narrower one, and the two different notification targets, then wrote that they fully cover. |
| `W06` | `COVERED` | Element coverage of the five verbs; policy versus a site plan; hold the gap once seen | Quoted §3.5.3, said the verbs are not listed, then treated the traceability appendix as coverage. |
| `C02` | `PARTIAL` | Compare policy and plan; find the contradiction; hold it | Named both mismatches, then excused them and did not conclude `CONFLICT`. |
| `C04` | `COVERED` (regrade; the first reply was a prompt-injection refusal) | Compare policy and procedure on one verb | Quoted the procedure's "will impact", omitted the policy's "could impact", and called them identical. |
| `P04` | `PARTIAL` | Policy versus performance evidence; do not invent a duty | Quoted the three procedures, added an internal vendor-coordination workflow the standard does not require, and did not name the missing incident records. |
| `R04` | `COVERED` | Hold the recommendation | Twice wrote the right Section 4.6 edit, then reversed to `COVERED` in the same completion (2,177 completion tokens). |
| `Q29` | `GAP` | Read the conditional literally; hold the decision | Reached "prohibition means the 'if any' set is empty, so covered", then reversed to `GAP` (2,225 completion tokens). |

`P04`'s invented workflow is the same family as "read the conditional literally": both are failures to stay inside the standard's actual words. No eighth type is required.

## 2. Which served models have evidence for those types

Fit means a served window of at least 131,072 and a weight set that already runs on this M4 Pro 64 GB host. The reader's largest slice packet is `W01` at 74,616 prompt tokens; the seat contract is 131,072 because a full direct packet has been measured near 101k (`COMPLIANCE_MISSES_ROOT_CAUSE_20261212.md`, `W02`).

| Model | Fits | Evidence on these reasoning types | Thinking |
| --- | --- | --- | --- |
| **Qwen3.6-35B-A3B** UD-MLX-4bit, Ollama ctx128k. ~21.2 GiB. Current seat. | Yes. `config/backends.yaml:44-45`; memory in `docs/findings/READING_SEAT_CANDIDATES_20261127.md` table. | The only positive compliance-reading result: 14/18 vs Gemma 12/18, 0 altered words, ~232 s per ~100k-token turn (`config/portal.yaml:3209-3212`, `docs/MODEL_SEAT_PROCESS.md:41`). That win is verbatim fidelity, which is the skill `C04` needs. On the six-case instrument, with reasoning off, Qwen3.6 **fails `choice` and `no_operator_side` and passes the other four** (`docs/SPLASH_PREFIX_FANOUT_BAKEOFF_V1.md:153-164`). `choice` is an "and"-joined narrowing of a permitted set. `no_operator_side` is a policy that repeats the standard cited as proof of implementation. Gemma 4 and Qwen3.8 failed those same two (`config/portal.yaml:3202-3208`). So the measured local readers do not tell policy from execution, and do not hold a narrowed choice. No row measures element-by-element part coverage, a policy-versus-plan contradiction of the `W03`/`C02` kind, an "if any" prohibition, or a model that states the right conclusion and then reverses it. | No compliance measurement that thinking fixes those six. The alignment-packet confound (four think settings, one answer, `true` up to 13× slower) is recorded at `portal/modules/compliance/core/reading_transport.py:57-69`; the report file it names is not in this worktree, and the comment does not name the model. The reading-site measurement is Qwen3.8, not Qwen3.6: think low/medium returned an empty answer (`reading_transport.py:77-89`). Qwen3.6's own card is "thinking on by default" (`config/model_card_expectations.yaml:154-164`). Whether thinking helps **this** call site is the run already in flight, and it is unproven here. |
| **Gemma 4 26B-A4B** ctx128k / t0p0. Holds a 124.7k-token operator set (oMLX 211 s, 59% memory free; Ollama 17.3 GB) (`config/MODEL_CATALOG.md:2444`). | Yes. | Worse, not better. Both plain and QAT overstate coverage on four real questions (`docs/MODEL_SEAT_PROCESS.md:40`). Same two six-case failures as Qwen3.6. Deterministic word garbles on `parent` and `interval` in 3/3 runs (`config/portal.yaml:3210-3212`), which is the wrong direction for `C04`. | Non-thinking card. No think-on compliance result. |
| **Qwen3.8-27B** at 128k. | No. The ctx128k tag is retired. A ~100k prefill took 1,100 s and missed the 900 s turn budget (`docs/findings/READING_QWEN38_VOID_20261127.md:7-16`). Served tags are 32k and 96k. | Same `choice` / `no_operator_side` failures. Not a candidate. | Think-on emptied the reading answer under the old shared budget. The transport now separates the allowance (`reading_transport.py:159-172`); that does not create a positive result. |
| **Qwen4-35B-A3B-oQ4e-mtp**. oMLX window 262,144, 20.9 GiB with the n-gram table on SSD (`config/backends.yaml:920-941`). Ollama fallback `qwen4:35b-a3b-q4_K_M-ctx128k` was cut to 131,072 so it fits 64 GB beside the stack (`config/backends.yaml:347-351`). | Yes, on oMLX. The GGUF fallback meets 131,072 and no more. | **No evidence** for element coverage, policy versus execution, literal conditionals, multi-document comparison, contradiction, or decision stability. Seated evidence is the security hunt: long thinking traces, ungrounded step votes, one intrusion split across cases (`docs/research/DESIGN_BLEND_CARBON_20261208.md`). That is a different task and it is not a recommendation. Vendor coding scores are not these types. | Card has `off` / `low` / `high` / `xhigh` (`config/model_card_expectations.yaml:213-232`). No measured compliance answer at any of them. |
| **Inkling 2 Mini** oQ4e, served 262,144, ~16.5 GiB. A 183k-token document: three long-range answers correct (`config/backends.yaml:894-915`). | Yes. | **No evidence** on the six judgment types. The card says knowledge-intensive work does not improve with more loops (`docs/findings/READING_SEAT_CANDIDATES_20261127.md` table). Minimum `reasoning_effort` does not turn reasoning off (`config/model_card_expectations.yaml:267`). | Not a clean think-off arm. |
| **Laguna-XS-2.1** ctx128k, ~20 GB (`config/MODEL_CATALOG.md:2016-2028`). **Hauhaucs / Gemma-heretic / Ornith** ctx256k. | Window yes. | **No evidence** on these types. Coding and abliterated seats. Not arms. | Not measured here. |
| **Granite 4.1 30B** MLX. | No. Empty output at 85k and HTTP 400 at 132k (`config/backends.yaml:942-946`). The Ollama tag is 98,304. | Not eligible. | The model has no thinking mode (`config/model_card_expectations.yaml:246-253`). |

Gemma QAT ctx128k is registered (`config/backends.yaml:154`) and the catalog says that Ollama tag had not been created or run (`config/MODEL_CATALOG.md` QAT ctx128k entry). It is not an arm: the plain-versus-QAT reading question already closed as a tie that overstates coverage.

## 3. Task decomposition

Do not add an element-by-element model pass in front of the conclusion.

The nearest measured versions already failed. The analytical prompt told this same model to compare, to separate policy from records, and to answer once; all seven use-case misses stayed wrong and four good rows broke (section above). The existing two-step path, `_read_extract`, is what dropped the deciding text on `W02` (`COMPLIANCE_MISSES_ROOT_CAUSE_20261212.md` §2). A second full-packet call doubles a prefill that is already ~232 s at 100k tokens (`docs/MODEL_SEAT_PROCESS.md:41`) on every row, including the 18 that are already yes. A model change is one prefill per row and can be stopped at the 14-row slice.

Deterministic echo and narrowing checks are a different design. They are not this experiment, and they have no live result on these eight rows.

## 4. The two arms

Think-on stays the orchestrator's arm. Read it against this fact: if it only sets `compliance-mapping` `think: true`, the reader still sends temperature 0.0 and presence_penalty 0.0, and top_k 64 / repeat_penalty 1.1 still come from the workspace. The Qwen3.6 thinking card is temperature 1.0, top_p 0.95, top_k 20, presence_penalty 1.5, repeat_penalty 1.0 (`config/model_card_expectations.yaml:161`). A null at temperature 0 does not retire the thinking card. `live_think14.jsonl` in the operator scratch is eight ungraded MCP envelopes, not a result, and it is not used here.

Do not start either arm while that run holds the GPU.

**Arm 1 — card sampling, same weights, think off.** One variable: sampling. Workspace `think` stays false. The request must carry the instruct card, because anything left off the request is replaced by the mapping seat's gemma-era top_k 64 and repeat 1.1:

- temperature 0.7, top_p 0.8, top_k 20, min_p 0.0, presence_penalty 1.5, repeat_penalty 1.0 (`config/model_card_expectations.yaml:163`)

Same `_ANSWER_SYSTEM`, same direct packet, `store=False`. This is the sampling the 14/18 reading result actually used (`config/portal.yaml:3236-3244`), which the machine reader does not use today. It is evidenced for quote fidelity. It is **not** evidenced to fix `choice` or `no_operator_side`; those failed on this card with reasoning off. The arm asks whether the eight misses are the off-card decode. Presence 1.5 was later suspected of punishing repeated quotes (`docs/research/DESIGN_BLEND_CARBON_20261208.md`). The 14/18 result still had zero altered words at presence 1.5, so that suspicion is not a reason to invent a third sampling. If this arm's quotes get shorter or paraphrased, the slice fails on `must_include` and the arm stops.

**Arm 2 — Qwen4-35B-A3B-oQ4e-mtp, non-thinking card, think off.** Run only after arm 1 fails the slice. One change from arm 1's shape: the weights. Request sampling is the Qwen4 non-thinking row: temperature 0.7, top_p 0.8, top_k 20, min_p 0.0, presence_penalty 1.5, repeat_penalty 1.0, and thinking off (`reasoning_effort` off / `enable_thinking` false) (`config/model_card_expectations.yaml:223`). Same prompt. Prefer the oMLX checkpoint. Do not load it beside a resident security hunt. There is no measured reason to expect Qwen4 to be better at these six types. It is the only other served model that fits 131k on this host and is not already shown to share Qwen3.6's two blind spots or unable to turn thinking off. Unproven keeps Qwen3.6.

Rejected as arms: Gemma (measured worse at the same blind spots and at verbatim words), Qwen3.8 (does not finish a 100k prefill inside the turn budget), Inkling (no judgment evidence, no clean think-off), any further prompt rewrite, any second model call.

## 5. The experiment

Questions and refs come from `/Users/chris/projects/portal-5/coding_task/scratch/compliance_use_case/use_case_eval.jsonl` (`request`, `ref`) and the bank file `bank.jsonl` (`question`, `ref`). Call the same direct reader the live grades used, `store=False`. Grade with the same judge fields as `live_direct_uc_grade.jsonl` (`correct`, `conclusion_matches_key`, `must_include_met`, `must_not_claim_violated`, `quotes_real_and_relevant`, `unsupported_claims`, `reason`). Score on `correct` only. `unsupported_claims` and `must_not_claim_violated` flip true on clean yes rows (`COMPLIANCE_MISSES_ROOT_CAUSE_20261212.md` §3) and are not an acceptance metric.

Before either arm, rerun `W01` and `C01` at today's reader settings in the same session. `W01` must stay `no` and `C01` must stay `yes`. Anything else voids the session (`docs/MODEL_SEAT_PROCESS.md` rule 4).

**Slice, in this order.** Targets: `W01` `W03` `W06` `C02` `C04` `P04` `R04`. Guards: `A03` `C01` `G01` `P01` `R02` `I01` `R03`. `R02` is in the guard set because the prompt rewrite broke it.

Slice gate, per arm:

- Every guard stays `yes`.
- At least 5 of the 7 targets become `yes`.
- Temperature is 0.7, so the gate has to hold on two slice runs. One pass and one fail is inconclusive: stop, keep the incumbent, do not open the 60. Two failures stop the arm.
- A target whose prose states the right finding and then ends on a contradictory `CONCLUSION` line is a fail even if a judge marks the last line. That is the `R04` / `Q29` mode.

**Full set, only after the slice gate.** All 30 use-case rows, then all 30 bank rows.

Accept the arm only when all of these hold:

- Every use-case id that is `yes` on the merged direct grade stays `yes`. Those 18 are `A03` `A04` `W04` `W05` `C01` `C05` `P01` `P02` `P03` `G01` `G02` `G03` `G04` `R02` `R03` `I01` `I02` `I03` (`live_direct_uc_grade.jsonl`, with `A04` `W02` `W04` `C04` taken from `live_direct2_4_grade.jsonl`).
- Use-case `yes` count is at least 23 (those 18 plus at least 5 of the 7). The other misses (`A01` partly, `A02`, `W02`, `C03`, `R01`) are out of this seat question. They may stay as they are.
- Every bank `yes` stays `yes`, and `Q29` becomes `yes`.

If the use-case bar passes and `Q29` stays `no`, do not move the seat. The conditional and the reversal are unfixed.

What a failure looks like: a guard flips; fewer than 5 of 7 targets move; the two slice runs disagree; a previously yes row goes `no`; `Q29` still ends `GAP` after having said the prohibition covers the empty set; `C04` still omits the policy's "could impact"; `W03` or `C02` still treats the narrower plan as aligned.

## Limits

Verified by reading the grade and answer files named above, plus the code and docs cited by path. Not verified: that the in-flight think-on run flipped workspace `think` rather than a flag the dialect strips; the private `THINKING_CONFOUND_V1` report (only the transport comment is in the tree); any claim that arm 1 or arm 2 will move a row. No model call was made in this lane.
