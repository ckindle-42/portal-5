# Challenge — the compliance-assistant synthesis, under independent review

Seat: deepseek-flash. Date: 2026-12-10. Work type: review (docs only). This lane designed nothing
here; it read the synthesis, the three blind designs, the diagnosis, the research the designs cite,
and the code, and it looked for where the synthesis is wrong.

**Tags.** **[ESTABLISHED]** = observed in a repo file at HEAD (with `file:line`), in a receipt, or in
a cited publication. **[HYPOTHESIS]** = reasoned, not yet run. Numbers I re-derived myself from the
report JSONs, a copied store, or the curated corpus are marked **[ESTABLISHED — re-derived]** and the
commands are in Appendix A. I ran no model, no live stack, no lab, no Splunk, no compliance service.
Nothing here is a live result. Verdicts ("right", "premature", "I think") are judgements offered for
the orchestrator to settle; the factual claims under them carry the tags.

**Citation key.** `codex:N`, `grok:N`, `mimo:N` are line numbers in
`docs/research/DESIGN_COMPLIANCE_ASSISTANT_20261210_<seat>.md`. `grade:N` is
`docs/findings/GAP_BLIND_GRADE_20261210_<seat>.md`. `DIAG:N` is
`docs/findings/DIAG_COMPLIANCE_GAP_20261210.md`. `SYN:B n` is §B row *n* of the synthesis.

