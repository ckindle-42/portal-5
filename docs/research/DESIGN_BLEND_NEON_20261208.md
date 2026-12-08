# Independent Blend Design — Threat Hunting & Compliance (Gemini Neon) — 2026-12-08

**Basis.** Independent code walk at `HEAD` (`21e14c852`, lane `design-blend-neon`) and git history audit of `portal/modules/security/`, `portal/modules/compliance/`, `portal/platform/inference/router/`, and `docs/hunt/` before outward search. External sources fetched 2026-12-08; publisher numbers are attributed to their source and gaps are marked **unverified**. No product code or tests were written; no live stack, Splunk, compliance store, or sealed data was run or opened.

**Thesis.** Neither prior research pass delivered the blend the operator asked for. The first (`docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md`) kept the cold 4-hour LLM loop and patched the verdict tail; the second (`docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md`) put signatures/detections first like a conventional open-source SOC. Meanwhile, Portal's own repository already holds **four disconnected islands** — `investigator/`, `bully/`, `review/`, and `hunt/` in security, and `policy_graph.py`/`obligations.py`/`council.py`/`answer_contract.py` vs. `auto-compliance::reading` in compliance — whose pieces, when composed with a **Hallucination Bin**, **conformal dual-channel discovery**, **shape-vs-vocabulary cousins**, **native-source investigation**, and **bi-temporal compounding memory**, form an architecture that no published or shipping system combines today.

---

# PART I — THREAT HUNTING (THE COMPOUNDING NEURO-SYMBOLIC BLEND)

## 1. Code Walk & Ingredient Inventory (`HEAD` `21e14c852`)

### 1.1 Pipeline Boundary (`portal/platform/inference/router/`)
- **`tool_repeat.py:434-520` (`_truncate_tool_content`, `apply_tool_byte_budget`):** Enforces a cumulative per-turn byte budget across `role: tool` messages. Since `98d30fc46`, an exhausted budget emits `_TOOL_RESULT_REFUSAL` instead of `""`. Note that the security investigator bypasses the Pipeline's tool loop via `portal_client_tools_only` (`investigator/jobs.py:308`), so `investigator/loop.py` owns its own tool execution and compaction (`_fit`).
- **`context_budget.py`:** Estimates prompt tokens from bytes and trims oldest tool results with a head + truncation marker, raising `ContextOverflowError` before silent engine truncation.

### 1.2 Today's Live Hunter (`portal/modules/security/core/investigator/`)
- **`team.py:252-340` (`bootstrap`, `_lead_session`):** Runs a bare `source.census(window)` (line 259), splits hosts into up to 6 parts (`_parts`, line 268), and spawns parallel `investigate` sessions (lines 282–311) on `security-investigator` (`Qwen4-35B-A3B-oQ4e-mtp`, 262,144 context, `config/portal.yaml:2981-2997`). Workers pass prose handoffs (`_HANDOFF`, lines 16–22) to `_lead_session` (line 314), which writes structured `case` records.
- **`loop.py`:** Instructs each worker to "learn what is ordinary" over raw Splunk/DuckDB (`evidence_splunk.py`, `evidence_duckdb.py`) using native queries (`query`/`sql`, `trace`, `more`). Compacts long transcripts in `_fit` by shrinking old tool outputs to 240 chars + `more(N)`. Enforces row-level grounding (`grounded`, `bears`, `case_rows`).
- **`challenge.py:329-599` (`_hostile_majority`, `_where`, `_step_tally`, `_counted`, `_outcome_gate`, `_verdict`, `decide`):** Spawns 3 independent challengers per case (`config/portal.yaml:2937-2944`, 12 queries each). `_counted` (line 438) filters case-level rulings to those whose cited rows are grounded and bear on the case. `_outcome_gate` (lines 494–514, added `784b5a38c`) demotes `act` to `ordinary` when a majority of assessed outcomes are `"none"`. **Two live defects remain:** `_verdict` (line 523) passes the unfiltered `roster` into `_step_tally` (line 389) instead of `_counted`, and `_hostile_majority` (lines 331–332) still promotes an `"ordinary"` claim to `"act"` if *any* single step is `_broken`.
- **`replay.py:151-209` (`replay`):** Re-derives every session, query, ruling, and verdict deterministically from the saved JSON record and checks its completion digest.

### 1.3 The Earlier Hunt (`portal/modules/security/core/hunt/`, retired Dec 2–5, 2026)
- **What it got right (keep/reuse):**
  - `baselines.py:22-120` (`_correlations`, `cycle_lag`, `episodes`, `dense_counts`): Pure FFT autocorrelation for per-host/per-source periodicity and majority-gap episode splitting with zero dataset-specific thresholds.
  - `graph.py:23-120` (`values`, `Graph`, `Node`, `Edge`): Schema-free co-occurrence entity graph using Splunk `segmenters.conf` major breakers, bounded by `MAX_VALUES_PER_EVENT=64` and `MAX_EDGES_PER_EVENT=512`.
  - `episodes.py:21-98` (`Episode`, `_runs`, `_link`): Contiguous temporal runs joined across hosts sharing a rare value in the same hour.
  - `notables/parse.py` (colon-labelled KV body parser, `BOTSV2_DIAGNOSIS.md` F1) and `notables/knowledge.py:27-58` (`PROOF_INDEXES` / `TRAINING_INDEXES` leakage wall).
