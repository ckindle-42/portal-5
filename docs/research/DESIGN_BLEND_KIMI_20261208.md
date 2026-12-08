# A blended, evidence-carrying hunter and compliance reader

**Author:** Kimi K3.1 Pro · **Date:** 2026-12-08 · **Code walked at:** `21e14c8527d45e05c85b96d4e8203eef67e8b328`

**Status:** independent design complete; no implementation or live validation is claimed.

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

## 11. Decision: a bilateral claim lattice, not free prose with a footnote

Use the same evidence-carrying architecture with regulatory obligations in place of event leads. The response path becomes:

1. resolve the requirement, revision, scope, and obligation expression deterministically;
2. retrieve precise regulatory and operator spans, with source function and omissions attached;
3. let the model propose a separate semantic comparison for each obligation atom;
4. validate every citation against its own source and side, evaluate compound logic and numeric constraints in code, and expose missing/contradictory evidence;
5. permit one bounded, evidence-only repair, then render from checked records rather than from model prose;
6. record only operator-reviewed mappings/corrections as strong memory for later obligation cousins.

The model remains necessary for the hard part—does this operator commitment actually address this duty—but it is not allowed to invent scope, source text, Boolean satisfaction, or a “no results” outcome. A second model may challenge support, never promote it. The output is a documentary reading, never certification that the operator performed the activity or is compliant.

## 12. Code walk and history: the store is strong, but chat does not consume its contracts

### 12.1 Existing deterministic assets

- `compliance_requirement` resolves effective revisions with `valid_at` and `known_at`, decomposes Parts into atoms, and states clipping (`tools/compliance_mcp.py:228-356`). `nerc_cip_requirement` preserves the compatibility surface (`:376-412`). `compliance_read` resolves a section/address and returns verbatim text with provenance and stated clips (`:1812-1885`).
- `ObligationAtom` carries source anchors, verbatim clause offsets, modality, conditions, exceptions, dependencies, and alternative-group metadata (`core/obligations.py:51-78`). `decompose` and `expression_for` preserve `SINGLE`, `EMPTY`, `ALL_OF`, and declared `ANY_OF` structure (`:267-396`), while `decomposition_defects` checks that the expression really resolves to the source (`:399-457`).
- `AnswerContract` resolves section ids/handles and their regulatory/operator sides from the same population the material renderer used (`core/answer_contract.py:104-197,282-338`). Its per-claim method reports unresolved citations rather than silently repairing them (`:206-279`). `reading_material.render` builds that contract (`reading_material.py:453-461`), but interactive chat does not pass it through a structured answer path.
- `comparison.evaluate_expression` already implements three-valued `ATOM`/`ALL_OF`/`ANY_OF`/`AT_LEAST_N` logic and defaults missing/ambiguous status to `UNRESOLVED` (`core/comparison.py:29-94`). `constraints.compare_constraint` handles direction and refuses unreviewed unit/calendar conversion (`core/constraints.py:71-112`).
- Candidate closure preserves current revision and source function and labels proposed versus reviewed mappings (`core/candidate_closure.py:1-20,146-174`). Approved mappings are human-owned (`core/mapping_store.py:1-21`), but their proper authority is **which operator section to read**, not automatic satisfaction. Operator notes are immutable, citeable sources and outrank stored generated answers (`core/notes.py:1-23`), not proof that an activity happened.
- The review queue is append-only and separates engineering triage from SME questions (`core/review_queue.py:1-15,30-57`). This is the right strong-memory boundary.
- `reading_assembly.assemble` returns question-scoped components plus `omitted` (`reading_assembly.py:589-603`). Its measured example says a full CIP-007-6 R2 Part 2.2 neighbourhood was ~29,900 tokens while the requirement itself was 2% (`:542-554`). This supports precise packets, not more raw context.

### 12.2 The interactive path discards those distinctions

