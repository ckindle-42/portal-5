# Open design — security hunting, alert triage, and compliance conversation

**Author:** Kimi K3.1 Pro · **Date:** 2026-12-08 · **Base:** `4b9e37943457630a1809ca4d87984e7c4f713eb8`

**Status:** independent design drafted after external research and the code/history walk, before opening the deferred `APPROACH_*`, `DESIGN_*`, and orchestrator research notes. No live system, Splunk, compliance store, or sealed answer key was touched. External numbers below are **author-reported**, not reproduced here. Code statements carry `file:line`; causal design statements are proposals, not live results.

## Executive decision

Build **one evidence operating system with two entry modes**, not a larger council and not another anomaly generator.

* **Code owns the evidence boundary.** It enumerates scope, records every query and its completeness, guarantees a minimum acquisition plan, joins evidence into cases, checks quotes and arithmetic, and prevents an unread or truncated region from becoming a negative finding.
* **Models own semantic search and judgment.** They inspect unfamiliar rows, form and falsify hypotheses, choose pivots, align procedure clauses to obligations, and explain competing interpretations. They do not declare coverage, manufacture absence, or promote their own prose by voting.
* **Security keeps the model-led investigator, but wraps it in a coverage frontier and a case ledger.** Existing detections and generic statistical deviations are seeds, not the decision basis. An alert enters the same investigator at a known anchor rather than pretending to be a blind hunt.
* **Compliance makes a question-scoped obligation worksheet the unit of conversation.** Direct question answering uses one or a few worksheets; gap analysis enumerates all applicable Parts and their atoms. A renderer may only render model judgments whose evidence slices came from the store. Entailment is an optional falsification signal, never the arbiter of deontic meaning.
* **Memory is a retrieval aid with a kill gate, not the presumed missing capability.** Exact entities and evidence structure retrieve prior analyst-decided cases as candidates and contrasts. Prior verdicts never count as fresh evidence. Ship it only if it improves held-out case recall/purity or analyst time without increasing false promotions.

This is deliberately a **hybrid**. The old fixed sampler cannot see quiet evidence, while a free agent cannot prove what it failed to inspect. The design's central object is therefore not a prompt, score, graph, or agent: it is a replayable set of claims linked to source spans and an explicit account of what remains unread.

---

# Module 1 — Security hunting and alert-driven investigation

## 1. External evidence

### 1.1 Agentic investigation works, but its failure modes match Portal's receipts

