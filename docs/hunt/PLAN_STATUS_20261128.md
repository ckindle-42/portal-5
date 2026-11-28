# Plan status — where the OrcaCyber rebuild stands vs `ORCACYBER_HUNT_PLAN.md`, and the next slices

Written 2026-11-28 on `lane/hunt-plan-status` at `6bf49950b`. Method: walked the code under
`portal/modules/security/core/hunt/` for every slice; read the latest live receipts — today's
acceptance run `/Users/chris/projects/portal-5/coding_task/scratch/hunt-live-accept.h7cLlMI0/`
(families + botsv2 at `6ffe396f9`, botsv2 rerun at `0a70ce184`, botsv1 blind proof), the R2/R3
verdicts (`coding_task/REPORT_HUNT_VERDICT_{R2,R3}_*.md`), `coding_task/FINDING_HUNT_BOTSV2_ROOT.md`,
the setup receipts (`/Users/chris/projects/portal-5/coding_task/scratch/splunk_setup/`) — and probed
the lab Splunk **read-only (REST GETs only)** for the live setup state. No hunts, no writes, no
tuning, no code changes.

**The plan has not been superseded.** `REVIEWER_NOTE_OFFTREE_PROOFS.md` (133fd59bc) confirms the
plan's acceptance bars are still the standard the post-R3 proofs were graded against; it also
records that the post-R3 re-proofs live **off-tree** at `/Volumes/data01/hunt_proofs/`
(`POST_R3_PROOFS_FROM_AGY_20261125.md`) so hunter models cannot read results. Off-tree numbers are
cited below as off-tree receipts, never as committed evidence.

## 0. One-page answer

- **Built and live-proven:** S0 (instrument), S2 (spine/episodes), S3 (cases, on the families),
  S4 (detections), S7 (judge over cases), and E0–E7 receipt honesty. All four of today's runs
  exited 0 end-to-end on `--stage all` (botsv2 after the `0a70ce184` rerun), with full C0.2
  scoreboards: causes per step, promotion effect, marginal-weight folds, stratified judge AUC.
- **Built but not reaching acceptance:** S1 and S6 on the wide untuned estate. Today's botsv2
  inventory enumerated **nothing** (`fields {'pending': 132}`, `values 0`, `flows 0`, 180.0 s
  sub-budget spent on name/presence probes, receipt `searches: -20` — negative), and
  `keys_reachable` **fell to 5/20** against the stored 8/20 baseline (`FINDING_HUNT_BOTSV2_ROOT.md`
  §9) and the off-tree 8/20 live receipt of 2026-11-25. A sibling lane
  (`BRIEF_HUNT_BOTSV2_CEILING_DROP_20261128.md`, in the live checkout) is on the drop.
- **S5 is built but inert in practice:** every run today merged on `weights_source: default`;
  the measured marginal never reached an acceptance run (plan §5 Step 3 item 4 fails as run config).
