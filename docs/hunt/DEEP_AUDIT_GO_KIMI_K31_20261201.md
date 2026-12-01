# Hunt deep audit — go-kimi-k31 (2026-12-01)

## Verdict

The remaining failure is architectural, not a shortage of Splunk rows or judge calls. The build
now has working inventory probes, a real episode store, compact star-assembled cases, and a case
judge implementation, but the production path still does not connect those pieces into the
OrcaCyber contract:

1. **The main generators still rank aggregate behaviours.** Episodes and value lists are mostly
   downstream case material, not the unit from which novelty, rarity, and deviation signals are
   emitted (`notables/run.py:683-707`; `notables/generators.py:352-422,735-752`;
   `notables/relate.py:1839-1875`).
2. **Inventory correction uses an exact whole-behaviour key join that almost never matches.** A
   complete value list is not enough: `first_seen_replaced` stays zero when the list's field set
   differs from the behaviour's full literal tuple (`notables/inventory.py:1761-1770,1779-1803,
   1879-1905`). This is a product defect independent of enumeration coverage.
3. **Case order is a proxy for raw notable head position and sampled-spine distinctiveness, not
   case strength.** The computed case score is not used by `_case_sort_key`; two same-source
   signals satisfy candidacy, and a token seen on one sampled host/source gets distinctiveness 1
   (`notables/relate.py:859-900,1530-1536,1611-1627,1638-1649`). This explains the zero-purity
   leaders across all four families.
4. **Whole reads do not rescue a ranker that rewards recency and duplicates.** On cloudobs, 39 of
   the first 50 rows are `behaviour_first_seen`; deviation favours the latest behaviours, the
   weighted merge gives peer rarity zero share, and duplicate raw evidence consumes head and case
   slots (`notables/generators.py:706-752`; `notables/merge.py:13-19,77-96`;
   `notables/relate.py:1638-1649`). The 3/35 result is therefore not evidence that 32 classes
   were unread.
5. **Santos AUC is a labelling/population inversion, not a useful verdict on the judge.** Generic
   evidence terms label routine rows as attack while genuinely suspicious but unkeyed rows are
   counted as good (`notables/scoreboard.py:257-283`). The actual Santos judged rows show both
   directions of that error. Meanwhile production still spends hundreds of calls on raw notables;
   the case judge exists only on the separate `rerank --cases` path
   (`notables/__main__.py:434-445`; `notables/rerank.py:571-617,717-734`).

**Highest-leverage first change:** make **verified episodes the signal occurrence**, with value
lists and the entity spine joined by entity/time rather than by a whole behaviour tuple. Rank and
judge cases assembled from those occurrences. Do this before any more weight fitting or judge
work; otherwise the later stages continue to amplify the same aggregate rows.

## Scope, evidence aliases, and measurement limits

This was a read-only code walk and stored-receipt investigation. No product code, tests, configs,
Splunk, model, Pipeline, or live service was invoked. I used the five governing documents named in
the brief and the implementation at `cf02c975b` (whose Hunt tree contains `336033f83`).

Receipt aliases below are literal paths, not synthetic examples:

- `LIVE = /Users/chris/projects/portal-5/coding_task/scratch/hunt-live-v2-336033f83`
- `HELD = /Users/chris/projects/portal-5/coding_task/scratch/hunt-heldout-proof-cf02c975b`
- `N = portal/modules/security/core/hunt/notables`

JSON receipts are compact, so citations use the filename plus an exact JSON path (for example,
`cases.json $.cases[0].best_signal_rank`). Text logs use line numbers. The brief's held-out numbers
are treated as dispatch-supplied results and are used only to explain structural mechanics, never
to choose a threshold or rule. Two standard scorer logs do not independently contain those numbers:
`HELD/score_cloudobs_aws.log:1` says the first key row is neither per-line nor entity-level, and
`HELD/score_botsv1.log:1` says an entity key row lacks `step`. The occupancy and absence findings
below were independently read from `notables.jsonl`, `cases.json`, DuckDB, inventory, and ledger;
the exact 3/35 and 1/12 headline ratios were not re-derived.

There is also a receipt/brief discrepancy to preserve: the brief describes botsv2 inventory as 22
complete / 70 pending / 67 values. The three stored sources available here agree on **17 complete,
3 censored failures, 1 query-bound failure, 75 pending, and 32 values**
(`LIVE/botsv2/inventory.json $.fields[*].status`, `$.fields[*].values`;
`LIVE/botsv2.run.log:309,500`; `LIVE/botsv2/progress.json
$.stages.notables.inventory`). I use the stored values below.

---

## Q1 — Where production still diverges from estate map → localise → episodes → signals → cases → rank → judge

### Q1.1 Signals are still behaviour-first; the episode store is case-first

The target makes an episode the evidence unit and keeps behaviours only as a compatibility summary
(`ORCACYBER_HUNT_PLAN.md:139-157`). It then requires every signal to be a measure over the spine,
episodes, and value lists (`ORCACYBER_HUNT_PLAN.md:159-184`).

The production call graph is different:

- `notables_stage` loads `behaviours.duckdb`, applies inventory back onto those behaviours, and
  passes the resulting sequence plus behaviour peaks to `generate` (`N/run.py:680-707`). Similarity
  receives the same behaviour sequence (`N/run.py:723-735`).
- `peer_rare` iterates behaviours and ranks their host/actor shares (`N/generators.py:352-422`).
  Deviation's behaviour-first path sorts each source's behaviours by `first_seen`, keeps at most
  100, and interleaves those aggregates (`N/generators.py:735-752`). These are not per-episode
  measures.
- The spine is built by re-reading the sampled `events` table, not by consuming the index-wide
  inventory lists (`N/spine.py:815-867`). Only later does `build_cases` load spine episodes,
  convert existing notables into signal units, and add flow/novelty units
  (`N/relate.py:1839-1875`). Set novelty and relate are episode-aware exceptions; their existence
  does not change the input to the main generators.

This creates a missing store-to-signal contract: an entity can exist in `entities.duckdb` without
any behaviour for `peer_rare`, deviation, or similarity to rank. The botsv1 prankglassinebracket
receipt demonstrates the consequence: four stored raw events and one exact spine entity, zero
behaviour rows, and only a set-novelty notable at zero-based rank 600
(`HELD/botsv1/behaviours.duckdb events`; `HELD/botsv1/entities.duckdb entities`;
`HELD/botsv1/notables.jsonl` rank 600, `generator=set_novelty`). This is not a read-budget problem.

### Q1.2 Why `first_seen_replaced=0` survives non-empty complete lists

`apply_inventory` does not join a list value to an entity. It:

1. indexes only **complete** joint lists by `(source_id, sorted((field,value)...))`
   (`N/inventory.py:1779-1803`);
2. derives a behaviour's **entire** literal field/value tuple (`N/inventory.py:1761-1770,
   1859-1868`); and
3. replaces first/last only on an exact tuple lookup (`N/inventory.py:1892-1900`).

A one-field list cannot correct a three-field behaviour, and a list over a different role field
cannot correct it either. Unseen candidates use the same exact-key model (`N/inventory.py:1918-1961`).
The receipts show the mismatch directly:

| run | notables receipt | actual joint/behaviour field-set mismatch |
|---|---|---|
| Santos | `first_seen_replaced=0`, 38 complete lists, 16,204 values (`LIVE/santos/progress.json $.stages.notables.inventory`) | `linux_audit` joint is `(uid)` while all 21 behaviours use `(auid,type)`; `dnsmasq` joint is `(dest)` while all 841 behaviours use `(program,template)`; the alert joints have no behaviour rows (`LIVE/santos/inventory.json $.joints[*].fields`; `LIVE/santos/behaviours.duckdb behaviours`). |
| botsv2 | `first_seen_replaced=0`, 17 complete lists, 32 values (`LIVE/botsv2/progress.json $.stages.notables.inventory`) | audit joints are `(uid)` versus behaviour `(type,uid)`; FTP `(src_ip)` versus `(method,src_ip)` or `(dest_ip,method,src_ip)` (`LIVE/botsv2/inventory.json $.joints[*].fields`; `LIVE/botsv2/behaviours.duckdb behaviours`). |
| cloudobs | `first_seen_replaced=0`, 30 complete lists, 1,156 values (`HELD/cloudobs_aws/progress.json $.stages.notables.inventory`) | KMS joint `(eventName,userIdentity.invokedBy)` versus behaviour `(eventName,resources[0].ARN,userIdentity.invokedBy)`; single-field outcome joints likewise cannot match full triples (`HELD/cloudobs_aws/inventory.json $.joints[*].fields`; `HELD/cloudobs_aws/behaviours.duckdb behaviours`). |

Kyoushi is the useful control that this is not a universal Splunk failure: the same receipt has
`first_seen_replaced=8` and an SSH joint whose `(dest_ip,event_type,src_ip)` schema does occur in
the behaviour table (`LIVE/kyoushi/progress.json $.stages.notables.inventory`;
`LIVE/kyoushi/inventory.json $.joints[*]`). The zero is therefore explained by the join contract,
not inferred from the count alone.

### Q1.3 Production still judges raw notables, not cases

The target requires deterministic member verification and one ordering call per case; `p_yes` is
not a pass gate (`ORCACYBER_HUNT_PLAN.md:216-222,473-480`). Case primitives now exist:
`verify_case` checks members (`N/judge_notables.py:533-553`), `judge_cases` budgets case calls, and
`judge_case_runs` orders the head without dropping cases (`N/rerank.py:571-617`).

Neither production entry point calls them. CLI `--stage all` runs relate and then `judge_stage`
(`N/__main__.py:434-445`); the product action list does the same, with `max_notables=LEADS_LIMIT`
(`product_jobs.py:437-455`). `judge_stage` reads `notables.jsonl`, and `judge_all` asks the pending
prefix up to the measured budget, marking the rest `model_budget_exhausted`
(`N/run.py:772-824`; `N/judge_notables.py:344-401`). The separate case path is only the
`rerank --cases` CLI branch (`N/rerank.py:717-734`).

| run | raw rows judged / unjudged | case judge evidence |
|---|---:|---|
| kyoushi | 587 / 301 (`LIVE/kyoushi/progress.json $.stages.judge`) | all 60 cases `unjudged` (`LIVE/score_all4.log:175-178`) |
| russell | 442 / 338 (`LIVE/russell/progress.json $.stages.judge`) | 43 of 44 cases unjudged; none has a `case_judge` receipt (`LIVE/score_all4.log:263-266`; `LIVE/russell/cases.json $.receipt`) |
| Santos | 427 judged in the stage receipt / 578 cut (`LIVE/santos/progress.json $.stages.judge`) | all 50 cases unjudged (`LIVE/score_all4.log:349-352`) |
| botsv2 | 432 / 491 (`LIVE/botsv2/progress.json $.stages.judge`) | all 42 cases unjudged (`LIVE/score_all4.log:99-102`) |
| wheeler | 419 / 215 (`HELD/wheeler/progress.json $.stages.judge`) | all 78 cases unjudged (`HELD/score_wheeler.log:61-64`) |
| cloudobs | 405 judged / 1 HTTP error (`HELD/cloudobs_aws/progress.json $.stages.judge`) | no `case_judge` block (`HELD/cloudobs_aws/cases.json $.receipt`) |

Thus S7 is implemented as a library but not wired into the product architecture.

---

## Q2 — Why cloudobs gets only 3/35 classes at @50 despite `whole` reads

### Q2.1 The head is a recency list with duplicate evidence

The actual first 50 cloudobs rows contain 43 deviation, five peer-rare, and two misfit rows. By
basis, **39 are `behaviour_first_seen`**, two are behaviour bursts, two are source first-seen, five
are behaviour shares, and two are out-of-structure. The source split is 31 `additional-logs` and 19
`default-logs` (`HELD/cloudobs_aws/notables.jsonl` rows 0-49, fields `generator`, `basis`,
`source_id`). At 100 rows deviation still supplies 93; peer rarity supplies only five
(`notables.jsonl` rows 50-99).

The mechanisms are visible in code:

- `_behaviour_first_notable` turns age since index start into the measure, and
  `_behaviour_deviations` sorts each source by descending `first_seen` before keeping its 100-row
  slice (`N/generators.py:706-752`). This rewards late appearance, not episode anomaly or class
  diversity.
- The weighted merge defaults to deviation 26 / misfit 6 / peer-rare 0
  (`N/merge.py:13-19`). `_weighted` drains positive-weight groups and appends weight-zero groups
  afterwards (`N/merge.py:77-96`). The run confirms `weights_source=default`, those weights, and
  `fused=0` (`HELD/cloudobs_aws/progress.json $.stages.notables.merge`).
- The raw rows include repeated copies of the same evidence. Among 46 first-50 rows with non-empty
  first evidence lines, only 32 hashes are unique: **14 slots are repeats in nine duplicate groups**
  (`HELD/cloudobs_aws/notables.jsonl` rows 0-49, `evidence[0].line`). For example, the same
  CreateBucket evidence appears at ranks 13 and 14 under two source IDs, and again as peer-rare at
  15; the same DeleteBucket evidence appears at 17 and 18. Weighted merge has no deduplication;
  `duplicate_key` is used only by RRF (`N/merge.py:111-139,178-188`).
- Cases then count the two source IDs as independent evidence (`N/relate.py:1638-1649`) and
  promotion can insert up to three weak members after each head anchor (`N/relate.py:1988-2011,
  2014-2048`). The cloudobs relate receipt records 12 lifts (`HELD/cloudobs_aws.run.log:30`). This
  amplifies existing classes instead of admitting new ones.

The case head repeats the same mechanism rather than repairing it. Cases 0-12 all anchor on the
same generated storage-object family and have `best_signal_rank` 13, 15, 19, … 49; cases 14-16 then
anchor on the same broad actor (`HELD/cloudobs_aws/cases.json
$.cases[0:16].anchor_entity`, `.best_signal_rank`, `.sources`, `.members[*].generator`). The case
receipt has zero flows in 63 of 64 cases (`transitions` present in only one), despite 23 inventory
flows (`HELD/cloudobs_aws/cases.json $.receipt.flows=1`; `HELD/cloudobs_aws/inventory.json
$.flows`, length 23). Whole-index evidence therefore does not become diverse case evidence.

### Q2.2 `whole` and `coverage_complete` do not mean complete unique event coverage

Three different flags are being conflated:

- Inventory `coverage_complete=True` means planning completed, no field/joint is pending, and its
  sub-budget did not expire (`N/inventory.py:1636-1650,1682-1685`). It says nothing about event
  coverage or generator candidacy.
- `read_mode=whole` is selected when the source fits the allocated row budget
  (`N/behaviours.py:876-882,1010-1014`). The adaptive reader can exhaust its slots and append
  `capped` (`N/behaviours.py:927-956`). A count mismatch is only a note; it does not rename the
  mode (`N/behaviours.py:1205-1215`).
- Relate `coverage_complete=True` means no case-link gap/window censor counter fired
  (`N/relate.py:1806-1828`). It is not the behaviour receipt.

The cloudobs receipts falsify the broad interpretation. `additional-logs` read 48,331 of 67,671
(0.714205) and `default-logs` 72,040 of 92,017 (0.782899); every card receipt carries `capped` and
`source_count_mismatch`, and the behaviour stage has `coverage_complete=False` with both sources
unfinished (`HELD/cloudobs_aws.run.log:11-23`; `HELD/cloudobs_aws/progress.json
$.stages.behaviours.receipts[*].{events_read,events_available,share_of_source,notes}`,
`$.stages.behaviours.coverage_complete`). Only relate is true. So some loss may still be read
censoring, but the rank composition above is a demonstrated independent loss.

**Answer:** the 32 missing classes are buried by aggregate recency, generator allocation, evidence
duplication, and case amplification before judge ordering could help. A larger raw budget would
not repair any of those four mechanisms; the capped reads must nevertheless be reported honestly
as a separate coverage defect.

---

## Q3 — Why zero-purity cases occupy ranks #1-5

### Q3.1 The actual leaders

The table reads `cases.json` fields `anchor_entity`, `score`, `best_signal_rank`, `sources`, `why`,
and the matching purity lines in the score logs. Rank and signal rank are zero-based in JSON;
purity is shown by the one-based score-log case number.

| family / case | anchor | case score | best raw signal rank | independence shape | keyed purity |
|---|---|---:|---:|---|---:|
| kyoushi #1 | `cf.zdassets.com` | 5.14002912 | 298 | 2 sources / 42 signals / 47 members | 0/20 |
| kyoushi #2 | `ton.twimg.com` | 4.37818717 | 335 | 1 source / 21 signals / 24 members | 0/10 |
| kyoushi #3 | `10.9.0.10` | 4.00026747 | 908 | 1 source / 3 signals / 4 members | 0/2 |
| kyoushi #4 | `10.9.0.10` | 3.58409365 | 910 | 1 source / 17 signals / 18 members | 8/17 |
| kyoushi #5 | `10.9.0.6` | 3.35025739 | 1183 | 1 source / 6 signals / 8 members | 0/6 |
| russell #1 | `Closing` | 3.179783 | 36 | 1 source / 4 deviation signals | 0/20 |
| russell #2 | `soft` | 3.125464 | 56 | 1 source / 8 deviation signals | 0/8 |
| russell #3 | `Opening` | 3.15974071 | 126 | 1 source / 4 deviation signals | 0/20 |
| russell #4 | `put` | 4.00101317 | 986 | 1 source / 1 novelty + episode | 2/2 |
| russell #5 | `system-serial\x2dgetty.slice.` | 4.00073445 | 987 | 1 source / 1 novelty + episode | 0/1 |
| Santos #1 | `sudo` | 4.38583442 | 0 | 1 source / similarity + deviation | 1/2 |
| Santos #2 | `1003` | 5.07316542 | 6 | 1 source / 11 signals | 0/8 |
| Santos #3 | `Closing` | 3.20894309 | 29 | 1 source / 6 deviation signals | 0/20 |
| Santos #4 | `Opening` | 4.08812399 | 30 | 1 source / 22 signals | 0/20 |
| Santos #5 | `Closing` | 4.06836505 | 79 | 1 source / 22 signals | 0/20 |
| wheeler #1 | `AH01630` | 3.3 | 9 | 1 source / 2 deviation signals | 0/8 |
| wheeler #2 | `kernel` | 4.03576051 | 22 | 1 source / 5 deviation signals | 0/10 |
| wheeler #3 | `soft` | 3.20656373 | 38 | 1 source / 5 deviation signals | 0/5 |
| wheeler #4 | `accounts-daemon.service` | 4.05207484 | 217 | 2 source IDs / 2 deviation signals | 0/2 |
| wheeler #5 | `magnam` | 3.48021678 | 899 | 1 source / 1 novelty + episode | 0/2 |

Receipts: `LIVE/{kyoushi,russell,santos}/cases.json $.cases[0:5]`;
`HELD/wheeler/cases.json $.cases[0:5]`; purity at `LIVE/score_all4.log:179-188,267-276,353-362`
and `HELD/score_wheeler.log:65-74`.

### Q3.2 Why relate prefers them

1. **Verification is existential, not evidentiary.** `_unit_verified` succeeds when an episode ID
   or evidence line resolves to a stored event (`N/relate.py:1519-1527`). It does not establish
   that the episode is malicious, that its neighbours form a transition, or that the evidence is
   independent. `anchor_quality=3` then means only “verified signal” (`N/relate.py:1567-1578`).
2. **Two signals from one source and one generator are enough.** Candidacy is two sources OR two
   notable IDs OR source+flow/novelty (`N/relate.py:1638-1649`). Four first-seen deviations about
   `Closing` therefore become a case; duplicate source copies can satisfy the other branch.
3. **Neighbour transitions are not assembly edges.** `_case_groups` explicitly says neighbour pairs
   are not union edges; it stars signals on a shared key and attaches nearest episodes
   (`N/relate.py:1282-1327`). All 20 leaders above have `neighbour_transitions=0`
   (`cases.json $.cases[0:5].neighbour_transitions`). The spine's host/time adjacency is not what
   promotes a coherent attack above isolated activity.
4. **Sampled prevalence makes ordinary tokens look unique.** Prevalence is computed only from the
   sampled spine (`N/relate.py:859-900`), and a missing prevalence entry defaults to 1
   (`N/relate.py:1530-1536`). `Closing`, `Opening`, `soft`, and `kernel` each get distinctiveness 1
   from one sampled host/source (`cases.json $.cases[*].entity_prevalence`). Complete value lists do
   not supply an index-wide denominator here.
5. **The displayed score does not order cases.** `_case_score` combines sources, generators,
   strength, distinctiveness, and coherence (`N/relate.py:1334-1355`), but `_case_sort_key` never
   reads `score`: it sorts by diagnostic flag, anchor quality, distinctiveness plus
   `1/(1+best_signal_rank)`, then smaller size (`N/relate.py:1611-1627`). Santos #2 outscores #1
   5.073 to 4.386 but loses because raw ranks 6 and 0; russell #4 outscores #1-3 yet follows them.
   Case order therefore inherits the aggregate-notable ordering defect.

The star-assembled cases are smaller than the old ambient mega-cases, but compactness alone did not
create independent evidence or semantic ranking. That is why zero purity persists after
`336033f83`.

---

## Q4 — What blocks botsv2/botsv1, and what is blindly fixable product loss

### Q4.1 Physically blocked on the untuned estates

botsv2 has no accelerated models (`model_probes=0`, `accelerated=[]`), its inventory probe budget is
exhausted, and 75 fields remain pending (`LIVE/botsv2/inventory.json
$.model_probes,$.accelerated,$.probe_budget_exhausted,$.fields[*].status`). The C0 ceiling is only
7/20 keys and 6/14 steps, with nine censored steps and read fraction 0.003352
(`LIVE/score_all4.log:89-95,120`). On a wide, search-time-only estate, an unread singleton cannot
be ranked; this is the setup/localisation boundary described by the plan, not a judge defect.

The Cerber miss is likewise physically real in this stored read set. I checked all six admitted
Cerber artefacts against the behaviour event table, exact spine values, ledger rows, inventory
JSON, and notables: every one has zero in all five places
(`HELD/botsv1/{behaviours.duckdb,entities.duckdb,ledger.jsonl,inventory.json,notables.jsonl}`;
keys from `/Volumes/data01/portal5_hunt/corpora/hunt_bed/bots_keys/bots_key.jsonl`, rows whose
`scenario=cerber`). botsv1 also has `model_probes=0`, no acceleration, an exhausted inventory probe
budget, and 32 pending fields (`HELD/botsv1/inventory.json` same fields). No ranking change can
surface those six values from this receipt.

### Q4.2 Demonstrated product/localisation/signal defects that do not require more budget

The same botsv1 store contains reachable evidence that the generators never emit:

| artefact | actually read | why it is absent from all notables |
|---|---|---|
| `23.22.63.114` | 53 event rows, one IIS behaviour, one exact spine entity (`HELD/botsv1` stores) | peer-rare position **34,952**, measure 0.5; deviation position **109 of 1,223** in its source, beyond the 100-row behaviour slice. |
| `3791.exe` | six raw event rows, one process-creation behaviour containing two events, one exact spine entity | peer-rare position **3,162** despite measure `6.31e-07`; deviation position **2,330 of 2,556** in its source. |
| `prankglassinebracket.jumpingcrab.com` | four raw events and one exact spine entity, zero behaviours | aggregate generators have no candidate; only episode-derived set novelty emits it at rank 600. |

The first two ranks were recomputed read-only with the current `rarity` and deviation ordering over
the stored behaviours, not fitted to labels. The caps causing the loss are structural:
`NOTABLE_BUDGET=300`, `DEVIATION_BEHAVIOUR_BUDGET=100`, and latest-first selection
(`N/generators.py:21,26-27,352-385,735-752`). Raising those caps would only enlarge the same noisy
list; the blind fix is an episode measure with explicit candidate attribution.

botsv2 shows the same distinction: C0 has two `not_surfaced` causes and separates reached/keyed
from surfaced (`LIVE/score_all4.log:89-95`). Its exact-join inventory failure, behaviour-first
signals, and case-order defects are all present independently of the 7/20 ceiling. botsv1's 200
set-novelty rows and 123 cases also show that more case/notable count is not coverage
(`HELD/botsv1/notables.jsonl` generator tally; `HELD/botsv1/cases.json $.receipt.cases`).

**Blind work that can start now:** entity/time inventory joins, episode-first signals, evidence
 deduplication, independent case assembly, honest whole/candidacy receipts, and case judging.
**Work that remains physically gated:** raising the untuned wide-estate reachability ceiling for
values absent from every read store. That requires source-localised value enumeration and, where
the existing scans cannot complete inside the unchanged effort budget, the Splunk acceleration or
index-time extraction path already specified by the plan—not a larger global budget.

---

## Q5 — Why Santos Judge AUC is inverted while the others are positive

### Q5.1 The coverage label ignores time whenever a query has terms

`_covers` returns `all(term in folded ...)` whenever a claim has literal terms; it consults the
window only when there are no terms (`N/scoreboard.py:278-283`). Source selection and those terms
therefore allow a routine line to “cover” any labelled line on that source, regardless of host or
time. This is the same measurement defect called out in `ORCACYBER_DEEP_DIVE_3.md:738-794`, and it
is still present.

The stored Santos population makes the inversion mechanical. Reapplying the current scorer to the
stored rows gives 57 covered notables, matching `LIVE/score_all4.log:289`. Among judged rows:

| generator | covered (“bad”) judged | covered yes-rate / mean p | uncovered (“good”) judged | uncovered yes-rate / mean p |
|---|---:|---:|---:|---:|
| deviation | 29 | 34.5% / 0.368 | 92 | 15.2% / 0.192 |
| similar_to_known | 24 | 20.8% / 0.243 | 225 | 37.8% / 0.373 |
| misfit | 0 | — | 48 | 95.8% / 0.926 |
| alerts | 0 | — | 9 | 100% / 0.984 |

These are the 427 rows carrying an inline `p_yes` in `LIVE/santos/notables.jsonl`; the score log
independently reports AUC 0.488 / pooled 0.464 and bad yes-rate 28.3% below good 41.5%
(`LIVE/score_all4.log:363-369`). Across the raw rows, 38 covered rows have `p_yes<0.5` (19
similarity, 19 deviation), while 154 uncovered rows have `p_yes>=0.5` (85 similarity, 46 misfit,
14 deviation, nine alerts). The score log says 429 judged versus the stage receipt's 427; its
scoring-time cache/count reconciliation is not preserved, so I do not assign the two-row delta a
cause.

### Q5.2 Actual rows show the judge rejecting false “bad” and accepting real but unkeyed leads

- At rank 17, `program dnsmasq to query[A] * from …` has `p_yes=0.01799`, yet it is marked covered
  for ten labels. Its query terms are only `dnsmasq`, `query`, and `from`; its example is an
  ordinary archive query (`LIVE/santos/notables.jsonl` row 17, fields `what`, `p_yes`,
  `evidence[0].query,line`). This is a term-coincidence “bad” row the judge reasonably rejects.
- At rank 32, `actor 33 did USER_END` has `p_yes=0.01238` and is marked covered for escalation
  steps. The example is a routine cron session close; the query contains only `USER_END` and `USER`
  (row 32, same fields). The similar deviation row at 298 uses the same evidence and is also
  rejected (`p_yes=0.02019`).
- At rank 3, an out-of-structure web row has `p_yes=0.99984` and is counted uncovered. Its example
  is a scanner request, and the same source/IP family recurs at ranks 56, 66, 78, and 153 with high
  p_yes (rows 3,56,66,78,153). At rank 407 a WPScan-user-agent row has `p_yes=0.999987` and is also
  uncovered because its evidence does not satisfy the keyed source/claim path (row 407,
  `evidence[0].line,query`). These push “good” yes-rate upward regardless of whether they are true
  attacks or merely plausible leads.

The positive AUCs are population accidents of the same metric, not a calibration comparison:

- **Russell:** 298 of 300 judged similarity rows are covered, with mean p≈0.984; that one stratum
  dominates the all-row AUC 0.952, while the declared pooled figure is only 0.599
  (`LIVE/russell/notables.jsonl`; `LIVE/score_all4.log:277-283`).
- **Kyoushi:** misfit has 45 covered judged rows with 95.6% yes-rate and peer-rare has 41 uncovered
  judged rows with 0% yes-rate; similarity is only 17 covered of 300
  (`LIVE/kyoushi/notables.jsonl`; `LIVE/score_all4.log:189-196`). Those strata explain the positive
  all-row 0.754 and the lower pooled 0.685.
- **Wheeler:** all 13 covered judged rows are deviation, whose yes-rate is high enough to produce
  0.706; there is no similarity generator (`HELD/score_wheeler.log:75-80`).
- **botsv2:** only two covered judged rows exist and both are high-p deviation rows; similarity
  contributes 228 uncovered judged rows and is excluded from the pooled figure
  (`LIVE/score_all4.log:113-119`). A two-positive AUC is not evidence of a generally better judge.

**Answer:** Santos inverts because false covered rows receive low p and suspicious/unkeyed rows
receive high p, with a large high-yes misfit stratum and generator-biased prefix judging. Case
judging is still required for product reasons, but switching the seat or optimising this AUC would
be optimizing the measurement defect.

---

## Ranked, dependency-ordered blind remediation

No slice below names a value, signature, sourcetype, dataset, extension, or per-corpus weight.
Acceptance uses frozen **build-family** step sets and structural invariants. botsv2 is only the
untuned degradation control; held-out receipts are final checks after code/constant freeze, never
selection inputs (`ORCACYBER_HUNT_PLAN.md:224-230,620-630`).

### A0 — Make the instrument describe the product boundary (prerequisite)

**Build/properties**

- Split `inventory_plan_complete`, `event_read_complete`, `generator_candidate_complete`,
  `case_link_complete`, and `case_judge_complete`; do not expose one ambiguous
  `coverage_complete`. `whole` requires all pages and the declared source count; otherwise use a
  censored mode with the existing reason.
- Receipt every spine/list item as `candidate`, `kept`, or a structural skip reason per signal.
  Report inventory join hits and unmatched field/value schemas, not only `first_seen_replaced`.
- Deduplicate scorer coverage by event identity and require the claim's host/source/time to agree
  even when terms exist. Keep per-generator and case-level judge separation; two-positive AUCs get
  an explicit insufficient-support marker.
- Add head counts for unique raw-evidence hashes, unique anchor episodes, independent transitions,
  and case-model calls.

**Acceptance bars**

- A capped/count-mismatched source can never receipt `read_mode=whole` or event coverage complete.
- Every complete-list value and every episode has an explicit candidate or skip disposition.
- The routine cross-window term matches shown in Q5 no longer become covered labels; no judge
  comparison uses raw prefix selection as though it were a representative sample.
- Existing build-family covered/reachable step sets are reported as sets, with no hidden denominator
  change.

### A1 — Emit signals over episodes + value lists + spine (**highest leverage; blocks A2**)

**Build/properties**

- Introduce one signal-occurrence contract containing `episode_id`, ordered event IDs, entity,
  source/part, window, measure, evidence reference, and structural why. Behaviours remain a summary
  for compatibility, not the generator input.
- Implement novelty, dominance, and peer distance per episode/peer population. A singleton entity
  or episode is a candidate for the applicable measures; it never needs an aggregate behaviour key.
- Join complete/capped list values to spine entities by source/part/field and value, and correct
  entity/episode first/last directly. Capped lists remain explicitly partial. Do not require the
  full behaviour literal tuple.
- Deduplicate identical raw evidence before per-generator ordering and preserve provenance for all
  its source aliases. Report `candidates`, `kept`, and attribution for each signal.

**Acceptance bars**

- On the frozen build-family stores, every currently reachable step stays generator-candidate and
  the covered@50 set is a superset of the frozen baseline; any missed episode has a named structural
  skip reason, not merely a rank beyond a cap.
- A complete list sharing source/field/value with an entity corrects that entity even when no
  behaviour exists; `first_seen_replaced=0` is impossible for that declared matching case.
- The Q4 read-but-unsurfaced shapes have candidates without increasing request, row, or wall
  ceilings. No generator consumes `Behaviour` as its evidence unit.

### A2 — Assemble and rank cases from independent episode evidence (**depends on A1**)

**Build/properties**

- Make head cases signal-led. Use the spine's host/time neighbour links and admitted flows as
  assembly evidence; shared values alone are links to inspect, not independent proof.
- Treat duplicate raw hashes and source aliases as one evidence piece. Two first-seen signals on one
  entity/source are not an investigation. Independence requires distinct episodes plus a transition,
  role-different flow, or genuinely different signal measures.
- Verify anchor event ID, carrier, host/source, and time before assigning quality. Derive prevalence
  from complete index-wide lists where available; sampled-only prevalence is marked unknown rather
  than distinctiveness 1.
- Rank by the case score (or remove it and define one ordering function), using normalized A1
  episode measures rather than raw merged rank. Promotion stays within a case and cannot duplicate
  evidence or change case candidacy.

**Acceptance bars**

- Zero head cases made only from duplicate evidence, zero signal-free head cases, and every head
  anchor passes deterministic verification. Every case's `pieces` equals its independent evidence
  count.
- A case containing an actual episode-neighbour transition uses it; the receipt cannot show tens of
  thousands of neighbour pairs but zero transitions in every head case without a declared reason.
- On build families, case@50 and member@50 sets do not regress, and no zero-purity case outranks a
  stronger verified case solely because its raw notable had a smaller rank. These are structural
  checks, not newly fitted weights.

### A3 — Drive localisation and anchored reads from the A1 entity contract (**depends on A1; feeds final coverage**)

**Build/properties**

- Use complete/capped value spans and entity cadence to select existing host/time anchors, retaining
  the cached source-scoped aggregate batches and downstream request reserve. Keep all global budgets
  unchanged.
- Read whole only when the declared unique event set is complete; otherwise continue bounded
  anchored reads and expose which entities/files/windows were omitted. Preserve accelerated,
  indexed, and scan mechanisms per read.
- Where the untuned estate cannot enumerate a wide search-time field inside the existing budget,
  declare the physical ceiling and use the already-specified acceleration/index-time route. Do not
  disguise it as `empty` or fix it with more rows.

**Acceptance bars**

- On all build families, reachable and covered step sets are supersets of the A1 frozen baseline at
  unchanged budgets, with no downstream request starvation.
- On untuned controls, no previously reached value becomes unreached and every remaining unreached
  value names its physical cause. The Q4 Cerber-like all-zero store state remains an explicit
  coverage failure, never a ranker failure.
- Any claim of `whole` has exact count/unique-event reconciliation; cloudobs-style 71%/78% reads
  cannot be called complete.

### A4 — Wire verification and one judge call per case into both production entry points (**depends on A2**)

**Build/properties**

- Replace raw `judge_stage` in CLI and product actions with the existing case verification/judging
  path. Pass the case timeline, anchor, independent evidence, and why; `p_yes` orders within the
  head only and never drops a case.
- Unjudged cases/members remain explicit and are excluded only from judged-only views. Keep raw
  notable judging, if needed for diagnostics, outside the product's case-ordering critical path.

**Acceptance bars**

- Model calls are bounded by case count, not 400-600 raw notables with a 300-500-row unjudged tail;
  `cases.json $.receipt.case_judge` exists in both entry points.
- Every head case is judged or has a concrete unjudged reason; an unverified anchor is labelled
  `unverified`; no model answer deletes a case. Member promotion cannot introduce an unjudged row
  into a judged-only view.

### A5 — Re-evaluate merge/case weights only after A0-A4 are stable (**last**)

**Build/properties**

- Re-run LOFO marginal analysis on the three build families using the new episode/case units.
  Measure case and member recall, independent class/episode diversity, duplicate-head share, and
  stratified judge separation. Keep unmeasured generators at the declared unit weight.
- Freeze the resulting constants before any held-out proof. If the new evidence contract makes a
  weight unnecessary, remove the ordering degree of freedom rather than fitting it.

**Acceptance bars**

- Every weight has a fold table and a reason tied to marginal case/member coverage; no weight is
  selected on botsv2 or a proof corpus.
- All A0-A4 structural bars and build-family covered/reachable supersets hold. Only then run the
  zero-knowledge proofs once and report both physical reachability and product candidacy separately.

## Claims deliberately not made

- No proposed slice is live-proven by this document; all are code-and-receipt diagnoses with blind
  acceptance properties for later implementation dispatches.
- The exact held-out 3/35 and 1/12 ratios were not independently regenerated because the two stored
  standard scorer logs contain schema errors. The raw rank composition and Cerber all-zero store
  absence were independently verified.
- botsv2's untuned ceiling is not claimed fixable without localisation work and, where required,
  the operator-owned Splunk setup. Conversely, its exact-join, candidacy, duplicate, and case-order
  defects are not excused by that ceiling.
- No threshold, generator weight, case weight, read cap, or model-seat change is recommended from
  these receipts.
