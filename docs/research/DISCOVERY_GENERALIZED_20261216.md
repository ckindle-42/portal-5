# Generalized Security Discovery — Design 2026-12-16

## 1. Problem statement

Live neutral investigations (three batches, four estates, no target supplied) returned 0/4
confirmed, 2 partial, 0 false compromise claims; targeted investigations on the same estates
were 5/6 correct (`coding_task/scratch/security-takeover-20261215/auto-discovery-design.md`).
Two attempts to add within-data leads to `casefile_hunt` failed live and were reverted
(`f43694e2f`, `1fed81a10`). The current hunt ranks only current-window versus prior-7-day
novelty over three CIM data models (`evidence.py:3421-3488`). Novelty versus history cannot be
the whole of proactive discovery.

The investigator must adapt to available telemetry — long history, short windows, new
infrastructure, persistent malice, noisy operations — without dataset-specific rules. This
document designs that adaptive discovery and produces at most three implementation briefs.

## 2. How experienced analysts start without a target

### 2.1 The practitioner's mental model

An experienced SOC analyst opening a new estate with no target builds a mental model of
*normal*, then looks for violations. The sequence: (1) **Census** — what data exists, how
much, for whom, since when (Bianco 2023, PEAK Prepare; nhimg.org: "pick the pattern from
the behaviour"). (2) **Baseline** — cadence, volume, entity population per source (Thor
Collective 2025: "anomalies practically jump off the screen"). (3) **Signal selection** —
which discovery signals are *computable* given the telemetry present. (4) **Candidate
generation** — run computable signals, merge, rank. (5) **Investigation** — pivot, prove or
disprove.

The critical insight: step 3 is *adaptive*. The analyst has a menu of signals and picks
what the telemetry supports. Every prior attempt in this repository ran a fixed pipeline
and hoped the telemetry matched.

### 2.2 The six discovery signals

From the briefs, the hunt reviews, and outside sources (Bianco 2023; nhimg.org 2026;
Mandiant via Strike48 2026; MITRE TTP-based hunting 2019), experienced hunters use six
classes of signal, listed in the order an analyst would reach for them:

| Signal | Question it answers | When it works | When it fails |
|--------|---------------------|---------------|---------------|
| **Detections / risk aggregation** | "Did something already written fire?" | Always — if detections exist | No detections = no signal |
| **Rare / first-seen** | "Has this value or combination been seen before?" | Long history, stable estate | Short history, new infrastructure |
| **Behavioural deviation** | "Is this entity behaving differently from its own past?" | Weeks of baseline per entity | No baseline, seasonal shifts |
| **Unusual relationships** | "Do entities that should not co-occur appear together?" | Cross-source identity resolution | Entity fields not normalised |
| **Suspicious sequences** | "Did step A then B happen to the same entity?" | Ordered event streams, common entity key | Clock skew, entity aliasing |
| **Cross-entity correlation** | "Does what happened to entity X also appear near entity Y?" | Rich entity graph, multiple sources | Sparse graph, single-source estate |

No signal is always available. The design must compute whichever subset the telemetry
supports, merge them, and rank the union — without dataset-specific rules.

### 2.3 Choosing among signals by available telemetry

The practitioner's decision tree (PEAK, nhimg.org, `docs/hunt/PRACTITIONER_REVIEW.md`):

- **History ≥7d, CIM present** → rare/first-seen, deviation, detections (current
  `casefile_hunt` path).
- **History absent or <48h** → skip rare/deviation; use detections, cross-entity
  correlation, within-window structure (volume outliers, unusual relationships).
- **Network-only** → cross-entity on destination IP, rare destinations, TLS fingerprint
  novelty, DNS volume anomalies.
