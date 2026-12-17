# Reassessment — security investigator trajectory (Grok, 2026-12-17)

Independent review. No product code was changed. Estates stay the letters in
`TRAJECTORY.md`. No ground truth was reconstructed. Line numbers are this worktree
at `ab58769aa` unless a receipt or another commit is named.

This note was drafted from the module, the hunt history, the original briefs, and
the sanitized pack before `INVESTIGATION_ROLE_ANALYSIS_20261217.md` and
`INVESTIGATION_ROLE_CHALLENGE_20261217.md` were opened. Agreement with those two
notes is at the end.

## Disposition of the current design

| Piece | Disposition | Why |
|---|---|---|
| `evidence.hunt` baseline lead ranking (`evidence.py:4621`) | **Keep** | Replaced the 442-query model census. Zero model calls in the hunt itself. |
| Citation gate, typed zeros, SPL guard, index-window resolution, derived-row decode | **Keep** | These stop false claims and false absence. Every pack receipt below passed the citation gate. |
| Hunt-lead handoff into `investigate` (`9e9af71f6`, `engine.py:2641-2658`) | **Keep** | Continuity r1: the handoff works (`TRAJECTORY.md:9`). |
| `effect_predicate` as a downgrade-only check (`engine.py:878`, `_assess` at `engine.py:2198`) | **Keep the downgrade.** **Remove** the prompt paragraphs that define two effect classes as compromise (`reader.py:458-471`). | The gate does not raise a label. The prompt still teaches the last estates. |
| Counterpart place ranking (`engine.py:1689-1737`) | **Replace** | r3 still reads the busiest shared destination. |
| Planner rounds (`reader.py:322-358`, `engine.py:2516-2598`) | **Replace** with one structural dossier and one judgement | r3 spends 4–9 model calls and still misses follow-through. |
| `second_degree = not_expanded` (`engine.py:1863-1867`) | **Change** only after the first hop is the right object | A second hop on the wrong object multiplies the miss. |
| Per-estate effect classes added 2026-12-16 | **Stop** | They did not make batch 10 or r3 follow the actor. |
| `risk_hunt.py` Sigma arm | **Keep as a lead source, not a verdict and not the default turn** | `config/portal.yaml:3006-3010` already says a normal turn must not start it. A Sigma hit is a lead into the same dossier. |
| `core/hunt/` notables pipeline and the long `investigator/` loop | **Keep the code, stop growing it** | U5 never landed. The OWUI prompt already parks the long loop. |
| Bully cousins and a compounding memory | **Do not build next** | Unmeasured on 2026-12-11, and still unmeasured. A dossier on unseen indexes comes first. |

## 1. Where progress was real, and where it slowed

**Real, 2026-11-16 through 2026-11-20.** The hunt stopped pretending a sample was the
index. `1c59a9b46` is S0 truthful measurement. The practitioner review
(`docs/hunt/PRACTITIONER_REVIEW.md:140-163`) and the plan
(`docs/hunt/ORCACYBER_HUNT_PLAN.md:18-33`) showed the loss was coverage and the unit
of evidence, not the ranker: build families were at 91–100% of what they had read,
while botsv2 was read at about 0.12%. S1–S7 landed enumeration, a spine, episodes,
flows, and a case judge (`docs/hunt/ORCACYBER_HUNT_PLAN.md` §4; commits `745475db3`,
`82250732c`, `baccfa2fc`, `bc68bb60c` among them). Botsv2 notables moved from 1 of 15
(2026-11-18) to 3 of 15 at top-50 after the merged sampler fixes
(`KNOWN_LIMITATIONS.md:595-604`). That is a real, small gain, and the plan said not
to spend the next month re-weighting it.

**Real, 2026-12-10 through 2026-12-11.** The reference investigation record
(442 queries, 353 turns, model `Qwen4-35B-A3B-oQ4e-mtp`) put the expensive repeat
on challenge sessions and the useful depth on a model that already held a key
(`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:50-83, 128-140`). The
decision the next day is still the right split: deterministic leads, typed
retrieval, at most three asks, one judgement, code gates, budgets of ≤2 model
calls, ≤15k prompt tokens and ≤10 minutes per lead
(`docs/research/DECISION_SECURITY_ARCHITECTURE_20261211.md:27-53, 227-232, 317-330`).