- **Why it failed live (`docs/hunt/BOTSV2_DIAGNOSIS.md`, `docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`, `c560b8ffe`):**
  1. *Fixed read census:* `BEHAVIOUR_TOTAL_EVENTS = 400_000` over botsv2's 266.5M events yielded a ~0.1% read; 21 of 24 admitted artefacts had zero events in the read slice (`BOTSV2_DIAGNOSIS.md:22-30`).
  2. *Ambient breadth ranking:* `relate.py:60,1677-1716` scored cases with unweighted `CASE_WEIGHTS=(1,1,1,1,1)` and a binary `0/1` distinctiveness flag, so 6–8 source ambient chains outranked 2-source verified attacks (`wheeler` Top-5 purity 0.0 despite 12/20 line recall @50; `ORCACYBER_ULTRA_REVIEW_20261202.md:40-48`).
  3. *Unused episodes:* `spine.py` built episodes, and no notable generator consumed them (`ORCACYBER_ULTRA_REVIEW_20261202.md:50-56`).
  4. *Brittle global cutoffs:* `MISFIT_MAX_SHARE=0.01` dropped 1,042 of 1,299 shapes including `osquery_warning`'s `.crypt` ransomware artefact; `DEFAULT_WEIGHTS` gave 57% of the head to two weak generators (`source_first_seen` measuring estate age, and `similar_to_known` at AUC 0.443 on `santos`).

### 1.4 Detection Tooling
- **`portal/modules/detection/tools/detection_mcp.py:56-150` (port 8938):** Live `pySigma` conversion (`convert_sigma`, `validate_sigma` -> Splunk SPL, Elasticsearch Lucene, KQL), sandboxed YARA (`compile_yara`, `scan_yara`), and read-only `query_splunk`.
- **`portal/modules/security/tools/detections_mcp.py:75-100` (port 8932):** Queryable SPL detection library over `portal/modules/security/core/siem/spl_detections.py` and `spl_detections.yaml`. *(Note: `portal/modules/detections/` does not exist in HEAD; the library lives under `security/tools/detections_mcp.py` and `security/core/siem/`.)*
- **Wiring status:** Neither `detection_mcp.py` nor `spl_detections.yaml` is called by `investigator/`.

### 1.5 Bully & CROGL Ingredient Audit

| Ingredient | Source | Portal Status | Exact Location (`file:line`) |
|---|---|---|---|
| **Hallucination bin** (guilty until proven) | Bully (`BULLY_CONCEPT_SOURCE.md:68-88`) | **Partial / Split** | `investigator/challenge.py` tests cases before `act`, and `review/store.py` holds candidates until analyst verdict, but Stage 0 leads have no unified bin and `ordinary` cases still auto-escalate on one broken step. |
| **Recorded negatives** (benign / hardened dead-ends) | Bully (`BULLY_CONCEPT_SOURCE.md:105,219`) | **Has it, unwired** | `review/verdicts.py:1-20` (`nothing` -> `benign_pattern` anchor with `exact_only` suppression) and `bully/compounding.py:47-90` (`BENIGN_CLOSE`). Zero imports in `investigator/`. |
| **Compounding knowledge** (proven outcome -> new known thing) | Bully (`BULLY_CONCEPT_SOURCE.md:91-108`) | **Has it, unwired** | `review/store.py:27-44` (bi-temporal SQLite `anchors` + quarantine on reversal) and `review/verdicts.py:72-100`. Zero imports in `investigator/`. |
| **Cousins** (neighbours/variants of known bad & known good) | Bully (`BULLY_MODULE_DIRECTION_V1.md:14,31`) | **Has it, unwired** | `bully/unit_relation.py:1-90` (separate **shape** class-bigram channel vs **vocabulary** channel -> `EXACT`/`SIMILAR`/`NOT_AT_ALL`), `bully/cousin_engine.py:35-62`, `review/funnel.py:1-105` (`known_similar` conformal channel + EmbeddingGemma 2 `:8946`). Zero imports in `investigator/`. |
| **Cost per finding / ROI prioritization** | Bully (`BULLY_CONCEPT_SOURCE.md:235-268`) | **Lacks it** | `bully/costing.py` was deleted in `bbe72ae97` (unreachable). `investigator/` tracks query counts (`jobs.py`) and model/seat receipts (`a8204785c`), but never computes cost-per-confirmed-finding or decays priority on recurring dead-ends. |
| **Native-source investigation** (no schema normalization tax) | CROGL (`crogl.com`, `BULLY_MODULE_DIRECTION_V1.md:25-37`) | **Has it** | `investigator/evidence_splunk.py` and `evidence_duckdb.py` query sources in native SPL/SQL without CIM normalization. `core/hunt/graph.py` tokenizes raw events schema-free. |
| **Code in control (neuro-symbolic harness)** | CROGL (`crogl.com`) | **Partial** | `investigator/spl_guard.py`, `render.py`, `replay.py`, `challenge.py:decide`, and `review/wall.py` (AST-enforced truth wall) enforce deterministic bounds. Missing: deterministic Stage 0 lead ranking, path gate, and grounded step tally. |
| **Analyst decides** | CROGL & Bully | **Has it** | `review_mcp.py:34-36` ("the analyst decides"), `review/verdicts.py:1-19` (machine never overrules operator). |

---

## 2. Git History Evidence — What Was Tried, When, and Why It Failed

