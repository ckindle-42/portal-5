# Challenge to Compliance Assistant Synthesis (seat: agy, 2026-12-10)

Target under challenge: `/Users/chris/projects/portal-5/coding_task/generated/SYNTHESIS_COMPLIANCE_ASSISTANT_20261210.md`.
Inputs compared: `docs/research/DESIGN_COMPLIANCE_ASSISTANT_20261210_{codex,grok,mimo}.md`, `docs/findings/DIAG_COMPLIANCE_GAP_20261210.md`, `docs/findings/GAP_BLIND_GRADE_20261210_{grok,deepseek}.md`, `docs/research/COMPLIANCE_FAILURE_LOCATION_20261209.md`, `docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md`, `docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md`, `docs/research/TRIAL_CATALOG_20261210.md`, `docs/research/LANDSCAPE_DEEP_20261210_*.md`, and the codebase under `portal/modules/compliance/` and `portal/platform/inference/router/`.
Offline data checks in this lane were run read-only against `portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json` and a scratch copy of `/Users/chris/projects/portal-5/coding_task/scratch/gap_grade/gap_store_ro.db` (zero model calls, zero live stack runs).

Every claim below is tagged **[ESTABLISHED]** (observed in code `file:line`, store/corpus inspection, receipt, or cited publication) or **[HYPOTHESIS]** (reasoned from structure/evidence, not yet proven live).

---

## 0. Executive Verdict

The orchestrator's synthesis solves the 2026-12-10 `gapfix` bugs cleanly in prose, **but its core architectural shape is wrong in four places and already falsified by the real corpus in two of them**:

1. **False family-fit assumption & open-family deadlock (`§A.3`, `§B` row 1):** `DIAG_COMPLIANCE_GAP_20261210.md:135` (`DIAG` hereafter) measured `140.7 KB` on 4 hand-picked `CIP-007 R2` files, not a full standard family. In `gap_store_ro.db`, `document_scope` assigns **20 internal docs (`471,505` chars ≈ `224,526` tokens)** to `CIP-007`, **19 (`179,192` tok)** to `CIP-005`, **15 (`169,216` tok)** to `CIP-010`, and **12 (`111,820` tok)** to `CIP-004` at the codebase's own measured `CHARS_PER_TOKEN = 2.1` (`portal/modules/compliance/core/reading_assembly.py:53`) **[ESTABLISHED]**. Under `§A.3`'s rule that overflowing families cannot yield `COVERED` or `MISSING`, full-document family assembly deadlocks on `UNRESOLVED` for the core standards **[HYPOTHESIS]**.
2. **Self-contradictory deterministic Measures rule (`§A.6`, `§B` row 5):** Across all 252 non-requirement rows in `nerc_cip_requirements_v1.json`, **0** contain `"includes all of the following"` without `"may include, but is not limited to"`, **2** (`CIP-004-7 R4 Part 4.3` and `CIP-004-7 R6 Part 6.2`) contain **both** phrases in the same sentence, **13** match neither (including mandatory `"Evidence shall include..."` in `CIP-013-2` and `"Acceptable evidence includes, but is not limited to..."` in `CIP-002-5.1a`), and **70** are empty **[ESTABLISHED]**. Meanwhile `obligations.decompose()` emits **49** empty actors and **17** non-entity actors (`"The plan(s)"`, `"Mitigation plans"`, `"The tracking portion"`) across the 243 curated leaf rows **[ESTABLISHED]**.
3. **Broken per-atom OR algebra (`§A.2`) & silent omission of `AssetScope`:** `per atom OR across documents, AND across mandatory atoms` lets Doc A supply `applicability` for High+Medium while Doc B supplies `action` for High-only, manufacturing a false `COVERED` across mismatched scopes **[HYPOTHESIS]**. Worse, dropping `applicability.applicability_state` (`applicability.py:105-158`) omits the gate that stops non-applicable Parts from generating false gaps **[ESTABLISHED]**.
4. **Implementation drift (`§B` row 2 & omitted chat/explanation path):** Keeping `gap_analysis/` local (`§B` row 2) explicitly grades on integration ease (forbidden by brief), preserves two incompatible verdict engines (`assessment.py`/`reading.py` vs `gap_analysis/`), re-invents features already built in `portal/modules/compliance/core/` (such as `source_sections.role = 'TRACEABILITY_ASSERTION'`, `vocabulary_bridge.align_actor`, `constraints.compare_constraint`), and leaves interactive `compliance_ask` / `auto-compliance::reading` (`config/portal.yaml:3238-3244`) broken.

---

## 1. Challenge to Synthesis §B ("My Call")