- **Splunk setup Stages 1–4 landed on the three families and are verified live today** (GETs:
  six CIM models `acceleration=1` over `-10y`, `cim_*_indexes` macros naming the hunt-bed indexes
  and excluding `botsv2`, three `_v2` indexes present, index-time entity fields answering `tstats`
  in today's family inventories). **botsv2 is the designated untuned control and cannot be tuned
  from disk** (no raw corpus; runbook §7) — so the plan's S6 post-setup bar (12/24) and S1 Tier B
  stay blocked on operator decision 4 of `SPLUNK_REALISM_AND_SETUP.md` §8.
- **The proof discipline broke:** today's botsv1 blind proof (05:26) ran *before* `0a70ce184`
  (05:35) and `6bf49950b` (07:11) landed, and the off-tree wheeler/cloudobs proofs (11-25) predate
  six more hunt commits. Plan Step 4 says any change after seeing the numbers voids the proof —
  **all held-out proofs to date are void and must be redone once, at the very end, after a
  constants freeze.**
- **Today's two symptom fixes are plan-consistent and should be kept** (§5), but they complete
  receipt-honesty properties (E0, S1 name probe); they do not close the two root gaps they mask:
  wall-time-aware read planning (E4's R3 finding) and the inventory probe budget on wide estates.

## 1. Slice-by-slice status

Status vocabulary: **met** / **falls short** / **blocked-on-setup** / **not started**, graded on
the *latest live receipt* (today's run unless noted), not on unit tests. "Off-tree" cites
`/Volumes/data01/hunt_proofs/POST_R3_PROOFS_FROM_AGY_20261125.md`.

### S0–S7 (the plan's §4 work breakdown)

| slice | plan acceptance (abridged) | implemented (file:line) | last live receipt | status |
|---|---|---|---|---|
| **S0** instrument | stored baseline reproduces; promoted raw row can't lift strict/case recall; one stage order both entry points; `spl_backend` drops previews | `notables/scoreboard.py:1955` (`_case_recall`), `:2280` (`_promotion_effect`), C0 causes block; `notables/run.py:116-120` (`ledger.jsonl`); `product_jobs.py:437-448` (relate before judge); `siem/spl_backend.py:160` (preview drop); `relate.py:1203,1271,1505` (`unjudged`) | R2 russell §0: stored control reproduces exactly (15/22, 14/15). Today: full C0.2 block printed for 4 families (causes, promotion effect, marginal folds, cost, honesty). **Stain:** botsv2 inventory receipt says `searches: -23 / -20` — a negative count is not truthful measurement | **met** (fix the negative receipt under N2) |
| **S1** enumeration | Tier A: complete list on botsv2 KV/`stream:http` **or** AIT `eve.json.src_ip`; `values>0`, `status: complete`, `first_seen_replaced>0`, `events_scanned` recorded; `unavailable` never `empty`. Tier B: wide source ≤5 s (needs Stage 3/4) | `notables/inventory.py:22` (`LIST_MAX` 5000), `:516-560` (`_Prober.source` name probe; observed search names first since `6bf49950b`), `:640` (mechanism choice), `:833` (capped), `:854-878` (`mechanism`/`name_used`/`events_scanned` receipt), `:973,:1092` (`unavailable:*`), `:1799` (`apply_inventory`), `run.py:618` (wiring) | **Families today:** 39/38/35 complete lists (kyoushi/santos/russell), values 21,157/16,204/29,054, mechanisms `{accelerated 5, tstats 24-27, stats 8-11}`; santos `suricata src_ip` complete via `tstats` in 0.46 s; kyoushi `first_seen_replaced 8`; capped lists carry values (1/2/5). **botsv2 today:** `fields {'pending': 132}`, `values 0`, `probe_queries 116`, `probe_failures` = `name:search:censored`, `query_bound`, `inventory_budget_exhausted`×12 — the 180 s sub-budget (`3c041c4fa`) is eaten by probes on a 104-source estate; `two_names 2` (the WinEventLog trap is detected). R2 botsv2 had 32 complete lists; r4_solo (stored) had `inventory: 2` keys in the ceiling | Tier A on families: **met** (via accelerated/tstats routes, beyond the plan's `stats` route). Tier A on botsv2: **falls short** (regressed to zero lists vs R2/r4_solo). Tier B: **blocked-on-setup** (needs a tuned *wide* index; none exists — §3) |
| **S2** spine/episodes | carrier entity has an episode containing the labelled line; adjacent-source episodes linked ≤4 h; `read_mode: whole\|anchored\|sampled` per source | `notables/spine.py:32-36` (cadence constants), `:438` (`segments`), episode/neighbour builder; `notables/sample.py:140,201` (`read_mode`, whole tier), `:226` (`localise_query`) | Today botsv2: spine `events=199,827 entities=12,521 episodes=71,962 links=121,717 without_entity=0`; `read_mode {'anchored': 93, 'whole': 14}`. R3 kyoushi E2 store clause 8,867 ≥ 1,700 PASS. Family reachable recovered post-R3 (off-tree 11-25: kyoushi 11/12 "0 lost steps"; today: 11/12, 13/20, 15/21) | **met** on families; built on botsv2 (coverage bounded by S1/S6, see there) |
| **S3** flows/cases/promotion | ≥1 top-50 case per scenario containing a B/P member; every case ≥2 evidence pieces; `coverage_complete` reported, uncapped fraction >0; promotion can't add unjudged rows to judged-only views | `notables/relate.py:54` (`CASE_MIN_EVIDENCE=2`), `:660` (`_union`), `:1034-1113` (entity/flow unions), `:1203,1271` (`unjudged`), `:1293` (judged-only), `:1356` (violations receipt); `scoreboard.py:1955` (case recall) | Today families: cases 326/298/188, case members top50 **3/12 (kyoushi), 9/22 (russell), 11/21 (santos)**, scenario covered **yes** on all three, violations 0, `unjudged_lifted 0`, uncapped 0.82-0.89, `coverage_complete False` (reported). Today botsv2 (rerun): cases 1,836, **case recall 0/4**, flows **0** (S1 starvation), unjudged cases 155, violations 0 | **met** on families; **falls short** on botsv2 (plan Step 3 bar 3 wants ≥3/4; 0/4 is part consequence of the blocked ceiling, part the flows=0 product gap) |
| **S4** estate detections | `alerts existed > 0` on botsv2 and russell; alert-shaped cards read as detection streams; no alert notable without an entity | `notables/cards.py:36-37` (`ALERT_EVENT_TYPE`, `FAST_ALERT`), `:196-216` (`is_alert_line`/`is_alert_event`/share); `generators.py` alerts signal reports `existed` | Today: botsv2 `alerts existed=3` (ess_content_importer 31 ev, pan:threat 2 ev), kyoushi 27, santos 79, russell 22 — all >0; `pan:threat` skipped for behaviours as `kind:alert` but read by the alerts signal (R3 E5 PASS) | **met** |
| **S5** marginal weights | weights from re-merge, not a global denominator; fold table; @51-hit ⇒ `marginal@50=0, @100>0`; `existed==0` keeps unit weight; delivered via `PORTAL_HUNT_MERGE_WEIGHTS` | `notables/merge.py:19` (`UNMEASURED_WEIGHT`), `:41-69` (`marginal_weights`, mean re-merge marginal); scoreboard `--weights`/`--weights-out`; `coding_task/RUN_HUNT_REDESIGN.sh:43-50` (`HUNT_WEIGHTS_FROM` delivery) | Today: fold table printed per family (e.g. kyoushi `deviation marginal 4/4 used 26`, `similar_to_known 1/1 used 31`) — **but all four runs merged `weights_source: default`**; measured weights were never handed to an acceptance run (R2 botsv2 D7 "not met"; unchanged) | implementation **met**; acceptance **falls short** (run config — plan Step 3 item 4 "every weight is a measured marginal" fails today) |
| **S6** localise-then-read | *now:* no family regression, read fraction per source, botsv2 ceiling **holds at 8/24** with per-key cause, `events_scanned` on every read. *after setup:* `keys_reachable ≥12/24`, `steps_reachable ≥10/14` | `notables/sample.py:226` (rung-2 `localise_query`), `:280-373,487` (rung-1 `summariesonly` probes + `accel_window`), `:214` (`coverage_label`: scan vs empty), `:201` (whole-read tier); `executor.py:106` (`plan_within_requests` with cost, `36744e084`/`aec16e81f` density-probe pricing) | Today families: localisation `{accelerated 6-9, accelerated_partial 1-2, indexed ≤1}` — **rung 1 fires live**; read_fraction 0.42/0.27/0.28; no recall-of-reachable regression (11/11, 12/13, 11/15). Today botsv2: rung 2 `indexed` on 65 per-source entries (correct for the control); per-key causes printed (`censored 10, covered 1, instrument 1, not_surfaced 1, unreached 1`); **`keys_reachable 5/20` — below the 8/20 "holds" bar** (stored r4_solo 8/20; off-tree 11-25 live 8/20 "new record"); ledger shows the budget still deciding reads (`request_budget_exhausted 17`, `host_mismatch 273`) | families **met**; botsv2 "ceiling holds" **falls short** (the drop is the sibling lane's subject); botsv2 12/24 **blocked-on-setup** |
| **S7** judge over cases | deterministic verification first; unverified anchor reported; judged-only excludes unjudged; no case dropped by model answer; `p_yes` orders only | `notables/judge_notables.py:49` (`CASE_QUESTION`), `:533` (`verify_case` anchor-decides), `:35-38` (case cache/limits); `notables/rerank.py` `--cases`; `relate.py:1293` | R2 botsv2 C: 5,731/5,747 cases verified, judged-only view dropped 957 members. Today: stratified judge metrics everywhere (E7); judge ordering doesn't reorder (`ranking.order merged_file_order`, FINDING §5 item 5); judge budget truncation declared (`model_budget_exhausted`: botsv2 540 unjudged notables; unjudged cases 98/154/50/155). Open: santos judge AUC inverted (all 0.5, pooled 0.485, yes-rate bad 0.288 < good 0.398) — the reviewer note's known open item | **met** (properties hold); judge-budget coverage and the santos AUC inversion are open findings, not acceptance failures |

### D0–D10 (R2 sub-slices, `ORCACYBER_DEEP_DIVE_2.md` §5) — current state

| slice | R2 verdict (11-21) | current state (latest receipt) |
|---|---|---|
| D0 measurement truth | pass | **met** — E6 index map + `evidence_absent` live today (russell `crack_passwords 49/49` excluded, denominator 21; santos denominator 20) |
| D1 per-file reads | partial (winhostmon 1/9 files, 150 refusals) | **largely met** via E1/E2 + `652ef9871` streaming head reads; residual: rung-2 localise is index-wide, so `host_mismatch` refusals persist (today: 243/189/251/273 per run; `FINDING_HUNT_BOTSV2_ROOT.md` §8, reported-not-fixed) |
| D2 one vocabulary | pass (and seeded the E5 crash) | **met** — status vocabulary live (`complete/capped/parse_only/pending/unavailable:*`); crash fixed by E5 |
| D3 capped lists | not exercised on botsv2 | **met on families** (capped 1/2/5 with values>0, `SLICE_D3_CAPPED_LISTS.md`); still unexercised on botsv2 (no lists at all — S1 starvation) |
| D4 numeric identities | not measurable on botsv2 | unchanged — no botsv2 carrier; families' `auid` now index-time (D6), not re-graded since R2 |
| D5 rung 1 fires | pass as no-op (untuned control) | **met** — fires for real on tuned families (`accelerated`/`accelerated_partial` with non-null `accel_window`, R3 kyoushi E0/E3 PASS; today's localisation receipts); botsv2 correctly `indexed` (control probes 0 rows, live GET today confirms botsv2 is outside every `cim_*_indexes` macro) |
| D6 setup | out of scope (operator) | **met** — runbook Stages 1–5 landed 11-20/21 (`d6_*` receipts); see §3 |
| D7 merge consumes marginal | not met | **still not met in practice** — `merge.py:41` exists; today `weights_source: default` on all four runs (= S5 row) |
| D8 verified promotion | pass | **met** — `unjudged_lifted 0` in every receipt since R2; today lifted 9–12 per run, judged-only honored |
| D9 flows | not asserted on botsv2 | **met on families** (flows 64/56/64 today with `flow_skips` accounting, `SLICE_D9_FLOWS.md`); **0 flows on botsv2** — no inventory lists to flow from (S1 starvation) |
| D10 causes/honesty | pass | **met** — C0 causes + honesty block on all four runs today |

### E0–E7 (R3 sub-slices, `ORCACYBER_DEEP_DIVE_3.md` §6) — current state

R3 (11-21) graded 7/8 PASS with **E2 FAIL** (kyoushi reachable 7/12 vs ≥11/12; santos 9/20 vs
≥12/20; russell 11/21 vs ≥15/21). E2 was then fixed by the template-parse lane (`701559450`,
`332992311`) and the sentinel-anchor/wave-3 fixes (`95d4677a7`, `c389b9b5f`); the off-tree solo
re-proofs (11-25) passed all three families, and **today's committed-tree receipts agree**:

| slice | today's state |
|---|---|
| E0 receipt honesty | **met** — every zero-row/refused read carries a reason (rerun ledger: `censored 304, host_mismatch 273, request_budget_exhausted 17, query_bound 1`, 0 silent). Stain: the negative inventory `searches` receipt (S0 row) |
| E1 per-file time range | **met** (R3 PASS on botsv2 + families; exact against live `tstats`) |
| E2 file-driven placement | **met on families** — reachable recovered to control parity: kyoushi 11/12, santos 13/20, russell 15/21 today (R3 required ≥11/12, ≥12/20, ≥15/21) |
| E3 per-source localisation | **met** — botsv2 65 per-source entries `{indexed: 65}`; families `{accelerated 6-9, accelerated_partial 1-2}` |
| E4 budget scope / planned ceiling | **partly met** — every stage now starts its own clock (`run.py:562`, `__main__.py:416`, `relate.py:1582`); today `notables clock remaining_s 720.0` on all runs and all four `--stage all` runs reached the end (botsv2 only after `0a70ce184` converted the crash into censored reads). **Root gap open:** nothing plans against wall time or reserves requests for evidence (realism §7.4 "reserve ≥50 %"); the first botsv2 run today still died on `request_budget_exhausted` inside behaviours |
| E5 notables contract | **met** — all five generators complete on all four runs; no `SimilarityError`; `skipped_sources {}` on families |
| E6 estate-map reader | **met** — ledger estate map + `evidence_absent` live (D0 row) |
| E7 judge measurement | **met** — `auc_pooled`, `auc_by_generator`, `similar_to_known` yes-rate printed on all four runs; santos inversion remains an open finding |

## 2. The R2 "falls short" items — where each stands

1. **D1 head/window placement** (179a703b4 russell, 16249255e santos): the E1/E2 rebuild plus
   template-parse generalisation closed the graded gap — today all three families are at or above
   control reachable (11/12, 13/20, 15/21) with ROR 11/11, 12/13, 11/15. **Residual open:** the
   rung-2 localisation aggregate is still index-wide (`sample.py:226` `by host _time span=` shared
   across sources), so anchored reads land on the estate's busiest hours and 189–273 reads per run
   are declined `host_mismatch` (today's ledgers; `FINDING_HUNT_BOTSV2_ROOT.md` §8 names
   source-route scoping as the candidate). Not fixed — slice N3 below.
2. **D0×D1 index map** (179a703b4): **closed.** E6's estate-map reader shipped; today's
   scoreboards read the ledger map and compute `evidence_absent` (russell `crack_passwords 49/49`,
   santos `crack_passwords 44/44`), adjusting denominators to 21/20 as designed.
3. **D5 rung-1 guard** (179a703b4/16249255e): **closed.** `SLICE_D5_RUNG1.md` + E3: rung 1 fires
   only when `summary.complete=1` and the summary window covers the card span; receipts carry
   `accel_window` (0 null-window accelerated receipts, R3 kyoushi E0); out-of-window reads are
   labelled `scan`, never `empty` (`sample.py:214`). Live today on all three tuned families;
   botsv2 stays `indexed` by design, and today's GET confirms the CIM allowlist excludes it.
4. **S3 cases on botsv2** (aa59206ad): **open, two causes.** The case layer itself works
   (families: scenario covered yes, violations 0, judged-only clean). On botsv2 case recall is
   0/4 top50 — (a) consequence of the reachability ceiling (nothing read ⇒ nothing to case), which
   is blocked-on-setup plus the 8/20→5/20 drop under investigation; (b) product-side, `flows 0`
   because the inventory enumerated no lists (S1 starvation, slice N2).
5. **S1 wiring on botsv2** (aa59206ad): **open.** The wiring exists and works on families
   (`apply_inventory` at `run.py:618`; candidates 27/8/25, `first_seen_replaced 8` on kyoushi,
   flows 64/56/64). On botsv2 the notables-stage inventory receipt is
   `first_seen_replaced=0 candidates=0 values=0` — not a wiring failure but probe-budget starvation
   of the behaviours-stage inventory on a 104-source estate. `6bf49950b` (observed-name-first raw
   probes) attacks the most expensive failure mode; **live-unproven** (committed after today's last
   run).

## 3. Splunk setup state vs plan §4.1, and the open operator decisions

Setup state, from the runbook receipts (`/Users/chris/projects/portal-5/coding_task/scratch/splunk_setup/`,
11-20/21) **and live read-only GETs today** (stage numbering as in `SPLUNK_REALISM_AND_SETUP.md` §5;
the runbook's own stage numbers differ):

| realism §5 stage | landed? | evidence |
|---|---|---|
| 1 — sourcetype reindex (`_v2`) | **yes, families only** | `stage2_*.log`, `d6_*.log` (11-20/21); GET today: `hb_kyoushi_s1_v2`, `hb_ait_santos_v2`, `hb_ait_russellmitchell_v2` exist (plus `hb_lmd_2023_v2`). **botsv2 cannot land**: pre-indexed buckets, no raw corpus on disk (runbook §1, §7) |
| 2 — TAs / CIM bindings | **yes** | `stage1_apply.json`, `stage5_reapply.json` (7 TAs enabled); GET today: `cim_Web_indexes` resolves to the hunt-bed allowlist (three `_v2` + the extended corpora, ~70 names incl. `hb_ait_fox`…`hb_lab_*`), **`botsv2` absent** — the control probe property holds |
| 3 — acceleration | **yes** | `stage3_apply.json`; GET today: `Authentication, Endpoint, Intrusion_Detection, Network_Resolution, Network_Traffic, Web` all `acceleration=1`, `earliest=-10y`, `cron=*/10`, `max_concurrent=1`; `Change` not accelerated (by design — its volume is botsv2's `winregistry`). Product-side confirmation: today's family localisation is `accelerated` and family inventories answer entity fields via `tstats` in <1 s |
| 4 — index-time entity fields | **yes, families** | `WRITE_META` transforms (runbook Stage 1) + the `_v2` rebuild (d6, 11-21); live proof today: santos `suricata src_ip` complete list with `mechanism: tstats` (0.46 s) — a search-time-only field could not do that |
| 6 (runbook Stage 4) — collect summaries | **yes** | `stage4_summary.json`; `stage5_verify.json` `summary_index:*` rows OK (8–14 rows per index) |
| 5 — verification pass | **stale** | `stage5_verify.json` 14/14 OK at 11-21 01:12 — **predates** the d6 re-ships (03:30–03:41) and the macro extension (`70307d263`, 11-22); the per-index rows (`entity_indexed`, `vhost_indexed`, `user_clean`, `auid_indexed`) are not in the stored receipt. Re-run `verify --index <each> --accelerate` (orchestrator) |

Against plan §4.1's blocked list: **S6 rung 1 is unblocked and firing** (families); **S1 Tier B and
the botsv2 12/24 acceptance remain blocked**, because the only wide index is the designated untuned
control and tuning it needs a BOTS-archive re-ingest that does not exist on disk.

Operator decisions (`SPLUNK_REALISM_AND_SETUP.md` §8) still open, with the plan's recommendation:

1. **Reindex to normalise sourcetypes** — *decided and executed* for the families. Open only for
   botsv2, and only if decision 4 flips (needs the BOTS archive re-ingested; runbook §7).
2. **Index-time entity extraction** — *decided and executed* for the families (`WRITE_META` + `_v2`).
   Same botsv2 caveat as 1.
3. **Acceleration scope and window** — *decided and executed*: six models, `-10y`, serial builds,
   `Change` excluded. Nothing open.
4. **Keep one untuned degradation control?** — **OPEN as the forward decision.** Today botsv2 is
   the control (runbook §1, structural: the CIM allowlist excludes it). The plan/runbook
   recommendation: keep botsv2 untuned **until S1 Tier B is proven on a tuned index, then mirror** —
   and Tier B is *not* proven, because no tuned index is wide (>10 M events). `FINDING_HUNT_BOTSV2_ROOT.md`
   §6 frames the choice: end the control role (add botsv2 to the macros + accelerate six models over
   `-451d`, ≈19 M events, ~10 min, after a from-raw re-ingest) **or** keep 8/20 (now 5/20) as the
   declared pre-setup target. Until this is answered, plan Step 3 bar 2 is unreachable *by
   construction*, exactly as the plan itself says.
5. **Which deployment is the pass bar?** — **OPEN, and this is the gap today's run exposed:** the
   11-28 acceptance used the no-regression runbook (`docs/findings/HUNT_LIVE_ACCEPTANCE_RUNBOOK_20261128.md`),
   whose botsv2 criteria are all D1/D3 regression checks; the plan's §5 Step 3 bars (coverage,
   cases, honesty) were not graded. The plan's recommendation is Step 3 bars 1–4 with item 2
   conditional on setup; §4 below proposes the concrete replacement bars.

## 4. Ordered next slices to the plan's §5 live proof

Order follows plan §5 (rescore → LOFO families with frozen constants → botsv2 after setup → botsv1
proof). Step 1 (rescore) is effectively done: today's four-family scoreboard + the FINDING §9
stored rescores reproduce the instrument. Each slice is written as properties + live proof, not a
prescribed method. N1 is already dispatched (sibling lane).

- **N1 — botsv2 ceiling: restore or explain 8/20 → 5/20.** (In flight:
  `BRIEF_HUNT_BOTSV2_CEILING_DROP_20261128.md`.) *Properties:* solo `botsv2 --stage all` reaches
  `keys_reachable ≥ 8/20` with the stores that produced it named, **or** the drop is traced with
  ledger lines to instrument/setup/read-policy and declared; no budget or weight changes; no tuning
  on botsv2 keys. *Live proof:* the FINDING §10 command block; graded with the HEAD scoreboard
  against the stored r4_solo baseline (`--baseline`).
- **N2 — S1 on the wide estate: an inventory that enumerates under its declared sub-budget.**
  *Properties:* on botsv2, ≥1 `complete` or `capped` list with `values > 0` (plan Tier A carriers:
  `linux_audit.exe` or `stream:http.accept`); `unavailable:*` never reported as `empty`; probe cost
  per `(source, field)` bounded and receipted; the inventory receipt's `searches` is non-negative
  (today it is −20 — an S0 honesty defect); `6bf49950b`'s observed-name-first probing proven live
  (no `name:search:censored` full-scan probes on renamed sourcetypes); families unchanged
  (no-regression). *Live proof:* botsv2 `--stage behaviours` + `inventory.json` field-status
  census; family reruns scored against today's receipts.
- **N3 — rung-2 localisation scoped to the source (the D1/E2 residual).** *Properties:* the
  localisation aggregate that anchors reads is scoped so a source's anchored windows come from its
  own traffic; `host_mismatch` declines fall to <25 % of anchored reads on all four indexes (today
  189–273 per run); no family recall-of-reachable regression; receipts still declare every declined
  read. *Live proof:* four-family `--stage all`, ledger reason census vs today's.
- **N4 — measured marginal weights delivered into acceptance runs (S5/D7, Step 3 bar 4).**
  *Properties:* every graded run merges with `weights_source: measured` from a LOFO fold of the
  other three families (`HUNT_WEIGHTS_FROM` path already exists); `attribution@50` and
  `marginal@50` printed beside each weight; a generator with `existed==0` keeps the unit weight;
  no per-corpus weights. *Live proof:* `progress.json:stages.notables.merge.weights_source` on all
  runs + the scoreboard fold tables.
- **N5 — LOFO constants freeze (plan Step 2).** *Properties:* the constants under test — promotion
  caps (`PROMOTE_*`), episode gap multiplier (`EPISODE_GAP_MULTIPLIER`), per-list caps
  (`INVENTORY_MAX_VALUES`), set-novelty window — are chosen by leave-one-family-out over
  kyoushi/santos/russell, never on botsv2 or a proof index, and frozen in a committed receipt; any
  later change voids the proof (plan Step 4 rule). *Live proof:* the three LOFO runs with
  `--knowledge-families` per family + the fold table; the freeze receipt lists every constant with
  its LOFO value.
- **N6 — plan Step 3 wide-corpus run (botsv2), same code, no tuning.** Gated on N1–N5 and operator
  decision 4. *Bars:* the §4 bar table below, botsv2 columns. If decision 4 stays "control", item 2
  is graded as "ceiling reported with per-key cause, no regression vs 8/20" — the plan's own
  pre-setup wording — and 12/24 stays a post-mirror claim.
- **N7 — Step 4 held-out proof, redone once at the very end.** *Properties:* final frozen code, one
  shot each against `botsv1`, `hb_ait_wheeler`, `hb_cloudobs_aws` via the blind harness
  (`scripts/hunt_bed/prove_universal_blind.py`, `--allow-proof` where applicable); scored and
  reported as-is; nothing after it changes a constant. **Today's botsv1 receipt and the 11-25
  off-tree wheeler/cloudobs receipts are void** — code moved after both (`0ff46c81d`…`6bf49950b`:
  seat memory, decision reduction, stage clocks, streaming reads, both 11-28 fixes).
- **N8 — judge coverage decision (operator, small).** botsv2 left 540 notables + 155 cases unjudged
  on `model_budget_exhausted`; families left 50–154 unjudged cases. Either declare a larger judge
  budget as an explicit effort decision or accept judged-only views as the graded surface (the
  receipts already distinguish them). Also: the santos judge-AUC inversion (0.485 pooled while
  kyoushi is 0.847 and botsv2 0.886) is the reviewer note's known open item and deserves its own
  diagnosis lane.

### Acceptance bars to grade hunt by (replacing the no-regression runbook)

Floors are today's live receipts (`hunt-live-accept.h7cLlMI0`); a graded run may not fall below
its floor, and the plan's bars apply on top. All runs: `--stage all` EXIT 0, per-step causes,
`promotion_effect` reported separately, weights measured (N4), read fraction declared.

| bar | kyoushi | santos | russell | botsv2 pre-setup | botsv2 post-setup (decision 4 + mirror) |
|---|---|---|---|---|---|
| reachable steps | ≥ 11/12 | ≥ 13/20 | ≥ 15/21 | ≥ 8/20 keys, ≥ 6/14 steps (B+P 6/11) | ≥ 12/24 keys (plan; ≈12/20 on today's key denominator — state both), ≥ 10/14 steps |
| recall @50 (line) | ≥ 11/12 | ≥ 18/21 | ≥ 13/22 | strict reported, floor 1/14 | plan Step 3 |
| recall-of-reachable @50 | ≥ 11/11 | ≥ 12/13 | ≥ 11/15 | ≥ 2/5 loose, 1/5 strict | plan Step 3 |
| cases | scenario covered; members top50 ≥ 3/12 | ≥ 11/21 | ≥ 9/22 | reported; ≥ 1/4 scenarios once N1–N2 land | ≥ 3/4 scenarios with strict B/P member |
| detections | alerts existed ≥ 27 | ≥ 79 | ≥ 22 | ≥ 3 | ≥ 3 |
| honesty | 0 censored reads on graded carriers; `unjudged_lifted 0`; violations 0; no number rises when promoted rows are removed; `attribution@50`+`marginal@50` beside every weight (all columns) | | | | |
| proof sets | never touched until N7, then one shot, as-is (all columns) | | | | |

## 5. Today's two symptom fixes vs the plan

**`0a70ce184` — censor budget-exhausted reads in `read_many` instead of crashing: consistent; keep.**
The first botsv2 run died mid-behaviours with `HuntBudgetExceededError: request_budget_exhausted`
(`botsv2.run.log:353-398`), losing the whole run — the same shape as R3's E4 failure and R2's L3
("the budget — not the data — decides what the control sees"), both graded as defects. The fix
implements what E0/S0 already require for single reads at the batch level: a refused read is
*declared with a reason* (`executor.py:594-616`, `_skip_request` → `record_skipped_read`) instead
of discarding the batch and the run. It raises no budget, tunes nothing, keys no value. It is
live-proven: the rerun completed relate (1,836 cases) and judge (421 judged) and exited 0.
**Caveat:** it makes the request-budget starvation survivable, not absent — the plan-level root
(E4: price the read plan against wall time and reserve requests for evidence, realism §7.4) is
still open; N1/N3 own it.

**`6bf49950b` — probe observed search sourcetypes before the tsidx name on the raw path:
consistent; keep, prove live under N2.** This is the plan's own S1 hard requirement and realism
§6 rule 1: each path accepts only its own name, and "each wrong choice costs a full scan before
returning zero". Today's botsv2 inventory starved exactly that way — `probe_failures` are
dominated by `name:search:censored` / `query_bound` (the tsidx name `wineventlog:security` on the
raw path is a 2.15 M-event scan for 0 rows, measured at 57–68 s in realism §3), and
`FINDING_HUNT_BOTSV2_ROOT.md` §8 flagged the same ledger row. Probing the observed search-time
names first is name-probe discipline, not tuning; the commit also fixes probe accounting
(`probe_queries` counts only queries actually spent). **Unproven live** — it landed at 07:11,
after the last run; N2 is its proof. **Caveat:** it mitigates one starvation cause; the 180 s
inventory sub-budget vs a 104-source estate (probe fan-out alone was 116 queries today) is the
structural gap N2 must close, and the negative `searches` receipt predates the fix (first run
showed −23).

Neither commit should be reverted. Neither substitutes for the slices above; both are the
receipt-honesty floor the plan demands while the root causes get their own lanes.

## 6. Receipt index

- Today's live run: `/Users/chris/projects/portal-5/coding_task/scratch/hunt-live-accept.h7cLlMI0/`
  (`score.log`, `{kyoushi,santos,russell,botsv2}.run.log`, `rerun-0a70ce184/botsv2/`,
  `proof-botsv1/PROOF_RECEIPT.md`). Runbook: `docs/findings/HUNT_LIVE_ACCEPTANCE_RUNBOOK_20261128.md`
  (`6ffe396f9`).
- Verdict history: `coding_task/REPORT_HUNT_VERDICT_{R2,R3}_{kyoushi,santos,russell,botsv2}.md`;
  `coding_task/FINDING_HUNT_BOTSV2_ROOT.md` (9d5ce6386); `coding_task/FINDING_HUNT_WIDE_ESTATE_CLOCK.md`.
- Off-tree (per `docs/hunt/REVIEWER_NOTE_OFFTREE_PROOFS.md`): `/Volumes/data01/hunt_proofs/POST_R3_PROOFS_FROM_AGY_20261125.md`
  — families at control parity (11-25), botsv2 8/20 EXIT 0 (11-25), wheeler 12/20 @50 + cloudobs
  proofs. Cited as off-tree receipts only.
- Splunk setup: `/Users/chris/projects/portal-5/coding_task/scratch/splunk_setup/` (preflight,
  stage1–5 receipts, d6 rebuild logs, reindex receipts); live GETs today against
  `$LAB_SPLUNK_URL` (`/services/data/indexes`, `/services/data/models`,
  `/servicesNS/nobody/Splunk_SA_CIM/configs/conf-macros/cim_Web_indexes`,
  `configs/conf-datamodels/{Authentication,Web}`) — read-only, no writes, no searches.