| Date / Commit | What Was Tried | Why It Failed or Was Abandoned | How This Design Avoids It |
|---|---|---|---|
| **Jul–Oct 2026** (`bbe72ae97`, `6389a23d9`) | Monolithic `bully/` orchestrator (31 modules, ~9,934 lines: `orchestrator.py`, `promotion.py`, `targeting.py`, `source_adapters.py`) + 4-sourcetype allowlist. | Built unreachable orchestration ahead of live proof; signature layer leaked `family`/ATT&CK labels into retrieval (0.72 leaky precision vs. 4–6% blind, documented in `review/wall.py:10-12`). | Reuses only the pure-compute, truth-wall-guarded primitives (`unit_relation.py`, `funnel.py`, `store.py`, `verdicts.py`) behind `review/wall.py`'s AST label scan. |
| **Oct 2026** (`review/funnel.py:18-21`) | Hand-tuned `discovery` anomaly constants (`remarkability >= 0.6`, `cohesion >= 0.34`). | Flagged 81% of 6,605 benign-dominated units and ranked implants at chance (AUROC 0.42–0.53). | Replaces every fixed anomaly cutoff with **conformal `(1 - alpha)` p-values** calibrated against each environment's own benign null (`review/calibration.py`). |
| **Nov 2026** (`9539a6eab`, `fe22f7c1e`) | Including source provenance tokens and empty class tokens in `unit_relation.py`. | Same-source records outranked genuine cross-source behavioral cousins; empty class tokens poisoned shape similarity. | Excludes provenance from `unit_relation.py` and keeps shape (class bigrams) and vocabulary on separate channels (`unit_relation.py:44`). |
| **Nov 18–28, 2026** (`BOTSV2_DIAGNOSIS.md`, `c560b8ffe`, `ORCACYBER_ULTRA_REVIEW_20261202.md`) | `core/hunt/notables/` fixed-budget census (400k events), unweighted case breadth ranking, LOFO generator quotas, `MISFIT_MAX_SHARE=1%`. | 21/24 botsv2 artefacts never read; ambient chains buried 2-source attacks (`wheeler` 0.0 Top-5 purity); N3 fanout/N4 weight delivery rolled back in `c560b8ffe`. Retired Dec 2–5 (`7c5b7b55f`, `a0f8f3f89`). | Never pulls a fixed raw-event census to score locally. Runs cheap Splunk-side aggregations (bursts, rare edges, detection hits) to locate **targeted windows**, then pulls only candidate subgraphs. |
| **Dec 3–8, 2026** (`bf2f7a969`, `48a17b4ed`, `fc4360b81`, `784b5a38c`) | Cold multi-session LLM investigator (`investigator/`) with 3 challengers over raw Splunk. | ~4 hours wall-clock on botsv2 attack day; found all 7 key items in Case 1, but scored `act+decide=7` (bar 6) because failed attempts hit `act`, `_step_tally` counted ungrounded challengers, and each run started with zero memory. | Feeds investigator with Stage 0 leads + subgraphs (cutting blind search), grounds `_step_tally` on `_counted`, drops single-broken-step `ordinary -> act`, adds a deterministic path gate, and compounds verdicts across runs. |

---

## 3. The Hunt Blend — Architecture & Flow

### 3.1 Text Flow Diagram