| §B Row | Synthesis Call | Verdict | Evidence & Why | Better Position |
|---|---|---|---|---|
| **1. Unit of closure for COVERED / MISSING** | Family closure for `COVERED`; family + corpus-wide anchor search for `MISSING` | **WRONG (for COVERED) / PREMATURE (for family)** | `document_scope` + Policy overflows `131,072` / `98,304` (`reading_transport.py:227`) on `CIP-007` (`471,505` chars ≈ `224.5k` tok at `2.1` chars/tok, `reading_assembly.py:53`), `CIP-005` (`376.3k` chars ≈ `179.2k` tok), `CIP-010` (`355.4k` chars ≈ `169.2k` tok), and exceeds `98.3k` on `CIP-004` (`234.8k` chars ≈ `111.8k` tok) **[ESTABLISHED]** (read-only query on `gap_store_ro.db`). Conversely, `Patch Management Procedure V11` `Reference Documents` lists only `OT Change Management` and `LSPG CIP Program Glossary of Terms` — NOT `Patch Management WI` or `Service Request WI` **[ESTABLISHED]** (`probe.db`). And family closure for `COVERED` misses corpus-wide contradictions/exceptions outside the local family **[HYPOTHESIS]**. | **Codex's principle (`boundary.verified_completeness`) + Mimo's corpus-wide absence receipt, executed per-document rather than whole-family in one prompt:** nominate across the full 68-doc inventory, read 1 doc at a time (median `19.7 KB`, max `75.3 KB`), then synthesize cross-doc scope & conflicts. |
| **2. One verdict authority** | Keep `gap_analysis` local now; unify with `assessment` after gap path proves out | **WRONG** | Rejecting Codex for *"a large, unmeasured migration"* grades on integration ease (`CHALLENGE` brief Do NOT). Two verdict authorities already collide: `compliance_ask(structured_judgment=True)` runs `_judge_named_part` → `reading.read_and_judge` (`compliance_mcp.py:2894-3158`), `assess_requirement` runs `assess_part` (`assessment_service.py:102`), `compliance_ask()` runs `reader.read()`, and `compliance-gap` runs `gap_analysis.analyse` (`gap_analysis/__init__.py:376`) **[ESTABLISHED]**. Staying local duplicates `obligations.py`, `comparison.py`, `applicability.py`, `internal_corpus.py`, `constraints.py`, `vocabulary_bridge.py`, and leaves `auto-compliance::reading` unfixed **[ESTABLISHED]**. | **Codex (`§2.4`)**, with one caveat: unify on **one canonical result contract (`AssessmentResult`, `determination.py:563`) and one shared status/obligation engine** (not by blindly invoking `assessment.py`'s legacy 3-seat council on every call). |
| **3. Span contract** | Sentence IDs + temp `0` + presence `0` + think `off` | **PREMATURE** | (1) `gap_analysis/seats.py:210-212` **already** sends `temperature=0.0, presence_penalty=0.0, think=False` — only `auto-compliance::reading` (`config/portal.yaml:3238-3244`) had `0.7 / 1.5` **[ESTABLISHED]**. Those flags will fix zero `gap_analysis` span failures. (2) No sentence-splitter has been tested on the 68 internal docs (`2,326` non-root sections, `369` front-matter/form/table spans, `63` `unsectioned`, ToC dot-leaders, `3.1.2.1` clauses, unpunctuated bullets) **[ESTABLISHED]** (`DIAG:143`; `probe.db`). Naive sentence splitting breaks on numbered headings/abbreviations (`obligations.py:47`) or collapses tables into giant blocks; long IDs add tokens and cause transcription drops (`reading_assembly.py:44-45`; `reading_material.py:68-72`) **[ESTABLISHED]**. | **Line-numbered spans (`[L001]`..`[Ln]`) returning `[start_line, end_line]`** (handles bullets/tables/headings deterministically without sentence-regex fragility), OR Grok's multi-span array + `locate()` fix (since `locate()` had `0/75` false hits and `25/26` failures were `"..."` multi-clause joins, `GAP_BLIND_GRADE_20261210_grok.md:183-191`) **[HYPOTHESIS]**. |
| **4. Ground truth for evaluation** | Sealed hold-out panel + two different-family model graders + planted mutations; no operator review queue | **PARTIALLY RIGHT / PREMATURE on model-only truth** | Banning a *runtime* SME review queue (`CLAUDE.md`, `applicability.py`) does not forbid *one-time offline expert validation* of a benchmark set. Both blind model graders (`GAP_BLIND_GRADE_20261210_{grok,deepseek}.md`) accepted a questionable mandatory reading of `4.3 evidence` despite NERC's Measures preamble, split on `1.4 evidence` (`64/65` ceiling), and explicitly disclaimed operational audit defensibility (`deepseek:78-79, 413-416`) **[ESTABLISHED]**. Relying solely on model graders risks validating shared LLM misunderstandings of NERC rules **[HYPOTHESIS]**. | Keep **Mimo's planted-gap mutations** (zero-opinion ground truth for false `COVERED` sensitivity) + **two different-family model graders** for scale, AND require **Codex's human professional audit** on a small stratified hold-out slice (10–15 Parts, focusing on Measures/exceptions/recommendations) to verify real-world defensibility. |
| **5. Atom semantics** | Deterministic facets; parse checked over all rows (CV3) | **WRONG** | **Already falsified on `nerc_cip_requirements_v1.json` and `gap_store_ro.db`:** (a) `measure_text` classification in `§A.6` matches `0` closed-only rows, `2` contradictory `both` rows (`4.3`, `6.2`), and misses `13` (`CIP-013-2`, `CIP-002-5.1a`) **[ESTABLISHED]**; (b) `obligations.decompose()` on 243 curated leaf rows yields `331` atoms with `49` empty actors and `17` non-entity actors (`"The plan(s)"`, `"Mitigation plans"`), and `gap_store_ro.db` `obligation_atoms` has `77/381` empty actors + corrupted `CIP-010-4 R1.1` (`actor="Develop a baseline configuration, individually or by group, which"`) **[ESTABLISHED]**; (c) `_make_atom` (`obligations.py:282, 314`) slices `words[:4]` for `action` and uses a 4-word regex for `evidence_expectation` **[ESTABLISHED]**. | **Codex (`§2.1`)**: treat `obligations.py` as a draft extractor and perform a **one-time offline curation/verification pass** over the static 252 NERC CIP leaf rows (just as `nerc_cip_requirements_v1.json` curated all 293 rows once, `COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md:38-43`) — NOT a runtime human loop. |
| **6. Parser comparison (T084)** | Defer | **PREMATURE** | Correct not to swap OCR engines (`PaddleOCR-VL` / `Granite Docling`) blindly before testing downstream impact (`T084`, `TRIAL_CATALOG_20261210.md:137`), **but wrong to assume born-digital `81.4%` dotted paths mean parsing is clean:** `Access Review WI §3.1` swallowed `§3.2` into one `4,229`-char span in `gap_store_ro.db` (`probe.db`; directly causing False `COVERED` #1, `DIAG:103`), `369` sections are mis-parsed text (`"50 GB"`, `"30 calendar days of completing the"`) + `63` `unsectioned` (`18.6%` of `2,326` sections, `DIAG:143`), and `section_index.py:1069` `_span_of` desyncs `char_end` (`304`) from `supplied_chars` (`1650`) on `Controls Testing §3.11` (`deepseek:442-445`) **[ESTABLISHED]**. | **Codex's targeted anchor audit first:** keep born-digital extraction for now, **fix the PDF sectionizer (`§3.1/3.2` merge) and `_span_of` offset accounting immediately**, and run T084's same-page parser check specifically on the `7/68` non-templated docs, `5` `evidence_specification` forms, and `63` `unsectioned` spans. |

---

## 2. Silently Dropped / Reinterpreted Concepts & Unused Research

### 2.1 Dropped or Reinterpreted from the Three Designs

1. **Pre-judgement `AssetScope` applicability gate (`Mimo §2.2.3`, `Codex §1`, `applicability.py:105-158`) — DROPPED. Matters: HIGH.**
   - `gap_analysis/` never imports `applicability.py` (`grep`-verified in `portal/modules/compliance/core/gap_analysis/*.py`) **[ESTABLISHED]**. Without `applicability_state(applicable_systems, entity_scope)`, an entity without High Impact BCS (or without ERC / Control Centers) gets scored `MISSING`/`PARTIAL` on `CIP-010-4 R1.5` or `CIP-006`/`CIP-005` instead of `NOT_APPLICABLE` (`applicability.py:7-9`: *"an ungated matrix produces false gaps for requirements that do not apply"*) **[ESTABLISHED]**.
2. **Direction-aware constraint arithmetic (`Mimo §2.2.6`, `constraints.compare_constraint`, `gate.py:14`) — DROPPED. Matters: HIGH.**
   - `constraints.py:71-112` already distinguishes `max_interval` (shorter = stricter) from `min_retention` (longer = stricter) and refuses unit guessing (`INCOMPARABLE`) **[ESTABLISHED]**. The synthesis drops `CONFLICTING` and constraint comparison entirely from `§A`/`§B`, leaving cadence contradictions unmodeled.
3. **Document classification, authority, and temporal currency (`Codex §1–2`, `determination.py:589-594`, `internal_corpus.py:39-59`) — DROPPED. Matters: HIGH.**
   - `nerc_cip_requirements_v1.json` carries both `CIP-003-8` (`41` rows) and `CIP-003-9` (`46` rows) (`COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md:24-25`), and `gap_store_ro.db` distinguishes `INTERNAL_POLICY`, `OPERATIVE_PROCEDURE`, `WORK_INSTRUCTION`, `EVIDENCE_SPECIFICATION`, `DOCUMENT_CONTROL`, `REVISION_LOG`, and `recorded_to` superseded revisions **[ESTABLISHED]**. Dropping document class and temporal currency conflates form templates, drafts, or retired editions with operative policy commitments.
4. **Interactive explanation / chat integration & sampling mismatch (`Codex §2.4`, `Mimo §1.1.8`, `Grok §2.2` vs `config/portal.yaml:3238-3244`) — DROPPED. Matters: HIGH.**
   - The synthesis says nothing about `auto-compliance::reading` (`temperature: 0.7, presence_penalty: 1.5`), `mode="material"` pile-budget exhaustion (`tool_repeat.py:434-452`), or `compliance_ask` (`compliance_mcp.py:2843`). Yet the Objective requires an assistant capable of *"explaining obligations, and supporting defensible recommendations"*, not only a batch `compliance-gap` CLI.
5. **Pre-computed `relationship_assertions` & `reading_material` shared-prefix ordering (`Mimo §2.2.4, §2.7`) — REINTERPRETED / DROPPED. Matters: MEDIUM.**
   - `gap_store_ro.db` holds `426` `operator_traceability` (`machine_determined`), `396` `projection_rerank`, and `191` `projection_rerank|reading` `IMPLEMENTS` edges (plus `1,070` noisy `folder_cartesian` edges whose `dst_ref` often fails to join) **[ESTABLISHED]** (`probe.db`). The synthesis dropped `relationship_assertions` from `§A.3`, and dropped `reading_material.py:9-15`'s shared-body-first prompt ordering for prefix caching.
6. **Grok's 8 deterministic algebra probes (`Grok §6:227`) — BLURRED. Matters: MEDIUM.**
   - Grok named exact structural probes (appendix parrot, 3000-char clip, closed-list omission, open-example duty, `and` vs `one of the following` conflict, wider `§1.3`, omitted deferral, registered-entity actor) that directly test the status function without leaderboard gaming.

### 2.2 Present in Research & Codebase, Unused by All Three Designs and the Synthesis

1. **`source_sections.role` (`OPERATIVE_ROLES`) already in `gap_store_ro.db` (`internal_corpus.py:57-59`) — Matters: HIGH.**
   - All 3 designs and `§A.5` proposed detecting traceability appendices via text overlap against `verbatim_text`, missing that `gap_store_ro.db` **already classifies all `2,394` internal sections**: `TRACEABILITY_ASSERTION: 33`, `TABLE_OF_CONTENTS: 65`, `DOCUMENT_CONTROL: 230`, `COMMENTARY: 72`, `REVISION_LOG: 43`, `DEFINITION: 63`, `EVIDENCE_SPECIFICATION: 37`, vs `OPERATIVE_ROLES` (`OPERATIVE_PROCEDURE: 1084`, `WORK_INSTRUCTION: 716`, `INTERNAL_POLICY: 50`) **[ESTABLISHED]** (`probe.db`).
2. **`vocabulary_bridge.py` (`align_actor`, `_FUNCTIONAL_ENTITIES`) — Matters: MEDIUM.**
   - `vocabulary_bridge.py:35-56, 199-250` already resolves internal roles (`SME`, `OT Security Manager`) to `Responsible Entity` via recorded hypernym chains (`role_within_functional_entity`) **[ESTABLISHED]**. All designs ignored it and proposed re-inventing actor-binding tables.
3. **`reading.py:OBLIGATION_READING_SYSTEM` & `_judge_named_part` (`compliance_mcp.py:2967-3200`) — Matters: HIGH.**
   - The repo *already* has a structured atom-by-atom judgment path that takes code-derived atoms + `expression_for`, enforces `OPERATIVE_ROLES` + `revision_current`, keeps `Measures`/`GTB`/`RSAW` separate as non-binding `guidance_sections`, checks window fit before calling (`_preflight_obligation_packet`), and renders answers deterministically (`render_obligation_answer`) **[ESTABLISHED]** (`reading.py:116-132, 208-226, 868-937, 1140-1189`). None of the designs evaluated why `_judge_named_part` isn't used as the base!
4. **Evidence against Qwen4 as Reader B (`TRIAL_CATALOG_20261210.md:135`; `COMPLIANCE_FAILURE_LOCATION_20261209.md:9, 13, 35`) — Matters: HIGH.**
   - DataAnalyticsBench (`TRIAL_CATALOG` T015) found data-shaped seats (`auto-compliance`, `::data`) performed better on dense `Qwen3.8` (`38/43`) than `Qwen4` (`34/43`), and `bench-qwen4-35b-a3b` scored **C1/P11/W9** on the compliance holdout (`COMPLIANCE_FAILURE_LOCATION_20261209.md:9`) **[ESTABLISHED]**. Meanwhile, non-Qwen seats (`granite4.1:30b`, `DeepSeek-R1-0528-Qwen3-8B`, `gemma4:26b`) are already configured in `config/compliance/council.yaml` and `matrix.py` (`COMPLIANCE_FAILURE_LOCATION_20261209.md:35`) **[ESTABLISHED]**.
5. **Research findings on `LegalBench-RAG`, `ObliQA-MP`, `LettuceDetect`, `Shandu`, and `EG2 float16` (`APPROACH_COMPLIANCE_HUNT_*.md`, `TRIAL_CATALOG_20261210.md`) — Matters: HIGH.**
   - **`LegalBench-RAG` (`arXiv:2408.10343`):** `k=64` naive precision is `1.29%` — stuffing wide almost-relevant context destroys exact-span extraction (`APPROACH_COMPLIANCE_HUNT_20261208.md:67`), directly contradicting `§A.3`'s 100k-token family dump **[ESTABLISHED]**.
   - **`ObliQA-MP` (`https://aclanthology.org/2025.nllp-1.10/`):** Multi-passage regulatory QA drops steeply vs single-passage; NLI filtering had ~20% false inclusions removed only by LLM relevance + feature ranking + obligation prompting (`APPROACH_COMPLIANCE_HUNT_20261208.md:71`) **[ESTABLISHED]**.
   - **`LettuceDetect` (`arXiv:2502.17125`, MIT, 395M ModernBERT) & `Shandu v4.0.0`:** Proposed in `APPROACH_COMPLIANCE_HUNT_NEON_20261208.md:104, 144` and `TRIAL_CATALOG:115` to verify **prose explanation/recommendation entailment against cited quotes** (upgrading `ComplianceQuotes`), a distinct job from MiniCheck's failed CIP sufficiency scoring **[ESTABLISHED]**.
   - **T045 `EmbeddingGemma 2` `float16` NaN ops warning (`TRIAL_CATALOG:155`):** `:8946` is the single embedder for `compliance` hybrid search; no check verifies it runs `bf16`/`float32` rather than degraded `float16` **[ESTABLISHED]**.
   - **T071 (`NERC CIP-003-11`, `CIP-015`, `CIP-010-6/013-4` drafts, `OSCAL Content 1.6.0`) & T056 (`Nemotron 3.5 Rerank-8B`):** Completely unused for corpus maintenance and reranking **[ESTABLISHED]**.

---

## 3. Challenges to the Convergence in §A

Three blind designs converging does not protect against shared premises inherited from `DIAG_COMPLIANCE_GAP_20261210.md`:

1. **`§A.2` ("per atom OR across documents, AND across mandatory atoms") is logically unsound — [HYPOTHESIS] (structural defect).**
   - Atom-level `OR` across documents without **scope/activity binding** allows **Frankenstein `COVERED`**: Document X (`§1.3`: High Impact only) covers the `action` atom; Document Y (`§1.3`: High+Medium) covers the `applicability` atom; `AND` declares `COVERED` even though Medium Impact has no documented `action`! Similarly, in `gap_grade`, `CIP-007-6 R2.3 actor` pulled a generic actor line from `BES Cyber Asset Reuse and Disposal` (`GAP_BLIND_GRADE_20261210_grok.md:114`) **[ESTABLISHED]**.
   - Worse, `per-atom OR` **masks conflicts**: if Policy says `"and"` (`CIP-007-6 R2.3`) or `"45 days"` while Procedure says `"one of the following"` or `"35 days"`, `OR` finds one `COVERED` span and ignores the conflicting clause unless conflict checking runs across *all* located spans for the same `(atom, system_class)` pair!

2. **`§A.3` ("Deterministic document-family assembly... full sections... overflowing family cannot yield COVERED/MISSING") fails on real corpus sizes and cross-reference reality — [ESTABLISHED] on sizes/refs.**
   - **Size:** `document_scope` maps `20` docs (`471,505` chars ≈ `224.5k` tokens @ `2.1` cpt) to `CIP-007`, `19` docs (`179.2k` tok) to `CIP-005`, `15` docs (`169.2k` tok) to `CIP-010`, and `12` docs (`111.8k` tok) to `CIP-004` **[ESTABLISHED]** (`probe.db`). Only `CIP-002` (`23.4k`), `CIP-008` (`64.0k`), `CIP-011` (`53.0k`), `CIP-012` (`33.4k`), `CIP-013` (`61.6k`), `CIP-014` (`12.2k`) comfortably fit `DEFAULT_NUM_CTX=98,304` with Policy + reserves!
   - **Cross-references:** In `probe.db`, `LSPG Security Patch Management Procedure V11` does **not** name `Patch Management WI` or `Service Request WI` in `Reference Documents` (so 1-hop xrefs miss `CIP-007-6 R2.4` unless `document_scope` enters — which overflows the window!). And titles in `Reference Documents` don't match filenames (`"OT Security Patch Management Procedure"` vs `"LSPG Security Patch Management Procedure V11.pdf"`, `"Change Configuration Monitoring Work Instruction"` vs `"OT Configuration Change Monitoring Work Instruction v7.pdf"`) **[ESTABLISHED]**.
   - **Attention/latency:** `config/portal.yaml:3211` already measured `~232 s` per `~100k`-token turn on `Qwen3.6-35B-A3B`, and `LegalBench-RAG` (`arXiv:2408.10343`) showed wide context degrades exact span precision (`1.29%` at `k=64`) **[ESTABLISHED]**.

3. **`§A.5` ("a section reproducing the standard's text cannot be the basis of COVERED") is imprecise and risks false rejections — [ESTABLISHED] hazard.**
   - `gap_store_ro.db` already flags all `33` traceability appendices as `role = 'TRACEABILITY_ASSERTION'` (`internal_corpus.py`) **[ESTABLISHED]**. Conversely, operative sections legitimately copy NERC's normative phrasing while adding `"LSPG shall..."` (e.g., `CIP-010-4 R1.1` bullets `1.1.1–1.1.5` in `Policy §3.7.1` and `Controls Testing §3.3.2`, `GAP_BLIND_GRADE_20261210_grok.md:150`) **[ESTABLISHED]**. Using raw text overlap instead of `role in OPERATIVE_ROLES` risks rejecting valid operative sections while missing paraphrased appendices (or `ToC` rows).

4. **`§A.6` ("closed 'includes all of the following' vs open 'may include, but is not limited to'") is factually broken on the curated corpus — [ESTABLISHED].**
   - In `nerc_cip_requirements_v1.json`, **both** `CIP-004-7 R4.3` and `CIP-004-7 R6.2` start with `"may include, but is not limited to"` AND contain `"that includes all of the following:"`; **0** rows have `"includes all of the following"` alone; `CIP-013-2` uses `"Evidence shall include..."`; `CIP-002-5.1a` uses `"Acceptable evidence includes, but is not limited to..."` **[ESTABLISHED]**. Treating NERC's illustrative `Measures` column (`config/portal.yaml:3337`, `determination.py:372`) as mandatory duties without explicit curation/qualification contradicts NERC's own Measures preamble (`nerc.com` `CIP-004-7`/`CIP-007-6` PDFs).

5. **`§A.7` ("COVERED needs a second, independent read; disagreement => DISPUTED/UNRESOLVED") repeats an already-diagnosed mistake — [ESTABLISHED] risk.**
   - `assessment.py` / `reading.py:10-25` explicitly retired a blind second-seat veto gate because noisy second-seat disagreements/abstentions turned valid `PARTIAL`/`COVERED` findings into `UNRESOLVED`. Pair this with Qwen4's C1/P11/W9 compliance holdout score (`COMPLIANCE_FAILURE_LOCATION_20261209.md:9`) and Qwen3.6+Qwen4 sharing a model family (`§C`), and an uncalibrated second-reader veto risks either **false confidence** (shared Qwen blind spot) or **`UNRESOLVED` saturation**.

6. **`§A.1` & `§A.9` (curated corpus only; `budget_exhausted` receipt) — KEEP.**
   - Strongly **[ESTABLISHED]**: `89/129` (`69.0%`) `ob_loc=False` rows in `gapfix` came from dual-side quoting (`DIAG:48`), and `23/23` `UNRESOLVED` rows came from `reading_transport.py:421-423` wiping `content=""` before `seats.py:238` copied `stop_reason` (`DIAG:91-92`).

---

## 4. Drift Check & Division of Labor

### 4.1 Has the Synthesis Drifted from the Objective?

**Yes — moderately to severely.** Comparing against the Objective (*"understanding authoritative requirements, comparing organizational documentation, identifying substantive gaps, explaining obligations, and supporting defensible recommendations"*):

- **What it serves well:** Stopping false `COVERED` in the `compliance-gap` CLI on `CIP-007/004/010` (`§A.1`, `§A.4`, `§A.8`, `§A.9`).
- **Where it narrowed to fixing the current `gap_analysis/` implementation:**
  1. **Explaining obligations & interactive Q&A vanished:** Zero design attention to `auto-compliance::reading` (`temperature: 0.7, presence_penalty: 1.5`), `compliance_ask`, `ComplianceQuotes`, or `LettuceDetect` entailment checking (`APPROACH_COMPLIANCE_HUNT_NEON_20261208.md:39-44, 143-147`).
  2. **Understanding requirements narrowed to static regexes:** Ignores `technical_basis` / `rationale` / `definitions` / `effective_dates` / standard revisions (`CIP-003-8` vs `-9`), and relies on heuristic `obligations.py` regexes (`words[:4]` action, 49 empty actors).
  3. **Comparing org docs ignored `AssetScope` applicability and `CONFLICTING` arithmetic:** Without `applicability.py` and `constraints.compare_constraint`, non-applicable obligations yield false gaps and incompatible cadences/logic (`"and"` vs `"one of the following"`) go unchecked.
  4. **False gaps (`36–38 / 65` in `gap_grade`) and `UNRESOLVED` saturation are under-solved:** The `224k`-token `CIP-007` family overflow guarantees `UNRESOLVED` saturation unless document-level reading replaces full-family prompt stuffing.

### 4.2 Is the Division of Work Right?

Partially right in spirit ("code owns status & quotes; models propose spans"), wrong in boundaries:

- **Move TO deterministic code (currently left to heuristics or models):**
  - `AssetScope` applicability gate (`applicability.py`) and standard-revision currency (`effective_dates`);
  - `source_sections.role in OPERATIVE_ROLES` + `recorded_to IS NULL` filtering (before any model sees text);
  - Scoped-chain status & conflict algebra (binding `(atom, system_class, document_scope)` rather than unconstrained per-atom `OR`, and computing cadence/retention conflicts via `constraints.compare_constraint`).
- **Move OUT of fragile regexes INTO one-time curated data:**
  - Obligation facets, `ALL_OF`/`ANY_OF`, `applicable_systems` parsing, normalized actors, and `Measure` classification (`illustrative` vs `nested_all_of` vs `shall_include`) over the static **252 NERC CIP rows** — curated once offline and maintained via `curated_corpus diff`, not parsed on the fly by `words[:4]` heuristics.
- **Keep with local models (narrowed to what 35B local models actually do well):**
  - Reading **one full operative document at a time** (with its `§1.2/1.3/1.4` header attached; `15–42 KB`, zero context overflow) and returning line-range spans per atom/facet + deferral pointers;
  - Judging paraphrase equivalence (`"annual (not to exceed 15 months)"` = `"at least once every 15 calendar months"`) and cross-document synthesis over the **already-narrowed set of winning spans (~2–5k tokens)**;
  - Generating prose explanations and recommendation drafts strictly over verified spans (audited by `ComplianceQuotes` + `LettuceDetect`).
- **Reserve for the analyst:**
  - Supplying/confirming entity `AssetScope` and target standard edition;
  - Disposing `DISPUTED` / `CONFLICTING` / `NEEDS_REVIEW` cases (e.g. `CIP-010-4 R1.4` open-example ambiguity, `CIP-007-6 R2.3` Policy `"and"` vs Procedure `"one of the following"`);
  - Signing recommendations and attaching live `EVIDENCE_ARTIFACT` records for audit readiness.

---

## 5. Alternative Architecture: Scoped-Chain Single-Authority Engine

Instead of patching `gap_analysis/` with a 200k-token family dump and an uncalibrated second-reader veto, unify around **one authoritative assessment contract** (`AssessmentResult` in `determination.py:563`) with four clean stages:

```
1. PRE-FLIGHT GATE (deterministic + curated NERC schema)
   curated_corpus row + curated facets/expression (252 rows, curated once)
   + standard currency + applicability_state(applicable_systems, AssetScope)
   ──► DOES_NOT_APPLY → NOT_APPLICABLE (stop; no recommendation)

2. STAGE 1: CORPUS-WIDE DOCUMENT NOMINATION & SECTION REPAIR (deterministic)
   Fix §3.1/§3.2 sectionizer split & _span_of char_end sync; filter recorded_to IS NULL
   and role IN OPERATIVE_ROLES (excludes TRACEABILITY_ASSERTION, TOC, REVISION_LOG).
   Nominate documents (NOT competing sections):
     Policy ∪ document_scope(family) ∪ high-conf relationship_assertions
     ∪ doc-level hybrid search ∪ alias-normalized 1-hop xrefs
   Record nomination receipt. Render each doc as numbered lines [L001..Ln] with its §1.2/1.3/1.4 attached.

3. STAGE 2: PER-DOCUMENT SPAN EXTRACTION (local model, 1 doc per call, prefix-cached)
   For each nominated doc (15–42 KB; fits 98k/128k cleanly; temp=0, presence=0, think=False):
     Model returns per-atom: {atom_id, scope_systems, line_ranges, cadence_or_value, stance: address|defer(target)|silent}
   Follow any unmet defer(target) doc once. Map line_ranges → exact char offsets in document_texts.
   Verify role ∈ OPERATIVE_ROLES.

4. STAGE 3: SCOPED-CHAIN ALGEBRA, TARGETED CROSS-CHECK & ABSENCE RECEIPT
   - Bind each atom span to the system classes its doc §1.3 / clause covers (via vocabulary_bridge + §1.3).
   - Check collective coverage across Policy → Procedure → WI per required system class.
   - Evaluate ALL_OF / ANY_OF via comparison.evaluate_expression (binding duties separate from illustrative Measures).
   - Run constraints.compare_constraint across all located spans per (atom, system_class) → CONFLICTING if incompatible.
   - Cross-family challenger (non-Qwen seat from compliance-council, e.g. Granite 4.1 / DeepSeek-R1) reads ONLY the
     narrow winning-span packet (~2–5k tokens) for COVERED/CONFLICTING — ONLY if calibrated in CV4.
   - For any unsatisfied atom/class: corpus-wide anchor search over all 68 document_texts → absence receipt.
   - Emit AssessmentResult → project to compliance-gap CLI, OSCAL export, and compliance_ask / OWUI explanation
     (with auto-compliance::reading presence_penalty=0.0, temp=0.1, mode="packet", ComplianceQuotes + LettuceDetect).
```

**Why this beats the synthesis across all criteria:**
- **Functional capability:** Serves batch gap analysis, `AssetScope` gating, conflict detection, and interactive `compliance_ask` explanations from one source of truth.
- **Reliability:** Zero family-overflow deadlocks on `CIP-007/005/010`, zero `TRACEABILITY_ASSERTION` false positives (`role` check), zero Frankenstein scope composition (`(atom, system_class)` binding), and honest `stop_reason` / absence receipts.
- **Accuracy:** Eliminates the `224k`-token haystack problem (`LegalBench-RAG`), fixes `Access Review WI §3.1/3.2` clipping at the root, and replaces broken `measure_text` regexes with curated obligation metadata.
- **Operating efficiency:** Each document (~15–42 KB) is read once per Part (or once per Requirement across Parts via prefix cache), avoiding both the 224k-token prompt and 2× full-corpus second-reader latency; targeted cross-check sees only ~2–5k tokens.
- **Maintainability:** Retires duplicate `gap_analysis` status/quote/applicability forks in favor of `obligations.py`, `comparison.py`, `applicability.py`, `constraints.py`, `vocabulary_bridge.py`, and `internal_corpus.py`.
- **Suitability for local models:** Every model call sees a single, well-bounded document (`10k–25k` tokens) or a `2–5k`-token span packet at `temp=0, think=False` — well inside 35B local-model reliability and 64 GB unified memory.
- **Integration effort (reported separately):** Higher than a local patch inside `gap_analysis/` because it connects `gap_analysis` to `applicability.py`, `constraints.py`, `determination.py`, `internal_corpus.py`, and `config/portal.yaml` (`auto-compliance::reading`), and requires a one-time curated pass on the 252 NERC atom/facet rows. Worth it because local patches inside `gap_analysis/` leave interactive chat broken and hit the 224k-token wall.

---

## 6. Review of Synthesis §D & Ordered Decisive Checks

### 6.1 Critique of Synthesis §D (`CV1–CV5`)

- **CV1 (gapfix replay + R1–R4 over 39 recs):** **Incomplete.** Replaying `gapfix` rows tests the old `top_k=24` clipped candidates, not Frankenstein cross-document scope composition; R1–R4 replay ignores `gapfix` recommendations and doesn't test R3 paraphrase misses.
- **CV2 (family assembler + token fit):** **Mis-designed.** Must measure **all 14 CIP standards** at **`2.1` chars/token** (`reading_assembly.py:53`), test `Patch Management WI` / `Service Request WI` recall without `document_scope` overflow, and audit `source_sections.role` + sectionizer splits.
- **CV3 (measure-class + facet + timeframe parse):** **Already partially falsified** by our offline run (`2` `both` rows, `13` `neither` rows, `49` empty + `17` non-entity actors in `obligations.decompose()`). Needs expansion to audit `obligations.py` actors/actions and freeze a curated atom/facet file.
- **CV4 (live span contract + Qwen3.6/Qwen4 second reader):** **Mis-ordered and missing baseline checks.** Must test **line-range vs sentence-ID** splitting offline first (`CV2b`), must include **non-Qwen seats** (`granite4.1:30b`, `DeepSeek-R1`) alongside `Qwen3.8` (`T015` DataAnalyticsBench `38/43` vs `Qwen4` `34/43`), and must test **hard/false-COVERED traps** (`4.3`, `1.4`, `2.3` conflict, traceability table), not only "6 easy COVERED".
- **Missing from §D:** (1) Offline store/sectionizer/embedder-dtype integrity check (`CV0`); (2) Chat/explanation path check (`auto-compliance::reading` + `LettuceDetect` on `CIP-010-4 R1` and `CIP-007-6`, `CV6`); (3) Human/operator rubric on `Measures` semantics and recommendation sign-off (`CV5b`).

### 6.2 Ordered Cheapest Decisive Checks (for the Orchestrator)

| # | Check (what & on what real data) | Cost | Decisive Outcome (kills / settles) |
|---|---|---|---|
| **C0** | **Offline: Store, sectionizer, & `:8946` dtype audit** on a copy of `gap_store_ro.db` + host `:8946` health/config. Check `source_sections.role` coverage on all 32 traceability appendices (`DIAG:144`), list all sections `>3,000` chars or merged headings (`Access Review WI §3.1/3.2`), list all `section_index._span_of` `char_end` mismatches, and verify EG2 `:8946` loads `bf16`/`fp32` (not `fp16` NaN). | Zero model calls; minutes | Any unlabelled traceability appendix (`role == OPERATIVE_*`) ⇒ must keep verbatim-overlap check alongside `role` check; `fp16` on `:8946` ⇒ fix dtype before trusting any hybrid search recall. |
| **C1** | **Offline: Curated atom/facet/measure audit over all 252 NERC rows** (`nerc_cip_requirements_v1.json`). Run `obligations.decompose()`, `applicability.parse_applicable_systems()`, timeframe normaliser, and measure classifier (`open`/`both`/`shall_include`/`empty`). Inspect all `both` (`4.3`, `6.2`), all `neither` (`13` rows), and all `66` empty/non-entity actors. | Zero model calls (+ 1 operator review of the ~20 edge rows) | Confirms `obligations.py` cannot be trusted raw ⇒ triggers one-time curated atom/facet JSON (`nerc_cip_atoms_v1.json`) and settles operator rule for `Measures` sub-lists (`4.3`, `6.2`, `CIP-013-2`). |
| **C2** | **Offline: Document-nomination & per-doc vs whole-family fit across all 14 standards** on `gap_store_ro.db` copy. Measure token size (`2.1` chars/tok) for (a) whole `document_scope` family vs (b) 1-doc-at-a-time + `§1.2/1.3/1.4`, and check recall of all 13 graded Parts' deciding docs (esp. `Patch Mgmt WI`, `Service Request WI`, `OT Change Mgmt WI`, `Access Review WI`) + alias resolution of `Reference Documents`. | Zero model calls; minutes | Already measured: whole-family overflows `128k` on `CIP-007/005/010` (`224k/179k/169k` tok) ⇒ **kills whole-family-in-one-prompt (`§A.3`)** and validates per-doc reading + alias xref resolver; if alias xrefs still miss `Patch Mgmt WI`/`Service Request WI`, `document_scope` nomination is mandatory. |
| **C3** | **Offline: Line-chunk vs sentence-split integrity + algebra replay** on `gap_store_ro.db` copy (`2,326` internal sections) and Grok's 8 structural probes (`Grok §6:227`) + `gapfix` rows + R1–R4 on `gap_grade`'s 39 + `gapfix`'s recommendations. | Zero model calls; minutes | Sentence splitter breaks on `3.1.2.1` / ToCs / tables ⇒ **kills sentence-IDs (`§B` row 3)** in favor of `[L001]` line ranges; any probe returning `COVERED` ⇒ kills scoped-chain algebra draft. |
| **C4** | **Live: Per-document line-range contract + cross-family second-reader calibration** (`Qwen3.6` vs `Qwen3.8` vs `granite4.1:30b` vs `DeepSeek-R1` at `temp=0, presence=0, think=False`) on 6 easy `COVERED` Parts + **4 hard traps** (`CIP-004-7 R4.3` missing item 2, `CIP-010-4 R1.4` open measure, `CIP-007-6 R2.3` Policy `"and"` vs Proc `"one of the following"`, `CIP-010-4 R1.4` traceability appendix). | ~40 small calls (no concurrent model loads on 64 GB) | Line-range locate rate `< 95%` or JSON/budget failures ⇒ refine prompt/line wrapper; second reader fails to catch any trap OR abstains `>= 2/6` on easy `COVERED` ⇒ drop second-reader veto on full docs and run it only as a calibrated cross-check on the narrow `2–5k`-token winning-span packet (or rely on deterministic gates alone). |
| **C5** | **Live: Chat/explanation path & `LettuceDetect` entailment check** (`auto-compliance::reading` with `temp=0.1, presence_penalty=0.0, mode="packet"` on `CIP-010-4 R1` + 6 `scripts/compliance_acceptance.py` CIP-007-6 cases, scored by `ComplianceQuotes` + `LettuceDetect` ModernBERT-large). | ~10 live turns + local encoder pass | Zero `"no results"` when `found=true`, zero altered quotes, and `LettuceDetect` catches unsupported claims at `<100 ms` without false-flagging valid answers ⇒ closes the interactive objective gap. |
| **C6** | **End-to-end: Sealed hold-out panel (6–8 non-canary Parts across CIP-003/005/006/009/011/013/014) + planted-gap mutations + human/professional defensibility audit** (checking zero false `COVERED`, `UNRESOLVED` rate, `AssetScope` `NOT_APPLICABLE` gating, and auditor sign-off on recommendations). | After build | Single false `COVERED` on planted deletions or un-signable recommendations ⇒ fails acceptance. |
