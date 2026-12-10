# Diagnosis: What Stops Compliance Gap Analysis From Doing the Task (2026-12-10)

## Scope and Method

This diagnosis compares the two 2026-12-10 gap-analysis runs against the two independent blind grades on the same 65 requirement elements (`CIP-007-6 R2` Parts 2.1–2.4 = 20, `CIP-004-7 R4` Parts 4.1–4.3 = 15, `CIP-010-4 R1` Parts 1.1–1.6 = 30):

- **Baseline (`gap_grade`):** `/Users/chris/projects/portal-5/coding_task/scratch/gap_grade/gap-*.json`, produced from `main` (`portal/modules/compliance/core/gap_analysis/`, `config/compliance/gap_analysis.yaml` with `top_k: 8`, `max_chars: 3000`, `max_tokens: 16000`).
- **Four-part fix (`gapfix`):** `/Users/chris/projects/portal-5/coding_task/scratch/gapfix/gap-*.json` and `*.log`, produced from the rejected worktree `/Users/chris/projects/portal-5-gap-root-fix-20261210` (`top_k: 24`, `max_chars: 3000`, `max_tokens: 16000`, interleaved searches + `ordinal ± 1` neighbours, array-of-spans quotes, minimum-scope/internal-actor prompt rules, JSON mode + 1 retry).
- **Blind grades:** `docs/findings/GAP_BLIND_GRADE_20261210_grok.md` and `docs/findings/GAP_BLIND_GRADE_20261210_deepseek.md`.
- **Policy corpus and schema:** inspected read-only on a copy of `/Users/chris/projects/portal-5/coding_task/scratch/gapfix/gap_store.db`.

Throughout this document, **[ESTABLISHED]** marks claims directly observed in the report JSONs, store database, source files, or cited external sources, and **[HYPOTHESIS]** marks causal inferences or design expectations not yet proven by a live run.

### Reconciled Tally (`gap_grade` vs `gapfix` vs Blind Grades) **[ESTABLISHED]**

| Run | COVERED | PARTIAL | MISSING | CONFLICTING | NOT_STATED | UNRESOLVED | Agree w/ Grok | Agree w/ DeepSeek | False COVERED (vs Grok) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline (`gap_grade`) | 22 | 14 | 23 | 0 | 4 | 2 | 27/65 (41.5%) | 27/65 (41.5%) | 0 |
| Four-part fix (`gapfix`) | 32 | 5 | 0 | 1 | 4 | **23** | 34/65 (52.3%) | 35/65 (53.8%) | 2 |
| Grok blind grade | 60 | 1 | 0 | 0 | 4 | 0 | — | 64/65 | — |
| DeepSeek blind grade | 60 | 1* | 0 | 0 | 4 | 0 | 64/65 | — | — |

*\*The two blind graders agree on 64/65 elements: both grade `CIP-004-7 R4 Part 4.3 evidence` as `PARTIAL`, `4` timeframes as `NOT_STATED`, and `59` elements as `COVERED`. They disagree on `CIP-010-4 R1 Part 1.4 evidence` (Grok `PARTIAL`, DeepSeek `COVERED`).*

**Count reconciliation note:** The dispatch brief prints `Unresolved: 24` for `gapfix`. The actual `gapfix` JSON summaries record **23** `UNRESOLVED` elements (`5` in CIP-007-6 R2 + `2` in CIP-004-7 R4 + `16` in CIP-010-4 R1 = `23`), plus `1` `CONFLICTING`, `5` `PARTIAL`, `2` false `COVERED`, and `34` elements agreeing with Grok (`34 + 23 + 1 + 5 + 2 = 65`; `35 + 23 + 1 + 5 + 1 = 65` against DeepSeek).

---

## 1. Cause Classification of Every Non-Agreeing Element After the Fix (31/65)

Using the brief's seven classes (`retrieval miss`, `cross-document`, `interpretation`, `conflicting language`, `verification/quote failure`, `model output failure`, `grader error`), the 31 elements in `gapfix` that do not match Grok's blind grade (including the 30 that do not match DeepSeek) break down as follows.

### 1.1 Summary Counts **[ESTABLISHED]**

