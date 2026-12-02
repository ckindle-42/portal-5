# OrcaCyber Ultra 1.0 — Ruthless First-Principles Review of the Universal Hunter

**Date:** 2026-12-02 · **Reviewer:** OrcaCyber Ultra 1.0 · **Base:** `aa1bed326` (post H1–H7) · **Lane:**
`lane/hunt-audit-orca-ultra` · **Scope:** read-only code walk of
`portal/modules/security/core/hunt/notables/` (all 25 modules) plus
`hunt/product_jobs.py`, `hunt/executor.py`, `hunt/judge.py`, and
`docs/hunt/ORCACYBER_HUNT_PLAN.md`, `ORCACYBER_DEEP_DIVE_2.md`, `ORCACYBER_DEEP_DIVE_3.md`.
No production code, config, tests, Splunk, or models were touched. Every measured
ground-truth number (recall, purity, AUC, yes-rates) is quoted from the brief and the three
planning documents; every `file:line` citation was read in this session at `aa1bed326`.
Causal chains connecting code to those numbers are labelled **[code]** (mechanism read in
source), **[measured]** (number quoted from the brief/deep dives), or **[reasoned]**
(inference from the two, chain written out).

---

## 0. The verdict in one page

**The pipeline is no longer naive — H1–H7 fixed the plumbing (per-file reads, per-source
localisation, stage clocks, capped lists, verified case judging) — but the four load-bearing
decisions a universal hunter makes are still wrong, and they are decisions, not bugs:**

1. **Cases are ranked by breadth, and the breadth is ambient.** The case score
   (`relate.py:1677-1716`) is `sources + signals + anchor/3 + binary_distinctiveness +
   coherence − penalty` with all weights `1.0` (`relate.py:60`) — the plan promised
   LOFO-selected weights (`ORCACYBER_HUNT_PLAN.md` §2.5) and delivered five unweighted
   integers. Distinctiveness — the term that was supposed to carry the "relate instinct" —
   is a **0/1 flag** (`relate.py:1648-1657`), not a share. A six-source ambient chain
   out-scores a two-source verified attack case by arithmetic. That is why `wheeler` Top-5
   case purity is `0.0` while its line recall is `12/20 @50`: the signals are found and the
   case ranker buries them.

2. **The unit of evidence is still the vocabulary aggregate.** `aggregate_events`
   (`behaviours.py:834-858`) groups every read event into
   `(source, actor, action, object)` counts. The spine built episodes
   (`spine.py:511-574`) — the plan's §2.3 unit — and then **no generator consumes them**.
   Episodes exist only as case-builder filler and verification input. The single most
   universal signal there is — *an entity behaving unlike itself* — is a data structure
   without a generator.

3. **The read budget is a fixed census in an estate-sized world.** `BEHAVIOUR_TOTAL_EVENTS
   = 400_000` (`behaviours.py:69`) is divided by source count and window count
   (`behaviours.py:784-787`): the bigger the estate, the less each source gets. On botsv2
   (226M events, ~30 usable sources) that is ~1.1k events per window per source and a
   ~0.1 % read; `9/14` steps censored and `0/4` strict cases is the arithmetic working as
   designed. A universal hunter must scale coverage with the estate, not split a constant
   across it.

4. **The head is a composition quota, not a calibration.** `DEFAULT_WEIGHTS`
   (`merge.py:13-19`) gives 26 of 50 head slots to `deviation` and 31 to
   `similar_to_known` (measured reliability AUC 0.443 on santos, `DEEP_DIVE_2.md` §3.6),
   and the top deviation bases — `source_first_seen` ranking raw
   `seconds_after_index_start` (`generators.py:765-788`) — measure estate age, not attack.
   The head is 57 % two weak generators by construction on every estate, including
   zero-knowledge ones.

The estate's detections are re-judged instead of consumed (91 % yes-rate on santos is the
model agreeing with the IDS), the only live cross-source linker is starved at 40 seeds
inherited from that same miscalibrated head (`relate.py:49`), and the card layer still pays
a 26B model call per structure for role guesses that `identity_plan`
(`behaviours.py:391-444`) then overrides with recurrence statistics.

**What is genuinely good and must not be rebuilt:** the parser (`parse.py`), the
open-world partition miner, the misfit shape miner, the per-file/per-source read machinery
with its receipts, the probed two-name inventory path, the spine's shape-first entity
classifier, the deterministic case verification (`judge_notables.py:566-592`), the proof-index
discipline (`knowledge.py:27-45`), and the honesty of the scoreboard. The rebuild is
*above* those: scoring, units, budgets, calibration, and what the model is asked to do.