**Real, 2026-12-13 through 2026-12-16, then overtaken.** Casefile became the
product path: citation grounding, typed pivots, window bounds, native fallback,
Windows JSON mapped to the TA forms (`cbdeafe7a`, `ff4fac74c`, `cf083fd7a`),
server-side Sigma risk (`79fe7a63f`), and the hunt lead carried into the casefile
(`9e9af71f6`). The credential recheck on 2026-12-16/17 confirmed a stolen-account
transition on D and escalations on host-scoped scope runs for A and E, with 3
benign, 1 insufficient, 0 false positives (`TRAJECTORY.md:5`). A scope receipt in
this pack is `malicious_activity` / `confirmed`, citation gate passed, effect
`service_account_privilege_transition`, 7 model calls, 195907 prompt tokens.
Citation integrity on the pack is intact: proposed labels equal published labels,
and `citation_gate.passed` is true on every receipt opened.

**Slow, then a narrow cycle, from 2026-12-08 and again from batch 10.** December 8
was act/decide patches on one botsv2 day (`BRIEF_HUNT_GROUNDED_STEPS_20261208.md`,
`BRIEF_HUNT_FAILED_ATTEMPT_ACT_20261208.md`). U5, the brief that said the judge
was scoring a line with no dossier, never got `notables/investigate.py` (no commit
touches that path). December 16 added effect classes for service-account
transitions and unexpected role origin (`965e54e35`, `9a8be8ae4`, `0d1aec54d`,
`8b1334650`, `7759e8c10`) and reverted two hunt-lead patches the same day
(`1fed81a10`, `93b413fb9`). Batch 10 and the continuity rounds are the result
(`TRAJECTORY.md:7-10`): discovery sometimes lands, follow-through misses, no false
claims, runtime up to 39 minutes. r3 receipts at this HEAD:

| Receipt | Activity / compromise | Calls | Prompt tokens | Wall (s) | Predicate |
|---|---|---:|---:|---:|---|
| `case_A_investigate.json` | suspicious / attempted | 3 | 68954 | 283.1 | `service_account_privilege_transition` passed |
| `r3_case_A_r1.json` | suspicious / likely | 6 | 175758 | 887.7 | same effect passed; model proposed `likely` |
| `case_A_scope.json` | malicious / confirmed | 7 | 195907 | 924.4 | same effect passed |
| `case_B_investigate.json` | suspicious / attempted | 2 | 43268 | 201.8 | `credential_used_from_unexpected_origin` passed |
| `case_C2.json` (user) | suspicious / likely | 3 | 73756 | 307.6 | service-account effect passed |
| `r3_case_C_r2.json` (user) | suspicious / attempted | 4 | 111075 | 1058.4 | same effect passed; model proposed the lower label |
| `r3_case_C_r1.json` (ip) | suspicious / attempted | 4 | 136606 | 2337.1 | predicate failed |
| `r3_case_D_r1.json` | suspicious / attempted | 5 | 178675 | 827.3 | `successful_auth_or_api_with_principal` |
| `case_E.json` | suspicious / attempted | 5 | 139328 | 823.5 | `cloud_metadata_access` passed |
| `r3_case_E_r1.json` | benign / none | 9 | 287418 | 1098.8 | same effect passed; `planning_stop=no_valid_pivot` |
| `case_F.json` | insufficient / insufficient | 6 | 124127 | 729.1 | `process_create_execution` passed; activity word forces insufficient |
| `r3_case_F_r1.json` | suspicious / attempted | 6 | 106621 | 894.2 | `file_write` |

