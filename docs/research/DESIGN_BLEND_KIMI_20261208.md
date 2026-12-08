# A blended, evidence-carrying hunter and compliance reader

**Author:** Kimi K3.1 Pro · **Date:** 2026-12-08 · **Code walked at:** `21e14c8527d45e05c85b96d4e8203eef67e8b328`

**Status of this increment:** hunt design complete; compliance design is the next increment.

This is a design, not a result. I did not run Splunk, a model, the compliance store, or the live stack, and I did not open sealed answer keys or private acceptance cases. Historical numbers below are dated receipts read in the repository, not measurements of this proposal. External numbers belong to the cited project's task and are not predicted Portal scores. **[code]** means read at the HEAD above; **[receipt]** means a historical result read in a repository document or commit; **[reasoned]** means a design inference still requiring a live proof; **[unverified]** means exactly that.

The two approach notes were inputs, not answers. I did not read any other `docs/research/DESIGN_*` file.

---

# Part I — Hunt first

## 1. Decision

Build a **coverage-carrying, two-sided evidence loom** around the existing investigator. It is neither detection-first nor model-first:

- signatures, native alerts, learned deviations, known-good and known-bad cousins, and graph relations all emit the same kind of **unproven lead**;
- every lead carries native evidence references, its exact coverage, and observations that could falsify it;
- a deterministic scheduler spends reserved native-query and model budgets on the observations that discriminate between competing readings;
- the model investigates and explains, fresh challengers try to break the claim, and code refuses to present a response recommendation without grounded evidence of an effect;
- only an analyst's decision creates strong positive or negative memory for the next hunt.

The important unit is not a score or an alert. It is this chain, with no silent hop:

```text
native rows -> measured coverage -> generated candidate -> investigated claim
            -> grounded challenge -> analyst outcome -> versioned memory
```

A candidate that cannot name its native rows is allowed to be a question for the model, never a finding. A source that was sampled cannot support an index-wide first-seen or prevalence claim. A signature match is a lead, not a verdict. A cousin is a reason to look, never a label. A quiet day may produce unresolved leads, but must not manufacture an `act` recommendation from rarity or intent alone.

## 2. Code walk and history: what exists, and what actually failed

### 2.1 Today's live investigator is a useful evidence engine with a cold start

- `investigator/team.py:bootstrap` takes a census, derives at most 20 parts, and starts sessions (`team.py:211-220,252-280`). Its handoff explicitly calls model notes “not evidence” (`team.py:101-110`). This is worth keeping.
- `investigator/loop.py` gives the model a native query tool, `trace`, paged `more`, and structured `finding`, `case`, and `ruling` tools (`loop.py:109-143,147-256,259-326`). Prompt memory is bounded from the seated workspace rather than an assumed context size (`loop.py:71-83`).
- Native rows, result ids, query history, and coverage are recorded. `replay.py` reconstructs requests and responses and checks the digest (`replay.py:151-209`), but its own docstring correctly says consistency is not authenticity (`replay.py:1-7`).
- Fresh challengers see the claim, not the claimant's reasoning, and must query independently (`challenge.py:60-82`). `_counted` admits case-level rulings only when the session's own shown rows are grounded and bear on the case (`challenge.py:438-456`). `_outcome_gate` now limits `act` using outcome evidence (`challenge.py:494-514`, added by `784b5a38c` on 2026-12-08).
- Two defects remain at this HEAD. `_verdict` computes `counted` but passes the full roster to `_step_tally` (`challenge.py:517-528`), so step votes need not pass the case-level grounding filter. `_hostile_majority` can return `act` for an ordinary claim when any one step is broken (`challenge.py:329-335`). The effect gate reduces the consequence; it does not make those votes well grounded.

**Conclusion:** keep native access, row rendering, resumable records, independent challenge, and replay. Do not mistake the loop for learned normal, an entity graph, or compounding knowledge: `team.py` starts from census/partitions and prose handoffs, not from `core/hunt` or Bully memory.

### 2.2 The retired hunt had good primitives, but its architecture lost evidence before judgement

The older code still contains useful pieces:

- `core/hunt/baselines.py` learns cycles with FFT autocorrelation and measures same-phase bursts (`baselines.py:22-72,135-158`).
- `core/hunt/graph.py` builds a schema-free co-occurrence graph and records truncation (`graph.py:18-21,149-198`).
- `core/hunt/episodes.py` groups observations in time and across shared values (`episodes.py:33-56,86-161`).
- `core/hunt/executor.py` has explicit request/stage accounting and `core/hunt/notables/` has source parsing, native reads, candidate generators, verdict feedback, and proof indexes.

