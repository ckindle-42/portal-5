# Design — a blend for hunting and compliance (OrcaCyber 1.5), 2026-12-08

**Basis.** Independent code walk at `HEAD` (`21e14c852`), performed before outward search.
Read: `CLAUDE.md`, `coding_task/WORKER_CONTRACT.md`, both research notes
(`docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md`, `…_NEON_20261208.md`), the Bully sources
(`coding_task/bully/BULLY_CONCEPT_SOURCE.md`, `coding_task/bully/tasks/BULLY_MODULE_DIRECTION_V1.md`,
<https://blog.zsec.uk/bullyingllms/>, <https://crogl.com>), and the hunt history in `docs/hunt/`
(starting `OPEN_PROBLEM_INDEX.md`, `BOTSV2_DIAGNOSIS.md`, `ORCACYBER_ULTRA_REVIEW_20261202.md`).
No other `docs/research/DESIGN_*` file was opened. `git log` / `git log -S` / `git show` were used
on `portal/modules/security/`, `portal/modules/compliance/`, `docs/hunt/`, `docs/research/` and
`coding_task/`.

This lane ran no live stack, no Splunk, no model and no compliance store. Every measured number is
attributed to its source. Anything this lane reasoned but did not execute is labelled
**[reasoned]**; a number copied from a document I read is **[quoted]**; a fact read in source this
session is **[code]**. "Fits 64 GB" is a claim about weights or data size, never a claim Portal has
run it.

---

## 0. The verdict in one page

The last three rounds each fixed the *tail* of one system and each concluded the *whole* problem
was that tail. That is the pattern in the history, and it is why nothing has closed:

- **The retired hunt** (`core/hunt/`) failed at the *sampling floor*, not at ranking
  (`docs/hunt/BOTSV2_DIAGNOSIS.md`: 266,560,601 events over 104 sourcetypes; 306,466 read; **21 of
  24 admitted artefacts had zero events in the read slice**). Its successor was not built from its
  graph and episodes; it was abandoned.
- **The investigator** (`investigator/`) fixed the model-led loop and the *grounding* of case
  rulings (`_counted` uses `loop.grounded` **and** `loop.bears`), but it starts from a bare census,
  learns nothing between runs, and its `act` label is emitted by `_hostile_majority`
  (`challenge.py:329`) and an ungrounded `_step_tally` (`challenge.py:389`) — the live miss the
  operator recorded (all 7 key items found, `act+decide` = 7 against a bar of 6).
- **The review spine** (`core/review/`) already implements, deterministically and calibrated, the
  thing both research notes say to build next — learned normal, cousins, documented negatives,
  analyst-verdict compounding with re-calibration — and **the investigator does not call it**.

Portal is not missing a hunter. It has **three half-systems in one module that never met**, each
retired or patched for the failure of the others:

| system | what it is | wired to | why it stalled |
|---|---|---|---|
| `portal/modules/security/core/investigator/` | model-led open hunt over raw Splunk, numbered rows, grounded challenge | `investigation_*` MCP tools | cold start; no memory; act rule labels failed attempts `act` |
| `portal/modules/security/core/review/` | calibrated deterministic spine + analyst-verdict anchor library, re-calibrated after every verdict | `review_*` MCP tools | it reviews a window, it does not chase a hypothesis or write a case; one judge hop |
| `portal/modules/security/core/hunt/` | statistical notables (episodes, entity graph, misfit, scoreboard) | nothing (zero importers outside itself; `cli/trace_lab.py` only) | sampling floor; breadth-ranked ambient cases; no verdict input |

The blend is one sentence: **the review spine becomes the investigator's sense organ and its
memory, and the act label becomes a deterministic path check over the rows the case cites.**
`core/hunt/`'s entity graph and episode splitter are lifted into the spine's feature layer; its
notables/judge/scoreboard stages are deleted. No new model, no new retriever, no new host service is
required for slices 1–3.

For compliance the same shape applies, on a module that is further along: the store is right, the
chat is free prose. The blend makes the `ObligationAtom` the unit of the answer and renders the
answer from checked atoms, so the words the analyst sees are the words that were verified.

What is genuinely new is the **composition**: no shipping open-source system, and no paper found
this pass, closes the loop *detector → model verifier → analyst verdict → anchor library →
re-calibration → detector* over heterogeneous SIEM data with an auditable ledger. The closest
published system is HunterAgent (2026), and it is provenance-graph shaped and has no analyst-grown
negative library. The survey literature names exactly this loop as the missing piece
(arXiv:2605.08316, §4.6). Details and numbers in §4.

---

## 1. Code walk

### 1.1 Today's live hunter — `portal/modules/security/core/investigator/`

**Entry and shape.** `review_mcp.py:170` exposes `investigation_start`; it calls
`investigator/jobs.py` (`DEFAULT_QUERY_BUDGET = 25`, `DEFAULT_PARTS = 6`, `DEFAULT_PARALLEL = 4`,
lines 36–39). `team.py:bootstrap` (line 252) takes a bare `source.census(window)` (line 259), splits
the estate via `_parts` (line 211) and spawns one `investigate` session per part (lines 296–311).
The seat is `security-investigator` (`config/portal.yaml:2981`, `Qwen4-35B-A3B-oQ4e-mtp`,
262,144 context, `tools: []`).

**Where the model decides / where code decides.**

- Model: which SPL to run, which entity to pivot on, what each case says, every step, every
  challenger ruling. `loop.instructions` (line 329) is an open baseline brief: *"Learn what is
  ordinary. Nothing found is a valid outcome."*
- Code: row rendering (`render.py`), session compaction (`loop._fit`), and the final verdict
  (`challenge.py:_verdict`, line 517).

**The verdict chain, read precisely.** `decide` (line 599) → `_verdict` (line 517):
`_counted` (line 438) keeps a ruling only when `loop.grounded` (line 948) **and** `loop.bears`
(line 1129) hold — the grounding filter the Dec-8 note says is the right half. But:

1. `_step_tally(record, case, roster)` (line 523) receives the **full roster**, not `counted`
   (line 519). `_step_tally` (line 389) tallies every filed `support`/`contradict`/`open` without
   applying `bears`. A challenger shown nothing decisive can still swing `_where` (line 338).
2. `_hostile_majority` (line 329): *"An ordinary claim acts when any step is broken."* One broken
   step on an ordinary claim ⇒ `act`. A failed or blocked attempt that the lead filed as ordinary
   and any challenger contradicts becomes `act`.
3. `_outcome_gate` (line 494, added `784b5a38c`) demotes `act` when a majority of assessed outcomes
   is `"none"`, or when `effect`/`possible` fails a majority. Good, and it is the newest patch — but
   it gates on the *ruling's* outcome field, not on the rows connecting the case's entities.
4. `_cover` (line 482) can pull an ordinary result back to `decide` when a step lacks support and
   has no recorded absence. `_historical_context` (line 303) demotes pre-window activity to
   `context`.

So the live miss sits exactly where the evidence says: the act rule and the ungrounded step tally.
The query engine, the renderer and `_counted` are not what emits the bad label.

**Structure that caps quality.** Three facts, all read in source:

- The hunt is an open baseline over a window, and the verdict then treats a broken step on an
  ordinary claim as an action. Published practice separates a baseline hunt from a hypothesis hunt
  (PEAK) and only an `act` is a confirmed hypothesis. `loop.instructions:343` literally says "Learn
  what is ordinary".
- Later sessions see a *shortened transcript* (`loop._fit`), not an entity graph. Nothing structural
  persists between workers or between runs.
- `investigator/jobs.py:22` imports `review.model_client` — the only thing the two subsystems share
  is the transport helper. There is no logic call from investigator to `review/`, `hunt/` or
  `bully/`.

### 1.2 The earlier hunt — `portal/modules/security/core/hunt/` (retired 12-02)

**What it is.** 16.6k lines: `baselines.py` (FFT autocorrelation, cycle lag, majority-gap episode
splitting), `graph.py` (schema-free entity co-occurrence over Splunk `segmenters.conf` tokens, nodes
/ edges / hours / hosts, `Deviation`, `Notable`), `episodes.py`, `observations.py`,
`notables/` (25 modules: behaviours, cards, misfit, generators, relate, judge_notables, merge,
scoreboard, sample, similarity, spine). It is a complete statistical notables pipeline.

**What it got right [code].**

- `baselines.py:episodes` / `dense_counts` / `phase_burst`: per-entity temporal baselining with an
  episode unit. This is the "learned normal per source and entity" ingredient, already written.
- `graph.py:build` / `deviations` / `_notable`: an entity graph that does not need a schema, plus a
  rarity/peer measure (`peer_proportion`, `graph.py:10`). This is the "cousins in entity and
  sequence" substrate, already written.
- `notables/misfit.py` + `parse.py`: whole-source shape learning (template/misfit), the honest
  attempt at "no field-name map".

**Why it failed [quoted from `docs/hunt/BOTSV2_DIAGNOSIS.md`].**

1. **Sampling floor + newest-N tail bias — ~10 of 15 steps.** 400k read budget over 266M events;
   a 2–382-event artefact in a 100k–55M-event source has expected slice hits ≪ 1
   (`eidk.duckdns.org` 12/1.19M ≈ 0.05). Reading the newest 392 events per window concentrated reads
   on the tails.
2. **Rendered Windows Security body not parsed → `no_roles`.** `parse_kv` read the single-token KV
   header, not the colon-labelled body; `wineventlog:security` (2.18M events) keyed nothing.
3. **Rarity measure + measured merge weight.** `peer_rare`'s relative measure ranked
   `45.77.65.211` below the cut, and `DEFAULT_WEIGHTS["peer_rare"] = 0` (measured LOFO). Even when
   kept it appends after the weighted head.
4. **`MISFIT_MAX_SHARE` dropped whole sources** (1,042 of 1,299 shapes), losing the GoT `.crypt` line.

**Why it was retired [quoted from `docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`].** Beyond the
floor: cases were ranked by *breadth* — the case score (`relate.py:1677`) is an unweighted sum of
`sources + signals + anchor/3 + binary_distinctiveness + coherence − penalty` with all weights
`1.0` — so a six-source ambient chain out-scored a two-source verified attack case. Episodes were
built (`spine.py`) and **no generator consumed them**. The read budget was a fixed census divided by
source count.

**Why the successor did not inherit its good parts [code].**
`grep -rn "core\.hunt" portal/` outside the package returns exactly one hit:
`portal/modules/security/cli/trace_lab.py:16`. `investigator/` and `review/` import nothing from
`hunt/`. The graph, the episode splitter and the misfit parser are **orphaned working code**.

### 1.3 The review spine — `portal/modules/security/core/review/` (the unnamed system)

This is the most important discovery of this walk, because neither research note treats it as the
answer. It already implements the blend's deterministic half, calibrated, with write-back.

**Entry.** `review_mcp.py:64` `review_start` → `review.service.run_review` (`service.py:141`).
`review_verdict` → `service.verdict` (`service.py:461`) → `verdicts.record_verdict`, then
`_refresh_reference_after_verdict()` (line 476). It shares a `review.model_client` with the
investigator; it imports `bully/` (`intake.py:32-33`, `pipeline.py:31`, `knowledge.py:25`) but
nothing from `hunt/` or `investigator/`.

**Learned normal, per source and level [code].** `intake.py` builds a role map **per source** from
that source's own rows (the old assembled runs inferred one map for a whole window and mis-read a
mixed estate). `funnel.fit_baseline` (line 107) fits a `NormalBaseline`; `build_reference`
(`pipeline.py:98`) splits units by `split_units(..., salt=environment_id)`, calibrates on the held
half (`calibrate`, line 150) and **refuses `basis="self_window"`** (line 108). `funnel.unusual_score`
(line 101) is the per-unit normal score; `decide` (line 166) turns it into a calibrated p-value per
channel and level. `FunnelPolicy` (`funnel.py:53`) is explicit: `alpha_*` is the benign false-raise
rate, *"chosen from the recall-versus-false-raise curve — they are not defaults to be trusted"*.