```text
  [Multi-Index Splunk / DuckDB Estate — Native Form, Read-Only, Truth-Walled]
         │
         ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 0 — FOUR CHEAP LEAD CHANNELS (100% Deterministic Code, 0 LLM Tokens)   │
│                                                                              │
│  [0a. Signature/Detection Leads]   [0b. Learned Normal (Conformal)]          │
│   pySigma (detection_mcp) +         Splunk-side hourly counts + FFT cycles   │
│   spl_detections.yaml + estate      (hunt/baselines.py) + tail_remarkability │
│   alerts -> TYPED LEADS ONLY        x cohesion -> conformal p_unusual        │
│   (never a verdict!)                (review/funnel.py, 7d+ benign null)      │
│                                                                              │
│  [0c. Dual-Channel Cousin Radar]   [0d. Entity & Sequence Subgraph]          │
│   EmbeddingGemma2 (:8946) +         Schema-free segmenters.conf co-occur     │
│   unit_relation (SHAPE vs VOCAB)    (hunt/graph.py) + temporal runs          │
│   against Bi-Temporal Anchor Store  (hunt/episodes.py), ranked by            │
│   -> p_similar (known bad) AND      prevalence 1/(hosts*sources) & tightness │
│   exact_only benign suppression     (NO unweighted breadth!)                 │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 1 — HALLUCINATION BIN & ROI QUEUE (Deterministic Code)                 │
│  • Every Stage 0 lead (incl. signature hits) enters as status="candidate"    │
│  • Exact repeat of analyst `benign_pattern` -> suppressed (logged, replayable│
│  • Cousin of `benign_pattern` -> KEPT (surfaces LotL / variant abuse)        │
│  • Priority = min(p_unusual, p_similar) * graph_tightness * neg_decay        │
│  • Plus 1 bounded Open-Sweep slot for uncovered estate census (blind spots)  │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ Top-K candidate subgraphs + 1 open slot
                                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 2 — NATIVE-SOURCE INVESTIGATOR (Model Decides Queries & Story)         │
│  • `investigator/team.py` + `loop.py` on Qwen4-35B-A3B (oMLX)                │
│  • Workers receive candidate subgraphs (not cold census), pivot natively     │
│    in SPL/SQL (`spl_guard.py` enforces index confinement & allow-list)       │
│  • Shared Entity/Time Graph persists across turns (fixes `_fit` amnesia)     │
│  • Lead (`_lead_session`) merges related subgraphs into ordered-step Cases   │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ Candidate Cases (still in Hallucination Bin)
                                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 3 — GROUNDED CHALLENGE & PROMOTION GATE (Model Tests, Code Decides)    │
│  • Independent challengers (`challenge.py`) query estate for/against steps   │
│  • CODE computes verdict (`challenge.py:decide`):                            │
│    1. `_counted` filter applied to BOTH case votes AND `_step_tally`         │
│    2. Remove single-broken-step `ordinary -> act` in `_hostile_majority`     │
│    3. `_outcome_gate`: failed/blocked attempts stay as steps, never `act`    │
│    4. Deterministic Path Gate: named entities form connected temporal path   │
│       across shown rows -> ONLY THEN promoted from Hallucination Bin to `act`│
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ Ranked Cases (`act` / `decide` / `ordinary`)
                                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 4 — ANALYST DECISION & BI-TEMPORAL COMPOUNDING (`review/store.py`)     │
│  • Analyst records verdict (`something` / `nothing` / `unsure`)              │
│  • `something` -> writes `confirmed_finding` anchor (shape + card + motif)   │
│    ==> next hunt catches exact repeats AND structural cousins (Stage 0c)     │
│  • `nothing`   -> writes `benign_pattern` anchor + increments dead-end decay │
│    ==> exact repeats suppressed (`exact_only`), cost/finding drops over time │
│  • Reversal    -> quarantines prior anchor (append-only, replayable `as_of`) │
│  • Cost Ledger -> records tokens, wall-time, queries per confirmed finding   │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Division of Control: Code vs. Model

| Decision | Owner | Why |
|---|---|---|
| Index scope, SPL allow-list, time bounds, row budgets, failure/pause handling | **Code** (`spl_guard.py`, `spl_time.py`, `team.py:_bounded`) | Safety and reproducibility; models cannot escape index confinement. |
| Stage 0 conformal p-values, benign suppression (`exact_only`), dead-end decay, candidate priority | **Code** (`funnel.py`, `calibration.py`, `baselines.py`, `graph.py`) | Zero tokens; mathematically bounded false-raise rate; truth-walled (`wall.py`). |
| Which native SPL/SQL pivot to run next, how to interpret unstructured logs, what causal story links rows | **Model** (`investigator/loop.py`, `team.py`) | LLMs excel at flexible semantic reading over bounded evidence; terrible at cold discovery (3.8% recall in Cyber Defense Benchmark). |
| Promotion out of Hallucination Bin (`act` vs `decide` vs `ordinary`), step grounding, temporal path check | **Code** (`challenge.py:decide`, `_counted`, `_outcome_gate`, Path Gate) | Prevents ungrounded votes, failed-attempt inflation, and prose outrunning evidence. |
| Final truth label (`something` / `nothing`) and anchor write-back | **Human Analyst** (`review/verdicts.py`) | Machine never overrules operator; prevents self-poisoning feedback loops (same rule as Elastic's Dec 2026 auto-close restriction). |

### 3.3 How an Unsigned Find Surfaces (Zero-Rule Discovery)
Suppose an attacker uses a never-before-seen tool or living-off-the-land sequence on a host, matching **zero** Sigma or SPL rules:
1. **By Learned Normal (Stage 0b):** The host's hourly activity deviates from its FFT-learned cycle (`baselines.py`), or a co-occurring entity subgraph yields a high `tail_remarkability * cohesion` score whose conformal p-value falls below `alpha_unusual` (`funnel.py`) against that source's 7+ day benign null.
2. **By Dual-Channel Cousins (Stage 0c):** Even if the volume is quiet and looks normal in isolation, `unit_relation.py` compares the unit's **structural class-bigram shape** separately from its **literal vocabulary** against prior `confirmed_finding` anchors. A new binary executing the *same behavioural sequence* (e.g., discovery -> archive -> outbound transfer) registers `shape=EXACT/SIMILAR, vocabulary=NOT_AT_ALL` and enters the Hallucination Bin as a **structural cousin**.
3. **By Benign-Cousin Preservation:** If the attacker mimics an admin script previously marked `nothing`, `exact_only` suppression silences only the exact admin pattern; the variant's non-zero delta in time, entity, or sequence still surfaces for investigation.

### 3.4 How a Signature Hit Is Treated
A Sigma (`detection_mcp.py`) or `spl_detections.yaml` hit is **never a verdict and never directly `act`**. It enters Stage 1's Hallucination Bin as a low-cost lead carrying `(rule_id, matching_rows, entities, window)`. It still passes through Stage 2 (native-source context expansion to see whether it was blocked, benign admin work, or part of a chain) and Stage 3 (grounded challenge + `_outcome_gate` + Path Gate). A noisy rule that repeatedly leads to analyst `nothing` verdicts accumulates dead-end decay in Stage 4 rather than flooding `act`.

---

## 4. What's New vs. Proven Bits (Hunt)

**What has no published or shipping equivalent:**
1. **Dual-channel conformal discovery + shape-vs-vocabulary cousin radar feeding a native-source LLM investigator with a bi-temporal compounding Hallucination Bin.** Shipping open-source SOCs (AiSOC, FunnyWolf, Nebulock ATHF) run static alert-triage queues; provenance IDS papers (KAIROS, MAGIC) require OS-level auditd/Sysmon GNN training and have no LLM investigator or compounding analyst anchor store; CROGL uses a proprietary enterprise knowledge graph without published conformal calibration or Bully's shape/vocab cousin split; Bully (`blog.zsec.uk/bullyingllms/`) applies the Hallucination Bin + known-defense decay to offensive 0-day fuzzing, not multi-index defensive SIEM hunting.
2. **Asymmetric `exact_only` recorded-negative suppression:** Using recorded benign verdicts to silence exact repeats (driving down cost-per-finding) while deliberately keeping *near-benign cousins* eligible for investigation — preventing attackers from hiding inside an analyst's "ignore this tool" rule.

**Proven bits borrowed and exact Portal targets:**
- **Bully (`blog.zsec.uk/bullyingllms/`, 2026-04-04):** Hallucination bin (Gate 0), recorded negatives / known-defense priority decay, compounding RAG loop, cost-per-finding tracking. *Portal target:* `review/store.py`, `review/verdicts.py`, `investigator/jobs.py` (cost ledger).
- **CROGL (`crogl.com`, US12277177B1):** Native-format source interrogation without schema normalization, neuro-symbolic harness, full audit lineage. *Portal target:* `investigator/evidence_splunk.py` + `replay.py` (already aligned; **changes nothing** in query transport).
- **Conformal Prediction for Anomaly Control (`review/funnel.py`, `calibration.py`):** Distribution-free `(1 - alpha)` false-raise control replacing hand-tuned thresholds that produced 81% benign FP. *Portal target:* wire `review/funnel.py` into `investigator/team.py:bootstrap`.
- **KAIROS (Cheng et al., IEEE S&P 2024, [arXiv:2308.05034](https://arxiv.org/abs/2308.05034)):** Compact anomalous provenance subgraph extraction (no GNN vendoring; graph compression principle only). *Portal target:* `core/hunt/graph.py` + `investigator/team.py:_lead_session`.
- **ExCyTIn-Bench (Wu et al., [arXiv:2507.14201v2](https://arxiv.org/html/2507.14201v2), best reward 0.368) & Cyber Defense Benchmark ([arXiv:2604.19533](https://arxiv.org/abs/2604.19533), best open-hunt recall 3.8%):** Proves open-ended raw-log discovery fails at the frontier while path-grounded verification is gradable. *Portal target:* Path Gate in `investigator/challenge.py:_verdict`.
- **Elastic Security Labs ([Aug 2026](https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents), 60%->92% triage agreement with prior closure context; [Dec 2026](https://www.elastic.co/security-labs/blog/ai-alert-triage-auto-close-soc-cases), no self-feeding auto-closed history; [kibana#247965](https://github.com/elastic/kibana/pull/247965), drop uncited alert IDs):** Validates analyst-only compounding and strict citation grounding. *Portal target:* `challenge.py:_step_tally` + `review/verdicts.py` (operator-only anchor promotion).
- **pySigma + `splunk/security_content` (Apache 2.0 / LGPL-2.1):** Cheap deterministic lead generator. *Portal target:* `portal/modules/detection/tools/detection_mcp.py` called as Stage 0a in `investigator/team.py:bootstrap`.
- **PEAK ([Splunk SURGe](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html)):** Operational split between baseline observation and confirmed hypothesis (`act`). *Portal target:* `investigator/loop.py:instructions` + `challenge.py:_hostile_majority`.
- **Drain3 (`logpai/Drain3`, MIT):** Streaming log template mining for high-volume sourcetypes. *Portal target:* optional Stage 0b enhancer for noisy sourcetypes; **changes nothing in Slice 1–3** (unverified gain over `hunt/graph.py` until measured).

---

## 5. Constraints Check (Hunt)
- **64 GB Mac, local models only:** Stage 0 runs in Splunk + pure Python/NumPy + EmbeddingGemma 2 (`:8946`, <1 GB RAM). Stage 2–3 use the existing `Qwen4-35B-A3B-oQ4e-mtp` seat on oMLX (`:8085`). No new heavy model or GNN training.
- **Real multi-index Splunk, blind evaluation:** `review/wall.py`'s `assert_label_free` and static AST `scan_source` guard Stage 0 and Stage 1; keys (`corpora/botsv2_keys/keys.jsonl`) are read only by the post-hoc grader.
- **No hand-written attack shapes, field-name maps, or word lists in the decision path:** Signature YAML/SPL content is strictly an external input to Stage 0a (producing unprivileged leads), never a decision rule in Stage 1–3. `graph.py` uses Splunk's own `segmenters.conf` breakers; `unit_relation.py` uses schema-free behavioral classes.
- **Deterministic code owns access, limits, evidence, failure handling:** Preserves `spl_guard.py`, `spl_time.py`, `render.py`, `replay.py`, and `_bounded` timeouts.

---

## 6. Hunt Build Order (Each Slice Provable Live in < 1 Day)

Each slice is proven live on **botsv2 attack day**, **botsv2 quiet day**, and **one unseen source/index** (e.g., `hb_flaws_aws` or `hb_ait_wardbeck` from `PROOF_INDEXES` in `knowledge.py:27-45`, never used in training).

1. **Slice H1 — Fix the Promotion Gate & Replay Held Record (Highest immediate signal, < 2 hours)**
   - *Keep:* `investigator/challenge.py`, `loop.py`, `replay.py`.
   - *Change:* Pass `_counted` (not unfiltered `roster`) into `_step_tally` (`challenge.py:523`); remove single-broken-step `ordinary -> act` in `_hostile_majority` (`challenge.py:331-332`); add deterministic **Path Gate** checking that a case's named entities connect across shown rows in time order before `act`.
   - *Live proof:* Replay held 4h botsv2 attack-day JSON + one quiet-day JSON. *Pass:* Case 1 keeps all 7 key items, `act+decide <= 6` on attack day, `act == 0` on quiet day.

2. **Slice H2 — Wire Stage 0b/0d (Conformal Learned Normal + Schema-Free Entity Subgraph) into `team.py:bootstrap` (< 1 day)**
   - *Keep:* `core/hunt/baselines.py`, `core/hunt/graph.py`, `core/hunt/episodes.py`, `core/review/funnel.py`, `core/review/calibration.py`, `core/review/wall.py`.
   - *Delete/Retire:* Unused `core/hunt/notables/` census generators (`merge.py`, `generators.py`, `judge_notables.py`, `relate.py`) once Stage 0b/0d is proven (defer deletion until live proof passes).
   - *Change:* Run Splunk-side hourly count + rare-burst aggregation in `bootstrap`, build conformal `unusual` entity subgraphs, pass top-K subgraphs as initial hypotheses to workers alongside 1 open-sweep worker.
   - *Live proof:* Fresh botsv2 attack day + quiet day + 1 unseen proof index. *Pass:* All 7 botsv2 key items found, wall-clock drops materially below 4 hours, quiet day stays `act == 0`, unseen source produces calibrated leads without schema maps.

3. **Slice H3 — Wire Stage 4 & Stage 0c (Bi-Temporal Compounding Memory + Dual-Channel Cousin Radar + Cost Ledger) (< 1 day)**
   - *Keep:* `core/review/store.py`, `core/review/verdicts.py`, `core/bully/unit_relation.py`, `core/review/knowledge.py`.
   - *Change:* Persist `investigator` cases into `ReviewStore`; wire analyst `something`/`nothing` verdicts to write `confirmed_finding` / `benign_pattern` anchors; query EmbeddingGemma 2 (`:8946`) + `unit_relation.py` (shape vs. vocab) in Stage 0c with `exact_only` benign suppression and dead-end decay; log tokens + wall-seconds per confirmed finding.
   - *Live proof:* Record a `nothing` verdict on a botsv2 quiet-day false lead -> re-run quiet day (verify exact repeat suppressed and query count drops). Record a `something` verdict on one attack step -> run unseen source or second day with variant vocabulary (verify cousin surfaces in Stage 0c).

4. **Slice H4 — Wire Stage 0a (Signature/Detection Leads as Unprivileged Hallucination-Bin Inputs) (< 1 day)**
   - *Keep:* `portal/modules/detection/tools/detection_mcp.py`, `portal/modules/security/core/siem/spl_detections.yaml`.
   - *Change:* Run batched SPL/Sigma queries in `bootstrap` and drop hits into the Stage 1 Hallucination Bin as `status="candidate"` leads (never verdicts).
   - *Live proof:* Botsv2 attack day + quiet day + unseen source. *Pass:* Valid hits accelerate investigation; noisy/blocked hits are demoted by Stage 3 (`_outcome_gate` + Path Gate) and never inflate `act`.

---

# PART II — COMPLIANCE (SAME BLEND PHILOSOPHY)

## 7. Code Walk & Git History Evidence (`HEAD` `21e14c852`)

### 7.1 What Exists in `portal/modules/compliance/` and the Chat Path
- **Deterministic Store & Semantics (Strong):**
  - `compliance_mcp.py`: Addressed reads (`compliance_read`, 6,000-char stated clip), bitemporal register (`compliance_requirement`, `nerc_cip_requirement`), exact-address-first hybrid search (`search_service.py:332-351`), bounded packets (`compliance_context(mode="packet", profile="conformance", budget_tokens=12000)`), sourced 1,246-edge crosswalk (`076089433`), and OSCAL 1.2.3 export (`core/oscal_export.py`).
  - `core/policy_graph.py:1-90` (V6 P2, `28937cf24`, `9f4527ad3`, `28af52fc3`, `5b6556552`): Deterministic typed policy graph following **GraphCompliance** ([arXiv:2510.26309](https://arxiv.org/abs/2510.26309)) — classifies every register node as `premise` (definitions/GTB), `meta_cu` (applicability gate), or `actor_cu` (binding duty) with `{subject, constraint, condition, context}` char spans and `REFERS_TO` closure.
  - `core/obligations.py:1-120` (P3, `95f628049`): Source-anchored `ObligationAtom` decomposition (`ALL_OF`/`ANY_OF`/`SINGLE`, explicit vs. inherited modality, verbatim clause offsets, cadence/exceptions) that avoids one-child placeholders and incidental `"or"` traps.
  - `core/answer_contract.py:1-120` (`42de75953`): Single canonical citation contract replacing 7 divergent regexes and 14 side-classification rules.
  - `core/council.py:1-90` (V6 P5, `d2fdc3d31`): 3-seat sealed listwise judgment over structured JSON packets + separate exception-override pass (scored F2 0.952–1.000 on 30-case probe, per `7388b389d`).
- **Interactive Chat Path (Weak):**
  - `config/portal.yaml:3179-3323` (`auto-compliance::reading`): Runs `Qwen3.6-35B-A3B` (`context_limit: 131072`, `temperature: 0.7`, `presence_penalty: 1.5`, `think: false`, `tool_choice: required`) with **19 tools** and a 55-line free-prose prompt. Calls **none** of `policy_graph.py`, `obligations.py`, `answer_contract.py`, or `council.py`.
  - `portal/platform/inference/router/compliance_quotes.py:113-213` + `tool_repeat.py:434-520` (12-08 fixes `bc826b081`, `98d30fc46`): Pre-budget observation (`observe_results`), refusal marker instead of `""`, flat substring quote stripping (`clean`), and post-hoc warning notices (`finish`).

### 7.2 Git History Evidence — Why Earlier Rounds Did Not Close Chat

| Date / Commit | What Was Tried | Why It Failed or Left Chat Open | How This Design Avoids It |
|---|---|---|---|
| **Sep 2026** (`28937cf24`, `d2fdc3d31`) | V6 typed policy graph (`policy_graph.py`) + 3-seat council (`council.py`). | Built for batch assessment (`operations.judge`), never wired into interactive chat or `compliance_gaps`. | Feeds `policy_graph` (`meta_cu` + `premise` + `REFERS_TO`) and `obligations.py` atoms directly into the interactive chat packet. |
| **Sep 12, 2026** (`7388b389d`) | Regex/number-matching `coverage.py` (`assessment._compare`). | Returned `PARTIAL` for all 4 Parts of CIP-007-6 R2: pulled a 15-month CIP-010 VA cadence against a 35-day CIP-007-6 patch duty, abstained, and downgraded `FULL` -> `PARTIAL`. | Uses deterministic quantity arithmetic ONLY as a structured *lead/hint* on same-scope pairs, never as a unilateral verdict, and records rejected cross-document links as **recorded negatives**. |
| **Sep–Nov 2026** (`42de75953`, `b25be2096`, `cc241a0f6`) | Bounded reading prompt + `answer_contract.py` + `Qwen3.6-35B-A3B` seat (`temperature: 0.7`, `presence_penalty: 1.5`). | Model still writes free prose; `presence_penalty: 1.5` penalizes verbatim token copying; `choice` (Part 2.3 `AND` vs `OR`) and `no_operator_side` (Part 5.2) still fail; `mode="material"` hits 232–490s prefill turns. | Structured per-atom JSON extraction + deterministic rendering + local entailment verifier + removing `mode="material"` from interactive turns + A/B lowering `presence_penalty` & `temperature`. |
| **Dec 8, 2026** (`bc826b081`, `98d30fc46`) | Trimmed 130–181 KB crosswalks on `nerc_cip_requirement`; replaced empty-string truncation with `_TOOL_RESULT_REFUSAL`; added `ComplianceQuotes` notices. | Closed the silent-empty bug, but still delivers broken prose with a footnote; flat substring check cannot catch wrong-side attribution, negation inversions, or unsupported claims. | Replaces post-hoc footnotes with **Hallucination-Bin verification** (per-side span check + local NLI entailment + 1 bounded repair hop) before rendering. |

### 7.3 Critique of `coding_task/BRIEF_COMPLIANCE_BLENDED_ANSWER_20261208.md`
That candidate brief is a strong **first half** (structured `ObligationAtom` packet -> JSON-schema per-atom judgment -> per-side quote check -> local NLI entailment verifier -> 1 repair hop -> deterministic render), but it leaves **four gaps** that our blend closes:
1. **Missing Policy-Graph Context (`policy_graph.py`):** Passing bare `ObligationAtom`s without their `meta_cu` applicability predicates, `premise` definitions (NERC Glossary terms), and `REFERS_TO` cross-references invites false gaps on conditional duties (e.g., High vs. Medium BES Cyber Systems) and `choice` duties (Part 2.3).
2. **No Compounding Precedent or Recorded Negatives:** Every chat turn starts cold. It never learns from analyst-approved determinations (`compliance_notes` / `compliance_review_decide`) or rejected false-positive cross-document links (like the CIP-010 15-month vs. CIP-007-6 35-day collision).
3. **No Deterministic Quantity/Modality Pre-Check:** Code already knows how to compare cadences (`30 days <= 35 days -> stricter`) when scoped to the same duty; surfacing that as an advisory hint inside the packet prevents arithmetic slips without letting regex decide compliance.
4. **Leaves Anti-Verbatim Sampling & `mode="material"` Intact:** `presence_penalty: 1.5` directly fights verbatim span copying inside JSON outputs, and leaving `mode="material"` callable keeps the 490s latency cliff open.

---

## 8. The Compliance Blend — Architecture & Flow

### 8.1 Text Flow Diagram

```text
  [Analyst Question -> `auto-compliance::reading` (:9099 Pipeline -> :8937 MCP)]
         │
         ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 0 — DETERMINISTIC EVIDENCE & GRAPH ASSEMBLY (Code, 0 LLM Tokens)       │