Those are not a working whole to reconnect unchanged:

| Date / change | What the record shows | Design consequence |
|---|---|---|
| 2026-11-18 baseline | 266,560,601 botsv2 events across 104 sourcetypes; 306,466 read; 21 of 24 admitted artefacts absent from the read slice. Only 1/15 labelled steps reached top-100. The dominant loss was upstream of ranking. [receipt: `docs/hunt/BOTSV2_DIAGNOSIS.md:20-37`] | Raw-row sampling cannot be the recall substrate. Use native aggregate/index-wide measurements first, then targeted raw reads. |
| 2026-11-19 solver lanes | Behaviour bursts and source-path ownership moved the same dated botsv2 measure to 3/15 at top-50 and 2/4 scenarios; another burst/sampling lane remained replay-only. [receipt: `docs/hunt/OPEN_PROBLEM_INDEX.md:10-14,30-43`] | Keep burst and source-ownership ideas, but do not call a modest rank improvement universal discovery. |
| 2026-11-28 recovery diagnosis | Reached/keyed evidence was not generator candidacy; re-mining removed the last misfit without replacement. Discovery spent all 2,000 requests before every alert read and all 282 notable-stage ledger reads. Ambient components dominated cases. [receipt: `docs/hunt/OPEN_PROBLEM_20261128_DIAGNOSIS.md:20-46,48-107,153-199`] | Measure a candidate-emission contract, reserve verification budget before discovery, and make graph edges evidence-bearing rather than component-size amplifiers. |
| 2026-12-02 H1–H7 review | Plumbing improved, but source-count scoring still rewarded ambient breadth; episodes had no generator; a constant 400k-event read was divided across the estate; two weak generators owned 57% of the head; alerts were re-judged; sample prevalence substituted for index prevalence. [receipt: `docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md:34-85`] | Do not restore the stage list, fixed generator quotas, pairwise clique graph, or sample-relative rarity. |
| 2026-12-03 onward | `bf2f7a969` introduced the model team over real Splunk; `48a17b4ed` added challenge and recorded a live 10-case/30-ruling/546-search run whose receipt itself named the unrelated-citation gap. `a0f8f3f89` removed orphaned `hunt_*` tools on 12-05. The old `core/hunt` files remain, but are not the live hunter. [receipt: git show of those commits] | Reuse the live evidence/challenge core and selected old primitives behind new contracts; do not resurrect orphaned tool surfaces. |
| 2026-12-04 to 12-08 | Follow-up/case construction, row-bearing checks, per-step checks, conflict handling, and finally effect gating were added iteratively. At HEAD, the two step-tally/asymmetry defects above remain. [code + git log] | Candidate promotion needs one grounded roster and one symmetric, effect-aware decision contract, not another rank patch. |

The review also records why “just add similarity” fails: `similar_to_known` held 31/50 head slots despite reliability AUC 0.443 on santos, while sample-based `peer_rare` degenerated on one-host sources (`ORCACYBER_ULTRA_REVIEW_20261202.md:199-225,453-479`). Cousins therefore need retrieval coverage and per-axis evidence, not another frozen weight.

### 2.3 Detection and Bully ingredients are present but mostly outside the live path

`portal/modules/detection/tools/detection_mcp.py` validates/compiles Sigma to Splunk and other targets (`:48-83`) and performs read-only lab-scoped Splunk queries (`:135-172`). The brief's plural `portal/modules/detections/` path does not exist at this HEAD; a directory listing and `git ls-tree` independently found only `portal/modules/detection` plus security's detection helpers. There is no detection-first prepass in `investigator/team.py:bootstrap`.

Bully is much richer than a concept note:

- suspect-until-proven states and gated candidates exist in `bully/contracts.py:187-250,550-608`;
- positive, benign, external, analyst-confirmed, and system-generated anchors exist in `bully/anchors.py:35-80,87-151`;
- benign outcomes and confirmed findings are written back in `bully/compounding.py:20-44`;
- cousin retrieval spans semantic, family, attack, graph motif, and behavioural-spine axes with receipts in `bully/cousin_engine.py:88-143,182-249`;
- typed, non-zero-filled cost records exist in `bully/contracts.py:849-899`;
- depth reservations and saturation receipts exist in `bully/adaptive_scope.py:133-209`.

But the live investigator does not consume this library. Bully's own measurements also warn against importing its decision rules: the v2 cousin work improved cross-source related retrieval from 1 to 16, but the current documented limitation still says 558/988 probes retrieve no truth-related candidate (`bully/cousin_engine.py:20-34`; `KNOWN_LIMITATIONS.md:680-692`). Its benign `should_escalate` suppression (`bully/compounding.py:47-60`) is unsafe as a verdict rule for a changing estate.