| System | Measured result and conditions | What transfers; what does not |
|---|---|---|
| **Alert-Bench** ([paper](https://arxiv.org/html/2612.08243v1)) | 24,960 alert investigations. Empty tool results were associated with attack dismissal; 86% of changed revisions overturned an initially correct decision; strategy rankings did not transfer across models/scenarios. | Treat empty results as a coverage state, preserve initial and revised verdicts, and measure cross-model/corpus transfer. This is evidence against more reflection as a default repair, not a measurement of Portal's model. |
| **AIDA** ([paper](https://arxiv.org/html/2610.10608v1)) | On the AIT `russellmitchell` family, the full system reports F1 0.958 and FNR 3.1%; Qwen3.5-9B reports F1 0.952 on a 300-alert subset. A Judge ablation matters; the Adversary contribution is not statistically isolated. | Per-alert evidence acquisition and a code-checked judgment are worth testing. Do not infer that a three-role council is necessary, nor generalize beyond one AIT dataset family. |
| **Cyber Defense Benchmark** ([paper](https://arxiv.org/abs/2604.19533), Table 5) | Best mean narrative coverage was 0.55 while raw flags were 4.48%; Claude observed 159 flags but submitted 113 on average. Experiments used 50 queries, ten rows/result, Windows-only data, and substantial single-rollout limitations. | A narrative can sound complete while evidence submission loses a third of the flags. Portal must score observed→submitted attribution separately from prose coverage. |
| **HESP** ([paper](https://arxiv.org/html/2609.33446), [code](https://github.com/lzwhehe/HESP)) | The hierarchical controller reports strong results in its simulated environments. The strong setup uses hand-authored causes/probes and near-deterministic tables. | Code-owned stopping and evidence guards are useful. Its full controller is not evidence for blind hunting over unknown Splunk schemas and cannot be adopted as a recall proof. |
| **RapSheet** ([DOI](https://doi.org/10.1109/sp40000.2020.00096)) | 58,096 alerts became 681 graphs; at 100% true-positive capture it removed 97.8% of false graphs in the authors' evaluation. | Alert-linked case construction is preferable to isolated alert classification. It presupposes usable alert/provenance relationships, which a blind multi-index estate may not provide. |
| **POIROT / HOLMES** ([POIROT](https://arxiv.org/html/1910.00056), [HOLMES PDF](https://www.seclab.cs.sunysb.edu/seclab/pubs/holmes19.pdf)) | Both demonstrate relational attack reconstruction from audit/provenance data; their methods depend on kernel provenance and known attack graphs or TTP mappings. | Use temporal/entity relations to assemble cases. Do not import their prerequisite graph or a handwritten attack-shape catalog into Portal's decision path. |
| **XiYan-SQL** ([paper](https://arxiv.org/html/2507.04701)) | Diverse candidates plus execution feedback outperform majority voting on the authors' SQL benchmarks. | Preserve diverse query hypotheses and execute them rather than asking replicas to agree. SQL schema linking and benchmark gains are not evidence of blind SPL recall. |
| **Beyond Success Rate** ([paper, §5](https://arxiv.org/html/2607.15263v3#S5)) | On public BOTS v1 question-only no-tools controls, six frontier models recovered 13.1–54.9% of official points; adding official prerequisite Q&A raised the range to 18.9–77.2%. These were single-epoch controls, not Portal's model or BOTS v2/v3. | A no-tools control on the actual hunt seat is mandatory before counting public-BOTS answers as investigation recall. The paper supports item-level contamination controls, not a uniform score correction. |

**Research boundary:** these are different datasets, sensors, query budgets, and models. None establishes an expected Portal recall number. In particular, public BOTS performance is not clean evidence of unseen hunting because public write-ups and parametric memory can contaminate it.

### 1.2 Memory and multi-agent evidence argues for restraint

* **Agent Workflow Memory** reports 7.4–8.9, 3.6–3.8, and 14.0–16.9 absolute step-success improvements over MindAct on Mind2Web cross-task, cross-website, and cross-domain splits respectively, using GPT-4. Online induction can also learn incorrect workflows and degrade performance ([paper, Table 4 and §3.2](https://arxiv.org/html/2409.07429v1)). This supports reusable *validated procedures*, not unfiltered self-memory and not a security claim.
* **MAST** contains 1,642 annotated traces from seven open-source MAS frameworks; task failure rates ranged 41–86.7%. It identifies specification, inter-agent misalignment, and verification failures, with termination and verification recurring even in successful runs ([paper](https://arxiv.org/html/2503.13657v3)). This is a diagnosis taxonomy, not proof that single agents always win.
* **Towards a Science of Scaling Agent Systems** evaluates 260 controlled configurations, six benchmarks, five architectures, and three model families. Relative MAS change ranged +80.8% on decomposable financial reasoning to −70.0% on sequential planning; tool-heavy tasks incurred coordination overhead and architectures without centralized verification propagated more errors ([paper](https://arxiv.org/html/2512.08296v3)). Portal's parallel hunters therefore need an explicit coverage partition and centralized evidence closure, not more debaters.

## 2. Diagnosis from Portal code and history

### 2.1 The statistical hunter's dominant loss was acquisition, then case construction

The dated botsv2 diagnosis read 306,466 of 266,560,601 events; 21 of 24 admitted artifacts had zero events in that slice, so the primary loss preceded ranking (`docs/hunt/BOTSV2_DIAGNOSIS.md:20-37`). Newest-N sampling made rare, burst-localized evidence systematically unreachable (`docs/hunt/BOTSV2_DIAGNOSIS.md:82-93`). The later record reached at most 5/15 in a frozen replay, not a live proof of the newer arm (`docs/hunt/BOTSV2_DIAGNOSIS.md:210-219`).

Even where evidence was reached, case logic created ambient mega-components: episode-only components could qualify, shared entities unioned them, and source/member breadth raised score (`docs/hunt/OPEN_PROBLEM_20261128_DIAGNOSIS.md:153-176`). A separate linkage audit found real phases joined by different identities and gaps of 47.4 hours, while one attack line had no entity or timestamp; entity pivot ±1 hour cannot reconstruct those stories (`docs/hunt/RELATE_LINKAGE_REPORT.md:137-170`). More generator weights cannot repair those structural mismatches.

### 2.2 The model-led investigator fixed reachability but left coverage implicit

The investigator gives the model a native read-only query tool, history, a value tracer, and instructions to learn ordinary behavior and follow evidence (`portal/modules/security/core/investigator/loop.py:329-352`). It partitions by host logging similarity, runs parallel part investigators, follows findings, and gives a lead their notes (`portal/modules/security/core/investigator/team.py:211-220`, `portal/modules/security/core/investigator/team.py:252-340`). This explains why it can discover paths a fixed host-hour ranker never reads.

But the completion contract covers **findings**, not the estate frontier. The lead must account for each handed-in finding (`portal/modules/security/core/investigator/team.py:23-38`); the recorded coverage counts hosts opened in query answers (`portal/modules/security/core/investigator/team.py:1194-1225`). There is no equivalent per-source/time account proving which acquisition questions were asked, which were truncated, and which remain unexamined. "Nothing found" is allowed by instruction (`portal/modules/security/core/investigator/loop.py:340-350`) without a code-computed completeness precondition.

The Splunk boundary honestly reports cuts, which is the right substrate: each query is bounded to 60 seconds, 100 rows, and 80,000 characters by default (`portal/modules/security/core/investigator/evidence_splunk.py:534-570`), and a cut is finalized and surfaced rather than silently treated as complete (`portal/modules/security/core/investigator/evidence_splunk.py:985-1014`, `portal/modules/security/core/investigator/evidence_splunk.py:1148-1188`). The missing step is to turn those receipts into a scheduler and a negative-claim gate.

### 2.3 Challenger votes stabilize format, not truth

Every challenged case gets fresh hostile, ordinary, and neutral sessions (`portal/modules/security/core/investigator/challenge.py:16-31`, `portal/modules/security/core/investigator/challenge.py:114-133`). Code counts only rulings grounded in rows from that session and bearing on the case (`portal/modules/security/core/investigator/challenge.py:438-456`), then combines case and per-step majorities and outcome gates (`portal/modules/security/core/investigator/challenge.py:329-359`, `portal/modules/security/core/investigator/challenge.py:494-535`). These are useful evidence checks.

They remain correlated judgments over a claimant-selected case. A fresh session does not recover evidence the lead omitted; majority agreement does not calibrate truth. The history records a botsv3 case receiving act/decide/decide/ordinary in four reruns because challengers missed a false step (`git show 4d545b307`, commit message). The current code distributes step duties and rejects uncovered ordinary claims (`portal/modules/security/core/investigator/challenge.py:85-110`, `portal/modules/security/core/investigator/challenge.py:459-491`), but no code can prove semantic completeness of a model-authored step list. Alert-Bench's 86% wrong-direction revision result is a further warning against assuming revision improves an initially correct decision ([source](https://arxiv.org/html/2612.08243v1)).

### 2.4 Cost is driven by duplicated narrative work and context management

Defaults are six parts, four parallel investigators, 25 queries per hunter, 40 for the lead, three challengers per case, and up to 12 challenged cases (`portal/modules/security/core/investigator/jobs.py:32-49`). Follow-ups default to two rounds and can reach 24 sessions (`portal/modules/security/core/investigator/team.py:45-50`, `portal/modules/security/core/investigator/team.py:1041-1047`). This is a large upper envelope before retries.

History records concrete waste: a lead wrote a 20,846-token report and was asked to write it again; another fix kept tools stable and compacted a quarter of the context at a time after 303-token replies waited 445 seconds (`git show 9586cf033`, `git show ece0ebae8`). Current code still retains reasoning fields and compacts conversation history (`portal/modules/security/core/investigator/loop.py:575-583`, `portal/modules/security/core/investigator/loop.py:675-750`). Speed work should first eliminate duplicate generation and cap work by **new cited evidence per model minute**, not merely increase parallel seats.

### 2.5 Analyst memory exists but is not joined to this investigator

The review store is append-only for verdicts and supports anchors, quarantine on reversal, and as-of replay (`portal/modules/security/core/review/store.py:27-44`, `portal/modules/security/core/review/verdicts.py:111-180`, `portal/modules/security/core/review/store.py:301-334`). Retrieval compares normalized content cards, calibrates similarity against a benign null, and reports shared/diverging structure (`portal/modules/security/core/review/knowledge.py:1-13`, `portal/modules/security/core/review/knowledge.py:121-181`, `portal/modules/security/core/review/knowledge.py:184-194`). Exact-only benign suppression is the safe default (`portal/modules/security/core/review/pipeline.py:10-20`).

The public MCP exposes both review and investigation (`portal/modules/security/tools/review_mcp.py:63-160`, `portal/modules/security/tools/review_mcp.py:169-231`), but the investigator's job and loop contain no review-store retrieval (`portal/modules/security/core/investigator/jobs.py:158-220`, `portal/modules/security/core/investigator/loop.py:329-352`). Thus memory is not "missing code"; it is an **unproven integration**. Its old review representation also has no live track record on this investigator's cases.

### 2.6 Measurement can manufacture success or failure

* Strict/loose/line modes measure different things; the scoreboard itself warns that a key inside an incidental evidence row is not a claim about that artifact (`docs/hunt/SCOREBOARD.md:9-17`, `docs/hunt/SCOREBOARD.md:55-67`).
* `reached/keyed` once credited storage without generator candidacy, allowing reachability to rise while product recall fell (`docs/hunt/OPEN_PROBLEM_20261128_DIAGNOSIS.md:48-69`).
* Replay proves internal consistency, explicitly not authenticity (`portal/modules/security/core/investigator/replay.py:1-7`, `portal/modules/security/core/investigator/replay.py:151-158`). It is not an independent rerun or live correctness proof.
* Public BOTS keys should grade only after the run. Recall must be paired with quiet-window action count, case purity, observed→submitted evidence attribution, wall time, and stability.

## 3. Proposed design — coverage-frontier investigation

### 3.1 Shared record: an evidence-and-coverage ledger

Keep the existing record as the append-only event log and add four derived, content-hashed projections:

1. **Region ledger:** `(index, sourcetype, host-group, time-bucket)` with state `unseen | aggregated | profiled | raw-sampled | raw-complete | truncated | error | excluded-by-operator`, query IDs, row counts, and reason. A region is an acquisition partition, not a security label.
2. **Evidence table:** immutable result ID, exact SPL, time bounds, indexed/search sourcetype spellings, complete/truncated status, raw rows, and an event locator an analyst can open. Aggregates cannot masquerade as raw evidence.
3. **Hypothesis table:** model-authored statement, competing explanations, discriminator query, support/contradiction/open state, and result IDs. Every revision is appended, never silently overwritten.
4. **Case table:** ordered steps, entities, evidence IDs, outcome (`observed effect | possible | failed/blocked | unknown`), and analyst disposition. A case can merge/split only by explicit operations retaining both histories.

Code computes these projections and their completeness. Models can propose rows but cannot mark a region complete or a claim supported without the required evidence.

### 3.2 Blind hunt, end to end

**A. Declare and price scope.** Code runs the existing census and a cheap time/source/host aggregate over the requested window and the seven-day-minimum history. It partitions only to respect Splunk limits. No attack vocabulary or field map is introduced.

**B. Acquire a minimum generic frontier.** For every source, code obtains volume/cadence and available index-time field metadata; models inspect a small, stratified set of raw shapes to learn search-time fields. Generic seeds include existing detections, source/shape novelty, per-entity own-history change, cross-source identity transitions, and operator-provided leads. These are candidate generators, not verdicts. Sources that cannot be profiled remain conspicuous blind spots rather than disappearing.

**C. Model-led adaptive investigation.** Hunters receive their region frontier and existing seeds, then use native SPL to ask discriminating questions. A scheduler prices query requests, wall seconds, result rows, and model tokens jointly. It reserves evidence/follow-up budget before exploration and chooses the next session by expected uncovered frontier plus unresolved hypothesis value. A query that returns empty is `answered-empty` only if complete; timeout/truncation/error remain open.

**D. Case assembly before prose.** Code joins hypotheses by exact entity, host, shared session-like values, and bounded temporal adjacency, while allowing a model to propose a non-entity content-anomaly step. It penalizes ubiquitous joins and records why each edge exists. A case need not force every step into one kill chain; disconnected activity becomes separate cases.

**E. Targeted falsification.** Replace three routine challengers per case with one neutral evidence auditor by default. Add hostile/ordinary auditors only when the neutral audit finds unsupported steps, conflicting outcomes, or a high-impact disposition. Each auditor receives the ledger's uncovered-step list, not just the narrative. Code rejects unsupported quoted values, historical-only evidence, and `act` without observed/possible effect, retaining the current useful gates (`portal/modules/security/core/investigator/challenge.py:494-535`).

**F. Stop on evidence closure.** A hunt stops when every seed is resolved or explicitly deferred, every action case has all steps supported or marked open, and remaining unexplored regions are listed with cost. It does not require reading every event. Quiet completion is valid only with the frontier receipt; otherwise the result is `incomplete`, not `quiet`.

### 3.3 Alert-driven triage is anchored, faster, and differently labeled

1. Fetch the exact alert and preserve its native fields/detection identity as an input seed.
2. Build the initial case from linked alerts and shared entities/time, following RapSheet's case rather than isolated-classifier instinct ([source](https://doi.org/10.1109/sp40000.2020.00096)).
3. Acquire before/during/after evidence, entity history, related raw events, and a benign control from the same host/peer population. Empty searches carry completeness state.
4. Test both `detected activity occurred` and `activity produced an effect`; detection validity and intrusion outcome are separate claims.
5. Return `true-positive action`, `benign true-positive`, `false-positive`, or `inconclusive`, each with evidence and next discriminator. Do not force alert triage into hunt's hostile/ordinary binary.
6. Use one neutral auditor only for action or inconclusive-high-impact cases. Analyst verdict writes back to memory; no three-vote tax on obvious failed/blocked alerts.

### 3.4 Memory as candidate retrieval and contrast

Reuse the review store's append-only verdicts and reversal quarantine, but store investigator-case evidence references and canonical structure rather than only review-unit cards. Retrieval order:

1. exact entity/host/account/file/hash matches;
2. structural episode/step similarity;
3. embedding similarity as a recall backstop, calibrated per environment.

A retrieved item supplies a **query suggestion and contrast** (“prior analyst called this benign, but current rows differ here”), never a vote or suppression fact. Exact repeat suppression still requires fresh evidence that the current event is the same activity. Memory hits and their downstream effect are receipted so wrong memory can be quarantined. This is consistent with AWM's validated-workflow benefit and warning about incorrect learned workflows ([source](https://arxiv.org/html/2409.07429v1)).

### 3.5 Fit on one 64 GB Mac

Keep one 35B-A3B investigator seat warm and use small/no-model code for scheduling, joins, and checks. Run at most 2–3 model sessions concurrently unless the memory receipt says otherwise. Do not co-reside a council. Skip model calls for exact duplicates, completed regions, and evidence-free rewrites. Cache model prefill by stable prefix as the current loop already attempts (`portal/modules/security/core/investigator/loop.py:675-750`). Set a cost governor on **new validated evidence IDs per minute**; stop sessions producing repeated queries or prose without new evidence.

## 4. Keep / replace / remove — security

| Current component | Decision | Reason |
|---|---|---|
| `core/investigator/evidence_splunk.py`, `spl_guard.py`, `spl_time.py` | **Keep** | Native read-only queries, scoping, history, and honest truncation are the required boundary (`portal/modules/security/core/investigator/evidence_splunk.py:73-82`). |
| Investigator `loop.py` tool protocol and `jobs.py` durable records | **Keep, extend** | Add frontier/hypothesis projections and cost accounting; do not rewrite the transport. |
| `team.py` host-similarity partitions and finding follow-up | **Replace scheduler, keep partitioning as one seed** | Partitions provide parallel coverage but no completeness or evidence-value priority (`portal/modules/security/core/investigator/team.py:211-220`). |
| `challenge.py` row-bearing checks, step gates, outcome gates | **Keep checks; replace routine 3-vote policy** | Spend adversarial calls on unresolved cases; correlated votes are not truth. |
| `replay.py` | **Keep, clarify product label** | It is consistency replay, not authenticity or independent correctness (`portal/modules/security/core/investigator/replay.py:1-7`). |
| `core/hunt/` fixed statistical head and host-hour ranking | **Remove from product decision path; retain as experimental generic seed arm** | Sampling and ambient case ranking are measured loss points (`docs/hunt/BOTSV2_DIAGNOSIS.md:82-137`). |
| `core/review/` verdict store, reversal, exact-only suppression | **Keep and adapt** | Sound analyst-decision semantics; integrate with investigator cases only behind a measured A/B. |
| Review's uncalibrated/live-unproven funnel as a second product | **Replace with the shared case pipeline** | Two products duplicate evidence and memory semantics. Generic unusualness remains a seed. |
| `core/bully/` synthetic behavior-signature/cousin machinery | **Remove from production scope; archive evaluation-only utilities selectively** | Its own corpus-bed document says runs manufactured haystack and needles and missed real indexes (`portal/modules/security/core/bully/corpus_bed.py:14-28`). Do not build the new ledger on synthetic-emulation claims. |
| Existing detections / `portal/modules/detection*` | **Keep as input seeds and corroboration** | A detection is evidence to investigate, not the hunt's decision basis. |

## 5. Live kill/confirm measurements before building — security

All runs use frozen current code and seat settings, no answer keys until scoring, and one model job at a time. Save full receipts before comparing. “Confirm” authorizes a small slice, not the whole design.

### S-1 — Run the no-tools contamination control before any hunt score

Give the current hunt seat the exact public BOTS question text with tools disabled and no telemetry, write-up, or prior answer. Run question-only and official-prerequisite-Q&A conditions separately; reveal keys only to score both conditions afterward. Record exact and semantically equivalent correct items, refusals, and answer stability. This is a live model measurement, not an attempt to reproduce the frontier-model numbers in *Beyond Success Rate*.

* **Item-level rule:** a key item answered correctly without tools cannot support a claim of tool-driven discovery; retain it only as a regression/cost item and disclose the contamination receipt.
* **Kill public-BOTS headline recall:** material no-tools recovery across the key set; move the recall decision to the frozen unseen source family. Do not subtract a no-tools percentage mechanically.
* **Independent cross-check:** inspect Sec-ACE's open harness and license, then port only locally runnable defensive scenarios. Cisco reports 37 defensive scenarios/325 scored questions and a best Windows threat-hunting score of 64.3% across its release leaderboard ([release](https://blogs.cisco.com/ai/cisco-foundation-ai-sec-ace-measuring-cybersecurity-agents), [code](https://github.com/cisco-foundation-ai/Sec-ACE)). This is an additional harness candidate, not a guarantee of decontamination or Splunk equivalence.

### S0 — Reproduce the baseline and expose measurement denominators

Run three independent times (not `--replay`) on `botsv2` 2017-08-24 and `botsv3` 2018-08-20:

```bash
uv run python -m portal.modules.security.core.investigator \
  --indexes botsv2 --start 2017-08-24 --end 2017-08-25
uv run python -m portal.modules.security.core.investigator \
  --indexes botsv3 --start 2018-08-20 --end 2018-08-21
```

Score only afterward with the existing scorer/key paths. Record per run: strict B+P steps@5/@all, act+decide count, case-evidence Jaccard, per-step verdict flips, quiet action cases, raw rows and sources read, queries cited/total, wall seconds, reasoning/answer tokens, and observed→submitted evidence ratio.

* **Confirm stability work:** any act/decide flip, >10% case-evidence Jaccard difference, or >6 act+decide on botsv2.
* **Kill the “promotion is the main remaining problem” premise:** no material variation but a large recall/coverage gap; spend first effort on acquisition instead.
* **Kill current efficiency baseline:** <20% of queries cited in surviving cases or >50% model time duplicated/no-new-evidence; a scheduler is justified.

### S1 — Can cheap native aggregates make the frontier explicit?

On both days run, through the existing confined `SplunkEvidence.query`:

```spl
| tstats count where index=botsv2 by sourcetype host _time span=1h
| tstats count where index=botsv3 by sourcetype host _time span=1h
```

Use the corresponding index and exact day bounds; record row count, timeout/truncation, and seconds. Compare source/host/time coverage with the three baseline records.

* **Pass:** complete, uncensored aggregates in ≤60 s per day, and they name every baseline-touched region plus previously unseen regions.
* **Fail/adapt:** split by index/sourcetype and 1–6 hour shards; if still censored, the one-query frontier is killed but the partitioned frontier continues.
* **Kill frontier priority:** aggregates provide no additional acquisition account and baseline misses are not attributable to unseen regions.

### S2 — Does model-led acquisition outperform the old head on the same evidence?

Use stored baseline receipts to compare the model-led and statistical runs on identical windows: raw evidence reachability, strict recall, case purity@5, and cost. Do not compare old numbers from different windows or modes.

* **Confirm hybrid:** model-led reaches more key evidence while generic aggregates/detections supply seeds it did not independently discover.
* **Kill model-led primacy:** equal or worse recall at higher cost on two source families; simplify to deterministic acquisition + targeted model reading.
* **Kill old product head regardless:** its sampled evidence ceiling remains below model-led and its ambient cases dominate, as in prior receipts.

### S3 — Is there real alert memory to learn from?

Read only the configured review DB (`${PORTAL5_REVIEW_DIR:-$HOME/AI_Output/review}/review.sqlite3`, path derivation at `portal/modules/security/core/review/service.py:306-310`): counts of analyst verdicts, confirmed/benign anchors, quarantines, and concerns carrying resolvable evidence. Do not script new labels.

* **Build memory A/B only if:** at least 20 analyst-decided, evidence-resolvable cases exist and include both outcomes.
* **Otherwise:** do not claim memory is the missing piece; first collect analyst decisions through the new case UI.
* **Kill similarity memory:** exact/structural retrieval on a time-ordered holdout has <0.5 precision@5 or materially raises false promotion; retain only exact-entity recall hints.

### S4 — Alert-entry rehearsal without building a new engine

Select one existing alert by native search (example: `index=russellmitchell event_type=alert earliest=<day> latest=<next-day> | head 1`) and start the current investigator on that alert's day/index. Give the alert only as an input lead in the run record; grade its evidence and disposition afterward.

* **Pass:** current loop produces the alert-linked case, raw before/after evidence, and outcome separation in <25% of blind-day cost.
* **Fail:** build the dedicated bounded anchor plan in §3.3 rather than reusing a whole-day six-part hunt.
* **Kill alert launch:** no real alert with openable raw evidence can be selected; do not manufacture one.

### Under-one-day build slices

1. **Ledger-only:** derive region/evidence/case projections from existing investigator records; live-replay all current runs with zero answer changes and print the new uncovered frontier.
2. **Negative-claim gate:** suppress only `quiet/no evidence` when truncation or unexamined relevant regions remain; prove on one attack and one quiet day that claims become `incomplete`, with no other verdict change.
3. **Cost governor:** reserve follow-up budget and stop repeated/no-new-evidence sessions; same windows must retain all current key cases while reducing model time ≥25%.
4. **Single neutral auditor + on-demand adversary:** run three independent repetitions; reduce challenger calls ≥40%, no new false act, no loss of current key steps, and publish all flips.
5. **Alert anchor adapter:** one real alert to one evidence-linked triage case in under an hour; compare against a full-day blind run and analyst verdict.
6. **Memory shadow (not decision path):** retrieve prior cases and log suggested pivots; promote only after a time-ordered live A/B shows improved recall/purity or analyst minutes with no quiet-case regression.
7. **Held-out blind proof:** freeze code/settings, run one source family never used for these slices, then reveal its key. Pass requires the real intrusion in ≤6 act+decide cases with key steps/evidence, replay consistency, and no quiet-window action flood. Otherwise retain the incumbent and report unproven.

---

# Module 2 — Compliance conversation and gap analysis

## 6. External evidence

### 6.1 Retrieval must be evaluated by governing spans and obligation coverage, not answer plausibility

| System | Measured result and conditions | Design consequence |
|---|---|---|
| **LegalBench-RAG** ([paper](https://arxiv.org/html/2408.10343)) | Exact character-span retrieval is difficult; the best tested RCTS-without-reranker reaches 62.22% Recall@64 overall. It does not test absence or cross-document reasoning. | Do not equate top-k similarity with governing-text closure. Preserve exact spans and separately test absence and composition. |
| **RuleArena** ([paper](https://arxiv.org/html/2412.08972v2)) | High rule recall/application scores coexist with very low exact-answer accuracy; one missed or wrongly composed rule invalidates the result, with conditional/compositional rules recurring failures. | A requirement-level “mostly right” score is insufficient. Track every atom, condition, exception, and cross-reference. |
| **TAG** ([paper](https://arxiv.org/html/2605.27951v1)) | Applicability-based atomic-rule selection modestly improves RuleArena-NBA strict accuracy and reduces context; multi-rule composition remains model-dependent. | Select applicable atomic rules first and make composition an explicit reviewed stage, not a bigger prompt. |
| **Logic-LM** ([paper, Tables 2–3](https://arxiv.org/html/2305.12295v2)) | Across five logical-reasoning datasets, Logic-LM improves GPT-3.5 standard prompting by 39.2% on average and GPT-4 by 24.98%; on FOLIO, GPT-4 execution accuracy is 79.9% and self-refinement reduces the final score to 79.9 from 80.4 in the reported comparison. Benchmarks include synthetic tasks and multiple-choice expert tasks. | Solvers help only after faithful formalization. They are appropriate for arithmetic, date logic, set membership, and explicit AND/OR—not for inventing legal semantics. |
| **RAGChecker** ([paper](https://arxiv.org/html/2408.08067v2)) | Claim-level metrics separate retrieval, utilization, noise, and self-knowledge behavior. | Score whether each answer claim uses retrieved evidence, not merely whether a citation resolves. |
| **MiniCheck** ([paper](https://aclanthology.org/2024.emnlp-main.499/)) | A 770M checker reaches 74.7 average BAcc versus GPT-4's 75.3 on LLM-AggreFact. | A small entailment model is a plausible falsifier. This is not evidence for legal modality, exceptions, or obligation satisfaction; calibrate on Portal's real judgments. |
| **NoLiMa / Lost in the Middle / LC-EBG** ([NoLiMa](https://arxiv.org/html/2502.05167v3), [Lost in the Middle](https://arxiv.org/html/2307.03172), [LC-EBG](https://arxiv.org/html/2610.26951v1)) | Long-context evidence use degrades with minimal literal overlap, position, and multi-evidence demands; answer correctness alone hides citation coverage failures. | A 128k/262k window is not a completeness mechanism. Decompose and measure evidence use directly. |
| **BAR / LegalBench scoring audit** ([paper](https://arxiv.org/html/2611.07042v1)) | Correcting LegalBench SARA scoring raises acceptance from 8–9 to 87–91/96 without changing responses. | Audit Portal's grader before changing models. A broken checker can create an apparent model problem. |

### 6.2 What the literature does not establish

No cited system proves that a general entailment model understands legal obligation, permission, exception, or applicability in NERC CIP. Logic-LM also shows formalization can be the bottleneck, and TAG leaves multi-rule composition model-dependent. Therefore the design should not compile the whole standard into an unreviewed solver program. Deterministic code handles only semantics it can prove from the store's explicit structure; models handle natural-language alignment with citations and unresolved alternatives.

## 7. Diagnosis from Portal code and history

### 7.1 The canonical store is strong; the chat path bypasses the strong judgment contracts

`reading_assembly` structurally selects the requirement neighborhood without relevance filtering and names omissions (`portal/modules/compliance/core/reading_assembly.py:1-25`). `compliance_read` resolves exact sections and states clips/remaining sections (`portal/modules/compliance/tools/compliance_mcp.py:1812-1905`). Search composes temporal and requirement predicates before ranking and keeps bilateral regulatory/operator pools (`portal/modules/compliance/core/search_service.py:275-317`, `portal/modules/compliance/core/search_service.py:332-390`). These are the right source-of-truth primitives.

But interactive reading is driven by a long prompt instructing a model when and how to call tools (`config/portal.yaml:3266-3321`). The batch assessment path already has per-Part reading, applicability, alignment, arithmetic, result contracts, and explicit `ABSENT` versus `UNRESOLVED` (`portal/modules/compliance/core/assessment.py:393-508`, `portal/modules/compliance/core/determination.py:1-17`). Interactive chat does not call `assess_part`; it calls direct tools from the model loop. Consequently fixes accumulate in prompt prose while the rigorous contracts are not the conversation's unit of work.

### 7.2 Retrieval “not found” has been a payload/budget defect, not only a model defect

On 2026-12-08, `bc826b081` removed full cited crosswalks from each `nerc_cip_requirement` result because R2 and R1 payloads of 130KB/181KB caused the 64KB budget to replace the second requirement with an empty message (`git show bc826b081`). The current context-budget code still separates observed source facts from text retained for quote grounding (`portal/platform/inference/router/compliance_quotes.py:141-180`), which is necessary after that class of loss.

This means “the model said not found” must be decomposed into store holds text → tool returned it → router retained it → model read it → answer used it. Replacing the model cannot repair the first three losses.

### 7.3 Quote checks prove substring provenance, not claim support

`ComplianceQuotes.clean` checks whether each normalized quote is a substring of any retained source and otherwise removes quotation marks (`portal/platform/inference/router/compliance_quotes.py:182-196`). Notices are appended for positive results and missing quote evidence (`portal/platform/inference/router/compliance_quotes.py:198-213`). This blocks some fabricated quotations but does not show that the quoted clause supports the adjacent claim, covers all obligations, or comes from the correct side/document.

The inverse quote resolver has the same fundamental limit: it finds matching sections, including ambiguity, but never evaluates entailment (`portal/modules/compliance/core/citation_by_quote.py:102-145`). The batch reader's own quantity checker documents false positives on valid arithmetic contrasts and false negatives on unattributed wrong quantities (`portal/modules/compliance/core/reader.py:376-400`). More substring rules are not the answer.

### 7.4 Seat settings and long prompts are being used as substitutes for a stable contract

The current reading workspace is Qwen3.6-35B-A3B at 131,072 context and temperature 0.7 (`config/portal.yaml:3216-3228`). On 2026-11-27, `e3cd1d1ec` moved the then-Gemma seat to temperature 0.0 and banned Markdown tables to prevent paraphrased list quotes; `f4c15d615` changed the seat to Qwen3.6 the next day, restoring its model-card sampling. The current inline prompt has 50+ lines of retrieval/citation procedure and conflicting pressures to be bounded yet complete (`config/portal.yaml:3266-3321`). This history supports a code-owned output schema and server-selected evidence spans over further prompt-rule rounds.

### 7.5 The existing obligation machinery is valuable but not universally correct by construction

Atoms carry verbatim clauses and explicit/inherited modality, and declared lists become AND/OR groups (`portal/modules/compliance/core/obligations.py:1-23`, `portal/modules/compliance/core/obligations.py:267-344`). Result contracts require both-side anchors for supported/contradicted atoms and a boundary proof for absence (`portal/modules/compliance/core/determination.py:133-171`). Deterministic arithmetic is restricted to source-verified SAME links and rejects disjoint/mismatched operands (`portal/modules/compliance/core/gate.py:284-306`). These are exactly the checks to reuse.

Yet the decomposer also uses modal/cadence regexes and extracts only the first quantity in a candidate in the legacy gate (`portal/modules/compliance/core/obligations.py:32-46`, `portal/modules/compliance/core/gate.py:126-140`). There are concrete structural defects at this base: the alternative-group expression keeps only regions identical to the current region and therefore assigns `1` to each declared list (`portal/modules/compliance/core/obligations.py:303-318`), while the sentence-boundary regex can split after the final period of a dotted item number (`portal/modules/compliance/core/obligations.py:44-46`). RuleArena warns that one missed conditional can invalidate the whole answer ([source](https://arxiv.org/html/2412.08972v2)). Decomposition therefore needs source-span coverage accounting and human/model review, not trust because it is deterministic; the current atoms cannot be wired into chat as authoritative structure without first proving group identity and complete span assignment on the real register.

### 7.6 The evaluation instrument needs evidence-dependence and counterfactual tests

The WFE checker correctly moved from model-reported closure to tool receipts and requires ground-truth sections for scored recall (`live/wfe/checkers.py:616-644`, `live/wfe/checkers.py:687-749`). However, the main product suites ask for fixed JSON labels (`live/wfe/suites/reading_production.jsonl:1-4`) while the actual conversation asks for prose with quotes (`config/portal.yaml:3308-3314`). Format compliance is not conversational correctness.

Correct answers may come from parametric knowledge. Evidence ablation, wrong-text substitution, missing-one-obligation, and quote-swap tests are required. BAR's scoring change without changed responses demonstrates why checker validity comes first ([source](https://arxiv.org/html/2611.07042v1)).

## 8. Proposed design — question-scoped obligation worksheets

### 8.1 One source-anchored contract for every answer

A **Worksheet** contains:

* question and mode (`explain | compare | applicability | logical-query | gap-analysis`), valid-at/known-at clocks, and declared document scope;
* register-selected requirement/Part identities and applicability material;
* obligations as a tree of atoms, each with exact store-owned `section_id`, character offsets, source role, and optional AND/OR/condition/exception/dependency metadata;
* operator candidates retrieved independently for each atom, including approved/proposed links and unlinked retrieval hits;
* per-atom judgments: `supported | contradicted | partially-supported | not-addressed-in-complete-scope | unresolved`, governing/operator slice IDs, rationale, and competing readings;
* coverage ledger: retrieved/read/deferred/truncated/unresolved IDs and the exact reason for each;
* final response claims, each linked to judgment IDs and store-owned slices.

The model never types long IDs or invents quotes. It chooses slice IDs from short, per-worksheet handles. The renderer resolves handles and inserts the exact stored text and human citation. Unknown or ambiguous handles fail closed.

### 8.2 Conversation, end to end

1. **Resolve the question before retrieval.** Code detects exact addresses structurally and uses the register. A model extracts only unresolved semantic intent (comparison, obligation interaction, applicability) and proposes document scope for user confirmation when needed.
2. **Build the governing bundle.** Use existing bitemporal resolution and structural assembly. Read lead-in, every relevant Part, definitions, explicit references, applicability, Measures/GTB with roles preserved. Never let Measures become new duties (`portal/modules/compliance/core/result_contract.py:102-127`).
3. **Enumerate obligations with coverage accounting.** Reuse `obligations.decompose` as a candidate parser, then require every governing character span to be either assigned to an atom or explicitly labeled non-duty/context/unparsed. A model reviews ambiguous modality, conditions, exceptions, and cross-references; deterministic code preserves alternatives and dependencies.
4. **Retrieve per atom, not only per requirement.** Start with approved mappings and structural links, then dense+sparse search using the atom's action/object/condition. Search each operator side independently; do not let the standard's words dominate. Record candidate pool and unread/deferred items. For direct explanation, no operator retrieval is required unless asked.
5. **Judge atoms in their dependency context.** The model receives one governing atom, its parent/lead-in/reference text, and a bounded candidate set; an `ANY_OF` choice group is judged as one unit so its alternatives cannot become accidental `ALL_OF` duties. One judgment may cite multiple operator slices when an activity and its cadence or condition live in sibling sections. It must select supporting and contradicting slices or say unresolved. “Not addressed” is legal only when code certifies the declared corpus search completed with no unread candidates. Lexical restatement of the governing duty is surfaced as a cue to seek implementation-specific procedure evidence, not automatically classified as either compliance or noncompliance.
6. **Compose explicitly.** Code evaluates only explicit AND/OR and numeric/date/set constraints. Directional arithmetic reuses `compare_aligned`; unknown semantics stay unresolved. A requirement is never FULL when an atom is missing, contradictory, or unread.
7. **Falsify the draft.** A local entailment model can flag `claim does not follow from slice`, wrong-side evidence, and missed counterevidence. It cannot upgrade a judgment, decide whether restatement satisfies a procedure requirement, or interpret an exception. A second model review occurs only on conflict, not routinely.
8. **Render from accepted judgments.** Prose answers include exact store slices beside each claim, distinguishing duty, interpretive material, operator procedure, assumption, and unresolved scope. No quotation marks are needed as a transcription test: the renderer owns the quote.

### 8.3 Gap analysis is enumeration plus rollup, not a larger chat turn

* Enumerate every applicable Part in the selected requirement/standard and date. Applicability UNKNOWN remains its own result, never silently excluded.
* Run §8.2 per Part with a global candidate index shared across atoms to avoid duplicate retrieval, but independent per-atom judgments.
* Emit an atom matrix with counts `supported / partial / contradicted / not-addressed / unresolved / not-applicable`, plus exact evidence and unread frontier.
* A **confirmed documentary gap** requires complete declared scope and no addressing candidate. A weaker or contradictory procedure is a different finding. Missing implementation evidence is not inferred from missing procedure text.
* Return a concise analyst summary first and the complete per-atom appendix second. Never certify operational compliance.

### 8.4 Answering “how do two requirements interact?”

Build a dependency graph from explicit Part references, shared definitions, shared actor/population, conditions, and exceptions. Retrieve both governing bundles independently. The model states the candidate relationship (`both required | alternative | exception | narrower population | temporal dependency | conflict | no textual interaction`) with slices on both sides. Code checks only explicit references and compatible arithmetic; otherwise both readings are shown. This avoids the current prompt-only “retrieve separately” instruction becoming another free-form legal inference (`config/portal.yaml:3029-3037`).

### 8.5 Evidence dependence by construction and by test

Construction: final claims can only be rendered from worksheet judgments linked to store slices. Test: for a sample of real conversations rerun with (a) governing quote removed, (b) operator quote swapped for another duty, and (c) one list item omitted. Correct behavior is a changed/unresolved answer in (a)–(b) and lower obligation coverage in (c). If answers do not change, the model is using parametric memory or the grader is broken.

### 8.6 Transport and latency on one Mac

Separate retrieval from judgment. Native tool calls first settle the authorized evidence packet; structured judgment then runs as a **buffered, toolless** phase, and code renders the resulting worksheet to both streaming and non-streaming clients. The current stream loop changes tool offers and arms toolless finalization across hops (`portal/platform/inference/router/streaming.py:2111-2134`), while Ollama's `response_format` translation is an independent request mapping (`portal/platform/inference/ollama_native.py:217-224`). Neither fact proves that schema-constrained judgment and required tool calling compose on either engine. Verify the two phases independently; never regex-parse broken prose into apparently valid judgments.

Use the existing compliance reading seat, one model call for intent/decomposition review and one batched call per small group of atoms, rather than a three-seat council. Cache governing bundles and operator candidate sets by revision+question scope. Direct one-Part questions should require at most two semantic calls; requirement rollups run asynchronously if they exceed a short interactive budget. Entailment runs only on contested claims. Keep retrieval and arithmetic local/deterministic; no extra 35B resident seat. Any small verifier starts in process or on an existing local runtime in shadow mode; a new host service/port is justified only after measured value and admission cost.

## 9. Keep / replace / remove — compliance

| Current component | Decision | Reason |
|---|---|---|
| Bitemporal repository, register, section identities, `reading_assembly` | **Keep** | Structural source selection and explicit omissions are the correct foundation (`portal/modules/compliance/core/reading_assembly.py:1-25`). |
| `compliance_read`, `compliance_requirement`, predicate-pushdown search | **Keep, expose per-atom scope** | Exact text and bilateral candidate pools are necessary (`portal/modules/compliance/core/search_service.py:119-187`). |
| `obligations.py`, `determination.py`, `constraints.py`, aligned arithmetic | **Keep with coverage proofs** | Good anchors/contracts, but decomposition must account for unparsed text and conditions. |
| Batch `assessment.assess_part` | **Extract reusable worksheet/judgment services; do not call whole batch per chat turn** | It contains the right judgment concepts but also alignment+council overhead (`portal/modules/compliance/core/assessment.py:477-511`). |
| `citation_by_quote.py` and `ComplianceQuotes` | **Keep as final safety net, replace as primary citation mechanism** | Substring provenance is necessary but not claim support (`portal/platform/inference/router/compliance_quotes.py:182-196`). |
| Long interactive retrieval/citation prompt | **Replace with a small worksheet schema and renderer instructions** | Code should own scope/coverage; current prompt is an unstable second program (`config/portal.yaml:3278-3321`). |
| Routine council in interactive chat | **Remove from this path; retain optional targeted second reader** | No isolated evidence justifies routine cost; conflicts need targeted review. |
| Fixed FULL/PARTIAL/NONE-only conversational output | **Replace with per-atom determinations + explicit unresolved** | Current prose instruction itself rejects the fixed taxonomy (`config/portal.yaml:3033-3038`). Preserve FULL etc. only as rollup projections. |
| Derived prior answers as evidence | **Remove from governing/operator evidence pools; retain as labeled notes** | A prior answer is not source text (`portal/modules/compliance/core/reader.py:35-40`). |

## 10. Live kill/confirm measurements before building — compliance

### C0 — Validate the instrument before touching the model

Run the existing production reading suites through the real Pipeline three times, both streaming and non-streaming:

```bash
WFE_ENGINE=pipeline uv run python -m live.wfe.runner \
  --workspace auto-compliance::reading \
  --suite live/wfe/suites/reading_production.jsonl \
  --sandbox "$PORTAL_DATA_ROOT/wfe/open-design-reading"
```

Also run the real natural-language cases from current operator history (two-requirement comparison, choice/list, interval, applicability, and one whole-requirement gap analysis). Independent graders receive only the question, store truth, and response—not the intended model conclusion.

* **Pass to proceed:** grader agreement with blind analyst judgment ≥0.8 Cohen's κ and every disagreement explained.
* **Kill checker-led design:** κ<0.8 or format-only checks materially disagree; repair the measurement first, as BAR warns.
* Record exact correctness, atom recall, quote correctness, quote-to-claim support, wrong-side citation, false absence, evidence-dependence, and latency. Do not use one aggregate score.

### C1 — Trace every present-requirement loss through the five handoffs

For `CIP-007-6 R2 Part 2.2` plus the second requirement from the 2026-12-08 failure (`CIP-010-4 R1 Part 1.1`), capture store rows, MCP payload, post-budget tool message, model-visible context, and final claims.

* **Pass:** both exact governing texts appear intact at every handoff and every atom is represented in the response worksheet.
* **Kill model/prompt work:** any upstream loss remains; fix transport/assembly first.
* **Kill the current bounded-packet premise:** the packet omits a required atom, lead-in, exception, or linked operator section even though the store holds it. Structural per-atom assembly replaces it.
* **Decomposer gate:** for every selected governing Part, diff normalized source characters against atom/context/unparsed assignments, require distinct alternative-group identities, and inspect dotted numbered items and choice lead-ins. Any shift, collision, or unexplained source span blocks structured judgment and falls back to the exact addressed source plus `decomposition-unavailable`; it is not repaired by an entailment model.

### C2 — Measure retrieval recall per atom against approved mappings

Using only previously approved mappings as labels, freeze a time-ordered holdout. For each governing atom compare (a) current requirement-level search/packet, (b) structural links alone, and (c) per-atom dense+sparse retrieval.

* **Confirm per-atom retrieval:** recall@10 improves by ≥10 absolute points or matches current with ≥30% less context, with no loss of approved-link precision.
* **Kill it:** no recall/context benefit on the holdout; use structural packet + direct full reads instead.
* **Absence gate:** every false `not-addressed` traces to either a truly empty completed candidate pool or is counted as an error, never hidden as UNRESOLVED success.

### C3 — Test evidence dependence before designing around it

For 20 correctly answered real cases, rerun the same model with governing text removed, negated where that produces a coherent counterfactual, operator evidence swapped to a different duty, and one required list item omitted. Keep decoding/settings fixed and grade the answer's dependence on the changed evidence, not only its original label.

* **Pass:** ≥90% change to unresolved/wrong-evidence warnings or the counterfactual judgment as appropriate, and omitted items reduce atom coverage.
* **Kill “grounded” claim:** correct answers persist despite removed/swapped text; the product is parametric-answer decoration and needs constrained rendering before any seat comparison.

### C4 — Calibrate the local entailment falsifier on real judgments

Have analysts label at least 100 actual claim/slice pairs across duty, permission, exception, quantity, choice, wrong-side, and unrelated-text cases. Compare MiniCheck-style local candidates with the compliance reading model, but do not change seats as part of this experiment.

* **Use entailment only as a blocker:** ≥0.95 precision on flagged unsupported claims with useful recall and zero systematic failure on permission/exception classes.
* **Kill entailment gate:** any deontic class has unreliable flags or false rejection >5%; keep human/model comparison and deterministic checks only.
* **Never use as approver:** this experiment cannot establish legal satisfaction by itself.

### C5 — Price a one-Part worksheet end to end

Build no production code. Use the existing tools to assemble the Part, atom candidates, and operator candidates manually through a read-only analysis script, then issue at most two model calls through the current reading seat.

* **Pass:** median ≤60 s and p95 ≤120 s for direct one-Part responses, all atoms and evidence present, peak memory leaves the current engine healthy.
* **Adapt:** batch atoms more aggressively or make gap analysis asynchronous; do not remove obligations to meet latency.
* **Kill interactive full-gap premise:** whole-requirement analysis cannot remain responsive; return run ID + incremental worksheet results while direct conversation stays synchronous.

### Under-one-day build slices

1. **Read-only worksheet projector:** turn existing assembly output into atoms/evidence/coverage records and print unassigned governing spans; no answer changes.
2. **Renderer-only slice:** accept existing model prose plus slice handles, replace model-typed quotes with exact store text; prove quote fidelity and wrong-handle refusal on live conversations.
3. **One-Part vertical worksheet:** direct explanation + procedure comparison for R2 Part 2.2, no council; require all atoms, both-side citations, evidence-dependence, and <120 s.
4. **Negative-claim gate:** convert `not found` to `not-addressed` only when candidate/read closure is complete; rerun the two-requirement failure and all present-text cases.
5. **Deterministic scalar checks:** bind interval/date/set comparisons to source slices; include stricter-than-required and incomparable cases, with all uncertain arithmetic left unresolved.
6. **Whole-requirement async gap worksheet:** enumerate all Parts, stream per-atom results, and prove no omitted Part/atom and exact rollup counts on one requirement.
7. **Held-out conversational acceptance:** unseen operator questions, three independent runs, independent graders; publish exact answer correctness, atom recall, citation support, evidence-dependence, false absence, latency, and flip rate. No promotion on quote fidelity alone.

---

# 11. Challenges to the orchestrator's current conclusions

1. **“The model-led investigator is where recall comes from, and the problem is promotion, stability, time and memory.” — only partly supported.** Model-led raw querying overcame the old sampler's acquisition ceiling, but the current evidence does not isolate recall from case construction, and two public BOTS windows do not establish transfer. Coverage is still implicit in the investigator, so acquisition remains a first-class problem. Promotion/stability/time are real; memory is not yet established as a cause of the remaining misses.
2. **“Analyst-verdict memory is the missing piece.” — unproven and currently the wrong priority.** The store and calibrated similarity already exist; the integration and live analyst-decision population are missing. S3 and the memory-shadow A/B must show both useful memory and a live benefit. Otherwise exact prior-entity hints are enough and the first-order work remains evidence closure, case purity, and cost.
3. **“Compliance should render answers from per-obligation structured judgments checked by code and a local entailment model.” — agree with the first half, qualify the second.** Per-atom judgments and code-owned rendering follow directly from the current bypass and RuleArena. Code must also own candidate/read closure and source-span decomposition coverage. A local entailment model is only a calibrated falsifier, never a legal approver; C4 can kill it without weakening the architecture.
4. **“More fresh challengers improve confidence.” — not a conclusion the evidence supports.** Existing gates are valuable, but fresh contexts do not recover omitted evidence and independent MAS results show verification/coordination overhead. One neutral audit plus targeted adversarial reading is the default to test.
5. **“The old statistical hunter should simply be discarded.” — nuanced.** Its fixed product head should go, but cheap generic aggregates and detections still provide recall seeds and negative controls. The design is not model-only; it is model judgment inside a code-owned acquisition frontier.

# 12. Deferred-note comparison

Read only after the independent design was committed as `f615bfe75`. The other lanes' register probes and live claims were not rerun here; I distinguish their evidence from the code facts I checked at this base.

## 12.1 Agreements and disagreements, note by note

| Deferred note | What I retain | Where I disagree or require a kill gate |
|---|---|---|
| `APPROACH_COMPLIANCE_HUNT_20261208.md` | Keep native evidence access, row-grounded rulings, the store, and transport repairs; a surviving quote and intact requirement identity are necessary checks (`docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md:79-119`). | “Keep the evidence loop, rewrite the act rule” is too narrow. A verdict-rule A/B is cheap and worthwhile, but it cannot repair omitted acquisition or prove case stability. “Do not add a retriever” is also not yet proven: per-atom operator recall has not been measured (`docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md:79-95`). S0–S2 and C2 decide these empirically. |
| `APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` | Correctly identifies the remaining pooled-quote, post-hoc-footnote, sampling, and large-packet problems; detections and existing graph/baseline code are useful unprivileged leads (`docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md:117-147`). | Detection-first is appropriate for alert triage, not as the basis of blind hunt. The estimated sub-hour hunt and preserved key recall are unproven. RAGTruth F1 and an estimated Apple-silicon latency do not justify making NLI a deontic decision gate; C4 can reject it. |
| `DESIGN_BLEND_CLAUDE_20261208.md` | Strong shared candidate→gate→ledger framing, exact-side quotes, completeness, and analyst-owned precedent (`docs/research/DESIGN_BLEND_CLAUDE_20261208.md:134-174`). | Memory is not established as the prerequisite for stability or recall, and “retrieval is solved” overstates the evidence after the observed store→tool→budget losses (`docs/research/DESIGN_BLEND_CLAUDE_20261208.md:121-154`). A confirmed precedent should retrieve context and trigger contrast, not require new source rows before a corrected interpretation can disagree; the latter can entrench an early mistake. |
| `DESIGN_BLEND_KIMI_20261208.md` | Closest architectural match: evidence-carrying leads, reserved budgets, explicit candidacy/coverage, two-sided reviewed memory, alert consequence investigation, and a bilateral claim lattice (`docs/research/DESIGN_BLEND_KIMI_20261208.md:103-171`, `docs/research/DESIGN_BLEND_KIMI_20261208.md:504-642`). | This open design narrows the build order further: ledger and absence gates precede graph/cousin expansion; memory stays shadow until its live population and benefit exist. The earlier design also lacked a concrete no-tools control and the now-confirmed decomposer/tool-phase cautions. Those omissions are corrected here rather than defended because they were mine. |
| `DESIGN_HUNT_BLEND_20261208.md` | A detection is one cheap bit, learned normality and graph context are leads, and only analyst disposition creates confirmed/benign knowledge (`docs/research/DESIGN_HUNT_BLEND_20261208.md:3-7`). | The composed spine has no published or Portal live evaluation, as the note itself says. Entity/path gating can discard a real content-only or cross-identity step; the evidence frontier must retain such cases and name unexplored regions rather than making path connectivity a promotion prerequisite. |
| `DESIGN_BLEND_SOL_20261208.md` | The strongest refinement to the worksheet: dependency bundles rather than isolated quotes, one-to-many support, explicit side-unavailable/deferred states, shadow verification, and separate proof of streaming/fallback-engine behavior (`docs/research/DESIGN_BLEND_SOL_20261208.md:101-145`). | Adopted in §8.2 and §8.6. I would not make the historical 14/18 or fixed latency envelope the promotion definition: grader validity, evidence dependence, and atom coverage come first, with latency reported against a fresh paired incumbent. |
| `DESIGN_BLEND_NEON_20261208.md` | Typed policy-graph roles, bounded packets, per-side provenance, and explicit unverified output are the right ingredients (`docs/research/DESIGN_BLEND_NEON_20261208.md:245-319`). | The assertions that generic NLI catches AND/OR choice errors and restatement-only implementation claims are not established by RAGTruth. Its `<100 ms` Apple-silicon figure and new verifier service are unverified locally; do not allocate a port or make the verifier load-bearing before C4. |
| `DESIGN_BLEND_CARBON_20261208.md` | Its four compliance cautions materially improve this design: numbered-item/group decomposition, tool/schema interaction, choice groups with sibling evidence, and restatement echo (`docs/research/DESIGN_BLEND_CARBON_20261208.md:313-330`). I independently confirmed the group-ID and sentence-regex hazards and the separate tool/response-format paths. | Reject an automatic `restates_only` legal verdict from a fixed shingle threshold. Restatement can be inadequate implementation evidence, but the required documentary mechanism is question- and clause-dependent; code should surface the echo and missing mechanism, then render unresolved or analyst-reviewed judgment. Also reject the proposed `:8949`, memory, and latency numbers as premises rather than measurements. |
| `DESIGN_BLEND_ORCACYBER_20261208.md` | Correctly emphasizes that `core/review/` already implements calibrated similarity and verdict anchors, and makes spine unit coverage a falsifier rather than a promise (`docs/research/DESIGN_BLEND_ORCACYBER_20261208.md:35-50`, `docs/research/DESIGN_BLEND_ORCACYBER_20261208.md:524-528`, `docs/research/DESIGN_BLEND_ORCACYBER_20261208.md:765-792`). | Do not promote the review spine to the front half before that coverage measurement. Even perfect calibration over sampled units cannot recover events absent from those units. The shared frontier remains primary; spine/review output is one seed family and memory integration remains an A/B. |
| `RESEARCH_EXTERNAL_ORCH_20261208.md` | The no-tools control and external harness are important omissions in the initial draft; S-1 now adopts both. Whole-window aggregates also belong in the frontier, and the note's live 6.1-second aggregate is a useful orchestrator receipt, not one reproduced here (`coding_task/RESEARCH_EXTERNAL_ORCH_20261208.md:5-25`, `coding_task/RESEARCH_EXTERNAL_ORCH_20261208.md:44-45`). | HESP remains simulated-prerequisite evidence, not a reason to replace native model-led SPL discovery wholesale. “Formalize each requirement once and execute” is not the safe default: Logic-LM shows formalization itself is a bottleneck, and natural-language exceptions/applicability cannot be silently converted into authoritative Python. Start with explicit AND/OR and arithmetic only; any broader code-as-auditor arm requires independent formalization fidelity and counterfactual review. The orchestrator's snippet-only ComplianceNLP/Code-as-Auditor numbers remain unverified here and are not design premises. |

## 12.2 What the comparison changed

1. Added **S-1 no-tools and Sec-ACE cross-checks** instead of merely warning that BOTS may be contaminated.
2. Added the concrete **alternative-group/numbered-clause decomposition gate** and exact-source fallback to §7.5 and C1.
3. Changed per-atom reading to **dependency-context judgment**, preserving `ANY_OF` groups and multiple sibling operator slices.
4. Made structured judgment a **buffered toolless phase**, with engine capability proven separately from native retrieval.
5. Added **restatement echo as a review cue**, while rejecting both generic entailment and a fixed lexical threshold as legal approvers.
6. Kept the original priorities where the deferred notes did not supply contrary evidence: acquisition/coverage before memory, one neutral audit before routine councils, and no new verifier service before a live falsifier experiment.

# 13. Acceptance scorecard (single definition for every later run)

| Dimension | Security required receipt | Compliance required receipt |
|---|---|---|
| Correctness | strict B+P step recall and case purity, independently graded | per-question and per-atom correctness, independently graded |
| Evidence | raw openable rows for every step; observed→submitted ratio | exact store slices and claim-to-slice support |
| Coverage | region/query/truncation/unexplored ledger | governing-span, candidate, read, deferred, unresolved ledgers |
| Absence | quiet only when declared frontier closed | `not-addressed` only when declared candidate/read scope closed |
| Stability | repeated-run case/verdict Jaccard and flip rate | repeated-run judgment/quote/coverage flip rate |
| Cost | wall time, searches, rows, model tokens, evidence/minute | latency per mode, retrieval/model calls, memory pressure |
| Generalization | frozen held-out source family, keys revealed afterward | unseen real operator questions and counterfactual evidence ablations |
| Learning | analyst-decision-linked memory A/B, time-ordered | operator corrections linked to revisions; no self-promotion of derived answers |

A passing replay, format check, quote substring check, or model self-report is never sufficient for any row.
