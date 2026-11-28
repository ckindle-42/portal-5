# Hunt open problem — root-cause diagnosis and recovery order (2026-11-28)

## Scope and evidence

This is a code-and-stored-receipt diagnosis. No hunt, live Splunk search, proof index, or new
unit test was run, and no constant was fitted. The three receipt roots below are abbreviated as
`BASE`, `MID`, and `HEAD`:

- `BASE`: `/Users/chris/projects/portal-5/coding_task/scratch/hunt-live-accept.h7cLlMI0/`
  (botsv2 references are under `rerun-0a70ce184/botsv2/`).
- `MID`: `/Users/chris/projects/portal-5/coding_task/scratch/hunt-plan-run.WjCXdQ1k/`.
- `HEAD`: `/Users/chris/projects/portal-5/coding_task/scratch/hunt-design-proof.unhV8ig8/`.

The governing design remains `ORCACYBER_HUNT_PLAN.md`: source-localised reads feed episodes and
signals; signals feed cases; cases are ranked before the judge. The acceptance floors are those in
`PLAN_STATUS_20261128.md` §4. No product code is changed here: the receipts show three interacting
regressions plus a pre-existing case-design defect, so a single purportedly corrective patch would
not be an unambiguous recovery.

## Executive diagnosis

1. **The ceiling and the product measure different things.** `reached/keyed` says that an artefact
   occurs in a read store; it does not say that any generator emitted a notable naming it. At HEAD,
   generic keying and spine extraction increased store credit without supplying a store-to-signal
   contract. The one remaining artefact-covering notable in `MID` was an osquery-warning misfit at
   rank 59. `23af48855` re-mined those nine lines, removed that misfit candidate, and no other
   generator replaced it. Hence `0/6` at **all**, not merely at @50.
2. **The alert/zero-row failure is request starvation, not alert recognition.** N3 replaced four
   cached index-wide localisation aggregates with 65 per-source aggregates and also expanded the
   anchored event-read plan. Behaviours entered notables with all 2,000 requests spent. Every HEAD
   alert read and all 282 notables-stage ledger reads were therefore refused. This is why two
   structurally valid alert cards produced `existed=0` in 0.002 seconds.
3. **N3 fixed the right correctness defect with the wrong query shape.** Source-scoped localisation
   is mandatory, but dropping the shared cache multiplied both localisation and downstream reads.
   The right shape is a cached aggregate grouped by **sourcetype, host, and time**, sliced per
   source, with per-source fallback only for declared censoring/name failures. Read planning must
   jointly price requests and wall seconds and reserve downstream evidence requests.
4. **Case ranking rewards ambient breadth rather than attack evidence.** Shared values union every
   episode into large components; episode-only components are eligible; the anchor and score reward
   high within-source share and source count; ubiquitous entities and component size are not
   penalised. The judge cannot repair this because cases are sorted before judging. On botsv2, zero
   usable inventory flows removes the intended cross-source transition evidence and leaves these
   ambient chains dominant.
5. **The Santos case/AUC problem is not wholly new.** Its top ten cases already had zero keyed
   evidence in `BASE`, and its judge AUC was already inverted there. HEAD made the case population
   larger, but did not create the underlying ranking defect.

## 1. Why reachable/keyed evidence became zero recall, zero alerts, and zero rows

### 1.1 Store credit is not generator candidacy

The scoreboard's stated rule credits a key from events, behaviours, misfits, ledger values, spine,
or a complete inventory list (`HEAD/score.log:89-95`). It does not require a notable candidate.
Conversely, line/entity recall requires the key in a notable (`HEAD/score.log:6-8`). The receipt
therefore reports, consistently, seven keyed keys but `covering any artefact 0`
(`HEAD/score.log:3,89-95`).

The code explains why the new credit can rise without a product improvement:

- `_generic_keyed_rows` writes every still-unclaimed raw line using a generic action/shape and a
  host/source actor (`notables/behaviours.py:1444-1486`).
