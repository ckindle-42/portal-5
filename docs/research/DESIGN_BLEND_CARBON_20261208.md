# Independent Architecture Design (Gemini Carbon) — A Blended Hunt and Compliance System

**Date:** 2026-12-08 · **Lane:** `lane/design-blend-carbon` · **Base:** `21e14c852` (`origin/main`)  
**Scope:** Independent code walk, git-history failure post-mortem, external literature/system synthesis, and unified neuro-symbolic blend design for **Module 1: Threat Hunting (`portal/modules/security/`)** and **Module 2: Regulatory Compliance (`portal/modules/compliance/` + `portal/platform/inference/router/`)**.  
**Epistemic hygiene:** Every claim is tagged `[code]` (verified at `HEAD`), `[history]` (verified via `git log` / committed receipts), `[register-verified]` (verified read-only against `portal/modules/compliance/data/`), `[published]` (attributed to external paper/project with publisher numbers), `[reasoned]` (architectural inference from verified mechanisms), or `unverified` (no live receipt or published measurement exists). No live services, Splunk queries, or sealed corpora were executed in this lane.

---

## Executive Thesis: Why Pure Loops and Pure Pipelines Both Hit a Ceiling

Across four months of git history (`2026-08` through `2026-12-08`), Portal built—and hit live walls with—two opposite poles in **both** security hunting and regulatory compliance:

1. **The Pure Deterministic / Pre-Filter Pole stalled on recall, rigidity, and ambient hub noise:**
   - In security, **Bully** (`portal/modules/security/core/bully/`, Aug–Oct 2026) built 90 modules (~35k lines) around fixed-shape signatures and embedder-coupled cosine thresholds; `558/988` (56%) of blind probes retrieved zero truth-related candidates, flat distance grading failed calibration (`T2 FAIL`), every embedder upgrade invalidated thresholds, and 0 production hunts ever finished `[history]`.
   - Next, **Universal Hunt** (`portal/modules/security/core/hunt/` and `portal/modules/security/core/hunt/notables/`, Nov–Dec 2, 2026) built pure statistical baselines, parser-mined templates, an entity spine, and union-find case assembly. On `botsv2` (266.5M events, 104 sourcetypes), its fixed 400k-event read budget split across sources missed `21/24` key artefacts upstream of ranking (`docs/hunt/BOTSV2_DIAGNOSIS.md`), per-source localization (`73d4cf815`) starved all 2,000 Splunk requests before alert reads could execute (`docs/hunt/OPEN_PROBLEM_20261128_DIAGNOSIS.md`), and union-find case scoring (`relate.py:1677-1716`) rewarded ambient multi-source breadth (`wheeler` top-5 case purity `0.0`, `botsv2` 80/100 signal-free mega-cases, `docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`) `[history]`.
   - In compliance, **V6 Decomposed Alignment -> Gate -> Council** (`obligation_alignment.py` -> `gate.py` -> `council.py`, Oct 2026) asked an isolated binary pre-filter question (*"is candidate clause X the SAME duty?"*) before judgment; on Acceptance Case 10, a sibling cadence clause (*"complete that patch-applicability evaluation once every 40 calendar days"*) was voted `DIFFERENT` by 2 of 3 seats and struck from citable IDs, discarding a valid gap finding into `UNRESOLVED` (`portal/modules/compliance/core/reading.py:11-20`) `[code][history]`.

2. **The Pure Open-Ended Model-Prose Pole stalled on cold-start cost, memoryless repetition, and shallow post-hoc checks:**
   - In security, **Today's Investigator** (`portal/modules/security/core/investigator/`, `bf2f7a969`, Dec 3–8, 2026) dropped every baseline, detection, cousin store, and graph from `core/hunt/`, handing `Qwen4-35B-A3B` a bare estate census (`team.py:259`) and telling 6 workers *"Learn what is ordinary"* (`loop.py:343`). It found all 7 key items on `botsv2` attack day, yet took **~4h20m** (~70% thinking tokens), missed quiet 4-event `stream:smtp` spearphish entry points (`2017-08-24`), fragmented single intrusions across multiple cases via 240-char lossy transcript compaction (`loop.py:704`), tallied ungrounded step votes (`challenge.py:523`), escalated broken `ordinary` steps and failed attempts to `act` (`act+decide = 7` vs bar `<= 6`), and **learns nothing across hunts** (its 20th hunt on an estate starts as cold as its 1st) `[code][history]`.
   - In compliance, **Interactive Reading Chat** (`auto-compliance::reading`, `config/portal.yaml:3179-3324`) hands `Qwen3.6-35B-A3B` 19 tools and a 55-line prompt at `temperature: 0.7, presence_penalty: 1.5` (actively penalizing verbatim repetition!), caps tool bytes as a shared turn pile (`tool_repeat.py:497`, which emptied `CIP-010-4 R1` after a 181 KB payload in a 490s turn before `bc826b081`/`98d30fc46`), checks quotes only against a pooled turn-wide string bag (`compliance_quotes.py:180,190`) that misses cross-side misattribution, negation inversions, `ANY_OF` choice narrowing (`Part 2.3`), and verbatim policy restatements of the standard (`Part 5.2`), and ships failed checks with a trailing disclaimer `[code][history]`.

3. **Why neither 2026-12-08 research note solved the problem:**
   - `docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md` kept the 4-hour cold-start open-ended LLM loop and flat-bag substring quote filter, proposing only tail verdict tweaks (several already merged in `784b5a38c` and `98d30fc46`).
   - `docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` proposed a conventional "Detection-First Stage 0" SOC funnel (Sigma/ESCU -> LLM triage), making static signatures the primary front door—always behind novel attacks and non-signature data classes—without closing the Bully/CROGL compounding loop.

**The Carbon Design:** Both modules are instances of **one new neuro-symbolic architecture** that nobody ships today:
> **Conformal Multi-Channel Seeding (Signatures + Learned Normal + Bilateral Cousins) $\rightarrow$ Conductance-Bounded Graph Assembly $\rightarrow$ Bounded Native-Data Model Investigation/Judgment $\rightarrow$ Multi-Gate Hallucination-Bin Falsification $\rightarrow$ Bilateral Compounding Memory.**

No single method is the gatekeeper. Signatures are cheap priors whose weights decay when disproven; statistical baselines and four-axis cousins surface zero-signature attacks and near-benign mimicry; deterministic graphs hold cross-session state without schema normalization; the local LLM does only what LLMs excel at (forming/testing competing explanations over native data and aligning multi-clause semantics); deterministic code + a sub-gigabyte span-entailment encoder enforce the hallucination bin; and every proven positive *and* recorded negative reshapes the very next run.

---

# PART I — THREAT HUNTING MODULE (`portal/modules/security/`)

## 1. Code Walk & Git-History Post-Mortem

### 1.1 Pipeline Surface Used by Hunt (`portal/platform/inference/router/`)

- **Client-tool pass-through (`non_streaming.py:1369`, `streaming.py:3325`, `handlers.py:1715`, `preinject.py:750-764`):** `investigator/jobs.py:_pipeline` (`line 308`) posts non-streaming chat completions to `:9099/v1/chat/completions` with `portal_client_tools_only: True` `[code]`. The Pipeline strips its own MCP tool schemas, skips `apply_tool_byte_budget` (because `investigator` executes `query`, `trace`, `more`, and terminal tools locally inside `review-mcp` on `:8943`), and routes directly to `security-investigator` / `security-reviewer` (`Qwen4-35B-A3B-oQ4e-mtp` on oMLX `:8085`, `context_limit: 262144`, `config/portal.yaml:2946-2997`) `[code]`.
- **Prompt-window guard (`context_budget.py:38-89, 709`):** Estimates tokens at `3.5` chars/token for oMLX (`line 40`), trims oldest tool messages first with `_MARKER` (`line 51`) if a turn ever exceeds the 262k window, and raises `ContextOverflowError` (`line 59`) rather than silently dropping the system prompt `[code]`.
- **Capacity cascade (`non_streaming.py:184-258`):** `is_omlx_capacity_refusal` (`line 184`) and `investigator/loop.py:capacity_refusal` (`line 86`) detect oMLX HTTP 400/507 prefill memory guard refusals so parallel sessions wait or free idle Ollama residents rather than crashing a multi-hour hunt `[code]`.

### 1.2 Today's Live Hunter (`portal/modules/security/core/investigator/`)

- **Orchestration & Cold Partitioning (`team.py:252-358, 877-1155`, `jobs.py:36-39, 158-355`):**
  - `review_mcp.py:170` (`investigation_start`) calls `jobs.start` (`jobs.py:596`) with defaults `DEFAULT_QUERY_BUDGET = 25`, `DEFAULT_LEAD_BUDGET = 40`, `DEFAULT_PARTS = 6`, `DEFAULT_PARALLEL = 4` `[code]`.
  - `team.py:bootstrap` (`line 252`) runs `source.census(window)` (`evidence_splunk.py:621`: five `tstats` counts by `index, sourcetype` and `index, host` before/inside window) and `source.parts(window, most)` (`evidence_splunk.py:700`: `tstats count by host sourcetype`, partitioned by `spl_estate.parts` in `grouping.py`) `[code]`.
  - Each part launches a cold `investigate` session (`team.py:296-311`) with prompt budget `loop.prompt_budget(workspace, parallel)` (`loop.py:71`, dividing seat context across parallel workers). Workers file `finding` records (`loop.py:226`) and prose `handoff` notes `[code]`.
  - `team.py:_follow` (`line 1105`) runs up to 2 follow-up rounds (`_follow_session`, `line 877`) on uncovered notes/findings plus one `_link_session` (`line 1019`) joining two parts on the rarest shared literal token (`_link`, `line 993`). Finally, `_lead_session` (`line 314`) reads truncated prose notes (`_opening`, `line 343`) and files up to 12 `case` records (`loop.py:147`) `[code]`.
- **Query Execution, Confinement & Compaction (`evidence_splunk.py:584-700`, `spl_guard.py:8-78`, `render.py:11-145`, `loop.py:704-730`):**
  - `spl_guard.py` enforces a strict read-only SPL command allowlist at every pipeline stage (`READ_ONLY`, `lines 9-23`) and refuses `datamodel`, `lookup`, `inputlookup`, `collect`, `script`, and subsearch index escapes (`c4ab7daa7`); `evidence_splunk.py:_scope` (`line 776`) intersects every search with the permitted index universe `[code]`.
  - `trace` (`evidence_splunk.py:655`) runs a free exact-token lookup across `[window.start - MAX_HISTORY_SECONDS, window.end)` returning `host, index, sourcetype, before, inside, first, last, before_days` (`lines 662-671`) `[code]`.
  - `render.py` renders whole numbered rows (~9,000 chars/page, single row capped at 16,000 chars); `more(N)` pages for free (`loop.py:129, 777`). When session history exceeds `context_bytes`, `loop.py:_fit` (`line 704`) shrinks older tool outputs to 240 characters + `more(N)` and eventually drops whole oldest exchanges `[code]`.