`auto-compliance::reading` currently offers 19 tools and a long procedural prompt (`config/portal.yaml:3179-3323`). It requires fresh source reads and exact quotes, which is good, but the model chooses calls and writes free prose. The configured historical note reports Qwen3.6 at 14/18 cells with zero altered words and ~232 seconds per ~100k-token turn (`config/portal.yaml:3192-3195`). That is a dated configuration receipt, not a new measurement here.

After generation, `ComplianceQuotes` collects normalized `text` and `verbatim_text` into one set (`router/compliance_quotes.py:61-70,153-180`). Its quote check asks only whether a span occurs in any pooled source (`:182-196`). It cannot establish:

- whether the quote came from the requirement or the operator side;
- whether it belongs to the atom/section the sentence discusses;
- whether negation, alternatives, scope, or numbers were reversed;
- whether the quoted text entails the conclusion.

`finish` appends notices after the answer (`:198-213`). This is better than silently shipping altered quotes, but it is not repair or a structured result.

The cumulative byte budget truncates each result against what remains (`router/tool_repeat.py:497-525`). At this HEAD `_truncate_tool_content` returns an explicit refusal when no marker fits (`:434-452`), and `ComplianceQuotes.observe_results` preserves `found/resolved` facts before budgeting (`compliance_quotes.py:141-151`). Those are the 2026-12-08 fixes, not a per-claim answer contract.

### 12.3 What earlier architectures tried and why they did not close chat

| Date / change | Evidence and limit | Consequence for the blend |
|---|---|---|
| V3 and the bitemporal register | The archived engine record describes verbatim Part extraction, temporal filtering, authority conflict reporting, and human mappings, replacing a small paraphrased/superseded map (`docs/_archive/units/unit-compliance-engine.md:219-334`). | Keep canonical source/temporal truth; never retrieve a response from model memory. |
| V6 graph-analyze-then-judge | Typed policy/org graphs, no-model gate, listwise council and operations were built. The current limitation still has 13 live measurement checks pending, including false-gap/false-supported and ablations (`KNOWN_LIMITATIONS.md:755-787`). | Do not declare V6 proven or rebuild it. Reuse deterministic graph/logic pieces selectively and require live ablation. |
| 2026-09-14/15 reading-first | `b913aec96` made reading judgement the product and retained council as a cross-check, not override; `9cd450e07` removed pre-reading vetoes and added source-function closure. [receipt: commit messages] | Preserve independent challenge and complete reading. Do not let alignment/council prevent reading or become final semantic authority. |
| 2026-09-26 council/window routing | `3c9f80696` gave compliance its own council seats, oversized-material route, and applied-setting receipts. [receipt: commit message] | Applied settings and bounded packets are mandatory evidence; another council is not the first fix. |
| 2026-11-24 retired coverage tools | `a6900011e` purged eight coverage tools and exclusive helpers after the reading/workspace reframe. The assessment engine still exists outside interactive chat. | Do not resurrect retired MCP names or route chat through a parallel verdict engine. Put the shared claim contract on the actual chat path. |
| 2026-11-24 to 11-29 payload/quote rounds | `88ebcda19` and `50c2094cd` compacted payloads; `baf790053` added quote grounding; reading-seat/sampling and bounded-turn changes followed. [receipt: git history] | Payload size and quote fidelity are separate problems. A smaller prompt does not establish side or entailment. |
| 2026-12-06/07 bounded reading | `cc241a0f6` made the bounded reading prompt default; current config uses index+reads for one Part and a 12,000-token conformance packet for rollups (`config/portal.yaml:3278-3289`). | Keep this route and its omitted-component receipt; no GraphRAG/material dump. |
| 2026-12-08 receipt/budget fixes | `bc826b081` removed full cited crosswalks from requirement responses because CIP-007-6 R2 was 130 KB and CIP-010-4 R1 was 181 KB; mapped ids/edge counts remain and `map_frameworks` returns edges. `98d30fc46` added explicit refusals and quote/read notices. [receipt: commit messages and code] | Keep compact identity payloads and fail-closed evidence. Neither fix proves CIP-010-4 R1 chat, which remains **[unverified]** in this lane. |