- The spine independently scans raw events for entity-shaped tokens (`notables/spine.py:352-394`).
- The standard generators are called with the aggregated `behaviours` table, not with a raw-event
  or episode-signal feed (`notables/run.py:737-750`). Cases are assembled later; they do not
  retroactively create the missing generator attribution.

Thus `keyed=yes` currently means "stored and potentially visible to the ceiling", not "eligible to
be surfaced". C0 needs a third state, or an explicit generator-candidacy receipt, so this contract
cannot be mistaken for recall-of-reachable success.

### 1.2 The final misfit hit was removed by re-mining

`MID/score.log:21,56,68-78` has one loose hit: `misfit@59` on the file-encryption step. The stored
notables place it on `botsv2:osquery_warning`. At HEAD:

- the osquery-warning behaviour receipt says nine events were re-mined and its out-of-structure
  count fell to zero;
- that source has five notables, none from `misfit`; in `MID` it had six, including misfit ranks 59
  and 129;
- `HEAD/score.log:3,68-78` has zero covering notables at every cut.

The mechanism is in `_key_source`: `newly_claimed` is added to `claimed` before `collect_misfits`
(`behaviours.py:1560-1604`). Re-mining is allowed to remove the raw misfit candidate, but no
corresponding episode/novelty candidate is guaranteed to replace it. This is a generator-attribution
regression, not evidence that re-mining parsed the wrong values. It also means `23af48855`, not only
rank truncation, explains the change from `MID` 1/6-all to HEAD 0/6-all.

N4 had already damaged the head: default weights in `BASE` were deviation 26, misfit 6,
similarity 31; `MID` used 4/1/3 and HEAD 3/1/5, with peer-rare and alerts at unit weight. `MID`
was already 0/6 @50. N4 is therefore a contributor to the @50 collapse, but it does not explain
the loss of the rank-59 hit by itself.

### 1.3 Alerts never got a Splunk read

The direct evidence is unambiguous:

- `BASE` entered notables with 1,633 requests spent, read 16,131 rows, and produced three alerts.
- `MID` and `HEAD` entered notables with **2,000 requests spent**. Their alert receipts contain 16
  `request_budget_exhausted` notes and zero events read.
- The HEAD notables ledger has 282 rows, every one refused for `request_budget_exhausted`; its cost
  line consequently reports `282 searches / 0 rows` (`HEAD/score.log:120`).

`_alert_rows` does schedule both alert cards and `read_windows` does attempt their windows
(`notables/generators.py:200-268`). Card discovery and structural recognition succeeded; downstream
execution was simply refused. Restarting a stage clock resets `started` and `exhausted`, not the
shared request counter (`executor.py:299-308`), so the notables stage cannot recover from the cap.

## 2. Why localisation caused the search/time blowup and 25 unfinished sources

A read-only census of the stored behaviour ledgers gives the mechanism:

| measure | `BASE` | `MID` | `HEAD` |
|---|---:|---:|---:|
| cached index-wide localise queries | 4 | 0 | 0 |
| per-source indexed localise queries | 0 | 65 | 65 |
| behaviour event reads | 844 | 1,263 | 1,250 |
| event reads refused for request cap | 0 | 506 | 420 |
| host-mismatch refusals | 273 | 19 | 19 |
| behaviour searches / seconds | 1,269 / 430.7 | 1,889 / 585.6 | 1,802 / 683.1 |
| notables-stage rows | 16,131 | 0 | 0 |

`73d4cf815` correctly removed the cross-source host/time error (273 mismatches became 19), but it
also removed `ScanCache` and issued one aggregate per wide source. Each source can then contribute
its own peak windows, expanding the per-file read fanout as well as adding 61 localisation queries.
The 25 unfinished sources are the declared residue of those exhausted reads, not a mystery parser
failure (`behaviours.py:1911-1940,2038-2078`).

The wall planner in `23af48855` did not bind the work: HEAD recorded **78 kept / 0 trimmed**, a
31.875-second plan, and 683.088 seconds for the behaviours stage. Its estimator caps file count at
eight and uses fixed window/row estimates (`behaviours.py:1709-1732`), while the real reader can
cover 32 files, paginate, and issue many windows per source. It also excludes the already-spent
inventory cost and subsequent spine work. For example, HEAD read 119,133 rows for one traffic
source and spent roughly 300 ledger queries there. A total divided by concurrency is not a safe
per-source deadline when the underlying request count is unmodelled.