**Cousins [code].** `_best_similarities` (`pipeline.py:152`) and `_resemblances` (line 213) return
`Resemblance(anchor_kind, similarity, empirical_p, malice, diverges)`, explained per unit via
`explain(unit.unit, card.record)` → `relation / shares / diverges`. The outcome taxonomy
(`contracts.py:46`) is the Bully language: `UNKNOWN_SAME`, `COUSIN`, `NOVEL`, `KNOWN_INSTANCE`,
`RECOGNIZED_NORMAL`; `CONCERN_OUTCOMES = {UNKNOWN_SAME, COUSIN, NOVEL}` (line 58). `COUSIN` is
"near a known thing but not the same"; `NOVEL` is "nothing resembles this above the calibrated
threshold".

**Documented negatives [code].** `_absence` (`pipeline.py:190`) emits an `AbsenceReceipt` — a
recorded negative with population size, closest similarity, threshold and calibration id. This is
Bully's "record negative results" and it is a first-class object, not a log line.

**Verdict compounding with re-calibration [code].** `verdicts.py` docstring: *"`something` → a
`confirmed_finding` anchor; `nothing` → a `benign_pattern` anchor. Suppression of a later look-alike
is a policy (`suppress_benign`, default `exact_only`): only an EXACT repeat is silenced; a malicious
cousin of a benign-closed pattern still surfaces. `unsure` → nothing is learned. A reversal
quarantines the earlier anchor — poisoned knowledge is quarantined, never deleted, and a replay `as
of` a past time still sees what was believed then. Scripted verdicts must say so in the actor name."*
`run_review` (lines 170–198) loads `learned_cards`, builds a `combined_index`, subtracts
verdict-derived benign event ids from the calibration slice (`disjoint_calibration_slice`) and
rebuilds the reference. That is the flywheel, closing after every verdict.

**Grounding and judge [code].** `grounding.py`: a claim must cite a shown event id and an optional
quote must appear verbatim in the cited events; dropped claims are counted (the ungrounded-claim
rate is a metric). `judge.py`: the model reads one concern with reasoning always on; raising is
cheap, **silencing needs the Challenger's independent agreement**, and `unsure` is first-class. This
is the "hallucination bin" posture.

**Detections as input [code].** `contracts.py:76` defines `DefenseResponse` with
`INDETERMINATE` as "the only honest value until a detection has actually run"; `defense.py:60`
`detections_for(concern)` evaluates existing detections with **bounded, read-only Splunk searches**;
`_query` scopes the SPL to the concern's entities. So Sigma/ESCU-style content already has a
first-class, bounded, per-concern evaluation path — it is simply not used by the investigator.