`r3_case_D_r1.json` counterpart census: the read place has `events` 61331,
`dest_sources` 5, `plumbing` false, `peak` true. A DNS place on the same census
has `dest_sources` 18 and `plumbing` true. Smaller flow places stay `read` false.
That is `_flag_places` (`engine.py:1689-1697`): plumbing is DNS, or a flow whose
fan-in is at least 3 and at least half the widest fan-in in the census. A DNS
fan-in of 18 makes a 5-source egress look like focused activity. `_rank_places`
(`engine.py:1718-1737`) then prefers any remaining place with at least 10% of
events (`_PEAK_SHARE = 0.1` at `engine.py:1342`). `TRAJECTORY.md:10` names the
same shape on C: the counterpart read was bulk activity on a shared egress, and
a consequential burst on another host ranked lower.

The December 11 budgets are not met. r3 C's IP lead took 2337 seconds, which is
the "up to 39 minutes" line in the trajectory. r3 E is 9 calls and 287418 prompt
tokens, against ≤2 calls, ≤15k tokens and ≤10 minutes. r3 planner rounds run
from 3 (C) to 8 (E).

## 2. What improved the product, and what added complexity

**Improved, with a receipt or a measured diagnosis behind it.**

- Honest coverage accounting and the estate map (November). Without it, later
  recall numbers were sampler scores (`KNOWN_LIMITATIONS.md:608`).
- Moving discovery off model-authored SPL. The reference spent 313 of 442
  questions off the intrusion's pivots (`DIAG_SECURITY_INVESTIGATION_20261210.md:83`).
  `evidence.hunt` is a fixed aggregate.
- Citation and decision gates that refuse a confirmed label the rows do not
  support (`engine.py:2140-2168`). The pack's "no false claims" line depends on
  this.
- Typed empty results and the SPL guard (`cf7586fa8` restores fail-closed quote
  reading). The December 11 defect list (a zero from an unextracted field, a
  second `| search` losing the index) is the class this guards.
- Windows JSON rendered into the forms the TAs match, so estate F is readable
  at all. F moved from `insufficient` (`case_F.json`) to `attempted`
  (`r3_case_F_r1.json`). That is an evidence-path fix. The predicate that fired
  is `file_write`, which is a weak class, and follow-through is still open.
- Lead provenance on the investigate receipt (`engine.py:2652-2658`).

**Complexity without an operational follow-through gain.**

- The effect catalogue in `engine.py` (service identity, origin class, workload
  role session, service transition) plus the matching paragraphs in
  `reader.py:458-471`. On A investigate and on B the predicate passed and the
  model still published `attempted_or_unconfirmed` (proposed equals final). The
  classes did not raise the chain into the pack.
- Planner rounds that ask the model to dispose of code-labelled groups
  (`reader.py:339-357`). r3 E used 8 rounds and stopped `no_valid_pivot` on a
  benign label while `cloud_metadata_access` had passed.
- `risk_hunt.py`, thousands of lines of Sigma compile, export, and rank, beside
  a turn that is instructed not to call it (`config/portal.yaml:3010`). Useful
  later as a lead feed. Not why an actor is followed.
- A second `hunt()` at `core/hunt/engine.py:404` and the long investigator team.
  QAT's `security-hunt` string (`live/qat/models.py:63-65`) is a rubric name, not
  a call to either function. The live caller of casefile `hunt` is
  `review_mcp.py` (`casefile_hunt`).

## 3. Could the 2026-12-17 model incident explain the analytical misses?

**Unlikely for these receipts. Not settled.**

The investigator workspace is `security-investigator`, hint
`Qwen4-35B-A3B-oQ4e-mtp`, temperature 1.0, top_p 0.95, top_k 20
(`config/portal.yaml:3012-3024`). `read_pack` calls that workspace
(`reader.py:75-79`). The blob-loss commit `9fc2a0762` re-seated Qwen3.8-27B,
kat-coder, and Nex tool metadata, and declared Gemma 4 stop tokens. `909fc05bd`
restored Nex ctx32k tool parsing. Neither commit message changes the Qwen4
investigator tag. The hunt reasoner is a different seat, Gemma 4 at temperature
0 (`config/portal.yaml:3029-3048`), and it is not the casefile reader.