### Required redesign, not another budget increase

1. **Batch without losing source scope.** Restore one cached rung-2 aggregate per `(index, width)`,
   but query `by sourcetype host _time`, then filter each row by exact indexed sourcetype and the
   source's own `[first,last]` before selecting that source's peaks. Apply the same grouping to
   accelerated summaries. If a batch is censored, a source is absent, or its tsidx/search name is
   ambiguous, declare that and use a bounded per-source fallback. Never return another source's
   buckets and never silently treat an absent row group as no activity.
2. **Plan actual read items jointly.** Price localise batches, density probes, file/window reads,
   pagination, inventory, and relate in both requests and seconds. Schedule source batches
   incrementally instead of submitting every future at once. Measure actual costs back into the
   remaining plan, and trim declared low-value work before the reserve is touched.
3. **Reserve downstream evidence.** Keep the plan's request/row ceilings unchanged and reserve at
   least the required downstream share for alerts, source-window verification, and relate. Alert
   streams are small, structurally known evidence sources and must not be starved by discovery.
   Exhaustion remains censored and non-fatal; it must not be converted into apparent zero evidence.

## 3. Why cases bury real attacks beneath noise

### 3.1 Assembly and score create ambient mega-cases

`build_cases` loads every spine episode, unions units sharing an entity key, and only then applies
case eligibility (`relate.py:758-875,1076-1135,1297-1324`). The neighbour links deliberately built
in `spine.py` are not used by this union. Two details are decisive:

- two sources are sufficient evidence even when the component contains only episodes and no signal
  (`relate.py:1212-1223`);
- the anchor is the maximum within-source share/event measure, and the score adds source count,
  generator count, maximum share, and temporal coherence without an ambient-entity or component-size
  penalty (`relate.py:1138-1148,1224-1248`).

That is exactly backwards for common hosts, users, addresses, and placeholder-like values: they
connect more sources and dominate their samples, so they score higher by being less distinctive.
`HEAD/cases.json` confirms the shape: 80 of the first 100 botsv2 cases are signal-free; the first
true case has 60 episode members and no signal. The scoreboard places it at rank 250 with 250
noise-only cases above it (`HEAD/score.log:97-112`).

Santos shows that adding signals does not guarantee purity: its leading HEAD case has 165 members
and 92 signal units but zero keyed evidence rows; all top ten have purity zero
(`HEAD/score.log:273-286`). The case sort at `relate.py:1323` precedes judging, and the plan gives
the judge ordering-only scope, so judge AUC cannot be the cause of this order.

### 3.2 `flows=0` removes the useful cross-source edges

HEAD inventory produced only 13 complete lists and 21 values; its flow skips are 14 single-source
and five non-entity, leaving zero admitted flows. `MID`, with 24 complete lists and 54 values,
produced nine. Flow admission requires a usable entity key, timestamps, steps, and role/source
transition (`relate.py:699-755,1038-1073`). The HEAD zero is therefore a consequence of inventory
coverage plus those structural guards, not a case-ranking weight. It removes precisely the
cross-source transitions that should compete with ambient shared-entity chains.

### Required case correction

- Make case candidacy signal-led: a head case needs a verified notable/alert, an admitted flow, or
  an episode-neighbour transition with two independent evidence pieces. Episode-only ambient
  components may remain diagnostic output, not outrank signal-bearing cases.
- Use the spine's actual host/time neighbour links for ingress-to-execution adjacency. Shared values
  must carry cross-source/host distinctiveness; ubiquitous values cannot be case amplifiers.
- Rank anchor evidence and member verification before source/member breadth; report case size,
  signal-free status, entity prevalence, and keyed purity beside score. Do not tune these weights on
  botsv2 or proof labels.
- Treat Santos as a pre-existing case-design failure, not a new judge regression: `BASE` already
  had ten zero-purity leaders and AUC 0.5; HEAD has the same purity failure and AUC 0.475.

