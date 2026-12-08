# Portal design · Hunting and compliance with evidence that changes the next question

Design against `21e14c8527d4`, 2026-12-08. Code and history were inspected at this revision. Live figures below describe prior receipts. The proposed behavior and Mac working set are unverified.

## Hunt

### Served path and reusable parts

Pipeline first. Open WebUI's selected `security-reviewer` enters [chat_completions](../../portal/platform/inference/router/handlers.py#L1613). The workspace binds `investigation_start` to `security-investigator` and declares the challenge roster in [portal.yaml](../../config/portal.yaml#L2922). The native review MCP [starts, follows and reads](../../portal/modules/security/tools/review_mcp.py#L170) a job. [jobs._pipeline](../../portal/modules/security/core/investigator/jobs.py#L308) calls back through Pipeline with client-only tools, which the job executes. Pipeline owns engine routing and admission. An investigation's state belongs to the review job.

[team.bootstrap](../../portal/modules/security/core/investigator/team.py#L252) gets the estate/part inventory and starts investigators. [loop.instructions](../../portal/modules/security/core/investigator/loop.py#L329) exposes native read tools and numbered rows. [loop._fit](../../portal/modules/security/core/investigator/loop.py#L704) compacts the transcript and preserves routes back into evidence. [team._lead_session](../../portal/modules/security/core/investigator/team.py#L314) connects handoffs, and [follow-up sessions](../../portal/modules/security/core/investigator/team.py#L877) pursue findings. [SplunkEvidence](../../portal/modules/security/core/investigator/evidence_splunk.py#L529) scopes, executes and accounts for bounded native reads. [challenge.run](../../portal/modules/security/core/investigator/challenge.py#L191) opens fresh sessions with independent reads. [challenge._verdict](../../portal/modules/security/core/investigator/challenge.py#L517) derives placement and [replay.replay](../../portal/modules/security/core/investigator/replay.py#L151) re-derives the saved record. Replay can establish reproducibility of a decision from retained inputs. Accuracy and coverage require live reads and separate grading.

| Ingredient | State at the inspected revision |
| --- | --- |
| Bully hallucination bin | **Partial, wired.** Proposals and challenge rulings are retained, and the challenge grounds votes in session-owned results. A case can still occupy a decision queue. A formal per-claim promotion record with an independent disconfirming probe is absent. |
| Recorded negatives | **Partial, wired.** [Rulings](../../portal/modules/security/core/investigator/loop.py#L1650) and [qualified absence](../../portal/modules/security/core/investigator/challenge.py#L362) survive in the record. A scoped, expiring negative that the next job can use is absent from bootstrap. |
| Compounding knowledge | **Present elsewhere, unwired.** Bully has a [specimen ledger](../../portal/modules/security/core/bully/specimen_ledger.py#L49) and the former hunt has a [similarity lane](../../portal/modules/security/core/hunt/notables/similar.py#L373). The investigator entry point does not turn adjudications into a versioned retrieval input for future hunts. Bully truth-bearing ledgers stay behind the grading boundary. |
| Cousins | **Present elsewhere, unwired.** Bully has [multi-axis candidates](../../portal/modules/security/core/bully/cousin_engine.py#L182) and [sequence alignment](../../portal/modules/security/core/bully/series_cousin.py#L236). The old hunt had [peer rarity](../../portal/modules/security/core/hunt/notables/generators.py#L415) and embedding neighbors. Reuse the idea of separate axes and inspectable alignment. Their current inputs and calibration belong to their own instruments. |
| Cost per finding | **Partial, wired.** [jobs._cost](../../portal/modules/security/core/investigator/jobs.py#L499) exposes job cost. A cohort-level denominator of independently confirmed cases, including failed and zero-yield jobs in the numerator, is missing. |
| CROGL native sources, code in control, analyst deciding | **Wired within a bounded estate.** Splunk retains its native query and row semantics across indexes. [Scope enforcement](../../portal/modules/security/core/investigator/evidence_splunk.py#L776), session budgets, and grounded placement are code-owned. The review workspace gives the analyst verdict ownership. General cross-backend federation and durable analyst adjudication feeding the next hunt are absent here. |
| Detection signals | **Present elsewhere, unwired as a lead lane.** [detection_mcp](../../portal/modules/detection/tools/detection_mcp.py#L57) converts/validates Sigma, handles YARA, and provides a Splunk query tool. The separate fleet id [detections](../../config/portal.yaml#L577) resolves to [security/tools/detections_mcp.py](../../portal/modules/security/tools/detections_mcp.py#L76), the SPL library/search/validation/explanation surface. There is no `portal/modules/detections/` at this revision. Start with already emitted detections and their native references. The library can explain provenance without driving the hunt. |

The former path still contains [cadence and phase estimates](../../portal/modules/security/core/hunt/baselines.py#L61), [episodes](../../portal/modules/security/core/hunt/episodes.py#L49), [event references and an entity graph](../../portal/modules/security/core/hunt/graph.py#L44), and [multiple generators](../../portal/modules/security/core/hunt/notables/generators.py#L444). Its durable ideas are source ownership, counts with denominators, bounded budgets, provenance, and diversity. Its output ranking and sampled event graph are a poor substitute for native evidence.

### History and design consequences

| Observed attempt | Consequence for this design |
| --- | --- |
| November P2/P2F indexed hunt. The stopped lane at `594dc34b1` recorded six partial jobs. Four enterprise jobs hit the 2,000-search limit before saving leads. AWS saved leads and exceeded the fetch cap before cases. Historical checkpoint available via `git show 594dc34b1`. | Stream candidate and coverage checkpoints before exhaustive ranking. Reserve a separate evidence/challenge budget. Every capped or failed read is explicit. |
| Nov 18–19. The [botsv2 diagnosis](../hunt/BOTSV2_DIAGNOSIS.md) reported 1/15 at top 100 before repairs. Tail-biased sampling, unparsed role fields, and misfit filtering removed evidence upstream. `b947b840a` gave 2/15 @50 with burst deviation. `080f89314` gave 3/15 after correcting sourcetype ownership. The 5/15 result was frozen-embedding replay. [Open problem index](../hunt/OPEN_PROBLEM_INDEX.md) | Localize with indexed summaries, then recover whole bounded native windows. Preserve source/index/sourcetype and represent unknown parsing separately. A failing role hypothesis cannot drop a source. Reserve coverage for quiet activity and under-observed sources. |
| Nov 21–28. Acceleration probes, learned weights, notables and judges improved the instrument without securing portability. R3 E2 reachability failed, including 7/12 Kyoushi against ≥11/12. One Nov 28 botsv2 snapshot fell from 8/20 to 5/20 reachable. `3d9bf651c`, `e1ee6032c`, `aa1bed326` addressed verified judging, source-local spans and adaptive bursts. [Plan status](../hunt/PLAN_STATUS_20261128.md) | Distinguish indexed, read, surfaced, evidence-bearing and adjudicated. Measure losses at each transition. A failed acceleration probe falls back within budget or yields unknown. Avoid globally weighted top-K as the only path into investigation. |
| Dec 2–5 handover. `bf2f7a969` adds the investigator, dated Dec 3 in Git. `a0f8f3f89` removes orphaned review `hunt_*` tools Dec 5. The old engine still has code and post-handover edits. The first raw-loop attempt overfilled context with 64 KiB replies, aborted on oMLX, then stopped on an engine change. [Investigator introduction](https://github.com/ckindle-42/portal-5/commit/bf2f7a969) [Tool removal](https://github.com/ckindle-42/portal-5/commit/a0f8f3f89) | Treat Dec 2 as the design handover. Keep the current entry point and model pin. Bound rows, bytes, times and handoffs before prefill. Reuse small old primitives only after live attribution proof. |
| Dec 6–8. History, step grounding, cover, verdict and digest repairs (`ee0a57d1e`, `1fa0de491`, `f90a3e658`, `5a258fdbe`, `784b5a38c`). One high-effort attack-day receipt yielded 7/7 in case 1 after about four hours, yet 7 act+decide against ≤6 and replay failed on that run. Subsequent seal/effect patches need fresh evidence. [First research note](APPROACH_COMPLIANCE_HUNT_20261208.md) | Bind effect to current-window rows and evidence-bearing relations. Use the same accepted rulings for case and step decisions. Seal after final state, including hold. Report failed attempts separately from a proved effect and keep an unresolved possible effect visible for analyst review. |

The first approach note leaves cost and coverage largely with the investigator. The second makes the detection pre-pass a dependency and suggests a detection-hit recall bar, which would reward finding things already encoded by a rule. Its references to `_step_tally` and `_hostile_majority` identify real hazards at this HEAD. The latest outcome gate already checks a counted majority and admits `possible` toward `act`. Changing the tally alone cannot solve selection, source coverage or the semantics of possible effect. [First note](APPROACH_COMPLIANCE_HUNT_20261208.md) [Second note](APPROACH_COMPLIANCE_HUNT_NEON_20261208.md) [Outcome gate](../../portal/modules/security/core/investigator/challenge.py#L494)

### Proposed investigation

```text
Scoped native Splunk census + pre-window history
  |-> source/entity phase and peer summaries -> novelty leads ----+
  |-> existing detection records -> rule-labelled leads ---------+
  |-> rotating source and quiet-window reads -> discovery leads --+--> bounded work queue
  |                                                              ^         |
  |     approved, versioned positive + negative examples --------+         v
  +---- native evidence <--- bounded pivots <--- model investigator <--- lead cards
           |                                      |     ^
           +--> entity and ordered-event graph ---+-----+ new/divergent cousins
                                                  |
                                  claim + expected counter-evidence
                                                  v
                                   independent live challenge
                                                  v
                      replayable receipts -> analyst adjudication
                                                  |
               approved outcome + limits -> next-run examples and probe order
```

1. **Learn description before deciding meaning.** Census first by native source ownership and observed time. Use pre-window history from the same authorization scope, excluding the target window. Derive source-local templates and candidate entity bindings from field value stability, recurrence, cross-row joins and raw examples. A model may propose a meaning for an observed field. Code checks support on held rows and keeps ambiguous values source-namespaced. Measure per-source/hour and per-entity/template counts and transitions. Compare against source cadence and peer denominators with robust quantiles, backing off from entity to source for sparse history and marking that result cold. Record independent history quality. Freeze the snapshot for the run and keep suspicious or unresolved windows out of the ordinary-example pool until review.
2. **Allocate searches to questions.** Give novelty, existing detections, neighbors of prior reviewed cases, and rotating coverage each a bounded allowance. A lane can lend unused slots after its first coverage pass. Cap repeated leads per source/entity and coalesce duplicate observations without counting correlated hits as corroboration. Save purpose, native predicate, expected rows or denominator, source ownership, and query cost. Keep small native windows whole when possible. Code reserves fresh probes for the challenge before the investigator spends its allocation. The model chooses among bounded pivots and suggests the query that would separate competing explanations. Exhaustion returns partial coverage rather than a normal finding.
3. **Use cousins to pick a discriminating pivot.** Compare candidate neighborhoods separately by template and transition shape, time/cadence, entity relationships, and ordered edges. Use capped nearest candidates per axis and explain the alignments and omissions. Give the model the closest supported hostile analogue and the closest reviewed ordinary analogue where available, with a description of where they diverge. A known ordinary neighbor can send the next read to the missing discriminator rather than another broad repeat. A novel sequence can lead even at low volume. Graph nodes retain source namespaces and evidence pointers. Edges distinguish same-event co-occurrence, time order, and identity corroborated by an independent native observation. Concurrent or weakly linked events remain ambiguous. Learned adjacency proposes a pivot. Causal assertions require stronger native support.
4. **Promote evidence, then capture the result.** All model claims start provisional. The challenger reads independently and records the probe, whether it completed, what each cited row supports, and what competing explanation remains. Code enforces time scope, ownership, supported path links, and counted-vote eligibility. A historical row contextualizes a case. Current-window effect must have current-window support. Use `act` as an evidence-backed recommendation for analyst authorization, with ambiguous possible effect at `decide`. The analyst can confirm, reject, or leave open. Persist outcomes by stable evidence and scope identity, with an append-only revision, revocation, source/version, expiry and coverage. Retry is idempotent. An analyst-confirmed rejection is a bounded negative about a claim under the recorded conditions. A failed query is unknown. A later job can reuse a negative's discriminator when conditions match and can reopen when drift, a new native link or a contrary observation invalidates it.

For example, an unfamiliar source can surface a low-volume entity whose usual sequence changes, even when no detection fires. An unusual ordered edge plus a cousin's familiar prefix sends the investigator to the first diverging native window. The grounded challenge can separate a genuine observed effect from a changed collector or a routine alternate sequence. This is a proposed behavior. The controlled proof requires incremental, independently graded yield with the detection lane disabled. A detection hit takes the same path through native recovery and challenge. If it establishes only an attempted action and adequate subsequent reads demonstrate no effect, preserve that bounded negative and its evidence. Incomplete follow-up remains undecided.

Code owns authorization, allowlisted read-only adapters, query budgets, evidence identities, clocks, replay and failure states. Models decide interpretation and propose disconfirming observations. Analysts own adjudication and response. The work here is defensive analysis of existing telemetry. Use one admitted local generation seat at a time. Begin with a proposed 16k-token working context per session, two outstanding native searches, disk-backed graph partitions and a reserved challenge slice of the overall job budget. Treat these as experimental caps, with no seat change or simultaneous fit assumed. Capture memory guard exits, swap/headroom, bytes, prefill, generated tokens, query counts, elapsed time, and analyst minutes per verified case. Keep zero-yield runs in the ledger and report their cost with a zero denominator. Cap/time failures count against coverage, and active controls precede any larger context trial.

### What the sources change

- [Bully](https://blog.zsec.uk/bullyingllms/) informs claim promotion, defeasible negatives and cost accounting in `investigator/jobs.py:_save` and `_cost`. The public URL could not be retrieved here. The supplied concept source §Campaigns, §Knowledge Loop and §Cost Calculations is the basis used. Its six disproven initial findings and estimated £5,000 per CVE at API rates are author anecdotes from a different domain. They make the denominator worth carrying, and provide no Portal forecast.
- [Crogl's federated search](https://www.crogl.com/product/federated-search) and [product overview](https://www.crogl.com/product) describe querying data in place and a graph/orchestration layer. Retain that split in `evidence_splunk.py` and `team.bootstrap`. Vendor descriptions leave the exact decision and replay implementation unverified. Add no second query backend for this proof.
- [KAIROS](https://arxiv.org/abs/2308.05034) learns graph behavior and reduces anomalous edges to investigation graphs using whole-system provenance. Borrow bounded edge neighborhoods at `core/hunt/graph.py:build`. Splunk co-occurrences have weaker semantics than kernel provenance. Keep the edge evidence type and omit its GNN from this slice. [Drain3](https://github.com/logpai/Drain3) motivates optional bounded template mining at the same graph input. Template clustering never excludes a raw row from eligibility.
- [Efficient Nonmyopic Active Search](https://proceedings.mlr.press/v70/jiang17d.html) allocates a finite labeling budget across exploration and exploitation. Its experiments span drug discovery, materials and citations. Borrow the budget principle at `team.bootstrap` and `team.search_limit`. Start with distinct allowances and count empirical yield. Skip its Bayesian optimizer absent suitable probability estimates.
- [ATHF](https://github.com/Nebulock-Inc/agentic-threat-hunting-framework) already documents searchable hunt memory and a case that used behavioral evidence and signature checks. Borrow durable case and negative records at `jobs._save`. Its existence rules out calling hunt memory novel. The surveyed sources provide no published equivalent of this specific coupling: both hostile and ordinary cousin evidence choose the next discriminating native read, the same replayable evidence gates promotion, and only an adjudicated scope-bounded outcome can back-propagate to future query allocation. Exhaustive novelty is unverified.

### Hunt slices and live decisions

Seal an incumbent and each candidate separately. The proof matrix for every slice is real multi-index Splunk, with an attack anchor on botsv2 2017-08-24 UTC, quiet anchor on 2017-08-21 UTC, and a genuinely unseen source held out of template design/calibration and prior case retrieval. Pick the unseen source and its comparator windows before execution, without using attack labels. Give it a source-native independent review of a sample of rows and coverage. Use opaque aliases where feasible and record public-corpus exposure risk. No grader input reaches the job, and key scoring occurs against immutable receipts. Report both same-case key coverage and case counts. Compare equal budgets, including caps/timeouts, with one admitted run at a time. Set a proposed full-journey cap of five hours per window and stop/report an incomplete run at the cap. Three sequential windows leave time for review within a day. After acceptance, revert a failed slice's feature selection and retain receipts. Stop increasing complexity when a slice gives no incremental signal.

| Slice | Change and ownership | Live receipt and decision |
| --- | --- | --- |
| H1 · Native summaries and protected proof budget | Add a bounded source/entity+time census and a rotating quiet-window probe at `team.bootstrap`. Keep investigator, challenge and replay. Borrow only baseline/episode primitives and source ownership checks. Leave old notables and ranking inactive. | Compare captured source coverage, native evidence yield by first hour, admitted windows and exact cap reason. On the full matrix require all 7 attack items connected in one proved case, ≤6 attack act+decide, ≤1 quiet act and consistent replay. Any missed key is traced to absent, unread, unlinked or rejected evidence. A faster miss fails. |
| H2 · Cousins and detection leads | Add a bounded graph view over observed rows, candidate links and both cousin types. Admit already emitted alert leads under an independent cap. Keep `loop` native evidence, model follow-up and challenge. Adapt `graph.py` event-reference concepts and `series_cousin` alignment. Leave old merged notables and peer-rare ordering inactive. | Compare detection-on/off against H1. On a no-hit positive require an observed novelty or cousin lead before the eventual native proof. Require provenance for each traversed edge, bounded query cost and no loss of H1 bars. Report blocked novelty if this matrix has no qualifying positive. An alert-only promotion fails. |
| H3 · Grounded outcome and memory | Finish counted-step/effect path in `challenge`; write reviewed outcomes beside the held receipt, loading an immutable projection at next bootstrap. Keep `replay` and compare with memory disabled. Leave `core/hunt` inactive except borrowed primitives. | For each window read two bounded passes or continue from independently captured comparable windows under the same total cap. Require a reviewed negative or positive to change a recorded next-probe choice, no loss of true coverage, and a drift/revocation check against native evidence. Compare searches/tokens and analyst cost per confirmed case. Where a suitable prior authorized adjudication is absent, the memory claim stays blocked. |

## Compliance

### Served path and failed assumptions

[Pipeline entry](../../portal/platform/inference/router/handlers.py#L1613) serves both [auto-compliance](../../config/portal.yaml#L3026) and its [reading variant](../../config/portal.yaml#L3175). The former is the broader conversation and can call `compliance_ask`; reading uses the bounded prompt and native tool loop. [Streaming](../../portal/platform/inference/router/streaming.py#L2097) and [non-streaming](../../portal/platform/inference/router/non_streaming.py#L1662) observe original tool facts, then apply [the result-byte budget](../../portal/platform/inference/router/tool_repeat.py#L497). [ComplianceQuotes](../../portal/platform/inference/router/compliance_quotes.py#L113) sees positive/failed reads and checks quoted text against pooled tool text. Its notices are useful for tracing broken delivery. They cannot establish attribution, applicability or interpretation.

The module can already [resolve requirement scope](../../portal/modules/compliance/core/search_service.py#L119), [read addressed sources](../../portal/modules/compliance/tools/compliance_mcp.py#L1813), and [return index, packet or material views](../../portal/modules/compliance/tools/compliance_mcp.py#L2195). [The register tool](../../portal/modules/compliance/tools/compliance_mcp.py#L161) already calls the obligation decomposer for Parts. [ObligationAtom](../../portal/modules/compliance/core/obligations.py#L52) and [expression_for](../../portal/modules/compliance/core/obligations.py#L355) preserve source offsets and choice structure. The engine's [reading material renderer](../../portal/modules/compliance/core/reading_material.py#L378) builds a per-turn [AnswerContract](../../portal/modules/compliance/core/answer_contract.py#L295) to resolve source handles. [The reader](../../portal/modules/compliance/core/reader.py#L685) has its own bounded loop and [citation verification](../../portal/modules/compliance/core/reader.py#L293). Those seams exist separately from standard Pipeline chat's pooled filter.

| History | Consequence |
| --- | --- |
| Sep 5–6 V3/V6 (`ae2f3ebdd`, `28937cf24`, `d2fdc3d31`, `038495682`). Typed policy graph classified premises and actor units, with applicability represented separately. Council used sealed listwise packets, code quorum and an exception pass. Analysis moved from cached to live. This machinery supported assessment but did not close the served conversational path. | Reuse reference edges to assemble relevant clauses, preserve separate applicability and exception roles, and keep version/as-of identity. Avoid requiring an assessment council for chat. Test the actual streamed answer. [Typed policy graph](https://github.com/ckindle-42/portal-5/commit/28937cf24) [Council](https://github.com/ckindle-42/portal-5/commit/d2fdc3d31) |
| Sep 14 `53c1b4b6d` replaced staged alignment/council/reporter with bilateral reading for assessment. In case 10, two of three seats called a dependent cadence fragment DIFFERENT while correctly binding both quantities. The filter dropped the very evidence of the gap. Reading both sides gave PARTIAL from all three, with two fully correct citation sets, as recorded in the source commentary. Sep 16 close-the-loop P6 separately logged a no-tool reply with no operator citations and no proposed edges. | Keep dependent fragments and governing duties in one obligation bundle. A model can compare an addressed clause and its supporting siblings. Scope coverage and same-duty classification cannot erase qualifying evidence. [Reading judgment rationale](../../portal/modules/compliance/core/reading.py#L1) |
| Nov 28 reading seat receipt in config, `ba29229e0`: 14/18 for Qwen3.6, 12/18 for Gemma, about 232 s at ~100k tokens. Dec 7 `cc241a0f6` promoted the bounded prompt and parent bound. | Keep a measured prompt/receipt budget and the pinned incumbent in the comparison. Long-context delivery can obscure interpretation failure and materially affects turnaround. [Seat record](../../config/portal.yaml#L3181) |
| Dec 8 `d1fe436ac`: a retrieved Part looked missing because a compact trace kept the first identity and the list count. The orchestrator recorded a successful QAT rerun. `bc826b081`: 130/181 KB crosswalk payloads spent the 64 KB tool-result budget, hiding the second result. The operator queue recorded both requirements in 140 s after the payload change, versus 490 s before. `98d30fc46` added truncation/refusal and missing-quote observability. | Distinguish resolution, transport, side validation, and displayed citations. Compact telemetry identifies the answer ledger and ordered part identities. The protected ledger carries the exact material and offsets needed for replay. Keep crosswalk identities and prose light on the chat path. [Receipt repair](https://github.com/ckindle-42/portal-5/commit/d1fe436ac) [Budget repair](https://github.com/ckindle-42/portal-5/commit/bc826b081) [Visibility repair](https://github.com/ckindle-42/portal-5/commit/98d30fc46) |

### Proposed answer path

```text
Question -> addressed version/scope -> authorized packet + obligation bundles
                                             |                      |
                                      source manifest       model proposes claims
                                             |                      |
                     targeted read of missing dependencies <- structural checks
                                             |                      |
                                             +---> source-validated spans
                                                             |
                              local support/contradiction score + coverage result
                                                             |
                                       one bounded reread/repair for affected ids
                                                             |
                             deterministic render -> user-visible claims and quotes
                                                             |
                        receipt -> reviewer-approved retrieval hints for later turns
```

Dispatch from a typed resolution result or structured request, preserving ordinary chat. Keep the store's retrieval, document snapshots and current reference graphs. Build one small packet around the addressed Part or parent, with regulator, operator, guidance and evidence as explicit sides or roles. Each obligation bundle carries a stable address, revision, time, expression, and IDs for dependency spans such as scope, exception, cadence and choice wording. If decomposition gives no atoms or its structural checks fail, show the exact addressed source and mark decomposition unavailable. Atoms can prompt interpretation where sound. Versioned typed links propose reads and remain distinct from citations.

Each model entry supplies the obligation ID, one claim and assessment, source span handles, and a short reason. Allow one-to-many support and citation of dependent fragments. For comparison require both sides or an explicit side-unavailable state. Separate “operator commitment is documented” from “execution is evidenced” and scope all no-match claims to examined authorized material. Code authenticates IDs, sides, hashes and offsets using the authorized source manifest. Validate the claim type, dependency closure and coverage before any verifier call. Keep withheld, deferred, budget-refused and absent separate. Charge the bounded packet by both bytes and prompt tokens before dispatch. If a second requirement cannot fit, return a structured deferred read and budget one scoped follow-up. A half-JSON or undelivered tool payload cannot become an empty result.

Run a local factual-support model in shadow first against a sealed bundle. Give it the reader's proposed affirmative claim and explanation, its side-labeled premise spans and applicable exception/condition. Check omitted qualifications and contradictory spans explicitly on the shared record. A verifier's answer is evidence for a repair or an unverified label. Review remains authoritative for control conformance. On a failed check, allow one shared targeted read/repair with named obligation IDs and fixed token and wall budgets. Render quotes directly from approved source slices. Report which claims remain unsupported or incomplete alongside the verified evidence. Use the same final rendering and publishing contract for server-sent events and non-streaming. Safe stream progress can indicate which scoped reads are underway. Hold substantive comparison text until checks complete.

Append an access-controlled record of the validated source set, model/backend, outcome, coverage and repair. If reviewed, retain proof-path hints by question intent, document versions and applicable scope. For example, an analyst-confirmed cadence gap teaches the next reader to retrieve the sibling interval before judging a parent. A failed search may guide a different follow-up inside the same authorized snapshot and cannot stand for absence. A new version, access change or revoked review invalidates the hint. Re-resolve the spans and re-evaluate each turn.

The blended-answer brief is a viable first branch for structured per-obligation judgment, side checks and bounded repair. I would widen its **evidence unit** to the dependency bundle while keeping the judgment small. Checking reasons against two isolated quotes risks repeating the September cadence severance and missing remote exceptions. Treat engine JSON schema on the final generation hop as a capability to verify on both routes. [Ollama translation](../../portal/platform/inference/ollama_native.py#L220) reads `response_format`. That does not prove preservation across tool hops or SSE on either engine. Scope the first proof to the served reading seat and do an explicit fallback-engine run before claiming parity. Run verifier and generator serially or measure a joint admission envelope. Prefer CPU/arm64 shadow verification with a capped batch and timeout. No extra host service is required to judge the first slice.

### What the sources change

- [LegalBench-RAG](https://arxiv.org/abs/2408.10343) scores retrieval of minimal relevant legal spans. It motivates preserving exact addressed snippets in `compliance_context` and `reading_material.render`. It supplies no comparison accuracy. [ContractNLI](https://aclanthology.org/2021.findings-emnlp.164/) used 607 annotated NDAs, with distant negation-by-exception in 7% of document–hypothesis pairs. Add possible dependency spans to the packet and challenge, keeping them separate from the claim's citation targets. NDA results do not establish CIP accuracy.
- [MiniCheck](https://aclanthology.org/2024.emnlp-main.499/) reports its 770M model near GPT-4 accuracy on LLM-AggreFact and a large cost reduction in its setting. Trial its proposition-level support signal after side binding in the chat finalizer. [LettuceDetect](https://arxiv.org/abs/2502.17125) reports 79.22% example-level F1 on RAGTruth using token classification. Keep it as a shadow error-localizer candidate at the same seam. That F1 cannot justify granting semantic verdict authority. No published speed or accuracy here is a 64 GB Mac or NERC claim.
- The surveyed work covers pinpoint retrieval, evidence spans and claim verification individually. I found no published equivalent of this particular combination of bitemporal side-addressed citation rendering, a budgeted dependency reread driven by per-obligation disconfirmation, and review-conditioned retrieval hints that still require fresh authorization and evidence. Wider novelty is unverified.

### Compliance slices and live decisions

Use the six existing cases `parent`, `choice`, `interval`, `read_check`, `either_or`, `no_operator_side` and fresh CIP-010-4 R1 single and combined CIP-007-6/CIP-010-4 turns, followed by an ordinary question that resolves no requirement. Preserve conversation grouping and independent fresh turns. Pin commit, model, engine, sampling, served prompt, authorization and source revision. Budget one day per slice. Start with one complete run for signal, then three runs for promotion. Keep the recorded incumbent qualification bar of ≥17/18, median ≤260 s, max ≤360 s and zero fabricated citations. Treat latency versus a fresh paired baseline as a separate metric. Require inspectable user-facing quotes in addition to trace delivery. A missing source, failed transport, unsupported claim and model route change get different failure receipts.

| Slice | Change | Proof |
| --- | --- | --- |
| C1 · Delivery and rendering | Bind received source sides/offsets to structured per-obligation entries and render from them. Keep the register inputs and native loop. Wrap the legacy flat filter for ordinary chat and record bounded structured-packet outcomes. | All six plus both CIP-010 forms have evidence/transport receipts. Both requirements arrive and valid quotes survive display. An ordinary question stays on the existing tool path. Verify side and revision against accessed material, including on a Part reached by parent expansion. Part 5.2 shows missing operator evidence directly. Byte refusal remains distinguishable from a genuine empty result. |
| C2 · Dependencies and disconfirmation | Add typed dependency closure and one targeted patch pass. Shadow MiniCheck against the exact displayed claim and compare it with analyst review before enabling a downgrade. | Part 2.3 and either/or preserve alternatives. An interval fragment retains the governing duty and qualifiers. The no-operator-side case never converts a restatement into evidence of implementation. Record any verifier false pass/false refusal and incremental latency. Enable it only where it improves those paired results. |
| C3 · Receipt-backed hints | Publish a compact lookup receipt and retain private, versioned analyst-reviewed proof paths. Add hints only to the addressed read loop. | Across the same matrix, compare cold and warm conversations and pin a genuine version/scope boundary. A hint must reduce a repeat search or recover a necessary fragment with independent live validation. A prior turn cannot supply today's citation or suppress a newly relevant exception. Gate on positive coverage and zero cross-scope binding. |

Rollback each slice to the prior served route via a reversible workspace selection. Preserve the old reader as the comparator and keep failed receipts with the affected source and phase. Stop on lost citation fidelity, scope contamination, or an unexplainable verdict flip.

## Live handoff

Run from the orchestrator's deployed checkout only after review, slice implementation and verified service deployment. The current lane is a paper design. Use the deployed host's authorized environment and restrict the receipt directory to the operator. For hunt, set `HUNT_INDEXES` to the predeclared real multi-index scope containing `botsv2`, and `HUNT_UNSEEN_INDEXES`, `HUNT_UNSEEN_START`, `HUNT_UNSEEN_END` from the frozen unseen-source manifest. Exact unseen index/window are deliberately left to the blind custodian. Run one at a time and omit the key.

```bash
umask 077
. scripts/lib/host_dotenv.sh
portal_export_dotenv_keys .env LAB_SPLUNK_PASSWORD LAB_SPLUNK_VERIFY PIPELINE_API_KEY
export PORTAL_INVESTIGATOR_DIR="$PWD/coding_task/scratch/design-blend-proof/jobs"
uv run python -m live.hunt --indexes "${HUNT_INDEXES:?}" --start 2017-08-24 --end 2017-08-25 --out coding_task/scratch/design-blend-proof/attack.json
uv run python -m live.hunt --indexes "${HUNT_INDEXES:?}" --start 2017-08-21 --end 2017-08-22 --out coding_task/scratch/design-blend-proof/quiet.json
uv run python -m live.hunt --indexes "${HUNT_UNSEEN_INDEXES:?}" --start "${HUNT_UNSEEN_START:?}" --end "${HUNT_UNSEEN_END:?}" --out coding_task/scratch/design-blend-proof/unseen.json
```

Require `status: complete`, engine pin, held record and consistent replay per run. A replay failure or stale pin invalidates the comparison. Custodian-only attack scoring, after sealing, using the existing live instrument's scorer against the observed record:

```bash
uv run python - <<'PY'
import json
from pathlib import Path
from live.hunt.run import _key_items, _key_score

receipt = json.loads(Path("coding_task/scratch/design-blend-proof/attack.json").read_text())
assert receipt["status"] == "complete" and receipt["hold"]
assert receipt["replay"]["replay"] == "re-derived consistently"
record = json.loads(Path(receipt["record"]).read_text())
key = Path("coding_task/scratch/coldhunt/key_botsv2_20170824.md")
print(json.dumps(_key_score(record, _key_items(key)), indent=2))
PY
```

For compliance, use the deployed workspace adapter and the same client for the single and combined questions. Verify both sides against the authorized source material where the question asks for comparison. Keep the raw traces private.

```bash
uv run python scripts/compliance_acceptance.py --adapter workspace --runs 3 --seat auto-compliance::reading --out coding_task/scratch/design-blend-proof/cip007
uv run python - <<'PY'
import json
from pathlib import Path

import httpx
from scripts.compliance_acceptance import WorkspaceThread, router_base_url

root = Path("coding_task/scratch/design-blend-proof")
root.mkdir(parents=True, exist_ok=True)
questions = {
    "cip010-r1": "What does CIP-010-4 R1 require? Quote the governing source.",
    "cip007-cip010": "What do CIP-007-6 R2 and CIP-010-4 R1 each require? Quote each governing source.",
}
with httpx.Client() as client:
    for name, question in questions.items():
        thread = WorkspaceThread(client, "auto-compliance::reading", router_base_url())
        (root / f"{name}.json").write_text(json.dumps(thread.turn(question), indent=2))
PY
```

Inspect `tool_outputs`, `serving.trace`, `answer`, finish reason, prompt high-water and wall time. A trace ID proves identity bookkeeping. Correct visible quote attribution and comparison require independent checking against the addressed spans. A present CIP-010 result with a false “no results” answer is a failed turn. Open WebUI display and the eventual authorizing analyst workflow need their own served-path readback.

### History discovery commands

The line anchors above were read at the dispatch base. The key history queries were `git log -- portal/modules/security/ portal/modules/compliance/ docs/hunt/ docs/research/ coding_task/`, `git log -S 'def hunt_start(' -- portal/modules/security/tools/review_mcp.py`, `git log -S 'class ObligationAtom' -- portal/modules/compliance/` and `git log -S 'positive_result_seen' -- portal/platform/inference/`. Git stores no current resume files under `coding_task/`. Read the orchestrator's Dec 2 and Dec 8 resume notes by absolute path for dated reported outcomes, and used `git show` to check the named commits. Historical numbers remain tied to their instruments.