`bully/field_roles.py` is a useful starting point for value-derived profiles, but not drop-in compliant with this brief: `_decide_role` still uses entity/action/time name hints, especially on small samples (`field_roles.py:376-415,430-466`). The blend must remove those hints from the decision path and prove the ablation, not claim the existing function is already name-blind.

### 2.4 Ingredient inventory

| Ingredient | Portal state at HEAD | Use in this design |
|---|---|---|
| Native-source query/access | **Has, live:** investigator `EvidenceSource`, confined Splunk/DuckDB, `query_splunk` | Keep; all generators return native refs rather than normalized prose alone. |
| Signatures/detections | **Has, unwired to investigator:** Sigma conversion and Splunk query tooling | One cheap lead adapter; never a semantic verdict or required first stage. |
| Learned normal per source/entity | **Has, retired/unwired:** count-grid baselines; Bully profiles | Rebuild on complete native aggregates with support/coverage receipts. |
| Entity graph | **Has, retired/unwired:** pairwise co-occurrence graph | Replace clique assembly with event hyperedges and entity sequence paths. |
| Model investigator | **Has, live:** sessions, findings, cases, native tools | Keep, but feed it falsifiable candidate packets and an open sweep. |
| Grounded challenge | **Has, live:** independent fresh sessions and case-level row filter | Keep; make step votes use the same filtered roster and require effect for `act`. |
| Hallucination bin | **Has, unwired:** Bully candidate state/gates | Use a simpler common lead state machine across every generator. |
| Recorded negatives | **Has, unwired:** benign anchors and outcome writes | Use as retrieval/cost context; never a suppression veto. |
| Cousins | **Has, unwired:** multi-axis cousin retrieval | Retrieve both known-good and known-bad; expose per-axis distance and support. |
| Compounding memory | **Has, unwired:** outcome-to-anchor writeback | Promote only reviewed outcomes to strong memory; append corrections. |
| Cost per finding | **Has, unwired:** typed Bully cost records | Join query/time/token/memory cost to candidate and analyst outcome. |
| Code in control / analyst decides | **Partial:** budgets, evidence, and verdict code exist; CROGL-style native federation is only partial | Code owns access/limits/coverage/promotion mechanics; analyst owns action and strong labels. |
| Independent proof of CROGL's outcomes | **Lacks / unverified:** public product pages describe method, not measured accuracy | Borrow principles only; do not claim CROGL efficacy. |

## 3. The shared contract: an evidence-carrying candidate

Every generator, including the model, emits the same envelope. This is a logical schema for slice briefs, not product code written here.

```text
LeadEnvelope
  id, generator, generator_version, source_scope, time_scope
  hypothesis                      # a question, not a malice label
  native_evidence[]               # index/source/native query/row or aggregate ids/content hashes
  coverage_receipt                # population, support, complete/sampled/censored, omissions
  baseline_receipt?               # exact history and denominators used
  cousin_receipts[]               # good and bad, per-axis distances and candidate-set coverage
  graph_paths[]                   # ordered evidence refs, not a component-size score
  counter_observations[]          # native reads that would distinguish the competing readings
  cost_receipt                    # requests, bytes, wall time, model tokens; missing stays missing
  state                           # PROPOSED -> INVESTIGATING -> SUPPORTED / CONTRADICTED / UNRESOLVED
  review_state                    # UNREVIEWED -> ANALYST_CONFIRMED / ANALYST_DISPROVED / SUPERSEDED
```

Three states are deliberately separate:

1. **Reachability:** rows occurred in a store/read.
2. **Candidacy:** a generator emitted a lead naming those rows.
3. **Substantive outcome:** independent evidence supported, contradicted, or could not settle the claim.

This directly closes the 2026-11-28 reached/keyed-versus-recall ambiguity. No report may call (1) or (2) detection recall. A source with no usable entity inference still gets source-level candidates marked `entity_unavailable`; it is not silently dropped as `no_roles`.

A coverage receipt distinguishes `COMPLETE_AGGREGATE`, `COMPLETE_RAW`, `SAMPLED`, `CENSORED`, `UNAVAILABLE`, and `NOT_MEASURED`. Only the first two can support an index-wide prevalence/first-seen statement, and only within their declared scope. Empty results and budget refusals are different outcomes.

## 4. End-to-end flow and what each stage hands forward