**The document under challenge.** `coding_task/generated/SYNTHESIS_COMPLIANCE_ASSISTANT_20261210.md`
(present in this checkout, gitignored; identical to the main checkout's copy). Its section and row
numbers are used throughout, e.g. §B row 3.

---

## 0. Verdict in one screen

**§B calls.** Row 1 (unit of closure) **right, incomplete**; row 2 (one verdict authority)
**premature**; row 3 (span contract) **partly right, overstated** — and one of its three changes is
already true on this path; row 4 (ground truth) **wrong as specified**; row 5 (atom semantics)
**wrong on the measure class, premature on facets**; row 6 (parser defer) **wrong in scope**.

**The three most material challenges.**

1. **The evidence element's "closed list is mandatory" rule contradicts the corpus it is applied to,
   and the only confirmed true positive in the entire evaluation depends on it.** The curated corpus
   contains exactly **two** cells with "includes all of the following", and **both** open with an
   example clause ("An example … may include, but **is** not limited to" in 4.3; "Examples … may
   include, but **are** not limited to" in 6.2) (§1.1). The one cell the design leans on,
   CIP-004-7 R4 Part 4.3, is one of them. The grok grader's own stated rule — "Measures that say 'an
   example of evidence may include, but is not limited to' are examples" — would call it COVERED;
   its verdict says PARTIAL. The synthesis turned a two-row judgement call into a general parse rule
   on the critical path (§A6), and CV3 cannot test it because there is no out-of-sample population.
2. **§A2's status algebra has no compliance predicate on the located span.** "Per atom OR across
   documents, AND across mandatory atoms" says *some document mentions the atom* ⇒ COVERED. It has
   no narrower-scope check, no cadence/quantity direction check and no conflict rule — all three of
   which grok and mimo specified, and all three of which this repository already implements in
   deterministic code that `gap_analysis` does not import (`gate.py:1-23`, `constraints.py:71-101`,
   `applicability.py:105-158`; grep finds no import — Appendix A). The concrete failure is the
   *narrower* span: a work instruction that covers only High Impact for a High+Medium Part is
   COVERED under the synthesis and PARTIAL under grok's §2.5.
3. **The evaluation is a single-class instrument, and the synthesis dropped both negative-class
   controls and the usefulness measure.** Ground truth is 60 COVERED / 4 NOT_STATED / 1 PARTIAL;
   a constant "COVERED" answer scores **60/65 = 92.3 %**, against the baseline's 27/65 (41.5 %) and
   the fix run's 34/65 (52.3 %) (DIAG:16-23; re-derived). The shipped baseline's dominant error is
   the *opposite* of the one the design is built for — "38 of the 39 reported gaps are not gaps"
   (`GAP_BLIND_GRADE_20261210_deepseek.md:18`). §D keeps only two rows of the false-COVERED class,
   moves the mutation tests after build, drops grok's eight structural probes, defines an acceptance
   bar that abstention satisfies, and replaces the professional rubric with model graders while
   keeping the word "defensible".

**The dropped concept that matters most.** The **org-scope applicability gate**. None of §A's ten
adopted items, none of §B's six rows, and none of §D's five checks mentions it. Both original designs
did (codex condition 2; mimo §2.2.3 and V1), the module already exists and documents why it matters —
"an ungated matrix produces false gaps for requirements that do not apply, and false gaps erode trust
as fast as false coverage creates exposure" (`applicability.py:1-13`) — and `gap_analysis` does not
import it (§1.2).

**Ordered decisive checks.** Appendix B. Cheapest first: constant-answer baselines (minutes, no
model) → the measure-class question put to the operator (one sentence) → the eight structural probes
replayed over recorded spans (no model) → the applicability gate over the 13 Parts (pure function) →
the edition/effective-date check (one query) → family assembly with the citation-label check → span
contract and second key with two negative rows → the sealed panel with a professional rubric.

---

## 1. What I verified myself, and where the designs' numbers disagree

I re-derived the load-bearing counts rather than inherit them. Full commands in Appendix A.

### 1.1 The curated corpus

| Fact | Value | Note |
|---|---|---|
| Curated rows | **293** | JSON `counts`: rows 293, register_rows 255, parts 243, requirements 50, `curated: 293, adjudicate: 0` **ESTABLISHED** |
| Rows whose `measure_text` is empty | **70** | my count **ESTABLISHED — re-derived** |
| Cells carrying an open-example clause ("an example of evidence may include…" / "may include, but is/are not limited to…") | **202 / 293** | 69 use the singular "is", 108 the plural "are", 25 another form — **ESTABLISHED — re-derived** |
| Rows whose Measures cell says "includes all of the following" | **2** | CIP-004-7 R4 4.3 (`nerc_cip_requirements_v1.json:5806`) and CIP-004-7 R6 6.2 (`:6175`) |
| Closed-list cells that **also** carry an open-example clause | **2 of 2** | 4.3: "An example of evidence may include, but is not limited to … includes all of the following"; 6.2: "Examples of evidence may include, but are not limited to … includes all of the following" |
| Rows with `effective.state = RETIRED` | **41**, all CIP-003-8 (valid 2020-01 → 2024-04) | my count **ESTABLISHED — re-derived** |
| Parts (granularity `part`) with a cadence the existing regex catches | **32 / 243** | `obligations.py:32-36` matched against `verbatim_text` **ESTABLISHED — re-derived** |
| Parts with a number-word cadence that regex misses | **7 / 243** (e.g. "ninety calendar days", "seven years") | same |

Three of the four documents in this set state a different corpus size: codex "255/255 rows", grok
"255 of 255 register rows", mimo "293 page-verified rows"; the trial catalog says "255 rows, 253
CURATED / 2 to adjudicate" (`TRIAL_CATALOG_20261210.md:72-74`). The corpus says 293 curated rows, 0 to
adjudicate, of which 255 are register rows. **ESTABLISHED.** The synthesis avoids the number, so it is
not wrong; but CV3's "all curated rows" and H4's "every `measure_text`" are 293 rows, not 255, and the
difference is 38 rows no design counted.

The 2-vs-69 distinction matters for the parse rule and is a trap in its own right: the two closed
cells use **different spellings of the open clause** ("An example … may include, but **is** not limited
to" in 4.3; "Examples … may include, but **are** not limited to" in 6.2). A parser keyed on the
literal string the training row uses classifies the other closed row as closed *without* seeing its
example clause. That is the failure mode of a rule tested on n=2 where both rows are the test and the
training set.

### 1.2 The gap reports and the store

| Fact | Value | Source |
|---|---|---|
| Elements graded | 65 (20 + 15 + 30) | re-derived from the three JSONs |
| Baseline `gap_grade` | COVERED 22, PARTIAL 14, MISSING 23, NOT_STATED 4, UNRESOLVED 2 | re-derived; matches DIAG:18 |
| Fix `gapfix` | COVERED 32, PARTIAL 5, CONFLICTING 1, NOT_STATED 4, UNRESOLVED 23 | re-derived; matches DIAG:19 |
| `obligation_quote_located = false` | 89 / 129 = 69.0 % (fix run); 37 / 101 = 36.6 % (baseline) | re-derived; fix-run figure matches DIAG:48 |
| Internal corpus | 68 documents, 1,433,779 chars, 2,394 sections (68 roots + 2,326 non-root), 104 sections > 3,000 chars | re-derived from a copy of `gap_store.db`; matches DIAG:132-141 |
| `corpus_boundary_proofs` | 458 rows, keyed `atom-…`, `query_set_json` present, `candidates_rejected_json` and `truncation_flags_json` empty | `gap_store.db` read-only copy |
| `gap_analysis` imports of `applicability` / `constraints` / `gate` | **zero** | grep; see Appendix A |

### 1.3 A structure defect the designs attribute to truncation

The Access Review Work Instruction's §3.1 is a **4,229-character** section whose span runs
6,143 → 10,372 in the document text. The `3.2` heading, its 3.2.1/3.2.2/3.2.2.1 sub-headings, the
twelve review steps and the "Evidence to be collected" list are **inside that span**, and the document
has **no section path `3.2` and no `3.2.2.1`** (other documents do have `3.2.2.1`). **ESTABLISHED —
re-derived from the store copy.**

The diagnosis attributes false COVERED #1 to the 3,000-char clip ("truncated steps 4–12 and evidence
list", DIAG:103) and, correctly, also lists the repair as an ingestion fix — "Change T084 / T041 into
an ingestion fix for the 63 `unsectioned` / merged sections (e.g. `Access Review WI §3.1` absorbing
`§3.2`)" (DIAG:192). Both statements are true; the second is the one the synthesis drops.

---

## 2. Verdict on each §A adopted convergence

**§A1 — "the model never quotes the requirement side" — RIGHT IN INTENT, CIRCULAR AS STATED.**
Code-owned obligation quotes are right: the judge is handed `obligation.text` **and** `element_text`
in one payload (`seats.py:260-277`), which is the mechanism behind the 89/129 rows (§1.2). But
"removes the 89/129 wrong-side-quote class" deletes the detector along with the defect: if the
obligation quote is attached from atom offsets, `obligation_quote_located` becomes true by
construction and can no longer show that the judge evaluated the wrong side. **Change:** keep the
code-owned quote, and add the check that replaces the detector — the located *policy* span must
address the facet (see challenge #2 below). Also note the design still needs a requirement-side model call for
`NOT_STATED`: when the atom cadence is empty, `_timeframe` asks the model to quote the requirement's
timeframe (`__init__.py:283-284`, `seats.py:329-340`), and the regex misses 7/243 number-word Parts
(§1.1). So "the model never quotes the requirement side" is false unless the cadence parse is fixed.

**§A2 — the status algebra — RIGHT SHAPE, MISSING THE PREDICATE. See challenge #2.** Per-atom OR
across documents is right (collective coverage, grok:17). AND across mandatory atoms is right (it is
what catches a four-item measure with one item absent). What is missing is the test performed *on the
located span*: is it at least as strict as the obligation in scope, cadence, actor and record? grok's
COVERED row requires "applicability is not narrower than `applicable_systems`" and "no slot
collision", and its CONFLICTING row defines the collision (grok:125,130); mimo decomposes
applicability into one facet per system class and gates recommendations on R4 direction (mimo:177-195,
327-330). The synthesis keeps the OR/AND but neither the direction check nor the conflict rule, and
`gate.py:1-23` (`[GATE]` steps 1–5, including `compare_constraint`) is the deterministic code for
exactly this. The graded corpus already contains the case: CIP-010-4 R1 1.5 applicability, where
Policy §3.7.1.1 limits to High Impact while Controls Testing §1.3 lists High+Medium and §3.11.1 omits
the restriction (DIAG:159). Under the synthesis, a span from §3.11.1 is COVERED; under grok's rule it
is not COVERED for the atoms the narrower text excludes. **ESTABLISHED** that the code exists and is
unused; **HYPOTHESIS** that a looser/narrower span appears among the located spans of the 65
(not measured — Appendix B, check 3).

One correction in the other direction: grok's CONFLICTING rule would fire on the CIP-007-6 R2 2.3
"and" vs "one of the following" case (DIAG:158), and that is the wrong call — an operator that
requires all three actions is stricter than the standard's alternative, and both graders graded it
COVERED (DIAG:58). The conflict rule must be **direction-aware** (looser only), not
difference-aware. `constraints.compare_constraint` already is (`constraints.py:71-84`).

**§A3 — deterministic family assembly — RIGHT, AND THE MOST LIKELY PLACE THE DESIGN DIES.** All three
designs converged on it, the diagnosis supports every premise (2,326 short sections, 37/61
multi-document, 11/61 strict cross-document, DIAG:150-159), and it is the only retrieval shape that
puts §1.2/§1.3/§1.4 in front of the reader. Two qualifications:
(a) "policy always in" is a rule about a one-document corpus (one policy, 59,176 chars, DIAG:131) and
will not scale, but that is not a defect today;
(b) *closed family* is computed by the same heuristic that could omit a document, so it cannot by
itself certify what COVERED asserts — see §B row 1.

**§A4 — MiniCheck stops writing status — RIGHT, AND OVER-CORRECTED.** The evidence is solid: 1.0 on
both false COVEREDs, 1.0 on a non-conflict, 0.0 on a word-for-word match (DIAG:38,187,206). But the
verifier was asked the wrong question: `verify()` sends one policy quote plus a claim that *the
element is satisfied* (`seats.py:308-316`) — a sufficiency judgement a 7B NLI cannot make. A demote-only
**entailment** check (does the span entail the facet's own text?) is a different question, and the
research already scoped it: LettuceDetect, MIT, 79.22 % example-level F1 on RAGTruth, framed as
span-localisation of unsupported text, never as sufficiency (`APPROACH_COMPLIANCE_HUNT_NEON_20261208.md:104`).
With §A7's second reader being a second 35B Qwen seat, the design has exactly one independent check,
costing 2× calls, sharing a family. **Change:** keep MiniCheck out of status, and keep an
entailment verifier as a second, cheap, demote-only key — measured (Appendix B, check 8) before it is load-bearing.

**§A5 — traceability-appendix exclusion — RIGHT, BUT THE RULE MUST BE SECTION-LEVEL, NOT PHRASE-LEVEL.**
Verbatim overlap is the right instrument for a section that reproduces the requirement
(DIAG:111-112 showed the false COVERED quoting two such tables). It becomes wrong if applied to the
*element text*: for a timeframe facet the correct answer **is** the standard's own words — Policy
§3.7.1.1 was "a word-for-word match to `element_text`" and the grader called it COVERED (DIAG:86).
An overlap rule keyed on `element_text` would exclude every correct timeframe. **Change:** overlap is
measured against the full `verbatim_text` with a high threshold (and/or the section's role is
appendix/traceability), and the 1.6 timeframe row is a must-not-fire regression case.

**§A6 — the measure-class rule — WRONG AS A GENERAL RULE. See challenge #1.** Both closed-list cells
are mixed (§1.1); NERC's Measures preamble says the column is illustrative (quoted by mimo from the
NERC CIP-004-7 PDF, mimo:193-196 — I did not re-fetch the PDF; the *cell's own first clause* is enough
to establish the ambiguity, and it is in the curated data). A rule with n=2 and no pure example is a
judgement call, not a parse.

**§A7 — second independent read — RIGHT IN AIM, UNDEFINED IN PREDICATE.** What "agreement" means is
never stated, and it is the gate between COVERED and DISPUTED/UNRESOLVED; a design that says "code
writes the status" cannot leave its own gate undefined. Grok's definition is usable and code-checkable
("reader B must locate a span for the same mandatory atoms", grok:125). Add the two negative rows to
the sample (§9, CV4) — six easy COVERED plus one Part is a test a rubber-stamp reader passes.

**§A8 — gated recommendation templates — RIGHT, WITH A HOLE IN THE ACCEPTANCE.** R1–R4 are the right
gates and the failure classes are real (31 Unnecessary/Misconceived, 3 Wrong on the baseline:
`GAP_BLIND_GRADE_20261210_deepseek.md:290-350`). The acceptance in CV1 drops mimo's survivor clause
("≤2 survive, and the survivor set contains `4.3 evidence`", mimo:464-468) — so a gate that suppresses
all 39, including the single correct recommendation, passes as specified (see §B row 4, CV1 review).

**§A9 — UNRESOLVED default with typed reasons — RIGHT, AND THE CODE SHOWS TWO MORE PATHS TO CLOSE.**
A failed locate is currently written as **PARTIAL** — a gap produced by a mechanical failure
(`__init__.py:99-105`), and MISSING is written with no evidence rows at all
(`__init__.py:161-163`). Both are false-gap generators and both are cheaper to fix than anything in
the design. Note also that the canonical vocabulary has no `NOT_STATED`
(`determination.py:206-212`), so "typed reasons" needs a decision on where requirement-side
non-statements live (§7).

**§A10 — PageIndex / LightRAG / CISO / OSCAL on the critical path — RIGHT ON THE EVIDENCE, WITH ONE
INTERNAL CONTRADICTION.** T002's gold-file and gold-page rate 0.40, zero citations on 7/15, 2,767 s,
and an incumbent arm that answered 0/15 (grok:111; codex:21) support "not on the critical path".
§A10's "the incumbent arm never ran" is imprecise — it ran and produced nothing — but the conclusion
holds. The contradiction: §A10 excludes PageIndex while §C says "whether PageIndex has any role …
flagged, not decided". It cannot be both. Pick one; grok's H5 (fallback only for an operator document
with no usable section tree, grok:208) is the defensible middle.

---

## 3. Verdict on each §B row

| Row | Issue | Verdict | One line |
|---|---|---|---|
| 1 | Unit of closure | **right, incomplete** | Corpus closure is unattainable (codex admits it; the store's 458 boundary proofs are atom-keyed query receipts, not document-population closure), but family closure is heuristic, so COVERED needs the same corpus-wide probe MISSING gets. |
| 2 | One verdict authority | **premature, and against the module's own invariant** | `determination.py:196-202` says every projection derives from one `AssessmentResult`, "never an independent decision engine"; the synthesis builds a third vocabulary first and plans to migrate twice. |
| 3 | Span contract | **partly right, overstated; one part is already true** | Sentence ids solve non-contiguity but add segmenter dependence; `temperature=0.0`, `presence_penalty=0.0`, `think=False` are **already set** on the judge call (`seats.py:205-218`). |
| 4 | Ground truth | **wrong as an instrument** | Single-class ground truth, missing negative controls, missing usefulness measure, acceptance satisfiable by abstention. |
| 5 | Atom semantics | **wrong on measure class, premature on facets** | Mixed closed cells (n=2); facet parseability unmeasured; CV3 cannot validate the class it matters for. |
| 6 | Parser comparison | **wrong scope** | Deferring T084/T041 conflates OCR with section-boundary repair; the §3.2 collapse is a live defect for the cross-reference hop and the citation label. |

**Row 1 — unit of closure.** The call is right for the reason the synthesis gives and for one it does
not: `corpus_boundary_proofs` holds 458 rows keyed to `atom-…` whose `candidates_rejected_json` and
`truncation_flags_json` are empty (§1.2) — they record *what was searched*, not that every eligible
document was examined, so the existing boundary machinery cannot certify codex's condition 4. Against
that, family closure for COVERED is a **self-referential** closure: the assembler that could miss a
document is the assembler that declares the family closed. COVERED asserts three things — a span
supports each atom, no document contradicts it, and no unread document could. Only the first is tested.
**Change:** run the corpus-wide anchor search the synthesis already adopts for MISSING **once per
atom, for both verdicts**; for COVERED it is a contradiction probe (a near-miss document outside the
family is a conflict candidate, not a footnote), which is deterministic, cheap, and turns the
inclusion receipt into a closure receipt. Also state the drop rule honestly: a family trimmed to fit
the window is open unless the dropped documents are scope-prior-only with no reference edge and no
verbatim overlap (grok:99), and the drop must appear in the receipt.

**Row 2 — one verdict authority.** The synthesis calls unification "a large, unmeasured migration".
The record contract is already written: `AssessmentResult` carries `applicability`, `gaps`,
`covered`, `uncertainties`, `confirmed_conflicts`, `comparison_uncertainties`, `selected_source_slices`,
`receipt`, `unresolved_code`, `missing_fact`, and four product dimensions including
`implementation_evidence` (`determination.py:563-618`), and the module's comment says every projection
derives from it and never from an independent engine (`determination.py:196-202`). `gap_analysis` today
has its own COVERED/PARTIAL/MISSING vocabulary (`records.py:9-17`) and its own status writer
(`__init__.py:155-163`). The cheap unification is to **emit the ledger in `DOCUMENTARY_COVERAGE` terms**
(FULL/PARTIAL/NONE/UNRESOLVED/NEEDS_REVIEW/NOT_APPLICABLE, `determination.py:206-212`) and keep
`AssessmentResult` as the stored record, deferring only the council and alignment machinery — one
vocabulary, one record, one migration, and the chat path can project the same row. `NOT_STATED` has no
canonical member and needs an explicit decision (an unresolved code, or a `time_horizon`-style field).

**Row 3 — span contract.** Two corrections. First, the sampling half is already done: the judge call
runs at `temperature=0.0`, `presence_penalty=0.0`, `think=False`, `num_ctx=98304`
(`seats.py:205-218`), so the "presence_penalty 1.5 fights verbatim copy" argument applies to
`auto-compliance::reading` in chat, not to the gap judge — the observed failures were not sampling.
Second, "strongest by construction" overstates sentence ids: `locate()` had 0 false hits on 75
located quotes (grok:59), so the class sentence ids remove is the *dropped* row (an ellipsis-joined
quote → UNRESOLVED), not a fabricated one; and sentence ids add a segmenter the corpus has not been
tested against. The only splitter in the module is a regex with a capital-letter lookahead
(`obligations.py:47`); numbered list items ("1. a dated listing …") do not split, so a "sentence" can
be the whole four-item list — acceptable for a span, but the segmenter must be measured on the 4.3
evidence list and on a table row (CIP-002-5.1a Part 2.5 carries table rows, mimo:563-566) before the
contract is declared strong. If ids are adopted, keep the *text* in the receipt too: an auditor needs
the words, and the ledger must not become the only place a label lives.

**Row 4 — ground truth.** See challenge #3. The decision-grade parts of the call — sealed panel,
different-family graders, planted mutations, no operator review queue — are defensible up to a point.
Three things are wrong. (a) **Instrument**: constant-COVERED scores 92.3 % on the canary set; the
metric cannot distinguish a good ledger from a lazy one, and the acceptance bar ("zero false COVERED")
is satisfied by abstaining on everything. (b) **Missing negative controls**: grok's eight named
structural probes (grok:227) are exactly the offline, model-free negatives that would make the algebra
testable before build; §D keeps none of them and moves mutation testing after build. (c) **Usefulness**:
the objective's last clause is "supporting defensible recommendations", and the only instruments for
it in the designs are human (grok §6 outcome 2; mimo §6.3's four-question rubric). The synthesis
removes them and keeps "usefulness must be scored" (§C) with no metric. On the "standing operator rule:
no operator review queues": I could not find that rule in `docs/`, `coding_task/` or `CLAUDE.md`
(Appendix A). If it is real, note that one professional reading twenty sealed rows once is not a queue;
it is the only measurement of the word "defensible" in the objective. Put it to the operator as a
single question rather than assuming it.

**Row 5 — atom semantics.** Two problems. The measure class is challenge #1. The facets are premature
in a narrower sense: CV3 asks for a "20-row out-of-sample check by an independent model", but the
closed-list class has **two** members, both carry an example clause (`§1.1`), and one of them is the
very row the rule was derived from, so no out-of-sample exists; and a model grader validating a parse
that a model status depends on is circular. The facet contract
itself (one facet per system class, one per enumerated item, one cadence key) is right and mimo's is
the better specification (mimo:176-197). What it needs is a *person* on two rows, not a model on
twenty. The timeframe normaliser is the other half and is measurable today: 7/243 Parts carry
number-word cadences the regex misses and the operator corpus writes "thirty-five (35) calendar days"
(2 internal documents contain that string; Appendix A). A comparison that cannot normalise is
`INCOMPARABLE` by design (`constraints.py:91-96`), so without the normaliser the direction check
silently does nothing on the exact cadence the graders argued about.

**Row 6 — parser comparison.** The call is right about OCR (the corpus is born-digital; 81.4 % dotted
paths) and wrong about the defect it defers. The named ingestion failure is a **section-boundary**
defect: §3.2 and its subtree sit inside §3.1's 4,229-character span with no path of their own (§1.3).
That matters three ways the synthesis does not account for: the "one explicit cross-reference hop"
resolves references by section path (DIAG:146, 158) and cannot resolve `§3.2.2.1` in that document
because the path does not exist; the ledger's citation label would say §3.1 for §3.2's words — an
auditor's first check; and CV2's "every governing section the graders cite is in the family" cannot be
answered by path membership for that document. **Change:** keep the OCR defer, and un-defer the
boundary repair as a corpus prerequisite (DIAG:192), with a measured pass: every `1.2/1.3/1.4` and
every cross-referenced `§x.y` the graders cite is addressable as its own section. If the repair is not
done, state that the ledger's section labels are approximate for the affected documents.

---

## 4. What the synthesis silently dropped or reinterpreted from the three originals

Each item: what it was, where it came from, whether it matters to the objective.

1. **Org-scope applicability gate** (codex §3 condition 2, codex:36; mimo §2.2.3, mimo:198-201; V1
   mimo:430-435). *Reinterpreted out*: §A3 keeps `document_scope` as a soft prior, which answers "does
   this document mention the standard", not "does this Part apply to this entity". **Matters most.**
   Without it the ledger can recommend remediation for a Part the entity is out of scope for — the
   false-gap class `applicability.py:1-13` says erodes trust fastest — and it is the first question the
   objective names ("understanding authoritative requirements" for *this* organisation). One measured
   qualification: with the **maximal** scope ("high and medium impact; EACMS, PACS, PCA; ERC; control
   centers") the gate returns APPLIES for all 13 graded Parts (Appendix A), so the omission may not
   change today's canary — the open question is the operator's real declaration (no ERC? no PCA?), which
   I do not have. The gate is still the difference between a defensible ledger and one that recommends
   work on an out-of-scope Part.
2. **Edition / effective-date gate** (codex §3 condition 1, codex:35; codex:7's NERC implementation-plan
   argument). Dropped from §A, §B and §C entirely. **Matters**: the corpus carries 41 RETIRED rows
   (all CIP-003-8), and `requirement_text` serves whatever id it is asked for with no `effective`
   check (`elements.py:49-74`). A verdict against a superseded edition is not defensible, and the
   corpus makes it reachable by address.
3. **Deterministic conflict arithmetic** (grok §2.5 CONFLICTING row, grok:130; mimo §2.2.6 and
   `constraints.py`, mimo:244-245). Reinterpreted into nothing — §A2 has no conflict rule. **Matters**:
   a looser statement in one document is currently indistinguishable from coverage.
4. **Absence receipt for COVERED** (mimo §2.4 step 2, mimo:273-279, adopted for MISSING only). **Matters**
   as the conflict probe (§B row 1).
5. **Professional usefulness rubric** (grok §6 outcome 2, grok:223; mimo §6.3, mimo:490-497). Removed
   and replaced by model graders. **Matters**: it is the only instrument for "defensible".
6. **Structural probes** (grok §6, grok:227 — eight named probes: appendix, clip, closed-list omission,
   open-example, and/one-of, wider scope, deferral, actor-by-name). Dropped from §D. **Matters**: they
   are model-free negatives for the predicate layer, available before build.
7. **Recommendation survivor requirement** (mimo V6, mimo:464-468: "≤2 survive, and the survivor set
   contains `4.3 evidence`"). Dropped from CV1. **Matters**: without it the gate can pass by
   suppressing everything.
8. **Per-content-class disposition / "undecided" state** (T047's Atlas coverage ledger,
   `SECURITY_T047_20261210.md:18`; the concept is "per-content-class dispositions and an unfinished
   state for undecided evidence"). Partially present as the inclusion receipt; the *class* statement
   ("no plan examined for this Part") is absent. **Matters moderately**: "the corpus has no plan that
   covers this" is a substantive gap a sentence-level ledger cannot state.
9. **Section-boundary repair** (DIAG:192; §4.2(4) DIAG:192). Misfiled under "parser comparison,
   defer". **Matters** (§B row 6).
10. **`NOT_STATED` as a requirement-side decision** (mimo:185-188 treats it as a parse of the atom
    cadence; the code asks the model to quote the requirement, `seats.py:329-340`). The synthesis keeps
    the status and drops the mechanism. **Matters** because it contradicts §A1 and because 4/65
    ground-truth rows are NOT_STATED.
11. **PageIndex fallback** (grok H5, grok:208). Excluded in §A10, kept open in §C. **Matters little**,
    but the document should not say both.
12. **Bitemporal/currency dimensions already in the record** (`temporal_currency`, `source_readiness`,
    `determination.py:589-592`). Not mentioned; they exist and are exactly the fields the objective's
    "defensible" needs.

---

## 5. What the research contains that neither the designs nor the synthesis used

1. **ObliQA-MP's measured fix for multi-passage regulatory questions**: a feature ranker over lexical,
   dense and graph features plus an obligation prompt, reported to improve recall@10/MAP@10/nDCG@10
   over dense, hybrid and fusion baselines (`APPROACH_COMPLIANCE_HUNT_20261208.md:71`). The designs
   build family assembly and, when the family overflows, either drop documents or abstain
   (grok:99). A ranker *inside* the budget is the measured alternative, and it converts an
   overflow UNRESOLVED into a ranked, receipted read. **HYPOTHESIS** for this corpus; cheap to add as
   an ordering rule in CV2.
2. **The coverage-ledger pattern from the security lane** (T047/Atlas, item 8 above) — per-content-class
   dispositions and an explicit undecided state. The compliance analogue is the strongest answer to
   "false gaps" the designs did not take.
3. **Entailment verification re-scoped** (LettuceDetect, MIT, 79.22 % example-level F1 on RAGTruth;
   `APPROACH_COMPLIANCE_HUNT_NEON_20261208.md:104-105`). The neon note already says the right thing —
   "prefer LettuceDetect … over Bespoke-7B", "span-level entailment verification of claims against
   cited tool text" — and the synthesis kept only the *removal* half of that finding.
4. **NERC corpus maintenance** (T071: CIP-003-11, CIP-015 INSM, 2028–2029 effective dates,
   `TRIAL_CATALOG_20261210.md:156`). The design has no currency story at all; the corpus has retired
   rows today (item 2 in §4), so this is not a future concern.
5. **The prefix-cache constraint** (`LANDSCAPE_DEEP_20261210_agy-neon.md:259-261`, cited by grok:243).
   The synthesis has no cost model; CV4's "≈20 calls" is the only number. If oMLX does not reuse the
   stable family prefix, the design's central efficiency claim ("read each governing document once per
   requirement") is unmeasured.
6. **Elastic's "reject a finding whose cited id is not in the index"** (`APPROACH_COMPLIANCE_HUNT_20261208.md:57`).
   Used in spirit by `locate()`; not carried into the *receipt*. The ledger's defensibility needs the
   span id in the receipt, not only a pass/fail.

---

## 6. Where the convergence is a shared blind spot

Three designs agreeing is evidence about the framing they were given, not about the corpus.

1. **"Measures that enumerate are mandatory" is agreed by all three and is contradicted by the
   corpus** (challenge #1). The two blind graders inherited the same framing — their stated rule says
   examples are examples (grade:68-69) and their only PARTIAL is a measure example (grok
   grade:142). Four independent model readings of the same ambiguity are not four pieces of evidence.
2. **"The curated corpus is the only requirement text" is agreed and under-tested.** It is right about
   *which text*, and it assumes the corpus has no structural defects. It has 41 retired rows and a
   section tree with a real missing heading (§1.1, §1.3). "Only requirement text" should be "only
   requirement text, after a currency and structure check" — both deterministic.
3. **"Family assembly" is agreed and unvalidated.** Every design's safety now rests on one untested
   heuristic (CV2). None of the three names a fallback for "the assembler cannot name the document":
   grok's is PageIndex (excluded by the synthesis), mimo's is the search backstop, codex's is the
   closed corpus (unattainable). The synthesis adopts the mechanism and not a fallback. State one:
   whole-document read of the scope-prior documents with an open-family status is the conservative
   fallback and costs no new code.
4. **"A second reader" is agreed, and its independence is a hypothesis** (synthesis §C says so for the
   Qwen pair). The synthesis does not apply the same scepticism to the *graders*, which are also two
   models sharing a framing — and the one disagreement between them (1.4 evidence) is a framing
   artefact, not an independent judgement.
5. **"MiniCheck out" is agreed and over-generalised** from one wrong question to a whole class of
   verifier.

An adopted element I think is **right but under-evidenced**: sentence-id spans. The strongest evidence
for them (dropped rows from ellipsis joins) is about `locate()` failing, not about fabrication, and
the segmenter is untested on this corpus. Adopt, but verify on the 4.3 list and a table row first.

---

## 7. Drift: does the synthesis still serve the objective, and is the division of labour right?

**It has narrowed to fixing the current implementation's last failure.** The measured failure history
is: baseline over-calls gaps (38/39 false: `GAP_BLIND_GRADE_20261210_deepseek.md:18`) → fix run
abstains (23/65 UNRESOLVED) and produces 2 false COVERED. The synthesis is aimed almost entirely at
the second run: §A1–§A9 are false-COVERED controls, §D's only acceptance bar is "zero false COVERED".
Nothing in §D measures the first failure. That is a real risk of the shape: the design protects against
the error that a *rejected* worktree made, while the product that ships (the baseline CLI) still
reports 39 gaps of which 38 are not gaps, and the false-gap direction is where "no operator trust"
lives. Two of the
designs' own safeguards (R3 already-present veto, absence receipts) attack it, but neither has an
acceptance criterion, and both depend on the family assembler.

**The objective's other clauses are unmeasured.** "Explain obligations" is one sentence in §A (chat
explains a ledger row); "supporting defensible recommendations" has gates but no instrument; "compare
organizational documentation" is the family; "identify substantive gaps" is the algebra. Four of five
clauses has a mechanism named somewhere, and only false COVERED has an acceptance metric. The
synthesis should say plainly which clause it is *not* testing this round.

**The division of labour is right in direction and wrong in one place.** Deterministic code should own
more than the synthesis gives it: applicability, currency, facet decomposition, the direction/conflict
predicate, absence, and the family map are all deterministic, and three of the six exist as code today
(`applicability.py`, `constraints.py`, `gate.py`). The model should own less: span selection only. The
place the synthesis gets it wrong is the **analyst**, who has been removed. The design's own
worst-kept secret is that the hard question — "is a summary description of privileges required?" — is
a professional judgement, and the design replaces the professional with a second model and calls the
disagreement DISPUTED. That makes the ledger honest and leaves "defensible" defined by nobody. One
sitting with one professional on twenty sealed rows is not a review queue; it is the measurement.

**Integration effort (reported separately, not scored, per the brief).** The synthesis's plan is a new
assembler, a facet engine and a status algebra inside `gap_analysis/` plus one wiring import — days,
not weeks, over an existing store, and roughly what mimo sized (mimo:547-549). The unification to
`AssessmentResult` that §B row 2 defers is a projection and a schema mapping, not a rewrite, because
the record, the vocabularies and the unresolved codes already exist (`determination.py:196-212,
563-618`); the expensive part is the council/alignment machinery, which need not be adopted. Deferring
it saves the smaller cost and pays the larger one later.

---

## 8. A different shape for the verdict (only where the synthesis is the wrong shape)

I do not think the whole design is the wrong shape: curated requirement text, deterministic family
assembly, code-owned spans, and UNRESOLVED-by-default are right and should be built. The shape that
is wrong is the **single status**. It forces three different questions into one word, and that is what
produced challenge #1 (a Measures illustration becoming a requirement gap) and challenge #2 (a
relevant span becoming compliant coverage).

Three axes, each with its own vocabulary, all derivable from the record the repo already has:

| Axis | Question | Vocabulary | Owner |
|---|---|---|---|
| Applicability | Does this Part apply to this entity? | APPLIES / DOES_NOT_APPLY / UNKNOWN / CONFLICTED (`applicability.py:102`) | code + operator scope |
| Coverage | Do the closed family's words satisfy every mandatory facet, at least as strictly? | FULL / PARTIAL / NONE / UNRESOLVED / NEEDS_REVIEW (`determination.py:206`) | code predicate; model selects spans; second key checks |
| Evidence producibility | Would the program produce records of the kind the Measures column illustrates? | SUFFICIENT / GAP / NOT_ASSESSED (`implementation_evidence`, `determination.py:592`) | code item check over the family; Measures illustrative |

Plus two fields that are not axes: `temporal_currency` and `confirmed_conflicts`
(`determination.py:589-594`). This keeps all of mimo's and grok's measure work (the 4-item list is
still checked, and still reported), stops it from manufacturing a requirement gap, and maps the ledger
onto the one canonical record instead of a fourth vocabulary. It also gives the professional the two
sentences they actually need: "your program is compliant on the words, and it does not produce the
privilege summary your auditor will ask for."

---

## 9. The decisive checks, and a review of §D

**Cheapest decisive check for each material challenge** (also the ordered list in Appendix B):

- **Challenge #1 (measure class):** one question to the operator — "for this ledger, is a missing
  Measures illustration a requirement gap, or an evidence-producibility note?" — plus the corpus fact
  that the class has n=2 and both cells are mixed. **Settles it:** any answer that says "gap" requires
  the mixed-cell rule to be stated and the Measures preamble to be carried in the corpus; an answer
  that says "note" moves the item to the evidence axis and removes the only true positive from the
  requirement ledger (which the evaluation must then acknowledge). Cost: one sentence.
- **Challenge #2 (predicate):** replay the recorded `gapfix` spans through a six-row predicate table
  (narrower scope, looser cadence, shall vs shall-not, and vs one-of, appendix-only, open-example) on
  the store copy. **Settles it:** if any recorded span is looser/narrower than its atom, the synthesis's
  algebra writes COVERED on it and the predicate is mandatory; if none is, the predicate is still
  required for the panel but its absence is not yet a measured regression. Cost: no model.
- **Challenge #3 (instrument):** recompute constant-COVERED, constant-PARTIAL and constant-UNRESOLVED
  baselines on the recorded 65; run grok's eight structural probes; restore the recommendation survivor
  clause. **Settles it:** if a constant answer beats the fixed run, the agreement metric is
  unusable as a headline and must be replaced by per-class precision/recall plus resolved rate.

**Review of §D — wrong, missing, mis-ordered.**

- **CV1 (algebra replay + R1–R4 over 39) — split it, and it is mis-ordered.** The algebra half needs no
  model and is right. The recommendation half cannot run "offline, no model" as stated: R2/R3 read
  "the family (then corpus)", and the family assembler does not exist until CV2. So CV1's second half
  depends on CV2 and cannot precede it. Split into CV1a (algebra, now) and CV1b (recommendation gates,
  after CV2). Add the survivor clause and name the correct recommendation (4.3 evidence) as a must-
  survive row. Add the constant-answer baselines.
- **CV2 (family assembler) — right idea, wrong membership test.** "Every governing section the graders
  cite is in the family" must be tested by **text**, not by path: the graders cite prose ("§3.2.2.1",
  "Policy §3.7.1") and at least one cited section does not exist as a section (§1.3). Add three
  acceptance conditions: (i) the deciding words are present in the family; (ii) every `§x.y` the family
  relies on is addressable, and the document is flagged if not; (iii) any document dropped for budget
  appears in the receipt with the reason. Add the overflow case from CIP-010 R1, not only CIP-007.
- **CV3 (measure/facet parse) — cannot test the class it exists for.** Closed-list has n=2, both carry
  an example clause, and one is the row the rule came from; a model grader on 20 other rows cannot
  contain the class. Replace the model
  out-of-sample with: (i) the operator question; (ii) a person on the two rows; (iii) the timeframe
  normaliser measured on the 7 number-word Parts and on the two documents that write "thirty-five (35)
  calendar days"; (iv) an explicit `INCOMPARABLE` count from `compare_constraint` (unit/qualifier
  mismatches, `constraints.py:91-96`).
- **CV4 (span contract + second reader) — all-positive sample, undefined predicate, inconsistent
  arithmetic.** "6 easy COVERED + 1 Part × 5 elements" is 11 items, and the threshold is stated on 10.
  The sample contains no negative, so a reader that always says COVERED passes. Add the two known
  negative rows (4.3 evidence: expect not COVERED; 1.4 evidence: expect DISPUTED or not COVERED) and
  define agreement as a code-checkable predicate (same section per mandatory atom, or containment).
  Also measure the segmenter on the 4.3 list and a table row before calling ids "strongest by
  construction".
- **CV5 (panel + mutations) — right content, one-sided acceptance.** "Zero false COVERED" with no
  resolved-rate floor is satisfied by abstention, which §C itself calls "honest and useless". Add a
  floor on resolved rows and a professional rubric — or one operator sitting on twenty rows — as the
  usefulness measurement. Report the mutation detection rate per mutation type, not as one number.
- **Missing entirely from §D:** the applicability gate (Appendix B, check 4), the currency/effective-date
  check (check 5), the section-boundary check (check 6), and any cost/latency measurement (no check
  covers it). The first three need no model.
- **Ordering.** Cheapest-and-most-decisive first: constant baselines → measure-class question →
  structural probes → applicability → currency → parse/normaliser → family assembly → span contract →
  panel. §D's current order puts the only live check (CV4) third and the only negative instrument
  (mutations) last.

---

## 10. Claim ledger and what remains unproven

**ESTABLISHED (repo, receipt, or publication):** all §1 counts and store facts; the code line
citations; the measure-class distribution (n=2, both mixed); the 41 retired rows; the `_cadence`
coverage (32/243, 7 number-word misses); the access-review §3.2 collapse; the absence of
`applicability`/`constraints`/`gate` imports in `gap_analysis`; the single-class ground truth and the
constant-COVERED arithmetic; the 89/129 quote defect; the recommendation tally (1 Correct / 3 Wrong /
2 Contradictory / 2 None issued / 31 Unnecessary-Misconceived over 39 rows).

**HYPOTHESIS (reasoned, not run):** that a narrower or looser span appears among the 65 located spans
(no one has counted); that the parrot rule would mis-fire on the 1.6 timeframe row if implemented at
phrase level (the row is established, the implementation is not written); that a professional would
call the 4.3 item-2 omission an evidence risk rather than a requirement gap; that ObliQA-MP's ranker
helps this corpus; that the entailment verifier flags the two historical false COVEREDs and passes the
true spans; that family assembly recalls every governing document.

**UNPROVEN and outside this lane:** every live behaviour; whether any of the 65 located spans are
looser/narrower than their atoms; whether the second reader agrees on the negative rows; whether the
synthesis's design as built would produce zero false COVERED on a sealed panel; whether the professional
rubric separates a good ledger from a lazy one.

---

## Appendix A — commands and raw numbers

All runs are read-only: a copy of the store under `coding_task/scratch/challenge/`, the compiled JSONs
under the main checkout, and the curated file at HEAD.

```bash
# curated corpus: counts, measure classes, retired rows, cadence coverage
python3 - <<'EOF'
import json, re, collections
d = json.load(open('portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json'))
rows = d['nodes']; print(d['counts'])
m = [r.get('measure_text') or '' for r in rows]
print('empty', sum(1 for x in m if not x.strip()))
print('open-any', sum(1 for x in m if re.search(
      r'examples? of evidence (?:may|might) include|may include, but (?:is|are) not limited to', x, re.I)))
print('is-variant', sum(1 for x in m if 'may include, but is not limited to' in x.lower()))
print('are-variant', sum(1 for x in m if 'may include, but are not limited to' in x.lower()))
closed = [r['id'] for r, x in zip(rows, m) if 'includes all of the following' in x.lower()]
print('closed', closed)
print('closed-and-open', [i for i in closed for r in rows if r['id'] == i
      and re.search(r'may include, but (?:is|are) not limited to', r['measure_text'], re.I)])
print('retired', collections.Counter(r['standard'] for r in rows
      if (r.get('effective') or {}).get('state') == 'RETIRED'))
CAD = re.compile(r"\b(?:within|at least once every|no less than)\s+\d+\s+(?:calendar\s+|business\s+)?"
                 r"(?:hours?|days?|months?|years?)", re.I)
parts = [r for r in rows if r.get('granularity') == 'part']
print('parts', len(parts), 'cadence hit', sum(1 for r in parts if CAD.search(r['verbatim_text'] or '')))
EOF
# -> {'rows': 293, 'register_rows': 255, 'parts': 243, 'requirements': 50, 'curated': 293, 'adjudicate': 0}
# -> empty 70, open-any 202, is-variant 69, are-variant 108
# -> closed ['CIP-004-7 R4 Part 4.3', 'CIP-004-7 R6 Part 6.2'], closed-and-open both
# -> retired Counter({'CIP-003-8': 41}), parts 243, cadence hit 32

# gap reports: element tallies and the obligation-quote defect
python3 - <<'EOF'
import json, glob
for pat in ('/Users/chris/projects/portal-5/coding_task/scratch/gap_grade/gap-*.json',
            '/Users/chris/projects/portal-5/coding_task/scratch/gapfix/gap-*.json'):
    tot = {}; ev = obf = 0
    for f in glob.glob(pat):
        d = json.load(open(f))
        for ob in d['obligations']:
            for el in ob['elements']:
                tot[el['status']] = tot.get(el['status'], 0) + 1
                for row in el['evidence']:
                    ev += 1; obf += 0 if row.get('obligation_quote_located') else 1
    print(pat, tot, ev, obf)
EOF
# -> gap_grade {'COVERED': 22, 'MISSING': 23, 'PARTIAL': 14, 'NOT_STATED': 4, 'UNRESOLVED': 2} 101 37
# -> gapfix  {'COVERED': 32, 'MISSING': 0, 'PARTIAL': 5, 'NOT_STATED': 4, 'UNRESOLVED': 23, 'CONFLICTING': 1} 129 89

# store: corpus size, section sizes, the §3.2 collapse, boundary proofs
sqlite3 coding_task/scratch/challenge/gap_store.db \
  "select count(*), sum(ct.char_count) from source_documents d join document_revisions r on r.logical_id=d.logical_id join document_texts ct on ct.revision_id=r.revision_id where d.jurisdiction='internal';"
# -> 68|1433779
sqlite3 coding_task/scratch/challenge/gap_store.db \
  "select count(*), sum(path='document') from source_sections s join document_revisions r on r.revision_id=s.revision_id join source_documents d on d.logical_id=r.logical_id where d.jurisdiction='internal';"
# -> 2394|68
sqlite3 coding_task/scratch/challenge/gap_store.db \
  "select count(*) from source_sections s join document_revisions r on r.revision_id=s.revision_id join source_documents d on d.logical_id=r.logical_id where d.jurisdiction='internal' and s.path!='document' and s.char_end-s.char_start>3000;"
# -> 104
sqlite3 coding_task/scratch/challenge/gap_store.db \
  "select s.path, s.char_start, s.char_end-s.char_start from source_sections s join document_revisions r on r.revision_id=s.revision_id where r.logical_id='CIP-004/LSPG Electronic and Physical Access Review Work Instruction v11.pdf' and s.path like '3%' order by s.ordinal;"
# -> 3.1|6143|4229  3.3|10372|1026  3.4|11398|827     (no 3.2; its text is inside 3.1)
sqlite3 coding_task/scratch/challenge/gap_store.db \
  "select count(*) from corpus_boundary_proofs; select count(*) from document_scope;"
# -> 458 ; 69

# applicability gate over the 13 graded Parts (maximal scope; pure function, no store)
uv run python - <<'PY'
import json
from portal.modules.compliance.core.applicability import applicability_state, parse_scope_declaration
scope = parse_scope_declaration("high and medium impact; EACMS, PACS, PCA; ERC; control centers")
d = json.load(open('portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json'))
for r in d['nodes']:
    if r.get('granularity') == 'part' and ' '.join(r['id'].split()[:2]) in {"CIP-007-6 R2", "CIP-004-7 R4", "CIP-010-4 R1"}:
        print(r['id'], *applicability_state(r.get('applicable_systems') or '', scope))
PY
# -> all 13 parts APPLIES "in scope" under the maximal declaration

# the deterministic predicate that gap_analysis does not import
grep -rn "applicability\|constraints\|from .*gate" portal/modules/compliance/core/gap_analysis/
# -> only the word "applicability" as an element name (elements.py:121, records.py:9); no imports
sed -n '205,218p' portal/modules/compliance/core/gap_analysis/seats.py
# -> temperature=0.0, presence_penalty=0.0, think=False, num_ctx=DEFAULT_NUM_CTX

# the "standing operator rule" the synthesis cites
grep -rn -i "review queue" --include=*.md docs/ coding_task/ CLAUDE.md
# -> four unrelated hits (DESIGN_BLEND_KIMI_20261208.md:455, WFE_CLOSEOUT_20260912.md:111,
#    FEATURE_QAT_TRACEABILITY_MATRIX.md:985, SALUKI_27B_SPIKE_CLOSEOUT.md:27) plus the synthesis line
#    itself (coding_task/generated/SYNTHESIS_...:45) and this document; no operator rule about
#    compliance review queues is recorded in this repo
```

## Appendix B — ordered decisive checks for the orchestrator

1. `python3` over the three `gap_grade`/`gapfix` JSONs: constant-COVERED / constant-PARTIAL /
   constant-UNRESOLVED agreement on the 65. No model. Shows whether agreement is a usable headline.
2. Put the measure-class question to the operator (one sentence). Until answered, mark the evidence
   element as an evidence-producibility axis, not a requirement gap.
3. Replay grok's eight structural probes (grok:227) over the recorded `gapfix` spans and the curated
   text, on the store copy. No model. Shows whether the algebra needs the predicate.
4. Run `applicability.applicability_state()` over the 13 Parts with the operator's declared scope
   (the maximal-scope command is in Appendix A and returns APPLIES for all 13; the answer that matters
   needs the real declaration). Pure function; names the Parts that should never be judged or
   recommended.
5. Resolve ten unversioned requirement addresses and check whether any lands on a RETIRED row
   (41 CIP-003-8 rows). Pure code; names the currency gate's scope.
6. Re-run the section-boundary check (Appendix A): every `1.2/1.3/1.4` and every cited `§x.y` is its
   own path. Expect the Access Review WI §3.2 case to fail today.
7. Family assembler on the store copy with the text-membership test and the receipt; include the
   CIP-010 R1 overflow case.
8. Span contract + second key on 6 easy COVERED **plus 4.3 evidence (expect not COVERED) and 1.4
   evidence (expect DISPUTED)**, with agreement defined as a code predicate. ~1 Part × 5 elements ≈
   20 calls. On the same spans, run one demote-only entailment key (LettuceDetect, MIT, or
   MiniCheck-Flan-T5-Large, Apache-2.0) and record whether it flags the two historical false COVERED
   spans and passes the true ones — that is the cheap independence experiment, and it decides whether
   a second 35B reader is buying anything.
9. Sealed panel + mutations + one professional sitting (or an explicit operator statement that the
   word "defensible" will not be measured this round).
