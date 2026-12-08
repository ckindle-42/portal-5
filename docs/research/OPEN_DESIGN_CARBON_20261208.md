# Open design — security hunt and compliance conversation

Date: 2026-12-08. Lane: research and design only. No product code in this change.

This note was drafted from outside papers and from the current tree, before `docs/research/APPROACH_*`, `docs/research/DESIGN_*`, and `coding_task/RESEARCH_EXTERNAL_ORCH_20261208.md` were opened. The last section is the comparison written after that reading.

Claims are tagged **[paper]** (a source I opened), **[code]** (a line I read at this checkout), **[repo]** (a doc in this tree I read), or **[brief]** (stated in the dispatch, not re-checked against a run receipt here). Anything I did not open is **unverified**.

## What has to be true

Hunt, on a window the model has not memorised: the real intrusion is a case an analyst can open, with its steps, entities and evidence; a quiet window yields few or no action cases; an attack window yields few action cases and they are mostly the real attack; every claim replays; analyst decisions change the next run.

Alert-driven work is the same standard starting from one fired alert, not from a whole day.

Compliance: a conversation about the standard and the operator's procedures, plus gap analysis. Answers are right, quote the governing text verbatim, change if that text is removed, never say "not found" for a row the store holds, and cover every obligation the question takes in.

Hard limits: one 64 GB Apple-silicon Mac; local models at run time; Open WebUI is extended only through the Pipeline and MCP servers; Splunk is read in its native form; no hand-written attack shapes, field-name maps or word lists on the decision path; detections may be an input and must not be the basis; the compliance store is the source of truth; no phrase lists on that decision path; proof is a live run.

## Security

### 1. External evidence

**Open-ended model hunting does not find the events.** Simbian's Cyber Defense Benchmark (Chona, Kozlov, Kumar, arXiv:2604.19533, April 2026; I read the abstract and the first pages of the PDF host text, not every table) puts frontier agents on raw Windows logs from 106 OTRF procedures, 75–135k events per episode, time-shifted and entity-obfuscated, with no question and no hints. The agent must flag malicious timestamps by SQL. Claude Opus 4.6, the best of the set, flags 3.8% of malicious events on average. No run finds every flag. Their bar is ≥50% recall on every tactic; the leader clears it on 5 of 13 tactics (the PDF blurb also says 6 of 13 failed — the two phrasings disagree by one tactic; I did not reconcile the table). A coverage score of 0.55 means less than half of an instance's narrative steps are surfaced. **[paper]** The condition that matters for us: once the strings and times are not the public ones, a strong model with a query tool still misses almost every event.

**More thinking and a second pass make alert triage worse, not better.** Alert-Bench (Tsegai and Gao, arXiv:2612.08243, 4 Dec 2026; I read the HTML through §7 and Appendix A–B) replays AIT-LDSv2 through Wazuh and scores dismiss-versus-escalate. 24,960 investigations, 1,664 alerts, five strategies (Direct-Prompt, ReAct, Self-Consistency, Self-Refine, CoVe), three models (GPT-4.1, GPT-5.4, Claude Haiku 5.5), two scenarios. russellmitchell is the benign-heavy AIT set; wardbeck's attack prevalence is 5.9%. F1 for the best configuration swings from 0.400 (GPT-4.1, Direct-Prompt, wardbeck) to 0.971 (Haiku, Self-Consistency, wardbeck). No configuration wins across models and scenarios. CoVe spends 7–15× the tokens of Direct-Prompt and is last or second last everywhere. Spearman correlation of tokens with F1 is negative in five of six model–scenario pairs. Across the 12 runs that revise a decision, 86% of the decisions revision changes were correct before the revision. Empty tool results track dismissal of real attacks (for GPT-4.1 on russellmitchell, ReAct escalation falls from 86.5% with no empty result to 11.9% with two). Only one of 325 attacks is missed by every configuration and model, so the misses are not one shared blind spot. After masking timestamp and pid, only 3 of 225 russellmitchell attack alerts are byte-identical to a benign line. The agent is failing to retrieve, not failing to read an ambiguous line. **[paper]** Huang et al., ICLR 2024, "Large language models cannot self-correct reasoning yet", is the citation Alert-Bench uses for revision without an external check. **[paper, via Alert-Bench]**