```text
 QUIET HISTORY (keys and current attack window excluded)
   |
   v
 [A. Native source profilers] ----> source/entity normal sketches + coverage receipts
   |                                         |
   |                                         v
   |                              [B. Deviation generator]
   |
 [C. Sigma/native alert adapters]  [D. Reviewed good/bad memory]
   |                                         |
   +--------------------+--------------------+
                        v
              [E. Common lead loom]
        dedupe by evidence, never by wording alone
                        |
                        v
       [F. Event hypergraph + per-entity sequence graph]
        hands ordered paths, contradictions, and missing links
                        |
                        v
       [G. Deterministic evidence scheduler] <---- reserved cost ledger
        chooses counter-observations; executes native reads
                        |
                        v
       [H. Existing model investigator + bounded open sweep]
        proposes/refines cases and competing explanations
                        |
                        v
       [I. Fresh grounded challengers]
        support / contradict / open per step + outcome
                        |
                        v
       [J. Code disposition and analyst page]
        act recommendation only with grounded observed effect
                        |
                        v
       [K. Analyst decision -> append-only two-sided memory]
        next run's cousins, dedupe context, and cost model
```

The open sweep in H is essential: A–F are candidate multipliers, not a mandatory funnel that can recreate detection-only blindness. The scheduler reserves budget for it and for verification before any generator can consume the whole allowance.

### 4.1 A — profile each source natively, without a field-name map

1. Discover the native rows/fields and their presence, cardinality, value-shape cohesion, recurrence, timestamp parseability, and cross-field co-occurrence. Reuse the *statistical ideas* in `bully/field_roles.py`, not its name hints.
2. Infer provisional roles from values and relations only: time-like, recurring entity-like, bounded categorical, numeric, free payload. No vendor, OS, attack, dataset, or sourcetype allowlist decides a role. Raw text can be template-mined; parser proposals are validated on held-out rows for extraction fidelity before use.
3. Publish role confidence and extraction coverage. Ambiguous fields remain payload; the source remains investigable natively. The model may suggest a reading of an ambiguous profile, but code marks it proposed and validates extraction, never semantic malice.
4. Query complete aggregates where the native engine supports them: counts, distinct counts, first/last, per-entity/time/category cells. Use bounded raw reads for sequence construction and final evidence, with their sampling declared.

**Output:** versioned source profiles and aggregate cells with native query lineage, not a universal normalized event schema.

### 4.2 B — learned normal is a contrast, not an anomaly verdict

For each source and usable entity, maintain bounded sketches over quiet history:

- activity/cadence distribution and same-phase history, extending `core/hunt/baselines.py`;
- categorical set/transition frequencies and empirical first/last support;
- numeric robust location/scale where meaningful;
- predecessor/successor distributions for sequence contrast;
- entity prevalence and peer contrast using complete aggregate denominators.

A deviation candidate needs a measured contrast and minimum support. Rarity alone is only a cheap lead. First-seen means first in the declared aggregate scope, never first in a sample. Attack-window rows do not train the baseline. Multiple comparisons affect scheduling priority, not a claim of malice. New sources with insufficient history produce `LOW_SUPPORT` and rely on open investigation/cousins rather than an invented confidence.

**Handoff:** “this cell differs from this exact baseline by this measured amount; these rows would show whether it had an effect.” No `hostile=True`.

### 4.3 C — signatures and native alerts are cheap provenance

Compile applicable existing detection content through the detection service or consume native alert streams. Preserve rule/version and native rows. Do not ask a model whether the alert is an intrusion a second time; the old hunt's 91% alert yes-rate showed the waste (`ORCACYBER_ULTRA_REVIEW_20261202.md:249-262`).

The alert adapter asks two different questions:

- What entities/time/evidence does this alert contribute to an open case?
- What happened before and after, including an observed consequence or a demonstrated block/failure?

**Handoff:** a signed lead with evidence and pivots. Its signature supplies no effect and no final disposition.

### 4.4 D — two-sided cousins expose both resemblance and dissimilarity

Retrieve known-good and known-bad cousins along independent axes:

- **behaviour:** category/transition distributions and sequence edit/containment distance;
- **time:** cadence, gap, burst, and duration profiles;
- **entity:** shared or role-equivalent entities and prevalence contrast;
- **graph:** ordered local neighbourhood and relation sequence;
- **semantic payload:** existing platform embeddings as an optional retrieval hint, never the sole axis.

Return the nearest good *and* bad examples, candidate-set size, missing axes, and distances per axis. Do not collapse these into an opaque `SAME` verdict. No candidate candidate-set coverage means `NOT_MEASURED`, addressing the 558/988 retrieval hole rather than hiding it behind a threshold. Calibrate/freeze distances using development families only, with leave-one-source/lineage-out controls; botsv2 and unseen-source keys are never used for fitting.