**The truth wall [code].** `wall.py` forbids the observation plane from carrying or even *spelling*
a scorer/scenario label. Its docstring records why: *"a signature that carried `family` or the
ATT&CK ids let the engine read the answer through its retrieval axes (precision 0.72 leaky versus
~4-6 % blind)."* Any acceptance number in this design must be a join against sealed truth, never a
join against the system's own labels.

**What the spine does not do.** It does not chase a hypothesis; it does not write a case narrative;
it judges one concern, one hop; it has no follow-up interrogation; and it runs only when someone
calls `review_start` with a window. It is the sense organ, not the hunter.

### 1.4 Detection tooling — `portal/modules/detection/`

`detection_mcp.py` (241 lines, its own MCP server) exposes `convert_sigma` (line 56),
`validate_sigma` (81), `compile_yara` (97), `scan_yara` (109), `query_splunk` (135),
`query_windows_events` (175). It converts Sigma to SPL but nothing in the security module calls it:
`investigator` does not, `review` does not (review uses its own `siem/spl_detections` via
`defense.py`), `hunt` does not. A signature is an **input** today only in the review/defense path,
and only if a concern exists.

### 1.5 Bully's ingredients — has / has unwired / lacks

| ingredient (Bully) | Portal has it? | where | wired to the live hunter? |
|---|---|---|---|
| **Hallucination bin** — guilty until proven | has, by construction | `review/judge.py` (silence needs challenger agreement), `review/grounding.py` (uncited claims dropped), `contracts.DefenseResponse=INDETERMINATE`, `bully/truth_acceptance.py` ("TPR 0%, FPR 100%" run) | **no** — the investigator files cases directly from the lead's prose |
| **Recorded negatives** | has | `pipeline._absence` → `AbsenceReceipt`; `verdicts` `benign_pattern` anchors; `compounding.should_escalate` | **no** |
| **Compounding knowledge** — a proven outcome becomes a known thing | has and live | `verdicts.record_verdict` → anchors → `_refresh_reference_after_verdict` (`service.py:476`); replay `as_of`; quarantine on reversal; `bully/compounding.write_outcome_as_anchor` | **no** — investigator runs are stateless beyond the run record |
| **Cousins** — neighbours/variants of known things | has | `pipeline._resemblances` + `explain` (behaviour/context/sequence shares, `diverges`); `bully/cousin_engine.py` (`ALGORITHM_VERSION = "cousin-v3"`, measured cross-source related 1→16, p=6e-5 vs v1) | **no** |
| **Cost per finding** | partial | run receipts carry queries/tokens (`jobs.py`, `review` run receipts); no cost-per-finding join | **no** |

So four of Bully's five ingredients are built and none of them touch the live hunt. The gap is not
invention; it is a wire.

### 1.6 CROGL's ingredients

| ingredient (CROGL) | Portal has it? | where |
|---|---|---|
| **Each source investigated in its native form, no schema normalisation** | has | `review/intake.py` per-source role map via `bully/artifact_graph.build_graph`; `correlation` resolves identifier *values* across sources; `hunt/graph.py` tokenises with Splunk `segmenters.conf`, no field map |
| **Code in control** | has | `grounding.py`, `funnel.decide`, `challenge._counted`, `defense.py` bounded searches, `wall.py` |
| **The analyst decides** | has | `verdicts.record_verdict`, `review_verdict` MCP tool, `contradictions.py` queue-by-exception; `inv_mcp` `review_verdict` |
| **Knowledge graph as reasoning substrate** | partial | `hunt/graph.py` (co-occurrence) and `bully/artifact_graph.py` (typed graph); not one graph the verdict can query |
| **Threat-intel advisories as first-class inputs** | **lacks** | no advisory ingest path in `review/` or `investigator/` |
| **Auditable, compliance-ready investigation** | partial | `grounding.py`, sealed run receipts, `replay.py`; no single provenance object shared by hunt and compliance |

CROGL's first three are present and unwired to the hunt. Its advisory input is absent; this design
leaves it out deliberately (§6, not a slice), because it is a new data class and D4 of the Bully
direction says prove one class at a time.

### 1.7 Compliance — `portal/modules/compliance/` and the chat path

**The store is right [code].** `compliance_mcp.py`: `compliance_requirement` (line 229) resolves the
bitemporal register and **returns `ObligationAtom`s** (it imports `decompose, expression_for` at
line 253); `nerc_cip_requirement` (377); `compliance_read` (1813) resolves a section id / address /
glossary term / document alias and clips at `max_chars` **stating the clip**; `compliance_context`
(2195) has `mode="index" | "packet" | "material"`, the packet assembling to an explicit token
budget (12,000) and naming what it omitted. `search_service.py` resolves an exact address before
ranking.

**The structure is right and unused by chat [code].**

- `core/obligations.py:decompose` (line 267) turns one duty's verbatim text into `ObligationAtom`
  records (`obligations.py:51`) carrying `actor`, `modality`, `action`, `object`, `conditions`,
  `exceptions`, `deadline_cadence`, `evidence_expectation`, **`text` and `clause_start/end`** — the
  verbatim span with offsets. It handles declared `ANY_OF`/`ALL_OF` lists, inherited modality from a
  lead-in, and never invents a modality (§"`proposed`" status).
- `core/answer_contract.py` `build_contract` (line 295) builds `Token(handle, section_id, side,
  kind, document)` from the same rows the renderer laid out, resolving a citation by handle / id /
  `cite_as` token / **unique** prefix and refusing an ambiguous one — its `resolve` docstring:
  *"Repairing a citation by similarity could attach a claim to the wrong document, which is worse
  than refusing it."*
- `core/obligation_alignment.py:align_part` (line 111) is a full per-obligation alignment machine
  (vote aggregation, quorum, pair relations, quantity checks) used by **`assessment.py:490`** — the
  assessment-run path, not chat.
- `core/citation_by_quote.py`, `core/contradictions.py`, `core/oscal_export.py` are all present.

**The chat is free prose checked afterwards [code].** `auto-compliance::reading`
(`config/portal.yaml:3178`) runs `Qwen3.6-35B-A3B` at `temperature: 0.7`, `presence_penalty: 1.5`
(3216–3226) with 19 tools; `ComplianceQuotes` (`compliance_quotes.py:113`) only:
`observe_results` (141) records `found`/`resolved`/`CIP-*` ids before budgeting; `add_results` (153)
collects `text`/`verbatim_text`; `clean` (182) **strips** a double-quoted span whose normalized text
is not a substring of the pooled sources; `finish` (198) **appends a notice** and delivers the prose
anyway. `tool_repeat.apply_tool_byte_budget` (line 497) with `_truncate_tool_content` (434) now emits
`_TOOL_RESULT_REFUSAL` (line 39) rather than `""` (the `98d30fc46` fix) — but a pooled-substring
check cannot see a quote put on the wrong side, a reversed meaning, or a conclusion the quote does
not support.

**The measured history of this path [quoted, `git log` and the note].** `bc826b081` (CIP-010-4 R1
was 181 KB, emptied the second tool message), `d1fe436ac` (receipt kept only the first requirement
id), `98d30fc46` (refusal marker + quote notices), `b724…`/`cc241a0f6`/`b25be2096` (bounded prompt,
hop-1 `tool_choice`, deterministic sampling). Rounds V6, council, and the typed policy graph did not
close the path. The 490 s turn is the ~100k-token shape the seat comment (`portal.yaml:3192-3195`)
already measured near 232 s.

---

## 2. History is evidence — what was tried, and the named failure each slice avoids

