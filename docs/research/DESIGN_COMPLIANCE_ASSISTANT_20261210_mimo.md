# Design — a reliable local compliance assistant (seat: mimo, 2026-12-10)

Independent design, written blind to the other seats' designs. Work type: design — no product
code, no new tests. Every claim about this repository carries `file:line`; every external
claim carries a source; every judgement is marked **[ESTABLISHED]** (observed in a file, a
store, a receipt, or a cited publication), **[HYPOTHESIS]** (reasoned, not yet run), or
**[UNVERIFIED]** (could not be confirmed). The live system was not run — that is the
orchestrator's half of the work.

## 0. What this design was read from

- Diagnosis: `docs/findings/DIAG_COMPLIANCE_GAP_20261210.md` (cause class per element,
  corpus structure, approach matrix).
- The two blind grades: `docs/findings/GAP_BLIND_GRADE_20261210_grok.md`,
  `docs/findings/GAP_BLIND_GRADE_20261210_deepseek.md`.
- Prior work: `docs/research/COMPLIANCE_FAILURE_LOCATION_20261209.md`,
  `docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md`,
  `docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` (compliance sections).
- Research: `docs/research/LANDSCAPE_DEEP_20261210_{flash,deep-flash,agy-neon}.md`,
  `docs/research/TRIAL_CATALOG_20261210.md` (compliance rows: T002 PageIndex, T029 LightRAG,
  T084/T041 parse, T057 CISO Assistant, T056 reranker, T071 corpus watch).
- Corpus result: `docs/findings/COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md`; the earlier
  CLI result: `docs/findings/COMPLIANCE_GAP_ANALYSIS_20261210.RESULT.md`.
- Live T002 receipt (read-only): `~/AI_Output/review/trials/pageindex_ab/receipt.json`.
- The reports themselves: `/Users/chris/projects/portal-5/coding_task/scratch/gap_grade/`
  and `.../gapfix/` (read-only), and a private copy of `gap_store_ro.db` under
  `coding_task/scratch/` for independent SQL checks.
- Code walk: `portal/modules/compliance/core/gap_analysis/`, `obligations.py`,
  `curated_corpus.py`, `reading_transport.py`, `requirement_scope.py`, `reading_material.py`,
  `candidate_links.py`, `document_scope.py`, `applicability.py`, `policy_graph.py`,
  `gate.py`, `coverage.py`, `search_service.py`, `section_index.py`, and
  `portal/modules/compliance/tools/compliance_mcp.py`.

Numbers I re-derived myself rather than trusting the diagnosis (both checks shown in my
report): element tallies of `gap_grade` and `gapfix`, the 89/129 `obligation_quote_located`
count, and the corpus counts (2,394 internal sections, 2,326 non-root, 104 over 3,000 chars,
69 `document_scope` rows, 231 `document_texts`).

---

## 1. Problem model

### 1.1 The eight sub-problems

The task decomposes into eight questions that must be answered in order, because each one
constrains the next:

1. **Obligation understanding — what does the standard actually require?**
   NERC CIP is a fixed shape: a Requirement R whose table rows are Parts, each Part carrying
   *Applicable Systems*, *Requirements* text, and a *Measures* cell; the parent R says the
   entity's documented processes must "collectively include each of the applicable requirement
   parts". The obligation side is therefore **a parsing problem that has already been solved
   and frozen**: `portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json`
   carries 293 page-verified rows with `verbatim_text`, `measure_text`,
   `applicable_systems`, source PDF hash and pages
   (`docs/findings/COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md:38`), and
   `elements.requirement_text()` serves it with a `source` label
   (`portal/modules/compliance/core/gap_analysis/elements.py:49-63`). Obligation atoms
   (actor, cadence, conditions, exceptions, evidence expectation) come from
   `obligations.decompose()` (`portal/modules/compliance/core/obligations.py:445`) and are
   already stored per node (`gap_analysis/elements.py:86-93`).
   **Design consequence: the model never reads, re-derives or quotes the requirement side.**
   Every element text is built deterministically; the model's only job on the requirement
   side is *none*. This alone removes the largest measured defect class — see §3.