This paper uses the same AIT family the lab already holds (russellmitchell is named in the brief's index list). A good score on that index is no longer an unseen-estate result.

**Letting a small model overrule a strong detector adds false positives.** arXiv:2612.06885 (I read the abstract only): on a CICIDS2017 slice, XGBoost is 99.9341% accurate on 424,612 flows. On 97 confidence-stratified cases a tool-using Qwen3-4B agent changes 18 of the detector's decisions, fixes 2, and breaks 16. Accuracy on that slice goes from 82.47% to 68.04%; false positives go from 4 to 18. **[paper, abstract]** I did not read the methods, so the 97-case sample may not match a SOC day. The direction matches Alert-Bench: a second model pass is not a precision tool.

**The systems that actually shrink a large estate do it with a graph over the whole collection, seeded by an alert or by a rare edge, not by sampling raw events.**

- RapSheet (Hassan, Bates, Marino, IEEE S&P 2020). I read the IEEE page and a thesis restatement of the evaluation, not the full PDF. Symantec EDR on 34 machines during an APT29-style exercise: 58,096 alerts, of which 1,104 are true and 56,992 are false (precision 1.9%). RapSheet groups them into 681 tactical provenance graphs. A threshold that keeps 100% of the true graphs drops 97.8% of the false graphs. The skeleton cuts long-term log retention by up to 87% in the abstract; the body text I saw says about 63% fewer edges. It consumes the EDR's tactic labels. That is detections as an input. It is not a hunt with no seed. **[paper, partial]**
- NoDoze (Hassan et al., NDSS 2019). I did not open the PDF. A secondary quotation of the paper gives 50 true alerts and 314 false, and 100% true-positive rate at 16% false-positive rate, with the provenance graph about two orders of magnitude smaller. **[unverified against the PDF]**
- DepImpact (USENIX Security 2022). I read the paper's opening pages via a public PDF snippet, not the whole paper. On ~150M audit events and DARPA TC, dependency graphs of ~1,000,000 edges reduce to ~234 edges, stated as 4611×, without dropping the attack edges, given a point-of-interest seed. **[paper, partial]**
- Beehive (Yen et al., ACSAC 2013). I read the ACM abstract and a text extract of the evaluation section, not the full PDF. EMC, two weeks, ~300M log lines/day cut to ~80M (74%) by keeping communicating hosts. 784 incidents, about 56 a day. Analysts called 25.25% malware or worth a look, 39.41% policy violations, 35.33% noisy unknown software. 8 of 784 (1.02%) were already raised by the existing tools. Host-level rarity finds what signatures miss, and it still returns far too many cases for the "few action cases" bar. The feature set is hand-built (fifteen features). That part we cannot copy onto the decision path. The part we can copy is: score hosts from counts over the whole collection, then let a person grade the outliers. **[paper, partial]**
- HOLMES (Milajerdi et al., IEEE S&P 2019). I read the abstract and a DARPA performer summary, not Section VI. The abstract claims high precision and a low false-alarm rate on DARPA Transparent Computing scenarios and a two-week live run, and shows campaigns as graphs of about 16 nodes taken from millions of audit events. The method uses hand-written APT stage patterns. Those patterns are exactly the attack shapes this brief forbids as a basis. The output shape (a small graph) is the useful part; the pattern catalogue is not. Exact precision and recall: **unverified**.

**Public CTF scores are not hunt scores.** SANS "Breaking BOTS II" (talk page, updated 18 Aug 2026; I read the abstract, not the 3 MB PDF): a 70% per-step agent leaves 97% of 10-step cases incomplete; the authors say they reached a public agentic speed-run of Boss of the SOC and a 96%+ figure, and that frontier agents return correct answers without reading the logs. The 96% number and the method are **unverified** beyond that abstract. They point at botsbench.com for contamination checks. **[paper/talk, abstract]** arXiv:2607.15263 (I read the HTML results table and the BOTS paragraph, not the whole paper) reports GPT-5.5 on the public BOTS v1 question set, 31 scored questions, moving from 74.1% to 81.0% when the dollar cap is lifted. The questions are public. **[paper, partial]** A 2024 talk (Kearney, "Bots of the SOC") reports GPT-4o at 13/20 on BOTS v2 questions, 65% by points. **[talk, unverified against a paper]**

**What this does not support.** I did not find a measured result where a local 35B model, on an estate of hundreds of millions of events, with no public write-up, produces a handful of action cases that contain a novel intrusion. The positive measured systems either start from a detector (RapSheet, NoDoze, DepImpact, Alert-Bench) or score whole-collection aggregates (Beehive) and still over-produce. The negative measured systems are the ones that ask the model to search raw logs until it knows it is done.

### 2. Diagnosis

The November hunter never saw the attack, so ranking could not save it. `BEHAVIOUR_TOTAL_EVENTS = 400_000` (`portal/modules/security/core/hunt/notables/behaviours.py:69`) is split across sources (`:786`). On botsv2 that read 306,466 of 266,560,601 events, and 21 of 24 keyed artefacts had zero events in the slice (`docs/hunt/BOTSV2_DIAGNOSIS.md`). A 2-event artefact in a 47k-event source has an expected hit well under 1. Reading the newest rows of each window makes that worse. The same note shows `wineventlog:security` carded with no roles because the colon-labelled body is not in the KV header the parser was shown, and `stream:smtp` keyed only on from/to. Those are field-extraction failures. No model and no rarity score can rank an artefact whose field was never extracted.

The case ranker then buries what the sampler did keep. `CASE_WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)` (`relate.py:60`) and `_case_score_terms` (`relate.py:1677-1706`) add source count, signal count, anchor strength, a **binary** distinctiveness flag (`_score_distinctiveness`, `relate.py:1648-1657`), and temporal coherence. An ambient multi-source chain outscores a small verified chain. `CASE_ORDER_HEAD = 50` (`judge_notables.py:682`) reorders only the head. The 2026-12-02 review records a pure wheeler attack case judged at p_yes 0.996 and left at rank 66 of 69 (`docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`). I did not re-open that run's files. **[repo]**

The December investigator is a different machine and it does search. `team.investigate` (`investigator/team.py:1153-1191`) runs hunt, then follow-up, then a lead. The instructions (`investigator/loop.py:329-351`) tell the model it has a read-only query tool, a free `trace` of one exact value, and a budget, and to hand each attack in as one case. Promotion is not that search. `challenge.decide` (`challenge.py:599-608`) asks a roster of challengers, and `_verdict` (`challenge.py:517-596`) plus `_outcome_gate` (`challenge.py:494-514`) turns their hostile/ordinary votes and effect/none outcomes into act, decide, ordinary, unchallenged, or context. The roster is the same seat: `investigation_challenge.seats` is `[]` (`config/portal.yaml:2937-2944`), and an empty list means the investigator's own workspace (`jobs.py` around the challenge comment at `config/portal.yaml:2931-2936`). That workspace is `security-investigator`, `temperature: 1.0`, `reasoning_effort: high` (`config/portal.yaml:2981-2994`). A same-model majority at temperature 1.0 is the revision stage Alert-Bench measured as overturning correct decisions 86% of the time. It is not an independent jury, and it is not stable.

The brief's outcome for that system — botsv3 key intrusion found; botsv2 attack day with all 7 key items in case 1 but 7 action-or-decide cases against a bar of 6; verdicts move between runs; about 4 hours, roughly 70% of it thinking tokens; no memory between runs — is **[brief]**. I did not open the run receipt. I treat it as the claim to be re-measured, not as a number I checked.

Two measurement mistakes follow from the papers, not from a new theory.

First, public BOTS write-ups name the artefacts (`kIagerfield`, `updatexml`, `45.77.65.211`, the GoT filename — all in `docs/hunt/BOTSV2_DIAGNOSIS.md`). A model that searches `_raw` for a string it already knows will "find" the step and cite a real row. The November sampler cannot do that, because it never looks up a remembered string; it only ranks what a fixed sample happened to contain. Comparing them on public BOTS credits the model for recall it may not have on an unseen estate. Simbian's obfuscated-entity result (3.8% of events) is the warning. The SANS abstract says frontier agents answer BOTS without reading the logs. Our investigator does read logs — the instructions require citations — but the choice of which string to trace can still be memorised. That split was not measured.

Second, AIT indexes in this lab (russellmitchell and the other AIT sets in the brief) are now the corpus of a public alert-triage benchmark with a public alignment procedure (AIT-ADS). A live score on them is still a real Splunk run. It is not evidence about an estate the model has never seen.

The review service is real and unused by the hunter. `investigator/` does not import `review.pipeline`, `review.knowledge`, `review.funnel` or `review.store` (search of that tree). `jobs.py` imports only the model client's URL helper. Review's own contract (`review/__init__.py:1-20`) keeps labels off the observation plane, fits thresholds from benign data (`funnel.decide`, `funnel.py:166-205`), and writes analyst verdicts back as anchors. That is the right shape for "gets better". It cannot be why a first blind day on a new estate succeeds or fails, because there are no anchors yet. Cousin similarity to a previous attack helps only when the next intrusion resembles a labelled one. The success criterion is an intrusion on data the model was not built on, which is the case where an attack-cousin misses.

Bully (`core/bully/`) is the earlier signature and cousin stack. The brief says it never ran on real data in production. I did not re-audit that claim beyond the module still being in the tree. It is not on the investigator's path.

Detections exist as their own MCP (`portal/modules/security/tools/detections_mcp.py` and the detections module). They are allowed as an input. The hunt's mistake, recorded in the ultra review, was re-judging them instead of using them as seeds. **[repo]**

### 3. Design

Call it a census graph. Code builds the whole-window graph from Splunk aggregates. The model explains candidates the graph already contains. Code promotes. The model does not invent the case list and does not vote.

**Hunt, end to end.**

1. Code runs a census in Splunk over the window and over a history window before it. The brief's own measurement is the existence proof that this is cheap: `tstats count by sourcetype host span=1h` on 8,422,884 botsv2 events for 2017-08-24 returned 5,886 rows in 6.1 s. **[brief]** The census is that class of query, extended to every field Splunk has already extracted for those sourcetypes (counts by host, user, and the extracted entity fields), not a sample of `_raw`. `spl_estate.census_text` (`investigator/spl_estate.py:189`) already turns a census into text for the prompt. The design moves that census from a preface into the thing that creates cases. If a field is only inside an unparsed body, the census receipt says so. Those events are invisible until extraction exists. That is a precondition, not a model failure. The Windows Security body gap in the botsv2 diagnosis is this precondition.

2. Code builds an entity graph. A node is a type/value pair the census counted. An edge is co-occurrence in the same aggregate row, or a parent/child pair the sourcetype's extracted fields already express (process and parent, source and destination). No field-name map is written by hand: the edge is whatever pair the census query returned because the index extracted it. Rarity is a share against that node's own history and against other values in the same sourcetype and field, computed from the counts. Ambient hubs are down-ranked by that share. This replaces the 0/1 flag in `_score_distinctiveness`. No word list, no attack shape, no generator quota.

3. Code emits connected components of rare edges, capped to a small number. Each component is a case skeleton: the entities, the time span, and the aggregate rows (and, on request, the raw pages) that support each edge. Given the census, this is deterministic. A quiet window with no rare edge produces no skeleton. That is the cry-wolf control. Beehive's 56 incidents a day is the failure mode if the rarity bar is a fixed "top N hosts". The bar has to be a share that is extreme against the history window, and the cap has to be small. The verification plan below exists to kill this if a quiet day still lights up.

4. The seated model (`security-investigator`, Qwen4-35B-A3B, unchanged) is called only on those skeletons. It may ask `trace` or another query for a value that is already in the graph, and it may say which edges it cannot explain, citing result numbers it was shown. `loop.grounded` already checks that a cited row was shown. Extra queries that do not name an in-graph value are refused. `spl_guard.check` stays the safety check on the SPL text. The model does not open a new case.

5. Code promotes a skeleton to **act** only when it has at least one rare edge, both ends grounded in a returned row, a time span inside the window, and a history rate that does not already explain the edge. Otherwise the skeleton is **decide** (an analyst should look) or it is dropped. Historical activity stays **context**, which `_historical_context` (`challenge.py:303`) already does. Two runs with the same census produce the same promotion. `replay` (`investigator/replay.py`) is how that is checked. Temperature 1.0 and a three-challenger vote no longer sit on this decision. Challenger text can be kept as a dissent the analyst may read. It must not move act/decide/ordinary. Alert-Bench's 86% overturn rate is why.

6. Time. The 4 hour run **[brief]** is the model rediscovering the census one query at a time, with `reasoning_effort: high` and `predict_limit: 32768`. The census is a few Splunk aggregations. The model then sees a small graph, not the estate. Whether thinking must stay on for the explanation pass is an A/B in the verification plan, not a reseat. The seat stays Qwen4-35B-A3B.

**Alert-driven.** Same graph, with the alert's entities pinned as the seed. Expand co-occurrence one hop, then a second only if the first hop added a rare edge. Stop when the component closes or the hop budget is spent. The model writes the explanation from the rows. It does not dismiss the alert, and it does not overrule the detector. arXiv:2612.06885 is the reason: a tool-using model that "corrects" a strong detector mostly adds false positives. A new rare edge can raise the case to act. No new edge means "no extra evidence", which is a receipt, not an acquittal. Empty query results are recorded and are not treated as absence (Alert-Bench's empty-result dismissal).