A good cousin can explain routine work and suggest a disconfirming read; it cannot close the case. A bad cousin can focus investigation; it cannot establish intent or effect. Negative memory expires or is revalidated when source profile/revision/context changes.

### 4.5 E/F — the graph carries events and order, not ambient membership

Replace all-pairs entity cliques with two linked structures:

1. an **event hypergraph**, where one native event links its observed entity values through one event node/hyperedge;
2. a **per-entity sequence graph**, where edges are observed predecessor/successor relations with time and native evidence.

This keeps `core/hunt/graph.py`'s schema-free instinct and truncation honesty without allowing a common value to create a giant pairwise component. A case grows only along a candidate anchor and explicit event/sequence evidence. Large neighbourhoods are partitioned by time/evidence for reading, never deleted, and omissions stay on the receipt. Graph relation count and source count do not add malice score.

The model receives a compact path pack: ordered native rows, the anchor deviation/cousin contrasts, missing links, and alternative readings. This borrows Kairos's compact-summary objective without importing its OS-provenance GNN or assuming all Splunk sources have process causality.

### 4.6 G — schedule discriminating evidence, not generator quotas

The scheduler is deterministic code. Before execution it reserves:

- source discovery/aggregate coverage, including a minimum per source or an explicit `UNAVAILABLE`;
- candidate verification and counter-observations;
- the open sweep;
- independent challenge and final raw-row retrieval.

Within those envelopes it ranks the next native observation by expected discrimination between the active readings divided by measured cost. Candidate generators do not receive fixed head slots. Actual requests/rows/seconds/tokens update the remainder. If discovery exhausts its envelope, later reserved stages still run; uncovered work becomes a named limitation, not an empty alert set. Reuse the joint planning lessons in `core/hunt/executor.py` and the per-depth/saturation concepts in `bully/adaptive_scope.py`, not their old fixed stage order.

### 4.7 H/I/J — model judgement is bounded by evidence and outcome

The investigator proposes cases and native next reads. It does not decide coverage, access, budget, memory promotion, or which votes count.

Every case step gets fresh hostile, ordinary, and neutral readings as today, with one change in accounting: **case and step dispositions derive from the same grounded roster.** A step whose cited rows do not bear on it is `open`, not a contradiction. An empty result counts only against the exact activity the valid query asked about and only after source/field health is established.

The response page uses:

- `act`: grounded evidence supports the case and shows an **observed effect**;
- `decide`: activity or intent remains plausible, evidence is conflicting, or only a possible effect is established;
- `ordinary`: grounded evidence supports the ordinary explanation and material contradictions are absent;
- `unchallenged` / `context`: as today, explicitly not detections.

“Possible” no longer satisfies an automated act recommendation. Failed/blocked attempts stay in the story and can be serious, but cannot themselves satisfy observed effect. The analyst makes the response decision; this design does not add containment.

## 5. Two worked paths

These are symbolic examples of the mechanism, not claims about sealed botsv2 rows.

### 5.1 A find for which no signature exists

```text
quiet aggregates:
  entity E has a stable categorical transition distribution and cadence

attack-window aggregates:
  E emits a low-support new transition X -> Y at t0
  no detection rule fires

candidate loom:
  deviation = E's own-history contrast, not "X is a bad word"
  cousins = one reviewed bad sequence near in transition+time axes;
            one reviewed good sequence near in entity axis but far in time
  graph = native event hyperedges link E at t0 to F at t1 and G at t2

model task:
  distinguish "new but routine work" from "new sequence with a consequence"
  using named native counter-reads, not a handwritten attack shape

challenge/outcome:
  if rows show an observed consequence -> act candidate for analyst
  if rows show routine completion/no effect -> ordinary or decide, per evidence
  if coverage is missing -> unresolved, never a signature-free success claim

after analyst review:
  confirmed good or bad sequence becomes a versioned cousin for the next source
```

The novel-find proof must run with signatures disabled and memory cold. If the candidate appears only after a key or a source-specific field map is supplied, it fails.

### 5.2 A signature hit

```text
Sigma/native alert + rule version + native rows
  -> lead: "this rule matched; what else happened?"
  -> graph/scheduler: before/after and linked-entity reads
  -> good/bad cousins supply comparisons, not closure
  -> challenger asks whether rows support activity and effect independently

matched + blocked/no effect       => case remains visible; no act on match alone
matched + activity but no outcome => decide
matched + grounded observed effect=> analyst act candidate
matched + evidence contradicts it => disproved lead, recorded for review
```