2. **Applicability — does this obligation apply to *this* organization?**
   Two independent questions: (a) which systems does the Part name (deterministic, from
   `applicable_systems`), and (b) which systems does the organization have
   (operator input — `applicability.py:1-13` is explicit that asset scope "is not derivable
   from any document in the corpus" and that "an ungated matrix produces false gaps for
   requirements that do not apply"). The gate exists —
   `applicability.applicability_state()` / `applicable()` (`applicability.py:105,161`) —
   **and `gap_analysis` never imports it** (verified: no reference to `applicability` in
   `portal/modules/compliance/core/gap_analysis/*.py`). **[ESTABLISHED]**
   The `applicability` *element* inside the gap analysis is a different question: "do the
   operator's documents scope their program to the systems the Part names?" That is a
   coverage question whose facets are the system classes of `applicable_systems`.

3. **Locating the organization's coverage across documents.**
   The corpus is 68 internal documents, 1,433,779 chars, 2,326 non-root sections
   (median 255 chars) — I re-counted 2,394/2,326/104-over-3,000 against a private copy of
   `gap_store_ro.db`, matching `DIAG:139-141`. **[ESTABLISHED]** Coverage of one Part is
   almost never in one section: `DIAG:154-159` measures intra-document section splits in
   13/13 Parts, multi-document presence in 37/61 stated elements, and strict
   cross-document dependency in 11/61. The current retriever is a flat hybrid search that
   offers at most `top_k` competing sections (`gap_analysis/candidates.py:36-40`), and it
   missed the governing sections even at `top_k=24` (`DIAG:46,207`).
   The organization of this corpus is *known*: 89.7% of documents share one numbered
   template (`1.2` Applicability, `1.3` Scope, `1.4` Roles, `3.x` operative,
   `Reference Documents`) and 81.4% of sections carry explicit dotted paths (`DIAG:143-144`).
   **Locating is therefore a document-family problem, not a top-k problem.**

4. **Partial coverage.**
   "Partial" must mean *a named facet of the obligation is missing*, not "the judge felt
   lukewarm". Today the same sentence is graded COVERED for `action` and MISSING for
   `timeframe` (Grok grade, Parts 2.2/2.3/4.2/4.3/1.3/1.6 —
   `GAP_BLIND_GRADE_20261210_grok.md:111,116,136,141,161,176`); for 2.2 timeframe the
   mechanism is on record — its eight candidates never included the patch procedure at all
   while the action's did (`deepseek:258-259`). **[ESTABLISHED]** The general cause
   (separate retrieval + separate call per element) is reasoned from that case
   **[HYPOTHESIS]**. Partialness has to be computed over facets that share one assembled
   evidence base (§2.5).

5. **Conflicting language.**
   Real conflicts are rare in this corpus: 0 confirmed in 65 elements; the single
   `CONFLICTING` status was a non-conflict ("There is no incompatibility",
   `DIAG:42,59`), and 14/14 conflict claims came back `UNVERIFIED` because the verifier
   rejects everything (`GAP_BLIND_GRADE_20261210_deepseek.md:269`). A conflict is a
   *deterministic arithmetic claim* once both quotes are located: two statements about the
   same action with incompatible cadence, actor, scope or record, on the same scope
   (`constraints.py` already compares quantities direction-aware — `gate.py:14`).

6. **Gap judgement.**
   The aggregate rule today is OR over candidates — one COVERED evidence row makes the
   element COVERED (`gap_analysis/__init__.py:155-163`). That single rule is how two false
   COVEREDs survived on rows whose obligation quote was never located
   (`__init__.py:99-105` returns `obligation_quote_located=False` and keeps going).
   **[ESTABLISHED]** Judgement must be AND over facets and asymmetric in evidence weight
   (§3).

7. **Recommendation.**
   On the baseline run's 39 gaps, the blind grade found 31 "Unnecessary/Misconceived" and
   3 "Wrong" — including one that would have widened a High-Impact-only obligation
   (`deepseek grade §5`, tally at line 350; `grok grade:234`). Both graders graded the
   baseline reports' recommendations; gapfix's recommendations were never re-graded, which
   is itself a gap in the evidence **[ESTABLISHED]**. A recommendation is a *change
   proposal*; it needs gates that a status verdict does not (§2.6, R1–R4).

8. **Explanation.**
   An obligation explanation is a rendering job over records that already carry quotes,
   spans, handles and page citations (`reading_material._section_line` renders
   "`[handle] document — heading path, page N`",
   `portal/modules/compliance/core/reading_material.py:54-60`). The model writes prose over
   those records; the platform's `ComplianceQuotes` substring filter
   (`portal/platform/inference/router/compliance_quotes.py`) already strips prose that
   quotes words the turn never produced.

### 1.2 What the 65-element grade says each sub-problem costs

| Sub-problem | Measured failure on the 65 elements | Class |
|---|---|---|
| Obligation understanding | 89/129 evidence rows (69.0%) carried `obligation_quote_located=False` because the judge was handed both `obligation.text` and `element_text` and quoted the wrong side (re-derived from the three `gapfix` JSONs; matches `DIAG:48`) | model-input defect |
| Locating | 11/61 stated elements strictly cross-document; flat search missed governing `§1.3 Scope`/`§1.4 Roles`/child WIs even at `top_k=24` (`DIAG:46,156-159`) | retrieval defect |
| Call mechanics | 23/65 UNRESOLVED: `top_k=24` + array quotes against a fixed `budget=2400` (`gap_analysis/seats.py:285`) and `finish_reason=="length"` wiping `content=""` (`reading_transport.py:421-423`) | output defect |
| Verification | `bespoke-minicheck` produced both false COVEREDs, a false CONFLICTING, and a 0.0 on a word-for-word match (`DIAG:38,187`) | verifier defect |
| Gap judgement | OR-aggregation let one off-target row carry an element (`__init__.py:161-163`) | aggregation defect |
| Recommendation | On the baseline's 39 gaps: 1 Correct / 3 Wrong / 2 Contradictory / 31 Unnecessary-Misconceived (`deepseek:350`) | gating defect |

Agreement after the four-part fix was 34/65 (Grok) and 35/65 (DeepSeek); the two graders
agree with each other on 64/65 (`DIAG:20-23`), so the achievable ceiling of this instrument
is ~64/65, not 65/65. **[ESTABLISHED]**

---

## 2. Architecture

### 2.1 Shape in one paragraph

Three layers with a hard boundary: a **deterministic layer** owns the requirement side, the
corpus structure, facet decomposition, quote location, absence receipts and aggregation; a
**model layer** owns exactly two judgements — *"which operator words satisfy this facet"*
and *"write the recommendation/explanation from these records"* — issued as small structured
calls over one assembled document family per Part; a **verification layer** that is
deterministic first (locate + facet completeness + absence receipt) and second-key (a
different local seat re-reading the same material) only for claims of coverage. A status is
emitted only when its evidence chain is complete; anything less is UNRESOLVED with a typed
reason, which is a *reportable* answer, not a failure.

### 2.2 Deterministic layer — what it owns

1. **Requirement side (frozen).** Curated rows + atoms + the five-element construction
   (`elements.py:113-126`), with two changes: (a) `evidence` no longer concatenates atom
   `evidence_expectation` onto `measure_text` (the "documented evidence" fragment that
   produced non-locating obligation quotes — Grok grade `:197`), and (b) each element text
   is emitted as a **facet list**, not a string (below).
2. **Facet decomposition** (new, deterministic):
   - `applicability` → one facet per system class in `applicable_systems` (parsed by the
     existing `applicability.parse_applicable_systems`, `applicability.py:73`) plus each
     atom condition/exception;
   - `actor` → one facet: *the duty-holder binds to a registered entity of this
     organization*, resolved through a binding table (the four LSPG entities are named in
     Policy §1.2 — both graders used exactly this rule, `grok:70-72`, `deepseek:57-66`);
   - `action` → one facet per enumerated sub-item (`1.1.1…1.1.5`) when the text enumerates,
     else one facet; alternative sets ("one of the following") are facets of kind `any_of`;
   - `timeframe` → one facet = the cadence/deadline phrase from the atoms, normalised to a
     numeral+unit key (`"35 calendar days"`, `"15 calendar months"`, `"each calendar
     quarter"`), with number-word normalisation (`"thirty-five (35)"` → `35`) because the
     operator corpus writes both (`deepseek:145` shows `thirty-five (35) calendar days`);
   - `evidence` → **if the Measures cell enumerates "all of the following", one facet per
     enumerated item; if it is an example list ("may include, but is not limited to"), one
     facet: "the program requires a record of a kind that demonstrates the action"**, with
     the examples recorded as *candidate* record kinds, not obligations. This reading is
     not a preference: NERC writes "Measures in the table rows provide examples of
     evidence … should not be viewed as an all-inclusive list" in the standard's own text
     (nerc.com `CIP-004-7` and `CIP-007-6` PDFs, Measures preamble —
     <https://www.nerc.com/globalassets/standards/reliability-standards/cip/cip-004-7.pdf>),
     and both independent graders applied it (`grok:68-69`, `deepseek:67-73`). **[ESTABLISHED]**
3. **Applicability gate.** Before any judging: `applicability.applicability_state(part_text,
   org_scope)`; if `DOES_NOT_APPLY`, the element records `NOT_APPLICABLE` with the operator
   input that decided it, and no recommendation is ever written for it. The org scope is
   operator input (`applicability.py:1-13`), stored once per run.
4. **Family assembly** (replaces flat `candidates.py` competition):
   1. recorded edges: `relationship_assertions` rows whose `dst_ref` is an internal section
      (`isection-*` — these resolve: 1,939 rows join `source_sections`) — verified for
      `CIP-007-6 R2` Parts: `machine_determined/operator_traceability` confidence 1.0 rows
      point at Patch Management Procedure §3.1/§3.3/§3.5/§3.6, and `projection_rerank`
      proposed rows at Policy §3.4.2 (my SQL, matching how `candidate_links.py` records
      them, `candidate_links.py:1-15`);
   2. `document_scope` prior (`document_scope.py:195,208`, 69 rows) — **soft only**:
      `LSPG Account Management`'s front matter says "NERC Standard: CIP-007" while §3.6
      implements CIP-004 R4.3 (`DIAG:147`), so it ranks, never excludes;
   3. hybrid `search_service.search` hits as backstop (`candidates.py:13-24` kept);
   4. **template attachment**: for every document the union selects, attach its
      `§1.2`/`§1.3`/`§1.4` header sections and its `Reference Documents` section — these
      decide applicability/scope/roles and were the systematic miss (`DIAG:46`);
   5. **one hop of explicit cross-references**: sections containing `refer to` / `see
      section` / `in accordance with` that name another internal document (241 sections in
      64/68 documents, `DIAG:146`) pull that document's matching section in;
   6. whole text of every selected section — no `max_chars=3000` truncation (104 sections
      exceed it today, `DIAG:141`), bounded instead by tokens: the CIP-007-6 family is
      ~140.7 KB ≈ 35k–47k tokens (`DIAG:135`) inside `DEFAULT_NUM_CTX = 98304`
      (`reading_transport.py:227`). If a family exceeds the budget, truncate by facet
      routing (applicability → headers; evidence → operative §3.x) and *state the cut*.
   The assembler emits an **inclusion receipt**: every document and section with the reason
   it entered (edge id / scope prior / search hit / template / cross-reference). This is the
   same discipline `candidate_links.py` already states — "Absence is recorded, not
   inferred… because that population is the whole projected corpus" (`candidate_links.py:9-15`).
5. **Quote location and span checks.** `locate()` stays the law: 75/75 stored policy quotes
   located with 0 false hits (`grok:183`), and the failures were locate failures (ellipsis,
   300-char cut, joined heading+step) not fabrications (`grok:187-191`). New: every judge
   quote must be **one contiguous sentence of the supplied text** (the contract at
   `seats.py:38-40` already says "exact contiguous copy"; the prompt is not enough — the
   payload will carry sentence ids and the judge must return ids, so non-contiguity is
   impossible by construction).
6. **Deterministic sub-checks:**
   - timeframe: the facet's numeral+unit key must appear in the located operator span
     (normalised), e.g. `35 calendar days` in "thirty-five (35) calendar days";
   - actor: the registered-entity binding table;
   - traceability-parrot exclusion: an operator section that contains the requirement's own
     `verbatim_text` verbatim (appendices "Appendix 1: Requirements Traceability" appear in
     32/68 documents, `DIAG:144`) may be *read* but may never be the sole basis of a
     COVERED verdict — it quotes NERC, not the operator (`DIAG:111-112`: `cands [2,14]` of
     the false COVERED #2 were exactly these tables);
   - conflict arithmetic: `constraints.compare_constraint` direction-aware over two located
     quotes of the same facet (`gate.py:14` records this capability).
7. **Aggregation and receipts.** §3.

### 2.3 Model layer — what it owns

Two call types, both small, both over material the deterministic layer assembled:

- **Coverage call (per element).** Input: the element's facet list (requirement side, no
  quoting needed), the assembled family material with sentence-id'd spans, and the
  instruction: *for each facet, return the sentence ids of the operator text that satisfy it,
  or `null`; one or two sentences of rationale; never quote the requirement.* Output: a
  facet→span map + rationale. Sized per material (`answer_budget` derived from payload, not
  the fixed `2400` at `seats.py:285`), one element per call (the 24-candidate mega-JSON is
  gone), `stop_reason` copied onto the receipt **before** parsing so `budget_exhausted`
  cannot masquerade as "no JSON object" (`DIAG:92`).
- **Writing calls.** Recommendation (gated, §2.6) and explanation — both render from
  records; both pass through the platform's quote filter.

Everything else the model does today is removed: it no longer quotes the requirement, no
longer invents conflicts over unlocated rows, no longer decides scope-direction rules, and
no longer aggregates.

### 2.4 Verification layer

In order, cheapest first; a later stage never upgrades an earlier one's result:

1. **Deterministic**: every returned span must `locate()` in the supplied section; every
   facet must have a span for COVERED; timeframe/actor/parrot checks; conflict arithmetic.
2. **Absence receipt** (for any non-COVERED verdict): a deterministic anchor search for the
   facet's key terms over (a) the assembled family, (b) the whole internal corpus. MISSING
   requires zero hits at (b) or a documented near-miss; the receipt is stored with the
   verdict. This is the structural answer to the grades' dominant complaint — 36/65 (Grok)
   and 38/65 (DeepSeek) disagreements are the report being *more severe than the documents
   say* (Grok labels that over-call, DeepSeek labels the same direction under-call — opposite
   labels, same phenomenon: retrieval-caused false gaps, `grok:74-76`, `deepseek:100-112`).
3. **Second key** (for COVERED only): a *different* local seat re-reads the same material
   with the same facet contract (candidate: the reading seat `Qwen3.6-35B-A3B` as judge and
   `Qwen4-35B-A3B` as second key — both already local per `config/backends.yaml`
   references in `TRIAL_CATALOG_20261210.md:135`). Agreement on a facet → COVERED.
   Disagreement → facet UNRESOLVED → element cannot be COVERED; the disagreement is printed.
   **[HYPOTHESIS]** — agreement rate unknown; validated first (V4, §5).
4. **MiniCheck demoted to a signal.** `bespoke-minicheck` stops being a status overrider
   (`__init__.py:107-122` today flips COVERED→PARTIAL on one score). It may still run and
   be *logged* on every COVERED row for forensics; it never changes a status. Evidence it
   must stop changing statuses: 1.0 on the two false COVEREDs, 1.0 on "There is no
   incompatibility", 0.0 on a word-for-word match, 27/129 downgrades (`DIAG:38,187,206`).

### 2.5 Data flow per Part (one screen)

```
curated row + atoms ──► facet list (deterministic) ──► applicability gate (org scope)
                                                        │ DOES_NOT_APPLY → NOT_APPLICABLE, stop
family assembler (edges ∪ scope prior ∪ search ∪ template ∪ xrefs) ──► inclusion receipt
                                                        │
per element: coverage call (facet→sentence-ids) ──► locate() ──► deterministic sub-checks
                                                        │
                       COVERED ⇐ every facet located ∧ no parrot-only basis ∧ second key agrees
                       PARTIAL ⇐ some facet located, some absent-with-receipt (missing facets named)
                       MISSING ⇐ zero facets located ∧ corpus-wide absence receipt
                       CONFLICTING ⇐ arithmetic over two located spans (never a model claim)
                       UNRESOLVED ⇐ any mechanical failure, key disagreement, or budget stop (typed reason)
                                                        │
recommendation gate (R1–R4) for named missing facets ──► writer ──► quote filter ──► report
```

One assembled family per Part is reused by all five elements — which is what makes the
"timeframe MISSING while action COVERED on the same sentence" contradiction structurally
impossible: both are checked against the same located span.

### 2.6 Recommendation gates

A recommendation is emitted only when all four hold:

- **R1 — named facet.** It addresses a specific missing facet of a specific element, and
  the report prints the facet, not just the element.
- **R2 — document.** It names the document that implements that part (from the family
  map: Policy vs Procedure vs WI), never a document retrieved by lexical accident. The
  "edit the Personnel Risk Assessment procedure for a patch-management part" class
  (`deepseek:307`) dies here.
- **R3 — already-present veto.** Deterministic: does the family (then the corpus) contain
  text satisfying the facet? If yes → no recommendation, and the element's status is
  re-examined (this catches the 31 Unnecessary/Misconceived).
- **R4 — direction check.** The proposed requirement direction may not widen or narrow the
  obligation beyond the curated `applicable_systems` / `verbatim_text` (checked against the
  facet list). This catches the Part 1.5 action recommendation that would have pushed the
  program *past* the standard (`deepseek:345`, `grok:234`).

### 2.7 Keep / change / replace / remove

| Existing piece | Decision | Why (evidence) |
|---|---|---|
| Curated corpus + `requirement_text()` | **keep** | 293/293 CURATED, page-cited (`COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md:38`) |
| `obligations.py` atoms, `elements.py` element construction | **keep**, change output to facets | 89/129 wrong-side quotes came from the prompt, not the atoms (`DIAG:48`) |
| `locate()` / `fold_with_offsets` | **keep** | 0 false hits on 75 quotes (`grok:183`) |
| Report schema, `store.save/load/revalidate` | **keep** | receipts and revalidation are what make verdicts auditable (`COMPLIANCE_GAP_ANALYSIS_20261210.RESULT.md`) |
| `requirement_scope.resolve` (leaves) | **keep** | correct scope resolution, proven (`COMPLIANCE_GAP_ANALYSIS_20261210.RESULT.md` offline check) |
| `reading_material` shared-body-first ordering | **adopt for the family renderer** | prefix-cache reasoning documented at `reading_material.py:9-15` |
| `candidate_links` absence-receipt discipline | **adopt** as the pattern for verdicts | `candidate_links.py:9-15` |
| `applicability.py` gate | **wire in** (unused today) | `applicability.py:1-13`; grep shows zero imports from `gap_analysis` |
| `constraints.py` direction-aware compare | **wire in** for conflicts | `gate.py:14` |
| `policy_graph.py` premise/meta-CU/actor-CU typing | **keep for the reading/assessment path; out of scope here** | already implements GraphCompliance's taxonomy (`policy_graph.py:8-27`); the gap task's Parts are already typed by NERC's own table |
| Flat `candidates.py` top-k competition | **replace** with family assembly (keep search as backstop) | missed governing §1.3/§1.4/WIs at top_k=24 (`DIAG:46,207`) |
| `seats.JUDGE_SYSTEM` dual-side prompt, wider-scope rule | **replace** | 89/129 wrong-side quotes; "wider set of systems … not COVERED" produced the false CONFLICTING class (`seats.py:42-45`, `DIAG:42`) |
| Single mega-JSON call, `budget=2400` | **replace** (per-element, derived budget) | 23/65 UNRESOLVED (`seats.py:285`, `reading_transport.py:421-423`) |
| MiniCheck as overrider | **remove** (log only) | both false COVEREDs + false conflict + 0.0 false negative (`DIAG:187`) |
| OR-aggregation `any COVERED ⇒ COVERED` | **replace** with facet-AND + second key | the mechanism behind false COVERED (#1, #2) (`__init__.py:161-163`) |
| Silent `PARTIAL` on unlocated quote | **replace** with typed UNRESOLVED/absence path | 26 unlocated rows carried no error (`deepseek:424-426`) |
| **Discard:** LightRAG / graph-summary retrieval for this task | **discard** | graph summaries hurt exact-span legal precision (LegalBench-RAG, arXiv:2408.10343, cited at `APPROACH_COMPLIANCE_HUNT_20261208.md:67`); cross-doc links here are explicit references, not latent graphs |
| **Discard:** adopting PageIndex as a dependency for parsed documents | **discard, keep as A/B arm for un-parsed PDFs** | T002 ran locally against Ollama but cited the gold file on 40% of 15 questions, took 2,011.6 s to index 13 PDFs and 755.7 s to answer 15, and its row-1 answer cited `cip-003-9.pdf` for an ESP question (`~/AI_Output/review/trials/pageindex_ab/receipt.json`); the incumbent arm errored on all 15 (VL ingest root), so the A/B itself is UNPROVEN (`TRIAL_CATALOG_20261210.md` T002 row) |
| **Discard:** CISO Assistant / OSCAL as the judgement base | **companion only** | they are downstream sinks; Portal already exports OSCAL (`compliance_oscal_export`, `compliance_mcp.py:1043`) |
| **Discard:** external parse services inside the gap loop | **out of scope** | T084/T041 are corpus ingestion (C1); the 63 `unsectioned` fragments are hygiene, not a gap-analysis fix (`DIAG:192`) |

### 2.8 Why not just fix the four things the diagnosis lists

The diagnosis's four-part fix (family retrieval, decomposed calls, MiniCheck removal,
element-text grounding) is the right *floor* and this design keeps all four. The additions
are the ones that make false COVERED *structurally* hard rather than less likely: facet-AND
aggregation, absence receipts, second key on coverage, recommendation gates, the applicability
gate, and sentence-id quoting that cannot be non-contiguous. Each addition is cheap and each
is separately falsifiable (§5).

---

## 3. False-COVERED control

A false "covered" is the worst outcome, so the design makes it require *five independent
things to go wrong at once*:

1. **Facet completeness (AND, not OR).** COVERED requires a located operator span for
   **every** facet of the element. False COVERED #1 (`CIP-004-7 R4.3 evidence`) failed item 2
   of a four-item measure; under facet-AND that item is its own facet with no span → the
   element is PARTIAL with the missing facet printed. The current OR rule is exactly what
   let `cand[4]`/`cand[10]` carry the element (`__init__.py:161-163`). **[ESTABLISHED]**
2. **The requirement side is never in the judge's hands.** The judge quotes operator text
   only; the obligation facets are built deterministically. The `ob_loc=False` class (89/129)
   cannot occur because there is no obligation quote to get wrong. **[ESTABLISHED]**
3. **Sentence-id spans.** The judge returns ids of supplied sentences; a quote that would
   have to be assembled across a clause number (`3.3.1 … 3.3.2`, `deepseek:245-253`) or an
   ellipsis (`grok:187-191`) cannot be expressed, so the locate step cannot silently drop
   the row that carried the verdict — it either exists as a span or the facet is unfilled.
4. **Parrot exclusion.** Sections quoting the standard's own requirement text (traceability
   appendices, 32/68 documents) can never be the sole basis of COVERED. False COVERED #2's
   five rows included two such tables (`DIAG:111-112`). **[ESTABLISHED]**
5. **Second key.** A different local seat must independently map the same facets to spans
   on the same material. Disagreement → UNRESOLVED, never COVERED. **[HYPOTHESIS]** — this
   is the only mechanism with an unknown parameter (agreement rate), hence V4 first.

And the mirror discipline, because the grades show *false gaps* are the more frequent
failure (Grok: 36/65 report-more-severe disagreements, 0 false COVERED, `grok:74-85`;
DeepSeek: 38/65 in the same direction, 0 false COVERED, `deepseek:100-112`): **no MISSING
without a corpus-wide absence receipt, no PARTIAL without the missing facet named, no
recommendation without the R1–R4 gates.** A gap verdict that cannot show what it searched
is not emitted.

---

## 4. Evidence basis

| # | Design choice | Basis |
|---|---|---|
| 1 | Requirement side frozen in curated corpus; model never quotes it | **ESTABLISHED** — 293/293 curated (`COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md:38`); 89/129 wrong-side quotes traced to the dual-side prompt (`DIAG:48`, re-derived) |
| 2 | Facet decomposition with AND aggregation | **ESTABLISHED** that OR causes false COVERED (`__init__.py:161-163` + the two false COVEREDs); **HYPOTHESIS** that facet lists parse cleanly for all 255 rows (V1) |
| 3 | Measures-as-examples reading for `evidence` | **ESTABLISHED** — NERC's own Measures preamble (nerc.com CIP-004-7/CIP-007-6 PDFs) + both graders independently (`grok:68-69`, `deepseek:67-73`) |
| 4 | Document-family assembly over flat top-k | **ESTABLISHED** failure of flat search (`DIAG:46,207`), corpus template regularity (`DIAG:143-146`), family token fit (`DIAG:135`, `reading_transport.py:227`), recorded edges pointing at the governing sections (my SQL, §2.2.4) |
| 5 | `document_scope` as soft prior only | **ESTABLISHED** trap: Account Management front matter names the wrong standard (`DIAG:147`) |
| 6 | Whole-section reading, no 3,000-char truncation | **ESTABLISHED** — 104 sections truncated today; the false COVERED #1's true WI was 4,229 chars cut at 3,000 (`DIAG:103,141`) |
| 7 | Sentence-id quoting | **ESTABLISHED** failure mode (non-contiguous quotes, `deepseek:245-253`); **HYPOTHESIS** that models comply under an id contract (V3) |
| 8 | Applicability gate wired in | **ESTABLISHED** — module exists and documents the false-gap risk (`applicability.py:1-13`); unused by `gap_analysis` (grep) |
| 9 | Deterministic timeframe numeral match + number-word normalisation | **ESTABLISHED** need (`thirty-five (35)` in corpus, `deepseek:145`); **HYPOTHESIS** that a small normaliser covers the corpus's variants (V1) |
| 10 | MiniCheck demoted to logging | **ESTABLISHED** — its score caused both false COVEREDs, a false conflict and a verbatim-match false negative (`DIAG:187,206`) |
| 11 | Second-key seat for COVERED | **HYPOTHESIS** — no measurement exists; V4 before build |
| 12 | Absence receipt before any MISSING | **ESTABLISHED** pattern (`candidate_links.py:9-15`); **HYPOTHESIS** that anchor search suffices for absence (V2) |
| 13 | Conflict = arithmetic over located spans | **ESTABLISHED** — 0 real conflicts in 65 elements, 14/14 verifier rejections (`DIAG:42`, `deepseek:269`); constraint arithmetic exists (`gate.py:14`) |
| 14 | Recommendation gates R1–R4 | **ESTABLISHED** failure classes (`deepseek:296-350`, `grok:203-238`) |
| 15 | PageIndex as method, not dependency | **ESTABLISHED** local run and its 40% gold citation + long index (T002 receipt); **UNVERIFIED** whether the incumbent A/B arm works (its ingest errored) |
| 16 | No LightRAG / graph summaries | **ESTABLISHED** published precision evidence (LegalBench-RAG arXiv:2408.10343, `APPROACH_COMPLIANCE_HUNT_20261208.md:67`) |
| 17 | Deterministic-first verification, LettuceDetect only for prose | **HYPOTHESIS**; LettuceDetect's published numbers (79.22% example-level F1, 58.93% span-level F1, 396M params, ModernBERT — arXiv:2502.17125, <https://arxiv.org/abs/2502.17125>) are for RAG hallucination spans, not regulatory sufficiency — hence prose-only, never status |
| 18 | Reuse GraphCompliance typing only where untyped | **ESTABLISHED** — `policy_graph.py:8-27` already implements premise/meta-CU/actor-CU per arXiv:2510.26309; NERC's table pre-types the Parts, so the gap path does not need a second typing pass |

---

## 5. Cheapest decisive validations (run before any build)

Ordered by cost; each names the hypothesis it sinks and the exact small check.

- **V1 — facet parsing and normalisers over the corpus (no model, minutes).** Run facet
  decomposition + number-word normalisation over all 255 curated rows and the 68 internal
  documents. *Sinks the design if:* any Part yields an empty/absurd facet list, or the
  timeframe key normaliser misses corpus variants (`thirty-five (35)`, `each calendar
  quarter`, `prior to`) that the graders counted as covered. Pass = every one of the 65
  graded elements decomposes to ≥1 facet with a resolvable key, and every timeframe phrase
  the two graders called COVERED normalises to a key findable in its deciding sentence.
- **V2 — family assembler recall against the known misses (no model, minutes).** For each
  element the diagnosis names a governing section that flat search missed — `CIP-007-6 R2`
  2.1–2.4 applicability → Patch Mgmt Proc §1.3 **and** Policy §1.3 (`DIAG:46`);
  `CIP-007-6 R2` 2.4 evidence → Patch Mgmt WI §1.4.1 + Service Request WI §2.2.5
  (`DIAG:39`); `CIP-004-7 R4` 4.1 applicability → Access Mgmt §1.3 (`DIAG:46`);
  `CIP-010-4 R1` 1.2 actor → Policy §3.7.1 + OT Change Mgmt WI §1.4 (`DIAG:73`);
  `CIP-010-4 R1` 1.6 applicability → Software Authenticity §1.3 (`DIAG:84`) — run the
  assembler on the copied store and check membership. *Sinks the design if:* the assembler
  misses >1 of the named sections. Pass = all named sections present in the inclusion
  receipt, with their inclusion reason.
- **V3 — facet contract on one Part, live (1 Part × 5 elements ≈ 5 calls).** CIP-010-4 R1
  Part 1.3 (its timeframe/action contradiction is the cleanest test). *Sinks the design
  if:* any call returns a non-JSON/length-truncated answer at the derived budget, or the
  judge returns sentence ids that fail `locate()`. Pass = 5/5 parsed, all spans located,
  `stop_reason` visible on every receipt.
- **V4 — second-key agreement on 10 elements (≈10 calls, live).** Judge + second key on 10
  elements across the three requirements (5 COVERED-claimed, 5 non-COVERED). *Sinks the
  design if:* facet agreement < 8/10 — then coverage must rest on deterministic checks
  alone and the second key is dropped (the design survives, reduced). Pass ≥ 8/10 with the
  disagreements printed.
- **V5 — planted-gap mutation test (offline, then one live pass).** Copy the store, delete
  or alter one governing clause per mutation type (a cadence sentence, an actor binding, one
  enumerated evidence item, a scope sentence) in *hold-out* documents, rerun, and require the
  system to report exactly that facet missing with an absence receipt and to write exactly
  one recommendation for it. *Sinks the design if:* any mutation stays COVERED (false
  COVERED under ground truth) or the verdict spreads to unrelated elements. This is the
  anti-tuning instrument: ground truth is manufactured by us, not graded by a model.
- **V6 — recommendation gates on the recorded 39 (no model).** Replay R1–R4 over the 39
  recommendations already graded (1 Correct / 3 Wrong / 2 Contradictory / 31
  Unnecessary-Misconceived). *Sinks the design if:* R3+R4 do not suppress ≥30 of the 31
  Unnecessary/Misconceived and all 3 Wrong. Pass = ≤2 survive, and the survivor set
  contains `4.3 evidence` (the one real gap).

---

## 6. End-to-end evaluation of the objective

The instrument must not be tunable to the three graded requirements (CIP-007-6 R2,
CIP-004-7 R4, CIP-010-4 R1). Four layers, cheapest first:

1. **Frozen hold-out requirements (chosen before any tuning).** From the 255 curated rows,
   pre-register 6–8 Parts outside the tuned three — e.g. CIP-005-7 R2, CIP-006-6 R1,
   CIP-009-6 R3, CIP-014-3 R2, CIP-003-9 R1, CIP-011-3 R1 — publish the list in the run
   receipt, then never change it. Blind-grade with **two fresh graders** (different model
   families from grok/deepseek, to avoid fitting one grader's reading), same protocol:
   element statuses + recommendation verdicts. Report: agreement per element, false COVERED
   count, false-MISSING count, and the graders' mutual agreement (the 64/65 inter-grader
   number is the ceiling to compare against).
2. **Planted-gap mutation tests (V5) as ground truth.** N mutations × 4 mutation types,
   half on hold-out requirements. Metrics: mutation detection rate (must be 1.0 for the
   planted facet), collateral verdicts per mutation (must be 0), recommendation precision
   (must name the mutated document). This measures false COVERED without any human or model
   opinion in the loop.
3. **Professional usefulness rubric (operator, small sample).** For ~20 verdicts on the
   hold-out set, the operator answers four fixed questions per verdict: *Is the status right?
   Is the quoted evidence real and in the right document? Is the recommendation specific
   enough to act on? Would you defend this to an auditor?* Plus one whole-report question:
   *would you use this on a standard you have not seen it grade?* The design passes when
   "defensible" is answered yes for every COVERED with a complete chain and for every
   recommendation that survived R1–R4 — the bar is defensibility of the *evidence chain*,
   not agreement percent.
4. **Explanation and obligation-understanding checks.** For three hold-out Parts, ask for an
   obligation explanation; score deterministically: every quote locates (0 tolerance), every
   facet of the Part appears, page citations match the curated row's `pages`. Then one
   interactive session through the MCP path (`compliance_context`/`compliance_ask`,
   `compliance_mcp.py:2701,2843`) to confirm the same records reach chat.

Also recorded, not gated: wall-clock and model calls per requirement (the failed runs cost
592 s / 42 calls for one requirement per `TRIAL_CATALOG_20261210.md:70`; family reading with
shared prefix should reduce, not increase, prefill — `reading_material.py:9-15`), and the
receipt-level budget stop rate (target: 0 `budget_exhausted` masking).

---

## 7. Assessment against the criteria

- **Functional capability — meets the objective.** Understands requirements (curated rows +
  atoms, frozen); compares policy/procedure/WI against them (family assembly + facet
  coverage); identifies substantive gaps (facet-AND + absence receipts, so a gap is a named
  missing facet with a search record); explains obligations (deterministic rendering +
  filtered prose); supports defensible recommendations (R1–R4 + quoted evidence chains).
  Interactive (MCP) and batch (CLI `compliance-gap`) surfaces both stay.
- **Reliability.** Every call carries a receipt (model, tokens, stop_reason) — the existing
  discipline (`seats.py:198-238`) kept and fixed so `budget_exhausted` is never lost;
  typed UNRESOLVED reasons instead of silent PARTIAL; `revalidate` re-reads both sides of
  every record. Failure modes are visible by construction: a missing facet, a missing span,
  a disagreement, or a mechanical stop — never a fluent COVERED.
- **Accuracy.** Measured by §6's hold-out + mutation tests, not by the tuned 65. The
  specific claims to test: false COVERED = 0 under planted deletions; false-MISSING sharply
  below the grade's 36/65 over-calls; agreement at or above the 34/65 baseline against fresh
  graders. All **[HYPOTHESIS]** until the orchestrator runs them.
- **Operating efficiency.** Calls ≈ 2× per element (judge + second key) over one shared
  family per Part; small structured outputs (facet→ids), so no 2,400-token JSON ceiling and
  no 24-candidate dumps. Fit inside 98k `num_ctx` is measured, not assumed
  (`DIAG:135`). Cost estimate: the three graded requirements together are 13 Parts = 65
  elements → ≈130 judge calls with the second key, against today's 42 calls for CIP-007-6 R2
  alone (`TRIAL_CATALOG_20261210.md:70`) — same order of magnitude, twice the calls, bounded
  prompts; V3/V4 give the real numbers before build.
- **Maintainability.** All changes confined to `gap_analysis/` plus one wiring import
  (`applicability`); facet rules live in one module; settings stay in
  `config/compliance/gap_analysis.yaml`; no new runtime dependencies for the core path
  (LettuceDetect is optional and prose-only). The report schema is extended, not replaced,
  so stored reports stay revalidatable.
- **Suitability for local models.** The precision burden moves to deterministic code; the
  models do span-selection and writing — small, schema-bound, temperature-0 calls of the
  kind the seated Qwen3.6-35B/128k already serves (`config/backends.yaml` per
  `TRIAL_CATALOG_20261210.md:135`). No cloud, no API keys: PageIndex-style navigation is
  re-implemented over the store's own section tree rather than adding a dependency whose
  default quickstart needs `OPENAI_API_KEY` (<https://github.com/VectifyAI/PageIndex>,
  MIT, read 2026-12-10).
- **Integration effort (reported, not dominant).** Days, not weeks: family assembler +
  facet engine + gates over an existing store; the riskiest unknown (V4 second-key rate) is
  measured in one small live run before any of it is written.

---

## 8. Risks and what I am least sure of

1. **Family assembly can miss a governing document** (paraphrased cross-reference,
   non-templated document — 7 of 68 are not on the template). Mitigation: search backstop
   + absence receipt over the whole corpus, so the worst case degrades to a *searched*
   MISSING, not a silent one. Residual risk: a near-miss paraphrase yields a false gap with
   a plausible receipt. V2 measures exactly this.
2. **Second-key agreement is unmeasured** (V4). If two seats disagree often, COVERED
   becomes rare and the product looks unhelpful; if they agree mechanically (same family,
   same biases), the key buys little. This is the design's biggest unknown — stated, not
   hidden.
3. **Facet parsing on odd rows** (tables inside requirement text, e.g. CIP-002-5.1a Part 2.5
   carries table rows, `COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md:120`). V1 catches
   parseability; the fallback is a coarser facet (row-level) with the granularity stated in
   the report.
4. **Number-word/paraphrase normalisation** for timeframe: a miss turns a covered cadence
   into a false gap. Fallback: the judge may *propose* a paraphrase span, which must then
   locate and its numeral must match the key — model-proposed, deterministically checked.
5. **Grader subjectivity is the measurement ceiling**: the two graders disagreed on 1/65
   (`DIAG:23`). Hold-out grading must report inter-grader agreement or its numbers are
   uninterpretable.
6. **Mutation realism**: a deleted clause may produce a corpus no real operator would have.
   Mitigation: mutations are single-span deletions/edits of real text, and half of them sit
   on hold-out requirements where no tuning happened.
7. **Memory contention for two 35B seats** on 64 GB if both must be resident at once
   (oMLX + Ollama fallback sequencing). If live V4 shows contention, the second key can be
   time-sliced (judge pass, then key pass) — a latency cost, not a design change.
8. **What I am least sure of overall:** that *facet lists* as a contract survive contact with
   all 255 rows and a local model's instruction-following at temperature 0. Everything else
   in this design is either deterministic code over an existing store or a small live call
   with a named pass/fail; facet compliance is the one place where a local model must be
   precise about structure, and V1/V3 are sized to find out before a line of product code
   exists.

## Sources (external, read 2026-12-10)

- NERC CIP-004-7 / CIP-007-6 standards PDFs (Measures preamble: examples, "not an
  all-inclusive list") — <https://www.nerc.com/globalassets/standards/reliability-standards/cip/cip-004-7.pdf>
- GraphCompliance, arXiv:2510.26309 (premise / actor-CU / meta-CU, 4-tuple CU, compliance
  gate) — <https://arxiv.org/abs/2510.26309>
- LegalBench-RAG, arXiv:2408.10343 (character-overlap grading; wide context loses spans)
  — <https://arxiv.org/abs/2408.10343>
- LettuceDetect, arXiv:2502.17125 (79.22% example-level / 58.93% span-level F1 on RAGTruth)
  — <https://arxiv.org/abs/2502.17125>
- PageIndex (MIT; local tree-index + reasoning retrieval) — <https://github.com/VectifyAI/PageIndex>,
  MCP server <https://github.com/VectifyAI/pageindex-mcp>
- RIRAG-2025 / ObliQA overview (retrieval strong, local generation weak on regulatory QA)
  — <https://aclanthology.org/2025.regnlp-1.1/> (as cited in
  `APPROACH_COMPLIANCE_HUNT_20261208.md:69`)