- **Auth-only** → unusual (user, dest) pairs, first-seen privilege use, off-hours access.
- **Cloud API-only** → new API operations per principal, unusual source ASN, first-seen
  (principal, action) pairs (nhimg.org 2026: "most useful patterns for non-human
  identities").
- **Process-rich** → new (host, process) pairs, unusual parent-child, command-line rarity.

**Each telemetry shape has its own signal set; the system must detect which shape it has
before choosing signals.** This is the census stage.

## 3. Inventory — what existed, what worked, what failed

### 3.1 Statistical notables (`core/hunt/notables/`, 31,783 lines)

**What it was:** Uniform per-source sampling → behaviour extraction → scoring by deviation,
misfit, rarity, similarity → ranking → cross-source case building.

**Effective:** Misfit shape mining (`misfit.py:63`) — vocabulary-free structure learning.
Per-file read receipts and coverage discipline. Scoreboard (`scoreboard.py`) for honest
reachability measurement. Parser and partition miner for source-specific fields.

**Failed:** botsv2: 226.3M events, 266,058 read (0.117%); 21/24 key artefacts had zero
events (`docs/hunt/PRACTITIONER_REVIEW.md`). Build families scored 11/11, 14/15, 11/12 of
reachable @50 — ranker at ceiling, coverage binding. DEFAULT_WEIGHTS: 31/57 to
`similar_to_known` (AUC 0.443, below chance), 0 to `alerts`/`peer_rare`
(`notables/merge.py:12-18`). Measured marginal weights computed but never consumed
(`docs/hunt/ORCACYBER_DEEP_DIVE_2.md`). `MISFIT_MAX_SHARE=0.01` dropped 1,042/1,299
shapes — removed novel sources because they were novel (`misfit.py:52-53`). `tstats` value
enumeration returned 0 rows — asked for search-time fields Splunk cannot aggregate
(`docs/hunt/ORCACYBER_CODE_REVIEW.md`).

**Status:** Retired. Misfit miner, parser, per-file read machinery, scoreboard reachability
instrument are individually sound.

### 3.2 Calibrated review spine (`core/review/`, 6,939 lines)

**What it was:** Deterministic funnel scoring every unit against a benign calibration set
using split-conformal quantiles. Two channels: `unusual` (tail remarkability × cohesion)
and `known_similar` (cosine to nearest anchor). Outcomes: RECOGNIZED_NORMAL,
KNOWN_INSTANCE, COUSIN, NOVEL.

**Effective:** No typed-in cutoffs — thresholds are quantiles of benign null
(`calibration.py:43`). Compounding analyst verdicts (`verdicts.py`). `wall.py` label-free
assertion: precision 0.72 leaky vs ~4-6% blind.

**Failed:** Shipped discovery constants flagged 81% of benign units, ranked implants at
chance (AUROC 0.42-0.53) (`funnel.py:18-21`). Never wired to investigator or hunt. Five
Bully ingredients (hallucination bin, recorded negatives, compounding knowledge, cousins,
cost per finding) built but none reached the live hunter
(`docs/research/DESIGN_BLEND_ORCACYBER_20261208.md`).

**Status:** Preserved, live for review-window concerns, but isolated. Calibration machinery
is the strongest discovery infrastructure in the codebase.

### 3.3 Model-led investigator (`core/investigator/`, 8,208 lines)

**What it was:** Multi-session team. Parts explore in parallel; lead connects findings;
challengers falsify conclusions.

**Effective:** Grounded challenge — every claim cites shown rows, never model-supplied
values (`challenge.py:329`). Matches AIDA's control flow (F1 0.958, FNR 40.4% → 3.1%).
Only path that found a real intrusion (botsv3; botsv2 all 7 key items in case 1).

**Failed:** botsv2: 7 action cases vs bar of 6. ~4h/day, ~70% thinking tokens. No memory
between runs. Temperature 1.0 (`config/portal.yaml:2987`). Prompt budget from transport
window (262K), not effective (64K) — 3.6× over.

**Status:** Live, targeted investigations 5/6 correct. Needs review spine as sense organ
and memory.

### 3.4 casefile_hunt (`casefile/evidence.py:3421-3488`)

**What it is:** Current-window vs prior-7-day baseline over three CIM models. Leads from
new (host, process) pairs, new destinations, new (user, dest) pairs, rare destinations,
non-CIM security hosts. Ranks by (new-entity count, new-destination count, event count).

**Effective:** Deterministic, bounded (60 queries), fast. Targeted investigations 5/6
correct.

**Failed:** 0/4 confirmed neutral hunts. Two within-data lead attempts failed live, reverted
(`f43694e2f`, `1fed81a10`). Cannot adapt to telemetry shape — CIM fallback is raw host
counts (`evidence.py:3154`), not discovery. No detections, no cross-entity, no sequences.

**Status:** Live, single-signal (novelty-only), not adaptive.

### 3.5 Sigma risk hunt (`core/investigator/risk_hunt.py`, 2,463 lines)

Detections as input, never verdict. Downloads SigmaHQ rules, compiles, exports matching
events, scores entities by severity-weighted accumulated risk. Supports live Splunk and
DuckDB estates. Live, independent, not wired into `casefile_hunt`. Should feed the merged
pipeline as Signal 1.

### 3.6 Entity graph and episodes (`core/hunt/graph.py`, `episodes.py`)

Schema-free co-occurrence graph (`graph.py:182`) from raw events; episode grouping by
contiguous host-hours and shared key=value (`episodes.py:49-143`). Graph captures
cross-entity relationships without predefined schema. Episodes group related activity into
investigable units — which notable generators needed but never consumed
(`docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`). botsv2: 15,921 entities / 125,016
episodes / 219,230 links; 53,075 events without entity. Retired. Graph concept is
load-bearing for cross-entity correlation; episodes for sequence detection.

## 4. Telemetry-adaptive discovery design

### 4.1 Architecture overview

**Stage 0: CENSUS** — What indexes/sourcetypes/CIM models exist? How much history? What
entity fields populated? → `TelemetryShape`. Cost: ~10-20 tstats queries, seconds.

**Stage 1: SIGNAL COMPUTATION** — For each signal the TelemetryShape supports: detections,
rare/first-seen, deviation, unusual relationships, suspicious sequences, cross-entity
correlation. Each produces `(entity, score, evidence)`. Cost: proportional to signals
available, bounded.

**Stage 2: MERGE AND RANK** — Union candidates, combine with calibrated weights (conformal
p-values where available), promote top-K. Deterministic, no model.

**Stage 3: INVESTIGATION** — Top-K become `casefile_investigate` targets. Review spine
calibrates. Analyst verdicts compound into anchors for next run.

### 4.2 Stage 0: Census — telemetry shape detection

The census answers: **which signals can I compute for this estate?** It runs ~10-20
bounded `tstats` queries (1.0-3.0s each on indexed fields;
`docs/hunt/ORCACYBER_HUNT_PLAN.md`): sourcetype inventory per index; history depth per
source (`earliest`/`latest _time`); entity field coverage (`dc(host)`, `dc(src)`,
`dc(user)` by sourcetype); CIM model probes (Endpoint, Authentication, Network_Traffic,
Web); detection probe (risk/ESCU/alert event count).

Output: a `TelemetryShape` record with `history_days`, `cim_models`, `entity_fields`
(host/src/dest/user/process populated or not), `has_detections`, `has_processes`,
`has_auth`, `has_network`, `has_cloud_api`, `has_dns`, `source_count`. This is the
adaptive gate — every subsequent stage reads it to decide which signals to compute.

### 4.3 Stage 1: Signal computation

Each signal is an independent module that reads `TelemetryShape` and either computes or
declines. A signal that declines reports *why* (missing history, missing fields, missing
CIM model) — this is the coverage ledger.

#### Signal 1: Detections and risk aggregation

**Prerequisite:** `has_detections = true`. **History:** none. Reuse `risk_hunt.py`'s Sigma
pipeline — compile rules, export matching events, score entities by severity-weighted
accumulated risk. Surface ESCU/correlation-search hits. Output: `(entity, risk_score,
matched_rules, evidence_rows)`. Prior: `risk_hunt.py:579-1045`. Live, proven.

#### Signal 2: Rare and first-seen activity

**Prerequisite:** `history_days ≥ 7`, entity field populated. For each (entity_field,
value) pair in current window, check prior history. New pairs are leads. Rarity is
`estate_hosts / dc(source_hosts_for_destination)` (`evidence.py:3247`). History scaling:
≥30d → full lookback; 7-29d → available history with short-window note; <7d → **signal
declines** (nhimg.org 2026: "windows of 1 to 7 days may produce more false positives").
Prior: `evidence.py:3024-3102`, `evidence.py:3247-3295`. Live for CIM; extend to non-CIM.

#### Signal 3: Behavioural deviation

**Prerequisite:** `history_days ≥ 14`, entity field populated. Per entity, compare
current-window behaviour vector (distinct processes, destinations, auth peers, hourly
volume) to prior-history vector. Deviation = z-score of current vs prior median/MAD per
dimension. 14 days covers ≥1 weekly cycle. Prior: `core/hunt/engine.py:136-178`
(`host_hour_novelty`, `_burst`). Retired but algorithm sound.

#### Signal 4: Unusual relationships

**Prerequisite:** ≥2 populated entity fields. Build bipartite co-occurrence graph from
current window. Find edges new versus prior (entity A never seen with entity B before).
Weight by entity rarity. Prior: `graph.py:54-182`. Retired; concept correct, needs
current-vs-prior scoping.

#### Signal 5: Suspicious sequences

**Prerequisite:** Process or auth data with consistent entity key and timestamps.
Structural templates (not attack-specific): **fail-then-succeed** (multiple failures then
success for same entity); **enumerate-then-act** (high distinct-target count then
non-enumeration activity); **install-then-connect** (new process followed by new network
destination from same host). Each is ordered and same-entity. Prior: none in codebase.
Episodes module (`episodes.py:49-86`) is the structural primitive but was never consumed
by a sequence detector. Outside: nhimg.org 2026 sequence pattern; Elastic higher-order
rules (Elastic Security Labs 2026).

#### Signal 6: Cross-entity correlation

**Prerequisite:** ≥2 entity types populated, ≥3 sourcetypes. For each entity flagged by
signals 1-5, expand to graph neighbours (signal 4). If ≥2 independent signals flag
graph-neighbours, the neighbourhood is a compound lead. Prior: `relate.py:36-38` (40
seeds, hard-gated to training indexes). Retired; concept correct but was gated to known
indexes, preventing blind operation.

### 4.4 Stage 2: Merge and rank

#### Combining signals

Each signal produces `(entity, score, evidence)` tuples. Merge: (1) union by entity;
(2) per-entity, collect flagged signals and scores; (3) where a signal has conformal
calibration (`calibration.py`), use calibrated p-value; otherwise measured default weight;
(4) multi-signal bonus — ≥2 independent signals outrank one at same score (hunt plan:
"require 2+ independent evidence pieces"); (5) coverage penalty — unknown sourcetype
ranks below well-understood source.

#### Ranking

`(number_of_independent_signals desc, combined_calibrated_p asc, evidence_count desc)`.
Deliberately simple. Prior mistake: unweighted breadth-sum
(`docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`) and 31/57 to `similar_to_known` at AUC
0.443. Fix: count independent signals first, then calibrated p-values within that tier.

#### Straggler and time-bound handling

**Stragglers** (one weak signal): kept, ranked below multi-signal. **Time bounds:** each
lead carries evidence time range — persistent (full window) or bursty (sub-window
cluster). **Empty results:** a signal returning zero reports to coverage ledger; if census
predicted it would work but it returned nothing, that is itself a finding.

### 4.5 Budget discipline

Budgets in **queries, not seconds.** Census: ~20 queries. Each signal has a per-signal
cap. Total stages 0-2 default: 120 queries. Stage 3 has its own budget (60 per
`casefile_investigate`). Lesson: time budgets are unreliable — query latency varies 10×
between indexed and search-time fields (1.0-3.0s vs 72.8s;
`docs/hunt/ORCACYBER_HUNT_PLAN.md`). Query budgets are predictable.

### 4.6 What is not in the design

- **No dataset-specific rules.** TelemetryShape determines which signals fire; signals are
  structural, not attack-shaped.
- **No typed-in thresholds.** Cutoffs are conformal quantiles or measured from the estate's
  own distribution.
- **No model in stages 0-2.** Model enters only at stage 3. Stages 0-2 are deterministic
  and auditable.
- **No sampling.** Prior system's 0.117% read rate was the binding constraint. Census uses
  `tstats` aggregates (indexed, fast); signals use targeted queries. No uniform sampling.

## 5. Falsifiers

The following outcomes on the live neutral estates would show the design does not work:

### 5.1 Hard falsifiers

1. **Census returns no TelemetryShape on any neutral estate.** `tstats` aggregates cannot
   characterise the estate → entire pipeline dead.
2. **All six signals decline on any estate.** No signal computable → design has a gap.
   Must fall back to honest "here is what exists, here is what we cannot compute."
3. **Merge produces more false positives than current hunt.** If multi-signal merge ranks
   benign above current novelty leads (5/6 correct on targeted investigation), merge is
   making things worse. Measure: top-10 entities → `casefile_investigate` → compare
   confirmation rate to 5/6.

### 5.2 Soft falsifiers

4. **Census >60 seconds** → skipped in practice, pipeline reverts to fixed-signal.
5. **Query count >200** → budget discipline failed (e.g., cross-entity graph explosion).
6. **Census-predicted signal returns zero on all four estates** → census wrong about
   prerequisites (e.g., history exists but in unparsable format).

### 5.3 What would confirm

7. **≥1 of 4 neutral hunts confirms with a compound lead** (≥2 independent signals) that
   current hunt missed — minimum proof that multi-signal adaptive discovery adds value.
8. **Confirmation rate on top-10 ≥ 5/6** on targeted investigations — at least as good as
   current on known-good cases while finding new things.

## 6. Slice plan

Each slice is independently provable live. Slices are ordered by dependency — each slice
builds on the previous one.

### Slice A: Census and TelemetryShape (1/2 day)

Stage 0 — census queries and `TelemetryShape` record. **Prove live:** run census on four
neutral estates, compare to manual `tstats count by sourcetype`. **Pass:** <60s per estate,
correct CIM/entity/detection identification, ≤20 queries. **Depends on:** nothing.

### Slice B: Detections + rare/first-seen (1 day)

Wire `risk_hunt.py` as Signal 1. Extend `_process_leads`, `_network_leads`,
`_account_leads`, `_rare_destination_leads` to non-CIM sourcetypes driven by TelemetryShape
(Signal 2). **Prove live:** run on four estates; Signal 1 produces risk-scored entities
where detections exist; Signal 2 produces leads where history ≥7d; compare to current
`casefile_hunt` (should be superset). **Pass:** ≥1 entity from Signal 1 on detection estate;
≥1 lead from Signal 2 on history estate; graceful decline where prerequisites unmet.
**Depends on:** A.

### Slice C: Signals 3-6 and merge (2 days)

Deviation, unusual relationships, suspicious sequences, cross-entity correlation. Merge
and rank stage. **Prove live:** full pipeline on four estates; compare top-10 to current
`casefile_hunt`; `casefile_investigate` new entities. **Pass:** ≥1 new entity confirms on
≥1 estate; ≤120 queries; merge <5s. **Depends on:** B.

### Slice D: Investigation integration and compounding memory (1 day)

Wire top-K into `casefile_investigate`. Wire verdict store so analyst verdicts compound
into anchors for next run. **Prove live:** run pipeline + investigation on neutral estate,
record verdicts, re-run hunt, verify calibration updated. **Pass:** verdicts appear as
anchors; re-calibration changes ≥1 outcome on ≥1 estate. **Depends on:** C.

**Total: 4.5 days.** Each slice independently committable and provable.

## 7. Risks

### 7.1 Census may be wrong about prerequisites

Census says "history ≥ 7 days" but data may be degenerate (all events in one sourcetype,
one host, one timestamp). Mitigation: census reports "history for ≥N distinct entities in
≥M sourcetypes," not just "history exists."

### 7.2 Cross-entity correlation may explode

Large estate → millions of edges. Prior `graph.py` had per-event budgets
(`MAX_VALUES_PER_EVENT=64`, `MAX_EDGES_PER_EVENT=512`) but not per-query. Mitigation:
signal caps total query count and total edge count, declines if exceeded.

### 7.3 Sequence detection needs consistent clocks

Clock skew between sourcetypes → wrong ordering. Prior S6 rung 1 failed on 2-second
coverage gap (`docs/hunt/ORCACYBER_DEEP_DIVE_2.md`). Mitigation: wider windows (minutes,
not seconds) when clock quality unknown; note imprecision.

### 7.4 Multi-signal ranking may over-weight weak signals

Prior: 31/57 to AUC 0.443. Defence: "count independent signals first" — but a weak signal
firing on many entities can still dominate. Mitigation: signal firing on >50% of entities
is suspect; down-weight or exclude (population prevalence check, not typed-in threshold).

### 7.5 No model in stages 0-2 means no narrative

Deterministic pipeline produces ranked entities with evidence but no narrative. Narrative
comes from model at stage 3. Without model, output is a triage list, not a report.
Acceptable — ranked list is better than no discovery.

## Sources

- Bianco, D. (2023). "Hypothesis-Driven Hunting with the PEAK Framework." Splunk.
  https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html
- nhimg.org (2026). "Detection Logic Patterns: Threshold to Baseline Rules."
  https://nhimg.org/detection-logic-patterns-reference
- nhimg.org (2026). "Rare Destination — Definition & Examples."
  https://nhimg.org/glossary/rare-destination
- Thor Collective (2025). "Baseline Bonanza: Ten Baseline Hunts You Should Do."
  https://dispatch.thorcollective.com/p/baseline-bonanza-ten-baseline-hunts
- Elastic Security Labs (2026). "Higher-Order Detection Rules."
  https://www.elastic.co/security-labs/higher-order-detection-rules
- Strike48 (2026). "Proactive Threat Detection: A SOC Threat Hunting Playbook."
  https://www.strike48.com/post/proactive-threat-detection
- MITRE (2019). "TTP-Based Hunting."
  https://www.mitre.org/sites/default/files/2021-11/prs-19-3892-ttp-based-hunting.pdf
- MITRE (2016). "Finding Cyber Threats with ATT&CK-Based Analytics."
  https://www.mitre.org/sites/default/files/2023-08/16-3713-finding-cy-threats-with-attack-based-analytics.pdf
- Pautov, A. (2026). "Malicious Activity as a Statistical Signal."
  https://1200km.com/articles/read/2026/2026-04-20-malicious-activity-as-a-statistical-signal
- CrowdStrike (2026). "Exposing Insider Threats Through Data Protection, Identity, and HR Context."
  https://www.crowdstrike.com/en-us/blog/exposing-insider-threats-through-data-protection-identity-hr-context/
- Repository documents: `coding_task/BRIEF_DESIGN_BLEND_ORCACYBER_20261208.md`,
  `coding_task/BRIEF_OPEN_DESIGN_ORCACYBER_20261208.md`,
  `coding_task/BRIEF_ORCACYBER_DEEP_DIVE_2.md`,
  `docs/research/OPEN_DESIGN_ORCACYBER_20261208.md`,
  `docs/research/DESIGN_BLEND_ORCACYBER_20261208.md`,
  `docs/hunt/PRACTITIONER_REVIEW.md`, `docs/hunt/SCOREBOARD.md`,
  `docs/hunt/ORCACYBER_CODE_REVIEW.md`, `docs/hunt/ORCACYBER_HUNT_PLAN.md`,
  `docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`,
  `docs/hunt/ORCACYBER_DEEP_DIVE_2.md`, `docs/hunt/ORCACYBER_DEEP_DIVE_3.md`.

## 8. Independent challenge

Written 2026-12-16 by a second model family against the code at `be82fd25b` and the takeover
receipts (`coding_task/scratch/security-takeover-20261215/eval-neutral-3/`, `eval-targeted*`, keys
under `/Volumes/data01/hunt_keys/`). Every anchor below was re-read at HEAD.

### 8.1 Claims that do not match the code or records

1. **The founding record does not support "same estates".** §1 says targeted investigations
   scored "5/6 on the same estates" as the neutral 0/4. The targeted batch c1–c6 ran on
   `hb_ait_fox`/`hb_ait_harrison` (`eval-targeted/c1.json`, `c2.json`, `c6.json`); the neutral
   batch ran on wardbeck/wilson/flaws_aws/kyoushi (`eval-neutral-3/`). Different estates. The
   cited evidence (`coding_task/scratch/security-takeover-20261215/auto-discovery-design.md`)
   is not committed in this repo, and no committed doc records either number, so §5.3.8's bar
   ("top-10 ≥ 5/6") inherits a baseline measured elsewhere. Worse, "0/4 confirmed" is read as
   failure without ground truth: the neutral keys do contain attacks (`ait_wardbeck_key.json`:
   dnsteal exfil on inet-firewall), but a run answering "not demonstrated" on a *benign* estate
   would be correct, and the four neutral verdicts were never adjudicated against keys.
2. **§3.1's merge-weight record is wrong three ways.** `notables/merge.py:13-19` has
   `similar_to_known: 31, deviation: 26, misfit: 6, alerts: UNMEASURED_WEIGHT(=1), peer_rare: 0`
   (alerts 1, not 0, since `be82fd25b`), so the share is 31/64, not "31/57"; no version sums to
   57 (`d41efa4dc` summed 63). AUC 0.443 is the *santos fold only*
   (`docs/hunt/GENERATOR_WEIGHTS_REPORT.md:122`: kyoushi 0.904, russell 0.418). And "31/50 head
   slots" (measured occupancy, `ORCACYBER_DEEP_DIVE_2.md:73-78`) was conflated with the weight
   ratio. Same class: §3.6's "15,921 entities / 125,016 episodes / 219,230 links / 53,075
   events without entity", attributed to `ORCACYBER_ULTRA_REVIEW_20261202.md`, appears nowhere
   in that doc or any repo file — an unciteable number carrying a citation.
3. **§7.3 invents the S6 failure.** "Prior S6 rung 1 failed on 2-second coverage gap" — the
   record says rung 1 was *dead in code* because `ACCEL_QUERY` read `datamodel_name`, a field
   `/services/admin/summarization` does not have (`ORCACYBER_DEEP_DIVE_2.md:76-83`, §3.7 live
   probe; "2-second coverage gap" exists in no docs/hunt file). The design mitigates clock skew
   and misses the lesson: probe the endpoint with a control query before trusting a census read.
4. **§3.1 stitches two different botsv2 measurements into one sentence.** 226.3M events /
   266,058 read / 0.117% is `PRACTITIONER_REVIEW.md:20-22`; the 21/24-zero-events figure comes
   from the BOTSV2 diagnosis of 266,560,601 events with a 306,466-event read slice
   (`OPEN_DESIGN_CARBON_20261208.md:45`). Different denominators.
5. **Small anchors that miss:** `config/portal.yaml:2987` is a tool-list line — temperature 1.0
   is `:3008`, context 262144 `:3006`; "3.6× over" does not reconcile (262144/65536 = 4.0×) and
   the 64K-effective figure traces to Qwen3 notes (`OPEN_DESIGN_ORCACYBER_20261208.md:187`).
   `challenge.py:329` is `_hostile_majority`; the shown-rows grounding contract is
   `challenge.py:76-101`, `:439-449`, `:518`. `core/investigator/` is 11,388 lines, not 8,208.
   casefile_hunt's soft budget is ≤20 queries (`evidence.py:3486`), not "60" — 60 is scope's
   (`evidence.py:276`). Signal 2's "rarity is `estate_hosts / dc(source_hosts)`" —
   `evidence.py:3232-3238` computes no ratio; it is `dc(src)` per destination capped at
   `RARE_DESTINATION_SOURCE_CAP = 2` (`evidence.py:152`). §3.2's "never wired to investigator
   or hunt" overstates: review is imported by `investigator/jobs.py:22`, `risk_hunt.py:1490,1574`,
   `hunt/executor.py:18`, `notables/run.py:17`; only the funnel/calibration scoring is unwired.
   §1's "two attempts … reverted (f43694e2f, 1fed81a10)" lists an attempt and its own revert;
   a third window mechanism (`b17e35ba3`) was also reverted (`93b413fb9`), with no receipt.

### 8.2 Signals likely to fail on the actual target estates

- **Short estate (kyoushi, 6.1 days: 2021-03-22→28, 2.43M events).** Signal 2 declines below
  7 days — a typed-in cutoff of exactly the kind §4.6 forbids — yet the only compound lead the
  neutral run found there came from first-seen versus an *empty prior* (rank 1–3 in
  `eval-neutral-3/hb_kyoushi_s1_v2-owui.txt`); declining Signal 2 there removes the only signal
  that produced anything. The deeper bug: `history_days` from index bounds is the wrong
  predicate — Signal 2 needs "a non-empty prior window exists for the window being hunted",
  false on kyoushi for every day.
- **New/benign-noisy estate (wardbeck).** The receipt shows 26/26 hosts first-seen in the
  single active day (13,503 web events, zero prior-7d). §7.4's prevalence mitigation — a
  signal firing on >50% of entities is suspect, down-weight or exclude — then excludes
  Signal 2 exactly when everything genuinely is first-seen. Meanwhile the keyed attack
  (`ait_wardbeck_key.json`: audit.log/dnsmasq.log on inet-firewall, internal_share) sits in
  logs the run never read — it investigated the `web` index's cacti hosts. Census-as-designed
  (per-index, §4.2) does not answer the question that decided this run: *which index and
  which window*.
- **Cloud-API-only (flaws_aws, single sourcetype aws:cloudtrail).** Signals 4/6 decline on
  their prerequisites (≥3 sourcetypes); CIM-based Signal 2 declines (receipt: Endpoint/
  Network_Traffic/Web/Intrusion_Detection all no_coverage). What remains is §2.3's cloud list
  — new API operations per principal, first-seen (principal, action) — with no prior art, no
  slice, and a measured noise floor: 26,220 events / 608 distinct APIs for user `backup`,
  Scout Suite/aws-cli/Kali user agents. First-seen pairs rank the auditor's tooling, not the
  threat; whether the keyed 1.86M rows (`flaws_aws_key.jsonl`) hold a confirmable attack is
  unadjudicated, so "0 confirmed" here may be correct behaviour.
- **Raw/search-time estate (wilson, 4.6M dnsmasq/syslog).** Census probes entity coverage with
  `tstats dc(src)/dc(user) by sourcetype` — search-time fields return 0 rows under tstats
  (`ORCACYBER_CODE_REVIEW.md:183-191`, `:404`), so the census reports fields unpopulated where
  they are populated, and Signal 2/5 gate off. The estate's actual recorded failure differed
  again: every hunt component came back *incomplete*, zero hypotheses, and the model fell back
  to `casefile_scope` on guessed indicators (8.8.8.8). "All signals decline → honest ledger" is
  precisely the neutral run's output; it confirmed nothing.

### 8.3 Ranking and merge weaknesses

1. **The calibrated p-value path is unavailable blind, so the merge degenerates to
   DEFAULT_WEIGHTS.** Split-conformal thresholds require ≥ ceil(1/alpha)−1 benign scores
   (`calibration.py:36-51`), and a channel without calibration raises nothing
   (`funnel.py:14-16`). A blind estate has no benign null: built from the estate under test it
   is contaminated by the attack; pooled from other estates it repeats the measured
   cross-family pooling error (`GENERATOR_WEIGHTS_REPORT.md:116-127`). Step 3 of §4.4 always
   lands on "measured default weight" — the mechanism that gave 31/50 head slots to an
   AUC-0.443 generator on santos (`ORCACYBER_DEEP_DIVE_2.md:73-78`).
2. **"Independent signals" are not independent.** Signals 2/4/5/6 consume the same underlying
   rows (graph and episodes both build from the same cells); co-flagging is correlation, not
   corroboration, and counting signals first (§4.4) reintroduces the breadth-sum mistake
   §4.4 itself names as the prior failure.
3. **§7.4's prevalence rule and §4.4's multi-signal bonus interact destructively on the four
   neutral estates** (empty prior | single active day | single sourcetype): the one broad signal
   gets excluded, the rest decline, and the ranked union is empty — strictly worse than the
   current hunt, which at least emits leads.

### 8.4 Cheaper alternatives that reach the same falsifiers

1. **Measure Signal 1 before building anything.** `risk_hunt.py` is live, needs no
   TelemetryShape, and has no proof-index gate. Run it on the four neutral estates plus
   fox/harrison and diff its ranked entities against current `casefile_hunt` leads: if
   detections add nothing where ESCU has no coverage (flaws_aws receipt: Intrusion_Detection
   no_coverage), Slice B's Signal 1 contribution is known for zero new code and falsifiers
   5.3.7/5.3.8 get their baseline.
2. **Attack the measured failure first: window selection.** All four neutral runs burned
   278–1,125 s with the model hand-probing windows ("the default 24-hour window is empty…
   hunted the last active day"), one window hunt was refused on result budget, and wilson
   produced zero leads from incomplete components. `_index_time_bounds` already exists
   (`evidence.py:2901`) but runs only after a hunt returns zero leads (`evidence.py:3446-3447`).
   Promoting window choice into the hunt entry — densest active span from one per-sourcetype
   `_time` histogram, empty/epoch-0 guard, window named in the receipt — is tens of lines, no
   new signals, and its falsifier is the same 5.3.7. Two prior mechanisms in this spot were
   reverted live (`1fed81a10`: epoch-0 dense spans; `93b413fb9`): any third must ship the
   empty-window guard.
3. **Cheapen the census to meet its own budget.** The design prices 10–20 tstats probes at
   1.0–3.0 s each, citing `ORCACYBER_HUNT_PLAN.md` — whose table prices *unaccelerated CIM
   probes* at 200–240 s whole-index and notes no lab index has acceleration (`:295-298`). Four
   CIM probes alone blow the 60 s soft falsifier 5.2.4. Derive cim_models/history from the
   coverage+rows queries the hunt already runs (`evidence.py:2951-3010`) plus one `tstats
   min/max(_time) by sourcetype`, probe models windowed, never whole-index, and derive
   entity-field coverage with `stats` (search-time-capable), not `tstats` (§8.2 wilson).

### 8.5 Recommended order for slices A–B, with changes

- **Slice A first, re-scoped.** A must deliver: (a) window selection with the empty/epoch-0
  guard (§8.4.2) — without it the census characterises a window no hunt will read; (b) a
  cross-index census (wardbeck is two indexes; the keyed attack was in the unexamined one);
  (c) search-time-aware field probes (§8.4.3); (d) acceptance replayed offline against the four
  stored neutral receipts — "census output would have changed the first hunt's window" — not
  just "<60 s", with the 1.0–3.0 s cost claim proven on wilson (raw, 4.6M), not one estate.
- **Reorder inside Slice B:** wire Signal 1 standalone before Signal 2's non-CIM extension.
  Signal 1 needs nothing from the census that a one-query detection probe can't answer;
  Signal 2's non-CIM half is the risky build (entity extraction on raw sourcetypes is the
  measured parser gap — BOTSV2's field-extraction failures, `OPEN_DESIGN_CARBON_20261208.md:45`),
  and its cloud variant should be cut from B until a cloud estate is named with a keyed outcome.
- **Change B's decline ledger:** distinguish "declined: prerequisite absent" from "blocked:
  queries incomplete" (§8.2 wilson). Only the second is actionable, and on the neutral estates
  it is the commoner disease.
- **Change B's pass bar:** "≥1 entity from Signal 1 on detection estate" names no estate; none
  of the four neutral estates is evidenced to carry detections. Name it or drop it.
- **Before C/D:** commit a receipts note with per-estate keys and adjudication — falsifier 5.3.7
  needs ground truth, and today the 0/4 vs 5/6 comparison spans different estates with no
  committed keys (§8.1.1).