The broad lesson is not “the store needs another engine.” It is that register, graph, council, quote, and budget work did not change the object chat emits. The blend changes that object to a checked bilateral claim.

## 13. Judgement of the proposed structured-obligation / repair / verifier candidate

The candidate brief is directionally right, with these amendments:

| Candidate property | Judgement |
|---|---|
| Store obligations in the packet | **Adopt.** Include atom ids, verbatim spans, expression, revision/scope, and decomposition defects, not just text. |
| Structured per-obligation model output | **Adopt.** Native JSON Schema where supported. If the actual Pipeline/seat cannot preserve it through the tool loop, stop that path as unproven rather than regex-parsing prose into fake structure. |
| Code checks each quote on its named side | **Adopt and strengthen.** Bind section, revision, side, atom, exact offsets/hash, and question role. Pooling is insufficient. |
| Small local entailment verifier | **Conditional, advisory only.** First measure on real accepted/rejected Portal claims. It may veto into `UNRESOLVED`; it may not promote to `SUPPORTED`, decide legal scope, or certify. |
| One repair then code render | **Adopt with a closed repair vocabulary.** No free-form second answer and no new evidence from model memory. Failed entries remain visible as unresolved. |
| Ordinary questions keep today's path | **Adopt.** Scope comes from the store's address resolver, not a new requirement-keyword classifier. |
| Sampling change | **Separate A/B, not an architectural prerequisite.** Do not silently change an evidence-selected seat while changing the answer contract. |

This differs from the second approach note in one load-bearing way: LettuceDetect is not treated as a 79% accurate compliance oracle. Its published number is hallucination detection on RAGTruth, not regulatory support or CIP acceptance, and its overall span-level F1 in the paper is lower than its example-level headline.

## 14. The bilateral claim and coverage contract

```text
BilateralClaim
  question_ref, question_role             # requirement-only | comparison | other structured ref
  requirement_id, atom_id, expression_path
  revision_id, valid_at, known_at, declared_scope
  regulatory_evidence[]                   # section_id, source_function, offsets, exact text, content hash
  operator_evidence[]                     # may be empty; same fields + current revision + link standing
  model_assessment                        # SUPPORTED | CONTRADICTED | UNRESOLVED (proposal)
  model_reason, counterevidence[]
  retrieval_coverage                      # packet population + omissions + source search boundary
  deterministic_checks[]                  # ref/side/span/scope/logic/numeric/source-function results
  challenge_advice[]                      # dissent/support/unknown, model and version, never a promotion
  final_assessment                        # checked documentary status, with unresolved reason
  review_status                           # machine_determined | approved | corrected | superseded
```

A `SUPPORTED` response means **the cited operator text supports this documentary obligation comparison**, not “the operator complies.” `CONTRADICTED` means the texts conflict in a stated way. `UNRESOLVED` covers absent operator evidence, incomplete retrieval, unparsed logic, invalid citation, conflicting readings, or insufficient facts. “Nothing in the retrieved scope addresses this atom” is not “the operator has no such control.”

The claim lattice enumerates the denominator. Every applicable atom is `ADDRESSED` or explicitly `OMITTED`, just as hunt sources have candidacy receipts. A requirement-only question does not need operator evidence; a comparison/gap question does. If `decomposition_defects` is non-empty, code renders verbatim requirement text plus the defect and refuses a complete-obligation verdict. `SINGLE` maps to one atom for evaluation, `EMPTY` stays unresolved, and unsupported expression shapes are never guessed into `ALL_OF`.

## 15. Compliance flow