│  [0a. Address & Policy-Graph Closure]   [0b. Precedent & Cousin Lookup]      │
│   Exact-address resolve (`search_        Query Bi-Temporal Precedent Store   │
│   service.py`) + `policy_graph.py`       (`compliance_notes` + verified      │
│   (`meta_cu` applicability + `premise`   determinations + `crosswalk.json`   │
│   glossary + `REFERS_TO`) +              cousin obligations):                │
│   `obligations.py` (`ObligationAtom`     • Inject prior verified rulings     │
│   list with verbatim char offsets)       • Suppress recorded-negative links  │
│                                            (e.g., cross-std cadence noise)   │
│  [0c. Bounded Packet + Quantity Hints]                                       │
│   `compliance_context(mode="packet", budget_tokens=12000)` — NO `material`   │
│   + deterministic cadence/threshold comparison hints (advisory leads only)   │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ Structured Packet (atoms + sides + precedents)
                                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 1 — STRUCTURED MODEL JUDGMENT (Model Decides Per Atom -> Halluc. Bin)  │
│  • Native JSON-schema structured output on Qwen3.6-35B-A3B (oMLX/Ollama)     │
│  • Emits one record per `ObligationAtom`:                                    │
│    {atom_id, applicability, standard_quote, standard_ref, operator_quote,    │
│     operator_ref, assessment: matches|stricter|looser|narrowed|unaddressed|  │
│     unverified, reason}                                                      │
│  • Every record starts in the HALLUCINATION BIN (unverified until Stage 2)   │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ Candidate Atom Judgments
                                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 2 — TWO-GATE VERIFICATION & REPAIR (Code + Small Local NLI Model)      │