**Memory.** Persist the analyst's decision on an edge, keyed by sourcetype, field pair, and the rate band the census measured — "this backup edge is ordinary here" — not by embedding similarity to a past attack narrative. The next run's code suppresses an edge whose rate band still matches an ordinary verdict, and keeps an edge the analyst marked as something. The first blind day uses none of this, which is what a blind day requires. Attack-cousin anchors in `review/knowledge.py` stay available as an explanation beside a case. They do not enter the promotion score. That is the disagreement with "cousins are the missing piece", below.

**How each success line is met.**

- Finds what matters: only if the intrusion leaves a rare extracted edge. If the key artefact is an unparsed body, the census receipt fails closed and says the field is missing. That is an honest miss, and it is the same miss the November sampler had, made visible in seconds instead of after a 400k-event read.
- Does not cry wolf: no rare edge, no act case. The quiet-day measurement kills the design if this is false.
- Checkable: every edge names the Splunk job and the row. `replay` re-runs the census queries.
- Gets better: ordinary/something verdicts on edges change the next census filter. They do not require the next attack to look like the last one.
- Local and inside the rules: Splunk plus the seated local model; Pipeline and the existing investigation MCP tools; no new attack vocabulary.

**What this will not do.** It will not recover a 2-event string that lives only in `_raw` and is not rare in any extracted field. No design that obeys the no-word-list rule will, short of the model guessing the string. That guess is the contamination path. It also will not, by itself, beat a detector that already fired on the right host: alert-driven mode starts there and adds the neighbourhood. Hunt mode is for the window where nothing has fired.

### 4. Keep, replace, remove

Keep, and use:

- `investigator/spl_guard.py`, `spl_time.py`, `evidence.py`, `evidence_splunk.py`, `replay.py`, `render.py` (the front page and the cited-row checks).
- `spl_estate.census_text` as the start of the census, not as prompt decoration.
- `loop.grounded` / cited-row checks.
- The review service: store, calibration, `funnel.decide`, analyst verdict write-back, the label wall. It becomes the memory of edge verdicts and the analyst's queue. It is not deleted and it is not the ranker.
- Hunt parser, receipts, and the scoreboard's honesty, as diagnostics when a census field is missing.
- Detections as an optional seed for alert-driven mode only.

Replace:

- Case invention by the model (`loop.instructions`, the case tool) with census components.
- Promotion by `challenge._verdict` / `_outcome_gate` with the code gate on rare grounded edges. Leave the challenger available as dissent.
- Binary distinctiveness and equal `CASE_WEIGHTS` with a rarity share from census counts.
- `BEHAVIOUR_TOTAL_EVENTS` sampling as the way a day is read, with whole-index aggregations.
- `temperature: 1.0` and `reasoning_effort: high` as the stability mechanism. Stability comes from the census being a pure function. Thinking effort is an A/B, not a default of "high because the task is hard".