```text
 [A. Resolve address + bitemporal scope]
   -> exact requirement/revision/applicability + source population
   |
   v
 [B. Obligation + policy graph]
   -> atoms, expression, cross-references, defects, constraint kinds
   |
   v
 [C. Precise bilateral packet]
   -> reviewed mappings first, lexical/vector candidates, parent/sibling/xref closure
   -> current source function, notes, omissions, AnswerContract
   |
   v
 [D. Model reader]
   -> one BilateralClaim proposal per atom + competing reading + counterevidence
   |
   v
 [E. Deterministic evidence and logic gate]
   -> named-side quote/offset/revision/scope checks
   -> numeric comparison + ALL_OF/ANY_OF/AT_LEAST_N evaluation
   |
   v
 [F. Grounded challenge (human-reviewable)]
   -> missing evidence / opposite reading / unsupported reason
   -> optional small verifier advice after Portal A/B
   |
   v
 [G. One closed repair hop]
   -> retrieve a named omitted section OR fix an existing citation OR downgrade/remove
   |
   v
 [H. Code renderer + full coverage receipt]
   -> checked claims, verbatim quotes, unresolved atoms and all omissions
   |
   v
 [I. Operator review -> mappings/notes/corrections]
   -> obligation cousins and retrieval priors on later questions
```

### 15.1 A/B/C — deterministic structure and two-sided retrieval

Resolve the exact ref before ranking. For a rollup, use the bounded conformance packet; for one Part, index then precise reads. Carry requirement-side Measures/GTB as interpretive roles, never silently as binding duties. Preserve operator source function so a copied standard traceability row or revision history cannot masquerade as implementation.

Retrieval order is reviewed mapping, proposed mapping, lexical/vector retrieval, then structural closure. An approved mapping can prioritize and explain the section to read; the reader still has to compare the texts. An operator note can explain intent or a decision and can supersede a generated answer, but does not establish execution. Packet omissions are inputs to the final unresolved state, not metadata dropped before generation.

This is where compliance cousins enter: atoms with similar actor/action/condition/constraint/cadence structure and their **reviewed** mappings/corrections can suggest candidate sections or a counterexample. A cousin never supplies the answer text or status. Requirement text always comes from the current revision; prior generated answers remain derived sources, not facts.

### 15.2 D — model proposes comparison, not structure

The model receives the atom and both evidence sides and must return:

- the exact atom id and citations it actually used;
- its proposed status and short comparison;
- the strongest alternative reading and what evidence would distinguish it;
- any condition, exception, permission, narrowed choice, or quantity that changes the comparison;
- `UNRESOLVED` when the necessary side or scope is missing.

It must not merge separate atoms into one impressionistic requirement verdict. Code adds any atom the model omitted as unresolved. Structured output is validated against a closed schema; invalid output is not “repaired” by guessing fields from prose.

### 15.3 E — code decides what is mechanically decidable

Code alone decides:

- whether the requirement/revision/scope and question role are valid;
- whether a citation resolves to the named section, side, atom, and current source revision;
- whether a quote exactly matches the named span and source function permits that use;
- whether retrieval was complete enough for the requested absence statement;
- numeric direction/unit/calendar comparability;
- the compound result from reviewed per-atom statuses;
- budget, truncation/refusal, repair count, response coverage, and memory write authorization.

Code does **not** pretend that substring presence entails semantic support. The model's per-atom status remains a proposal; deterministic checks can invalidate or downgrade it, not make it true by syntax. Independent semantic review remains necessary on the live acceptance set.

### 15.4 F — grounded challenge and optional verifier

The first challenger is structural: an independent reading sees one claim and its named evidence and returns `SUPPORT`, `CONTRADICT`, or `OPEN`, with the exact span responsible. Dissent cannot be averaged away. Material unresolved dissent makes the claim unresolved and tells the analyst which section to read.

A small verifier is evaluated only after that baseline:

- **LettuceDetect:** the [paper](https://arxiv.org/abs/2502.17125) reports 79.22% example-level F1 on RAGTruth, versus 63.4% for prompted GPT-4 and 65.4% for Luna; Table 3 reports 58.93% overall span-level F1. The current [project benchmark](https://github.com/KRLabsOrg/LettuceDetect/blob/main/docs/benchmarks.md) rounds the large model to 79.2%. These are different metrics from regulatory comparison. MIT code/model licensing is stated by the project.
- **MiniCheck-Flan-T5-Large:** [MiniCheck](https://arxiv.org/abs/2404.10774) reports a 770M model reaching GPT-4-level accuracy on its LLM-AggreFact evaluation. The [repository](https://github.com/Liyan06/MiniCheck) says sentence-level checking works best after claim decomposition. It is an alternative, not an assumed complement that must run beside LettuceDetect.

Neither has a Portal/NERC score or verified arm64 latency here. Choose at most one after an A/B over true supported, contradicted, wrong-side, negated, alternative/narrowed, and missing-evidence claims from real runs. A flag can trigger downgrade/repair; a clean result cannot upgrade. If adopted, run it as an optional host-native arm64 worker, ideally behind a Unix-domain socket so this design allocates no TCP port. A future TCP service needs a separate port/config decision. If unavailable, the checked response remains usable with `verifier=UNAVAILABLE`; no silent bypass.

### 15.5 G/H — closed repair and deterministic rendering

The only repair operations are:

1. `READ_OMITTED(section_id)` once when the packet named that exact section;
2. `CITE_EXISTING(span_id)` where the evidence was already returned but the model cited it incorrectly;
3. `CORRECT_REFERENCE(atom_id, section_id)` only when the contract has one unambiguous target;
4. `DOWNGRADE(atom_id, reason)`;
5. `REMOVE_REASON(atom_id)` while retaining the cited facts and unresolved status.

Repair cannot introduce a new obligation, assessment, fact, quote, or scope. After one hop, code renders:

- requirement and applicable scope;
- one bullet per atom with checked status/reason and exact regulatory/operator quotes;
- explicit unresolved atoms, contradictions, omitted sources, and verifier unavailability;
- the corpus/read boundary and “documentary comparison, not certification.”

No invalid entry disappears to make the answer look cleaner. `ComplianceQuotes` can remain a defensive stream guard during migration, but it is no longer the answer contract.

### 15.6 I — compounding memory without self-training

Strong memory consists of approved/rejected mappings, operator notes, and reviewed claim corrections with revision lineage and supersession. Weak memory consists of machine-determined claims and verifier advice. The next question may use strong memory to retrieve cousins and known counterexamples, never to bypass reading.

This mirrors the hunt's negative learning safely:

- a corrected wrong-side mapping reduces repeated retrieval cost;
- a known unsupported mapping is a negative cousin, not a permanent ban on a section after revision;
- a changed requirement/operator revision forces revalidation;
- a model's own answer is not promoted merely because it was stored or a verifier liked it;
- SME override rate, verifier disagreement, packet cost, and unresolved rate determine whether the memory helps.

## 16. Code/model decision boundary

| Decision | Owner |
|---|---|
| Requirement address, effective/known revision, applicability, source population | Deterministic store |
| Atom text/offsets/expression, source function, approved mapping status | Deterministic store + source-anchored decomposition |
| Which candidates to retrieve beyond approved mappings | Retrieval code; model may suggest semantic terms but cannot declare coverage |
| Whether operator prose semantically addresses an atom | Model proposal + independent review; unresolved when evidence is insufficient |
| Exact quote/source/side/revision/atom binding | Deterministic code |
| Numeric comparison and compound Boolean result | Deterministic existing evaluators |
| Entailment/unsupported-span advice | Optional measured verifier, veto/downgrade only |
| Repair eligibility, number of hops, final rendering and unresolved disclosure | Deterministic code |
| Mapping approval, intent, actual-world occurrence, response/certification | Operator/SME only |
| Memory promotion and supersession | Authenticated review path; never automatic from generated prose |

## 17. What is borrowed and what is new

### 17.1 External findings tied to Portal files/functions

| Source and measured result | Concrete consequence |
|---|---|
| [LegalBench-RAG](https://arxiv.org/abs/2408.10343): 6,858 expert-annotated query-answer pairs over >79M characters; naive retrieval at k=64 reached recall 76.39 with precision 1.29. RCTS+reranker moved aggregate recall@64 from 62.22 to 61.06 and precision from 1.45 to 1.81 in Table 7. | Keep `reading_assembly.assemble`, `compliance_read`, precise spans and omitted lists. Do not add a wide GraphRAG summary or equate document recall with answer support. |
| [RIRAG-2025 overview](https://aclanthology.org/2025.regnlp-1.1.pdf): on 446 hidden questions, best retrieval was R@10 0.787/MAP@10 0.663 and best RePASs 0.973; BM25+GPT-4 baselines were 0.455/0.446 RePASs. | Measure retrieval and answer separately on Portal. Do not infer chat correctness from a store hit or claim those ADGM scores transfer to CIP. |
| [LeSeR system paper](https://arxiv.org/html/2412.06009): retrieval recall@10 0.8201/MAP@10 0.6655; small-model RePASs ranged 0.3277–0.4340. | Supports changing the answer contract rather than only the retriever/model size. It does not predict Portal's 35B result. |
| [Cross-Policy Compliance Detection via QA](https://aclanthology.org/2021.emnlp-main.678.pdf): decomposed policy questions plus expression trees reached 0.59 accuracy out-of-domain versus 0.37 for entailment, with Not Enough Information explicit. | Direct support for `ObligationAtom` + `comparison.evaluate_expression` + `UNRESOLVED`, rather than whole-requirement entailment. Their expert-provided trees and policy domain are not Portal evidence. |
| [GraphCompliance v2](https://arxiv.org/html/2510.26309v2): MCC 0.802/0.682/0.793 on EU2UK/GDPR-13/CONTRACT; replacing both graphs with raw text reduced mean MCC from 0.759 to 0.697; structural expansion also mattered. | Supports using Portal's existing policy/reference graph and bilateral context. Do not import its learned gate or call V6 proven; Portal's own V6 live ablations remain pending. |
| [Policy→Tests](https://arxiv.org/html/2512.04408v1): schema-guarded extraction, deterministic checks and minimal judge/repair improved several span/slot metrics, but results varied by model and semantic de-dup sometimes reduced coverage. | Supports closed-schema repair and ablation. Do not add semantic dedup that can delete obligations, and do not treat a judge as truth. |
| [RAGChecker](https://arxiv.org/abs/2408.08067): separates retriever claim recall/context precision from generator faithfulness/context utilization/noise sensitivity. | The acceptance record needs per-atom evidence recall, claim support, wrong-side attribution, and omission separately, not one answer score. |
| LettuceDetect/MiniCheck results above | Supplies candidates for the advisory challenge only. Their RAG/fact-checking metrics do not establish CIP semantic correctness or Apple Silicon performance. |
| OSCAL Trestle/Lula/ComplyTime/CISO Assistant and generic GraphRAG/LightRAG candidates | **Changes nothing in this design.** Portal already has canonical storage and OSCAL export; these tools do not solve bilateral claim semantics, and the reviewed sources provide no NERC chat accuracy. No external GRC stack or GraphRAG retriever is added. |

### 17.2 Bounded novelty statement

The borrowed parts are precise legal retrieval, obligation decomposition and expression trees, typed policy/context graphs, schema-guided repair, small-model grounding checks, and human-owned mappings. The new composition here is:

1. one bilateral claim lattice carrying per-atom coverage and wrong-side provenance through retrieval, model comparison, deterministic logic, challenge, repair, and rendering;
2. two-sided obligation cousins driven only by reviewed mappings/corrections, with negative memory and revision invalidation but no answer reuse;
3. a shared hunt/compliance evidence state machine where native event effect and documentary expression evaluation occupy the same “substantive outcome” slot without being conflated;
4. verifier disagreement and SME corrections compounding as measurable retrieval/cost knowledge while remaining unable to promote a claim.

I found no publication in the bounded review combining those exact semantics. That is **[unverified as global novelty]**, and the mechanism itself is **[unverified until the live slices]**.

## 18. Compliance constraints and failure controls

- **64 GB Mac:** reuse the reading seat and existing store. No council fan-out, second 35B model, graph neural training, or mandatory new verifier. Bounded 12k-token rollup packets and precise one-Part reads are the latency control; no unmeasured `<60s` promise.
- **Native arm64:** any verifier must pass a real `platform.machine()`/binary/wheel check and an MPS/CPU latency measurement before adoption. Its 30–60 examples/sec paper number was not measured on this Mac and is not used as a target.
- **Deterministic evidence failure:** refused/truncated source text is unresolved, never “no results.” Missing actual prompt/applied-setting measurements fail the acceptance cell rather than reading as zero, matching `scripts/compliance_acceptance.py:179-244`.
- **No silent completeness:** atom omissions, packet omissions, corpus-boundary gaps, and parser defects survive to the answer. An absent operator section in retrieved scope is not a confirmed gap.
- **No semantic laundering:** quote match is not entailment; entailment is not legal scope; approved mapping is not satisfaction; operator note is not observed execution; model agreement is not reviewer agreement.
- **No self-compounding:** stored model prose and verifier output stay weak/derived. Only authenticated human decisions become strong mappings/corrections.
- **No seat bait-and-switch:** answer-contract changes and sampling A/Bs are separate live arms with applied settings recorded.

## 19. Build order and live acceptance slices

Every slice runs against the deployed service on the real store. Each completes in under one operator day and includes the six local CIP-007-6 acceptance cases (using the existing runner, never reading their private contents in design), the CIP-010-4 R1 requirement question, and independent reading of the transcripts. A format-only check is not semantic acceptance.

### Slice 1 — Capability probe + bilateral packet + checked deterministic renderer

**Build:** verify native structured output through the actual Pipeline/seat; return atoms/expression/AnswerContract/omissions in the existing packet; emit per-atom claims; enforce named-side quotes and code rendering. No new verifier and no sampling change.

**Keep:** current store, index+read/packet routes, refusal markers, reading seat, and defensive quote guard during migration. **Delete/bypass:** pooled prose as the structured answer contract and notices as the only correction. Do not resurrect retired coverage tools.

**CIP-010-4 R1 proof:** direct store read and chat agree on `found/resolved=true`; requirement text is non-empty; response names effective revision and quotes the standard side exactly; every atom is addressed or named as a decomposition/omission limitation; no “no results” statement and no requirement for operator evidence when the user only asks what R1 requires.

**CIP-007-6 proof:** all cited ids resolve on their expected sides; zero altered quote words; no truncation/refusal hidden in a pass; all applicable atoms have an outcome or explicit unresolved reason. Independent reviewers judge the six meanings against the sources. If structured output cannot survive the real tool loop, this slice stops as unproven; there is no prose-to-JSON fallback.

### Slice 2 — Expression/numeric gate + closed repair + obligation cousins

**Build:** activate `comparison`/`constraints` over checked atom proposals; add decomposition-defect handling, one closed repair hop, and reviewed-mapping/negative-cousin retrieval.

**Keep:** source-function closure, mapping/review stores, and existing expression evaluators. **Delete/bypass:** one-child/false-complete structure, free-form repair, semantic answer dedup, and approved-mapping-as-satisfaction.

**Acceptance focus:**

- `choice`: all permitted alternatives and any operator narrowing are reported correctly; an incidental “and/or” does not flip logic; no false gap.
- `no_operator_side`: the result is explicitly `UNRESOLVED` with the read boundary, not a confirmed gap and not an operator restatement presented as proof of implementation.
- `interval`: comparator direction, units/calendar qualifiers, and operator-note side are correct; performing the duty more often than required is not reported as a gap.
- `parent` and the remaining cases: all conjuncts/dependencies are enumerated, omitted evidence stays unresolved, and independent reviewers find no meaning regression from Slice 1.
- CIP-010-4 R1 remains correct after structural evaluation; if its atoms do not decompose cleanly, the answer says that rather than manufacturing a complete lattice.

A repair that adds new facts fails the slice. Ablate cousins to show they reduce retrieval cost/errors without changing the underlying answer.

### Slice 3 — Advisory verifier A/B on real accepted and rejected claims

**Build:** run at most one arm64 verifier on frozen Slice 2 claims and give it downgrade-only authority. Preserve both human-readable disagreements and latency/cost receipts.

**Acceptance:** the set includes true supported, contradicted, wrong-side, negated, narrowed-choice, missing-operator, and unsupported-reason examples drawn from the real acceptance runs. Report example-level and span-level results separately, false flags on valid claims, missed fabricated claims, unresolved coverage, arm64 architecture, latency, and peak memory. The six CIP cases and CIP-010-4 R1 then run with the verifier active and must not regress independently reviewed meaning. If it adds no discrimination beyond the structural challenger, do not ship it.

### Slice 4 — Reviewed memory + full ablation and cost gate

**Build:** activate reviewed mapping/correction cousins and revision invalidation; compare no-graph, no-cousins, no-verifier, no-repair, cold-memory, and full-blend arms on the same frozen inputs.

**Acceptance:** full blend improves independently reviewed per-atom correctness/coverage or reduces cost without semantic regression. Memory cannot bypass fresh reads; a revised source revalidates; stored answers cannot become strong labels. Report prompt tokens, native tool bytes, wall time, model calls, peak memory, unresolved rate, SME override rate, and cost per correctly resolved atom. CIP-010-4 R1 and all six CIP-007-6 cases pass the same source/side/quote/truncation checks, with semantic review unchanged or better. Otherwise keep the incumbent and mark the blend unproven.

## 20. Compliance acceptance record required from every slice

```text
identity: commit, config/prompt/model/applied settings, requirement/revision, memory digest
scope: question role, valid_at/known_at, applicability, declared corpus and read boundary
structure: atom ids/expression/dependencies/decomposition defects/omitted atoms
retrieval: candidates by source, mapping standing, source function, packet omissions and refusals
claims: per-atom model proposal, deterministic result, challenge, repair, final status
citations: section/revision/side/offsets/hash/exact quote result for every claim
meaning: independent reviewer verdict per case, including choice/no_operator_side/interval/parent
CIP-010-4 R1: direct-store result, chat result, revision, quote fidelity, decomposition limitation
cost: prompt/tool tokens and bytes, model calls, wall time, verifier time, peak memory
memory: cousins read, approvals/corrections written, revision invalidations, SME overrides
ablations: graph/cousin/verifier/repair/memory arm and any semantic or cost delta
```

The run fails if any required measurement is missing. A polished answer with an absent receipt is not evidence.

---

## 21. Claim and uncertainty register

- **Verified by code reading:** the file/function behavior attributed to HEAD above; the existence of investigator, old hunt, detection, Bully, compliance, and Pipeline mechanisms; the remaining step-tally/asymmetry and pooled-quote boundaries.
- **Verified as historical receipts, not re-run:** dated hunt recall/loss measurements, investigator commit receipts, compliance seat comments, V6 pending limitations, and the 2026-12-08 payload/refusal commit contents.
- **External and scoped:** Bully's self-reported vulnerability workflow, CROGL's vendor-described operating model, and each paper/project's own numbers. None is a Portal score.
- **Unverified:** every proposed mechanism's live efficacy, global novelty, CIP-010-4 R1 behavior on the current deployed chat, native structured-output support through the actual tool loop, unseen-source aggregate feasibility/cost, and all arm64 verifier accuracy/latency.
- **Not done:** no product code, no tests, no sealed keys/private cases, no live service/model/Splunk/store call, no model-seat or threshold change, and no claim that a passing unit suite proves either design.

The design is deliberately falsifiable. If the live slices do not show better evidence coverage and meaning without quiet-day or unsupported escalation, the answer is “unproven—keep the incumbent,” not another mechanism.