| Primary Cause Class | Count | Elements | Key Mechanism |
|---|---:|---:|---|
| **Model output failure** | **23** | All 23 `UNRESOLVED` elements | 19 `ValueError: the response contains no JSON object` + 4 `JSONDecodeError`; `top_k: 24` + array spans collide with `budget=2400` (`seats.py:299`) and `reading_transport.py:421-423` wipes `content=""` on `finish_reason=="length"`. |
| **Verification / quote failure** | **4** | `2.3 timeframe` (`CONFLICTING`), `1.3 actor` (`PARTIAL`), `1.6 timeframe` (`PARTIAL`), `1.4 evidence` (False `COVERED` vs Grok) | `bespoke-minicheck` scored `1.0` on a non-conflict (`2.3 timeframe`) and on traceability-table/unrelated quotes (`1.4 evidence`), and `0.0` on a word-for-word match (`1.6 timeframe`); `cand[6]` policy quote dropped via `...` (`1.3 actor`). |
| **Retrieval miss** | **2** | `2.4 evidence` (`PARTIAL`), `1.2 actor` (`PARTIAL`) | Governing WI/Policy sections absent from all 24 candidates (`Patch Mgmt WI §1.4.1` / `Service Request WI §2.2.5`; `Policy §3.7.1` / `Change Mgmt §1.4`). |
| **Interpretation** | **2** | `4.3 applicability` (`PARTIAL`), `4.3 evidence` (False `COVERED`) | Judge evaluated `obligation.text` (Part action) instead of `element_text` (applicability / 4-item evidence), left `Access Review WI §3.1` unaddressed (`4.3 applicability`) or misquoted it (`4.3 evidence`), and `_evidence()` let `obligation_quote_located=False` pass to MiniCheck. |
| **Cross-document** (primary) | **0** *(secondary in 8)* | Secondary contributor in `2.4 evidence`, `1.2 actor`, and latent in `2.1–2.4` / `4.1` / `4.3` | Coverage split across Policy (`§1.2`/`§3.x`), Procedure (`§1.3`/`§3.x`), and Work Instruction (`§1.4`/`§2.2`/`§3.2`), causing single-section retrieval/judging to miss scope, actor, or evidence halves. |
| **Conflicting language** | **0** | None | The sole `CONFLICTING` status (`2.3 timeframe`) is a non-conflict (`"There is no incompatibility"`). |
| **Grader error** (primary) | **0** *(divergence on 1)* | `1.4 evidence` split between Grok (`PARTIAL`) and DeepSeek (`COVERED`) | Grok reads `§3.10.9` `"which may include"` as leaving the dated controls list optional; DeepSeek reads NERC's `"example of evidence may include"` as satisfied by `§3.10.9`. Both confirm `gapfix`'s `COVERED` quotes came from wrong elements (`ob_loc=False`). |
| **Total non-agreeing** | **31** | **31/65** vs Grok (**30/65** vs DeepSeek) | |

*Note on latent secondary causes inside the 23 `UNRESOLVED` elements **[ESTABLISHED]**:* Inspecting the 24 retrieved candidates stored on those 23 elements shows that **6 of the 23 also suffered retrieval misses** of their governing `§1.3 Scope` section (`CIP-007-6 R2` `2.1`, `2.2`, `2.3`, `2.4 applicability` all missed both `Patch Mgmt Procedure §1.3` and `Policy §1.3`; `CIP-004-7 R4` `4.1 applicability` missed `Access Mgmt §1.3`; `CIP-010-4 R1` `1.6 applicability` missed `Software Authenticity §1.3`), and `1.1 actor` missed `OT Change Mgmt WI §1.4`. Fixing only JSON output without fixing retrieval would still leave `CIP-007-6 R2 applicability` under-recalled.

*Note on a systemic hidden defect across all 65 elements **[ESTABLISHED]**:* Across all **129** retained `evidence` rows in `gapfix`, **89 (69.0%)** have `obligation_quote_located = False` — **0/24** `actor` rows, **0/33** `evidence` rows, **21/29** `timeframe` rows, and **10/17** `applicability` rows located an obligation quote inside `element_text`! Only `action` (`25/26`) matched reliably. This happens because `seats.judge()` (`seats.py:275-280`) passes both `obligation.text` and `element_text` in the same prompt, so the judge quotes and evaluates `obligation.text` instead of `element_text`, and `__init__.py:127-130` (in `portal-5-gap-root-fix-20261210`) discards only `not located_policy`, silently passing `located_obligation == []` rows to MiniCheck.

### 1.2 Element-by-Element Table of All 31 Disagreements **[ESTABLISHED]**