No `p_yes=1` is manufactured from detection content.

## 6. What is borrowed, and what is new

### 6.1 External evidence tied to concrete Portal changes

| Source and measured result | What it changes here |
|---|---|
| [Bully implementation account](https://blog.zsec.uk/bullyingllms/): six early manual-analysis findings were all disproved dynamically; the author reports two process CVEs, roughly 80M fuzz executions across 21 Go packages, and a 561k-chunk personal index. These are self-reported vulnerability results, not hunt accuracy. | Maps to `bully/contracts.py`, `anchors.py`, `compounding.py`, and `CostRecord`. Borrow quarantine, negative outcomes, compounding, and cost; replace PoC-specific promotion with native evidence + outcome + analyst review. |
| [CROGL product pages](https://crogl.com/product): native queries without normalization, environmental graph, neuro-symbolic orchestration, visible/modifiable actions, analyst decision. No independent accuracy or denominator was published in the pages read. | Maps to investigator `EvidenceSource` and the lead/graph/scheduler seam. Borrow operating principles only; no CROGL performance claim. |
| [Cyber Defense Benchmark](https://arxiv.org/abs/2604.19533): best frontier model averaged 3.8% malicious-event recall over 26 open-ended campaigns; no model passed its per-tactic bar. | Explains why `team.py` cannot remain a cold open sweep alone. The blend adds deterministic candidate evidence while retaining an open sweep. It says nothing about a local Qwen score. |
| [PEAK](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html): Actor/Behaviour/Location/Evidence, testable hypotheses, and Preserve/Document/Create Detections in Act; no accuracy number. | Maps to `LeadEnvelope.hypothesis`, `counter_observations`, and analyst-reviewed memory. PEAK is process borrowed, not a dependency or result. |
| [Kairos, IEEE S&P 2024](https://arxiv.org/html/2308.05034v3): temporal provenance learning and compact summary graphs; its table reports 100% window recall with unadjusted precision from 0.438 to 1.000 across listed datasets. It also documents benign-novelty false positives and retraining risk. | Maps to replacing `core/hunt/graph.py` cliques with compact temporal evidence paths and to quiet-memory poisoning controls. Do not vendor the GNN or transfer its DARPA metrics to Splunk. |
| [SHADEWATCHER, IEEE S&P 2022](https://yinfangchen.github.io/assets/pdf/shadewatcher_paper.pdf): behavioural recommendation over audit graphs; reported 2,405 false positives among 724,236 benign TRACE interactions (0.332%) even with high scenario metrics. | Supports behavioural cousins and warns that low percentages can still mean many alerts. Hence per-case evidence, not a similarity threshold as verdict. |
| [LogBERT](https://arxiv.org/html/2103.04475): self-supervised normal-sequence learning; F1 82.32/90.83/96.64 on HDFS/BGL/Thunderbird under its protocol. | Supports sequence normal as a generator. No transformer training is proposed for Portal, and these log benchmarks are not botsv2 evidence. |
| [Elastic's alert-triage account](https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents): verdict agreement rose from 60% to 92% after rule guides, user context, and 30 days of closure reasons were added; denominator was not in the fetched article. | Maps to two-sided reviewed memory and deterministic context before judgement. This is alert triage, not proof of open hunting or cousin generalization. |
| [Sigma/pySigma](https://github.com/SigmaHQ/pySigma) and [Splunk Security Content](https://github.com/splunk/security_content): maintained detection content and native compilation, no single open-hunt accuracy. | Maps to the existing `detection_mcp.py:convert_sigma/query_splunk`; use as one input rather than making it the architecture. |

### 6.2 Bounded novelty statement

Within the public sources and Portal history reviewed here, **I found no published equivalent of this exact composition**:

1. one candidate contract that carries native evidence *and reachability/candidacy/coverage* through every generator, investigator, challenge, and memory write;
2. two-sided good/bad cousins joined to self-normal and event/sequence paths, with cousin retrieval coverage explicit and no cousin allowed to decide;
3. an evidence scheduler that reserves discovery, open-sweep, falsification, and challenge budgets independently, then compounds only analyst-reviewed outcomes and their measured costs;
4. the same envelope reused for regulatory obligations, with deterministic logic and side-specific evidence replacing native event effect as the final gate (Part II).

That is a bounded literature-review result, **not a claim of global or patent novelty**. Each component has prior art; the claimed new part is their evidence/state semantics and feedback composition. Whether it works is **[unverified]** until the slices below run live.

## 7. Failure-avoidance matrix

| Named historical failure | Mechanism that prevents its recurrence | Live falsifier |
|---|---|---|
| Sampling starvation / newest-tail bias | Complete native aggregates before raw reads; raw coverage explicit; targeted sequences | Compare keyed reachability and candidate recall to the aggregate ceiling; sampled rows never support global claims. |
| Reached/keyed but no candidate | Separate reachability, candidacy, and outcome receipts on every source and key | Every reachable key is either candidate-covered or names the generator/coverage hop that dropped it. |
| Request exhaustion starves alerts/verification | Up-front independent reserves and actual-cost replanning | Force discovery to its cap; alert, open-sweep, and challenge reads still execute. |
| Ambient mega-cases | Event hyperedges and ordered paths; no source/component-size malice score | Quiet-day head cases do not outrank attack anchors merely by having more sources/members. |
| Weak rarity/similarity and fixed generator quotas | Index-scope denominators, per-axis good/bad cousins, candidate-set coverage, no head quota | Ablate each generator; scheduler does not reserve 57% or any fixed share for a weak family. |
| Alert re-judgement | Alert contributes provenance/pivots; model investigates consequence | Signature-only candidate cannot reach `act`; no alert-only yes/no model call. |
| Name/field/attack-shape dependence | Value/relation profiles; name-hint ablation; no source-specific config | Freeze code/config, add unseen source, and require a non-signature candidate before keys are read. |
| Model hallucination / unrelated citations | Common lead envelope, native refs, same grounded roster for steps and cases | Invalid refs become `open`/unresolved; replay re-derives all verdict inputs. |
| Failed attempt or one broken step becomes `act` | Observed-effect requirement and symmetric evidence rules | Held-record re-decision plus live attack day; failed/blocked steps cannot satisfy effect. |
| Memory poisons future hunts / auto-closes novelty | Analyst-only strong labels, quiet training separation, lineage holdouts, append-only supersession, negative never veto | Seed reviewed negatives, then introduce a changed context; candidate is revalidated, not suppressed. |
| Replay overclaim | Keep `replay.py`'s consistency-not-authenticity language and native query receipts | Replay match is reported only as consistency; live grading uses new native reads. |
| Hidden cost / model overload | Typed cost ledger, existing seats only, bounded sketches/spill, no GNN training | Record wall time, tokens, queries, peak memory, capacity refusals, and cost per analyst-confirmed useful case. |

## 8. 64 GB Mac and blind-data constraints

- **No new large seat and no GNN training.** Reuse the configured investigator/challenger workspaces and platform embedder. Do not repoint a seated model without a separate A/B.
- **Bound working sets, not evidence claims.** DuckDB/LanceDB-style spill and compact aggregate sketches; process graph/cousin neighbourhoods in bounded partitions. Omissions are receipts, never silent graph deletion.
- **One request in flight where the current seat/memory guard requires it.** Existing parallel settings are ceilings, not a target to increase. Verifier/model calls are targeted at candidates rather than one call per raw event.
- **Native aggregation is the scale lever.** A 266M-event estate must not become a 266M-row local dataframe. Raw evidence is retrieved only for candidate paths and challenges.
- **Blind protocol.** Freeze source code, prompts, profiles, thresholds, memory snapshot, and development corpora before the attack/quiet/unseen runs. Keys are opened only by the grader after candidates and dispositions are frozen. No key-derived anchor enters the same run's memory.
- **Unseen means unseen.** No source-specific parser, field map, prompt, threshold, or reviewed cousin from that source. Its run reports profile support and parser uncertainty.
- **No synthetic substitute.** Passing unit tests, replay, or a hand-built graph is not evidence of discovery. All acceptance below is against real Splunk through the running service.

## 9. Build order: live-provable slices, highest signal first

Each slice has a blind botsv2 attack day, botsv2 quiet day(s), and one source withheld from all design/development/memory. Each live proof is bounded to under one operator day; no target score is asserted in advance. “Keep/delete” describes the slice's intended code disposition, not work performed here.

### Slice 1 — Common lead envelope + detection adapter + one grounded disposition

**Build:** introduce `LeadEnvelope`/coverage receipts; adapt Sigma/native alerts and existing model findings; preserve native open sweep; make step and case counts use the same grounded roster; require observed effect for `act`.

**Keep:** investigator native sources/render/replay/challengers and `core/hunt/executor.py` budget lessons. **Delete/bypass:** the ordinary-one-broken-step act branch and any alert yes/no re-judgement. Do not yet delete old generators; they remain offline comparison code.

**Proof:** re-decide the held attack record first, then run live. Historical reference, not promised result: the approach note's four-hour run had 7 key items in case 1 and `act+decide=7` against a bar of 6. Pass requires no key loss on re-decision and no failed/blocked-only `act`; live attack candidates carry native refs; quiet signature matches cannot act without effect; unseen source traverses the same envelope. Verify replay consistency and the independent native receipt.

### Slice 2 — Complete-aggregate learned normal + candidate-candidacy ledger

**Build:** name-blind source profiles, quiet-history aggregate sketches, per-source/entity deviation leads, and the three-state reachability/candidacy/outcome ledger.

**Keep:** `core/hunt/baselines.py` cycle/phase methods and old source-ownership/parser ideas where they pass extraction validation. **Delete/bypass:** sample-relative first-seen/prevalence, fixed 400k raw-read census as recall substrate, `no_roles` silent source loss, and name hints in `bully/field_roles.py`.

**Proof:** with signatures off and memory cold, the attack run must surface at least one graded non-signature candidate from learned contrast before model narration; quiet candidates show support and do not act on rarity alone; unseen source yields either a valid candidate or an explicit low-support/unparsed limitation. Pass also requires every reachable graded item to be candidate-covered or assigned a named loss hop. Compare to the frozen Slice 1 baseline rather than promising a key count.

### Slice 3 — Event hypergraph, sequence cousins, and reserved scheduler

**Build:** event hyperedges, per-entity sequences, graph/behaviour/time/entity cousin axes, and the reserved evidence scheduler.

**Keep:** `core/hunt/graph.py` value extraction/truncation receipts, `episodes.py` temporal grouping instincts, and Bully depth/saturation concepts. **Delete/bypass:** all-pairs clique cases, source/member-count scoring, fixed generator head quotas, unreserved stage-localisation fanout, and the old 40-seed ceiling as an architectural default.

**Proof:** attack paths retain ordered native evidence; quiet ambient hubs do not win by component size; discovery-cap injection cannot starve verification/open sweep/challenge; an unseen-source sequence cousin is retrieved without source vocabulary. Record candidate-set coverage and per-axis distances, and run graph-off and scheduler-ablation controls. A graph with no independent evidentiary gain is not accepted merely for existing.

### Slice 4 — Two-sided reviewed memory and compounding cost

**Build:** append-only good/bad outcome anchors, source/revision-scoped revalidation, candidate dedupe context, and cost-per-useful-outcome ledger. Strong memory requires analyst review.

**Keep:** Bully anchor provenance/quarantine and non-zero-filled cost records. **Delete/bypass:** `should_escalate=False` as an automatic closure, unreviewed strong labels, frozen cousin thresholds fitted on proof data, and semantic-only candidate retrieval.

**Proof:** run attack/quiet/unseen first with empty memory, then with a disjoint reviewed memory snapshot. Pass requires improved candidate discrimination or lower cost without losing cold-start recall; changed-context negatives revalidate rather than suppress; the unseen source remains absent from memory; keys never become anchors before grading. Report query/time/token/peak-memory cost per analyst-confirmed useful case, including missing meters as missing.

### Slice 5 — Full blend and ablation gate

**Build:** no new mechanism; freeze the composition that survived Slices 1–4 and run the complete ablation matrix: signatures off, normal off, cousins off, graph off, memory cold, open sweep off (diagnostic only), and full blend.

**Delete:** any component whose removal does not change candidate quality, quiet-day behaviour, or cost on the live evidence. In particular, do not keep a graph or learned model because it is fashionable.

**Proof:** full blend must beat the frozen current investigator on candidate usefulness/coverage without increasing quiet `act`, and must show at least one signature-off discovery path on attack/unseen data. A failure marks the blend unproven and retains the incumbent; it does not trigger tuning on botsv2 keys. Publish the frozen config, receipts, all failures, and replay consistency.

## 10. Hunt acceptance record required from every slice

```text
identity: commit, config digest, model/seat settings, native indexes/window, memory digest
blindness: development sources, unseen source attestation, time keys were opened
coverage: native aggregate/raw scope per source; omissions; parser and entity support
candidacy: leads by generator; first surfaced time; native evidence refs; loss hop for every miss
quality: attack key coverage after grading; quiet act/decide/ordinary; analyst usefulness
challenge: grounded roster per case/step; effects; contradictions; unresolved reads
generalization: identical unseen-source result with no source-specific diff
cost: native requests/rows/bytes/wall seconds/model tokens/peak memory/capacity refusals
memory: anchors read/written, provenance, revalidation, poisoning/ablation outcome
replay: consistency result (never authenticity)
```

A slice that cannot produce this record is not proven, even if its final prose looks convincing.

---

# Part II — Compliance second

To be written in the next committed increment from the completed compliance code/history walk.