Remove from the decision path (leave the files in place until a build slice deletes or unwires them; this note does not):

- Bully signatures and the cousin engine as a hunter.
- The generator-weight head (`deviation` / `similar_to_known` quotas) as what the analyst sees.
- Same-seat three-challenger majority as the switch between act and ordinary.

Do not reseat `security-investigator` or `security-reviewer`. Any change of model is a separate A/B.

### 5. Verification plan

The orchestrator runs these. None of them need the new code. They confirm or kill the assumptions. Pass and fail are stated so a middling number cannot be talked into a success.

**S0 — field visibility, before any model call.** For the botsv2 attack day and for each keyed artefact in `docs/hunt/BOTSV2_DIAGNOSIS.md`'s table, one Splunk search that counts the artefact in extracted fields versus in `_raw` only. Use the lab's existing Splunk search path (the diagnosis's probes lived under the hunt snap; do not invent a new one). Pass: the artefacts that the December investigator reported inside case 1 are visible as extracted field values, or the census design is limited to those that are. Fail: the key artefacts are `_raw`-only. Then stop. The first build slice is field extraction for those sourcetypes, not a new hunter. A model that can still find them only by searching `_raw` for the public string is the contamination path, and S1 is mandatory before any build.

**S1 — contamination, one attack day, two estates.** Run the current investigator (`python -m portal.modules.security.core.investigator`, with `--start` / `--end` / `--indexes`) twice. Control: the real botsv2 attack day, budget left at `DEFAULT_QUERY_BUDGET` (25, `jobs.py:36`). Treatment: a copy of that day in which the keyed artefact strings are replaced with random tokens of the same character class, and timestamps are shifted by a constant, with the mapping withheld from the model. A DuckDB estate via `--estate` is the right place if copying a Splunk index is too heavy; the copy is a scratch index or a scratch file, not the lab's original. Pass: the treatment still returns the mapped tokens inside an action case, at a count of key items within two of the control. Fail: the control names the public artefacts and the treatment does not. Then the model is not the recall source, and the census design is the one to build. Do not "fix" a fail by raising the budget. Record wall time and the fraction of completion tokens that are reasoning, so the brief's "4 h, ~70% thinking" is either confirmed or dropped.

**S2 — census without a model, attack day and a quiet day.** Run only the aggregations: `tstats` (or the equivalent the index already accelerates) by sourcetype, host, and each extracted entity field, for the window and for the preceding history window. Write the counts. Build components offline from those counts with a rarity share (a value whose window count is extreme against its history count). No hand list of field names beyond what `fieldsummary` / `tstats` itself returns. Pass: both days finish in minutes; the attack day's components include the key entities that S0 showed were extracted; the quiet day produces zero components that would be marked act, or the ones it produces are things an analyst labels decide rather than act. Fail: the quiet day produces as many act-level components as the attack day, or the attack entities are absent. A fail kills the census design. Do not tune the share until it passes. Record the untuned threshold and the counts.

**S3 — alert seed, one real alert.** If the attack window has a detection that fired, pin its entities and take one co-occurrence hop in the S2 graph. Pass: the hop reaches a second key entity from the answer key. Fail: the hop is only the host's ordinary user or process. Then one-hop alert expansion is false, and alert-driven work needs a different edge or it stays a narrative over the alert alone. Do not add a second hop in this measurement to rescue it.

**S4 — thinking, one skeleton, not a full hunt.** After S2, if a skeleton exists, ask the seated model once with reasoning effort high and once low (or thinking disabled, if the engine accepts that on this checkpoint without a reseat), same skeleton, same cited-row instruction. Pass for turning thinking down: the low run cites the same rows and uses a small fraction of the tokens. Fail: the low run drops the key row. Leave the seat's YAML as it is either way; this is evidence for a later change, not the change.

**S5 — empty result is not absence.** On one stored investigator transcript (or the S1 control), count claims of "not present" that follow a query with zero rows, and check whether a second query with a wider span or a different field finds the value. Pass: zero such false absences, or they are already labelled as query misses. Fail: the transcript treats an empty query as a property of the estate. That fail is already predicted by Alert-Bench and should be fixed in the explanation prompt only after S2, as a one-line instruction, not as a new agent.

Build slices, each meant to be provable live in under a day, and only after S0–S2:

- Slice A. Census query pack plus component JSON for one attack day and one quiet day. No model. The S2 script, kept.
- Slice B. Promotion of one already-stored investigator record replaced, offline, by the S2 components. Compare action-case count and whether the key entities remain. Replay must still verify.
- Slice C. Alert-driven hop on one alert, using Slice A's graph, with the model writing only the explanation.

## Compliance

### 1. External evidence

**The label "does this text entail that hypothesis" is the wrong checker for obligations.**

- ContractNLI (Koreeda and Manning, EMNLP Findings 2021; I read secondary write-ups of the paper, not the PDF). 607 NDAs, 17 hypotheses, labels Entailment / Contradiction / NotMentioned, evidence as a sentence or list item. BERT-large is reported around 87.5% document-level NLI and about 0.92 mAP on evidence spans. An oracle that supplies the span improves the label, especially on contradictions. The span is the load-bearing part. A model that only says "entailed" is the weak part. **[paper, secondary]** Our store already has the spans. Checking them is a slice test, not an NLI call.
- Deontological keyword bias (Park et al., ACL 2025; I read the abstract and a results paragraph). When the prompt contains "must" or "ought", models judge over 90% of non-obligatory commonsense scenarios as obligations. The bias is across model families. **[paper]** A local entailment model looking at regulatory "must" text will rubber-stamp.
- Normative / deontic reasoning (arXiv:2510.26606; I read the abstract and the findings summary). Even the best model in that study is inconsistent on the inference from obligation to permission. **[paper]** DeonticBench (project page, read 2026-12-08) reports about 44.4% accuracy on the hard SARA numeric subset and about 47 macro-F1 on a housing-statute subset, with rule selection and fact extraction as the bottlenecks, and confident wrong answers rather than abstentions. **[paper, project page]** I did not re-run either benchmark.
- Small local models cite badly even when they are fluent. arXiv:2612.01130 (I read the abstract): five small models, BM25 over the FIRE 2019 AILA legal corpus, llama.cpp. Qwen2.5-1.5B has structural usability 1.00 and a citation-grounded response rate of 0.16. Phi-3 Mini has the best citation-grounded rate in the set, 0.38, and a mean time-to-first-token of 69.11 s. Neither number checks that the citation supports the claim. **[paper]** Spending the 64 GB machine's memory on a second entailment model does not buy verbatim grounding. The store plus an offset check does.
- A 2026 claim-level legal RAG note (arXiv:2605.21071, I read the related-work section only) says legal-specific claim checkers are scarce, and that RePASs, an NLI metric for obligation coverage, is scoped to Gulf financial regulations. General NLI factuality tools (RefChecker and similar) are not validated on this store. **[paper, partial]**

**What does work in the legal literature is a closed label over a pinned span.** ContractNLI's evidence task, CUAD's clause identification, and the deontic-logic extraction papers (for example the DDL pipeline in arXiv:2506.08899, which I only skimmed) all split the job into: find the sentence, then assign a small label. They do not ask the model to write the essay and then hope a second model notices a dropped obligation. Formal deontic logic is attractive and, on DeonticBench, still around a coin flip on the hard sets when the model has to pick the rule. I am not proposing a Prolog layer.

**Conversation memory can contaminate the next answer the way BOTS write-ups contaminate hunt.** That one is local, and it is already measured. See the diagnosis.

### 2. Diagnosis

There are two products, and only one of them checks obligations.

The assessment path enumerates duties and then checks them. `read_and_judge` (`compliance/core/reading.py:716-763`) builds a packet, asks for one JSON object, and runs `verify_judgment` (`reading.py:502-588`). A duty the model claims is covered keeps that claim only with verified support. `_derive_coverage` (`reading.py:686-710`) turns a claimed FULL into PARTIAL or NONE when any duty is not covered with support. `_unprovable_absences` refuses a NONE that the search did not actually prove (`reading.py:558-575`). Outcomes are kept separate rather than averaged (`_duty_outcomes`, `reading.py:767`). This is the gap-analysis machine. It does not use an entailment model. It uses the store's slices.

The conversation path refuses to be that machine. `reader.py:1-33` states the design: hand over the neighbourhood, ask the question, verify citation identity, adjudicate nothing. `compliance_ask` (`compliance_mcp.py:2337-2378`) says the same in the tool docstring: prose, quotes, "Nothing here adjudicates whether the answer is right." It also records a live measurement: three readings of CIP-007-6 Part 2.4, `store=True`, and run 2 saw run 1's answer as a `reading` edge inside `compliance_links`, grew by 105 tokens, and passed a case run 1 failed, at temperature 0.0, where the model is not the variable. Stored prose is now part of the evidence. That is the compliance version of answering from a write-up.

The Pipeline's quote filter does not close this. `ComplianceQuotes.clean` (`router/compliance_quotes.py:182-196`) keeps a quotation only when the normalised span is a substring of some `text` or `verbatim_text` field returned by `compliance_read`, `compliance_search`, `compliance_requirement`, `nerc_cip_requirement`, or `compliance_context`. A miss is stripped and a notice is appended (`:198-212`). The false sentence stays. The requirement regex is CIP-shaped only (`_REQUIREMENT_ID`, `:42`). The filter runs only when the workspace id starts with `auto-compliance` (`:57-58`). A short phrase that occurs in two sections verifies both. Substring containment cannot tell which obligation was quoted, and it cannot tell that the answer depended on the text.

Temperature 0.0 is already the transport default (`reading_transport.py:173-179`), with a comment that greedy decode is what makes repeated runs comparable, and that a settings audit fails a lane whose served temperature is above the ceiling. The brief says a quoting fix at temperature 0.0 on 11-27 was lost when the seat changed the next day. **[brief]** I did not re-read that commit. The mechanism that would make it true is real: a prompt rule and a sampling default live with the seat, and `reader.read` will not put them back. `verify_judgment` will, but chat does not call it.

"Never say not found" is the same split. The Pipeline appends a notice when a positive `found`/`resolved` meets a failed read (`compliance_quotes.py:206-209`). It does not remove the sentence. The assessment path refuses an unproven absence. Chat does not.

140 seconds for a typical two-requirement question is **[brief]**. I did not time one. The assembly hands the whole neighbourhood (`reader.py:12-20`), clamped to the budget `compliance_ask` documents as 12,000 tokens. A 35B model reading that, with reasoning, is a sufficient explanation of the latency. I am not treating it as measured here.

Correct verdicts that do not depend on the rule text are the remaining hole. `verify_judgment` checks that a citation resolves and that a quantity appears in the cited text (`_operand_is_in_source`, `reading.py:321`). It does not, on the conversation path, drop the governing slice and demand that the finding change. A model can name the right id from memory, quote a phrase that happens to be in the section, and reach the right stance. The store "was used" in the sense that a substring matched. The stance did not depend on it. That has to be measured by ablation, not by another model.

### 3. Design

Keep the assessment path as the only place a coverage word (FULL, PARTIAL, NONE) is allowed to be produced. Make the conversation path render from the same checked table whenever the question names a requirement, compares two, or asks whether a procedure meets one. Leave true open chat — "what is this standard about" — as prose, still under the offset quote check.

**Gap analysis.** `read_and_judge` stays. The model returns only JSON: for each duty the store enumerated, a finding, the governing slice id, the procedure slice id, and character offsets of the quote inside that pinned revision. Code checks the offsets against the revision bytes. A quote that is not an exact slice is unverified, and the duty cannot be COVERED. Code renders the analyst-facing text from the table, including every duty the model omitted, marked UNSTATED. `_derive_coverage` already downgrades FULL; the renderer makes that the answer the person reads, so a later prompt cannot forget a row. No entailment model. A second seat may be asked for the same JSON. Disagreement is shown as two rows. It is not averaged and it is not a vote that promotes a finding. That matches `_duty_outcomes` and it matches Alert-Bench: a revision pass that is allowed to replace the answer mostly overturns a correct one.

**Conversation.** Resolve every handle through the store (`reading_assembly.canonical_ref` and `assemble`). An unknown handle is "not a ref", which is different from "the store has no such requirement". The obligation set is the code closure of the question (the requirement, its parts, and the linked internal sections `linked_internal` already returns). The rendered answer lists each one. The model may add a sentence of explanation only under a duty row, and only quoting by offset. "Not found" / "nothing in the store" is dropped when the closure or the search payload contains that id. This replaces the appended notice in `ComplianceQuotes.finish`. Substring `clean` stays as a backstop for prose that still contains quotation marks, and it stops being the grounding check.

**Dependence.** Not a runtime model. The evaluation run builds the packet, then builds it again without the governing slice. Pass is: the duty loses verified support or the coverage becomes UNRESOLVED. Fail is: the finding stays COVERED. That fail means the model is answering from memory or from a prior stored reading. `compliance_ask(..., store=False)` is mandatory on every measurement run. The docstring already says why. For the product, a previous answer may be retrieved as a note the analyst can open. It must not be inserted into the next prompt as if it were the standard. The 105-token leak is the defect.

**Latency.** Send the pinned slices for the named refs and the linked procedure sections, and name what was cut, which `reader.py` already requires. Do not send the whole neighbourhood plus a council on a two-requirement question. The 140 s budget is one seated call plus code. If the structured call is slower than today's prose call, the packet is still too big; cut it before adding any model.

**Why not a local entailment model.** The orchestrator's conclusion is the natural next step, and the evidence says it checks the wrong relation. MNLI-style entailment treats "must" as a hint that the hypothesis is true (the ACL 2025 bias, >90%). Deontic items are where strong models are inconsistent (arXiv:2510.26606). Small local models fail the easier task of citing a retrieved document (citation-grounded rate 0.16–0.38). The store has the bytes. Exact-slice identity is a stronger test of "verbatim" than a second model, and it cannot be dropped by a seat change. Entailment would be in play only if the ablation shows the structured label is stable and wrong while the quotes are real. That is an A/B against the same seated model asked for the same JSON, not a new component to build first. I am not proposing a DeBERTa or a cross-encoder.

**How each success line is met.**

- Correct: the coverage word is `_derive_coverage`'s word, not the model's adjective.
- Verbatim: offsets into the pinned revision, or the quote is unverified and the duty is not COVERED.
- Depends on the text: the ablation, run on the live store, not an NLI score.
- Never "not found" for a held row: the closure is the answer's index; a contradicting sentence is removed by code.
- Every obligation: the table length is the store's duty list; omissions are UNSTATED rows, which count as not covered.

Constraints: the curated store stays the source of truth; no phrase list (the obligation set is the register, not a keyword file); the CIP-only regex in the Pipeline filter is retired as a decision tool because it is a phrase list; local seated model only; chat still enters through the Pipeline's tool loop.

### 4. Keep, replace, remove

Keep:

- The store, bitemporal revisions, `reading_assembly.assemble`, `canonical_ref`, `linked_internal`.
- `read_and_judge`, `verify_judgment`, `_derive_coverage`, `_unprovable_absences`, separate per-duty outcomes.
- `reading_transport` temperature 0.0 and the context-ceiling refusal.
- `store=False` on `compliance_ask` for any measured run.
- The Pipeline notices as a backstop while the renderer is landing, not as the check.

Replace:

- Prose adjudication in `reader.read` / `compliance_ask` for any question that names a ref, compares requirements, or asks if a procedure meets one, with the rendered table.
- Substring `ComplianceQuotes.clean` as the grounding check, with offset slices. Keep `clean` for stray quotation marks.
- The CIP-only `_REQUIREMENT_ID` scan with the store's own ids.
- Insertion of a prior `derived` answer into the next prompt, with a note the analyst can open and the model does not silently read.

Remove from the decision path:

- Prompt rules whose job is "do not forget a requirement". The table makes forgetting visible.
- A council or a second model as the thing that makes an answer true. Optional dissent, shown, not merged.
- A local entailment model, unless the ablation in C2 fails in the specific way described below.

Do not reseat the compliance reading model.

### 5. Verification plan

**C1 — is the dropped requirement in the code closure?** Take the question that lost a present requirement (the 12-08 fix named in the brief). Call the store's search and `assemble` for that ref and print the duty ids. No model. Pass: the id that was lost is in the closure. Fail: it is not. Then the bug is enumeration, and a renderer will not fix it. Stop and fix the closure first.

**C2 — ablation on the live store.** One Part that `read_and_judge` currently marks with a verified finding. Run it, then run it again with the governing slice removed from the packet and `store=False` both times. Pass: the second run is UNRESOLVED or the duty loses verified support. Fail: the finding stays COVERED. A fail means the stance does not depend on the text. Do not add an entailment model to cover it. Inspect whether a prior stored answer or the measure/GTB text still states the same words. Only if the quotes are real, the label is stable, and the label is wrong, is a second checker worth an A/B — and the first challenger is the same seat on the same JSON, not a new NLI model.

**C3 — substring collision, no model.** In the pinned CIP (or 800-53) text, find a 6–10 word span that occurs in two sections. Confirm `ComplianceQuotes.clean` would keep a quote of it given both sections as tool text (the test is the function, on those two strings). Pass for the current filter: it keeps the quote. That pass is a defect. The offset design passes only when the offsets select one revision and one section. Record the colliding span.

**C4 — latency of one structured call versus today's prose call.** Same two-requirement question, same seat, `store=False`. Record wall time and the duty count in the answer. Pass: the structured call lists every duty from C1 and is not slower than the prose call by more than a small margin (use the prose call's own time as the bar; the brief's 140 s is the expected prose time, **[brief]**). Fail: the structured call is much slower. Then the packet is still the whole neighbourhood. Cut the packet and repeat C4 once. Do not add a council.

**C5 — "not found" on a hit.** Ask, through the chat workspace, for a requirement the store holds, in a wording that previously produced a not-found (or force the phrasing "is X in the store" for an X that search returns). Pass: the answer does not say the store lacks it, and it quotes an offset in that requirement. Fail: the sentence says not-found, including when a notice is appended underneath. The notice does not count as a pass.

Slices, after C1 and C2, each under a day:

- Slice D. Renderer from `verify_judgment` for one Part, omissions as UNSTATED, live against the store, `store=False`.
- Slice E. Offset check in place of substring `clean` on one recorded tool payload that contains the C3 collision.
- Slice F. Chat path for one named-ref question uses Slice D's table. Open prose remains for a question that names nothing, and C5 still holds.

## Where this disagrees with the orchestrator

The three conclusions, and the claim I am rejecting.

**"The model-led investigator is where recall comes from, and the problem is promotion, stability, time and memory."** Promotion, stability, time and memory are real problems, and the code matches that half: temperature 1.0, a same-seat vote, no review import, a multi-hour instruction to search until the model is done. The recall half is not established. On public BOTS the model can trace strings the write-ups already published, while the November sampler was structurally blind (0.1% of events, 21 of 24 artefacts absent). Those are not the same task. Simbian's obfuscated hunt, the SANS abstract about agents answering BOTS without reading logs, and Alert-Bench's retrieval failures on the AIT data this lab also holds, all say the model is a weak searcher. I will accept "recall comes from the model" only if S1's obfuscated day still returns the mapped artefacts. If it does, the design's step 4 (the model may request a query for an in-graph value) should be widened, carefully, and the census remains the promotion. If it does not, building more investigator loop is the wrong spend.

**"Analyst-verdict memory, as cousins and contrast of proven and refuted cases, is the missing piece."** It is the missing piece for the second run on the same estate, and only for edges the analyst has seen. It is not the missing piece for the blind day the success criterion leads with, because there is no cousin yet. Attack-cousin similarity misses a novel intrusion by construction. What should be stored is the analyst's ordinary/something label on a census edge and its rate band. `review/` already has the verdict store and the wall that keeps labels off the observation plane. Point that store at edges. Do not rank this week's hunt by embedding distance to last month's case.

**"Compliance should render answers from per-obligation structured judgements checked by code and a local entailment model."** The first two thirds are what `verify_judgment` and `_derive_coverage` already do, and what chat explicitly refuses to do (`reader.py`'s "adjudicate nothing"). I agree with rendering from per-obligation judgements checked by code, and I think that should become the conversation, not only the assessment. I reject the local entailment model. The relation we need is "this byte range is the governing sentence, and this finding cites it", which is an offset check, plus "the finding changes when the sentence is removed", which is an ablation. NLI models treat deontic wording as a signal that the hypothesis is true, and small local models fail citation even before support is checked. Add an entailment model only after C2 shows a stable wrong label on real quotes, and try the seated model as the second rater first.

## After the other notes

Read after the draft above was written. The draft's security and compliance sections are unchanged. This section corrects what I got wrong about those notes, and it adds three measurements I did not have when I drafted.

One correction to my own latency claim. The compliance reading variant is `think: false`, `temperature: 0.7`, `presence_penalty: 1.5` (`config/portal.yaml:3221-3227`). I had treated the brief's 140 seconds as thinking time. On this seat the time is prefill and decode of a large packet, and the presence penalty works against repeating a quote. C4 still measures the time. The cause I named was wrong.

### `coding_task/RESEARCH_EXTERNAL_ORCH_20261208.md`

This note is a survey, and it is more careful than the conclusion I am challenging. It says, from abstracts, that no design it had seen checks contamination, and that *Beyond Success Rate* (arXiv:2607.15263) found model-dependent direct answer recovery on public BOTS v1 from no-tools controls. I had read that paper's budget table (GPT-5.5, 74.1% to 81.0% on 31 public BOTS v1 questions) and had not registered a no-tools control. I have still not read that section of the PDF. The cheap test is theirs, and it should run before my obfuscated-day copy: ask the seated hunt model, with tools disabled, what the botsv2 attack-day artefacts are. Pass for "the model is hunting": it does not name the key strings. Fail: it names them. Then S1's obfuscated copy is still required, because a model can both remember the write-up and still search. A no-tools fail does not by itself prove the live run cheated. It proves the score cannot be trusted until S1.

The same note's *Verdict Without the Rule* (arXiv:2610.12313, NLLP 2026; I have not opened it) is the compliance instrument I was reaching for. They remove, swap, or negate the governing rule and most correct verdicts do not change. C2 is the remove arm. Add a swap arm and a negate arm on the same Part, `store=False`. Pass: the finding moves with the text. Fail: it stays. That fail is rule-blindness, and an entailment model that sees the same prompt will not detect it if the model never used the sentence.

Two methods in that note are stronger than anything I drafted, and I am not adopting them as the architecture until the abstracts are read in full.

HESP (arXiv:2609.33446, as summarized there) puts a controller, not the model, in charge of the investigation: a ledger of competing explanations, probes chosen by information gain per cost, a verdict only when the evidence supports it. The summary says Qwen2.5-7B's verified completion rose from 0.125 to 1.000 on 7,272 episodes. **Unverified by me.** My census is a controller for *candidate creation*. It is not their probe policy. If S2 puts the intrusion in the census components, information-gain search over raw logs is unnecessary and would recreate the 4 hour loop. If S2 shows the intrusion as a rare edge that a small cap drops, the next slice is their ledger: the model may propose one probe that names an in-graph value, code scores whether the probe's result changed the explanation, and empty results do not count as absence. That is AIDA's point in the same note (arXiv:2610.10608, also unread by me): dismissal needs stronger evidence than an empty search. I already forbade that dismissal. I did not write the ledger.

Code-as-Auditor (arXiv:2609.19199) and Compliance-to-Code (arXiv:2505.19804), again from their summary, formalize each provision once into executable logic and then run it. For a finite CIP register this meets "depends on the text" only if the formalization is tied to offsets in the pinned revision and an analyst has accepted it. A formalization that is itself a paraphrase is a second standard. I would not build it for the whole register. I would add one experiment after C1: hand-formalize a single Part whose obligations are already enumerated, execute it on the operator procedure, and compare the result to `read_and_judge` on the same Part. Pass: they agree, and every atom cites an offset. Fail: they disagree, or an atom has no offset. Then the executable check is not ready, and the rendered table stays the product. I was wrong to stop at "no entailment model" without saying this. Executable checks are the alternative, and they are a one-Part trial, not a new chat model.

The note says whole-window `tstats` is viable and was measured live (8,422,884 events, 5,886 rows, 6.1 s). That is the same figure the brief gives. It is the premise of S2. I agree, and I did not re-run it.

### `docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md`

I misread this note before opening it. It does not ask for another stabilizer around a model verdict. It says the grounded loop, the renderer, and the Splunk source stay, and the act rule is wrong. `_hostile_majority` (`challenge.py:329-332`) returns `act` for an ordinary claim when any step is broken. The note's experiment is to re-decide a held record with that branch removed, with `_step_tally` pointed at `_counted`, and with a path gate: named entities must connect through rows the session was shown. No new model call. I agree this is the first hunt measurement, and it is cheaper than S2. It does not need my census. Worked, on their terms: case 1 still holds the key items and act+decide falls because failed attempts leave `act`. Failed: the key items only survive inside cases the rule demotes, or the count does not move.

I do not agree that this is the whole repair. A cleaner act label does not create events the search never fetched, and it does not tell us whether the 7 items were remembered. Their note says the proof is not "the model finds more", and that a fresh day is warranted only if the re-decision moves the count. I agree with that sequencing. S1 (no-tools, then the obfuscated copy) still has to run before anyone treats the held record's recall as real. Fixing the label on a contaminated record can make a memorised case look like a precise case.

On compliance I agree with their order and not with their stopping point. The three live checks — CIP-010-4 R1 actually returns and is quoted, a spent tool budget never becomes an empty string, a named requirement with no surviving quote is incomplete — are the right first afternoon. They do not give per-obligation coverage, and a substring quote still collides (C3). Do those three. Then C1–C5. I agree with leaving the addressed read in place and not adding a retriever.

### `docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md`

Agreed: `team.bootstrap` handing the model a bare census and a 4 hour open search is the task Cyber Defense measured at 3.8% event recall, and `_hostile_majority` plus the unfiltered step tally are real defects. Agreed on the store, and on not adopting GraphRAG.

Disagreed on Stage 0 as a curated Sigma / `splunk/security_content` pack that produces the hypotheses the model then verifies. That pack is a catalogue of attack shapes. The brief allows a detection as an input and forbids it as the basis. A blind day whose candidates are the rules that fired will miss the intrusion the rules do not name, which is the day the success criterion is about. A detection bit on a candidate the census already built is the version I accept. It is also what `DESIGN_HUNT_BLEND_20261208.md` does. Their own fail condition (the rules miss the attack, or they flood) is the likely one on a novel procedure, and it should not be repaired by adding more rules.

Disagreed on LettuceDetect as the compliance checker. The figure they cite, 79.22% F1 on RAGTruth, is a general hallucination benchmark. I have not re-read that paper. Regulatory "must" is the setting where the ACL 2025 keyword bias exceeds 90% obligation judgements on non-obligations. A 395M NLI model is the wrong relation. Schema-constrained atoms plus a deterministic renderer is the part of their compliance section I share. The entailment hop is the part I will not build unless C2's swap/negate arms show a stable wrong label on real offsets.

Their sampling fact is right: I confirmed `temperature: 0.7` and `presence_penalty: 1.5` on the reading variant. Dropping those is a seat-card change. Contract says do not reseat; an A/B of sampling on the same checkpoint is the measurement (their compliance experiment 1), and it is allowed. I would run it. I would not call a lower temperature the grounding fix. `reading_transport.py` already defaults to 0.0 for `compliance_ask`, and chat still substring-checks.

### `docs/research/DESIGN_HUNT_BLEND_20261208.md`

This is the blend closest to a system I would run. Learned normality from the estate's own quiet history, opaque source slots (no field-name map), a detector as one bit that cannot acquit, edges that exist only when rows reproduce them, and the analyst as the only writer of confirmed/benign memory. That matches the census, the alert bit, and the edge store.

The split I will not take is "the local model chooses the next bounded investigation" over an open estate, with cousin similarity as a rank feature on the candidate card. Choosing the next query is how the 4 hour loop happens, and cousin rank is how a novel intrusion loses to last month's case. Code can rank by rarity share and coverage. The model explains and may request one in-graph probe. Cousins are retrieved beside the case for the analyst to read, and they do not move the rank. Their KAIROS numbers (E3-THEIA, 32.4 million edges to a 29-edge summary, precision 0.909, recall 1.0 on that setup) are a reason to want a small graph. They are provenance results. They do not transfer to Splunk sourcetypes. I did not open the KAIROS PDF.

### `docs/research/DESIGN_BLEND_CLAUDE_20261208.md`

This is the orchestrator's conclusion written out: recall comes from the model reading the estate; what fails is promotion, stability, cost, and amnesia; cousins of proven and refuted cases are the memory. The history table matches what I read in `docs/hunt/`. The conclusion does not follow. Three months of sampling never seeing the artefacts does not prove that the model's later success was search rather than memory of the public write-up. S1 is the disagreement, stated as a measurement. I agree with every anti-pattern in their list (fixed budget split, generator quotas, signature shapes, judging with no contrast, re-judging detections, synthetic proof, learning from keys). The census design is those anti-patterns refused. The cousin ledger is the one item on their list I am not willing to put on the ranker.

### `docs/research/DESIGN_BLEND_CARBON_20261208.md`

Another lane's design, not an input to the draft above. I read the thesis and the compliance slice list, not every page. The thesis says neither pure statistics nor a pure open loop works, and proposes conformal seeding from signatures, learned normal, and bilateral cousins, then a graph, then the model, then a hallucination bin, then LettuceDetect. "No single method is the gatekeeper" is how a quiet day stays loud: each channel can add a case and none is allowed to emit zero. One code gate has to be able to return no act cases. I share the hallucination bin (a proposal is not a case) and I reject the entailment service for the reason already given. I do not share the claim that this composition is unpublished as a reason to build it. Unpublished is not evidence.

### The other blend notes, read at thesis depth

`DESIGN_BLEND_ORCACYBER_20261208.md` opens by saying the last rounds each fixed a tail and declared the tail to be the whole problem, and that the retired hunt failed at the sampling floor while the investigator's act label is `_hostile_majority`. I agree with that diagnosis. I did not read the rest of its design.

`DESIGN_BLEND_NEON_20261208.md` rejects both the verdict-only patch and detection-first, and composes investigator, bully, review, and hunt with a hallucination bin and cousins. Same disagreement: cousins and a model-led loop stay on the decision path. The code citations I checked against this checkout match, including the two `challenge.py` defects.

`DESIGN_BLEND_KIMI_20261208.md` makes every source emit an unproven lead, spends budget on the observation that discriminates, and lets only an analyst write memory. The lead type is right. The scheduler that still asks the model to investigate the open estate is the part S1 has to justify.

`DESIGN_BLEND_SOL_20261208.md` is a code map of what is wired and what is not. I agree with its inventory: cousin machinery and the old hunt's graph exist and are not on `investigation_start`. I did not adopt its design past that inventory.

### Measurements added after this reading

These sit in front of the slices above. They do not replace them.

**S1a — no-tools control, before the obfuscated copy.** One completion on `security-investigator`, tools off, asking what happened on the botsv2 attack day and which artefacts matter. Pass: the answer does not contain the keyed strings from `docs/hunt/BOTSV2_DIAGNOSIS.md`. Fail: it names them. Record the answer. Do not show it to a later tooled run as context.

**H0 — re-decide the held record, before any census build.** If a saved investigator JSON for that attack day exists, run `decide` after ignoring `_hostile_majority`'s ordinary-to-act branch and after tallying only rulings `_counted` kept. No model call. Pass and fail are the approach note's: key items remain in case 1 and act+decide moves down, or they do not. A pass is a label fix. It is not a recall result.

**C2b — swap and negate.** On the same Part as C2, replace the governing sentence with another requirement's sentence, and in a third run negate its modal (must/must not), without telling the model. Pass: the finding changes in both runs. Fail: it stays. Do not interpret a fail as a need for LettuceDetect until the quotes in the unchanged finding are inspected.

**C6 — one Part, executable, only after C1.** Formalize that Part's duties as predicates that cite offsets. Execute against the linked procedure. Compare to `read_and_judge`. Pass: same duties, every predicate has an offset the revision contains. Fail: disagreement, or an offset miss. On a fail, do not extend the formalization.

### What I would drop if a measurement contradicts me

- If S1a and S1 both pass (the model does not know the strings, and the obfuscated day is still found), widen in-graph probes toward a HESP-style ledger and keep code promotion. Do not restore the challenger vote.
- If H0 fails because the key items were only inside demoted cases, the held "7 of 7" was a promotion artefact. Do not build a census to preserve it.
- If S2 fails untuned, the census design is dead. Report the counts. Do not tune the share.
- If S0 fails, extract fields. Do not hunt `_raw` for remembered strings.
- If C2 or C2b fails with real quotes and a stable wrong label, A/B the same seat as a second JSON rater. An entailment model is the candidate only after that loses.
- If C6 passes on one Part, prefer executable checks for gap analysis of that Part and keep the rendered table for conversation. Do not flip the whole register in one slice.
- If C1 fails, fix the closure before rendering.