---

## 1. Q1 — Where are we fundamentally wrong about universal hunting?

### 1.1 The case ranker rewards ambient breadth by construction

The case score (`relate.py:1677-1716`):

```
score = w1*sources + w2*signals + w3*(quality/3) + w4*distinctiveness + w5*coherence − penalty
```

with `CASE_WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)` (`relate.py:60`) — **not** the
LOFO-selected weights the plan specifies (`ORCACYBER_HUNT_PLAN.md` §2.5, lines 201-209).
Each term's dynamic range:

- `sources` — raw count of distinct source_ids in the union-find component. Unbounded.
- `signals` — observations + flows + neighbour transitions. Small integers.
- `anchor_strength` — `quality/3`, capped at 1.0.
- `distinctiveness` — **binary**. `_score_distinctiveness` (`relate.py:1648-1657`) returns
  `1.0` for any indexed non-ambient anchor key and `0.0` otherwise. The graded measure
  `1/(hosts × sources)` is computed in `_entity_prevalence` (`relate.py:786-817`) and then
  used only as a tie-break (`_unit_distinctiveness`, `relate.py:1935-1940`).
- `coherence` — `1/(1 + span/3600)`, at most 1.0 (`relate.py:1633-1636`).

So a tight, verified, two-source attack case scores ≈ `2 + 1 + 1 + 1 + 0.9 ≈ 5.9`, while an
ambient chain spanning eight sources scores ≈ `8 + …`. **Anything with six or more sources
outranks the attack case on term `w1` alone.** The `hub_penalty` (`relate.py:1660-1674`)
was built to counter exactly this and is structurally disarmed: it returns `0` whenever the
case is a "campaign" — and `_campaign_case` (`relate.py:1639-1645`) declares nearly
everything a campaign (`quality > 0 or flows > 0 or neighbours > 0`, or `sources ≥ 2` with
one observation) — or when the case is temporally tight (`temporal ≥ 0.5`, i.e. span ≤ 1 h,
which a same-hour ambient burst trivially satisfies).

**[reasoned] → measured:** on `hb_ait_wheeler`, line recall is `12/20 @50` and deviation
AUC `0.861` — the attack lines are *found* as notables. Top-5 case purity `0.0` and mean
purity `0.029` mean the case assembly and ranking put ambient chains above them. The
mechanism above is sufficient to produce exactly that: the labelled scenarios are
two-to-three-source stories; the ambient fabric of a 20-host estate is many-source.

The same mechanism explains mean purity `0.03–0.075` on AIT/Kyoushi: `_case_purity`
(`scoreboard.py:1207-1242`) averages matched/total over up to `CASE_EVIDENCE_ROWS = 20`
evidence rows per case across the **whole case population**, and the population is
dominated by diagnostic episode-only chains admitted by the "two sources" arm of
`_enough_evidence` (`relate.py:1618-1630`). Two ambient episodes of the same key on two
sources is a coincidence, not a case; the rule admits it, the score ranks it, and the mean
purity absorbs thousands of zero-keyed-row cases. Case `#1` purity `0.90–1.00` on the
build families shows the *head of the head* is right when a verified signal anchors it —
the product exists; the ranking and the admission rule flood the population around it.

**The architectural error:** "independent sources" was meant to mean *independent kinds of
evidence*; it is implemented as *distinct sourcetype strings in a union-find component*.
Those are not the same thing, and on any multi-host estate the second is trivially
satisfiable by noise.

### 1.2 Episodes were built and then left without a generator

`spine.py` implements the plan's §2.3 faithfully: segmentation by the entity's own cadence
(`segments`, `spine.py:511-527`), per-episode objects, host assignment, and 4-hour
neighbour adjacency (`neighbours`, `spine.py:595-633`). The consumers:

- the case builder loads episodes as units (`_spine_units`, `relate.py:879-933`),
- verification resolves members against them (`judge_notables.py:525-563`).

**No generator emits an episode-level notable.** `alerts`, `peer_rare`, `deviation`,
`misfit`, `similar_to_known` all read the `behaviours` aggregate table
(`generators.py:980-1041`, `misfit.py:63-117`, `similar.py:373-425`); `set_novelty` reads
the raw event store (`relate.py:1170-1212`); `relate` pivots on identities. The result is
that every *ranked claim* the product makes is about a `(source, actor, action, object)`
tuple counted over a read slice — "first appeared N days in", "on 1/1 hosts", "nearest
known-bad at cosine 0.986" — and the episode, the thing that has a window, an entity, an
ordered event list, objects touched, and neighbours, is never itself the evidence.

