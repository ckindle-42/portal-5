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

## Orchestrator correction (2026-12-02) — read before U1

Section 7's falsifier was run on the stored `e1ee6032c` runs (offline, no model or Splunk calls). It changes U1:

- **Wheeler's 0.0 top-5 purity is partly an ordering cutoff, not only a scoring fault.** The pure
  attack case (`keyed 1/1`, `foothold`/`wpscan`) was judged `p_yes 0.996` and sits at rank 66 of 69.
  `case_order` (`judge_notables.py`, `CASE_ORDER_HEAD = 50`) re-orders only the first 50 cases by
  structural score; anything judged beyond that keeps its tail position. By its own escalation value
  it belongs at rank 1.
- **`independent_signals` is not a small integer.** It is 99 on wheeler's case #0 (score 114, 276
  members) and 88 on santos's #0. Component size dominates the score, not source breadth. Components
  reach 795 members (santos).
- **Only 2 of wheeler's 69 cases hold any keyed evidence row**, so re-ranking alone caps top-5 purity
  at 0.4 and one of the two is judged 0.018. Case granularity, evidence selection and the Judge's
  contrast (U5) are needed to reach the 0.3 bar.
- The escalation (`sudo`) cases are judged below 0.08 on wheeler, santos and kyoushi: a Judge-input gap for U5.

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

## 2. Q2 — Code-assist versus a 26B local judge (`gemma-4-26b-a4b-it-QAT-4bit`)

The question is not "is the 26B good enough" — the measured evidence says its *content
judgement is sane* (flow to `169.254.169.254` scored 0.999 while a routine
`systemd-logind` session scored 0.001, `DEEP_DIVE_3.md` §5.4; botsv2 judge AUC 0.971 on a
clean stratum). The question is **what we ask it to do**. Six asks are structurally wrong
for any model this size, and each has a deterministic scaffold that fixes it.

### 2.1 Wrong ask #1 — absolute yes/no calibration on single items

`judge_cell` (`judge.py:272-338`) reads p_yes from `top_logprobs` yes/no token mass on an
8-token answer (`JUDGE_ANSWER_TOKENS`, `judge.py:18`) — normalised yes-mass over
yes+no mass (`judge.py:335-338`). A 26B asked "is this an intrusion, yes or no" about
*one* notable, with no comparison class, produces saturated logprobs:
**[measured]** 290/291 `similar_to_known` rows on santos at p ≥ 0.99
(`DEEP_DIVE_3.md` §5.2); the judge's yes-rate is flat across margin bands; the 0.5 gate is
meaningless and the codebase already knows it (`judge.py:227-249` documents yes-always as
model bias). Then `_case_escalation = p_yes × log1p(score)` (`judge_notables.py:692-699`)
multiplies a saturated number by a structural score — the escalation ordering is
effectively `log1p(score)` with noise.

**Replacement — listwise ranking, not itemwise calibration.** Ask the model to *order*
10–20 notables by suspicion in one prompt and use rank position as the score
(`rank / (n−1)`), optionally two chains with different shuffles to break ties. Rank
entropy in a listwise prompt is the discrimination a small model actually has; absolute
logprob calibration is not. One 20-item call replaces 20 itemwise calls, so the measured
budget (`judge_all`, `judge_notables.py:350-452`) covers the whole pending set instead of
the prefix `pending[:budget]` (`judge_notables.py:402-407`) — which today judges a
merge-order-biased sample and leaves the tail unjudged.

### 2.2 Wrong ask #2 — judging without baseline contrast

`notable_body` (`judge_notables.py:139-161`) renders `what`, entities, generator/basis,
the measure line, `why`, nearest-known items and up to 3 example events. It never renders
the population: how many hosts exist, how many carry this value, whether the actor did
this before, whether peers do it. A senior hunter's first move on any candidate is the
baseline ("is 445 outbound unique to this host?"). The 26B cannot know that from one row,
and the facts are already computed and simply not shown — `exact_counts`
(`generators.py:526-600`), `_entity_prevalence` (`relate.py:786-817`), cadence stats
(`behaviours.py:239-277`).

**Replacement — a deterministic fact block in every prompt:** `hosts_with_value =
3/214 · index_first_seen = day 6 of 30 · actor_action_history = 4 prior distinct actions
· class_set_size = 1 of 37 on this host · estate_detections_on_entity = 0`. Collect these
index-wide (§6 U2), attach to the notable at generation time, render in `notable_body`.
This converts the judge's question from "does this look scary" (priors do the work, badly)
to "is this deviation from a stated baseline an intrusion" — which is the question a 26B
can actually answer.

### 2.3 Wrong ask #3 — free-text role guessing on template cards

`_template_card` (`cards.py:783-822`) hands the judge notables whose `what` is built from
positional slots (`v1..v6`) and whose action is the raw template string. The measured
consequence is content-free statements the model cannot act on
(`DEEP_DIVE_3.md` §5.6). No amount of judge tuning fixes a prompt whose subject is `to *
* * * * *`.