| commit / artefact | what was tried | why it failed or was abandoned | this design's answer |
|---|---|---|---|
| `bf2f7a969`, `48a17b4ed`, `fc4360b81` (2026-12) | team of local investigators on real Splunk; challenge every case; follow findings | cold open-ended hunt; no baseline, no memory | spine feeds hypotheses (§6 slice 2–3) |
| `17b3df169` "overturn an ordinary claim when a step breaks" | single broken step ⇒ `act` | a failed/blocked attempt filed as ordinary becomes `act` — the live miss | grounded path gate (§3.3) |
| `4d545b307`, `1fa0de491`, `a20eddf7a` | step-by-step checking; hold at `decide` when majorities conflict; aggregate validated per-step outcomes | still tallies the **full roster**; still no path check | `_step_tally` reads `_counted` only; path gate |
| `784b5a38c` `_outcome_gate` | gate `act` on cited outcomes | gates on a ruling field, not on the rows connecting the entities | keep it **and** add the path gate |
| `f90a3e658` | history can't raise a case alone; absence steps don't block ordinary | useful, orthogonal | keep |
| `7c5b7b55f`, `a0f8f3f89`, `8d8ed2243` | remove dictionary-driven hunt code; retire orphaned `hunt_*` tools; remove unreachable code | the good parts (graph, episodes, misfit) went with the bad | lift, don't delete (§6 slice 4) |
| BOTSV2 diagnosis cause 1 | behaviour reads, `sub_windows` | cannot lift the absolute sampling floor | no blind census; directed reads of the concern's entities |
| BOTSV2 cause 2 | `parse_kv` colon-body fix | source still single-role-mapped in the old pipeline | per-source role map (spine intake) |
| BOTSV2 cause 3 / Ultra U1 | behaviour bursts, source-path crossover, weighted case rank | `peer_rare` weight 0; breadth sum | calibrated rank, no unweighted sum; path gate before act |
| BOTSV2 cause 4 | `MISFIT_MAX_SHARE` | dropped whole sources | per-source baseline; blind sources reported, not dropped |
| `truth_acceptance.py` X.6 run | a criterion that "passed" while detecting nothing (161 benign → "exact match", TPR 0%) | compared the system to itself | every acceptance number joins sealed truth; the wall |
| compliance `bc826b081`, `d1fe436ac`, `98d30fc46` | shrink the tool payload; keep the second id; refusal marker | free prose can still say "no results" | render from checked atoms, not prose |
| compliance V6 / council / typed policy graph | did not close the chat path | model still the answerer | obligation atom as the unit; code renders |

---

## 3. The blend — one hunt

### 3.1 Flow (text diagram)

```
                        ┌─────────────────────────── DETERMINISTIC (code) ───────────────────────────┐
 window + indexes  ──▶  │ intake: per-source role map, cross-source entity correlation, units        │
                        │   (review/intake.py, bully/artifact_graph.py, bully/correlation.py)       │
                        │            │                                                              │
                        │            ├─▶ baseline fit + held-out calibration (funnel.fit_baseline,    │
                        │            │     build_reference; refuses self_window)                       │
                        │            │                                                              │
                        │            ├─▶ entity/sequence graph  (lift from hunt/graph.py,            │
                        │            │     baselines.episodes; CROGL native form)                    │
                        │            │                                                              │
                        │            └─▶ detections as INPUT (review/defense.py bounded search,      │
                        │                  Sigma/ESCU; KNOWN_INSTANCE at most, never a verdict)     │
                        │            │                                                              │
                        │            ▼                                                              │
                        │   funnel.decide → calibrated p per channel/level → rank (no breadth sum)  │
                        │            │                                                              │
                        │            ├── RECOGNIZED_NORMAL → suppressed (only if an EXACT benign   │
                        │            │      anchor exists; suppression EARNED by a prior verdict)   │
                        │            └── NOVEL / COUSIN / UNKNOWN_SAME → CONCERNS                    │
                        └───────────────────────────────────┬──────────────────────────────────────┘
                                                            │  each concern carries: unit, entities,
                                                            │  cited event ids, resembles/absence,
                                                            │  calibrated p, detection outcome
                                                            ▼
                        ┌──────────────────────── MODEL+DETERMINISTIC verification ──────────────────┐
                        │ investigator sessions (loop.py): bounded, read-only SPL, numbered rows     │
                        │   prompt becomes: "verify or refute THESE concerns; say what is ordinary"  │
                        │   not: "learn what is ordinary" over a bare census                        │
                        │ every claim cites [Rn]; every case names entities + steps + cited rows     │
                        └───────────────────────────────────┬──────────────────────────────────────┘
                                                            ▼
                        ┌─────────────────────────── DETERMINISTIC verdict ─────────────────────────┐
                        │ grounded challenge (challenge.py): _step_tally reads _counted ONLY        │
                        │ PATH GATE: act ⇔ the case's named entities are connected by a path through │
                        │   the rows this case cites (identifier collisions / shared entity values)  │
                        │   a failed or blocked attempt is a STEP, never a satisfying path           │
                        │ _outcome_gate retained; _hostile_majority removed                          │
                        └───────────────────────────────────┬──────────────────────────────────────┘
                                                            ▼
                        ┌────────────────────────── COMPOUNDING MEMORY ─────────────────────────────┐
                        │ act/ordinary/decide → verdicts.record_verdict (benign_pattern |            │
                        │   confirmed_finding) → anchors → _refresh_reference_after_verdict         │
                        │ next window recalibrates; benign neighbourhoods quiet; confirmed patterns  │
                        │   seed cousins; a reversal quarantines, never deletes                      │
                        └───────────────────────────────────────────────────────────────────────────┘
```

### 3.2 What each bit hands to the next

- **Detections → spine.** Each detection hit is attached to the unit(s) whose events it selected, as
  a `DefenseResponse` (`contracts.py:76`). A hit sets at most `KNOWN_INSTANCE`; it adds a candidate,
  never a verdict. It is also a feature: "existing content fired here" is evidence a human wrote
  something, which is useful context for the verifier.
- **Baseline + calibration → spine rank.** `unusual_score` → calibrated p per level. This is the
  only thing that decides whether a unit is a *candidate*; there is no hand-written shape, field map
  or word list in this step.
- **Entity/sequence graph → cousins.** The graph's neighbours of a confirmed anchor become
  `COUSIN` candidates even when the unit's own behavioural score is unremarkable. This is how
  "same actor, new host" and "same host, new actor" surface without a rule.
- **Spine concerns → investigator.** Each concern is a bounded hypothesis: entities, cited event
  ids, nearest anchor and its `shares`/`diverges`, or a documented absence. The investigator's job
  changes from *discover* to *verify or refute*, plus a residual open sweep for blind spots.
- **Investigator cases → challenge.** Unchanged interface (`case` tool, steps with result numbers),
  plus the new requirement that a case names its entities (already partly present: `case` carries
  `where/who/when`).
- **Challenge verdict → memory.** `act` → `confirmed_finding`; `ordinary` with a recorded absence →
  `benign_pattern`; `decide`/`unchallenged` → nothing learned (like `unsure`).
- **Memory → next window.** Re-calibration and suppression, exactly as `run_review` already does.

### 3.3 Where code decides and where the model decides