This is the root of the purity problem as much as 1.1: a case anchored by an aggregate
notable carries one example row and a window borrowed from the sample; a case anchored by
an episode would carry the entity's own burst, its cadence baseline, and its neighbours —
the material a case *should* be made of. It is also the root of the "case members @50"
lag (8/12 kyoushi, 9/21 santos, 13/22 russell): members are attached by union-find
adjacency, not by being the episode the anchor lives in.

### 1.3 The read budget divides a constant by the estate

`per_window_events` (`behaviours.py:784-787`):

```python
share = max(1, BEHAVIOUR_TOTAL_EVENTS // max(1, sources))   # 400_000 (line 69)
return max(1, share // BEHAVIOUR_WINDOWS)                    # 12 windows (line 52)
```

On the three-family estates (~15 usable sources) this is ~2.2k events per window —
workable. On botsv2 (~30 usable behaviour sources among 104 sourcetypes) it is ~1.1k; the
whole-read tier additionally requires `events ≤ per_window × 12`
(`_is_complete_source`, `behaviours.py:954-962`), so on a 226M-event index nearly every
security-relevant source is sampled at ~1 % or less, and the run honestly reports
`9/14` steps `censored` with a C0 ceiling of `6/14`. **[code + measured]** The plan's own
time budget (`ORCACYBER_HUNT_PLAN.md` §3.1) says 720 s buys ~22M events of scan; the code
buys 400k of *rows* regardless of estate size and divides them ever thinner as the estate
grows. Universality inverts this: the wider the estate, the *more* total events the hunt
must be allowed to read (bounded by wall time and the request planner that already exists,
`behaviours.py:2197-2269`), with a per-source floor so a 100-sourcetype estate cannot
dilute any single source to noise.

Localisation does not save this, because **every localisation rung is a volume detector**:
rung 2 selects peak host/time buckets by robust z on log counts
(`select_local_windows`, `sample.py:268-297`); burst planning selects residual-z 4-hour
buckets (`_burst_windows_by_source`, `behaviours.py:1141-1194`); the whole-read tier is
volume-gated. An attack step that is not a volume anomaly — one CloudTrail
`CreateAccessKey`, one auth event, one webshell PUT among thousands of GETs — is invisible
to all three rungs. The only non-volume anchor is the inventory value-span read
(`anchor_windows`, `behaviours.py:1069-1096` → `_read_value_span_source`,
`behaviours.py:1429-1446`), and it fires only where a value list completed.

### 1.4 The ranker's head is a quota of two weak generators

`DEFAULT_WEIGHTS` (`merge.py:13-19`): `deviation 26`, `misfit 6`, `similar_to_known 31`,
`alerts 1`, `peer_rare 0`, applied as a deficit round-robin **quota** (`_weighted`,
`merge.py:77-96`). These are LOFO marginal@50 step-coverage numbers on three build
families — a recall metric — used as a fixed head composition on every estate. Two
problems compound:

- `similar_to_known` is a label-trained embedding ranker whose measured reliability AUC on
  santos is **0.443** (below chance, `DEEP_DIVE_2.md` §3.6) and whose prompt saturates the
  judge at p≈1.0 (`DEEP_DIVE_3.md` §5.2-5.3). It holds 31/50 slots.
- `deviation`'s two largest bases rank an unnormalised `seconds_after_index_start`
  (`_source_deviations`, `generators.py:765-788`; `_behaviour_first_notable`,
  `generators.py:800-826`): the newest-onboarded source in any index wins, regardless of
  attack. `behaviour_first_seen` compounds this with sample bias — `first_seen` of a
  behaviour is the first *sampled* occurrence, and reads are newest-biased
  (`read_files`/`read_windows` take the newest `head` of each window,
  `sample.py:1176`, `sample.py:1414-1415`), so the measure is largely an artifact of
  where the read landed. It holds 26/50 slots.

**[reasoned] → measured:** `hb_cloudobs_aws` scores `3/35 @50` but `15/35` strict all —
the ranker can hold the steps (the `all` number) and does not put them in the head. On a
single-host CloudTrail estate, `peer_rare`'s measure degenerates (see §3.3), deviation's
volume bases see nothing, and 57 % of the head is the two bases above. The head
composition *is* the loss on quiet corpora. `botsv2`'s `0/4` strict cases is the same
composition problem meeting the 1.3 coverage problem: even the steps that were read could
not surface a case member that names an artefact.