## 4. Ordered recovery plan (revert first, redesign second)

### R0 — Freeze measurement and restore the known-good runtime

1. Keep all proof indexes untouched and freeze every weight/constant. Preserve the three receipt
   roots; do not resume a partial HEAD store as though it were complete.
2. Restore the last live-green 2026-11-25 runtime as one control. At minimum, roll back N3's
   per-source fanout (`73d4cf815`), N4's measured-weight delivery (`d41efa4dc`), and HEAD's wall
   planner/priority and re-mine/generic-keying behaviour changes (`23af48855`). Keep the reached /
   keyed scoreboard instrumentation as measurement only. N2 can be retained only as an isolated
   candidate after the control is green, not assumed innocent by inspection.
3. Run botsv2 plus all three families with identical inputs and knowledge folds. The recovery claim
   is strictly live: the 2026-11-25 floor (8/20 keys and the stated family floors), alerts >=3,
   non-empty notables reads, and EXIT 0. The morning `0a70ce184` run is only a 5/20 fallback control;
   it is not proof that the 8/20 floor has been restored.

### R1 — Reintroduce independent fixes in dependency order

1. **N2 inventory alone.** Require non-negative accounting, at least one non-empty complete/capped
   list, no family regression, and enough request reserve that alerts still read. If it consumes
   the reserve, fix its planning rather than raising budgets.
2. **Source-scoped batched localisation plus joint planning.** Require source-derived anchors,
   host-mismatch <25%, a bounded localise-query census, no downstream request-cap refusal, and all
   sources either completed or explicitly trimmed before execution. Then grade every §4 recall
   floor. Do not accept lower host mismatch as sufficient if searches or recall regress.
3. **Parser re-mining only with a signal contract.** Preserve the raw generator attribution or emit
   an equivalent episode/novelty candidate whenever re-mining claims a line. Generic raw rows must
   not automatically become high-volume behaviour/case units. Re-score the same stored read set to
   prove candidate preservation, then run live; the HEAD osquery sequence (nine re-mined lines,
   misfit disappears, all recall disappears) must not recur.
4. **Cases before weights.** Land the signal-led assembly, entity distinctiveness, and neighbour
   transitions above. Require botsv2 case improvement and Santos purity improvement without any
   family recall-of-reachable regression. `flows=0` must be explained from inventory receipts, not
   hidden by case count.
5. **N4 only after the product is stable.** Re-evaluate marginal weights by the existing family
   LOFO folds, with no botsv2 fitting. Deliver them only if all §4 floors hold; otherwise retain
   the prior weights and record N4 as a failed acceptance experiment. Freeze N5 constants only
   after these runs.
6. **Embedding failure containment.** The Kyoushi crash is an unhandled `EmbeddingError` from
   `embedding.py:156-163` through `generate_similar` (`run.py:761-778`). After the bounded retry
   budget, mark `similar_to_known` unavailable with its reason and continue the other generators,
   relate, judge, and receipts. A degraded run cannot claim a similarity-dependent recall floor,
   but it must not lose the whole hunt. The orchestrator should separately restore the embedding
   service and rerun on a quiet host; increasing the timeout is not the first fix.

### R2 — Acceptance and one-shot proof

Run the full §4 table only after R0/R1 are green: family reachable and recall-of-reachable floors,
botsv2 >=8/20 keys and >=6/14 steps before setup, loose/strict reachable floors, alerts >=3,
non-empty notables evidence reads, case/purity bars, measured weights only if accepted, read
fractions, and EXIT 0 on every family. Declare pre-setup 12/24 blocked exactly as the plan does.
Only then freeze constants and execute N7 once against the held-out proof indexes; all earlier
proofs remain void under the plan's code-freeze rule.

## Claims deliberately not made

- No selective revert or redesign above is claimed live-proven by this document.
- N4 is a measured contributor to @50 loss, not a proven sole cause of the all-rank loss.
- Re-mining is proven to remove the last misfit candidate; its parse correctness is not graded.
- The case defects are established from code and stored output; replacement weights are not
  proposed because they require family LOFO evidence, not intuition.