**Replacement — semantic slot typing before the model ever sees the card:** the spine
already classifies values shape-first (`classify`, `spine.py:372-392`). Apply it per slot
across the template's matched lines: a slot whose values are ≥ 90 % addresses is an
*address* slot; ≥ 90 % user-shaped is a *user* slot; low-cardinality recurring is an
*action-enum* slot. Name the slot by its type in the card (`object_addr`, not `v3`), and
fail the card (`understood=False`, reason `no_semantic_slots`) when no slot carries an
identity — a hunter with nothing to say about a source should say so, not emit `*`. The
model, if asked at all, should be asked to *confirm* a typed plan ("these are the typed
slots; which is the actor?"), not to invent one.

### 2.4 Wrong ask #4 — case judging without an attack-chain narrative

`case_body` (`judge_notables.py:648-667`) lists the anchor, window, up to 6 evidence rows,
20 members, 30 timeline rows. It is a *ledger*, not a *hypothesis*. A 26B reading a member
list answers on the loudest member (usually the longest raw line). What makes a case an
intrusion is the **ordered transition structure**: entity X observed at role `from` in
source A at t0, role `actor` in source B at t0+40m, role `to` in source C at t0+2h — an
ingress→execution→egress shape. That structure is deterministic: the case already carries
`transitions` with endpoint roles (`relate.py:2141-2150`) and the timeline.

**Replacement — render the chain, ask about the chain:** a computed narrative block
("role sequence: from(web) → actor(audit) → to(dns); gaps 40m, 80m; entity prevalence
1/214 hosts; detections naming entity: 2") followed by "does this ordered cross-source
sequence match an intrusion pattern (ingress→execution→persistence→egress) rather than
routine operation?". This is exactly the summary a senior hunter writes before asking for
a second opinion, and it is 20 lines of deterministic code over data the case already
holds.

### 2.5 Wrong ask #5 — re-judging the estate's own detections

See §1.6. An alert notable judged "yes" at 91 % is the model restating the input.
**Replacement:** mark alert notables `estate_detection: true`, set `p_yes = 1.0` by
construction (or exclude them from judging entirely), exclude the stratum from pooled AUC
(`JUDGE_POOLED_GENERATORS`, `scoreboard.py:51`, already excludes `similar_to_known` —
add `alerts`), and spend the saved budget on the detections' *entities*: one call per
case that asks "this case's entities are named by K detections — is the rest of the chain
consistent with what was detected?"

### 2.6 Wrong ask #6 — one call per structure for card roles

See §1.7. `answer_cards` (`cards.py:699-748`) burns up to 120 requests/hunt on role JSON
that `identity_plan` overrides. **Replacement:** ask the model only where structure is
genuinely ambiguous — kind conflicts after `reconcile_kind` (`cards.py:475-490`) — and
batch the rest (one call presenting 10 typed field tables, asking which are identities).
Or drop the call on JSON sources entirely: field names like `src_ip`/`user` are
self-describing and the deterministic typer (§2.3) covers them.

### 2.7 The deterministic code-assist that should exist and does not

A senior hunter on an unknown SIEM runs a small set of deterministic queries before ever
reading an analyst's intuition into a log. The pipeline has the machinery for all of these
and implements none of them as first-class generators:

| primitive | machinery that exists | what is missing |
|---|---|---|
| **index-wide first-seen per (entity, host)** — "this host never ran this before" | inventory lists carry `first_seen` per value (`inventory.py:916-925`); `exact_counts` proves index-wide counting works | no generator ranks `index_first_seen` vs the host's own history; `deviation`'s first-seen bases are sample-relative and unnormalised |
| **per-actor baseline deviation** — "user X did 6 new things today" | the events table has per-event `(actor, action)`; DuckDB does the rest | no generator computes an actor's action-set distance (Jaccard/TF-IDF) to its own prior window or to peer actors |
| **peer-group contrast by role vector** | `CARD_KIND_CONSUMERS`/roles give per-source role vectors; plan §2.4 signal 3 specced it | `peer_rare`'s peer group is "hosts of the same source" (`source_stats`, `behaviours.py:853-857`), not "hosts with the same role vector" |
| **singleton/rare value enumeration** — "values seen once, index-wide" | complete lists *are* value→count tables | no generator; the lists feed only flows and 32 unseen candidates (`inventory.py:1979-2022`) |
| **enum-field rarity** — "this action value is rare for this field" | `FieldStat.variety` and distinct counts exist per card | no generator ranks rare values of a low-cardinality action field (the CloudTrail case) |
| **episode burst vs own cadence** | episodes carry event ids and spans; `segments` knows the entity's median gap | no generator emits "entity E's episode is 40× its median gap" |
| **hypothesis disconfirmation** — "is this value also on peer hosts?" | `exact_counts`/`_probe_hosts` are exactly this query | only used to replace counts and prove flow hosts, never to *drop* a notable whose rarity claim fails index-wide |
| **entropy/compression of value distributions** | trivial over `FieldStat` value sets | absent; would deterministically separate enum-like action fields from free-text ones (the card typer's hardest case) |

These are not enhancements — they are the difference between a hunter and a sampler. None
of them needs a model; all of them make the model's remaining job (ordering, chain
judgement) tractable for 26B parameters.

---

## 3. Q3 — Notable generation critique, generator by generator

Ground rules for the critique: a generator is high-value if its *measure* is a fact about
the index (not the sample), its *head share* tracks its measured reliability, and its
*statement* is judgeable. Judged by those rules:

### 3.1 `deviation` — 26/50 head slots, half of it measuring estate age

Four bases (`generate`, `generators.py:980-1041`):

- `source_burst` (`_source_deviations`, `generators.py:714-797`): robust-z volume peaks
  per source, fleet-shift adjusted. **Fine as a localisation signal, weak as a notable** —
  a burst says "something happened", not "something bad", and on 334-container vulhub
  estates *everything* bursts. Its `what` ("source X burst to N events") is a volume fact
  the judge can only guess at.
- `source_first_seen` (`generators.py:765-788`): ranks `seconds_after_index_start`,
  **unnormalised by index span**. On a 30-day index the newest source at day 29 outranks
  one at day 2 regardless of anything. This measures estate age. It is one of the two
  largest deviation bases in the head.
- `behaviour_first_seen` (`generators.py:800-826`): same measure computed from the
  *sample* — with newest-biased reads the measure is where the read landed, not when the
  behaviour first occurred. The inventory replacement path exists
  (`apply_inventory` → `first_seen_replaced`, `inventory.py:1925-1976`) and only fires for
  behaviours whose literals appear in complete lists.
- `behaviour_burst` (`generators.py:882-947`): a behaviour's peak 4-hour bucket vs the
  other behaviours of its source. Reasonable — but admitted into the source-burst
  allocation only above the source baseline (`DEVIATION_BURST_ALLOWANCE = 2`,
  `generators.py:42,950-966`).

**Verdict:** keep `source_burst` and `behaviour_burst`; delete or completely re-derive
both first-seen bases (normalise by index span *and* replace sample first-seen with
index-wide first-seen from the lists). Roughly half of the 26-slot share currently ranks
an artifact.

### 3.2 `similar_to_known` — 31/50 slots at below-chance reliability

A label-trained embedding ranker (`similar.py:373-425`) over LOFO knowledge, 300 rows by
relative margin (`SIMILAR_NOTABLE_BUDGET`, `similar.py:19`), judge-saturating prompt,
measured reliability AUC 0.443 on santos / 0.993 set-novelty aside
(`DEEP_DIVE_2.md` §3.6). It is the largest single head consumer. **Verdict:** keep it as
an *ordering hint* attached to other generators' notables (`nearest_known` already rides
along, `judge_notables.py:83-102`) and drop it as an independent head quota — or weight it
by its per-run measured reliability (`_reliability`, `similar.py:145-177`, which is
computed every run and then ignored by the merge).

### 3.3 `peer_rare` — weight 0 for a reason, and the reason is the denominators

`rarity` (`generators.py:415-436`) = `host_share × actor_share`, both from
`source_stats` — *the read*, not the index. Two degeneracies:

- On a single-host source (CloudTrail, most cloud and OT logs) `hosts_possible = 1`, so
  the host factor is always 1 and rarity collapses to the actor factor.
- The actor factor counts *distinct actors within the behaviour* over actors seen in the
  read — a behaviour keyed on a common actor (a role ARN, `root`, a service account) is
  never rare no matter how rare its action is. That is precisely the cloudobs case: rare
  actions by common principals score nothing.

**Verdict:** the instinct (peer-relative rarity) is right; the implementation measures the
sample against itself. Replace with index-wide prevalence (`dc(host)`, `dc(value)` via
`tstats`, the `exact_counts` machinery) and peer groups defined by role vector (§2.7).
Until then, weight 0 is correct.

### 3.4 `alerts` — right instinct, wrong product

See §1.6/§2.5. Additionally: the entity/label fallbacks are hardcoded English/Suricata
field names (`ALERT_ENTITY_FIELDS = ("src","dest","user")`,
`ALERT_LABEL_FIELDS = ("signature","alert.signature")`, `generators.py:34-35`); the read
is 8 newest-slices × 1000 (`generators.py:32-33`), which can miss older detections on a
long history; and `measure = occurrences` (raw count) ranks *frequent* detections first —
the opposite of what a triage wants. **Verdict:** keep as a detection *collector* for the
spine and case corroboration; stop judging them; rank by rarity of the detection *entity*,
not the count of the alert.

### 3.5 `misfit` — the most universal generator, under-weighted at 6

Shape mining is vocabulary-free by construction (`line_shape`,
`behaviours.py:221-228`; `collect_misfits`, `behaviours.py:643-712`), gated correctly
(card coverage ≥ 0.5, misfit share ≤ 1 %, novel-source trim — `misfit.py:16-22,35-60`),
and its measure (`share_of_source_lines`) is a real rarity fact. The 85 % yes-rate on
santos is the judge answering the *content* of the example lines (which on an attack
corpus skew attack-y) — a symptom of §2.2 (no baseline in prompt), not of the generator.
**Verdict:** keep, raise weight, and give the judge the shape's population context
("this shape is 1 of 4,000 shapes on this source; the source is 99 % parsed"). The
carriers (`_carriers`, `misfit.py:120-129`) already do shape-only entity extraction —
this is the pattern the alert generator should have used.

### 3.6 `set_novelty` — right idea, two classes, one of them a literal

`_class_values` (`relate.py:1102-1119`) recognises exactly two class sets: `unit=` pairs
via a regex (`_UNIT_PAIR`, `relate.py:75`; `SET_NOVELTY_FIELD = "unit"`,
`relate.py:63`) and file paths with extensions via `classify`. The plan §2.4 signal 5
specced it generally: same-extension sets, same-parent process sets, same-path-shape
sets. `class_token` (`spine.py:292-300`) already derives extension and process-basename
classes; nothing derives domain-suffix sets, ARN-service sets, registry-hive sets,
parent-process sets. **Verdict:** keep, generalise the class-token function, delete the
`unit=` literal (a systemd unit name is just a value in a KV field whose peers form the
class — the generic mechanism covers it).

### 3.7 `relate` — the best generator, starved

See §1.5. The identity-pivot query with time-sorted retrieval is the only mechanism that
follows an attacker across sources. It deserves the head's budget, not 40 seeds. Its
`relation_score` (within-source share weighted by seed rank, `relate.py:647-707`) is
sound. **Verdict:** scale seeds with estate and seed quality, and let relate's related
rows into the head as first-class notables (they are already written to `notables.jsonl`
as `unjudged: true` — they need the judge's listwise pass, §2.1).

### 3.8 The missing generators (what a SOC analyst actually does first)

In the order a real hunter touches an unknown SIEM:

1. **Enumerate the identities** (users, hosts, processes) — *partially exists* (inventory
   lists), never surfaced as a product.
2. **First-seen per host** — the highest-signal cheap query in hunting. Missing (§2.7).
3. **Authentication outcome sequences** — failed-then-success, new logon type,
   first-time peer-to-peer logon. Structurally available (outcome-role fields + time),
   completely absent.
4. **Per-actor new-behaviour** — the user's action set today vs their own history.
   Missing.
5. **Rare action values** — enum-field rarity. Missing (the cloudobs killer).
6. **Singleton values** — values seen once index-wide, from complete lists. Missing.
7. **Egress/ingress asymmetry** — bytes in vs out per pair (plan §2.4 signal 2). Missing.
8. **Cross-source role transitions** — the flow signal, currently list-gated to zero on
   wide estates (§1.5).
9. **Detection corroboration** — detections joined to episode chains as a scoring term.
   Partially in the spine, not in any score.

None of these is corpus-specific; all of them are what the current generators' measures
*approximate badly*.

---

## 4. Q4 — Every remaining crutch, and its exact universal replacement

Ordered by severity. "Literal" = a string that names a vendor, format, or OS convention
and changes behaviour when it matches.

### 4.1 `spine.py` — 56 field-name literals across six sets

**[code]** `_PROCESS_FIELDS` (13, `spine.py:51-67`), `_FILE_FIELDS` (13,
`spine.py:68-84`), `_USER_FIELDS` (13, `spine.py:85-102`), `_HOST_FIELDS` (7,
`spine.py:103-105`), `_DOMAIN_FIELDS` (5, `spine.py:106`), `_URL_FIELDS` (5,
`spine.py:107`). These decide `classify()`'s field-kind override
(`_kind_of_key`/`_field_kind`, `spine.py:229-242,303-316`) — the entity type of a value
when its *shape* is ambiguous. Windows/Linux/Splunk vocabularies are covered
(`image`, `cmdline`, `acct`, `auid`…); Azure (`userPrincipalName`, `SourceSystem`),
GCP (`principalEmail`, `methodName`), K8s (`user.username`, `objectRef.resource`),
CloudTrail object leaves, and OT conventions are not — there the shape fallback must
carry everything, and shapes are ambiguous exactly where names are not
(`\d{1,3}` port vs numeric id; single-label hostname vs process name).

**Exact replacement — generalise the existing learner, don't add names.** `field_kinds`
(`spine.py:457-486`) already *learns* user fields per source from value behaviour
(recurrence, bucket spread, `_user_shaped`). Extend the same learner to all kinds: for
each `(source, field)`, classify a bounded sample of values with `classify("", value)`
(shape-only) and declare the field's kind by the modal shape — ≥ 90 % address-shaped →
`address`; ≥ 90 % `file_shape` → `file`; ≥ 90 % executable-basename-shaped on a source
whose role vector has an actor → `process`; multi-label hostname → `hostname`; the
existing `field_kinds` rule stays as the `user` case. The name lists then demote to a
*prior* used only to break ties on otherwise-50/50 fields — or are deleted outright,
which is testable: run both paths on the build families and the vulhub batches and
compare spine receipts. The learner's inputs (`FieldStat` examples per card,
`entities_for`'s scan tokens) already exist; nothing new needs to be read.

### 4.2 `inventory.py` — 30 structural field literals

**[code]** `_STRUCTURAL_FIELDS` (`inventory.py:55-88`, 30 names: `path`, `image`,
`cmdline`, `src_ip`, …) decides which non-role fields may be *enumerated*
(`_candidates`, `inventory.py:295-308`).

**Exact replacement — enumerate by value shape, not name.** A field is enumerable
material if a bounded sample of its values is entity-shaped: run `classify()` over the
card's `FieldStat` examples (already held per card) and require ≥ 50 % hits of any
identity kind (`address`, `hostname`, `user`, `file`, `process`, `hash`, `domain`,
`registry`) plus the existing cardinality gate (`_selectable`, `inventory.py:290-292`).
The estate vocabulary probe (`VOCABULARY_QUERY`, `inventory.py:47`) already tells us
which names exist; the shape test tells us which ones matter, in any language. Keep the
role fields first (unchanged — roles are our own vocabulary, not a crutch).

### 4.3 `cards.py` / `sample.py` / `generators.py` — the alert-recognition literals

**[code]** Four cooperating literals decide what a detection *is*:
`ALERT_EVENT_TYPE = "alert"` + `FAST_ALERT` Suricata regex (`cards.py:36-37`, used in
`is_alert_line` `cards.py:201-211`); `ALERT_TERM = 'event_type="alert"'` — the search
term the alert probe greps for (`sample.py:28`, used in `read_alert_rows`
`sample.py:1755-1774` and the JSON-sample gate `run.py:383-407`); and the
entity/label fallbacks `ALERT_ENTITY_FIELDS = ("src","dest","user")` /
`ALERT_LABEL_FIELDS = ("signature","alert.signature")` (`generators.py:34-35`).

**Exact replacement — recognise detections by value statistics, consume them as
corroboration.** A detection stream is structurally: (a) a low-cardinality action-like
field whose values recur across hosts (a signature vocabulary), plus (b) two
identity-bearing fields (endpoints), plus (c) optionally an ordinal outcome/severity-ish
field. All three are computable from `FieldStat` (distinct counts, recurrence, shape
hits via `classify`). Concretely: add `detection_shape(card) -> bool` beside
`counter_telemetry` (`cards.py:455-472`) using those three tests; drive `kind="alert"`
from it; delete `is_alert_line`'s two literals (or keep them as *one* recogniser inside
the shape test, clearly marked as a seed example, not the gate); replace the
`read_alert_rows` term-grep with the normal per-file read (the recogniser classifies the
rows we already read); and take alert entities from the card's role fields with the
spine's `classify()` as fallback — which needs no names — deleting
`ALERT_ENTITY_FIELDS`/`ALERT_LABEL_FIELDS`. The Suricata `signature` field will still
be found: it is a low-cardinality recurring field on a two-endpoint source, which is
what the shape test detects.

### 4.4 `relate.py` — `SET_NOVELTY_FIELD = "unit"` and the `unit=` regex

**[code]** `relate.py:63` and `_UNIT_PAIR` (`relate.py:75`); `_class_values`
(`relate.py:1102-1119`) builds class sets only from `unit=` pairs and file paths.

**Exact replacement — one class mechanism, all class-bearing kinds.** Extend
`class_token` (`spine.py:292-300`) to derive: file extension (exists), process basename
(exists), domain suffix (last two labels), registry hive (first path segment), ARN
service (2nd colon segment), and *any KV field whose value set on a host is ≥
`SET_NOVELTY_MIN_CLASS_VALUES` and recurring* — which is what `unit=` actually is. Then
`_class_values` becomes "every value a row contributes to any class-bearing kind",
`SET_NOVELTY_FIELD` is deleted, and the systemd case falls out of the generic rule
exactly as `.php` files already do.

### 4.5 `sample.py` — the six accelerated-model names

**[code]** `ACCEL_MODELS = ("Authentication","Endpoint","Intrusion_Detection",
"Network_Resolution","Network_Traffic","Web")` (`sample.py:50-57`), and `_model_root`
(`inventory.py:205-213`) maps summarization titles *only* onto those six names — any
other model returns `""` and is dropped.

**Exact replacement — discover, don't enumerate.** The summarization endpoint
(`ACCEL_QUERY`, `inventory.py:45`) already returns every accelerated model's title.
Derive the `datamodel=` name from the title mechanically (`tstats:DM_<app>_<Model>` →
strip the `tstats:DM_` prefix and the app segment; validate with one
`summariesonly=true` count probe — the validation query already exists in
`accel_probe_query`, `sample.py:314-319`). On the current lab the six names fall out of
the discovery; on a Splunk ES or custom-model deployment rung 1 stops being dead code.

### 4.6 `merge.py` — the LOFO weight vector as a fixed head quota

**[code]** `DEFAULT_WEIGHTS` (`merge.py:13-19`: deviation 26, misfit 6,
similar_to_known 31, alerts 1, peer_rare 0) applied as a deficit round-robin quota
(`_weighted`, `merge.py:77-96`).

**Exact replacement — fuse calibrated scores, not generator quotas.** Two changes, one
mechanical and one structural. Mechanically: weight each generator by its *per-run*
measured reliability, not a frozen family marginal — `similar._reliability`
(`similar.py:145-177`) already computes this every run and the merge ignores it; the
marginal pass (`marginal_weights`, `merge.py:44-74`) exists for the stored-run case.
Structurally: replace the quota with per-notable score fusion — every generator emits a
score on a common scale (its measure normalised within-generator, times its reliability),
then fuse by RRF (`_rrf`, `merge.py:119-139`, already implemented and unused by default)
or by direct score summation. A quota cannot represent "deviation produced garbage on
this estate"; a reliability-weighted score can. Keep `DEFAULT_MERGE`/`PORTAL_HUNT_MERGE_WEIGHTS`
as the delivery mechanism (fail-loud logic in `_chosen_weights`, `merge.py:142-163`, is
right and stays).

### 4.7 `relate.py` — the un-LOFO'd case weights and the binary distinctiveness

**[code]** `CASE_WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)` (`relate.py:60`) — the plan
(`ORCACYBER_HUNT_PLAN.md` §2.5) says "weights are LOFO-selected, none per-corpus".
`_score_distinctiveness` (`relate.py:1648-1657`) is 0/1.

**Exact replacement — LOFO the five weights over the build families (the machinery
exists: `marginal_weights` over case-recall marginals, the same re-merge method used for
generators), and make `w4` consume the graded `1/(hosts × sources)` that
`_entity_prevalence` (`relate.py:786-817`) already computes.** With a graded w4 and a
LOFO'd w1, an eight-source ambient chain stops out-scoring a verified two-source case
by arithmetic (§1.1).

### 4.8 Lesser literals, each with its replacement

| where | literal | replacement |
|---|---|---|
| `spine.py:121-140` | `_SENTINEL_VALUES` (16 placeholder strings) | mostly universal conventions; derive the string cases the way the address cases already are — a value appearing in ≥ X % of events across ≥ 3 sources is a placeholder (frequency-learned, no list) |
| `spine.py:260-264` | `_arn_shape` prefixes `arn:` | generalise to "URN shape": ≥ 6 colon-separated segments, first two alphabetic, remainder alphanumeric — covers ARNs, resource IDs, and cloud principal strings without naming AWS |
| `relate.py:72` | `_CLF_TIME` regex to suppress timestamps as identities | reuse the multi-format timestamp parser the scoreboard already has (`event_time`, `scoreboard.py:290-312`) — one shape test, all timestamp dialects |
| `behaviours.py:346` | `_measurement_field`'s ignored-name set (`_time`, `ts`, `host`, `*_id`…) | structural: skip fields whose values parse as timestamps (same parser) and fields whose identity-stats say counter (recurrence 1, monotone — `_time_ordered`, `parse.py:659-671`, already detects this for partitions) |
| `generators.py:36,38` | `ALERT_SLOT_ROLES`/`ALERT_PEER_ROLES` role names | not crutches — roles are this system's own vocabulary; keep |
| `knowledge.py:27-58` | `PROOF_INDEXES`/`TRAINING_INDEXES` corpus names | not crutches — they are the honesty discipline; keep, and keep raising `PROOF_INDEXES` on every new entry point |
| `behaviours.py:63,65` | `SPLUNK_MAX_RESULT_ROWS = 10_000`, `_WHOLE_WINDOW_CEILING` | deployment facts of the transport, not vendor hunting knowledge; keep as declared transport limits |

**The honest total:** after §4.1–4.7 there is no literal left in the hunt path that
names a vendor, OS, file format, or dataset — the remaining strings are this system's
own role vocabulary, transport limits, and the proof-index discipline. That is the
zero-literal universality the brief asks for, and it is reachable without touching
`config/` or budgets.

---

## 5. Q5 — Real-world stress-test criteria for a universal hunter

The brief asks for the *exact strict acceptance criteria* that prove a universal hunter
works rather than overfitting. Criteria below are split into **metrics** (per corpus),
**invariants** (machine-checkable properties, offline), **failure modes** (fixtures that
must not crash or silently degrade), and **the corpus matrix**. Nothing here raises
Splunk or model budgets (per the brief's `do not`).

### 5.1 Metrics (per corpus, always side by side with their ceilings)

1. **Step recall, strict mode, @50 and @all** — unchanged definition
   (`scoreboard.py`), with the C0 reachability ceiling, `evidence_absent`, and per-step
   cause beside every number. A ratio never appears without its denominator.
2. **Case purity @5 and @10** (top-k mean of `purity` from `scoreboard.py:1207-1242`) —
   the product metric. Current state: wheeler `0.0` @5. Target bands, per corpus class:
   build families ≥ 0.5 @5; held-out corpora ≥ 0.3 @5; vulhub batches ≥ 0.5 @5 (canary
   corpora, near-tautological).
3. **Case recall per scenario** (strict rule, exists) @5/@10/@20 cases.
4. **Member precision** — fraction of a case's members that are evidence-bearing
   (signal/flow/novelty) vs ambient episodes. New metric; current state is invisible.
   Target: head cases ≥ 0.5.
5. **Generator table** — `existed`, `kept`, `attribution@50`, `marginal@50` (exists),
   **plus per-generator judge yes-rate and stratified AUC on judged rows**. Acceptance
   band for yes-rates on mixed corpora: 20–80 %; a generator outside the band is
   miscalibrated by definition (alerts at 91 % fails this today).
6. **Cost** — searches, requests, wall seconds, events read, read fraction per source
   (exists), plus **coverage-of-identity**: fraction of the estate's entity-bearing
   sources for which at least one complete value list exists.
7. **Zero-knowledge condition** — every metric above must be produced with no knowledge
   store, no `similar_to_known`, and no `PORTAL_HUNT_*` tuning env vars set. A hunter
   that only works with labels is not universal.

### 5.2 Invariants (offline, unit-testable, every release)

1. Two-evidence rule: no case in `cases.json` with `pieces < 2` (checked;
   `evidence_violations` exists in the receipt — keep it at 0).
2. Judged-only views never contain unjudged members; promotion never admits an unjudged
   row into a judged-only view (exists as tests; keep).
3. `PROOF_INDEXES` refusal fires from every entry point (exists; extend to any new
   entry point).
4. Determinism: same inputs → byte-identical `notables.jsonl` ordering and
   `cases.json` scores (seeded models, sorted collections). Add as a CI property test.
5. Statement quality: no notable's `what` contains a `*` wildcard from a template slot;
   no card with `understood=true` has an all-wildcard role plan (§2.3's fail-loud rule).
6. Every censored read has a reason in *both* the receipt and the ledger (exists; keep
   as a gate).
7. **Constant provenance**: every module-level constant in `notables/` carries a
   `# LOFO …` or `# effort budget` comment; a CI grep fails new unannotated constants.
   The H-slices' own lesson — `CASE_WEIGHTS` shipped as `(1,1,1,1,1)` against a plan
   that said LOFO — is the failure mode this gate exists to prevent.
8. One route per source: no query whose `by`-clause names a parse-only field (exists;
   keep).
9. Read-scope honesty: a source read at `whole_censored`/`sampled` never feeds an
   index-wide claim (first-seen, prevalence) without its `first_seen_replaced` /
   `counted_from` marker (partially exists via `exact_counts`/`apply_inventory`; make
   it a property of every notable fact block).

### 5.3 Failure-mode fixtures (must not crash, must degrade loudly)

- duplicate ingest (same events under two sourcetypes) → 0 flows, no double-counted
  cases (exists as a D9 test; keep);
- sourcetype rename where tsidx and search names differ → probed, never a silent zero
  (exists; keep);
- mixed-format sourcetype (plain syslog + JSON under one name) → partitions or honest
  `unparsed_share` (exists via `choose_partition`; keep);
- single-host estate → peer-rarity denominators must not collapse (§3.3's fix, tested
  by a one-host fixture asserting peer_rare's measure is not constant-1);
- 100+ sourcetype estate → per-source read floor holds, planner declares the rest
  (§1.3's fix);
- zero-alert estate → `alerts.existed = 0`, no crash, head unaffected;
- all-measurement estate (OT/ICS numeric telemetry) → measurement cards fallback
  (exists, `measurement_fallback_card_ids`, `behaviours.py:868-878`);
- non-English field vocabulary (Azure/GCP/K8s JSON fixtures, new) → entity extraction
  parity with the name lists (§4.1's test);
- container churn (vulhub): a source whose files rotate hourly → file map refreshes,
  reads land in the current file;
- 2-event scenarios → set-novelty or episode-burst must surface or the run must print
  `not_generically_surfaceable` with the reason (the plan's D8 honesty rule).

### 5.4 The corpus matrix and pass bars

Train on nothing (zero-knowledge), evaluate on everything, frozen constants:

| corpus | role | pass bar (strict) |
|---|---|---|
| kyoushi / santos / russell (`_v2`) | build (regression only) | no regression: recall@50, case purity@5, case recall each ≥ current |
| botsv2 (226M) | wide control | `keys_reachable` ceiling reported with per-key cause; censored steps ≤ 6/14; ≥ 1 strict case in top 20; every generator's yes-rate in band |
| botsv1 | held-out proof | strict @50 ≥ 6/18 held or better; cases@10 ≥ 7/18 held |
| hb_ait_wheeler | held-out proof (the purity killer) | **top-5 case purity ≥ 0.3** (today 0.0); line recall ≥ 12/20 @50 held |
| hb_cloudobs_aws | held-out proof (cloud vocab) | strict @50 ≥ 10/35 (today 3); ≥ 1 strict case naming an artefact |
| 334 vulhub environments (batched, zero-knowledge) | live arbitrary-telemetry proof | per batch of ≥ 8 containers: every canary anomaly caught strictly @20; ≥ 1 case linking ≥ 2 containers; false-positive case rate on non-canary containers reported, not thresholded |

**Overfitting discipline** (already the house rule, restated as a gate): any constant
changed after seeing a proof corpus's number voids the proof; every acceptance must be
reached with constants frozen at the build-family LOFO values; the scoreboard prints
which numbers are learned-data and which are proof-data (`ORCACYBER_HUNT_PLAN.md` §5
step 4-5).

---

## 6. Q6 — Concrete, ordered redesign roadmap (Slices U1…U12)

Slices are lane-sized, independently testable offline against stored runs, and ordered
by expected impact per unit of work. U1–U3 fix the three architectural errors of §1;
U4–U6 fix calibration and the model's job; U7–U9 remove the crutches; U10–U12 are the
product and proof layers. Dependencies are stated; parallel groups are marked.

### U1 — Case scoring that breadth cannot win (P0; `relate.py`)

**Change.** (a) Make `_score_distinctiveness` (`relate.py:1648-1657`) return the graded
`1/(hosts × sources)` from `_entity_prevalence` instead of 0/1. (b) LOFO the five
`CASE_WEIGHTS` (`relate.py:60`) over the build families on case-recall@10 + purity@5
marginals, reusing `merge.marginal_weights`'s method; store them beside
`DEFAULT_WEIGHTS` with a `weights_source` receipt. (c) Count `sources` as *distinct
role-vector classes* (`_role_vector`, `relate.py:1444-1449`, already exists) rather than
distinct sourcetype strings. (d) Add a member-precision term (evidence-bearing members ÷
members). (e) Disarm the campaign bypass: `hub_penalty` applies whenever the anchor key
is ambient, whatever the campaign flag; `campaign` may only waive the *coherence* term.

**Unit gates.** Fixtures: an 8-source ambient chain scores below a 2-source
verified-anchor case; a graded-distinctiveness fixture (1 host vs 10 hosts) orders
correctly; every weight in the receipt names its LOFO fold.

**Live gate (orchestrator).** Re-score the stored wheeler run offline first
(`python -m …notables.relate --cases <run>`); then a fresh wheeler run:
**top-5 case purity > 0** (today 0.0), mean purity ≥ 0.1 (today 0.029), with santos /
kyoushi / russell case #1 purity unchanged or better.

### U2 — Index-wide fact block on every notable (P0; `generators.py`, `inventory.py`, `run.py`)

**Change.** Extend `exact_counts` (`generators.py:526-600`) from a peer_rare-only,
count-replacing step into a shared post-generation pass over the merged head: for each
notable's entity values, one bounded `tstats` batch returning `dc(host)`, `count`,
`min(_time)`, `dc(sourcetype)` — write them onto the notable as
`counts.index_hosts / index_events / index_first_seen / index_sources`. Budget: reuse
`EXACT_COUNT_BUDGET` (300) and the `_downstream_reserve` machinery
(`behaviours.py:1954-1975`). Consumers: the judge prompt (§2.2/U5), the case score's
distinctiveness (U1, index-wide instead of sample-wide), and seed ranking in
`_seed_records` (`relate.py:446-525`).

**Unit gates.** Mocked executor returns fixed tstats; a notable with
`index_hosts = 1/214` renders that in `notable_body`; a rarity claim that fails
index-wide (value on 80 % of hosts) is demoted or dropped with a receipt line.

**Live gate.** cloudobs strict @50 ≥ 10/35 (today 3); judge stratified AUC on
deviation/misfit improves without a model change (re-score stored runs with the fact
block replayed into prompts via a cache-bump).

### U3 — Read budget that scales with the estate (P0; `behaviours.py`, `sample.py`)

**Change.** Replace `per_window_events`'s constant division (`behaviours.py:784-787`)
with: per-source floor `min(BEHAVIOUR_EVENTS_PER_WINDOW, …)` — a source always reads at
least one full window cap; total target `max(BEHAVIOUR_TOTAL_EVENTS, sources × floor ×
BEHAVIOUR_WINDOWS)`; the request/wall planner (`_execute_priced_sources`,
`behaviours.py:2197-2269`) already trims with declared reasons, so the ceiling becomes
the planner's, not the constant's. Add a non-volume localisation rung: entity-span
anchors from U2's facts (the value's own `min(_time)…max(_time)`), alongside
`anchor_windows` (`behaviours.py:1069-1096`), so a quiet corpus is localised by its
identities, not only its peaks.

**Unit gates.** A 100-source fixture gives every source the floor and declares the trim;
a 3-source fixture is unchanged; a quiet-attack fixture is localised by value spans, not
bursts.

**Live gate.** botsv2: censored steps ≤ 6/14 (from 9/14) with `keys_reachable` causes
unchanged or better; no build-family regression; `searches.total ≤ 2000`.

### U4 — Generator recalibration (P1; `generators.py`, `misfit.py`, `relate.py`, `merge.py`)

**Change.** (a) Delete or re-derive the first-seen bases: normalise
`seconds_after_index_start` by index span and replace sample first-seen with
`index_first_seen` from U2 (§3.1). (b) `peer_rare`: index-wide prevalence measure and
role-vector peer groups (§3.3). (c) `alerts`: `estate_detection: true`, `p_yes = 1.0`
by construction, excluded from judge strata and budget; entity from card roles +
`classify`; rank by entity rarity not occurrence count (§3.4). (d) `set_novelty`:
generalise `class_token` to domain-suffix / registry-hive / ARN-service / any recurring
KV class; delete `SET_NOVELTY_FIELD` and `_UNIT_PAIR` (§4.4). (e) New generator —
**enum-rarity**: rare values of low-cardinality action-like fields, from the card's
`FieldStat` + complete lists (§3.8.5). (f) New generator — **singleton values** from
complete lists (events == 1, hosts == 1) (§3.8.6). (g) Merge: reliability-weighted score
fusion (RRF) replacing the quota, weights from per-run measured reliability where
available (§4.6).

**Unit gates.** Each generator's measure is a function of index facts on mocked
executors; the merge receipt carries `weights_source != "default"` when a measured file
exists; `set_novelty` fires on a domain-class fixture with no `unit=` anywhere.

**Live gate.** santos alerts yes-rate leaves the 91 % band by construction (alerts are
not judged); cloudobs/botsv1 held-out numbers move or the slice says why not; LOFO
marginals shift measurably (the fold table is printed).

### U5 — The judge's job: listwise ranking with baseline contrast (P1; `judge_notables.py`, `judge.py`)

**Change.** (a) Batch listwise prompts: 10–20 notables per call, rank-position score,
two shuffles; replaces itemwise `judge_all` for ordering (keep itemwise only for the
`explain=True` product annotations). (b) `notable_body` gains the deterministic fact
block from U2 and a matched peer example line. (c) `case_body` gains the computed chain
narrative — ordered role transitions with gaps, entity prevalence, detection
corroboration count — rendered from data the case already holds (§2.4). (d) Abstain
token ("unsure") with an explicit `unjudged` accounting; never counts as a no.

**Unit gates.** Prompt-fidelity tests (the shape of the fact block and chain narrative);
rank-position → score mapping; budget covers ≥ 3× the pending set at the measured rate
(mocked client).

**Live gate.** Offline re-judge of stored santos/wheeler runs with the cache version
bumped: stratified AUC up, yes-rate de-saturated into the 20–80 % band, judged coverage
≥ 90 % of pending (today the tail is unjudged).

### U6 — Vocabulary-agnostic typing (P1; `spine.py`, `inventory.py`, `cards.py`, `sample.py`)

**Change.** §4.1 (learned field kinds for all entity kinds), §4.2 (shape-based
enumerable-field selection), §4.3 (detection shape recognition; delete the four alert
literals), §4.5 (accelerated-model discovery). All are local, testable changes with the
machinery already in the named functions.

**Unit gates.** Azure/GCP/K8s JSON fixtures (new files under `tests/unit/fixtures/`):
entity extraction parity with the name lists; a Suricata fast-log fixture still
recognised as detections by shape; a custom-model summarization payload maps to a
`datamodel=` name.

**Live gate.** Build families: spine receipts' `events_without_entity` not worse;
vulhub batch: no regression in canary catch; on the lab, `accelerated` non-empty without
the six names (they are discovered instead).

### U7 — Semantic slots for free-text cards (P2; `cards.py`, `behaviours.py`, `parse.py`)

**Change.** §2.3: type template slots by value shape across matched lines; name slots by
type; fail cards with no identity-bearing slot; `what` never renders `*`; the model card
call (if kept) confirms a typed plan instead of inventing one; `_measurement_field`'s
name list replaced by structural tests (§4.8).

**Unit gates.** The `to * * * * * *` fixture produces a failed card, not a notable; a
`v3`-is-an-address fixture names the slot `object_addr`.

**Live gate.** Statement-has-content rate 100 % on a fresh family run; judge AUC on
template-source notables improves.

### U8 — Episode generators (P2; new module `notables/episodes.py`, `spine.py`, `run.py`)

**Change.** Two generators over the spine the case builder already reads:
(a) **episode-burst** — an episode whose event count is ≥ k robust deviations above the
entity's own episode-count distribution (same median/MAD arithmetic as
`_robust_z`, `generators.py:637-644`, applied per entity across its episodes);
(b) **episode-transition** — an episode pair on one host, complementary role vectors
(the `_can_attach_neighbour` test, `relate.py:1459-1471`, already exists), whose gap is
below the entity's own median — surfaced as a notable, not only as case glue.
Wire into `notables_stage` (`run.py:680-776`) with `existed/kept` receipts like every
other generator.

**Unit gates.** A cadence fixture: a 40× episode scores, a steady one does not; a
complementary-role pair links, a same-role pair does not.

**Live gate.** Mean case purity and member precision rise on build families (the anchor
becomes an episode, not an aggregate); `exfiltration-service` (2 events, santos) either
surfaces via episode-transition or prints its `not_generically_surfaceable` reason.

### U9 — Case admission tightening (P2; `relate.py`)

**Change.** `_enough_evidence` (`relate.py:1618-1630`): the "two sources" arm requires
the two sources to be *role-vector complementary* (they must be able to decide different
kinds of steps — the test exists at `_roles_complement`, `relate.py:1452-1456`), and a
case with zero evidence-bearing members (no signal, flow, or novelty) is a diagnostic,
excluded from the case population metrics (still written to `cases.json`, flagged).

**Unit gates.** The two-ambient-episodes-on-two-sources fixture is not admitted as a
case; the same pair with complementary role vectors is.

**Live gate.** Mean purity rises mechanically (the population is no longer flooded);
head cases unchanged (they were already anchored).

### U10 — Product path: cases are the product (P2; `product_jobs.py`, `run.py`)

**Change.** The leads view (`leads_view`, `product_jobs.py:968-995`) ranks cases first
(case head with evidence), then notables; `LEADS_LIMIT = 10` (`product_jobs.py:60`)
splits into a case head (e.g. 5) and a notable head (5); the judge action
(`_judge_stage_action`, `product_jobs.py:446-459`) judges the case head with the U5
chain narrative before any notable. `_judge_order` (`run.py:919-935`) — the
similar-first Stage-2 ordering that stage2 still consumes — is replaced by the U5
listwise order.

**Unit gates.** View pagination unchanged; case head present whenever `cases.json`
exists.

**Live gate.** A product-path hunt on a family run: `hunt_leads` returns cases with
evidence rows; `judge_selection.policy` names the case-first policy.

### U11 — Determinism and constant-provenance gates (P2; CI, `scripts/`, tests)

**Change.** §5.2's invariants 4, 5, 7 as CI: a determinism property test over a stored
run (same input tree → identical `notables.jsonl` bytes); a statement-quality lint over
generated notables; the constant-provenance grep. No behaviour change.

### U12 — Live proof matrix (orchestrator-owned)

**Change.** None in code beyond a run script: the §5.4 matrix as
`coding_task/scratch/`-runnable commands (zero-knowledge, frozen constants, per-corpus
scoreboard invocations), the vulhub batch harness wired to the canary checks, and the
frozen-constants rule asserted (no `PORTAL_HUNT_*` env set in any proof run).

**Order and parallelism.** U1 → U2 → U3 (sequential; U1 is pure scoring on stored runs,
U2 feeds U1's and U5's data, U3 changes reads). U4 ∥ U5 ∥ U6 after U2. U7 ∥ U8 ∥ U9
after U4. U10 after U5. U11 anytime. U12 last, orchestrator-run.

---

## 7. What this review did not do, and what would falsify it

- No live Splunk query, no model call, no run of the pipeline was made. Every measured
  number is quoted from the brief and the three planning documents; every mechanism is
  read from `aa1bed326`. The causal chains from mechanism to measured number
  (§1.1's scoring arithmetic → wheeler purity; §1.3's budget arithmetic → botsv2
  censoring; §1.4's head composition → cloudobs head recall) are **[reasoned]** and are
  falsifiable in one offline step each: re-score the stored runs with the one change
  applied (U1 offline case rebuild; U4 offline re-merge) and check the number moves.
- The `hb_*` held-out corpora and the vulhub batches were not opened; their failures are
  explained from the build families' code paths plus the brief's numbers. If, for
  example, wheeler's top-5 cases turn out to be anchored by *verified signals* with high
  purity inside them but zero keyed-evidence rows (a `_case_purity` hashing mismatch
  rather than a ranking failure), §1.1's diagnosis of wheeler is wrong and U1 will not
  fix it — check `cases.json` head members' `raw_sha256` against the keys before
  dispatching U1.
- The counts of literals (56 spine, 30 inventory, 16 sentinels) were counted
  mechanically at `aa1bed326`; if a slice lands between this review and a dispatch,
  recount.
- The judge's listwise ranking claim (§2.1) is a design argument, not a measurement; it
  should be A/B'd on a stored run (offline re-judge) before the itemwise path is
  retired.


---