│  Gate 2a — Per-Side Provenance Check (Code, `answer_contract.py`):           │
│    • `standard_quote` must be verbatim substring of THAT `standard_ref`      │
│    • `operator_quote` must be verbatim substring of THAT `operator_ref`      │
│    • `positive_result_seen=True` forbids "no results" / empty atom array     │
│  Gate 2b — Span-Level Entailment Check (LettuceDetect ModernBERT ~395M MIT): │
│    • Checks that `reason` + `assessment` are entailed by (`standard_quote`   │
│      + `operator_quote` + `premise` definitions) — catches negation flips,   │
│      `AND`/`OR` choice errors, and unsupported leaps (<100ms on Apple Silicon│
│  Repair: If any atom fails 2a or 2b -> ONE bounded repair hop naming the     │
│    exact failing `atom_id` and reason. Still failing -> marked `UNVERIFIED`  │
│    (never hidden, never shipped as verified prose).                          │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ Verified + Explicitly-Flagged Atom Records
                                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 3 — DETERMINISTIC RENDER & COMPOUNDING MEMORY (Code + Analyst)         │
│  • Code renders per-Part bullets + `Quoted sources:` directly from verified  │
│    records (exact checked spans only; zero post-hoc quote-stripping drift)   │
│  • Analyst confirmation (`compliance_review_decide` / `compliance_note`)     │
│    writes back to Bi-Temporal Precedent Store:                               │
│    - Verified mapping -> reusable precedent & cousin anchor                  │
│    - Rejected mapping -> recorded negative (prevents repeat false conflicts) │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 8.2 Division of Control: Code vs. Model (Compliance)
- **Code decides:** exact address resolution, `meta_cu`/`premise`/`ObligationAtom` extraction, 12k-token packet bounds (forbidding `mode="material"` in interactive turns), per-side verbatim span verification (`answer_contract.py`), refusal on budget exhaustion, deterministic Markdown rendering, and precedent/negative-link storage.
- **Small local NLI verifier decides:** whether each `reason` + `assessment` is entailed by its cited spans (`LettuceDetect` `lettucedetect-large-modernbert-en-v1`, ~395M params, MIT, **79.22% example-level F1 on RAGTruth**, <100 ms on Apple Silicon; preferred over `MiniCheck-Flan-T5-Large` [770M, Apache 2.0, ~74.7% BAcc on LLM-AggreFact] for MIT license + token-level span localization). Degrades gracefully to Gate 2a + explicit `entailment_unverified` badge if down.
- **LLM decides:** semantic interpretation of operator procedures against each obligation atom (whether a procedure matches, narrows a choice, exceeds, or misses a duty) and any single bounded repair hop.
- **Human Analyst decides:** final compliance determination and precedent/recorded-negative promotion.

### 8.3 What's New vs. Proven Bits (Compliance)
**What has no published equivalent:** Combining **GraphCompliance's typed policy graph** (`premise`/`meta_cu`/`actor_cu`, [arXiv:2510.26309](https://arxiv.org/abs/2510.26309)) + **schema-constrained per-atom extraction** + **local encoder entailment verification** (`LettuceDetect`, [KRLabsOrg/LettuceDetect](https://github.com/KRLabsOrg/LettuceDetect)) + **Bully-style compounding precedent & recorded-negative memory** inside a local 64 GB interactive chat loop. Existing legal/regulatory benchmarks (LegalBench-RAG [arXiv:2408.10343](https://arxiv.org/abs/2408.10343), precision 1.29% at k=64; RIRAG-2025 [ObliQA](https://aclanthology.org/2025.regnlp-1.1/), recall@10 0.787 vs. local 7–12B generation RePASs 0.33–0.43 in [LeSeR arXiv:2412.06009](https://ar5iv.labs.arxiv.org/html/2412.06009); [ObliQA-MP](https://aclanthology.org/2025.nllp-1.10/)) stop at single-turn RAG and never close the analyst-verified compounding loop.

### 8.4 Constraints Check (Compliance)
- **64 GB Mac, local models:** `Qwen3.6-35B-A3B` (already seated) + `LettuceDetect` ModernBERT-large (~395M params, <1 GB RAM, native ARM64 MPS/CPU). No cloud calls.
- **No word lists or phrase matching in the decision path:** Entailment and schema validation replace ad-hoc prose heuristics; ordinary non-requirement questions keep today's search/read path.
- **Deterministic access, limits, evidence, failure handling:** Hard 12k-token packet cap in interactive chat; per-side `answer_contract.py` validation; explicit `UNVERIFIED` tagging on failed repair.

### 8.5 Compliance Build Order (Each Slice Provable Live in < 1 Day)
All slices are proven live on the **6 CIP-007-6 cases** (`scripts/compliance_acceptance.py`) and the **CIP-010-4 R1 question** on `auto-compliance::reading`.

1. **Slice C1 — Structured `ObligationAtom` + `policy_graph` Packet + Per-Side Quote Verification (< 1 day)**
   - Enrich `compliance_context(mode="packet")` with `obligations.py` atoms + `policy_graph.py` `meta_cu`/`premise` closures; emit JSON-schema per-atom judgments; validate each quote strictly against its named side/section via `answer_contract.py`; render deterministically; disallow `mode="material"` in interactive chat; A/B `presence_penalty: 0.0, temperature: 0.1` vs. incumbent `1.5 / 0.7`.
   - *Live proof:* CIP-010-4 R1 returns grounded register quotes (never "no results", latency < 60s); 6/6 CIP-007-6 cases have 0 altered words and 0 cross-side misattributions.
2. **Slice C2 — Local Entailment Gate (`LettuceDetect`, MIT) + One Bounded Repair Hop (< 1 day)**
   - Add optional host-native ARM64 verifier service (unreserved port registered in `config/portal.yaml` and `.env.example`, graceful degradation when down); wire into `compliance_quotes.py` / Pipeline router for per-atom entailment check + 1 targeted repair hop.
   - *Live proof:* Catches `choice` (Part 2.3 `AND` vs `OR`) and `no_operator_side` (Part 5.2) fabrications on CIP-007-6 acceptance cases at < 100 ms/atom overhead; verified answers pass cleanly.
3. **Slice C3 — Bi-Temporal Precedent & Recorded-Negative Memory + Cousin Surfacing (< 1 day)**
   - Wire analyst decisions (`compliance_review_decide` / `compliance_note`) to persist verified obligation mappings and rejected false links (recorded negatives) into the store, surfaced in Stage 0b alongside `crosswalk.json` cousin obligations.
   - *Live proof:* Record a negative on the CIP-010 15-month vs. CIP-007-6 35-day collision -> re-run CIP-007-6 R2 (collision suppressed). Record a verified CIP-007-6 R2 precedent -> ask about CIP-010-4 R1 (related precedent/crosswalk context surfaces cleanly).

---

## Sources

- Andy Gill, *Bullying LLMs into submission to find 0days at scale* (2026-04-04), <https://blog.zsec.uk/bullyingllms/> (local mirror: `coding_task/bully/BULLY_CONCEPT_SOURCE.md`)
- Crogl Autonomous SOC & Neuro-Symbolic Knowledge Graph (US12277177B1), <https://crogl.com> (detailed internal benchmark accuracy: **unverified**)
- Chona, Kozlov, Kumar, *Cyber Defense Benchmark*, <https://arxiv.org/abs/2604.19533>
- Wu et al., *ExCyTIn-Bench*, <https://arxiv.org/html/2507.14201v2>
- Cheng et al., *KAIROS* (IEEE S&P 2024), <https://arxiv.org/abs/2308.05034>
- Elastic Security Labs, *Alert Triage Self-Correcting Agents* (Aug 2026), <https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents>; *Auto-Close SOC Cases* (Dec 2026), <https://www.elastic.co/security-labs/blog/ai-alert-triage-auto-close-soc-cases>; uncited-alert filter <https://github.com/elastic/kibana/pull/247965>
- Splunk SURGe, *PEAK Threat Hunting Framework*, <https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html>
- SigmaHQ (`pySigma` / `pySigma-backend-splunk`), <https://github.com/SigmaHQ/pySigma-backend-splunk>; Splunk Security Content (ESCU), <https://github.com/splunk/security_content>
- *GraphCompliance: Structure-Aware Regulatory Compliance through Policy-Context Graph Alignment*, <https://arxiv.org/abs/2510.26309> (exact per-dataset table values: **unverified** this pass)
- KRLabsOrg, *LettuceDetect* (ModernBERT, MIT, 79.22% F1 on RAGTruth), <https://github.com/KRLabsOrg/LettuceDetect>
- Tang et al., *MiniCheck & LLM-AggreFact* (Apache 2.0 for Flan-T5-Large, ~74.7% BAcc), <https://github.com/Liyan06/MiniCheck>
- Pipitone & Houir Alami, *LegalBench-RAG*, <https://arxiv.org/abs/2408.10343>
- Gokhan et al., *RIRAG-2025 / ObliQA*, <https://aclanthology.org/2025.regnlp-1.1/>; *LeSeR*, <https://ar5iv.labs.arxiv.org/html/2412.06009>; *ObliQA-MP*, <https://aclanthology.org/2025.nllp-1.10/>