| decision | who | mechanism |
|---|---|---|
| which units are candidates | **code** | `funnel.decide` on calibrated p; policy levels |
| which candidates are suppressed | **code** | earned benign anchors, `suppress_benign=exact_only` |
| what evidence a claim may cite | **code** | `grounding.py` + `loop.grounded` |
| whether a case's entities connect through cited rows | **code** | new path gate over `loop._shown_rows` / `loop.activity` |
| the verdict label | **code** | `_verdict` (with `_counted`-only tally, `_outcome_gate`, path gate) |
| which hypothesis to test next; how to explain; what is ordinary within the shown rows; which query distinguishes competing readings | **model** | `loop.instructions`, tool calls |
| whether a concern is something or nothing | **model, gated** | judge + challenger; claims dropped if ungrounded |
| limits, access, failure handling | **code** | `spl_guard.py`, `spl_estate.py`, `defense.py` bounded searches, receipts |

This is the HunterAgent division measured at scale: *"the LLM acts strictly as a semantic hypothesis
proposer within a typed ontology, while a deterministic Verifier grounds each hypothesis through
identifier-level collisions"* (arXiv:2605.29269). Their path-level hallucination rate fell from
**61.5% to 6.4%** and mean F1 reached **86.1%** across DARPA TC E3 / OpTC / ATLAS plus an in-house
40-trace benchmark; under 70% targeted log wiping, precision stayed **≥84%** and **95.7%** of
investigations halted safely rather than fabricating. Portal should not vendor their GNN or their
provenance schema; it should adopt the *asymmetry* — model proposes, code grounds — and the
"halt gracefully instead of fabricate" budget.

### 3.4 How a find nobody wrote a signature for is surfaced

By the spine's `NOVEL` outcome: a unit whose calibrated `unusual` p clears `alpha_unusual` **and**
whose nearest anchor similarity does not clear `alpha_similar`, so `_concern_for` (`pipeline.py:385`)
emits `NOVEL` plus an `AbsenceReceipt` stating the search population, closest similarity and
threshold. No rule names it; no signature fired. It is surfaced because **it does not look like
anything the library knows**, measured against a per-source baseline.

Two independent, published results say this is feasible and safe:

- **Cross-entity aggregation finds what signatures cannot.** Aggregating periodicity signals across
  networks detected **43% more periodic domains** than single-network analysis over 10 months /
  75.23 billion connections, and of **1,387** malicious domains flagged, **781 (56%) were unknown to
  VirusTotal** at detection time (ACM IMC 2023, doi:10.1145/3627106.3627126). That is the cousins
  argument with numbers: structure plus aggregation, not signatures.
- **A deterministic contextual filter is safe in front of an analyst.** DEEPCASE (IEEE S&P 2022)
  filters **86.72%** of events and reduces analyst workload by **90.53%** while underestimating risk
  in **<0.001%** of cases. That is the licence to put the spine's deterministic stage before the
  model.

And the base rate justifies the whole shape: open-ended hunting is the task published systems fail.
The Cyber Defense Benchmark gives an agent raw Windows logs and no question; the best frontier model
flagged **3.8%** of malicious events, and no run cleared every tactic (arXiv:2604.19533). Asking a
35B local model to "learn what is ordinary" over 266M events is asking it to do exactly that. Asking
it to verify a bounded, calibrated concern is the task where agents score (ExCyTIn mean reward 0.249
mean / 0.368 best, arXiv:2507.14201; CORTEX actionable F1 0.66 → 0.78 and FPR 24.9% → 14.2%,
arXiv:2510.00311).

### 3.5 How a signature hit is treated

A signature hit is a **lead to prove, never a verdict**, and the code enforces the "never" part:

1. It enters as a `DefenseResponse` on a unit, `INDETERMINATE` until `defense.py` actually searches
   the concern's entities (`defense.py:239-263`, bounded and read-only). It can raise a candidate at
   most to `KNOWN_INSTANCE`.
2. That candidate still must pass grounding (every claim cites a shown event) and the path gate (the
   named entities must connect through cited rows) before `act`.
3. It is explicitly **not** in `CONCERN_OUTCOMES` (`contracts.py:58`), so it does not by itself put
   anything in front of the analyst as a novel find.