The pack receipts have no model id, no weight digest, and no engine name. Cost
keys are wall, Splunk, tokens, and call counts only. So a silent fallback would
be invisible here.

What the receipts do show cuts against "the weights got worse":

- On A, B, C2, D, E (early), and F, `proposed_*` equals the published assessment.
  `_assess` did not rewrite these (`engine.py:2214-2229` only rewrites
  `confirmed`, `likely`, `none`, and the two activity extremes).
- C's user lead moved from `likely` (`case_C2.json`) to `attempted`
  (`r3_case_C_r2.json`) because the model proposed the lower label. Temperature
  1.0 makes that possible on an unchanged checkpoint. A pack change between the
  two runs would do it too. A Qwen3.8 re-seat would not, unless the call missed
  the investigator seat.
- r3 D's wrong place is a sort key in code (`engine.py:1718-1737`), present in
  the receipt as `plumbing: false` on the 61331-event place. No model chooses
  that place. `_pursue_one` reads it before planner rounds (`engine.py:2691`
  calls `_pursue_counterparts` before `_plan_rounds`).
- Batch 10's dominant failure is follow-through (`TRAJECTORY.md:7`), which is
  which rows exist, not how a model phrases a verdict.

**Evidence that would settle it.**

1. For one pre-incident and one post-incident casefile completion of the same
   frozen pack, the pipeline log line with workspace, served model id, and
   weight digest. The receipt must gain those three fields; today's cost block
   cannot answer.
2. A temperature-0 replay of the r3 C user-lead pack on the current Qwen4 tag.
   If the label still differs from `case_C2.json` at temperature 0, the pack or
   the code between the runs is the cause.
3. A negative check: those run ids did not resolve to the re-seated Qwen3.8, Nex,
   or kat-coder tags named in `9fc2a0762`.

Until those three exist, the incident stays a possible contributor to label
noise and a poor explanation of the follow-through misses.

## 4. Does the architecture use what local models can do?

**It uses them as a classifier over a code-selected packet, with a planner that
is not allowed to ask freely and is also not given the structural questions.**

What local models demonstrably did, on the reference record: hold a key and ask
for the discriminating raw rows (FTP transcript, beacon timing)
(`DECISION_SECURITY_ARCHITECTURE_20261211.md:63-71`). What they did badly: treat
a filter zero as absence, and call ordinary packs malicious
(`DECISION_SECURITY_ARCHITECTURE_20261211.md:104-158`).

The decision's response was the right use: code retrieves, the model gets at
most three typed asks, then one weighing. The current path does something else.
`plan_pivots` may request only a tool, a row id, and a key already in the pack
(`reader.py:339-357`). That is a constrained ask, which is good, and it is
repeated until the budget or an empty round (`engine.py:2539-2597`), which blows
the three-ask ceiling. `read_pack` then demands one activity word and one
compromise word, and it defines two estate-shaped classes as sufficient for
likely or confirmed (`reader.py:441-487`). Weighing alternatives is one sentence
in that prompt. The observation ledger already contains code-derived
`effect_class` values before that read (`engine.py:2689-2708`,
`reader.py:491-498`). So the model is grading a labelled packet, not forming the
hypothesis from rows alone.

`security-investigator` is a 262144-token seat at temperature 1.0. The r3 packs
are large (E at 287418 prompt tokens, with 230930 cached). The model is spending
its context re-reading a packet the ranker already narrowed, not searching.

## 5. Which limitation is being compensated for?

**Architectural and implementation limits are the current miss. Model limits are
real and already measured. Evidence limits explain some insufficient results.
The compensation that grew in December is aimed at the model and lands in the
wrong place.**