### 1.5 The only live cross-source linker is starved and inherits the head

`relate_stage` (`relate.py:2511-2571`) pivots seed notables on their identity values with
real Splunk searches (`_query`, `relate.py:375-390` — TERM/host-field predicates, sorted
toward the seed's time). This is the closest thing in the codebase to what a hunter
actually does, and the measured evidence says it works: russell recall rose `11/22 →
13/22` "after relate". Its ceilings:

- `MAX_SEEDS = 40`, `MAX_ENTITIES_PER_SEED = 5`, `MAX_EVENTS_PER_QUERY = 20`
  (`relate.py:49-51`) — fixed effort constants, not functions of estate size or seed
  quality.
- Seeds are the top of the *merged* head (`_seed_records`, `relate.py:446-525`, ranked by
  stream rank then generator priority then distinctiveness) — so the linker's input is
  exactly the 1.4 quota. Garbage in the head becomes garbage pivots.
- The inventory **flows** signal — the plan's cross-source primitive — is structurally
  near-zero on wide estates: a `stats` list over a source above
  `INVENTORY_MAX_SCAN_EVENTS = 2_000_000` is refused as `unavailable:mechanism`
  (`inventory.py:1001-1007`), and flows are built only from complete/capped lists
  (`_flows`, `inventory.py:1304-1360`). On botsv2 most entity-bearing sources exceed 2M
  events, so the case builder's only cross-source glue there is spine neighbour adjacency,
  capped at `MAX_DIRECT_NEIGHBOURS = 4` per star (`relate.py:61`).

### 1.6 The estate's own detections are re-judged instead of consumed

The `alerts` generator (`generators.py:396-412`) reads alert streams, groups by
`(card, action, entity)`, and emits "alert X on Y — N occurrences" with
`measure = occurrences`. The judge is then asked whether that shows an intrusion
(`QUESTION`, `judge_notables.py:44-49`). **[measured]** santos alerts yes-rate `91 %`; the
Flask canary on vulhub batch 2 sits at `p_yes=0.9991`. The model is agreeing with the IDS.
Every one of those calls is budget spent to add zero information, and the yes-rate
pollutes every judge statistic that pools the stratum (botsv2 run C's AUC 0.840 was
carried by four covered alert rows, `DEEP_DIVE_3.md` §5.5). The detection's actual value —
*corroboration of an entity the hunter already suspects* — is implemented in the spine
(`write_detection_events`/`read_detection_events`, `spine.py:932-1013`) and stops there:
no generator scores "this episode's entities are named by N detections", and the alert
notable itself is still pushed through the same yes/no judge as everything else.

### 1.7 The card layer pays a model for a prior the code overrides

`CARD_QUESTION` (`cards.py:58-78`) asks the 26B seat for kind + role fields as JSON from
`FieldStat` tables. For template sources the answer is discarded entirely and roles are
hardcoded `actor=("program",), action=("template",), object=slot_fields`
(`_template_card`, `cards.py:796`) — the parse-local `v1..v6` vocabulary
(`parse.py:292-298`) that produced 20/32 structurally-empty inventory lists
(`DEEP_DIVE_2.md` RC2) and content-free judge statements ("to * * * * * * burst to 2734
events", `DEEP_DIVE_3.md` §5.6). For structured sources the model's role guess survives
only as the candidate list that `identity_plan` (`behaviours.py:391-444`) re-decides from
recurrence statistics. We spend ~120 model requests per hunt (`CARDS_REQUEST_BUDGET`,
`cards.py:56`) to produce a prior that the deterministic layer mostly replaces — and on
JSON estates with self-describing field names, the deterministic layer alone would do.

### 1.8 Prevalence is measured on the sample that needs it

`_spine_graph` (`relate.py:936-988`) computes every entity's hosts/sources/prevalence and
the ambient gate (`_ambient_spread`, `relate.py:781-783` — `count/total > 1/e`) from the
spine, which is built from the read slice (0.1–5 % of the index). An entity that looks
single-host in the sample may be fleet-wide in the index and vice versa. Every
case-scoring and seed-selection decision downstream (`_key_ambient`,
`_seed_distinctiveness`, `_unit_admitted`) inherits sample-sized prevalence. The
index-wide `dc(host)` machinery exists — `exact_counts` (`generators.py:526-600`) — and is
spent on replacing `events` counts for the top 300 `peer_rare` rows only. The facts the
ranker needs are one cheap `tstats` away and are not being collected.

---

*Section 2 (Q2 — code-assist vs local models) continues below.*