- **Adversarial Challenge & Verdict Algebra (`challenge.py:163-600`):**
  - Spawns 3 challengers per case (`config/portal.yaml:2937-2944`, 12 queries each, parallel 3). Each challenger submits `ruling(finding, outcome, evidence, because, steps)` (`loop.py:259-326`) `[code]`.
  - `_counted` (`challenge.py:438-456`) keeps a case-level ruling only if `loop.grounded` (`loop.py:948`: cited result IDs belong to that challenger's own shown query rows, never empty searches) and `loop.bears` (`loop.py:1138`: shown rows contain case/step activity tokens) pass `[code]`.
  - **Remaining structural defects verified at `HEAD` (`challenge.py:329-544`):**
    1. `_verdict` (`line 523`) passes the **unfiltered `roster`**—not `counted`—into `_step_tally` (`line 389`), so an ungrounded challenger ruling still shifts `step_hostile` / `step_ordinary` inside `_where` (`line 346`) `[code]`.
    2. `_hostile_majority` (`lines 329-335`) escalates an `"ordinary"` lead claim directly to `"act"` whenever **any single step** has `contradict > support` (`any(map(_broken, steps))`, `line 332`) `[code]`.
    3. `_outcome_gate` (`lines 494-514`, landed in `784b5a38c`) checks `outcome in {"effect", "possible"}` majority, but does **not** verify that the shown rows form a connected entity path across the case's steps `[code]`.
- **Deterministic Replay (`replay.py:23-180`):**
  - `_Recording` replays recorded SPL answers and model completions, verifying `request_digest(messages, tools) == turn["request_sha256"]` (`line 114`) and `record["digest"] == record_digest(record)` (`line 157`, reseal bug fixed in `915cd0cb6` and `5a258fdbe`) `[code][history]`.

### 1.3 Earlier Hunts Still in the Tree (`core/hunt/`, `core/bully/`, `core/review/`) & Detection Tooling

- **Generation 3 — `portal/modules/security/core/hunt/` & `notables/` (retired from `review_mcp.py` in `bf2f7a969` / `a0f8f3f89`, Dec 3–5, 2026):**
  - *What it got right:*
    - `baselines.py:22-110`: Parameter-free FFT Pearson autocorrelation (`_correlations`, `cycle_lag`) and majority-gap timeline episode segmentation (`_split_at_majority`) with zero hardcoded periods or dataset thresholds `[code]`.
    - `graph.py:25-120`: Schema-free token extraction matching Splunk 9.4 `segmenters.conf` major breakers (`_MAJOR_SPEC`, `values`, `is_term`) and bounded co-occurrence `Node`/`Edge` accumulation (`hours`, `hosts`, `degree`, `EventRef`) `[code]`.
    - `notables/parse.py` (`F1` colon-body KV parser, `BOTSV2_DIAGNOSIS.md:141`), `notables/misfit.py` (structural template-outlier miner), `notables/knowledge.py:27-58` (`PROOF_INDEXES` hard wall preventing sealed/proof indexes from entering training knowledge), `notables/similar.py:76-120` (ROC-AUC self-calibrating knowledge retrieval via Pipeline `:8946` embeddings), and `notables/verdicts.py:21-100` (indicator-stripped analyst feedback with 180-day recency half-life) `[code]`.
  - *Why it failed live:*
    1. Fixed estate-divided read census (`notables/behaviours.py:69, 784-787`, `BEHAVIOUR_TOTAL_EVENTS = 400_000` divided by `sources × 12` windows) read only 0.11% of `botsv2` (306k / 266.5M events), missing 21 of 24 key artefacts (`docs/hunt/BOTSV2_DIAGNOSIS.md:20-31`) `[history]`.
    2. Per-source localization without a shared `(sourcetype, host, _time)` cache (`73d4cf815`, `23af48855`) consumed all 2,000 Splunk requests during behaviour discovery, leaving **0 requests** for alerts (`existed=0`, 282 refused notables queries, `docs/hunt/OPEN_PROBLEM_20261128_DIAGNOSIS.md:29-34, 93-135`) `[history]`.
    3. Vocabulary-tuple aggregation `(source, actor, action, object)` (`notables/behaviours.py:834-858`) starved `notables/spine.py` episodes of any episode-level generator, while `notables/spine.py:51-108` introduced hardcoded field-name maps (`_PROCESS_FIELDS`, `_FILE_FIELDS`, `_USER_FIELDS`, `_HOST_FIELDS`) `[code][history]`.
    4. Union-find case assembly (`notables/relate.py:1677-1716`) merged episodes across ubiquitous ambient entities with unweighted `CASE_WEIGHTS = (1,1,1,1,1)` and binary distinctiveness, burying compact 2-source attacks at rank 66–250 beneath 8-source ambient noise (`docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md:40-49, 93-139`) `[history]`.
- **Generations 1 & 2 — `portal/modules/security/core/bully/` & `core/review/` (Aug–Nov 2026):**
  - `bully/` mixed attack-emulation with corpus review, hardcoded a 4-sourcetype allowlist and fixed signature schema (`signatures.py`), coupled thresholds to raw embedder cosine scales, and failed calibration bands (`T2 FAIL`) `[history]`.
  - `review/` (`pipeline.py`, `funnel.py`, `calibration.py`, `knowledge.py`, `verdicts.py`, `grounding.py`) solved Bully's calibration and truth-wall flaws cleanly—introducing **conformal quantile calibration over benign slices** (`funnel.py:12-21`, `calibration.py`), **exact-only benign suppression** (`pipeline.py:18-20`, `verdicts.py:8-10`), and **reversible anchor quarantine** (`verdicts.py:12-15`)—and is still mounted on `review_mcp.py:64-166` (`review_*` tools), **completely disconnected** from `investigator/` (`investigation_*` tools on `review_mcp.py:170-231`) `[code]`.
- **Detection Tooling (`portal/modules/detection/tools/detection_mcp.py` on `:8938`, `portal/modules/security/tools/detections_mcp.py` on `:8932`, `portal/modules/security/core/siem/spl_detections.py`):**
  - Note: no `portal/modules/detections/` directory exists; the SPL library server lives at `portal/modules/security/tools/detections_mcp.py` backed by `portal/modules/security/core/siem/spl_detections.py` (`spl_detections.yaml`), while `portal/modules/detection/tools/detection_mcp.py` provides `convert_sigma` (`pySigma` -> SPL/Lucene/KQL, `lines 49-78`), `validate_sigma` (`line 82`), YARA (`lines 98-132`), and lab `query_splunk` (`line 136`) `[code]`. Neither MCP is called by `investigator/` `[code]`.

### 1.4 Bully & CROGL Ingredient Audit Against `HEAD`

| Origin | Ingredient | Status at `HEAD` | Exact Portal Location (`file:line`) & Gap |
| :--- | :--- | :--- | :--- |
| **Bully** | **Hallucination bin** (every model proposal guilty until proven) | **Has partial (case rulings); lacks staging bin & graph-path gate** | `investigator/challenge.py:438-456` (`_counted`), `challenge.py:494-514` (`_outcome_gate`), `review/grounding.py:74-100` (`verify_claims`). Missing: lead cases go straight to `record["cases"]`, `_step_tally` (`challenge.py:523`) skips `_counted`, `_hostile_majority` (`challenge.py:331`) auto-acts on 1 broken ordinary step, and no graph-path check exists. |
| **Bully** | **Recorded negatives** (failed/hardened/benign dead-ends penalize repeats) | **Has it unwired** | `review/verdicts.py:8-10` (`nothing` -> `benign_pattern` anchor), `bully/compounding.py:47-90` (`BENIGN_CLOSE` / `should_escalate_shape`), `hunt/notables/verdicts.py:21-65` (`false_positive` / `benign_expected`). Zero connection to `investigator/`—disproven cases and noisy alerts vanish when a run ends. |
| **Bully** | **Compounding knowledge** (proven outcomes become anchors for future hunts) | **Has it unwired** | `review/verdicts.py:1-20, 72-104`, `review/knowledge.py:98-110`, `hunt/notables/knowledge.py:71-120` (with `PROOF_INDEXES` wall at `lines 27-45`). `investigator/` has **zero** cross-run memory or analyst write-back tool. |
| **Bully** | **Cousins** (neighbours/variants in behaviour, time, entity, sequence) | **Has semantic 1-axis unwired; lacks 4-axis + contrastive margin** | `review/funnel.py:8-11` (`known_similar` card cosine), `hunt/notables/similar.py:18-95`, `bully/series_cousin.py`. Unwired from `investigator/`, single-axis (card text only, not cadence/graph-role/transition), and previously degraded on unseen distributions (`AUC 0.443` on `santos`). |
| **Bully** | **Cost per finding** (query/token/time ROI ledger steering target priority) | **Has partial per-run status; lacks per-finding ROI & compounding trend** | `investigator/jobs.py:499-561` (`_cost` & `_status` count challenge queries/traces/turns). Missing: prompt/thinking token burn per promoted `act` case and cross-campaign ROI prioritization. |
| **CROGL** | **Each source investigated in its native form** (no ETL / OCSF / CIM flattening) | **Has it (live)** | `investigator/evidence_splunk.py:584-720` + `spl_guard.py:8-78` query raw Splunk in native SPL; `core/hunt/graph.py:25-40` tokenizes via `segmenters.conf` without schema normalization. (Contrast `hunt/notables/spine.py:51-108`, which regressed into field-name maps.) |
| **CROGL** | **Code in control** (symbolic harness governs access, budgets, graph, verdicts) | **Has access/verdict shell; lacks Stage-0 seed & persistent graph control** | `spl_guard.py` (SPL confinement), `replay.py` (SHA-256 request/record sealing), `challenge.py:599` (`decide`). Missing: code abdicates discovery planning, cross-session entity graph state, and hypothesis prioritization to cold LLM prose. |
| **CROGL** | **The analyst deciding** (auditable trail; human owns verdict & maturation) | **Has split surface (unwired write-back)** | `review_mcp.py:170-231` lets the analyst start/read/hold `investigator` runs, while `review_mcp.py:130` (`review_verdict`) writes only to `core/review/`. No tool records an analyst verdict on an `investigator` case. |

### 1.5 Historical Failure Ledger & How the Carbon Blend Avoids Each One

| Date / Commit | What Was Tried | Why It Failed Live or Was Abandoned | How the Carbon Blend Avoids It |
| :--- | :--- | :--- | :--- |
| **2026-08 to 10-08** (`core/bully/`) | Fixed-schema signatures (`signatures.py`), 4-sourcetype allowlist, raw cosine thresholds (`cousin_engine.py`). | 56% retrieval miss (`558/988`), embedder churn broke thresholds 3 times, `T2` band crossings, 0 finished hunts. | Schema-free `segmenters.conf` tokens (`core/hunt/graph.py:33`) + 4-axis cousins + **conformal rank p-values** (`review/calibration.py`) invariant to embedder distance scale. |
| **2026-11-18** (`5628c8402`, `core/hunt/`) | Fixed 400k global event sample (`per_window=392`, newest-first) across 104 `botsv2` sourcetypes. | Sampled 0.11% of 266.5M events; 21/24 key artefacts had 0 events read (`BOTSV2_DIAGNOSIS.md`). | Server-side Splunk `tstats` burst/rarity localization + **small-source whole-read admission** ($\le 500$ window events read whole, catching 4-event `stream:smtp` spearphish) + targeted SPL queries. |
| **2026-11-19** (`080f89314`, `astra`) | Raw reads scoped by `source` string alone. | 16 `botsv2` `source` names overlapped across sourcetypes (`gacrux` shared by 11 types), corrupting provenance. | Every Stage-0 aggregate and targeted seed keys strictly on `(index, indexed_sourcetype, host)` (`evidence_splunk.py` + `7b354a55f`). |
| **2026-11-28** (`73d4cf815`, `23af48855`) | 65 per-source unbatched localization queries + in-run template re-mining before misfit collection. | Spent all 2,000 Splunk requests before alerts ran (`0` alert rows); re-mining erased the `osquery_warning` `.crypt` misfit hit (`0/6 @all`). | **One batched `tstats` per `(index, span)`** grouped by `sourcetype, host, _time` (< 10 queries total) + **hard budget reservation** (Stage 0 capped at $\le 15\%$ of query budget). |
| **2026-12-01/02** (`079983ddc`, `aa1bed326`) | Union-find case assembly (`relate.py`) scored by `sources + signals + ...` with unweighted `1.0` integers. | Ambient hubs (`SYSTEM`, DNS, DC) merged 276–795 members across 8 sources, outranking 2-source real attacks (`wheeler` top-5 purity `0.0`). | **Inverse-prevalence ($\text{idf}$) conductance damping** in `HuntGraph`: ubiquitous tokens have $\text{idf} \approx 0$ and cannot bridge components; subgraphs require low conductance + time-ordered causal edges. |
| **2026-12-03/04** (`bf2f7a969`, `fc4360b81`) | Cold model-only `investigator/` over bare census (`team.py:252`), prose handoffs (`_fit` 240-char cut). | ~4h20m wall clock; missed `2017-08-24` `invoice.zip` entry mails; split 1 attack into 4–9 cases; zero cross-hunt learning. | Stage-0 multi-channel `HypothesisPacket` seeding cuts blind exploration; run-wide `HuntGraph` links findings across parts before `_lead_session`; analyst verdicts compound into DuckDB/EG2 memory. |
| **2026-12-05 to 12-08** (`4d545b307`, `17b3df169`, `784b5a38c`) | Broad-case step rules, single-broken-step `ordinary -> act`, `_outcome_gate` without grounded step tally or path gate. | `botsv2` attack day scored `act+decide = 7` (bar `<= 6`); case 6 flipped verdicts across 4 reruns; ungrounded step votes still counted. | `_step_tally` restricted to `_counted` step-bearing citations; broken `ordinary` step routes to `decide` (never auto-`act`); **Gate G2** requires shown rows to connect case entities in `HuntGraph`. |

---

## 2. The Hunt Blend Architecture

### 2.1 End-to-End Flow Diagram

```text
  [Native Multi-Index Splunk / DuckDB Estate]        [Compounding Hunt Memory (DuckDB + :8946 EG2)]
   (raw SPL, tstats, segmenters.conf tokens)          (known_bad, known_good/negatives, rule priors w_r)
                      │                                                        │
                      ▼                                                        ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ STAGE 0 — DETERMINISTIC MULTI-CHANNEL CONFORMAL SEEDER (Code decides · 0 LLM tokens · <=15% SPL) │
│                                                                                                  │
│  ┌─────────────────────────┐  ┌─────────────────────────────┐  ┌──────────────────────────────┐  │
│  │ Channel A: Signatures   │  │ Channel B: Learned Normal   │  │ Channel C: 4-Axis Cousins    │  │
│  │ (SPL / pySigma / Alerts)│  │ • Batched tstats by         │  │ • Semantic card (:8946 EG2)  │  │
│  │ • Input prior only      │  │   (sourcetype, host, 1h)    │  │ • Cadence/FFT shape          │  │
│  │ • Weighted by empirical │  │ • 7d+ FFT cycle_lag & burst │  │ • Graph neighbourhood role   │  │
│  │   precision w_r         │  │ • Fleet median-z subtracted │  │ • Sourcetype transition motif│  │
│  │                         │  │ • Small-source whole-read   │  │ • Contrastive CousinMargin:  │  │
│  │                         │  │   (<=500 events/window)     │  │   sim(A+) - sim(A-) + mimicry│  │
│  └────────────┬────────────┘  └──────────────┬──────────────┘  └──────────────┬───────────────┘  │
│               └──────────────────────────────┼────────────────────────────────┘                  │
│                                              ▼                                                   │
│        Conformal Rank Calibration p_c(u) against estate pre-window history (scale-free)          │
└──────────────────────────────────────────────┬───────────────────────────────────────────────────┘
                                               │ Seed Particles (host, sourcetype, window, p_min, rows)
                                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ STAGE 1 — CONDUCTANCE-BOUNDED ENTITY & SEQUENCE GRAPH (Code decides · persistent across run)     │
│  • Tokenizes seed rows via Splunk segmenters.conf major breakers (zero field-name maps)          │
│  • Weights token nodes by estate inverse prevalence: idf(v) = log(N_host_hours / (1 + df(v)))    │
│  • Diffuses -log(p_min) across time-ordered co-occurrence & transition edges (ambient hubs=0)    │
│  • Exact repeats of analyst-confirmed benign_pattern suppressed (suppress_benign="exact_only")   │
│  • Emits top-K ranked HypothesisPackets + reserves 1 Blind-Spot Explorer slot for quiet sources  │
└──────────────────────────────────────────────┬───────────────────────────────────────────────────┘
                                               │ Ranked HypothesisPackets + Shared HuntGraph handle
                                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ STAGE 2 — HYPOTHESIS-LED NATIVE INVESTIGATOR (Model decides SPL pivots · Code bounds & records)  │
│  • Slots 1..K-1 test competing explanations (H1 attack vs H0 benign/blocked) per HypothesisPacket│
│  • Slot K sweeps unseeded low-volume sourcetypes & cross-part high-idf bridge tokens             │
│  • Every shown query/trace row updates HuntGraph live with (token, session, R#, time, host, st)  │
│  • Lead session receives pre-linked HuntGraph components -> 1 connected intrusion = 1 case       │
│  • Every filed case enters record["hallucination_bin"] (status="unproven", guilty until proven)  │
└──────────────────────────────────────────────┬───────────────────────────────────────────────────┘
                                               │ Unproven Cases in Hallucination Bin
                                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ STAGE 3 — GROUNDED ADVERSARIAL CHALLENGE & PROMOTION GATES (Model challenges · Code decides)     │
│  • 2 challengers probe native Splunk in parallel; 3rd spawns ONLY on split/uncovered step (~-25%)│
│  • Gate G1 (Grounded Steps): _step_tally counts ONLY _counted step-bearing rows; broken ordinary │
│             step -> decide (never auto-act)                                                      │
│  • Gate G2 (Graph Path): cited shown rows in window must connect the case's focal entities       │
│  • Gate G3 (Effect/Reachability): majority outcome in {effect, possible}; blocked/failed -> none │
│  • Gate G4 (Signature Non-Authority): Stage-0 rule hit without post-hit graph edge cannot act    │
└──────────────────────┬───────────────────────┴────────────────────────┬──────────────────────────┘
                       │ Promoted: act / decide                         │ Demoted: ordinary / bin
                       ▼                                                ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ STAGE 4 — ANALYST VERDICT & BILATERAL COMPOUNDING MEMORY (Analyst decides · Code compounds)      │
│  • Analyst records investigation_verdict (confirmed_attack | benign_expected | false_positive)   │
│  • Indicator-stripped motif (segment card + cadence + transition spine) embeds via :8946 EG2     │
│  • Positives -> known_bad anchors (next hunt catches cousins); Negatives -> known_good anchors   │
│    + decay noisy signature weight w_r; reversals quarantine prior anchors; ROI ledger updated    │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Decision Boundary: Where Code, Model, and Analyst Decide

| Stage / Decision | Who Decides | Mechanism & Why |
| :--- | :--- | :--- |
| **Index confinement, read-only SPL, request/byte budgets** | **Code** (`spl_guard.py`, `evidence_splunk.py`, `loop.py`) | Deterministic intersection with allowed indexes; Stage 0 capped at $\le 15\%$ of total Splunk searches so investigator/challenger reads never starve. |
| **Normal baseline, conformal p-values, benign exact-repeat suppression** | **Code** (`baselines.py`, `calibration.py`) | FFT `cycle_lag`, fleet median-z subtraction, empirical quantile $p_c(u)$ on pre-window history, and `exact_only` hash/token containment against `benign_pattern` anchors. |
| **Graph assembly & `HypothesisPacket` ranking** | **Code** (`HuntGraph` evolving `core/hunt/graph.py`) | $\text{idf}$-weighted Personalized PageRank / prize-collecting subgraph extraction ranked by $\text{ROI} = \frac{-\log p_{\min} \cdot \text{coherence}}{\text{estimated\_queries} \cdot \text{defense\_penalty}}$. |
| **Which SPL queries to ask & which competing hypotheses to test** | **Model** (`Qwen4-35B-A3B` on `security-investigator`) | Local LLM translates `HypothesisPacket` anomalies, cousin resemblances, and raw native schemas into discriminating SPL queries and narrative `case` steps. |
| **Adversarial falsification queries & step outcome reading** | **Model** (`security-reviewer` challengers) | Challengers independently query Splunk for benign explanations, missing prerequisites, or proof of failure/block (`outcome: effect | possible | none`). |
| **Promotion out of `hallucination_bin` to `act` / `decide` / `ordinary`** | **Code** (`challenge.py:decide` Gates G1–G4) | Models never vote a case directly into `act` without passing grounded step citation (G1), shown-row `HuntGraph` connectivity (G2), non-`none` effect majority (G3), and signature non-authority (G4). |
| **Final disposition & durable knowledge write-back** | **Analyst** (`review_mcp.py:investigation_verdict`) | Human confirmation writes durable `known_bad` / `known_good` anchors (outside `PROOF_INDEXES`); automated challenge rejections write lower-tier `system_negative` priors with recency decay. |

### 2.3 How a Zero-Signature Novel Attack Gets Surfaced (Learning + Cousins, Not Rules)

Consider an attack for which **zero Sigma or SPL detections exist**—for example, `botsv2` `fruitfly` (`eidk.duckdns.org` DNS C2 + `.crypt` file encryption in `osquery_warning`) or `2017-08-24` quiet email spearphish (`4` `stream:smtp` events carrying `invoice.zip` $\rightarrow$ endpoint execution $\rightarrow$ outbound `stream:ftp`):

1. **Channel A (Signatures)** emits `0` hits. Nothing blocks or down-ranks the window because Channel A is an additive prior, never a filter.
2. **Channel B (Learned Normal)** executes one batched `| tstats count where index=botsv2 by sourcetype host _time span=1h` over `[window.start - 7d, window.end)`.
   - Low-volume active pairs (`stream:smtp`, `osquery_warning`, `stream:ftp` with $\le 500$ events in the 24h window) qualify for **small-source whole-read admission**: code reads their window rows in 1 bounded query each (fixing the 400k global denominator floor that previously gave `stream:smtp` and `osquery_warning` 0 sampled rows!).
   - On high-volume `stream:dns` (1.19M events), `baselines.py:cycle_lag` + localized burst-bucket sampling (`hunt-open-kimi` / `hunt-open-neon` fleet-median-z subtracted hourly peaks) spots a host exhibiting a newly emerged periodic cadence ($p_{\text{normal}} = 0.002$).
3. **Channel C (4-Axis Cousins)** embeds the `segmenters.conf` token cards of those localized rows via EmbeddingGemma 2 (`:8946`) and scores `(semantic, cadence, graph-role, sourcetype-transition)`:
   - Even if the domain (`eidk.duckdns.org`) and filename (`invoice.zip` / Hangul `.hwp`) were never seen before, **Transition Cousin** sees the host-local sourcetype transition `(stream:smtp -> sysmon/winregistry -> stream:ftp)` matching the abstract cross-source transition motif of prior staging campaigns, OR **Contrastive CousinMargin** sees an endpoint process behaving like a **divergent cousin of known-good** (an ordinary user workstation suddenly exhibiting periodic beacon dispersion $\sigma^2/\mu \ll 1$ unlike its 7-day self-baseline).
   - If the estate has zero prior knowledge store (cold boot), conformal `p_normal` alone promotes the anomaly with an explicit `AbsenceReceipt` (`NOVEL`, borrowing `review/pipeline.py:16`).
4. **Stage 1 (`HuntGraph`)** extracts `segmenters.conf` tokens from the seed rows. High-$\text{idf}$ tokens (the target workstation host, recipient user, rare archive/domain token) have high $\text{idf}$, while `botsv2` ambient domain controllers and DNS resolvers have $\text{idf} \approx 0$. Diffusion connects the `stream:smtp` attachment, host persistence, and outbound `stream:ftp`/`stream:dns` into **one high-prize, low-conductance `HypothesisPacket`**.
5. **Stage 2 & Stage 3** assign Investigator Slot 1 directly to that `HypothesisPacket` on turn 1. The investigator pivots across the exact timestamps in native SPL, proves the multi-stage chain with numbered rows, places the unified case in `hallucination_bin`, and passes Gates G1–G3 to `act`.

### 2.4 How a Signature Hit Is Treated (A Lead to Prove, Never a Verdict)

Consider a noisy or blocked signature hit—such as 576 denied AWS `RunInstances` calls by `web_admin`, failed external SSH password guessing on `eridanus`, or blocked perimeter firewall scans from `45.77.65.211`:

1. **Stage 0 Channel A** matches the SPL/Sigma pattern and emits a `SeedParticle` weighted by the rule's historical precision $w_r = \frac{\text{TP}_r + 1}{\text{TP}_r + \text{FP}_r + 2}$. It **cannot** emit a case, a finding, or a verdict.
2. **Stage 1 (`HuntGraph`)** builds a `HypothesisPacket` centered on the signature's entities and checks whether any anomalous host/process/network edges radiate from those entities in $[t_{\text{hit}}, t_{\text{hit}} + 4\text{h}]$. If the graph degree outside the perimeter sourcetype is zero, the packet notes `post_hit_graph_edges: 0`.
3. **Stage 2 (Investigator)** receives the packet with explicit falsification instructions: *"A detection pattern matched at [R_seed]. Test whether any downstream state change, successful authentication, or code execution followed, or whether all attempts failed/were blocked."*
4. **Stage 3 (Hallucination Bin Gates G3 & G4):**
   - Challengers verify in native SPL that every attempt returned `AccessDenied` / failed login / firewall drop (`outcome = "none"`), and `HuntGraph` shows zero connected downstream host-effect rows (Gate G2 & G4).
   - Even if the lead session mistakenly filed the activity as hostile (or filed it as `ordinary` and one challenger quibbled over a step), **Gate G1** prevents single-broken-step `ordinary -> act`, **Gate G3 (`_outcome_gate`)** demotes `outcome == "none"` out of `act`, and **Gate G4** forbids any Stage-0 signature hit without a verified post-hit causal edge from reaching `act`.
5. **Stage 4 (Compounding Memory)** records the disproven hit as a negative outcome against `(rule_id, target_role, sourcetype)`, decaying $w_r$ so future hunts spend fewer queries re-chasing the same blocked scanner—unless that scanner IP suddenly gains a second-hop internal edge in `HuntGraph` (a structural cousin divergence, which immediately spikes $p_{\text{cousin}}$!).

---

## 3. What's New in the Hunt Blend (and Proven Bits Borrowed)

### 3.1 What Has No Published Equivalent

1. **Bilateral Contrastive Cousin Field with "Mimicry Divergence" (`sim(A+) - sim(A-)` + `exact_only` benign suppression):** Published provenance IDSs ([KAIROS](https://arxiv.org/abs/2308.05034), [UNICORN](https://www.ndss-symposium.org/ndss-paper/unicorn-runtime-provenance-based-detector-for-advanced-persistent-threats/)) model only deviation from benign training graphs; published similarity hunters (`core/bully/`, vector-RAG SOCs) match only proximity to `known_bad`. Combining **four schema-free cousin axes** (semantic card, FFT cadence, graph role, cross-source transition) with a **contrastive margin against recorded negatives**—where exact repeats of analyst-closed benign patterns are silenced, while *structural cousins that diverge in target or sequence from a benign pattern* are boosted—has no published equivalent in open literature `[reasoned]`.
2. **Conformal Multi-Channel Fusion Feeding an LLM Hypothesis Loop with a Code-Enforced Graph-Path Hallucination Bin:** Conformal anomaly detection ([Laxhammar & Falkman, IEEE TPAMI 2014](https://ieeexplore.ieee.org/document/6636293)) has been applied to raw numerical IDS streams, and LLM agents have been applied to alert triage ([Elastic Security Labs, Aug 2026](https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents)) or SQL CTF graphs ([ExCyTIn-Bench, arXiv:2507.14201](https://arxiv.org/html/2507.14201v2)). No published system fuses conformal p-values across signatures, FFT baselines, and contrastive cousins into $\text{idf}$-conductance subgraphs to seed a native-SPL LLM investigator, and then gates LLM promotion on **deterministic shown-row graph connectivity** `[reasoned]`.
3. **Bayesian Signature Decay Coupled to Adversarial LLM Falsification:** Every shipping SIEM/SOAR treats detection rules as static boolean triggers until a human edits YAML. Using grounded challenger falsifications and analyst `false_positive` verdicts to multiplicatively decay a signature's seed priority $w_r$ while preserving override on multi-hop graph edges is unique to this blend `[reasoned]`.

### 3.2 Proven Bits Borrowed & Exact Portal Targets

| Proven External / Internal Bit | Published / Measured Evidence | Concrete Portal Target (`file:fn`) |
| :--- | :--- | :--- |
| **Cyber Defense Benchmark** ([Chona et al., arXiv:2604.19533](https://arxiv.org/abs/2604.19533)) | Frontier LLMs (Claude Opus 4.6 best) achieve only **3.8% event recall** on cold open-ended Windows log hunting without hypotheses `[published]`. | `investigator/team.py:bootstrap` (`line 252`) — replaces cold 6-part census slicing with Stage-0 `HypothesisPacket` seeding + 1 explorer slot. |
| **ExCyTIn-Bench** ([Wu et al., arXiv:2507.14201](https://arxiv.org/html/2507.14201v2), [microsoft/SecRL](https://github.com/microsoft/SecRL)) | Incident-graph path reward (best `o4-mini` **0.368**, 8B models near 0, `Llama4-Mav-17B` **0.29**) proves path connectivity is deterministically gradable `[published]`. | `investigator/challenge.py:_verdict` (`line 517`) — adds **Gate G2** requiring cited shown rows to connect the case's named entities in `HuntGraph`. |
| **NoDoze** ([Hassan et al., NDSS 2019](https://www.ndss-symposium.org/ndss-paper/nodoze-combatting-threat-alert-fatigue-with-automated-provenance-triage/)) & **KAIROS** ([Cheng et al., IEEE S&P 2024, arXiv:2308.05034](https://arxiv.org/abs/2308.05034)) | Inverse historical edge-frequency diffusion & temporal provenance subgraph compression cut alert false alarms by >80% on DARPA TC `[published]`. (Do not vendor KAIROS GNN.) | `core/hunt/graph.py:81` (`Graph`) — adds $\text{idf}(v)$ hub damping and conductance-bounded 2-hop diffusion to replace `notables/relate.py:1677` union-find mega-cases. |
| **Elastic Self-Correcting Triage** ([Elastic Security Labs, Aug/Dec 2026](https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents), [kibana#247965](https://github.com/elastic/kibana/pull/247965)) | Adding rule context + 30d closure reasons lifted analyst verdict agreement from **60% to 92%**; uncited alert IDs are dropped deterministically `[published]`. | `investigator/challenge.py:_step_tally` (`line 389`) & `team.py:bootstrap` — injects prior benign/attack cousin closures into `HypothesisPacket` and drops ungrounded step votes. |
| **Bully** ([Andy Gill, blog.zsec.uk/bullyingllms](https://blog.zsec.uk/bullyingllms/)) | Gate-0 `hallucinations/` bin disproved 6/6 early false leads; known-defence DB + FAISS RAG compounded 15+ campaigns to 2 Go stdlib CVEs (`CVE-2026-33809`, `CVE-2026-33812`) + OEM 0-day `[published]`. | `investigator/loop.py:_case_arguments` (`line 422`), `challenge.py:decide` (`line 599`), `review_mcp.py` — stages every case in `hallucination_bin`, decays noisy rules/defenses, tracks ROI in `jobs.py:_cost` (`line 499`). |
| **CROGL** ([crogl.com](https://crogl.com), US Patent `US12277177B1`) | Neuro-symbolic knowledge graph queries SIEM/EDR/cloud logs *in situ* without ETL/OCSF normalization; no public hunt recall number (`unverified`) `[published]`. | Keeps `evidence_splunk.py` native SPL + `core/hunt/graph.py:33` `segmenters.conf` tokens; **deletes** `hunt/notables/spine.py:51-108` field-name maps. |
| **PEAK Framework** ([Bianco / Splunk SURGe, 2023](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html)) & **Nebulock ATHF** ([GitHub, MIT](https://github.com/Nebulock-Inc/agentic-threat-hunting-framework)) | Separates baseline discovery from Actor/Behaviour/Location/Evidence hypothesis falsification; no benchmark score (`unverified`) `[published]`. | `investigator/loop.py:instructions` (`line 329`) & `challenge.py:_hostile_majority` (`line 329`) — separates ordinary baseline notes from falsifiable hostile hypotheses. |
| **SigmaHQ / pySigma** ([pySigma, LGPL-2.1](https://github.com/SigmaHQ/pySigma)) & **Splunk ESCU** ([splunk/security_content, Apache 2.0](https://github.com/splunk/security_content)) | Industry-standard deterministic SPL/Sigma compilation; no single open-hunt F1 (`unverified`) `[published]`. | `detection/tools/detection_mcp.py:57` + `siem/spl_detections.py:33` — wired ONLY as Stage-0 Channel A seed priors ($w_r$), never as verdict rules. |
| **Drain3** ([logpai/Drain3, MIT](https://github.com/logpai/Drain3)), **Hayabusa / Chainsaw / OpenSearch Security Analytics / AiSOC** | Drain3 streaming template miner; EVTX scanners; SIEM rule engines; replay ledger `[published]`. | **Changes nothing:** Portal already has `hunt/notables/parse.py` + `misfit.py` for template outliers, queries live Splunk (not offline EVTX), and has `investigator/replay.py`. |

---

## 4. Constraints Verification (Hunt)

1. **Runs on a 64 GB Mac with local models:**
   - Resident LLM: `Qwen4-35B-A3B-oQ4e-mtp` on oMLX (`:8085`) uses **~23.5 GB** unified memory (`21.9 GiB` load-guard budget) `[history]`.
   - Platform embedder: EmbeddingGemma 2 (`:8946`, 768d `sentence-transformers`) is already always-on host-native (< 1.5 GB) `[code]`.
   - Stage 0 (`tstats` + FFT `numpy.fft.rfft` in `baselines.py:28`) and Stage 1 (`HuntGraph` in Python + DuckDB cousin vector scan in `notables/knowledge.py`) take **< 500 MB RAM** and zero GPU prefill `[code][reasoned]`.
   - Both `security-investigator` and `security-reviewer` share the single resident `Qwen4-35B-A3B` checkpoint so two 20+ GB models never co-reside during a hunt (total active footprint ~26 GB / 64 GB, leaving >35 GB for KV cache, macOS, Docker MCPs, and Splunk HTTP buffers) `[reasoned]`.
2. **Real multi-index Splunk, investigated blind; keys grade only afterwards:**
   - `evidence_splunk.py:_scope` (`line 776`) and `spl_guard.py` run unmodified over multi-index Splunk.
   - `PROOF_INDEXES` (`hunt/notables/knowledge.py:27-45`) + `live/hunt/run.py:51-65` keep answer keys strictly in the post-run scorer (`_key_score`) and block any `PROOF_INDEXES` run from writing back into Compounding Memory unless explicitly promoted from a non-proof production estate `[code]`.
3. **Zero hand-written attack shapes, field-name maps, or word lists in the decision path:**
   - Tokenization uses Splunk's syntactic `segmenters.conf` major breakers (`core/hunt/graph.py:25-40`).
   - Entity hubs are suppressed mathematically via corpus $\text{idf}(v)$, never stopword lists.
   - `hunt/notables/spine.py:51-108` (`_PROCESS_FIELDS`, `_USER_FIELDS`, etc.) is **deleted/excluded**, never imported.
   - Stage-0 signatures (`spl_detections.py` / `pySigma`) are optional Channel A seed inputs whose hits cannot pass Gate G4 without independent causal graph evidence.
4. **Deterministic code covers access, limits, evidence, and failure handling:**
   - Access: `spl_guard.py` + `evidence_splunk.py` index confinement.
   - Limits: Stage 0 capped at $\le 15\%$ of run search budget; per-session query, trace, byte (`loop.prompt_budget`), and wall-clock (`_CENSUS_SECONDS`, `CALL_SECONDS`) caps; oMLX 400/507 prefill backoff (`loop.py:86`).
   - Evidence & Replay: Every Stage-0 seed query, `HuntGraph` snapshot hash, LLM turn SHA-256, and Gate G1–G4 calculation is recorded in `record.json` and re-derived offline by `replay.py:151`. If `:8946` EmbeddingGemma 2 is unreachable, Channel C degrades cleanly (`21552756b` pattern) and logs `channel_c_degraded: true` in the receipt while Channels A and B continue.

---

## 5. Build Order — Sub-Day Live-Provable Slices (Hunt)

Every slice is provable live in **< 1 day** against:
1. **`botsv2` attack day** (`2017-08-24` to `2017-08-25`),
2. **`botsv2` quiet day** (`2017-08-21` to `2017-08-22`), and
3. **One unseen source/estate** the design never tuned on (e.g., `hb_cloudobs_aws` AWS CloudTrail or `botsv3` `2018-08-20` multi-source cloud+endpoint).

### Slice H1 (Highest Signal Soonest — < 2 hours, zero new LLM calls on held record + 1 live check): Hallucination-Bin Gates G1–G3 & Persistent `HuntGraph` Over Shown Rows
- **What changes:**
  - In `portal/modules/security/core/investigator/challenge.py`: point `_step_tally` (`line 523`) at `_counted` step-bearing rulings only; change `_hostile_majority` (`line 331-332`) so a broken step on an `ordinary` claim routes to `"decide"` instead of `"act"`; stage all lead cases in `record["hallucination_bin"]` and promote to `act` only when **Gate G2** passes (tokens extracted via `core/hunt/graph.py:values` from the case's cited `loop._shown_rows` inside `[window.start, window.end)` connect the case's named entities after $\text{idf}$ ambient-hub pruning).
  - Add adaptive 3rd-challenger early quorum (`challenge.py:_append`): run 2 challengers first; spawn challenger 3 only when the first 2 disagree on `finding`/`outcome` or leave a step uncovered (~25% challenge speedup, already verified offline in history).
- **Keeps / Deletes:** Keeps `investigator/` (`team.py`, `loop.py`, `evidence_splunk.py`, `replay.py`) and `core/hunt/graph.py` (`values`, `Graph`). Touches zero retired `notables/` modules.
- **Live proof (< 1 day):**
  1. Re-decide the held `botsv2` 4-hour `attack.json` record offline in seconds: Case 1 retains `7/7` key items as `act`, while failed/unconnected cases drop out of `act` (`act+decide <= 6`).
  2. Run `live.hunt` on `botsv2` quiet day (`2017-08-21`): `act <= 1` and `replay == "re-derived consistently"`.

### Slice H2 (< 1 day): Stage-0 Conformal Seeder (Channels A + B) + Graph-Guided `bootstrap` & Lead Case Merging
- **What changes:**
  - Build `investigator/seeder.py` calling **one** batched `tstats count by sourcetype host _time span=1h` over `[window.start - 7d, window.end)` (`evidence_splunk.py`), scoring per-(sourcetype, host) bursts via `core/hunt/baselines.py` (`cycle_lag`, episode burst) with fleet median-z subtraction, admitting active small sources ($\le 500$ window events, e.g. `stream:smtp`) for 1 whole-window read, and running bounded Channel-A SPL priors (`siem/spl_detections.py` / `detection_mcp.py:convert_sigma`) within $\le 15\%$ of the run's query budget.
  - Calibrate Channel A & B scores to conformal p-values (`review/calibration.py`), diffuse across `HuntGraph` ($\text{idf}$-damped), and feed top-$K-1$ `HypothesisPacket`s + 1 Blind-Spot Explorer slot into `team.py:bootstrap` (`line 252`). Feed `HuntGraph` connected finding components into `team.py:_lead_session` (`line 314`) + **Gate G4** (signature hit alone cannot `act`).
- **Keeps / Deletes:** Wires `core/hunt/baselines.py`, `core/hunt/graph.py`, `review/calibration.py`, and `siem/spl_detections.py` into `investigator/`. **Deletes** unreachable `core/hunt/notables/relate.py`, `merge.py`, `spine.py` (with its field-name maps), `behaviours.py`, `run.py`, `product_jobs.py`, and `core/hunt/investigate.py` / `order.py` / `ranking.py`.
- **Live proof (< 1 day):** `live.hunt` on `botsv2` attack day (`2017-08-24`, testing whether small-source whole-read recovers the previously missed 4 `stream:smtp` `invoice.zip` mails and consolidates the multi-host intrusion into Case 1 in < 2.5h), `botsv2` quiet day (`act <= 1`), and unseen `hb_cloudobs_aws` CloudTrail window.

### Slice H3 (< 1 day): Channel-C Four-Axis Contrastive Cousins + Bilateral Compounding Memory & ROI Ledger
- **What changes:**
  - Wire `review/knowledge.py` + `hunt/notables/knowledge.py` (`PROOF_INDEXES` wall) + `:8946` EmbeddingGemma 2 into Stage-0 Channel C: compute `CousinMargin` across `(semantic_card, cadence_signature, graph_role, sourcetype_transition)` with `suppress_benign="exact_only"` and mimicry-divergence boosting.
  - Add `investigation_verdict` to `portal/modules/security/tools/review_mcp.py` (unifying `review_verdict` and `investigation_*`), writing indicator-stripped `known_bad` and `known_good` anchors (`hunt/notables/verdicts.py` + `review/verdicts.py` quarantine-on-reversal), decaying noisy Channel-A rule weights $w_r$, and recording per-finding token/query/time ROI in `investigator/jobs.py:_cost`.
  - Retire orphaned `core/bully/` script-only graders (`cousin_engine.py`, `loop_grader.py`, `orchestrator` emulation loop) once `review/` references are inlined.
- **Live proof (< 1 day):** Two-run compounding proof on a non-proof estate + blind generalization check on `botsv2` attack/quiet days and unseen `hb_cloudobs_aws`: verify run 2 after recording `benign_expected` / `false_positive` verdicts suppresses exact repeats, decays noisy rule queries, reduces cost-per-finding, and still surfaces a structural cousin attack (`act+decide <= 6`, `7/7` key items).

---

# PART II — REGULATORY COMPLIANCE MODULE (`portal/modules/compliance/` + `portal/platform/inference/router/`)

## 6. Code Walk, Register Probe & Critique of the Candidate Blended Brief

### 6.1 Code Walk & Git-History Post-Mortem (`portal/modules/compliance/` + Router)

- **What the deterministic compliance core already has (`portal/modules/compliance/core/`):**
  - **Canonical Store & Bitemporal Register (`cip_register.py`, `repository.py`, `search_service.py`, `reading_assembly.py`, `oscal_export.py`):** Exact address resolution before hybrid ranking (`search_service.py:332-342`), bounded 6,000-char reads with stated clips (`compliance_mcp.py:1813`), 12,000-token conformance packets (`compliance_mcp.py:2195-2273`), and deterministic OSCAL 1.2.3 export (`44fdc8eb2`, `b01840db8`) `[code][history]`.
  - **Typed Policy Graph (`policy_graph.py:1-110`):** Implements the [GraphCompliance (arXiv:2510.26309)](https://arxiv.org/abs/2510.26309) taxonomy—typing every register node deterministically into `premise` (definitions/GTB/topics, never judged), `meta_cu` (applicability predicates, evaluated first), and `actor_cu` (deontic obligations), plus `REFERS_TO` reference closure `[code]`.
  - **Source-Anchored Obligation Decomposer (`obligations.py:51-457`):** Splits duty text into `ObligationAtom` records with verbatim offsets, `ALL_OF`/`ANY_OF`/`SINGLE` logical expressions (`expression_for`, `line 355`), modality inheritance, and cadence regexes `[code]`.
  - **Direction-Aware Constraint Algebra (`constraints.py:16-90`, `intentionality.py:33-90`):** Compares parsed `Quantity(value, unit, qualifier)` values with explicit direction (`max_interval`: shorter internal interval = `MORE_RESTRICTIVE` = compliant; `min_retention`: longer internal retention = `MORE_RESTRICTIVE`; mixed units = `INCOMPARABLE`, never guessed) `[code]`.
  - **Inverse Quote Resolver & Single Answer Contract (`citation_by_quote.py:65-145`, `answer_contract.py:48-135`):** `resolve_quote(repo, quote)` maps any normalized verbatim span back to **every `section_id` and `logical_id` containing it**, eliminating 20-hex `slice_id` transcription failures (`citation_by_quote.py:11-18`); `AnswerContract` provides one canonical mapping of section IDs to `side` (`regulatory`, `operator`, `operator_note`) `[code]`.
  - **Compounding Precedent Surfaces (`notes.py`, `mapping_store.py`, `contradictions.py:44-90`, `review_queue.py`):** `scan_contradictions` detects `relation_conflicts`, `rejected_contradictions` (machine claim vs human-rejected pair), and `approved_disagreements` `[code]`.
- **Why Interactive Chat Still Fails (`config/portal.yaml:3026-3324`, `tool_repeat.py:434-525`, `compliance_quotes.py:113-230`, `trace.py:250-305`):**
  - **None** of `obligations.py`, `policy_graph.py`, `constraints.py`, `citation_by_quote.py`, or `contradictions.py` is wired into the interactive chat answer contract `[code]`.
  - `auto-compliance::reading` (`Qwen3.6-35B-A3B`, `config/portal.yaml:3216-3226`) runs free-form prose over 19 tools at `temperature: 0.7, presence_penalty: 1.5` (penalizing exact token repetition while Rule 3a demands verbatim copying) `[code]`.
  - On 2026-12-08: `bc826b081` slimmed 130–181 KB crosswalks on `nerc_cip_requirement` that had exhausted the 64 KB `tool_result_byte_budget` and emptied `CIP-010-4 R1` in a 490s turn; `d1fe436ac` folded `leaves` + `requirement_ids` into a 240-char receipt field (`trace.py:250-275`); `98d30fc46` replaced `""` truncation with `_TOOL_RESULT_REFUSAL` (`tool_repeat.py:39-41, 452`) and added `ComplianceQuotes` post-hoc warning notices (`compliance_quotes.py:29-41, 198-213`).
  - Even post-`98d30fc46`, `ComplianceQuotes.clean` (`lines 182-196`) checks only `any(folded in source for source in self.sources)` across a pooled turn-wide set of strings, and `finish` (`lines 198-213`) still ships unverified/contradictory prose with a footnote `[code]`.

### 6.2 Critique of the Candidate Blended Brief (Four Code-Verified Defects)

A candidate implementation lane is currently trying a 5-step path: `obligations.py` atoms in packet $\rightarrow$ per-obligation JSON-schema output $\rightarrow$ per-side quote match $\rightarrow$ local entailment model $\rightarrow$ 1 repair hop + code render. **Our code walk and read-only probe against `Register.load()` revealed four concrete defects that will break that candidate if not corrected in the design:**

1. **Defect C-A (`obligations.py` corrupts numbered sub-clauses on `CIP-010-4 R1` and drops parent modality) `[register-verified]`:**
   Running `obligations.decompose()` read-only on `Register.load()` nodes for `CIP-010-4 R1`, `CIP-007-6 R2`, and `CIP-007-6 R5` produces:
   - On `CIP-010-4 R1 Part 1.1` (6 sub-items `1.1.1.`–`1.1.6.`), `_SENTENCE_SPLIT_RE` (`obligations.py:46`, `(?<=[.!?])\s+(?=[A-Z...])`) splits **after the period of `1.1.1.`**, emitting:
     - Atom 0: `'Develop a baseline configuration, individually or by group, which shall include the following items: 1.1.1.'` (a lead-in fragment with `1.1.1.` dangling at the tail!)
     - Atom 1: `'Operating system(s) ... where no independent operating system exists; 1.1.2.'` (`1.1.2.` glued onto item `1.1.1`'s verbatim text!)
     - Identical off-by-one sub-number corruption hits `CIP-010-4 R1 Part 1.4` (`1.4.1.`), `Part 1.5` (`1.5.1.`), and `Part 1.6` (`1.6.1.`, `1.6.2.`).
   - In `Register.load()`, requirements are stored at `granularity='part'` with **no `part == ""` parent node**, so naive `lead_in=""` leaves `modality=""` (`interpretation_status="proposed"`) on `CIP-007-6 R2 Parts 2.2–2.4` and `CIP-010-4 R1 Parts 1.2–1.6`.
   - `obligations.py:317` writes `alt_group=len([r for r in regions if r is region])`, which evaluates to **`1` for every region**, merging distinct alternative lists; and `CIP-007-6 R5 Part 5.7` (`"either: - Limit ...; or - Generate alert..."`) misses `_ALT_LIST_RE` (`line 40`) completely (`expr=SINGLE`).
2. **Defect C-B (Pipeline streaming tool loop collides with `response_format: json_schema`) `[code]`:**
   In `portal/platform/inference/router/streaming.py:1319-1435`, `_stream_with_tool_loop` offers `tools` with `tool_choice: required` on hop 1 (`config/portal.yaml:3232`) and streams tokens directly to Open WebUI on the final hop; meanwhile `response_format` is only translated in `ollama_native.py:220-224`. Attaching `response_format: json_schema` during tool-calling hops blocks tool-call grammar on oMLX/Ollama or streams raw JSON text to the user. Structured JSON judgment **must** execute as a buffered, toolless (`tools=[]`) Phase-B sub-hop after tool retrieval settles, followed by deterministic Markdown frame emission.
3. **Defect C-C (Per-atom isolation breaks `ANY_OF` choices on `Part 2.3` and split sibling clauses on `Case 10`) `[code][history]`:**
   In `CIP-007-6 R2 Part 2.3` (`choice` acceptance case), `obligations.decompose` strips the introducing clause (*"Within 35 calendar days..., take one of the following actions:"*) out of the three alternative atoms' `.text` (`"Apply the applicable patches"`, `"Create a dated mitigation plan"`, `"Revise an existing mitigation plan"`). Judging one entry per atom loses the `ANY_OF` boolean relationship (missing when an operator policy `"and"`-joins or narrows the choice, `config/portal.yaml:3187-3188`), and disallowing multi-span operator quotes repeats V6 Case 10's failure when activity and `"40 calendar days"` cadence sit in two sibling operator sections (`reading.py:11-20`).
4. **Defect C-D (Verbatim policy restatement on `Part 5.2` fools both per-side quote matching and NLI entailment, and memory never compounds) `[code][history]`:**
   `config/portal.yaml:3188-3189` records that on `no_operator_side` (`CIP-007-6 R5 Part 5.2`), the operator's high-level policy **repeats Part 5.2 verbatim**, and `gemma4`, `Qwen3.8-27B`, and `Qwen3.6-35B` all cite that restatement as proof of operator implementation. Because the quote genuinely resides in an `operator`-side document and semantically entails the duty sentence, **both** per-side substring verification and a generic NLI model pass it! Catching it requires a deterministic **Cross-Side Restatement Echo Gate** plus **Algebraic Quantity Verification (`constraints.py`)** and **Compounding Precedent Memory (`notes.py` / `mapping_store.py`)**.

---

## 7. The Compliance Blend Architecture

### 7.1 End-to-End Flow Diagram

```text
  [Canonical Store: Bitemporal CIP Register + Operator Sections]     [Compounding Precedent Memory]
  (policy_graph.py CUs + repaired obligations.py + AnswerContract)   (approved/rejected links, notes, contradictions)
                                │                                                   │
                                ▼                                                   ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ PHASE A — BOUNDED NATIVE RETRIEVAL & DEONTIC PACKET ASSEMBLY (Model picks ref · Code builds)     │
│  • Hop 1..K (normal tool loop, mode="material" removed from chat; max 12k packet / 6k reads):    │
│    1. Repaired obligations.py + policy_graph.py build logical DutyGroups (SINGLE | ALL_OF |      │
│       ANY_OF choice group with preserved lead-in + numbered sub-items 1.1.1..1.1.6)              │
│    2. meta_cu applicability & REFERS_TO definitions attached as non-duty context (never judged)  │
│    3. Cousin clause retriever (:8946 EG2 + :8942 VL reranker + vocabulary_bridge.py) includes    │
│       unlinked sibling/cadence operator sections without pre-filtering them out                  │
│    4. Precedent overlay attaches human-approved/rejected edges & operator_notes as hard priors   │
└──────────────────────────────────────────────┬───────────────────────────────────────────────────┘
                                               │ Structured DutyGroup Packet + AnswerContract Side Map
                                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ PHASE B — BUFFERED TOOLLESS STRUCTURED JUDGMENT (Model decides per DutyGroup · JSON Schema)      │
│  • Router detects obligation_groups in turn tool payload -> runs toolless (tools=[]) JSON hop    │
│  • Native xgrammar (oMLX) / format:schema (Ollama) enforces DutyAssessment[] per DutyGroup:      │
│    {group_id, standard_quotes[], operator_quotes[0..N], assessment: matches | stricter | looser |│
│     narrowed_choice | restates_only | unaddressed | incomparable, reason}                        │
└──────────────────────────────────────────────┬───────────────────────────────────────────────────┘
                                               │ Unproven DutyAssessment[] (Hallucination Bin)
                                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ PHASE C — FOUR-CHECK HALLUCINATION BIN (Code + Local Span-Entailment Encoder decide validity)    │
│  • Check C1 (Per-Side Inverse Quote Resolution — citation_by_quote.py + AnswerContract):         │
│    standard_quotes must resolve to governing regulatory duty text (not GTB/Measures);            │
│    operator_quotes must resolve to operator / operator_note sections shown in this turn.         │
│  • Check C2 (Cross-Side Restatement Echo Gate — solves Part 5.2 no_operator_side):               │
│    if operator_quote normalized shingle containment in governing text >= 0.85 with no procedural │
│    mechanism/section outside the policy restatement, forbid "matches"/"stricter" -> restates_only│
│  • Check C3 (Algebraic Quantity & Choice-Logic Gate — constraints.py + ANY_OF logic):            │
│    compare_constraint(max_interval | min_retention) checks extracted quantities (e.g. 30d vs 35d │
│    = MORE_RESTRICTIVE -> stricter; 40d vs 35d = LESS_RESTRICTIVE -> forbids matches); ANY_OF     │
│    group checks whether operator preserved alternatives or narrowed/"and"-joined them (Part 2.3) │
│  • Check C4 (Local Span-Level Entailment — LettuceDetect ModernBERT-large ~395M on :8949):       │
│    verifies reason + assessment are entailed by standard_quotes + operator_quotes; localizes any │
│    hallucinated/contradicted character spans in < 100 ms on Apple Silicon                        │
└──────────────────────┬───────────────────────┴────────────────────────┬──────────────────────────┘
                       │ Any entry fails C1..C4 (max 1 hop)             │ All pass (or after 1 repair)
                       ▼                                                │
          [1 Bounded Toolless Repair Hop]                               │
          (names failing group_id + exact C1..C4 defect/span) ──────────┘
                                                                        ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ PHASE D — DETERMINISTIC EXTRACTIVE RENDERER, RECEIPT PARITY & PRECEDENT WRITE-BACK (Code)        │
│  • Code renders per-Part bullets + verbatim "Quoted sources:" block (no Markdown tables, Rule 3c)│
│  • Any entry still failing after 1 repair renders explicitly as [Unverified] with raw store text │
│  • Trace receipt (trace.py) records requirement_ids, per-side section_ids, and C1..C4 counts     │
│  • Analyst corrections / review decisions write back to notes & mapping_store (compounding!)     │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 7.2 Decision Boundary: Where Code, Model, and Analyst Decide

| Phase / Decision | Who Decides | Mechanism & Why |
| :--- | :--- | :--- |
| **Triggering structured blend vs ordinary prose chat** | **Code** (`streaming.py` / `non_streaming.py`) | Triggered purely when a turn's tool results contain `obligation_groups` (no keyword or regex routing in the decision path). Inventory/currency/general questions keep the direct conversational stream. |
| **Deontic decomposition, side labeling, precedent lookup, byte budgets** | **Code** (`obligations.py`, `policy_graph.py`, `answer_contract.py`, `tool_repeat.py`) | Deterministic `DutyGroup` tree (`SINGLE`, `ALL_OF`, `ANY_OF`), `premise`/`meta_cu`/`actor_cu` separation, per-call bounded payloads (`<= 12k` tokens). |
| **Multi-clause semantic alignment, choice comparison, rationale** | **Model** (`Qwen3.6-35B-A3B` via native JSON schema) | Reads governing Part + all sibling/cousin operator sections together (avoiding V6's isolated-clause `DIFFERENT` trap) and selects verbatim supporting quotes per side. |
| **Per-side quote grounding, echo detection, quantity math, span entailment** | **Code + Local Encoder** (`citation_by_quote.py`, `constraints.py`, `LettuceDetect` `:8949`) | Checks C1–C4 deterministically / via 395M encoder; triggers at most 1 repair hop with exact defect localization. |
| **Final Markdown formatting, quotes displayed to user, disclaimers** | **Code** (extractive renderer replacing free-prose `ComplianceQuotes.finish` footnotes) | Every quotation mark the user sees is rendered from a C1-verified span; unverified claims cannot slip out with a bottom footnote. |
| **Precedent overrides, intentional strictness, gap sign-off** | **Analyst** (`compliance_note`, `compliance_correct`, `compliance_review_decide`) | Approved/rejected links and notes become authoritative priors in Phase A and `scan_contradictions`, compounding accuracy across audits. |

---

## 8. What's New in the Compliance Blend (and Verifier Selection Evidence)

### 8.1 What Has No Published Equivalent

1. **Four-Layer Deontic Hallucination Bin (Inverse Per-Side Quote Resolution + Cross-Side Restatement Echo Gate + Direction-Aware Quantity/Choice Algebra + Token-Level ModernBERT Span Entailment):** Academic legal/regulatory RAG systems ([LegalBench-RAG, arXiv:2408.10343](https://arxiv.org/abs/2408.10343); [RIRAG-2025](https://aclanthology.org/2025.regnlp-1.1/); [ObliQA-MP](https://aclanthology.org/2025.nllp-1.10/)) stop at retrieval ranking plus free-form LLM generation, where 7–12B local models score only **0.33–0.43 RePASs** ([1-800 / LeSeR, arXiv:2412.06009](https://arxiv.org/abs/2412.06009)). Open-source GRC/OSCAL tools ([Compliance-Trestle](https://github.com/oscal-compass/compliance-trestle), [Lula](https://github.com/defenseunicorns/lula), [CISO Assistant](https://github.com/intuitem/ciso-assistant-community)) manage schemas without bilateral prose verification. No published system combines `ANY_OF`/`ALL_OF` deontic trees, cross-side policy-echo rejection, direction-aware temporal arithmetic (`max_interval` vs `min_retention`), and span-level ModernBERT entailment repair before extractive rendering `[reasoned]`.
2. **Zero-ID Inverse-Quote Provenance Binding:** Instead of asking the LLM to copy 20-hex chunk IDs (which failed 3 ways in 6 answers in Portal's own history, `citation_by_quote.py:11-18`), the model copies only natural-language source words inside JSON fields, and deterministic code resolves exact `(section_id, document_id, side)` provenance via `citation_by_quote.resolve_quote` `[code][reasoned]`.

### 8.2 Proven Bits Borrowed & Local Entailment Verifier Choice

| Proven External / Internal Bit | Published / Measured Evidence | Concrete Portal Target (`file:fn`) |
| :--- | :--- | :--- |
| **GraphCompliance** ([arXiv:2510.26309](https://arxiv.org/abs/2510.26309)) | Separating `premise`, `meta_cu`, and `actor_cu` with `REFERS_TO` closure prevents definitional/scope text from being misjudged as duties `[published]`. | `compliance/core/policy_graph.py:1-110` + `reading_assembly.py` — already implemented in core; wire CU node types into `compliance_context(mode="packet")`. |
| **LegalBench-RAG** ([Pipitone & Alami, arXiv:2408.10343](https://arxiv.org/abs/2408.10343)) & **LeSeR / RIRAG-2025** ([arXiv:2412.06009](https://arxiv.org/abs/2412.06009), [RegNLP 2025](https://aclanthology.org/2025.regnlp-1.1/)) | Wide k=64 chunks collapse precision to **1.29%**; retrieval reaches **0.79–0.82 Recall@10**, while unconstrained 7–12B local generation drops to **0.33–0.43 RePASs** vs **0.973** top systems `[published]`. | `compliance_mcp.py:1813, 2195` (keep 6k addressed read & 12k packet; drop `mode="material"` from chat) + Phase B/D constrained extraction & deterministic rendering. |
| **LettuceDetect** ([Kovács & Recski, arXiv:2502.17125](https://arxiv.org/abs/2502.17125), [GitHub, MIT](https://github.com/KRLabsOrg/LettuceDetect)) | `lettucedetect-large-modernbert-en-v1` (~395M params, 8,192 context) achieves **79.22% example-level F1 on RAGTruth**, beating GPT-4 prompt (**63.4%**) and Luna (**65.4%**) at ~30x smaller size `[published]`. | **Selected Check C4 verifier:** new optional host service (`:8949`, registered in `config/portal.yaml` `host_jobs` + `.env.example`), called over HTTP from `router/compliance_quotes.py`. |
| **MiniCheck** ([Tang, Laban & Durrett, EMNLP 2024, arXiv:2404.10774](https://arxiv.org/abs/2404.10774), [GitHub](https://github.com/Liyan06/MiniCheck)) | `Bespoke-MiniCheck-7B` scores **77.4–77.8% BAcc** on LLM-AggreFact (non-commercial weights); `MiniCheck-Flan-T5-Large` (770M, Apache 2.0) is sentence-binary with shorter T5 context `[published]`. | **Not selected as primary** (see comparison below); `MiniCheck-Flan-T5-Large` retained only as Apache-2.0 fallback reference. |
| **GraphRAG / LightRAG / CISO Assistant / Lula / ComplyTime** | General summary wins or K8s/GRC workflow engines; zero published NERC CIP citation precision (`unverified`) `[published]`. | **Changes nothing** — adopting summary graphs or AGPLv3 GRC monoliths violates LegalBench-RAG span precision and Portal's architecture. |

**Why `LettuceDetect` (`lettucedetect-large-modernbert-en-v1`) beats `MiniCheck` for Portal Check C4:**
1. **License:** Permissive **MIT** (`LettuceDetect`) vs non-commercial restriction on `Bespoke-MiniCheck-7B`.
2. **Long-context window:** ModernBERT supports **8,192 tokens** natively (fitting a multi-part CIP requirement + 3 operator sections in a single encoder pass), whereas `MiniCheck-Flan-T5-Large` (770M) requires sentence-chunked sliding windows.
3. **Span-level error localization for the repair hop:** `LettuceDetect` returns exact unsupported character/token spans inside `reason`, letting the 1-hop repair prompt tell `Qwen3.6-35B` *which phrase* lacks support instead of a bare `0/1` rejection.
4. **64 GB Mac footprint & Rule 8/14 compliance:** ~395M parameters (< 800 MB RAM in fp16/bf16 on native arm64 Apple Silicon MPS/CPU, < 100 ms inference), isolated in a host service on unreserved port `:8949` (alongside `:8942` VL reranker and `:8946` EmbeddingGemma 2) so `Dockerfile.pipeline` stays minimal (`fastapi/uvicorn/httpx/pyyaml`, Ground Rules 8 & 9).

---

## 9. Constraints Verification (Compliance)

1. **Runs on a 64 GB Mac with local models:**
   - `auto-compliance::reading` uses `Qwen3.6-35B-A3B` (~22 GB resident on oMLX `:8085`, falling back to `UD-Q4_K_XL-ctx128k` on Ollama `:11434`) `[code]`.
   - `LettuceDetect` (`:8949`) adds **< 0.8 GB** host memory—comparable to `:8946` EmbeddingGemma 2—and runs only once (or twice on repair) per structured turn (< 100 ms) `[published][reasoned]`.
   - Removing `mode="material"` (~86k–100k tokens, 232–490s prefill) from interactive chat keeps turns in the `<= 12,000`-token `conformance` packet + toolless ~2k-token JSON judgment band (target **< 60s** end-to-end) `[reasoned]`.
2. **No hand-written word lists or phrase matching in the decision path:**
   - Phase B/C activates purely on presence of `obligation_groups` in tool results—no regex intent classifiers or compliance phrase lists.
   - Check C2 (restatement echo) uses normalized token/shingle containment against the turn's own governing clause text; Check C3 uses `constraints.py`'s existing typed `Quantity(value, unit, qualifier)` comparator and `obligations.expression_for`'s structural `ANY_OF`/`ALL_OF` AST.
3. **Deterministic code covers access, limits, evidence, and graceful degradation:**
   - Per-call payload bounds prevent cumulative `apply_tool_byte_budget` starvation (`tool_repeat.py:497`).
   - If `:8949` `LettuceDetect` is down or disabled, the router logs `compliance_verifier_unavailable=True` in `trace.py`, enforces deterministic Checks C1–C3 in full, and degrades gracefully without crashing (`CLAUDE.md` Zero-Setup rule).

---

## 10. Build Order — Sub-Day Live-Provable Slices (Compliance)

Every slice is provable live in **< 1 day** on the **6 `CIP-007-6` acceptance cases** (`scripts/compliance_acceptance.py`: including `interval`, `parent`, `choice` Part 2.3, and `no_operator_side` Part 5.2), the **`CIP-010-4 R1` live question**, the **`CIP-007 / CIP-010` multi-requirement question**, and QAT `s5-compliance-multiframework`.

### Slice C1 (Highest Signal Soonest — < 3 hours): Repair `obligations.py` on Numbered Sub-Clauses + Emit `DutyGroup` & `AnswerContract` in `compliance_context(mode="packet")` + Sampling A/B
- **What changes:**
  - Fix `portal/modules/compliance/core/obligations.py`: prevent `_SENTENCE_SPLIT_RE` (`line 46`) from splitting after dotted item numbers (`1.1.1.`, `1.4.1.`, `3.5.1.1`); add `either: ... or` to `_ALT_LIST_RE` (`line 40`, fixing `Part 5.7`); fix `alt_group` indexing (`line 317` `enumerate(regions)`); retain the introducing lead-in header on `ANY_OF`/`ALL_OF` groups; and pass standard-level lead-in modality when `granularity == "part"`.
  - Attach `obligation_groups` (typed via `policy_graph.py` so `premise` and `meta_cu` are context, only `actor_cu` groups are duties), `answer_contract` side map (`answer_contract.py`), and recorded `operator_notes` / `approved`+`rejected` mapping edges to `compliance_context(mode="packet")` (`compliance_mcp.py:2263`) and `nerc_cip_requirement` (`compliance_mcp.py:377`). Remove `mode="material"` from `auto-compliance::reading`'s prompt (`config/portal.yaml:3270`).
  - Run the live seat sampling A/B on `auto-compliance::reading` (`presence_penalty: 1.5, temperature: 0.7` vs `presence_penalty: 0.0, temperature: 0.1`).
- **Live proof (< 1 day):** Verify `obligations.decompose` produces `0` sub-number shifts across all `CIP-010-4 R1` and `CIP-007-6` nodes, then run `CIP-010-4 R1` and `scripts/compliance_acceptance.py --runs 1` live (< 60s packet latency, `CIP-010-4 R1` resolved with all 6 parts intact).

### Slice C2 (< 1 day): Buffered Toolless JSON-Schema Judgment + Checks C1–C3 (Per-Side Quote, Restatement Echo, Quantity/Choice Algebra) + Extractive Renderer
- **What changes:**
  - In `portal/platform/inference/router/streaming.py`, `non_streaming.py`, and `compliance_quotes.py`: when a compliance turn's tool outputs carry `obligation_groups`, run final generation as a buffered toolless (`tools=[]`) JSON-schema `DutyAssessment[]` call (`xgrammar` on oMLX / `ollama_native.py:223` on Ollama).
  - Run deterministic Checks **C1** (per-side quote resolution against `answer_contract` + `citation_by_quote`), **C2** (cross-side restatement echo detector for `Part 5.2`), and **C3** (`constraints.compare_constraint` quantity direction + `ANY_OF` narrowing check for `Part 2.3`), execute at most **1** toolless repair hop on failing groups, render deterministic per-Part bullets + `Quoted sources:` Markdown, and write resolved per-side IDs + check counts to `trace.py`.
- **Live proof (< 1 day):** Run all 6 cases in `scripts/compliance_acceptance.py --runs 3` + `CIP-010-4 R1` + `CIP-007/CIP-010` + `s5-compliance-multiframework`. Target: beat the `14/18` incumbent baseline by closing `choice` (Part 2.3) and `no_operator_side` (Part 5.2), with `0` altered quote words, `0` cross-side misattributions, and turn latency < 60s.

### Slice C3 (< 1 day): Local Span-Entailment Host Service (`LettuceDetect` `:8949`, Check C4) + Compounding Precedent Loop
- **What changes:**
  - Add optional arm64 host service (`LettuceDetect` `lettucedetect-large-modernbert-en-v1`, MIT, port `:8949` in `config/portal.yaml` `host_jobs` and `.env.example`, zero imports in `portal/platform/inference/`), called over HTTP by Check **C4** with < 100 ms timeout/budget and graceful fallback when down.
  - Close the compounding precedent loop: wire `compliance_correct` / `compliance_review_decide` write-backs so human-rejected edges and operator notes automatically constrain Phase-A `obligation_groups` on the next turn and surface in `scan_contradictions`.
- **Live proof (< 1 day):** Measure `:8949` latency and entailment discrimination live on true vs negated/unsupported claims from `CIP-007-6 R2` and `Part 5.2`, re-run `scripts/compliance_acceptance.py`, and prove a recorded `compliance_note` / rejected edge changes the next turn's rendered assessment deterministically.

---

## 11. Inline Sources

- Andy Gill (zsec), *Jenny was a Friend of Mine — MCPs and Friends (Bullying LLMs into submission to find 0days at scale)*, 4 Apr 2026: <https://blog.zsec.uk/bullyingllms/>
- Crogl, *Autonomous Security Operations via Neuro-Symbolic Knowledge Graph Without Schema Normalization* (US Patent `US12277177B1`): <https://crogl.com>
- Chona, Kozlov & Kumar, *Cyber Defense Benchmark*, Apr 2026: <https://arxiv.org/abs/2604.19533>
- Wu et al., *ExCyTIn-Bench: Benchmarking LLM Agents on Cyber Threat Investigation*, Sep 2025: <https://arxiv.org/html/2507.14201v2> · Code: <https://github.com/microsoft/SecRL>
- Hassan et al., *NoDoze: Combatting Threat Alert Fatigue with Automated Provenance Triage*, NDSS 2019: <https://www.ndss-symposium.org/ndss-paper/nodoze-combatting-threat-alert-fatigue-with-automated-provenance-triage/>
- Cheng et al., *KAIROS: Practical Intrusion Detection and Investigation using Whole-system Provenance*, IEEE S&P 2024: <https://arxiv.org/abs/2308.05034> · Code: <https://github.com/ubc-provenance/kairos>
- Han et al., *UNICORN: Runtime Provenance-Based Detector for Advanced Persistent Threats*, NDSS 2020: <https://www.ndss-symposium.org/ndss-paper/unicorn-runtime-provenance-based-detector-for-advanced-persistent-threats/>
- Laxhammar & Falkman, *Online Learning and Sequential Anomaly Detection in Trajectories (Conformal Anomaly Detection)*, IEEE TPAMI 2014: <https://ieeexplore.ieee.org/document/6636293>
- Elastic Security Labs, *Self-Correcting Agents for Alert Triage* (Aug 2026) & *Auto-Close SOC Cases* (Dec 2026): <https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents> · <https://www.elastic.co/security-labs/blog/ai-alert-triage-auto-close-soc-cases> · Uncited alert filter: <https://github.com/elastic/kibana/pull/247965>
- David Bianco (Splunk SURGe), *PEAK Threat Hunting Framework*, 2023: <https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html>
- Nebulock Inc., *Agentic Threat Hunting Framework (ATHF)*: <https://github.com/Nebulock-Inc/agentic-threat-hunting-framework>
- SigmaHQ & pySigma: <https://github.com/SigmaHQ/sigma> · <https://github.com/SigmaHQ/pySigma> · <https://github.com/SigmaHQ/pySigma-backend-splunk>
- Splunk Threat Research Team, *Splunk Security Content (ESCU)*: <https://github.com/splunk/security_content>
- LogPAI, *Drain3*: <https://github.com/logpai/Drain3>
- *GraphCompliance: Structure-Aware Regulatory Compliance through Policy-Context Graph Alignment*, Oct 2025: <https://arxiv.org/abs/2510.26309>
- Pipitone & Houir Alami, *LegalBench-RAG: A Benchmark for Retrieval-Augmented Generation in the Legal Domain*, Aug 2024: <https://arxiv.org/abs/2408.10343>
- Gokhan et al., *RIRAG-2025 Shared Task Overview (RegNLP)*, 2025: <https://aclanthology.org/2025.regnlp-1.1/> · *LeSeR / 1-800 System*: <https://arxiv.org/abs/2412.06009>
- *ObliQA-MP: Multi-Passage Regulatory Question Answering*, NLLP 2025: <https://aclanthology.org/2025.nllp-1.10/>
- Kovács & Recski, *LettuceDetect: A Hallucination Detection Framework for RAG Applications*, Feb 2025: <https://arxiv.org/abs/2502.17125> · Code & MIT weights: <https://github.com/KRLabsOrg/LettuceDetect> · <https://huggingface.co/KRLabsOrg/lettucedetect-large-modernbert-en-v1>
- Tang, Laban & Durrett, *MiniCheck: Efficient Fact-Checking of LLMs on Grounding Documents*, EMNLP 2024: <https://arxiv.org/abs/2404.10774> · Code: <https://github.com/Liyan06/MiniCheck>
- OSCAL Compass *Compliance-Trestle*: <https://github.com/oscal-compass/compliance-trestle> · Defense Unicorns *Lula*: <https://github.com/defenseunicorns/lula> · *CISO Assistant*: <https://github.com/intuitem/ciso-assistant-community>