| Limit | Evidence it is real | How the tree compensates | Fit |
|---|---|---|---|
| Model under-calls or over-calls a label | A investigate and B: predicate passed, model published `attempted`. December 11: 2 of 6 ordinary packs called malicious. | Prompt text that says a class "supports likely or confirmed" (`reader.py:458-471`). Gate that will not raise (`engine.py:2220-2229`). | The gate is the right compensation for over-call. The prompt paragraphs try to compensate for under-call by defining the last estates, and the receipts show the model still under-calls. |
| Model writes bad SPL and re-derives | 127 empty searches, 11 dialect errors, 248 challenge queries (`DIAG` §cost). | Typed pivots, SPL guard, casefile instead of the open loop. | Right. Keep it. |
| Retrieval never holds the next object | DIAG casefile gap: sensor sourcetypes below the loudest-20 cut. r3 D reads the 61331-event place. | More effect predicates and more planner rounds. | Wrong compensation. The row was not fetched. A label rule cannot follow it. |
| Shared infrastructure looks like the actor | `TRAJECTORY.md:10`. `_flag_places` relative to the widest fan-in (`engine.py:1689-1697`). | A plumbing flag added after the miss, still relative. | Incomplete implementation of a real distinction. |
| Telemetry cannot show the fact | F's early `insufficient`; E's partial index in batch 9 (`TRAJECTORY.md:4`). U5's rule: absence is not benign (`BRIEF_HUNT_U5_INVESTIGATE_20261202.md:65-66`). | r3 E published `benign_activity` after `no_valid_pivot`. | Wrong. `not_observable` was specified and not built. |
| Model samples at temperature 1.0 | `config/portal.yaml:3020`. C user-lead proposed label moved. | None. Receipts omit the model id. | Uncompensated variance, not the follow-through bug. |

## 6. Concepts from the original research that were dropped

**From the OrcaCyber plan and the practitioner review** (`ORCACYBER_HUNT_PLAN.md`
§2, `PRACTITIONER_REVIEW.md` §2–3), still absent on the casefile path:

- The episode as the unit (one entity, ordered events, a bounded window). The
  casefile unit is a typed string plus aggregates.
- Localise before reading: exhaustive value lists and an entity spine, with
  `tstats` only after a per-field probe. `evidence.hunt` is a fixed set of
  baseline components, not that spine.
- Value flow across sources with different role vectors, and set novelty.
- Dominance as well as rarity. Counterpart ranking is still event mass.
- A judge that orders cases and never drops one because the model said no
  (`ORCACYBER_HUNT_PLAN.md:216-222`). `_assess` is a pass gate on `confirmed`
  and `likely`.
- The read-fraction ledger during the run (practitioner S6). Coverage fields
  exist on the receipt; they do not choose the next read.

**From U5** (`BRIEF_HUNT_U5_INVESTIGATE_20261202.md:56-79`): origin, consequence,
self, peers, spread, and routine, each hit, miss, or not observable, then a
judge over that dossier. The file was never added. The casefile planner has free-text
hypotheses (`reader.py:342-343`) and no three-valued answer.