This is Bully's Gate 0 applied to a signature: the detection filed the ticket; the rows must prove
it. It is also the Elastic lesson with a number: their analyst agreement moved 60% → 92% only after
the decision stopped being a free summary, and their pipeline **drops a discovery whose cited alert
id is not in the index** (<https://github.com/elastic/kibana/pull/247965>).

### 3.6 The act rule, precisely

Replace the two emitters, keep everything else:

- `_step_tally(record, case, counted)` — pass the counted rulings (those that pass `grounded` **and**
  `bears`), not `roster`. A ruling whose evidence numbers do not bear on the case cannot swing
  `_where`.
- `_hostile_majority` (`challenge.py:329`) — delete the `ordinary → act`-on-any-broken-step branch.
- **New `_path_gate`.** For a case whose claim is ordinary, compute `act` only when the case's named
  entities (`activity`/`bearing_names`, the values the lead put in `what`/`where`/`who`) form a
  connected path through the rows this case cites (`loop._shown_rows`), where an edge is a shared
  entity value between two rows (a literal-value collision, case-insensitive and trimmed, no field
  names). A failed or blocked attempt — a row whose outcome is a refusal, an error, zero rows, a
  truncated page — cannot contribute an edge. This is ExCyTIn's path reward and HunterAgent's
  identifier-collision verifier, applied to a case Portal already filed. Keep `_outcome_gate` as a
  second gate; keep `_cover`, `_historical_context`.

**Why this and not another `_hostile_majority` tweak.** The miss is not that a failed attempt got
*labelled* `act`; it is that the label was computed from *votes* rather than from the *shape of the
evidence*. A path check is the first thing in this chain that asks "do the rows you showed actually
join the things you named", which is the same question `bears` asks of a single ruling, lifted from
one ruling to the case. Expected effect on the held record: case 1 keeps the 7 key items (they are
in the rows), and `act+decide` falls below 7 because the failed attempts have no path.

---

## 4. What is new

### 4.1 The composition has no shipped equivalent

Each part is borrowed and proven; the *loop between them* is not shipped:

| part | borrowed from (with number) |
|---|---|
| calibrated per-source baseline + held-out calibration, refuses self-window | Portal's own `review/funnel.py`; RITA's statistical beaconing (prevalence, first-seen, long-connection) |
| cousins with explained shares/diverges and an empirical p | Portal's `review/pipeline._resemblances` + `bully/cousin_engine` (cross-source related 1→16, p=6e-5 on 988 probes); aggregation across entities, IMC 2023 (+43% periodic domains, 56% unknown to VT) |
| documented negatives as first-class objects | Portal's `AbsenceReceipt`; Bully's known-defence DB |
| model proposes within typed ontology, code grounds by identifier collision | HunterAgent (F1 86.1%, path hallucination 61.5%→6.4%, safe-halt 95.7%); Elastic (drop uncited alert ids) |
| analyst verdict → anchor → re-calibration, quarantine on reversal, scripted-analyst labelled | Portal's `review/verdicts.py` + `service.verdict`; Bully's compounding; ANNEAL (≈+30% F1 from closed-loop feedback, doi:10.1145/3703323.3703724) |
| act as a path through cited rows | ExCyTIn path reward; HunterAgent verifier; PEAK's hypothesis-confirmed meaning of an action |
| truth wall: the observation plane cannot spell a label | Portal's `review/wall.py` (precision 0.72 leaky vs ~4–6% blind) |

**The novelty claim, stated narrowly:** an **auditable, re-calibrating anchor library grown from
analyst verdicts (including negatives), wired in front of a model verifier whose action decision is a
deterministic path check over cited rows, over heterogeneous SIEM data without schema normalisation.**
The 2026 SOC survey says this is the frontier and that it is missing: *"What is missing is a
formalized, auditable feedback interface that translates downstream outcomes into upstream tuning
without inducing suppression drift or attacker-controlled blind spots"* (arXiv:2605.08316, §4.6).

**What it is not.** It is not "agentic SOC" (FunnyWolf, Nebulock ATHF, AiSOC: no measured advantage,
and none has an analyst-grown negative library). It is not a Sigma-first SOC (Sigma/ESCU supply the
*input*, not the decision). It is not GraphRAG (which fights the measured precision of addressed
reads). It is not HunterAgent (provenance-graph shaped, retrospective, no analyst memory).

### 4.2 What must be true for this to be new *and* work

- The spine's units must contain the artefacts on botsv2. This is **unproven** and is the first
  thing slice 2 measures. If the intake misses them too, the floor has moved, not vanished, and the
  honest answer is "the spine is a better front half, not a cure" (see §9).
- Re-calibration must not suppress a real attack that an analyst wrongly closed. The default
  `suppress_benign=exact_only` and the reversal quarantine are the guards; a `confirmed_finding`
  seed must never be suppressible.
- The path gate must not demote the real intrusion. If the 7 key items are not connected in the rows
  the case cites, the *lead's prose* is ahead of the evidence and the right next step is one fresh
  live day, not a looser gate.

---

## 5. Constraints — how the design meets each

| constraint | how |
|---|---|
| **64 GB Mac, local models** | No new model. Slices 1–3 are deterministic Python reusing the existing embedder (EmbeddingGemma 2, :8946) and the existing seats (`security-investigator` Qwen4-35B-A3B, `security-reviewer` / `hunt-reasoning` reasoners). The added compute is baseline fit + graph + anchor search on one window's units, which the spine already does. Slice 4, if needed, reuses `hunt/graph.py`'s existing code. |
| **Real multi-index Splunk, investigated blind; keys only grade afterwards** | The spine's intake is per-source and label-free; `wall.assert_label_free` and `wall.scan_source` make a label leak an error. Keys are joined only in `live/hunt/run.py --key`, after the run. |
| **No hand-written attack shapes, field-name maps or word lists in the decision path** | Candidate selection is calibrated novelty only. Roles are inferred per source (`artifact_graph.build_graph`), not mapped. Sigma/ESCU content is an *input* (`defense.py`), never a rule. The one word-like thing (ATT&CK labels) is forbidden by `wall.py`. |
| **Deterministic code for access, limits, evidence, failure** | `spl_guard.py` (read-only SPL), `spl_estate.py`, `defense.py` bounded searches, `grounding.py`, sealed run receipts (`jobs.py`), `replay.py`; a refused read is a first-class marker, never `""`. |
| **Pipeline stateless (CLAUDE.md rule 4)** | No conversation state in the Pipeline; the spine reads a window and writes anchors to the review store, the investigator writes a run record. Both are operational state, not routing state. |
| **No new retriever / corpus change** | The design adds no store; it wires existing ones. |

---

## 6. Build order — slices, each provable live in under a day

Every slice is run on the held botsv2 attack day, ≥1 quiet day, and **one source the design never
saw** (a sourcetype not in any prior run's receipts). Keep/delete is stated against
`investigator/` and `core/hunt/`.

**Slice 1 (first — most signal soonest): the decision rewrite.** ½ day.
*What:* `_step_tally` reads `_counted`; delete `_hostile_majority`'s ordinary branch; add
`_path_gate` (§3.6). No new model call.
*Keeps:* everything in both packages. *Deletes:* the `ordinary → act` branch only.
*Proof:* (a) offline — `uv run python -m portal.modules.security.core.investigator --replay <id>` on
the held botsv2 record: case 1 keeps the 7 key items and `act+decide < 7`; failed attempts leave
`act`. `replay.replay` raises `replay differs in verdicts` on purpose — read it. (b) live
confirmation — one quiet-day run via `python -m live.hunt --indexes … --start … --end … --key …`;
the quiet day must produce **fewer** `act` and no new `act` on the failed-attempt cases.
*Failed if:* the 7 key items only appear in cases this demotes (then the gate is right and the lead's
prose is ahead of its rows → Slice 2), or the count does not move on the held record (then
ungrounded contradictions were doing the work).

**Slice 2 (the front half): spine → investigator.** 1 day.
*What:* `review.run_review` produces concerns for the window; `investigator/bootstrap` receives them
as bounded hypotheses (entities, cited ids, resembles/absence, calibrated p, detection outcome) and
retires the bare-census opening for all but one residual sweep session. `review/defense.py` supplies
the detection outcome.
*Keeps:* `investigator/evidence_splunk.py`, `render.py`, `replay.py`, `loop.py`, the challenge.
*Deletes:* the "learn what is ordinary" cold-start prompt for the main sessions (one sweep session
keeps it).
*Proof:* fresh botsv2 attack day + quiet day + the unseen source. Measure: **artefacts surfaced
before turn 1**, wall-clock (target materially under the ~4 h record), `act` on quiet days, and the
spine's own unit coverage of the held keys (this is the falsifier for §4.2/§9).
*Failed if:* the spine's intake does not hold the artefacts (floor moved, not removed).

**Slice 3 (the memory): verdict → anchor → re-calibration.** 1 day.
*What:* `challenge.decide` verdicts are written via `verdicts.record_verdict` (`act` →
`confirmed_finding`, `ordinary`+absence → `benign_pattern`, `decide`/`unchallenged` → nothing). The
next window's `run_review` recalibrates and suppresses earned-benign neighbourhoods.
*Keeps:* `review/verdicts.py`, `service._refresh_reference_after_verdict`. *Deletes:* nothing.
*Proof:* run the **same quiet day twice**. Second run: suppressed-concern count rises,
analyst-visible concerns fall, and **no `act` is lost on the attack day**. A reversal (analyst flips
a verdict) quarantines the old anchor and the replay `as_of` still shows the old belief.
*Failed if:* suppression quenches a real attack, or a legitimate attack-day `act` disappears.

**Slice 4 (conditional): lift `core/hunt`'s graph and episodes.** 1 day.
*What:* only if Slice 2 shows the spine's units are insufficient — move `hunt/graph.py`'s entity
co-occurrence and `hunt/baselines.py`'s episode/phase code into the spine's feature layer as
additional cousin edges. *Deletes:* `hunt/notables/` (behaviours, cards, misfit generators, relate,
judge_notables, merge, scoreboard, manifest, spine), `hunt/investigate.py`, `hunt/product_jobs.py`,
`hunt/executor.py`, `hunt/judge.py`, `hunt/order.py`, `hunt/ranking.py`, `hunt/observations.py` — the
whole notables pipeline.
*Proof:* a quiet-source artefact the spine missed is recovered, with no attack-day `act` lost.
*If not needed:* report `core/hunt` as an orphan and delete it whole; do not leave two pipelines.

**Sequencing note.** Slice 1 is first because it needs no live model, directly answers the recorded
live miss, and is the cheapest possible way to find out whether the failure is the decision or the
evidence. Slices 2 and 3 are the blend proper. Slice 4 is a data-driven contingency, not a plan.

---

## 7. Compliance — the same blend, on a module that is further along

### 7.1 The one-sentence verdict

Keep the store and the register. Make the **`ObligationAtom` the unit of the answer** and **render
the answer from checked atoms**, so the words the analyst sees are the words that were verified —
the compliance analogue of "an `act` is a path through the rows the case cites".

### 7.2 Flow

```
 question + address
        │
        ▼  DETERMINISTIC (store)
 resolve address (compliance_read / compliance_requirement / search_service exact-address)
 build packet: the addressed Part's ObligationAtoms (ids, verbatim spans, modality, conditions,
   cadence) + the operator side's tokens (answer_contract: handle, side, document) for junction
        │
        ▼  MODEL (structured output, native JSON schema on oMLX/Ollama)
 per atom it addresses, emit: {atom_id, standard_quote, operator_quote|section_id, assessment ∈
   {matches, stricter, looser, narrowed, unaddressed}, reason}
        │
        ▼  DETERMINISTIC checks (per entry, per SIDE)
 standard_quote ∈ text of the standard side it names   (not the pooled turn text)
 operator_quote ∈ text of that operator section        (not a neighbouring document)
 atom_id exists in this packet
        │
        ▼  LOCAL VERIFIER (optional host service, degrades gracefully)
 does `reason` follow from (standard_quote, operator_quote)?  → supported | contradicted | unsupported
        │
        ▼  one bounded repair hop naming the failing entries
        ▼  RENDER FROM CHECKED ENTRIES (code)
 markdown answer + "Quoted sources:" built from the SAME checked spans; unverified entries shown as
   unverified, never hidden; a refused read blocks the verdict, it does not become "no results"
```

### 7.3 Where code decides and where the model decides

| decision | who |
|---|---|
| address resolution, which sections/atoms are in the packet | **code** (store) |
| which side a quote belongs to, whether it is verbatim there | **code** (`answer_contract` side + per-entry check) |
| whether the reason is supported | **code calls the verifier**; the model does not self-certify |
| the final rendered words | **code** (rendered from checked entries) |
| the assessment and the explanation | **model** |

### 7.4 What is new here

- **The unit is the obligation, not the prose.** `obligations.py` already yields atoms with verbatim
  offsets; `answer_contract.py` already resolves the right side and refuses a similar-but-wrong
  citation. The blend makes those the *only* path from text to answer.
- **Per-side checking replaces pooled substring checking.** `ComplianceQuotes.clean` today checks a
  quote against the union of all tool text; it cannot see a quote put on the wrong side. Checking
  each quote against the side it names is strictly stronger and needs no new model.
- **An entailment verifier is the missing instrument local models need.** LettuceDetect (MIT,
  ModernBERT, ~395M params) reaches **79.22%** example-level F1 on RAGTruth versus prompt-based GPT-4
  at **63.4%** and matches fine-tuned Llama-2-13B (78.7%) at encoder latency
  (<https://github.com/KRLabsOrg/LettuceDetect>); MiniCheck-Flan-T5-Large (~770M, Apache 2.0) is the
  fallback. The measured reason a local model needs it: on a real regulatory corpus, Mistral-7B
  RePASs **0.3383**, Nemo-12B **0.3277**, Gemma-2-9B **0.4274**, against a shared-task winner at
  **0.973** (arXiv:2412.06009 vs RIRAG-2025) — a 7–12B model that fits a 64 GB Mac composes a
  sentence over the right passage and still gets the judgement wrong. Verification, not a bigger
  model, is the lever.
- **Structure is what lets a 35B model compete.** The "Lost in EU Regulation?" workflow reported
  **93%** precision on obligation filtering and **>99%** accuracy classifying obligation types,
  addressees and predicates — but with LLaMA 3.3 **70B** (doi:10.1016/j.clsr.2025.106230). Portal runs
  35B. The deterministic atom decomposition is what buys back the size.
- **Addressed short spans beat wide retrieval, measured.** LegalBench-RAG's naive method at k=64 has
  precision **1.29** with recall 76.39, and a reranker barely moves it (precision@64 1.45 → 1.81,
  recall 62.22 → 61.06, arXiv:2408.10343): a window full of almost-relevant law is how citations get
  lost. Portal's 6,000-char addressed read is the right shape; the design keeps it and adds nothing
  wider.

### 7.5 Constraints

No new retriever, no corpus change, no seat sampling change (the orchestrator A/Bs it). No word
lists or phrase matching in the decision path: `answer_contract.resolve` resolves by handle / id /
`cite_as` / **unique** prefix and refuses ambiguity — never by similarity. The verifier is an
**optional** host service: if it is down, the turn degrades to "checked but unverified" with the
notice, never silently passes. A refused or truncated read is a first-class failure that blocks the
verdict (the `98d30fc46` refusal marker is the guard).

### 7.6 Slices, each provable live in under a day

**Slice C1 (first): make CIP-010-4 R1 true on the running service after `bc826b081`.** Hours.
Ask the deployed `auto-compliance::reading` what CIP-010-4 R1 requires, and read the same address
directly from the store. *Proof:* `nerc_cip_requirement` / `compliance_read` returns `found`/
`resolved` true, the tool message is non-empty, and the answer quotes the register; the trace
`requirement_id` contains `CIP-010-4 R1` within the 240-char cap. *Failed if:* the tool is non-empty
and the answer still says "no results" — then the miss is the model or a search predicate
(`search_service.py`), and C2 is the fix.

**Slice C2: per-atom structured answer with per-side quote checks.** ≤1 day.
Packet carries the atoms; the model emits one record per atom (native JSON schema); code checks each
quote against its named side. *Proof:* the 6 CIP-007-6 cases in `scripts/compliance_acceptance.py`
(case set is operator-local under the data dir) plus CIP-010-4 R1: **6/6 grounded quotes, 0 altered
words, 0 quotes on the wrong side**, and the two historically hard cases (`choice` Part 2.3,
`no_operator_side` Part 5.2) keep their nuance. *Failed if:* the seat cannot emit structured output
through the Pipeline tool loop, or the atoms for CIP-010-4 R1 do not decompose — report exactly where
and stop (do not build a fallback around it).

**Slice C3: entailment verifier on the acceptance transcripts.** ≤1 day.
Run LettuceDetect (or MiniCheck-Flan-T5-Large) over the C2 outputs plus the known fabrication/
paraphrase failures recorded in `portal.yaml` comments. *Proof:* it flags the fabricated/
contradictory reasons (`choice`, `no_operator_side`, "the material does not include our
implementation") with low false-positive rate on valid answers and acceptable arm64 latency.
*Failed if:* it flags valid answers as often as invalid ones on this corpus.

**Slice C4: repair-then-render.** ≤1 day.
One bounded repair hop naming failing entries; anything still failing renders as unverified. *Proof:*
no unverified entry is ever presented as verified in the rendered output, and a refused read blocks
the verdict. This is where the chat contract finally matches the store's precision.

### 7.7 Judging the parallel `BRIEF_COMPLIANCE_BLENDED_ANSWER_20261208.md` lane

That brief is essentially C2+C3+C4 and it is the right direction. Two judgements this design adds:

1. **Its "structure from the store" must be per-**side**, not pooled.** If it validates a quote
   against the turn's tool text (as `ComplianceQuotes` does today), it repeats the exact weakness it
   is trying to fix. The check must name the side (`answer_contract` already resolves it).
2. **A verifier is only worth its latency if it localises.** Prefer LettuceDetect (MIT, span-level,
   ~400M) over a 7B Bespoke model (non-commercial weights, no span localisation). If the seat cannot
   emit structured output, stop — do not paper over it with prose plus a footnote.

---

## 8. Where I disagree with the two research notes

- **Note 1 (hunt): "keep the evidence loop, rewrite the act rule."** Right about the act rule; wrong
  that it is enough. Its own cited numbers (3.8% open-ended recall; ExCyTIn 0.368 best) say the
  *front* is the problem, and Portal's own retired pipeline showed the sampling floor. Rewriting the
  act rule fixes the *label*; it does not make the hunt find more or cost less. My Slice 1 does the
  act rule **because** it is the cheapest test of whether the evidence is already there; Slices 2–3
  are the hunt.
- **Note 2 (hunt, NEON): "detections first, as every OSS SOC does."** Right that a deterministic
  stage must come first; wrong about *which* one. Sigma/ESCU is a signature catalogue — the very
  thing the operator says is "lazy, always behind". Portal already has a **calibrated novel/cousin
  recogniser** (`review/`) that is not a signature catalogue and is not wired in. Detections belong
  as an *input* on the unit (`defense.py`), not as the front door. NEON's own discovery — that
  `core/hunt/` and `detection/` are unwired — is correct, but its fix (run Sigma first) rebuilds a
  signature-first SOC, which is the approach the operator rejected.
- **Both notes miss `review/`.** Neither walks `portal/modules/security/core/review/`. That is the
  single largest omission in both, and it changes the answer: the compounding, the cousins, the
  negatives and the calibration are **already built and already live** behind `review_*`; the work is
  a wire, not a rebuild.
- **Note 1 (compliance): "keep the store, change the chat contract."** Agreed on the store; its
  three adjustments (fix CIP-010-4 R1, marker not empty, require a surviving quote) are all
  necessary. They are not sufficient: a substring check on pooled text cannot catch misattribution
  or a reversed meaning, and "require a quote" is not "check the quote against its side". C2–C4.
- **Note 2 (compliance): "schema-constrained extraction + entailment."** Agreed, and it is the right
  structural answer. Its `presence_penalty: 1.5` objection is correct and cheap to test; my design
  treats seat sampling as an orchestrator A/B, not a prerequisite, because the structural fix works
  even at bad sampling.

---

## 9. Risks and what would falsify this

1. **The spine's intake may miss the quiet artefacts too.** The floor was ~10 of 15 steps lost to
   sampling in `core/hunt`. The spine reads a window and builds units; if an artefact's events are
   never read, no calibrated score exists. Slice 2's first measurement is the spine's unit coverage
   of the held keys **before** any model call. If it is low, the honest report is "the spine is a
   better front half, not a cure", and Slice 4 (graph-directed reads) or a rarity-directed read is
   the next experiment — not a looser gate.
2. **Suppression drift / attacker-controlled blind spots.** An analyst who wrongly closes a benign
   look-alike could teach the library to hide a real cousin. Guards: `suppress_benign=exact_only`
   (default), reversal quarantine, `confirmed_finding` never suppressible, `contradictions.py` queue
   by exception, replay `as_of`. The survey names exactly this failure (arXiv:2605.08316 §4.6); the
   design's answer is the audit trail, not a policy.
3. **The path gate could be too strict** and demote a real intrusion whose entities are only
   connected via a field the design does not read. Mitigation: the gate uses literal-value collisions
   over the **shown** rows, and the case already names `where/who/when`; if it demotes the held
   attack, the lead's prose is ahead of its evidence and the right next step is a fresh day, not a
   looser gate.
4. **The embedder is a single point of failure.** `review` refuses a stale calibration rather than
   silently degrading (`service.start:436-449`). That is correct and it means the spine cannot run
   without EmbeddingGemma 2 (:8946). State it; do not hide it.
5. **Any measurement with a scripted analyst is labelled.** `verdicts.py` enforces the
   `scripted:` actor prefix. A maturation number measured with a scripted analyst is not evidence of
   live maturation.
6. **What is unverified this pass:** the spine's unit coverage on botsv2; the path gate's effect on
   the held record; whether the seat can emit structured output through the Pipeline tool loop on
   CIP-010-4 R1; the atoms' decomposition for CIP-010-4 R1; the verifier's arm64 latency and
   false-positive rate on this corpus. Each is a slice's first measurement, not a promise.

---

## Sources

Portal sources read this session are cited by `file:line` inline. Outward sources fetched
2026-12-08 (omitting those already listed in the two approach notes):

- HunterAgent: Neuro-Symbolic Attack Trace Reconstruction under Anti-Forensics, <https://arxiv.org/abs/2605.29269>
- SIR-Bench: Evaluating Investigation Depth in Security Incident Response Agents, <https://arxiv.org/abs/2604.12040>
- LEGION: Benchmarking Language Agents on Sparse-Signal Investigation, <https://arxiv.org/html/2611.11896v1>
- CORTEX: Collaborative LLM Agents for High-Stakes Alert Triage, <https://arxiv.org/pdf/2510.00311>
- Argus: Evidence-Grounded LLM-Assisted Investigation for SOCs, <https://doi.org/10.5281/zenodo.22259142>
- AI-Driven Security Alert Screening and Alert Fatigue Mitigation in SOCs: A Survey, <https://arxiv.org/abs/2605.08316>
- Global Analysis with Aggregation-based Beaconing Detection across Large Campus Networks (IMC 2023), <https://doi.org/10.1145/3627106.3627126>
- DEEPCASE: Semi-Supervised Contextual Analysis of Security Events (IEEE S&P 2022), <https://doi.org/10.1109/sp46214.2022.9833671>
- RITA (Real Intelligence Threat Analytics), <https://github.com/activecm/rita>, <https://www.activecountermeasures.com/free-tools/rita/>
- Alert Suppression with Fine-Grained and Coarse-Grained Feedback based Active Learning (ANNEAL), <https://doi.org/10.1145/3703323.3703724>
- Detecting Cyber Attacks Using Anomaly Detection with Explanations and Expert Feedback (Microsoft Research), <https://www.microsoft.com/en-us/research/wp-content/uploads/2019/06/ADwithGraderFeedback.pdf>
- Reflexion: Language Agents with Verbal Reinforcement Learning (NeurIPS 2023), <https://arxiv.org/abs/2303.11366>
- Voyager: An Open-Ended Embodied Agent with Large Language Models (TMLR 2024), <https://arxiv.org/abs/2305.16291>
- Approaching the AI Act with AI: LLMs and knowledge graphs to extract and analyse obligations, <https://doi.org/10.1016/j.clsr.2025.106230>
- To NER or Not to NER? Low-Resource Deontic Modalities in EU Legislation, <https://doi.org/10.1109/ci-nlpsomecompanion65206.2025.10977902>
- Extraction of Information Provision Activity Requirements from EU Acquis (EMNLP 2025 Industry), <https://aclanthology.org/2025.emnlp-industry.102.pdf>
- OblEx26: A Multi-Jurisdictional Benchmark for Structured Obligation Extraction, <https://aclanthology.org/2026.nllp-1.4.pdf>

Unverified after a search and left unverified: whether any shipping OSS wires analyst-grown negative
anchors into an LLM verifier with a path-gated action (the novelty claim is "none found this pass",
not "none exists"); the spine's unit coverage on botsv2; the path gate's measured effect; the
structured-output capability of the reading seat through the Pipeline tool loop; the atoms'
decomposition for CIP-010-4 R1; LettuceDetect's arm64 latency and false-positive rate on this
corpus.