| Part | Element | `orig` | `fix` | Blind (G / D) | Primary Class | Secondary Class(es) | Observed Evidence in `gapfix` & Store |
|---|---|---|---|---|---|---|---|
| **CIP-007-6 R2** | | | | | | | |
| 2.1 | applicability | PARTIAL | UNRESOLVED | C / C | **model output failure** | retrieval miss | `ValueError: no JSON object` (2 attempts); 24 cands missed both `Patch Mgmt Proc §1.3` and `Policy §1.3`. |
| 2.2 | applicability | MISSING | UNRESOLVED | C / C | **model output failure** | retrieval miss | `ValueError: no JSON object` (2 attempts); 24 cands missed both `Patch Mgmt Proc §1.3` and `Policy §1.3`. |
| 2.3 | applicability | PARTIAL | UNRESOLVED | C / C | **model output failure** | retrieval miss | `ValueError: no JSON object` (2 attempts); 24 cands missed both `Patch Mgmt Proc §1.3` and `Policy §1.3`. |
| 2.3 | action | COVERED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); governing `Patch Mgmt Proc §3.5/3.6` and `Policy §3.4.2` were retrieved (`cands [4,0,2]`). |
| 2.3 | timeframe | MISSING | CONFLICTING | C / C | **verification/quote failure** | model output failure, interpretation | `cand[6]` (`Policy §3.4.2`) & `cand[10]` (`Patch Proc §3.5`) both verified `COVERED` (1.0), but judge emitted `conflicts=[{a:6,b:10,detail:"...There is no incompatibility..."}]` and `verify_conflict` scored `1.0`, overriding `COVERED` (`__init__.py:196-200`). Also 2 quote failures (`cand[17]`). |
| 2.4 | applicability | COVERED | UNRESOLVED | C / C | **model output failure** | retrieval miss | `JSONDecodeError: Expecting ',' delimiter: line 132 col 2 (char 5486)` (2 attempts); 24 cands missed `§1.3 Scope`. |
| 2.4 | evidence | MISSING | PARTIAL | C / C | **retrieval miss** | cross-document, interpretation, verification/quote failure | Governing WIs (`Patch Mgmt WI §1.4.1`, `Service Request WI §2.2.5`) absent from all 24 cands; judge evaluated `obligation.text` on `cand[2]` & `cand[9]` (`ob_loc=False`), MiniCheck scored `0.0`. |
| **CIP-004-7 R4** | | | | | | | |
| 4.1 | applicability | COVERED | UNRESOLVED | C / C | **model output failure** | retrieval miss | `JSONDecodeError: Expecting ',' delimiter: line 130 col 6 (char 6051)` (2 attempts); `Access Mgmt §1.3` absent from 24 cands (`Policy §3.1.4` was `cand[2]`). |
| 4.2 | actor | MISSING | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Policy §3.1.4`, `Access Mgmt §3.8.1`, `Access Review WI §3.1` retrieved (`cands [2,6,10]`). |
| 4.3 | applicability | MISSING | PARTIAL | C / C | **interpretation** | verification/quote failure | `Access Review WI §3.1` (`cand[18]`, containing `3.2.2.1` verbatim in first 3000 chars) left in `not_addressed`; judge evaluated `obligation.text` on `cands [2,6,14]` (`ob_loc=False`), MiniCheck scored `0.0`. |
| 4.3 | evidence | PARTIAL | **COVERED** | P / P | **interpretation** | verification/quote failure, retrieval/truncation | **False COVERED #1.** `Access Review WI §3.1` (`cand[0]`) truncated at 3000/4229 chars (cutting steps 4–12 & evidence list) + `...` quote failures; `cand[4]` (`Policy §3.1.4`) & `cand[10]` (`Account Mgmt §1.4.3`) evaluated on `obligation.text` (`ob_loc=False`), MiniCheck scored `1.0` despite missing item 2 (privilege summary). |
| **CIP-010-4 R1** | | | | | | | |
| 1.1 | applicability | PARTIAL | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Change Mgmt §1.3` & `Security Controls Testing §1.3` retrieved (`cands [8,18]`). |
| 1.1 | actor | MISSING | UNRESOLVED | C / C | **model output failure** | retrieval miss | `ValueError: no JSON object` (2 attempts); `Policy §3.7.1` & `Controls Testing §3.3` retrieved (`cands [6,2]`), `OT Change Mgmt WI §1.4` missed. |
| 1.1 | action | COVERED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Controls Testing §3.3` & `Policy §3.7.1` retrieved (`cands [0,2]`). |
| 1.1 | evidence | MISSING | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Controls Testing §3.3.3/3.3.4/3.3.5` retrieved (`cands [10,14,0]`). |
| 1.2 | applicability | UNRESOLVED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Change Mgmt §1.3` retrieved (`cand[8]`). |
| 1.2 | actor | MISSING | PARTIAL | C / C | **retrieval miss** | cross-document, verification/quote failure | `Policy §3.7.1` (`LSPG shall`) & `Controls Testing/Change Mgmt/OT Change WI §1.4` absent from 24 cands; only `Controls Testing §3.6` (`cand[2]`, passive voice) judged (`ob_loc=False`), MiniCheck `0.0`. |
| 1.2 | evidence | COVERED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Change Mgmt §3.8` & `Controls Testing §3.6` retrieved (`cands [13,2]`). |
| 1.3 | applicability | PARTIAL | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Change Mgmt §1.3` retrieved (`cand[8]`). |
| 1.3 | actor | MISSING | PARTIAL | C / C | **verification/quote failure** | retrieval miss | `Policy §3.7.1` (`cand[6]`) retrieved & claimed `COVERED`, but judge used `...` so `locate()` failed and dropped `cand[6]`; `Controls Testing §3.6.2` (`cand[2]`, imperative) had `ob_loc=False` & MiniCheck `0.0`. |
| 1.4 | applicability | MISSING | UNRESOLVED | C / C | **model output failure** | — | `JSONDecodeError: Expecting ',' delimiter: line 110 col 6 (char 5520)` (2 attempts); `Change Mgmt §1.3` retrieved (`cand[8]`). |
| 1.4 | actor | MISSING | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Controls Testing §3.10.5`, `§1.4.3`, `Policy §3.7.1` retrieved (`cands [10,14,6]`). |
| 1.4 | action | COVERED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Policy §3.7.1` & `Controls Testing §3.10.5` retrieved (`cands [2,4]`). |
| 1.4 | evidence | UNRESOLVED | **COVERED** | P / C | **verification/quote failure** | interpretation, grader divergence | **False COVERED #2 (vs Grok).** All 5 `COVERED` rows (`cands [0,2,6,10,14]`) have `ob_loc=False` (quoted `obligation.text` 1.4.1–1.4.3, not Measure `element_text`); MiniCheck scored `1.0` on NERC traceability tables (`cands [2,14]`) & initial-baseline role (`cand[10]`). |
| 1.5 | actor | MISSING | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Policy §3.7.1` & `Controls Testing §3.11` retrieved (`cands [6,14,22]`). |
| 1.5 | action | PARTIAL | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Policy §3.7.1` & `Controls Testing §3.11` retrieved (`cands [2,6,10]`). |
| 1.5 | evidence | COVERED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Policy §3.7.1` & `Controls Testing §3.11` retrieved (`cands [4,10,16]`). |
| 1.6 | applicability | MISSING | UNRESOLVED | C / C | **model output failure** | retrieval miss | `JSONDecodeError: Expecting ',' delimiter: line 175 col 6 (char 8478)` (2 attempts); `Software Authenticity §1.3` missed, `Policy §1.3/3.7.1` retrieved (`cands [16,2]`). |
| 1.6 | action | COVERED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Software Authenticity §3.1` & `Policy §3.7.1` retrieved (`cands [2,0]`). |
| 1.6 | timeframe | MISSING | PARTIAL | C / C | **verification/quote failure** | interpretation | Both `Policy §3.7.1` (`cand[0]`, word-for-word match to `element_text`) & `Software Authenticity §3.1` (`cand[4]`) claimed `COVERED`; MiniCheck scored `0.0` on both, while scoring `0.5` on `cand[10]` (`PARTIAL`). |
| 1.6 | evidence | COVERED | UNRESOLVED | C / C | **model output failure** | — | `ValueError: no JSON object` (2 attempts); `Software Authenticity §3.1/3.2.2` retrieved (`cands [0,23]`). |

### 1.3 Why `model output failure` Exploded From 2/61 (`gap_grade`) to 23/61 (`gapfix`) **[ESTABLISHED]**

1. **Output budget (`budget=2400`) vs 24 candidates:** At `top_k=8` (`gap_grade`), judge completion tokens ranged from `525` to `2,344` (median ~`790`). Raising `top_k` to `24` (3× candidates) plus requiring array-valued `policy_quotes` and `obligation_quotes` pushed completion tokens on the calls that *succeeded* to **`1,172–2,398`** (`CIP-007-6 R2 2.3 timeframe`: `2398`; `CIP-010-4 R1 1.6 actor`: `2363`; `1.3 evidence`: `2311`; `1.4 evidence`: `2285`; `4.3 evidence`: `2232`; `4.3 actor`: `2224`), bumping right against the unchanged `budget=2400` in `seats.py:299`.
2. **Silent content-wipe on `finish_reason == "length"`:** In `portal/modules/compliance/core/reading_transport.py:421-423`, when the engine stops at `finish_reason == "length"`, `_finalize_answer` sets `content = ""` and `stop_reason = "budget_exhausted"`. Then `seats.py:238` calls `_parse("", JudgeResponse)`, which raises `ValueError("the response contains no JSON object")` (`seats.py:128`). Because `seats.py:240-251` only copies `stop_reason` onto `CallReceipt` *after* `_parse` succeeds, `stop_reason = "budget_exhausted"` is lost, the error reads `ValueError: the response contains no JSON object`, and the retry sends the identical 24-candidate payload under the same `budget=2400`.
3. **Malformed JSON at high candidate count:** The remaining 4 `UNRESOLVED` calls (`2.4 applicability`, `4.1 applicability`, `1.4 applicability`, `1.6 applicability`) failed with `JSONDecodeError: Expecting ',' delimiter` at lines `110–175` (`5,486–8,478` chars, ~1,500–2,300 tokens) across 24 candidate objects.

---

## 2. Exact Causes of Both False `COVERED` Elements

### 2.1 `CIP-004-7 R4 Part 4.3 evidence` (`fix=COVERED`, Grok=`PARTIAL`, DeepSeek=`PARTIAL`) **[ESTABLISHED]**

Both blind grades identify this as the **sole real policy gap** in the 65 elements: `LSPG Electronic and Physical Access Review Work Instruction §3.2` requires (1) a dated list of accounts/groups, (3) assigned users, and (4) dated manager verification, **but omits item 2 of the Measure** (`"2. A summary description of privileges associated with each group or role"`). `gapfix` returned `COVERED` via a three-link chain:

1. **Truncation and quote failure on the true work instruction (`cand[0]`):** `LSPG Electronic and Physical Access Review Work Instruction §3.1` (`cand[0]`) is **4,229 chars** in `gap_store.db`, so `max_chars=3000` truncated steps `4–12` and `"Evidence to be collected"` (`[3000:4229]`). On the visible prefix (`3.2` step 3), the judge joined spans with `...` and quoted `obligation.text` instead of `element_text`, producing 4 `quote_failures` so `cand[0]` was excluded (`__init__.py:127-128`).
2. **Element-vs-obligation substitution + asymmetric quote check (`cand[4]`, `cand[10]`):** On `cand[4]` (`CIP Cyber Security Policy §3.1.4.3`) and `cand[10]` (`LSPG Account Management §1.4.3`), the judge ignored `element_text` (the 4-item Measure) and instead evaluated `obligation.text` (`"For electronic access, verify at least once every 15 calendar months that all user accounts..."`). Both rows had `obligation_quote_located = False` (because the judge quoted `obligation.text`, which does not appear in `element_text`). Because `_evidence()` in `/Users/chris/projects/portal-5-gap-root-fix-20261210/portal/modules/compliance/core/gap_analysis/__init__.py:125-130` checks only `if not located_policy: return None, failures`, both off-target rows proceeded to verification.
3. **MiniCheck false positive (`1.0`):** `seats.verify()` sent `bespoke-minicheck` the policy quotes (`"LSPG shall require, at least once every 15 calendar months, verification that all user accounts..."` and the 10-word sentence `"Performs annual review of user accounts and associated privileges."`) paired with the claim `"The policy text satisfies this obligation element: <4-item Measure>. <rationale about 15-month review>"`. MiniCheck scored **`1.0` (`supported: True`)** on both `cand[4]` and `cand[10]`, aggregating the element to `COVERED` (`__init__.py:201-202`).

### 2.2 `CIP-010-4 R1 Part 1.4 evidence` (`fix=COVERED`, Grok=`PARTIAL`, DeepSeek=`COVERED`) **[ESTABLISHED]**

1. **Grader divergence on the underlying policy text:** Grok graded `1.4 evidence` as `PARTIAL` (`docs/findings/GAP_BLIND_GRADE_20261210_grok.md:167`) because `LSPG Security Controls Testing §3.10.9` writes `"Attach to the RFC all evidence documentation, which may include but is not limited to: Security Event Monitoring Report, Security Controls Monitoring Report, Device Baseline Configuration Comparison Report"` — leaving the dated list of verified controls optional. DeepSeek graded it `COVERED` (`docs/findings/GAP_BLIND_GRADE_20261210_deepseek.md:67-70, 201`) because NERC's Measures column itself is explicitly non-mandatory (`"An example of evidence may include, but is not limited to..."`) and `§3.10.9` mandates attaching RFC evidence.
2. **Why `gapfix`'s `COVERED` verdict is nevertheless broken on all 5 rows:** Regardless of which reading of NERC Measures is adopted, **0 of 5** `COVERED` evidence rows in `gapfix` (`cands [0, 2, 6, 10, 14]`) actually evaluated `element_text` (`"a list of cyber security controls verified or tested along with the dated test results. documented evidence"`). Every single one of the 5 rows had **`obligation_quote_located = False`**, quoting `obligation.text` (`1.4.1`, `1.4.2`, `1.4.3`) instead of `element_text`. Moreover:
   - `cand[2]` (`LSPG Security Controls Testing §5.1 Appendix 1`) and `cand[14]` (`LSPG Zero Trust Procedure`) are **traceability tables quoting CIP-010-4 R1.4 verbatim**, not operator evidence controls.
   - `cand[10]` (`LSPG Security Controls Testing §1.4.3`) only states `"Performs CIP-005 and CIP-007 security controls testing..."` and `"Documents the initial baseline of each CIP Cyber Asset"`, saying nothing about documenting Part 1.4 test results.
   - `bespoke-minicheck` scored **`1.0` (`supported: True`)** on **all 5 rows** — confirming it cannot distinguish actual evidence requirements from NERC traceability copies or unrelated baseline-documentation bullets when the judge's rationale echoes the obligation terms.

---

## 3. Document Structure of the Operator Corpus **[ESTABLISHED]**

Measured directly against the 68 `jurisdiction='internal'` documents in `gap_store.db` (`239` total `source_documents`: `104` US, `68` internal, `61` derived, `6` operator_note; `231` `document_texts`):

### 3.1 Corpus Volume and Document Kinds

| `source_kind` | Docs | Total Chars | Avg Chars |
|---|---:|---:|---:|
| `procedure` | 28 | 712,577 | 25,449 |
| `work_instruction` | 26 | 402,615 | 15,485 |
| `plan` | 5 | 189,125 | 37,825 |
| `evidence_specification` | 5 | 12,141 | 2,428 |
| `process` | 2 | 27,258 | 13,629 |
| `unknown` (`Information Protection Program`) | 1 | 30,887 | 30,887 |
| `policy` (`CIP Cyber Security Policy`) | 1 | 59,176 | 59,176 |
| **Total (`internal`)** | **68** | **1,433,779** | **21,085** |

- **Document size distribution:** min `1,688` chars (`CIP-006 R3 Maintenance and Testing Program` form), median `19,699` chars, mean `21,085` chars, max `75,259` chars (`Cyber Security Incident Response Plan`).
- **Context-window fit:** The entire 68-document corpus (`1,433,779` chars, ~360k–480k tokens) exceeds one `128k` context window, **but one standard's entire governing document family fits easily** (e.g., `CIP-007 R2` family = Policy 59.2 KB + Patch Procedure 27.2 KB + Patch WI 42.3 KB + Service Request WI 12.0 KB = `140.7 KB`, ~35k–47k tokens inside `DEFAULT_NUM_CTX = 98304` in `reading_transport.py:227`).

### 3.2 Section Counts, Sizes, Numbering, and Parsing Anomalies

- **Section counts:** `2,394` total `source_sections` rows for `internal` documents = `68` whole-document root rows (`path='document'`, `char_start=-1`, `char_end=-1`) + **`2,326` non-root sections** (min `3` sections/doc on forms, median `35.5`, mean `35.2`, max `114` sections/doc).
- **Non-root section sizes (2,326 sections):** min `2` chars, p25 `120` chars, median **`255`** chars, mean `614.0` chars, p90 `1,398` chars, max `14,075` chars.
  - **`104` sections (`4.5%`) exceed `max_chars=3000`** (causing silent tail-truncation in `gapfix`, as observed on `Access Review WI §3.1` at `4,229` chars); `10` (`0.4%`) exceed `6,000` chars.
- **Explicit numbering and template uniformity:**
  - **`1,894 / 2,326` (`81.4%`)** of non-root sections carry explicit dotted numeric paths (e.g., `1.3`, `3.5.1`). `63` (`2.7%`) are `unsectioned.<offset>` fragments (e.g. `LSPG Patching Validation WI unsectioned.3597`, `2` chars), and `369` are front-matter/TOC/revision/form headings (`front`, `toc.p3`, `REVISION HISTORY`, or mis-parsed text spans like `30 calendar days of completing the`, `50 GB`, `200 GB`).
  - Across the **68** documents, **`61` (`89.7%`)** follow a shared numbered template: `1.2` Applicability (registered entities, `61/68`), `1.3` Scope (system classes, `61/68`), `1.4` Roles and Responsibilities (`59/68`), `3.x` operative procedures (`63/68`), `Reference Documents` (`61/68` section titles / `58/68` explicit full-text hits), and `Appendix 1: Requirements Traceability` (`32/68`).
- **Explicit cross-references:**
  - `241` sections across `64/68` documents contain explicit cross-reference phrasing (`refer to`, `see section`, `in accordance with`, `per section`, `outlined in`, `as defined in`), e.g. `Account Management §3.6.2` → `Electronic and Physical Access Review Work Instruction`, `Access Management §3.1.2` → `LSPG Service Request Work Instruction`, `Security Controls Testing §3.3.1` → `OT Change Management procedure`.
  - **Existing `document_scope` metadata (and one real trap):** `document_scope` in `gap_store.db` has `69` rows mapping each document's header/opening to CIP standards (`~10–13` docs per standard), yet `gap_analysis/candidates.py` never queries it. Crucially, `LSPG Account Management`'s front matter literally says `NERC Standard: CIP-007` even though `§3.6` implements `CIP-004 R4.3` — proving `document_scope` is a strong ranking signal/prior, **not** a safe hard exclusion filter.
  - **Child-expansion span discrepancy (`section_index.py:1069`):** `resolve_sections()` uses `_span_of(entry)`, expanding parent headers to cover contiguous child text (e.g. `Security Controls Testing §3.11` has `char_end - char_start = 304`, yet `supplied_chars = 1650` because it includes child `§3.11.2`, `1346` chars).

### 3.3 How Often Coverage Spans More Than One Document (Across the 65 Elements)

Separating the `4` `NOT_STATED` elements (`2.1`, `4.1`, `1.1`, `1.2 timeframe`) leaves **`61` stated elements** across `13` Parts:

1. **Intra-document section split (~100% of Parts):** Because every templated document separates `1.2 Applicability` (registered entities), `1.3 Scope` (applicable systems), `1.4 Roles`, and `3.x` operative clauses into distinct `source_sections` (median `255` chars), **no single `source_section` in the Procedures or Work Instructions covers all elements of any Part**, and `seats.py:49-50` instructs `"Judge only what each section itself states, not what it references elsewhere"`.
2. **Multi-document presence (`>= 2` documents hold deciding/supporting text):** Across the two blind grades (`GAP_BLIND_GRADE_20261210_{grok,deepseek}.md`) and `gap_store.db`, **`37 / 61` (`60.7%`)** stated elements have deciding coverage split or duplicated across `>= 2` documents (typically `CIP Cyber Security Policy §3.x` + the governing Procedure and/or Work Instruction), and **every single Part (`13 / 13`)** spans Policy → Procedure → Work Instruction across its 5 elements.
3. **Strict cross-document dependency (no single document suffices alone): `11 / 61` (`18.0%`) stated elements across `7 / 13` Parts:**
   - `CIP-007-6 R2`: `2.3 action` (Policy `§3.4.2` joins options with `"and"`; Procedure `§3.5.1` supplies `"one of the following"`), `2.4 action` & `2.4 applicability` exception (Policy `§3.4.2` states implementation + Senior Manager extension; Procedure `§3.6` / `Service Request WI §2.2.5` supply execution/approval), `2.4 evidence` (absent from Policy & Patch Procedure; lives in `Patch Mgmt WI §1.4.1.6/1.4.1.9` & `Service Request WI §2.2.5`).
   - `CIP-004-7 R4`: `4.1 action` (Policy `§3.1.4.1` states CEC exception; `Access Mgmt §3.1–3.3` states steps & references `OT CIP Exceptional Circumstances`), `4.2 evidence` (Policy `§3.1.4.2` & `Access Mgmt §3.8.1.5` defer to `Access Review WI §3.2`), `4.3 applicability` & `4.3 evidence` (`Account Mgmt §1.3` omits `"with External Routable Connectivity"` and `§3.6.2` defers to `Access Review WI §3.2.2.1` and `§3.2`).
   - `CIP-010-4 R1`: `1.2 actor` & `1.2 evidence` (`Security Controls Testing §3.6.1` has RFC creation/approval, `OT Change Mgmt WI §1.4.1–1.4.3` has roles, `Change Mgmt Proc §3.8.1` has record retention), `1.4 timeframe` (Policy `§3.7.1.1` states `"Prior to the change"`, omitted in `Controls Testing §3.10.5` body), `1.5 applicability` (Policy `§3.7.1.1` states `"for High impact BES Cyber Systems only"`, whereas `Controls Testing §1.3` lists High + Medium and `§3.11.1` omits the High-only restriction).

---

## 4. Assessment of Researched Approaches Against the Observed Classes

### 4.1 Mapping Matrix: Approach vs Failure Class

| Approach | Retrieval miss | Cross-document | Interpretation | Model output failure | Verification / quote failure | Evidence / Status in Repo & Prior Work |
|---|---|---|---|---|---|---|
| **Full-document / family-window reasoning** | **Strong** (within doc) | **Strong** (when fed Policy+Proc+WI family, ~35k–47k tok) | **Partial** (gives `§1.2/1.3/1.4` context) | **Hurts** if judging all elements in 1 big JSON | **Neutral** | Corpus median doc `19.7 KB`, max `75.3 KB`; CIP-007 family `140.7 KB` fits `DEFAULT_NUM_CTX=98304` (`reading_transport.py:227`). Needs document routing first (`1.43 MB` total > 128k). |
| **PageIndex tree navigation (`T002`)** | **Strong** (within doc; avoids `§1.3`/`§1.4` chunk collisions) | **Weak** (single-doc tree) | **Weak** | **Neutral** | **Partial** (page citations, not span checks) | `TRIAL_CATALOG_20261210.md:97` flags structure risk; `gap_store.db` proves **81.4%** numeric section hierarchy (`61/68` templated). `scripts/pageindex_tree_ab.py` exists; live NERC A/B still **UNPROVEN** (`TRIAL_CATALOG:374`). |
| **Structured obligations** | **Moderate** (prevents bare `"Each Responsible Entity"` queries) | **None** | **Strong** (eliminates `ob_loc=False` & actor/example confusion) | **Moderate** (smaller focused checks) | **Strong** (enables exact `element_text` quote checks) | `curated_corpus.py` (`COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md`) fixes requirement text; `elements.py:113-126` & `seats.py:275-280` currently leak `obligation.text` and raw atom strings (`"4.1.1."`, `"documented evidence"`). |
| **Hierarchical / graph retrieval** | **Strong** (doc-first + `§1.2/1.3/1.4` pull) | **Strong** (follows `Reference Documents` & inline WI pointers) | **Partial** | **Neutral** | **None** | Portal already stores `document_scope` (`69` rows) & `source_sections` hierarchy (`61/68` have `Reference Documents`), unused by `candidates.py`. External LightRAG (`T029`) unproven on regulatory precision (`APPROACH_COMPLIANCE_HUNT_20261208.md:75`). |
| **Independent verification** | **None** | **None** | **Partial** (rejects off-target rationales) | **None** | **Mixed** (`locate()` works; `bespoke-minicheck` **fails**) | `locate()` had 0 false hits on 75 located quotes (`GAP_BLIND_GRADE_grok.md:183`), but `__init__.py:127-130` skipped `obligation_quote` check. `bespoke-minicheck` caused `27/129` downgrades incl. `1.6 timeframe` FN + both False `COVERED` FPs + `2.3` non-conflict FP. |
| **Decomposed JSON calls + `reading_transport` fix** | **None** | **None** | **Partial** (1 element/doc focus) | **Strong** (directly fixes 23/23 `UNRESOLVED`) | **Neutral** | `seats.py:299` `budget=2400` + `reading_transport.py:421-423` length-wipe caused 19 `ValueError` + 4 `JSONDecodeError` at `top_k=24`. |

### 4.2 Detailed Assessment and Concrete Keep / Change / Replace / Remove Findings

1. **Keep `curated_corpus.py` (`nerc_cip_requirements_v1.json`) and `locate()` verbatim span verification; Change `elements.py` + `seats.judge()` + `__init__.py` (`Structured obligations` + `Verification`):**
   - **Evidence:** `COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md` establishes `293/293` rows curated. Yet `elements.py:113-126` concatenates truncated atom fragments (`"4.1.1."`, `"documented evidence"`), `seats.py:275-280` passes both `obligation.text` and `element_text`, causing `89/129` (`69%`) evidence rows to fail `obligation_quote_located`, and `__init__.py:127-130` ignores `located_obligation == []`.
   - **Decision:** Keep curated text as requirement source; **change** `seats.judge()` so the judge quotes and evaluates `element_text` cleanly (with `obligation.text` clearly marked as non-quotable parent context, or fused per-Part judgement), **change** actor normalization so registered entity binding (`LSPG`) satisfies `"Each Responsible Entity"`, **change** measure/example prompting so `"may include, but is not limited to"` examples are distinguished from mandatory lists, and **enforce** `located_obligation` (or drop the dual-quote requirement when judging atomic elements) plus reject `5.1/6.1 Requirements Traceability` appendices as standalone proof (since they only parrot the NERC standard, as seen in `Part 1.4 evidence` `cands [2, 14]`).

2. **Replace `candidates.py` flat `top_k=24` section search with Hierarchical Document-Family Retrieval + Full-Document / Tree Navigation (`Hierarchical retrieval` + `PageIndex` / `Full-document reasoning`):**
   - **Evidence:** Flat hybrid search over 2,326 short sections (median `255` chars) failed even at `top_k=24` (`Part 2.1–2.4 applicability` missed `Patch Mgmt Proc §1.3`; `2.4 evidence` missed `Patch Mgmt WI` & `Service Request WI`; `1.2 actor` missed `Policy §3.7.1` & `§1.4`), while `document_scope` (`69` rows), `1.2/1.3/1.4` headers (`61/68` docs), and explicit `Reference Documents` / inline cross-references (`64/68` docs) already sit unused in `gap_store.db`. Meanwhile, an entire standard's governing family (Policy + Procedure + WIs) is only ~`35k–47k` tokens, well inside `DEFAULT_NUM_CTX=98304` (`reading_transport.py:227`), and `81.4%` of sections already form a numbered hierarchy (`source_sections.path`).
   - **Decision:** **Replace** flat chunk/section competition in `candidates.py` with a two-stage hierarchical retriever using Portal's existing store (`document_scope` as soft prior + hybrid search hits to select the governing Policy + Procedure(s) + referenced Work Instructions, automatically attaching each selected document's `§1.2/§1.3/§1.4` header sections and following `Reference Documents` / inline pointers — or reading the whole selected document(s) without `max_chars=3000` truncation). Keep **PageIndex (`T002`, `scripts/pageindex_tree_ab.py`)** as an optional A/B comparator if external/un-indexed PDFs lack `source_sections`, rather than rebuilding a separate index over documents already parsed into `source_sections`. **Do not adopt LightRAG (`T029`)** for this task: `APPROACH_COMPLIANCE_HUNT_20261208.md:75, 91` documents that graph summaries hurt exact-span legal precision (`LegalBench-RAG`, `arXiv:2408.10343`) and internal cross-document links here are explicit document/section references, not latent entity graphs.

3. **Remove `bespoke-minicheck` as an automatic status-overrider (`__init__.py:148-159`, `seats.py:290-331`) and Replace with Deterministic + Context-Aware Verification (`Independent verification`):**
   - **Evidence:** On `gapfix`, `bespoke-minicheck` directly caused `CIP-010-4 R1 Part 1.6 timeframe` (`0.0` on a word-for-word match), `CIP-007-6 R2 Part 2.3 timeframe` (`1.0` on `"There is no incompatibility"`), and both false `COVERED` elements (`1.0` on `Part 4.3 evidence` against a 10-word review bullet and `1.0` on `Part 1.4 evidence` traceability-table copies). Because MiniCheck sees only an isolated `policy_quote` + judge `rationale` without `§1.2/§1.3` context or NERC rubric rules, its NLI score cannot validate regulatory sufficiency or cross-document conflict.
   - **Decision:** **Remove** MiniCheck's unilateral `COVERED -> PARTIAL` / `UNVERIFIED -> CONFLICTING` override. Keep deterministic `locate()` (fixing `...` multi-span handling, already started in `gapfix`, and adding traceability-appendix exclusion) plus a deterministic conflict/status guard (never allow `conflicts` unless two verified statements are genuinely incompatible on the same scope/action). If a semantic second check is kept, run a calibrated reasoning/verifier check over the full governing document family (`T015` / `COMPLIANCE_FAILURE_LOCATION_20261209.md` seat matrix), not isolated NLI snippets.

4. **Change `seats.py` & `reading_transport.py` call granularity and `length` error handling (`Model output failure` fix):**
   - **Evidence:** Judging 24 candidates in a single `budget=2400` JSON call caused `23/61` (`37.7%`) `UNRESOLVED` failures (`19` `ValueError` via `reading_transport.py:421-423` wiping `content=""` + `4` `JSONDecodeError`).
   - **Decision:** **Change** judging to per-document or small-batch calls (or Part-level evaluation over assembled governing documents) with appropriately sized `answer_budget`, **change** `reading_transport.py` / `seats.py` so `stop_reason == "length"` is surfaced in `CallReceipt.error` rather than masquerading as `"the response contains no JSON object"`, and **change** `T084` / `T041` (`PaddleOCR-VL-1.8` / `Granite Docling V2`) into an ingestion fix for the `63` `unsectioned` / merged sections (e.g. `Access Review WI §3.1` absorbing `§3.2`) as a corpus-hygiene improvement rather than the primary gap-analysis fix.

5. **Out-of-scope / companion items from prior work (`T010`, `T057`, `T015`):**
   - `T010` (`trivy-mcp`/OPA) and `T057` (`CISO Assistant`) address live technical-control verification and downstream GRC tracking (`C3`), not the paper policy-vs-requirement diagnosis measured here (`GAP_BLIND_GRADE_20261210_deepseek.md:413-416`).
   - Seat upgrades (`T015`: `Qwen4-35B-A3B` vs `Qwen3.8-27B`, `think: false` vs `think`) remain **[HYPOTHESIS]** pending live A/B runs (`COMPLIANCE_FAILURE_LOCATION_20261209.md:19, 41`; `LANDSCAPE_DEEP_20261210_deep-flash.md:473`), and cannot succeed until retrieval, call decomposition, and verification are fixed first.

---

## 5. Summary of What Is Established vs Hypothesis

- **ESTABLISHED:**
  - `gapfix` reached `34/65` agreement with Grok (`35/65` with DeepSeek), with `23` `UNRESOLVED` (`5` CIP-007 + `2` CIP-004 + `16` CIP-010), `1` false `CONFLICTING`, `5` false `PARTIAL`, and `2` false `COVERED` (`1.4 evidence` disputed between graders, `4.3 evidence` confirmed false `COVERED` by both).
  - `23/31` disagreements (`74.2%`) are `model output failure` triggered by combining `top_k=24` + array spans with `budget=2400` (`seats.py:299`) and `reading_transport.py:421-423` wiping `content=""` on `finish_reason=="length"`.
  - `89/129` (`69.0%`) evidence rows failed `obligation_quote_located` because `seats.judge()` sends both `obligation.text` and `element_text`, and `__init__.py:127-130` ignores `located_obligation == []`.
  - `bespoke-minicheck` produced both false positives (`Part 4.3 evidence`, `Part 1.4 evidence`, `Part 2.3 timeframe` non-conflict) and false negatives (`Part 1.6 timeframe` verbatim match, `27/129` total downgrades).
  - Even at `top_k=24`, flat search missed governing `§1.3 Scope`, `§1.4 Roles`, and child Work Instructions (`CIP-007 2.1–2.4 applicability`, `2.4 evidence`, `CIP-004 4.1 applicability`, `CIP-010 1.2 actor`, `1.6 applicability`).
  - The 68 internal documents total `1,433,779` chars (`2,326` non-root sections, median `255` chars), are `81.4%` explicitly numbered, `89.7%` templated (`1.2/1.3/1.4/3.x/Reference Documents`), and require multi-document synthesis on `11/61` stated elements (`37/61` present across `>= 2` docs).
- **HYPOTHESIS:**
  - Replacing flat `top_k=24` section search with `document_scope`-guided document-family assembly (attaching `§1.2/§1.3/§1.4` + following `Reference Documents`, fit within the `98k`-token window), decomposing calls per document/element, removing MiniCheck's unilateral override, and enforcing `element_text`-only obligation grounding will eliminate the `23` `UNRESOLVED`, `6` false `PARTIAL`/`CONFLICTING`, and both false `COVERED` errors in a live rerun. This requires the orchestrator's live `compliance-gap` execution and blind re-grading to confirm.