**From the blend briefs** (`BRIEF_DESIGN_BLEND_ORCACYBER_20261208.md:14-32`,
`BRIEF_HUNT_BLEND_DESIGN_20261208.md`): signatures as a lead, learned normal,
cousins, a hallucination bin, recorded negatives, compounding, and CROGL's
split (native source, code in control, analyst decides). Portal already has the
CROGL split in pieces: Splunk-native reads, code-owned guards, and the OWUI
prompt that leaves the decision with the analyst (`config/portal.yaml:3011`).
The Bully ingredients are the offensive workflow in
`/Users/chris/projects/portal-5/coding_task/bully/BULLY_CONCEPT_SOURCE.md`
(findings start in `hallucinations/` until a PoC reproduces; source
<https://blog.zsec.uk/bullyingllms/>). Crogl's public description, as cited by
the 2026-12-08 design notes, is native-source investigation plus a graph the
analyst decides over (<https://crogl.com>, and the design notes' product pages).
Those notes already say the public pages supply no benchmark. The 2026-12-11
decision deferred cousins, a second seat, and a graph model as unmeasured
(`DECISION_SECURITY_ARCHITECTURE_20261211.md:217-220`). That deferral should
stand. What should not have replaced it is a predicate per estate.

## 7. Are a few familiar estates driving the decisions?

**Yes.** A and C are the same service-uid shape, and the prompt names uid 1–999
and Windows app-pool identities (`reader.py:466-471`). B is the workload-role
origin class (`reader.py:458-465`, `engine.py:996-1033`). The 2026-12-16 commits
cluster on those two shapes. D, E, and F are where that vocabulary does not
describe the next hop: D's read is the high-count flow, E's seed is the account,
F's passing effect is `file_write`.

The role analysis and the challenge argue from this same A–F packet. A ranking
rule whose examples are "the service initiator," "the shadow read," and "the
denied sweep" will fit this packet the way `_service_identity` did. The next
change needs a pass bar on indexes that were not used to write it. Replaying A–E
is a regression check, not acceptance.

`TRAJECTORY.md:1` already separates F as the unseen Windows emulation. F's
movement from insufficient to attempted tracks the Windows JSON mapping, not a
methodology that generalises. One unseen estate is not a trend.

## 8. What to do next

**Use the models for one weighing, after code has asked the structural questions
with Splunk.** Keep orchestration as it is wired: `casefile_hunt` for leads,
`casefile_investigate` for one entity, `casefile_scope` only after a grounded
hostile claim, Sigma risk only when the analyst names it, and its hits enter as
leads rather than verdicts. Data-model and `tstats` aggregates for census and
for the six questions; a raw-term control when a field filter returns zero
(December 11 §2.3, already the right rule). The analyst in the OWUI prompt
remains the person who decides.

**Stop.** New effect classes and new sentences in `read_pack` that define an
effect as compromise. More planner rounds. Fitting the next constant on A or C.
Acceptance runs whose only estates are A–E. Starting `investigation_start` beside
a casefile turn.

**Build, in this order.**

### Step 1 — infrastructure versus actor, before any model call

Change place selection only (`engine.py:1689-1737` and the census it consumes).
A destination is infrastructure when many independent sources share it, judged
from `dest_sources` and from that destination's own event total, not from half
the widest fan-in in a census that includes DNS. Rank the actor's own compact
burst (high peak ratio, low fan-in) above a high-count shared egress. Do not add
role tags. Do not change `_assess`, `effect_predicate`, or the reader prompt in
this step. Do not take a second hop yet.

Live acceptance, on two indexes that are not A–E and that are not open while the
thresholds are chosen. One of them should be a quiet or benign estate. Replay
the stored r3 D and r3 C censuses afterwards as a regression, not as the fit.

Pass: in `counterparts[].census`, the maximum-`events` destination whose
`dest_sources` is above the median is not the only `read: true` row when a
lower-event place has a smaller fan-in; `plumbing` or an equivalent flag is true
for the shared egress; Splunk query count stays inside the current investigate
budget; model calls for this step are zero. Fail: `read: true` remains the
max-`events` row, as on `r3_case_D_r1.json` (61331 events, `dest_sources` 5,
`plumbing` false).

### Step 2 — one dossier, one judgement

Before `read_pack`, run the six U5 questions as bounded `tstats` or CIM
data-model searches keyed by the lead: origin, consequence, self, peers,
spread, routine. Each stored answer is hit, miss, or not observable, with the
query, the window, and at most two rows. A missing source is not observable.
Remove the `plan_pivots` loop from the default path so the model is not asked
again to dispose of groups. Remove `reader.py:458-471` (the two classes defined
as compromise). Leave `_assess` as a downgrade-only gate. One `read_pack` call,
plus one retry only when the four-axis JSON is invalid (`engine.py:2602-2638`).

Live acceptance, same two unseen indexes, plus a benign control.

Pass: the receipt lists six question records; `model_calls` ≤ 2; `prompt_tokens`
≤ 30000; wall ≤ 12 minutes (the December 11 ceilings). If spread or consequence
is hit, the published assessment cites that hit's row id. If every negative
answer is not observable, `activity_assessment` is not `benign_activity`.
Fail: the r3 E shape (9 calls, 287418 prompt tokens, `benign_activity` with
`planning_stop=no_valid_pivot`), or a benign control published as
`malicious_activity`.

Do not tune either step on the acceptance indexes. If step 1's property fails
on the first unseen index, stop and report the census. Do not add a role tag to
make it pass.

## Agreement with the 2026-12-17 role notes

Read after the diagnosis above. Both notes are about the same failure, argued
from this estate set, at `cb1db8c05` / `88d9edbb5`. Several of their line numbers
still match this HEAD (`investigate` at `engine.py:2661`, `_flag_places` at
`1689`, `_rank_places` at `1718`, `_pursue_one` at `1863`).

**Agree with the analysis.**

- The seed's type is not a role. Nothing on the entity records infrastructure
  versus affected versus credential (`INVESTIGATION_ROLE_ANALYSIS_20261217.md:9-27`).
- Direction exists in the census and is collapsed to one read (`:27`, `:83`).
- `second_degree` is a constant (`:35`). Confirmed again at `engine.py:1863-1867`.
- The gate does not raise `attempted_or_unconfirmed` when the predicate passes.
  A investigate and B match that: proposed equals final, predicate passed
  (`:46-48`, `:59-73`).
- One compromise word cannot say "transition likely, initial access unproven"
  (`:63`).
- Round 3's plumbing test does not catch a busy gateway with a small fan-in
  (`:77`). `r3_case_D_r1.json` settles the fan-in question that note left
  unproven: the chosen place has `dest_sources` 5 and `plumbing` false, while
  DNS on the same census has `dest_sources` 18.

**Agree with the challenge.**

- "The gate never raises" is too broad. `_assess` rewrites `none` to
  `attempted_or_unconfirmed` when activity is suspicious or malicious, and it
  forces `none` / `insufficient` from the activity word
  (`INVESTIGATION_ROLE_CHALLENGE_20261217.md:9`; `engine.py:2214-2219`).
- The aggregate predicate result is computed after the reader. The reader has
  already seen per-row `effect_class` values on the ledger
  (`CHALLENGE:11`; `engine.py:2689-2708`). The analysis's sentence that effects
  enter only after the label (`ANALYSIS:33`) is the part to narrow.
- `_row_own_activity` can treat the sensor `host` as elsewhere
  (`engine.py:1317-1331`, `1545-1558`).
- A hunt lead overwrites the entity object with a string (`engine.py:2737-2739`
  applies `_lead_provenance`).
- Role tags such as `affected` on any successful authentication would become
  circular evidence if the reader treats the tag as proof (`CHALLENGE:18`).
- Derived joins must not satisfy the citation gate (`CHALLENGE:22`).
- A shadow run that changes labels before the links are auditable should not
  merge (`CHALLENGE:32-34`).

**Disagree with the analysis proposal's ranking step.** Item 3
(`ANALYSIS:97`) ranks pursuit by role tags (`affected`, `credential`,
`initiator`) and replaces `not_expanded` with an automatic second edge. That is
another semantic score, with peak and time-gap kept as the tie break. The
challenge's attack on it is right (`CHALLENGE:20`): it will prefer
well-instrumented auth and process edges and can hide the low-volume link, which
is the miss the pack already shows. It is also fitted to A–F. Do not implement
it as the next change.

**Disagree with the challenge alternative as the whole next step.** A
provenance-preserving view over rows already in the pack (`CHALLENGE:26-28`),
with ranking and `_assess` left unchanged and the current planner left to decide,
does not fetch the burst that was never read. r3 D's census already lists the
unread places. The planner on r3 E had eight rounds and stopped without a valid
pivot. Navigation context on the wrong packet reproduces the current miss at a
higher token cost. The relation view is worth having as the receipt of step 1
(observed edge versus derived edge, row ids, family, times). It is not a
substitute for changing which place is read, and it is not a substitute for the
six-question dossier.

**On the gate.** Both notes, and this review, leave `_assess` unable to promote
`attempted` to `likely`. Promoting it would hide under-calls and manufacture
confirms. The sentences that try to talk the model into those confirms should
come out instead (`reader.py:458-471`).
