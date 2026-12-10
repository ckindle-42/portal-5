# Independent Design: Local AI Security Analyst (`neon`)

**Date:** 2026-12-10  
**Seat:** `neon` (independent design — no cross-seat review yet)  
**Target product:** A fully local AI security analyst on a 64 GB Apple M-series host (oMLX `:8085` + Ollama `:11434`, plus optional P40 host) over a ~275M-event Splunk estate (BOTS v1–v3, ATT&CK datasets) and Malcolm network traffic analysis, with zero cloud inference and zero API-key dependencies.

---

## Executive Summary

Portal 5 currently carries **~118,000 lines of security code** split across five overlapping subsystems (`investigator/`, `casefile/`, `hunt/` + `hunt/notables/`, `review/`, `bully/`, plus `baseline_rba/`), none of which achieves the product goal:

- The **reference investigator** (`767da6769ffa4e0e9223c007f5409210`) achieved depth (8 cases, ~10+ Case 1 facts) by spending **442 queries, 353 model turns, 22,016.7 summed model-seconds, and ~165 minutes wall time** — 69% of model time was burned by fresh-session challenge re-investigations (`DIAG_SECURITY_INVESTIGATION_20261210.md:50-70,189`).
- The **casefile collector** (`casefile_btun_live_20261210.json`) was fast (**18 queries, 95.1 s, 2 model calls**) but shallow (**3 of 12 Case 1 facts**) because it lacks host→IP resolution, searches the three loudest sourcetypes instead of sensor sourcetypes, clips process command lines without decoding, never pivots laterally, and cannot discover leads without an alert (`DIAG_SECURITY_INVESTIGATION_20261210.md:144-202`).
- **Zircolite v4.10.2** scanned a full `botsv2` day in **55.5 s** (170,572 events, 36 rules matched, 1.03 GB RSS) while the incumbent `risk_hunt` crashed at **222.3 s** (`TRIAL_T036_ZIRCOLITE_20261210.md:65-70`).

This design replaces those five fragmented engines with one unified four-layer architecture — **Typed Evidence Workbench + Multi-Signal Funnel + Shared-Graph Analyst**:

1. **Layer 0 (Multi-Substrate Adapters & Verified Schema Map):** Read-only Splunk, DuckDB, Malcolm/Zeek, and Zircolite/EVTX adapters paired with a cached, row-verified per-sourcetype role map (Auto-Prov pattern).
2. **Layer 1 (Proactive Multi-Signal Discovery Funnel):** Four cheap deterministic channels (Sigma/Zircolite bit, rarest-first `tstats` + TSFM/MAD volume & first-seen deviations, Malcolm/RITA network beacon/DNS analytics, and EmbeddingGemma-2 behavioral/outcome-memory cousins) rank entity-hour leads without putting an LLM on raw volume.
3. **Layer 2 (Typed Evidence Workbench & Live Provenance Graph):** Deterministic typed operations (`resolve_identity`, `sourcetype_profile`, `process_tree` with automatic Base64/UTF-16LE/hex decoding, `network_flows` with FTP/beacon extraction, `auth_and_account_graph`, `temporal_trace`, plus a gated SPL escape hatch) populate a row-cited entity-relation graph.
4. **Layer 3 (Bounded Local-Model Reasoning, Shared-Graph Verification & Asymmetric Verdict Gate):** The local model (`Qwen4-35B-A3B-oQ4e-mtp`) frames hypotheses, selects typed workbench operations, interprets decoded artifacts, and challenges claims *against the already-collected graph first* (0–4 targeted disconfirmation queries instead of 248 fresh re-searches). Code enforces three-way verdicts (`malicious`, `benign`, `insufficient` with explicit `logs_missing`/`coverage_truncated` reasons) and writes human dispositions (`CONFIRMED`/`BENIGN_SCOPED`/`UNSURE`) to an append-only ledger.

---

## 1. Problem Model

A useful security analyst performs six distinct cognitive and mechanical activities, connected by a persistent memory loop:

| Stage | Analyst Question | Primary Failure Mode When Done Poorly |
|---|---|---|
| **1. Discovery** (proactive, no alert) | *In 10M–275M events, which entities or clusters merit attention right now?* | Blind sampling misses attacks (legacy `core/hunt` read 0.117% of `botsv2`, missing a 4,854-event scanner; `LANDSCAPE_DEEP_20261210_agy-neon.md:45`). Raw-log LLM scanning fails (Cyber Defense Benchmark best frontier model: 3.8% event recall; [arXiv:2604.19533](https://arxiv.org/abs/2604.19533)). LLM classifiers over-alert (SOCBench: 36–86% FP rate on benign traffic; [DeepTempo 2026-06-30](https://www.deeptempo.ai/blogs/the-36-percent-false-positive-problem-with-llm-in-the-soc)). |
| **2. Hypothesis** | *What competing stories (malicious vs. ordinary/authorized) could explain this lead, and what observable evidence would distinguish them?* | Searching without a hypothesis turns into an unbounded fishing expedition (PEAK framework; [Splunk SURGe](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html)). Confirming only one hypothesis creates tunnel vision. |
| **3. Evidence Gathering** | *What actually happened around this entity across endpoint, auth, network, DNS, and sensor logs?* | Relying on CIM alone misses raw sensor transcripts (`stream:ftp`, `stream:tcp`, `suricata`). Relying on LLM-authored SPL burns model time on empty/syntax-error queries (127 empty + 11 errors = 3,253.6 model-seconds in reference; `DIAG_SECURITY_INVESTIGATION_20261210.md:53-54`). |
| **4. Pivoting** | *Given an observed artifact (IP, credential, hash, C2 domain, scheduled task, registry path), what else does it touch?* | Static single-host packs cannot pivot (`engine.py:260-261` rejects pivots). Unbounded pivots explode on shared infrastructure (DCs, monitoring accounts, broadcast/multicast). |
| **5. Scoping** | *What is the full blast radius (hosts, accounts, persistence, dwell time, synchronized C2 start/stop)?* | Stopping at the first malicious signal (`casefile_btun_live_20261210.json:12-24` closed `malicious` on `wrk-btun` alone while missing `venus`, `mercury`, `wrk-klagerf`, `svcvnc`, and `45.77.65.211`). |
| **6. Conclusion** | *Is the evidence sufficient to call this `malicious`, `benign`, or `insufficient`, and can every claim survive hostile audit?* | Conflating "nothing malicious found" with `benign` when logs are missing or truncated. Letting ungrounded model claims or ungrounded challenger votes decide (`APPROACH_COMPLIANCE_HUNT_20261208.md:15-17`; reference Case 1 claimed `admin/get.php` and `amsiInitFailed` with zero matching rows, `DIAG_SECURITY_INVESTIGATION_20261210.md:91`). |

### Where Speed and Depth Do NOT Conflict

A central finding of `DIAG_SECURITY_INVESTIGATION_20261210.md:128-137` is that **most of the depth gap between the 95-second casefile and the 165-minute reference investigator is mechanical, not cognitive**:

- **Host↔IP↔User identity resolution** (`wrk-btun` ↔ `10.0.2.107` ↔ `billy.tun`) is a deterministic query over traffic/auth/DHCP logs.
- **Entity-scoped sourcetype discovery** (`stats count by sourcetype` for `{host, ip}` ranked by hit rarity, not global volume) immediately surfaces `stream:ftp`, `stream:tcp`, `stream:dns`, and `suricata` in ~1–3 s.
- **Full command-line retrieval + deterministic decoding** (Base64 UTF-16LE/UTF-8, hex, gzip) recovers encoded PowerShell (`F6`), `schtasks /TN` (`F10`), and registry paths (`F11`) in one query + milliseconds of Python, whereas the LLM cannot reliably decode Base64 in-weights (and hallucinated unshown strings in the reference).
- **FTP transcript & beacon-table aggregation** (`stream:ftp` USER/PASS/RETR/NLST and `stream:tcp` `min(_time)/max(_time)` by `src_ip`) recovers `F3–F5, F7, F12` deterministically in seconds.
- **Auth & account mutation graphs** (`4648`/`4624` by `src_user`/`user`, `4720`/`4732` by account) recover lateral targets and persistence accounts (`F2, F8, F9`) deterministically.
- **Local Sigma scanning** (Zircolite over exported/EVTX telemetry) evaluates thousands of rules in seconds rather than minutes.

In all of these operations, **replacing LLM-authored SPL with deterministic code makes the analyst simultaneously faster AND deeper**.

### Where Speed and Depth Genuinely Conflict

Four real tradeoffs remain and must be managed explicitly by architecture and budgets:

1. **Estate Breadth vs. Per-Lead Depth:** In an alert-free 12–24h estate window, 71% of the reference investigator's queries (313/442) were spent on estate baselines and ordinary cases (`DIAG_SECURITY_INVESTIGATION_20261210.md:83`). Checking every quiet host deeply is slow; skipping quiet hosts risks missing low-and-slow compromises. *Resolution:* cheap multi-signal Layer-1 scoring covers 100% of the estate statistically, while deep Layer-2/3 investigation runs only on top-K ranked leads plus a small mandatory blind-sweep quota.
2. **Multi-Hop Pivot Depth vs. Fan-Out Explosion:** Following `billy.tun` → `service3` → 6 hosts → all processes/network flows on `mercury` (a Domain Controller) can pull millions of benign events. *Resolution:* typed pivots rank target hops by rarity/anomaly (e.g., excluding high-degree routine hubs like monitoring accounts unless directly implicated) and enforce per-case hop and row budgets, recording every omitted hop in `missing_evidence`.
3. **Adversarial Verification Depth vs. Model Latency:** Fresh-session independent challenge catches confirmation bias but consumed 69% of total model time (15,155.3 s) in the reference run (`DIAG_SECURITY_INVESTIGATION_20261210.md:69,189`). Purely passive review of the lead's prose risks rubber-stamping. *Resolution:* verify against the **shared provenance graph and raw rows first** (zero new queries for already-fetched facts), reserving a 2–4 query disconfirmation budget for unproven or contested edges.
4. **Evidence Completeness vs. Local Context & Query Limits:** Unscoped aggregates hit Splunk's 60 s cap (`R13`/`R17` read 10M–18M events; `DIAG_SECURITY_INVESTIGATION_20261210.md:73`), while dumping 100+ raw rows overflows local model attention and triggers compaction (`_fit` at `loop.py:720-731`). *Resolution:* aggregate-first queries (`tstats`/grouped `stats`), distinct-command-line deduplication, explicit truncation accounting, and context-segmented worker reads for bulky artifacts.

---

## 2. Architecture

### System Overview

```text
┌───────────────────────────────────────────────────────────────────────────┐
│ LAYER 0: MULTI-SUBSTRATE ADAPTERS & VERIFIED SCHEMA MAP                   │
│  Splunk REST (tstats/search) │ DuckDB (offline) │ Malcolm/Zeek │ Zircolite│
│  [Cached, row-verified per-sourcetype role & identity field map]          │
└───────────────────┬───────────────────────────────────────┬───────────────┘
                    │ (Estate summaries & exports)          │ (Typed queries)
                    ▼                                       │
┌───────────────────────────────────────────────────────┐   │
│ LAYER 1: PROACTIVE MULTI-SIGNAL DISCOVERY FUNNEL      │   │
│  1. Sigma/Zircolite bit (cheap rule provenance)       │   │
│  2. Rarest-first census + TSFM/MAD volume & 1st-seen  │   │
│  3. Malcolm/Zeek/RITA beacon & DNS-entropy analytics  │   │
│  4. EG2 conformal behavioral & outcome-memory cousins │   │
│  ──► Ranked Entity-Hour Candidate Ledger + Coverage   │   │
└───────────────────┬───────────────────────────────────┘   │
                    │ (Top-K leads + mandatory blind sweep) │
                    ▼                                       ▼
┌───────────────────────────────────────────────────────────────────────────┐
│ LAYER 2: TYPED EVIDENCE WORKBENCH & LIVE PROVENANCE GRAPH (Code-Owned)    │
│  Typed Ops: resolve_identity · sourcetype_profile · process_tree+decode   │
│             network_flows · auth_account_graph · temporal_trace · spl_raw │
│  Outputs:   Numbered rows [R1..Rn] · Row-cited Entity/Relation Graph      │
│             Derived Decoded Artifacts · Content-Class Coverage Ledger     │
└───────────────────┬───────────────────────────────────────▲───────────────┘
                    │ (Compact graph + cited rows + ledger) │ (Next 1-3 ops)
                    ▼                                       │
┌───────────────────────────────────────────────────────────────────────────┐
│ LAYER 3: BOUNDED LOCAL-MODEL ANALYST, VERIFIER & VERDICT ENGINE           │
│  1. Lead Analyst (Qwen4-35B-A3B, oMLX :8085): hypotheses, op selection,   │
│     competing explanations, row-cited claims, ATT&CK mapping              │
│  2. Artifact Worker (clean isolated context, ≤2/case): deep decode/script │
│  3. Shared-Graph Verifier: audits citations & graph path; ≤2-4 targeted   │
│     disconfirmation queries ONLY for contested/missing edges              │
│  4. Deterministic Verdict Gate (Code): malicious / benign / insufficient  │
│     (logs_missing | coverage_truncated | budget_exhausted | conflicting)  │
└───────────────────┬───────────────────────────────────────────────────────┘
                    │ (Candidate case + checkable evidence)
                    ▼
┌───────────────────────────────────────────────────────────────────────────┐
│ APPEND-ONLY DECISION & OUTCOME LEDGER (SQLite + Frozen JSON Receipts)     │
│  Human Analyst: CONFIRMED │ BENIGN_SCOPED (with scope/expiry) │ UNSURE    │
│  Only human dispositions update Layer 1 cousin memory (demote-only).      │
└───────────────────────────────────────────────────────────────────────────┘
```

### Responsibility Split: Deterministic Code vs. Local Models vs. Established Tools

| Responsibility | Owner | Rationale |
|---|---|---|
| Query execution, time bounds, `spl_guard` safety, row caps, truncation flags, and content-class coverage tracking | **Deterministic Code** | Prevents syntax errors, 60s full-index scans, silent truncation, and prompt-injection execution (`evidence_splunk.py`, `spl_guard.py`, Atlas coverage ledger pattern). |
| Multi-signal estate triage (census, first-seen, burst/TSFM residuals, RITA/Malcolm beacon scoring, EG2 conformal scoring) | **Established Tools + Deterministic Code** | Keeps LLMs off raw volume (SOCBench 36–86% benign FP; Cyber Defense 3.8% recall). Zircolite scans 170K events in 22 s (`TRIAL_T036_ZIRCOLITE_20261210.md:67`). |
| Typed entity pivots (host↔IP, sensor sourcetype profile, process tree, auth/account graph, FTP/TCP extraction, Base64/UTF-16LE/hex decode) | **Deterministic Code** | Eliminates 127 empty SPL queries and recovers F1–F12 facts mechanically without burning model seconds (`DIAG_SECURITY_INVESTIGATION_20261210.md:128-137`). |
| Per-sourcetype schema mapping for unknown indexes | **Code Heuristics + One-Time Model Synthesis (Code-Verified)** | Auto-Prov pattern ([arXiv:2603.17100](https://arxiv.org/abs/2603.17100)): avoids hardcoded field tables (`D-NAME-TABLE`) while verifying every synthesized field against real returned rows before caching. |
| Hypothesis framing (PEAK/ABLE), selecting next typed workbench ops, semantic interpretation of decoded payloads, comparing cross-host behavior, judging ordinary vs. hostile (Tor, sinkhole, SSH noise, monitoring) | **Local Models** (`Qwen4-35B-A3B-oQ4e-mtp` via Pipeline `:9099` → oMLX `:8085`) | Exactly the four judgement acts identified in `DIAG_SECURITY_INVESTIGATION_20261210.md:138`. Structured JSON schema output keeps parsing reliable. |
| Citation verification, graph-path connectivity check, grounding filter, and final 3-way verdict gate (`malicious` / `benign` / `insufficient`) | **Deterministic Code** (+ optional lightweight local NLI check on P40/CPU) | Code owns the final label (`casefile/engine.py:329-344`, Spoor citation contract, Actaeon/soc-ai `logs_missing` downgrade). Missing logs or unverified citations can never pass as `benign` or `malicious`. |
| Final ground truth, scoped benign suppression, and memory compounding | **Human Analyst** (via `review_mcp` `:8943`) | Models propose; humans decide (`CONFIRMED` / `BENIGN_SCOPED` / `UNSURE`). Demote-only autonomy (Vigil-SOC pattern). |

### Concepts Combined From Research & Established Systems

1. **Multi-channel conformal funnel + Sigma bit** (`portal/modules/security/core/review/funnel.py`, Zircolite v4.10.2, LogLM architectural split from [DeepTempo](https://www.deeptempo.ai/loglm)): cheap deterministic/encoder scoring over 100% of telemetry, escalating only top candidates to the LLM.
2. **PEAK / HEARTH hypothesis structure** ([Splunk PEAK](https://www.splunk.com/en_us/blog/security/peak-hypothesis-driven-threat-hunting.html), [HEARTH](https://github.com/THORCollective/HEARTH)): separates *Baseline* (estate normality) from *Hypothesis* (ABLE: Actor, Behavior, Location, Evidence), and optionally seeds proactive hunts with practitioner hypotheses indexed in local LanceDB.
3. **Auto-Prov schema synthesis + ORTHRUS provenance pruning** ([arXiv:2603.17100](https://arxiv.org/abs/2603.17100), USENIX Security '25): eliminates hardcoded CIM-only / 64-field tables while pruning high-degree benign hubs from the live provenance graph.
4. **Search + Sandbox / Deterministic Decoding** ([Splunk conf26](https://www.splunk.com/en_us/blog/security/conf26-agentic-soc-novice-to-senior.html): 3/3 vs 0/3 at ~20× fewer tokens): never dump raw packet/blob dumps into model context; decode and aggregate in code first.
5. **Context-Segmented Worker Reads** ([arXiv:2609.12839](https://arxiv.org/html/2609.12839)): isolate bulky artifact interpretation (decoded scripts, long transcripts) in a clean worker call so raw noise does not pollute the lead planner's context.
6. **Agentic-SOC Guardrails** (SHERLOCK no-IOC-from-memory & untrusted-data fencing, Spoor `row_id` citation contract, Actaeon/soc-ai `logs_missing` downgrade, Atlas content-class coverage ledger, Vigil-SOC append-only decision ledger & demote-only autonomy; verified in `SECURITY_T047_20261210.md:18`).
7. **Malcolm / Zeek / Suricata + RITA v5 network analytics**: consumes existing Malcolm network metadata (beacons, DNS, HTTP/FTP sessions) directly as a Layer 0/1 substrate rather than forcing Splunk raw searches for packet-level analytics.

### What We Discard (Existing Code & External Alternatives)

| Component | Disposition | Reason (with Evidence) |
|---|---|---|
| `portal/modules/security/core/bully/` (~25K lines) | **Discard** (salvage 3-way human verdict semantics only) | 11 live defects (`D-ENTITY-FIELDNAME`, `D-DEFENSE-CONSTANT`, `D-UNITS-CAP`, `D-NOVEL-UNREACHABLE`), 64-field hardcoded table, 79% script-only code (`LANDSCAPE_DEEP_20261210_agy-neon.md:44`). |
| `portal/modules/security/core/investigator/risk_hunt.py` (2,463 lines) | **Discard** | Crashed on one full `botsv2` day (`>256M chars` export cap at 222.3 s; `TRIAL_T036_ZIRCOLITE_20261210.md:68`), hardcoded `_ENTITY_FIELDS`, signature-only. Replaced by Zircolite/RSigma subprocess via `detection_mcp.py`. |
| `portal/modules/security/core/hunt/` & `hunt/notables/` (~25K lines) | **Discard orchestration** (salvage generic burst math & scoreboard concepts) | Flat 0.117% sampling missed a 4,854-event scanner (`LANDSCAPE_DEEP_20261210_agy-neon.md:45`), source-centric generators capped `botsv2` at 3/15 @50 (`LANDSCAPE_DEEP_20261210_deep-flash.md:101`), LLM-per-cell judge throttled at concurrency 2 (`judge.py:15-24`). |
| `portal/modules/security/core/investigator/challenge.py` fresh-session re-investigation & `_hostile_majority` / ungrounded `_step_tally` | **Discard** | 24 fresh sessions burned 248 queries and 15,155.3 model-seconds re-deriving already-fetched rows (`DIAG_SECURITY_INVESTIGATION_20261210.md:69,81`); broken act rule turned failed attempts into `act` (`APPROACH_COMPLIANCE_HUNT_20261208.md:15-17`). |
| `casefile/evidence.py`'s CIM-only static pack & top-3-loudest raw fallback; `engine.py:260-261` Phase-1 no-pivot wall | **Replace** with Layer 2 Typed Workbench | Directly caused the 3/12 fact gap on `wrk-btun` (`DIAG_SECURITY_INVESTIGATION_20261210.md:146-169,195-201`). |
| `casefile/engine.py` & `reader.py` strict JSON schema, competing explanations, citation gate, asymmetric benign gate | **Keep & Extend** | Already implements working citation/verdict gating (`engine.py:66-240`, `reader.py:122-215`); extend with content-class coverage ledger, `logs_missing` insufficiency reasons, and typed-op selection. |
| `investigator/evidence_splunk.py`, `evidence_duckdb.py`, `spl_guard.py`, `spl_estate.py` | **Keep** | Proven read-only adapters, SPL safety guardrails, and rarest-first estate census (`spl_estate.py:84-98`). |
| Existing MCPs (`review_mcp` `:8943`, `detection_mcp` `:8938`, `mitre_mcp` `:8929`, `vulnintel_mcp` `:8934`, `netforensics_mcp` `:8941`) | **Keep & Consolidate** | Consolidate `review_mcp` onto one unified analyst engine (retiring the 3-way `review_*`/`risk_hunt_*`/`investigation_*` split once live-proven). Refresh `mitre_mcp` to ATT&CK v20.1; keep `detection_mcp` on `pySigma 2.4` + `scan_evtx` (Zircolite). |
| **Vigil-SOC** (`T001`) as a full platform replacement (restart) | **Discard as base; borrow ledger & autonomy patterns** | Adds heavy Postgres/Redis/BullMQ/Bifrost/MCP-runner stack duplicating Portal's Pipeline (`:9099`) and review service (`:8943`), with unproven arm64/local-model performance (`TRIAL_T001_VIGIL_SOC_20261210.md:59-66`). |

---

## 3. Cost Control

The diagnosis (`DIAG_SECURITY_INVESTIGATION_20261210.md:50-70,187-194`) established that **local model inference time (22,016.7 s) dwarfs Splunk search time (922.9 s) by 24×**. Cutting cost without losing depth therefore means attacking **model turns** first and **unscoped Splunk scans** second:

| Reference Cost Driver (`DIAG_SECURITY_INVESTIGATION_20261210.md`) | Reference Cost | How This Design Eliminates / Bounds It | Expected Residual Cost (HYPOTHESIS) |
|---|---|---|---|
| **1. Fresh-session challenge re-investigation** (24 sessions, slots 10–33) | 248 queries · 405.4 s Splunk · **15,155.3 s model** (68.8% of model time) | **Shared-Graph Verifier:** audits claims against already-fetched provenance graph & rows first; max 2–4 targeted disconfirmation queries *only* for contested/unverified edges. | 0–4 queries/case · ~1–2 model turns/case (~60–120 s model) |
| **2. Empty & syntax-error LLM-authored SPL** (127 empty + 11 errors) | 138 queries · 251.2 s Splunk · **3,253.6 s model** (14.8% of model time) | **Typed Workbench Primitives:** code emits validated, schema-verified SPL (`tstats` for aggregates, entity-scoped raw reads for sensors). Free-form SPL restricted to gated escape hatch (max 2–3/case). | ~0 syntax errors; <10% empty queries (legitimate `no_coverage` checks) |
| **3. Multi-session `follow` loops** (6 sessions, 2 rounds) | 116 queries · 213.4 s Splunk · **4,351.5 s model** (19.8% of model time) | **Deterministic 1-hop typed expansion + auto-decoding:** `resolve_identity` → `sourcetype_profile` → `process_tree+decode` → `network_flows` → `auth_account_graph` runs in one code pass before the model reads. | 15–25 typed queries · 2–3 model turns per multi-host case |
| **4. Estate baseline & ordinary cases** (313 off-Case-1 queries) | 313 queries · 612.4 s Splunk · ~6,000+ s model | **Layer 1 Multi-Signal Funnel:** Zircolite (55 s) + rarest-first `tstats` census (~10 s) + Malcolm/RITA beacon summary + EG2 conformal scoring filters the estate deterministically. Only top-K leads (e.g., K=6–8) + 2 blind-sweep probes reach Layer 3. | ~15–25 triage queries · 1–2 min deterministic wall |
| **5. Unscoped wide aggregates** (`R13`, `R17` hit 60 s cap reading 10M–18M events) | 2 queries · **120.5 s Splunk** | Hard guard in Layer 0: `stats count by host` without `tstats` or explicit entity/sourcetype filter is rejected; census uses index-time `tstats` only. | <3 s per census/aggregate query |
| **6. Model residency & memory thrashing** (64 GB unified memory) | Risk of 507 / swap stalls if multiple large models load | **Single primary resident** (`Qwen4-35B-A3B-oQ4e-mtp` on oMLX `:8085`, 20.9 GiB, static system prompt prefix for oMLX prefix-cache reuse). Optional lightweight NLI grounding (`bespoke-minicheck` or `Foundation-Sec-8B`) and `Chronos-2` (120M) run on CPU/MPS or offload to the **P40 box** (`24 GB VRAM`) so oMLX headroom never shrinks. | Zero model swaps during a run; peak unified RAM ≤42–48 GB |

**Projected Operating Envelope (HYPOTHESIS — must be proven live):**
- **Single-lead investigation + 1-hop scope:** 20–40 Splunk queries, 3–5 model calls, **2–5 minutes wall** (matching reference Case 1 depth at ~30–50× lower wall time).
- **Full 12h–24h proactive estate hunt (no alert, e.g. `botsv2` 2017-08-24):** 80–140 total queries, 15–25 model calls, **10–25 minutes wall** (vs. 165 minutes / 442 queries in reference).

---

## 4. Evidence Basis

Every major architectural choice is classified below as **ESTABLISHED** (backed by our live receipts, codebase inspection, or published primary sources) or **HYPOTHESIS** (unproven on our live stack and requiring validation in §5).

| Design Choice | Status | Evidence / Citation |
|---|---|---|
| **Do not put an LLM on raw telemetry volume for proactive discovery** | **ESTABLISHED** | Cyber Defense Benchmark: best frontier model (Claude Opus 4.6) recalls 3.8% of malicious events on raw Windows logs ([arXiv:2604.19533](https://arxiv.org/abs/2604.19533)). SOCBench: frontier LLMs flag 36–86% of benign traffic as malicious ([DeepTempo 2026-06-30](https://www.deeptempo.ai/blogs/the-36-percent-false-positive-problem-with-llm-in-the-soc)). |
| **Replace LLM-authored SPL with typed deterministic pivots (host→IP, sensor sourcetypes, process/auth/account/FTP/TCP)** | **ESTABLISHED** (for cost & Case 1 chain) / **HYPOTHESIS** (for cross-index generalization) | `DIAG_SECURITY_INVESTIGATION_20261210.md:50-58,128-137,195-201` proves 127 empty + 11 error SPL queries cost 3,253.6 model-seconds and all F1–F12 chains except semantic judgement are deterministic once pivots are known. Generalization to non-BOTS schemas is a **HYPOTHESIS**. |
| **Deterministic decoding of Base64/UTF-16LE/hex payloads before model read** | **ESTABLISHED** | `DIAG_SECURITY_INVESTIGATION_20261210.md:91,102,135,161`: reference never stored decoded AMSI/`get.php` text in rows (hallucinated/in-weights reading); casefile clipped the cell at 2,000 chars. [Splunk conf26](https://www.splunk.com/en_us/blog/security/conf26-agentic-soc-novice-to-senior.html): search+sandbox beat decode-into-context 3/3 vs 0/3 at ~20× fewer tokens. |
| **Zircolite v4.10.2 as fast local Sigma pre-filter (replacing `risk_hunt.py`)** | **ESTABLISHED** (speed/stability) / **HYPOTHESIS** (precision) | Live receipt (`TRIAL_T036_ZIRCOLITE_20261210.md:65-70`): Zircolite scanned 170,572 `botsv2` events in 55.5 s (36 rules matched, 1.03 GB RSS) while `risk_hunt` crashed at 222.3 s. Precision of the 36 rules is explicitly unmeasured (`:71`). |
| **Keep `Qwen4-35B-A3B-oQ4e-mtp` as the primary local reasoning seat** | **ESTABLISHED** | Already seated on `security-reviewer`/`security-investigator` (`config/portal.yaml:2946,2992`), completed the full 353-turn `botsv2` reference run (`DIAG_SECURITY_INVESTIGATION_20261210.md:85`), fits 64 GB Mac (20.9 GiB oMLX + GGUF fallback, `config/backends.yaml:351-355`). |
| **Strict-schema reader + code-enforced citation & asymmetric benign gates** | **ESTABLISHED** | Already implemented and live-exercised in `casefile/engine.py:66-240` and `casefile/reader.py:122-215` (`casefile_btun_live_20261210.json:209-217`); aligns with Elastic uncited-alert filter ([kibana#247965](https://github.com/elastic/kibana/pull/247965)), Spoor citation contract, and Actaeon/soc-ai `logs_missing` downgrade (`SECURITY_T047_20261210.md:18`). |
| **Shared-Graph Verifier replacing 248-query fresh-session challenge** | **HYPOTHESIS** | Cost reduction (68.8% of model time) is **ESTABLISHED** from `DIAG_SECURITY_INVESTIGATION_20261210.md:69,189`, but whether shared-graph verification preserves Case 3–8 ordinary-vs-hostile accuracy without confirmation bias is unproven. |
| **Auto-Prov one-time per-sourcetype extraction-map synthesis** | **HYPOTHESIS** | Published concept ([arXiv:2603.17100](https://arxiv.org/abs/2603.17100)), but `SECURITY_T032_20261210.md:19,35-38` confirmed it is unverified on Portal's Splunk estate and needs a concrete schema + validation contract. |
| **TSFM (`Chronos-2` 120M) / EG2 conformal funnel + Malcolm/RITA beacon scoring in Layer 1** | **HYPOTHESIS** | `Chronos-2` (Apache-2.0) and RITA v5 / Malcolm are established tools (`TRIAL_CATALOG_20261210.md:109,182`), and EG2 conformal funnel exists in `review/funnel.py`, but their combined alert-free lead precision/recall on `botsv2` + benign corpora is unmeasured. |
| **Context-Segmented Worker reads for bulky artifacts** | **HYPOTHESIS** | Lifted `gemma-4-E4B` from 0.23 → 0.39 on picoCTF ([arXiv:2609.12839](https://arxiv.org/html/2609.12839)), but `SECURITY_T048_20261210.md:18,33-36` notes it is unmeasured on security evidence packs and 35B models. |
| **Append-only human-disposition ledger compounding across runs** | **HYPOTHESIS** | Proven pattern in Vigil-SOC / Elastic triage (60%→92% verdict agreement with 30-day closure context, [Elastic 2026-08-25](https://www.elastic.co/security-labs/alert-triage-agentic-soc-self-correcting-agents)), but unmeasured in Portal's blind multi-index workflow. |
| **Local NLI grounding (`bespoke-minicheck`) vs. literal/structured grounding** | **HYPOTHESIS** | In `casefile_btun_live_20261210.json:219-265`, `_ollama_score` failed with `ConnectError` and the literal-marker fallback dropped 2 of 11 valid synthesis claims. Reliable local grounding without false drops is unproven. |

---

## 5. Cheapest Decisive Validations

Run these five small, read-only live checks **before building the full system**. Each targets a load-bearing hypothesis that, if falsified, sinks or forces a redesign of a core layer.

### V1 — Typed Pivot Reach & Speed Across Two Leads + One Non-BOTS Index (Tests Layer 2)
- **Hypothesis tested:** Six deterministic typed primitives (`resolve_identity`, `sourcetype_profile`, `process_tree+decode`, `network_flows`, `auth_account_graph`, `temporal_trace`) recover ≥10/12 `F1–F12` facts on `wrk-btun` AND recover the lateral backdoor/account facts on a second lead (`wrk-klagerf`) in ≤35 queries and ≤60 s Splunk time, with zero LLM calls — and execute cleanly on one non-`botsv2` index (e.g., `botsv3` or an ATT&CK index).
- **Smallest live check:** A standalone read-only Python script (~150 lines) calling `SplunkEvidence.query` directly over `botsv2` (`2017-08-24 00:00–12:00Z`) for `wrk-btun` and `wrk-klagerf`, plus one non-`botsv2` index, printing recovered facts, query count, elapsed seconds, and truncated/empty sections.
- **Pass / Kill:** *Pass:* ≥10/12 F1–F12 facts present in returned/decoded rows (including `10.0.2.107`, FTP creds/files, decoded PowerShell, `45.77.65.211`, `svcvnc`, `Updater`, beacon stop times), ≤35 queries, ≤60 s Splunk. *Kill:* If sensor sourcetypes (`stream:*`) or host→IP joins time out or miss on `wrk-klagerf`/second index, Layer 2's typed primitives need redesign before touching Layer 3.

### V2 — Alert-Free Layer-1 Discovery Recall vs. Quiet-Day Noise (Tests Layer 1)
- **Hypothesis tested:** Combining Zircolite Sigma hits (graded for precision from the existing `TRIAL_T036` 36-rule output) + rarest-first `tstats` census + first-seen/4648-burst scoring surfaces `wrk-btun` / `service3` / `45.77.65.211` in the **top 10 entity leads** on `botsv2` `2017-08-24` without an alert, while producing ≤15 leads on a quiet/benign day (`AIT-LDS` or quiet `botsv2`/`botsv3` window).
- **Smallest live check:** (a) Grade the 36 Zircolite rules already captured in `TRIAL_T036` against `botsv2` ground truth (zero new Splunk queries); (b) run 8 deterministic `tstats`/rarity queries on `botsv2` attack day and one quiet day/benign DuckDB corpus; rank entities by composite score.
- **Pass / Kill:** *Pass:* True intrusion entities appear in top 10 on attack day; quiet-day false leads stay manageable (≤15). *Kill:* If Zircolite + `tstats` rarity buries the intrusion below rank 25 or floods quiet days with >50 noisy leads, Layer 1 needs a stronger anomaly/encoder signal (e.g., EG2/TSFM/Malcolm fusion) before proactive mode is viable.

### V3 — Shared-Graph Verifier vs. Fresh-Session Challenge Replay (Tests Layer 3 Cost Control)
- **Hypothesis tested:** A shared-graph verifier given the already-collected evidence rows from the held reference record (`767da6769ffa4e0e9223c007f5409210`, Cases 1–8) and capped at ≤3 targeted disconfirmation queries matches the reference's hostile-vs-ordinary separation on Cases 1–8 without confirmation bias.
- **Smallest live check:** Offline/semi-live replay script feeding each of Cases 1–8's pre-challenge rows (slots 0–9 of `record.json`) into `Qwen4-35B-A3B-oQ4e-mtp` via Pipeline `:9099` with the shared-graph verifier prompt (plus up to 3 live Splunk disconfirmation queries per case if requested).
- **Pass / Kill:** *Pass:* Cases 1–2 remain `malicious`/hostile; Cases 3–8 remain `benign`/`insufficient` (not false-`malicious`), at ≤25 total verifier queries across all 8 cases (vs. 248 in reference). *Kill:* If shared-graph verification rubber-stamps false malicious claims or flips ≥2 ordinary cases to `malicious`, independent challenge queries must be retained (with a higher budget).

### V4 — Three-Way Verdict & Benign-FP Calibration Under Log Ablation (Tests Verdict Defensibility)
- **Hypothesis tested:** On `Qwen4-35B-A3B-oQ4e-mtp`, the strict-schema reader + content-class coverage gate achieves <10% false-malicious rate on ordinary/benign leads (avoiding SOCBench's 36–86% LLM FP cliff) AND forces `insufficient: logs_missing` on 100% of log-ablated cases where a required sensor class is removed.
- **Smallest live check:** Run the reader + verdict gate on 6 ordinary leads (reference Cases 3–8 packs) and 3 ablated packs (e.g., `wrk-btun` with `Endpoint.Processes` or `stream:*` stripped and marked `no_coverage`). Also test whether `bespoke-minicheck` (fixed endpoint) or structured row-entailment grounding eliminates the 2/11 false claim drops seen in `casefile_btun_live_20261210.json:226-250`.
- **Pass / Kill:** *Pass:* 0/6 ordinary leads called `malicious`; 3/3 ablated leads downgraded to `insufficient` with the missing class named; grounding false-drop rate <5%. *Kill:* If `Qwen4-35B` still over-calls `malicious` on ordinary packs, add a calibrated decision seat (e.g., `Strands Decider v2 31B` or `Foundation-Sec-8B` council tie-breaker) before proceeding.

### V5 — Auto-Prov Extraction Map on an Unseen Schema (Tests Layer 0 Generalization)
- **Hypothesis tested:** Deterministic heuristics + one-time `Qwen4-35B` schema synthesis over `fieldsummary` + 5 sample rows produces row-verified entity/timestamp/action mappings on a non-Windows/cloud or Malcolm/Zeek index (`botsv3` CloudTrail/AWS or Malcolm Zeek logs) with ≥90% field validity.
- **Smallest live check:** Run `fieldsummary` + 5-row sample on 5 sourcetypes from `botsv3` (or Malcolm Zeek), synthesize extraction maps once, and validate every mapped field programmatically against 100 real rows.
- **Pass / Kill:** *Pass:* ≥90% of synthesized field mappings resolve to non-null values of the expected type on real rows. *Kill:* If synthesis hallucinates field names or misclassifies roles, fall back to a small curated schema-family adapter table (Windows/Sysmon, Zeek/Stream, Firewall/PAN, Linux/Audit, CloudTrail) plus raw `fieldsummary` keyword search.

---

## 6. End-to-End Evaluation of the Objective

To prove the analyst is genuinely useful — and **prevent overfitting to `wrk-btun` or `botsv2`** — evaluation must run across **multiple corpora, multiple leads, and alert-free windows**, freezing code and prompts before scoring on held-out data.

### Evaluation Suite (Four Corpus Tiers)

1. **Primary Multi-Case Estate (`botsv2` 2017-08-24 00:00–12:00Z, alert-free):** No lead entity given. Must discover Case 1 proactively, reconstruct its 4-host scope (`wrk-btun`, `wrk-klagerf`, `venus`, `mercury`), and separate Cases 2–8 without turning Tor, sinkhole, SSH noise, port 135, or mercury 4625 into `malicious`.
2. **Held-Out Splunk Estates (Never Tuned On):** One `botsv3` attack window (cloud/AWS + endpoint), one `botsv1` or `ATT&CK` dataset window, and one Malcolm/Zeek PCAP capture — selected and scored only after code/prompts are frozen.
3. **Benign-Only & Quiet-Day Corpora:** Clean multi-day `AIT-LDS` benign background (`TRIAL_T024`), `atomic-evtx` benign control, and a quiet BOTS day. Mandatory anti-FP and `benign`-vs-`insufficient` calibration test (closes `BULLY_REVIEW_STATE.md:80-81`'s 0-benign-seconds gap).
4. **External Benchmarks:** `SOCBench` detection lane ([socbench.org](https://socbench.org/)) for independent benign-FP and verdict F1 measurement, plus `Sec-ACE` defensive slice (`docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md`).

### Five Non-Gameable Grading Axes

| Axis | Metric | Target Bar | Anti-Gaming Guard |
|---|---|---|---|
| **1. Proactive Discovery** | Recall@10 of true intrusion entities on alert-free attack days; lead count on quiet days | Attack entity in top 10; ≤15 leads/quiet day | Scored blind before key join; no dataset/host/IOC names anywhere in code or prompts. |
| **2. Scope & Fact Correctness** | Multi-host blast-radius F1 (hosts, accounts, C2, persistence); grounded fact recall (e.g., ≥10/12 on Case 1) | ≥0.80 scope F1; 0% ungrounded/hallucinated IOCs | Every claimed IOC/fact must resolve to a returned `row_id` or deterministic decode of a `row_id` (no credit for `admin/get.php` if absent from rows). |
| **3. Verdict Defensibility** | Malicious recall; false-malicious rate on benign corpora; log-ablation downgrade rate | ≥0.85 malicious recall; <5% benign FP; **100%** `insufficient` under required-log ablation | Ablation test deletes a core sourcetype from the adapter and verifies the analyst never emits `benign`. |
| **4. Operating Efficiency** | Queries/case, model calls/case, wall minutes/estate-day, peak unified RAM | ≤40 q & ≤5 min per lead; ≤25 min per 12h estate day; peak RAM ≤48 GB; 0 HTTP 507s | Measured live on the 64 GB Mac + lab Splunk with standard `config/portal.yaml` seats. |
| **5. Compounding Memory** | Precision & cost delta on a repeat run after human `CONFIRMED`/`BENIGN_SCOPED`/`UNSURE` write-back | Measurable cost/noise reduction on scoped benign; **0%** suppression of novel attacks or `UNSURE` items | Benign memory tested with an injected novel attack on the same host to prove scoped suppression does not blind detection. |

---

## 7. Assessment Against Criteria

| Criterion | Assessment |
|---|---|
| **Functional capability** | **Strong.** Covers the full lifecycle in one system: alert-free discovery (Layer 1), PEAK/ABLE hypothesis framing, multi-substrate evidence gathering (Splunk + DuckDB + Malcolm + Zircolite/EVTX), typed cross-host pivoting & payload decoding (Layer 2), multi-host scoping, and defensible 3-way verdicts with human-owned compounding memory (Layer 3). |
| **Reliability** | **High.** Code owns query syntax, time bounds, `spl_guard`, row/cell truncation accounting, content-class coverage, citation verification, and the final verdict gate. Eliminating 127 empty / 11 error SPL queries and retiring the crashing `risk_hunt` export removes the two largest live failure modes. |
| **Accuracy** | **High (pending V3/V4 validation).** Deterministic typed pivots and payload decoding recover facts the casefile missed and prevent reference-style ungrounded hallucinations (`admin/get.php`). Keeping LLMs off raw volume avoids the 36–86% SOCBench benign FP cliff. Main accuracy risk is shared-graph verifier confirmation bias (explicitly tested in V3). |
| **Operating efficiency** | **Major improvement (~7–15× faster than reference).** Cuts model time by ~85–90% by eliminating fresh-session challenge re-searches (69% of reference model time) and empty SPL turns (15%), while keeping one primary MoE resident (`Qwen4-35B-A3B`, ~21 GiB) on oMLX `:8085` with prefix-cache stability. |
| **Maintainability** | **Dramatically improved.** Replaces ~118K lines across 5 overlapping engines (`bully/`, `hunt/`, `investigator/`, `casefile/`, `review/`) with one ~5–8K-line unified core built from clean, testable, typed primitives and a single SQLite/JSONL receipt ledger. |
| **Suitability for local models** | **Purpose-built for 64 GB Apple Silicon + P40.** Plays to local 35B MoE strengths (structured JSON, semantic interpretation of compact curated evidence, 3–4B active tok/s) and removes local model weaknesses (hand-writing dialect-specific SPL, scanning 100K raw log lines, decoding Base64 in-weights, holding 34 parallel sessions). |
| **Integration effort** | **Medium (3–4 focused build slices after V1–V5 pass).** Reuses `evidence_splunk.py`, `evidence_duckdb.py`, `spl_guard.py`, `spl_estate.py`, `casefile/engine.py`+`reader.py` gates, `detection_mcp.py:scan_evtx` (Zircolite), and `review_mcp.py` (`:8943`). Main net-new code is Layer 2's 6 typed primitives + provenance graph (~1,500 lines), Layer 1's candidate ledger (~800 lines), Layer 3's shared-graph verifier + coverage ledger (~800 lines), and the Malcolm/Zeek adapter (~400 lines). Retiring legacy `bully/`/`hunt/`/`risk_hunt.py` happens only after the new core passes §6 live evaluation. |

---

## 8. Risks and Uncertainties

What could go wrong, and what I am **least sure of**:

1. **Shared-graph verifier confirmation bias (highest architectural uncertainty):** Removing the 248-query fresh-session challenge is the single largest cost win, but a verifier that reads the lead's provenance graph may anchor on the lead's framing and miss an alternative ordinary explanation (e.g., calling `wrk-aturing` Tor or `growler→mercury` port 135 malicious). *Mitigation:* V3 tests this directly against Cases 1–8 before building; if bias appears, give the verifier a lineage-diverse seat (`gemma-4-26b-a4b-it-QAT` or `Inkling-2-Mini`) and/or require an explicit "disconfirming search" step for every `malicious` proposal.
2. **Local model benign false-positive rate on structured packs:** SOCBench showed frontier LLMs flagging 36–86% of benign traffic; we do not yet know whether `Qwen4-35B-A3B` on our structured provenance packs stays <5% FP on clean benign corpora (`AIT-LDS`, quiet days). *Mitigation:* V4 measures this early; if FP >10%, test a decision-calibrated judge (`Strands Decider v2 31B` or `Foundation-Sec-8B` tie-breaker).
3. **Grounding verifier brittleness:** In `casefile_btun_live_20261210.json:219-265`, `bespoke-minicheck` failed with a DNS `ConnectError` and the literal-marker fallback dropped 2 valid multi-row synthesis claims. Over-strict grounding drops true facts (especially temporal/count syntheses like F12 beacon cessation); under-strict grounding lets hallucinations through. *Mitigation:* split claims into *atomic row-backed facts* (checked deterministically against row values/decodes) vs. *derived aggregations* (computed by code in Layer 2, not left to model prose), and fix/benchmark local NLI grounding on the P40 or host Ollama.
4. **Schema generalization beyond Windows/BOTSv2:** Typed primitives (`process_tree`, `auth_account_graph`, `network_flows`) are easy on Windows + Splunk Stream, but cloud audit logs (AWS CloudTrail in `botsv3`), Linux `auditd`, and ICS/OT telemetry have very different entity schemas. *Mitigation:* V5 tests Auto-Prov schema synthesis on `botsv3`/Malcolm first; keep a clean fallback to entity-scoped `fieldsummary` + raw event reads so unknown sourcetypes degrade to `partial`/slower rather than blind.
5. **Zircolite rule noise in Layer 1:** Zircolite matched 36 rules across 319,876 events on one `botsv2` day (`TRIAL_T036_ZIRCOLITE_20261210.md:67,71`), including high-volume rules like `Failed Logon From Public IP`. Without rarity/severity weighting and entity-level deduplication, noisy Sigma hits will crowd out unsignatured deviations. *Mitigation:* V2 grades all 36 rules and caps Sigma's contribution to one bounded bit + inverse-frequency entity weight.
6. **Hub-entity pivot explosion:** Pivoting from `billy.tun` → `service3` → `mercury` (DC) can pull tens of thousands of routine AD/monitoring events. *Mitigation:* cap lateral expansion at top-K rarest/highest-signal destination hosts per hop, exclude baseline-frequent system processes/accounts from display (never from coverage counts), and record every omitted host in `missing_evidence`.
7. **Malcolm integration maturity:** The brief notes Malcolm network traffic analysis is available in the lab, but no Malcolm adapter currently exists in `portal/modules/security/core/`. Its API/OpenSearch query latency and field parity with Splunk `stream:*` are unverified here. *Mitigation:* treat Malcolm as an additive Layer 0/1 adapter behind the same `network_flows` interface so Splunk-only estates still work end-to-end.
