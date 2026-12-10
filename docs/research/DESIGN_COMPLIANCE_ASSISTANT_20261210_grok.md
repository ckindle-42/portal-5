# Design — a reliable local compliance assistant (seat grok, 2026-12-10)

Seat: grok. This design may keep, change, replace, or remove the current gap-analysis path. Each choice says which, and whether the reason is **ESTABLISHED** or a **HYPOTHESIS**. No product code is specified as already built. Nothing here was run live in this session.

The product is a **coverage ledger** a compliance professional can defend. Chat explains a ledger row. It does not author the row. Element-agreement with the three graded requirements is a canary, not the objective.

---

## 1. Problem model

A gap judgement is eight decisions. They are not one retrieval score and not one model label.

**Obligation understanding.** A NERC CIP Part is a table row plus its parent lead-in: who must act, the duty text, the systems it applies to, and a Measures column that is often an example. The curated corpus holds that text, page-cited, for 255 of 255 register rows (`docs/findings/COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md` lines 7–38; loader `portal/modules/compliance/core/gap_analysis/elements.py` lines 49–63). The duty text has real logical shape. `obligations.py` lines 1–22 already refuse to treat an incidental "or" as a choice and emit `ANY_OF` only for an explicit "one of the following" list. The gap path throws that shape away: `elements_for` (`elements.py` lines 113–126) builds five strings by concatenating fields, and `action` is the entire `verbatim_text`.

**Applicability.** The standard names system classes (High / Medium, EACMS, PACS, PCA, External Routable Connectivity, and so on) in `applicable_systems`. The operator repeats them in a stable header: about 61 of 68 internal documents have `1.2` Applicability and `1.3` Scope (`docs/findings/DIAG_COMPLIANCE_GAP_20261210.md` lines 142–144). A wider operator scope does not erase a duty. A narrower one can. The blind grade states that rule and rejects the judge prompt that treats a wider set as not covered (`docs/findings/GAP_BLIND_GRADE_20261210_grok.md` lines 31–36 and 59–63; the rejected prompt is `gap_analysis/seats.py` lines 42–44).

**Locating the organization's coverage.** Coverage is collective across documents, because the parent requirement says the entity implements one or more documented processes that collectively include the parts (curated `lead_in_text`, for example CIP-010-4 R1 at `nerc_cip_requirements_v1.json` line 10466; grader statement at `GAP_BLIND_GRADE_20261210_grok.md` lines 31–36). The internal corpus is 68 documents, 1,433,779 characters, 2,326 non-root sections, median section 255 characters (`DIAG_COMPLIANCE_GAP_20261210.md` lines 123–140). One standard's governing family fits a 128k window; the whole corpus does not (same note, lines 135 and 169). Flat hybrid search over sections is the locator today (`candidates.py` lines 13–66). It searches the element string, returns at most `top_k` sections, and clips each at `max_chars` 3000 (`config/compliance/gap_analysis.yaml` lines 7–9). It never reads `document_scope` (`document_scope.py` writes that table at line 152; `candidates.py` has no reference to it). At `top_k` 24 the fix run still missed governing `§1.3` / `§1.4` sections and child work instructions (`DIAG` lines 39–40 and 207).

**Partial coverage.** An element is a set of conjuncts, not a blob. Diagnosis: 37 of 61 stated elements appear in two or more documents, and 11 of 61 have no single document that suffices (`DIAG` lines 154–159). A section that defers ("see the work instruction") does not itself cover the duty. The judge is told the opposite: "Judge only what each section itself states, not what it references elsewhere" (`seats.py` lines 44–45).

**Conflicting language.** Real conflicts are slot collisions on the same duty: a policy that joins options with "and" against a procedure that says "one of the following" (CIP-007-6 R2 Part 2.3 action, `DIAG` line 158). The only `CONFLICTING` status the fix run emitted was not a conflict. The judge wrote "There is no incompatibility" and MiniCheck scored that claim 1.0, which overrode two `COVERED` rows (`DIAG` lines 41 and 59).

**Gap judgement.** The worst error is a false `COVERED`. Baseline agreement with two blind graders was 27/65 with zero false `COVERED`. After the four-part fix, agreement was 34/65 against Grok, with 23 `UNRESOLVED`, and two false `COVERED` (`DIAG` lines 16–23). Both graders call CIP-004-7 R4 Part 4.3 evidence the real paper gap (`DIAG` lines 99–105). CIP-010-4 R1 Part 1.4 evidence is the disputed one (`DIAG` lines 107–113; graders agree on 64/65, `DIAG` line 23). The status function that produced the false covers is: any evidence row that survives as `COVERED` makes the element `COVERED` (`gap_analysis/__init__.py` lines 155–163).

**Recommendation.** A recommendation is defensible only when it names the missing words, the document that should carry them, and does not tell the operator to delete a scope the standard still requires. The fix run's recommendations included that deletion. DeepSeek records the CIP-007-6 R2 Part 2.3 applicability recommendation to strip Low Impact and TCA from documents that legitimately cover those classes (`docs/findings/GAP_BLIND_GRADE_20261210_deepseek.md` lines 389–396).

**Explanation.** The explanation a professional can use is the ledger row: standard words, located operator words, revision ids, why the status is what it is. Free prose that can say "covered" without those anchors is the chat failure mode already measured (`docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md` lines 38–42; `docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 41–44).

Two products must stay separate. The ledger judges **document coverage**. It does not judge whether the entity operates the process. DeepSeek states that limit explicitly (`GAP_BLIND_GRADE_20261210_deepseek.md` lines 405–416). A technical-control scanner does not close it either.

---

## 2. Architecture

Combine four mechanisms. Do not pick one of them as the product.

1. **Deterministic obligation and measure structure**, from the curated row and the existing atom parser.
2. **Deterministic document-family assembly**, over the store's section tree, scope table, and explicit cross-references.
3. **Local models as span proposers only**, one closed document at a time, two seats in sequence.
4. **A status algebra in code**, which is the only writer of `COVERED`.

```
curated Part
    → atomize (duty logic + measure class)
    → assemble family (policy + scope prior + one reference hop)
    → if family does not fit or a needed document is unread: UNRESOLVED
    → reader A proposes spans inside one full document
    → locate() accepts or drops each span
    → reader B must locate a span for the same mandatory atoms
    → algebra writes the status
    → template writes the recommendation
    → chat may explain the row; it may not change the status
```

### 2.1 What is kept

**Keep the curated corpus** as the only requirement text (`elements.py` lines 49–63; corpus result cited above). The register remains the fallback and must stay labelled `source`.

**Keep `locate()`** (`seats.py` lines 158–170). A quote that is not a span of the supplied document is not evidence. The blind grade records zero false hits on 75 located quotes (`GAP_BLIND_GRADE_20261210_grok.md` line 183, as cited by `DIAG` line 173).

**Keep the five element names** (applicability, actor, action, timeframe, evidence). Both blind grades scored that contract. Change how the strings are built; do not invent a sixth product vocabulary.

**Keep `obligations.py`** as the duty parser, including the rule that `ANY_OF` comes only from a declared list (`obligations.py` lines 12–14 and 38–40). The gap path should call it instead of flattening.

**Keep the compliance store**: sections, revisions, `document_scope`, revalidation. `store.revalidate` already knows when a quoted revision moves (`docs/findings/COMPLIANCE_GAP_ANALYSIS_20261210.RESULT.md` lines 32–35).

**Keep OSCAL export as a serialization that runs after a trusted ledger row**, not as the reasoner. No published NERC-copilot accuracy was found in the 2026-12-08 survey (`APPROACH_COMPLIANCE_HUNT_20261208.md` lines 74–75).

**Keep the local engines.** Reading stays on the seated Qwen3.6-35B 128k tag (`config/backends.yaml` lines 583–587). A second reader may be Qwen4-35B-A3B, already on disk (`config/backends.yaml` lines 347–355 and 920–927), sequenced rather than co-resident. That is an A/B of a role, not a seat swap.

### 2.2 What changes

**Change `elements_for` (`elements.py` lines 113–126).** Stop gluing `measure_text` and atom scraps into one evidence string, and stop using the majority atom actor when the actor string is a clause fragment. The curated row already separates `verbatim_text`, `applicable_systems`, and `measure_text`.

Measure class is a parse of `measure_text`, not a model opinion:

- A Measures cell that says the documentation **"includes all of the following"** and then a numbered list makes those items mandatory evidence atoms. CIP-004-7 R4 Part 4.3 is this shape (`nerc_cip_requirements_v1.json` lines 5805–5807). Both graders marked evidence `PARTIAL` because item 2 (privilege summary) is absent from the work instruction (`DIAG` lines 99–105).
- A Measures cell that is only **"an example of evidence may include, but is not limited to"** plus an open illustration does **not** make every illustration mandatory. CIP-010-4 R1 Part 1.4 is this shape (lines 10463–10465). The mandatory evidence atom is the duty's own documentation clause ("Document the results of the verification", same `verbatim_text`). The two graders split on 1.4 (`DIAG` lines 107–113). The ledger's answer to that split is `DISPUTED`, not a silent `COVERED` and not a forced `PARTIAL`.

Applicability is a gate on system-class tokens taken from `applicable_systems`, compared with the family's `§1.3`, not a bag of atom conditions. Actor `Each Responsible Entity` is satisfied when the policy's applicability section names the registered entities. The blind grade states that binding (`GAP_BLIND_GRADE_20261210_grok.md` lines 69–71). Timeframe is `NOT_STATED` when neither the Part nor an explicit cadence in the duty text states one. Do not ask a model to invent one. The current extractor (`seats.py` lines 68–73) is a fallback that has already produced empty-atom noise; the cadence regex in `obligations.py` lines 33–37 is the first reader.

**Change the judge contract (`seats.py` lines 26–50).** The model does not return `status`. It returns spans: document id, character offsets, the copied text, and which atom id the span is offered for. `obligation_quote` is attached by code from the atom's own clause offsets (`obligations.py` lines 68–71). The model is not asked to quote the standard. That removes the defect in which 89 of 129 fix-run evidence rows failed `obligation_quote_located` because the model quoted `obligation.text` instead of `element_text` (`DIAG` lines 48 and 205). Delete the instruction that forbids following a cross-reference (`seats.py` lines 44–45). A deferral is an edge, not coverage.

**Change sampling on the span call.** The reading seat's chat settings include `presence_penalty: 1.5`, which the neon note shows fights verbatim copy (`APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 41–44; seat numbers in `docs/research/COMPLIANCE_FAILURE_LOCATION_20261209.md` lines 17–19). The span call uses temperature near 0 and presence penalty 0. That is a call parameter, not a change to the seated chat workspace.

**Change output size.** One document per call, a handful of spans, not 24 candidate judgements. The fix run's 23 `UNRESOLVED` elements are `ValueError: no JSON object` or `JSONDecodeError` against `budget=2400` (`seats.py` line 285) after `top_k` 24, and `reading_transport.py` lines 421–423 set `content = ""` when `finish_reason == "length"` (`DIAG` lines 37 and 89–93). A length stop is an `UNRESOLVED` receipt that names `budget_exhausted`. It is not retried with the same payload, and it is not parsed as an empty judgement.

**Change recommendations** from an open essay (`seats.py` lines 58–66) to a filled template: status, missing atom text, closest located span or "none in the closed family", and the target document (the document that already holds the sibling atoms, else the procedure the reference edge names). Code rejects a recommendation that says to remove a system class still present in `applicable_systems`.

### 2.3 What is replaced

**Replace `candidates.py` as the coverage mechanism.** Flat section competition is why applicability searches return other programs' `§1.3` and miss the governing one (`GAP_BLIND_GRADE_20261210_deepseek.md` lines 430–438). The replacement is family assembly:

1. The internal policy document is always in the family. The store has one policy (`DIAG` line 131).
2. `document_scope` is a **soft prior**. It nominates documents whose header names the standard. It never excludes. Account Management's front matter says CIP-007 while `§3.6` implements CIP-004 R4 (`DIAG` lines 146–148). A hard filter on that header would hide the CIP-004 procedure.
3. Hybrid search nominates **documents**, using the Part's `verbatim_text`, and is then discarded. It does not choose the sections the model sees.
4. One hop along explicit references: "refer to", "see section", "in accordance with", and `Reference Documents`. Those phrases are already in the corpus (241 sections, 64 of 68 documents, `DIAG` lines 145–146). A second hop runs only when the first target's own text defers the operative steps.
5. Every nominated document contributes its full text, including `§1.2`, `§1.3`, and `§1.4`. No `max_chars` clip. A section longer than 3000 characters is 4.5% of non-root sections (`DIAG` line 141); the false `COVERED` on Part 4.3 evidence started by clipping the work instruction at 3000 of 4229 characters (`DIAG` lines 103–104).
6. If the family does not fit the reading seat's context window (131072, `COMPLIANCE_FAILURE_LOCATION_20261209.md` lines 17–23) after a reserve for the question and the answer, drop only documents that are scope-prior hits with no reference edge and no verbatim overlap, and record the drop. If a document that a deferral names still does not fit, the family is **open**. An open family cannot yield `COVERED` or `MISSING`.

PageIndex is not this step. See §2.4.

**Replace `_aggregate` (`__init__.py` lines 155–163).** "Any `COVERED` row wins" is how one off-target MiniCheck score of 1.0 covered an element. The new rule is disjunction across documents **per atom**, then conjunction across mandatory atoms. One good section does not cover a Part. One bad section does not sink a Part whose other documents state the atom. That matches collective coverage (`GAP_BLIND_GRADE_20261210_grok.md` lines 31–36).

### 2.4 What is removed, and what is not adopted

**Remove MiniCheck as a status writer** (`config/compliance/gap_analysis.yaml` lines 2–5; `seats.py` lines 290–327; `__init__.py` lines 107–121 and 134–149). On the fix run it scored 1.0 on both false `COVERED` elements, 1.0 on a non-conflict, and 0.0 on a word-for-word timeframe match, with 27 of 129 rows downgraded (`DIAG` lines 173 and 186–188). Isolated NLI cannot see `§1.3`, a closed evidence list, or a traceability appendix. Do not replace that override with another snippet NLI (LettuceDetect's published 79.22% example-level F1 is on RAGTruth, a hallucination span task, not on CIP sufficiency — `APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 103–104). A later span-hallucination checker may flag chat prose. It does not grant `COVERED`.

**Do not adopt LightRAG** for this task. LegalBench-RAG's measured failure is a window full of almost-relevant law: naive precision about 1.29 at k=64 (Pipitone and Houir Alami, arXiv:2408.10343, as read in `APPROACH_COMPLIANCE_HUNT_20261208.md` lines 67–68). Graph summaries were not shown to have regulatory citation precision in that survey (same note, lines 74–75). The cross-document links in this store are explicit section references (`DIAG` lines 145–146), which a reference hop follows without a second index.

**Do not put PageIndex on the critical path.** The catalog ranks T002 as the policy-path replacement (`docs/research/TRIAL_CATALOG_20261210.md` lines 302–306 and 365–366) because org policies were assumed to lack CIP-like structure. This corpus is the opposite: 81.4% of non-root sections have explicit dotted paths and 89.7% share the `1.2` / `1.3` / `1.4` / `3.x` template (`DIAG` lines 142–144). The live T002 receipt (`~/AI_Output/review/trials/pageindex_ab/receipt.json`, generated `20261210T180022Z`) indexed 13 NERC PDFs, not the operator store. The incumbent arm answered 0 of 15 because VL retrieval was unavailable. PageIndex cited the gold file and gold page on 0.4 of questions, returned zero citations on 7 of 15, and took 2767 seconds wall. The questions were standard-text questions the curated corpus already answers by address. PageIndex remains a fallback only if validation H1 finds a governing operator document with no usable section tree.

**Do not adopt CISO Assistant as the assistant.** No QA accuracy is published; the community licence is AGPL; it is a GRC register (`APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 98; catalog T057 at `TRIAL_CATALOG_20261210.md` lines 114 and 367–368). A register is where a finished recommendation might later be tracked. It does not decide coverage.

**Do not adopt SBOM / IaC scanning (catalog T010) as the gap engine.** It checks a different object (running technical controls). DeepSeek's grade says the 65 elements are a paper check (`GAP_BLIND_GRADE_20261210_deepseek.md` lines 411–416). The ledger labels every `COVERED` as **document coverage**. Operating evidence is a later tier and cannot upgrade or stand in for a document row.

**Do not keep free-form chat as the gap analyst.** `auto-compliance::reading` chooses tools and writes the sentence (`APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 36–44). That path remains for explanation of an existing row, under the quote filter. It is not a second, weaker copy of the ledger.

### 2.5 Status algebra

Inputs are located spans, atom classes, and whether the family is closed. The model does not supply the status.

| Status | When code may write it |
|---|---|
| `COVERED` | Family closed. Every mandatory atom has at least one located span in a non-appendix section that was supplied in full. Applicability is not narrower than `applicable_systems`. No slot collision. Reader B located a span for the same mandatory atoms. |
| `PARTIAL` | Family closed. At least one mandatory atom has a located span and at least one does not. |
| `MISSING` | Family closed. Element text is non-empty. No located span addresses any mandatory atom. |
| `NOT_STATED` | The Part's curated fields do not state this element (a timeframe with no cadence is the usual case). |
| `NOT_APPLICABLE` | `applicable_systems` and the entity's own registered scope, both quoted, have an empty intersection. "This work instruction does not mention the class" is not this status when the policy does. |
| `CONFLICTING` | Two located spans on overlapping system classes assign incompatible values to one slot: different cadence numbers, `shall` against `shall not`, or `ALL_OF` against `ANY_OF` on the same declared action. |
| `DISPUTED` | Reader B covers a different atom set, or the measure class is the open-example shape and a reader treats an illustration as mandatory. Both readings are stored. |
| `UNRESOLVED` | Anything else: open family, length stop, unlocated quote, appendix-only hit, truncated section, reader B abstains. |

`COVERED` is the narrowest status. `UNRESOLVED` is the default. `MISSING` is allowed only after the family is closed, so a retrieval miss cannot be narrated as an absence in the program. That is the distinction the baseline missed (23 `MISSING`, zero false `COVERED`) and the fix run inverted (zero `MISSING`, two false `COVERED`, 23 `UNRESOLVED`) (`DIAG` lines 16–20).

Traceability appendices are excluded by overlap: a section whose text reproduces the curated `verbatim_text` is not operator evidence. The fix run treated CIP-010 traceability tables as `COVERED` evidence (`DIAG` lines 111–113).

Slot collision for conflict uses the cadence regex and the `ALL_OF` / `ANY_OF` tag already in `obligations.py`. A prose claim of incompatibility, including the sentence "there is no incompatibility", is not a conflict.

### 2.6 How a recommendation and an explanation are produced

The recommendation template names only atoms the algebra left unsupported, the closest located span, and one target document. The model may phrase that template. Code drops the phrase if it instructs deletion of a system class the standard still lists, and the row then shows the unfilled template plus `UNRESOLVED` recommendation rather than a harmful edit.

The explanation shown to a person is the row: atom text with corpus page, operator span with section path and revision id, status, and the algebra reason (which atom, which rule). Chat paraphrase is allowed only as a gloss beside that row. The quote filter still strips words that are not in the row. The gloss cannot carry a status.

---

## 3. False-COVERED control

A false `COVERED` has to survive every gate below. Failing any one of them writes a weaker status. No gate is a prompt sentence.

1. **The model has no status token.** `JudgeResponse.status` (`seats.py` lines 33–37) is not an input to the algebra. A rationale that says "covered" is ignored.
2. **Conjunction.** Every mandatory atom needs its own located span. One MiniCheck-positive sentence cannot lift the element the way `__init__.py` lines 161–162 do today.
3. **The standard quote is code-owned.** Offsets come from the atom. The 69% `obligation_quote_located = false` path (`DIAG` line 48) cannot occur, because the model is not the quoter of the obligation.
4. **Full text or nothing.** A span from a section that was clipped cannot support `COVERED`. The Part 4.3 evidence failure clipped the work instruction (`DIAG` lines 103–104).
5. **Appendix exclusion.** Overlap with the curated requirement text disqualifies the span. The Part 1.4 evidence failure used traceability tables (`DIAG` lines 111–113).
6. **Closed family.** A deferral that was not followed, or a document that did not fit, blocks `COVERED` and `MISSING`.
7. **Applicability direction.** Wider operator scope does not block `COVERED` (grader rule, `GAP_BLIND_GRADE_20261210_grok.md` lines 59–63). Narrower scope blocks the atoms the standard includes and the program's `§1.3` excludes.
8. **Second located span.** Reader B, a different call and preferably the other seated family (Qwen4), must `locate()` a span for the same atoms. Abstention is `UNRESOLVED`. Disagreement is `DISPUTED`. Neither is `COVERED`.
9. **MiniCheck cannot promote.** It is not on this path. It also cannot demote a `COVERED` the algebra already granted: its false negatives are measured (`DIAG` line 186).
10. **Open-example measures cannot be satisfied by echoing an illustration, and cannot be failed for omitting one,** unless the cell contains a closed "all of the following" list (§2.2). When readers disagree, `DISPUTED`.
11. **Default `UNRESOLVED`.** Empty search, JSON failure, and length wipe stay `UNRESOLVED`. They are printed as `UNRESOLVED`, not as a finding that the program is silent (`GAP_BLIND_GRADE_20261210_deepseek.md` lines 439–440).

The structural claim: raising recall, adding candidates, or swapping the reader model cannot by itself create a `COVERED`. That is the property the four-part fix lacked. It raised `top_k` from 8 to 24 and `COVERED` count from 22 to 32, including two false ones (`DIAG` lines 16–20).

---

## 4. Evidence basis

| Choice | Basis |
|---|---|
| Curated text is the requirement source | **ESTABLISHED.** Corpus result, 255/255 `CURATED`. |
| Five element names stay | **ESTABLISHED.** Both grades scored them; they agree 64/65 (`DIAG` line 23). |
| Flat top-k section search misses governing sections | **ESTABLISHED.** `DIAG` §1 and DeepSeek grade lines 430–438. |
| "Any COVERED row wins" plus MiniCheck produced the false covers | **ESTABLISHED.** `DIAG` §2; code at `__init__.py` lines 107–163. |
| Length-wipe produced the 23 `UNRESOLVED` | **ESTABLISHED.** `DIAG` §1.3; `reading_transport.py` lines 421–423; `seats.py` line 285. |
| 69% of evidence rows quoted the wrong obligation text | **ESTABLISHED.** `DIAG` line 48. |
| Family of one standard fits; full corpus does not | **ESTABLISHED** as a size measurement (`DIAG` lines 135 and 169). That the right documents can be named without a model is **HYPOTHESIS** H1. |
| `document_scope` must not be a hard filter | **ESTABLISHED** for the Account Management header trap (`DIAG` lines 146–148). |
| Wider scope is not a miss | **ESTABLISHED** as the grader's rule (`GAP_BLIND_GRADE_20261210_grok.md` lines 59–63). |
| Closed "all of the following" list vs open example | **ESTABLISHED** that the two curated cells differ (json lines 5807 and 10465) and that graders split only on the open cell. **HYPOTHESIS** that this parse is the right rule for the rest of the corpus (H4). |
| Second reader blocks false `COVERED` without freezing the ledger on `UNRESOLVED` | **HYPOTHESIS** H3. Independence of two Qwen-family seats is not established. Failure-location work says a non-Qwen reader has not been run (`COMPLIANCE_FAILURE_LOCATION_20261209.md` lines 17 and 39–41). |
| MiniCheck is the wrong authority on this task | **ESTABLISHED** on the fix-run rows (`DIAG` §2 and line 186). |
| LettuceDetect / RAGTruth F1 transfers to CIP sufficiency | **Not used.** Different task (`APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 103–104). |
| LightRAG helps exact-span CIP coverage | **Not used.** No regulatory citation precision in the survey; LegalBench-RAG argues against wide almost-relevant context (arXiv:2408.10343, via `APPROACH_COMPLIANCE_HUNT_20261208.md` lines 67–75). |
| PageIndex replaces policy retrieval | **Not used.** T002 receipt: incumbent arm failed; PageIndex gold-page rate 0.4 on 15 standard questions; 7 of 15 answers cited nothing. Operator policies are already sectioned (`DIAG` lines 142–144). |
| Local 7–12B generators answer regulatory questions well | **ESTABLISHED as a negative.** RIRAG generation RePASs about 0.34–0.43 for those sizes against a shared-task winner near 0.97 (`APPROACH_COMPLIANCE_HUNT_20261208.md` lines 69–70). This design does not ask a small model to write the finding. |
| Schema-constrained extraction reaches upper-80s gap F1 | **Not used.** The neon note marks that figure unverified (`APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 109–111). |
| Harmful recommendations delete unrelated scope | **ESTABLISHED** on one graded example (`GAP_BLIND_GRADE_20261210_deepseek.md` lines 389–396). |
| Paper `COVERED` is not operating compliance | **ESTABLISHED** as the grade's own limit (`GAP_BLIND_GRADE_20261210_deepseek.md` lines 411–416). |
| Presence penalty 1.5 fights verbatim spans | **ESTABLISHED** as a seat setting (`COMPLIANCE_FAILURE_LOCATION_20261209.md` lines 17–19). Effect on this span call is **HYPOTHESIS** until H3. |
| Sequential two-reader fits 64 GB | **HYPOTHESIS.** Qwen3.6-35B-A3B is recorded at about 23 GB (`config/backends.yaml` lines 574–576). The design runs the readers one after the other so both need not be resident. Unmeasured. |

---

## 5. Cheapest decisive validations

These run on a **copy** of the read-only store (`/Users/chris/projects/portal-5/coding_task/scratch/gap_grade/gap_store_ro.db`) and on the already written gapfix JSON. No build, no threshold search, no prompt tuned to look good. If H1, H2, or H3 fails, the design stops or narrows before code.

**H1 — Family closure without a model.** For each of the 13 already graded Parts, assemble the family with the deterministic rules in §2.3 only. Pass: every document the two blind grades cite as governing is inside the family, and the family's character count fits under the 131072-token seat with a stated reserve (use the same bytes-per-token the transport already uses, and show the arithmetic). Fail: a cited work instruction is absent, or the only way to include it is a model search. This sinks "read the family" if the assembler cannot name the documents the grades already found. The three requirements are a sink test here, not a tuning set: the assembler has no weights to fit.

**H2 — Algebra replay of the two false covers.** Feed the gapfix evidence rows for CIP-004-7 R4 Part 4.3 evidence and CIP-010-4 R1 Part 1.4 evidence through the status function offline. Inputs are the stored quotes, `obligation_quote_located`, `truncated`, and a mechanical overlap check against the curated `verbatim_text`. Pass: neither row is `COVERED`. 4.3 is `PARTIAL` or `UNRESOLVED` (clipped work instruction, closed list item missing). 1.4 is `DISPUTED` or `UNRESOLVED`, not `COVERED` (appendix overlap, `obligation_quote_located` false on all five rows). Fail: the function still emits `COVERED`. That sinks the false-`COVERED` claim. No model call.

**H3 — Second reader abstention, six easy elements.** Pick six elements both graders marked `COVERED`, each tied to one document the grade quotes. One call per document to the seated Qwen3.6 reader and one to Qwen4, span schema only, temperature near 0, presence penalty 0, `think` off. Pass: `locate()` accepts a span for at least 5 of 6 from each model. Fail: either model abstains or quotes text that does not locate, on 2 or more of the 6. Then `COVERED` will not fire in production and the design narrows before build: deterministic containment (the atom's normalized text occurs in the document) may grant `COVERED` with one reader, and the second reader stays mandatory only when the span is not a containment. Do not respond to failure by lowering a score threshold. There is no score.

**H4 — Measure-class parse on the whole curated file, not the two famous cells.** Classify every `measure_text` in `nerc_cip_requirements_v1.json` as closed-list, open-example, or other, with the two string rules in §2.2. Pass: 4.3 is closed-list, 1.4 is open-example, and a 20-row sample drawn from standards **other than** CIP-004, CIP-007, and CIP-010 is judged by a person as the same class the parser emitted. Fail: the parser's "all of the following" rule mis-labels that sample. Then evidence atoms stay `DISPUTED` whenever a measure cell is present, until a better parse exists. `COVERED` on evidence is withheld. That is a narrower product, and it is acceptable.

**H5 — Only if H1 fails.** One operator procedure that H1 could not section, through the existing PageIndex arm, against the section tree. Pass: PageIndex's cited page contains the grade's deciding sentence and the section tree does not. Fail: keep the section tree and mark that document's elements `UNRESOLVED`. Do not index the 13 NERC PDFs again; T002 already showed that arm.

---

## 6. End-to-end evaluation of the objective

Element agreement on CIP-007-6 R2, CIP-004-7 R4, and CIP-010-4 R1 is a **canary**. It is reported. It is not the set on which prompts, family rules, or the measure parser are edited. H1–H3 may read those Parts because the failures are already public. A change motivated by a canary miss does not count as passing this evaluation.

**Freeze a new panel before any build.** From `document_scope` and the curated corpus, draw Parts so that every CIP standard present in the operator store contributes at least one Part, and so the panel includes, by construction, at least one cross-document duty, one closed-list measure, one open-example measure, one `NOT_STATED` timeframe, and one deferral to a work instruction. Exclude the three canary requirements from the draw. Seal the Part list and the deciding document ids before the family assembler is allowed to change.

**Two independent graders, the same method already used** (`GAP_BLIND_GRADE_20261210_grok.md` lines 18–76): curated text, full internal documents, five elements, quotes required. They grade the ledger, not a chat transcript. They do not see each other.

**Primary outcomes, in order:**

1. False `COVERED` count on the panel. Target: zero. A single false `COVERED` fails the evaluation.
2. Whether a grader would sign the recommendation: it names the missing atom, names a real document, and does not instruct deletion of a system class the standard still applies. Target: every non-covered row is signable or explicitly `UNRESOLVED` with the missing document named.
3. `UNRESOLVED` rate. Reported, not tuned. A design that is never `COVERED` fails usefulness even if false `COVERED` is zero. The sign-off in (2) plus H3 is what catches that.
4. Element agreement with the graders. Secondary. Disagreement on `DISPUTED` versus `PARTIAL` is recorded and is not a failure. Disagreement that is a false `COVERED` is outcome (1).

**Structural probes on a store copy, not on the canary text.** Plant, in a copy: a traceability appendix that repeats a requirement; a section clipped at 3000 characters with the deciding sentence after the clip; a closed-list measure whose work instruction omits one item; an open-example measure whose procedure documents the duty but not the illustration; a policy "and" against a procedure "one of the following"; a wider `§1.3` than the standard; a deferral to a document left out of the family; an actor written as the registered entity's name. Expected statuses: not `COVERED`, except the wider-scope case and the open-example case, which may be `COVERED` on the duty atom. These probes check the algebra. They are not a leaderboard.

**Usefulness, separately from agreement.** A compliance reader is given one sealed Part and the family text, and writes a gap memo by hand. They then receive the ledger row. Record whether they would change their memo, whether the row saved them from a false comfort, and whether the recommendation is pasteable into the named section. One Part from the sealed panel is enough for the first pass. The canary Part 4.3 evidence memo is reported beside it and is not used to edit the template.

**What is out of this evaluation.** Audit readiness of live evidence (tickets, review workbooks, baseline records). The row says document coverage. A later tier can attach those records. It cannot flip the row to `COVERED` by itself.

---

## 7. Assessment against these criteria

**Functional capability.** The ledger covers the eight decisions in §1 for NERC CIP document coverage: obligation shape, applicability direction, multi-document location, partial conjuncts, real slot conflicts, a status that can abstain, a constrained recommendation, and an explanation that is the row. It does not hunt logs, scan infrastructure, or replace a GRC suite. Those were the catalog's C3 candidates (`TRIAL_CATALOG_20261210.md` lines 307–311). They answer a different question. Integration is a new assembler and a new pure status function beside `candidates.py` and `_aggregate`, plus a smaller seat call. No new service, port, or index. Effort is smaller than adopting PageIndex, LightRAG, and CISO Assistant, and it is aimed at the failures already counted.

**Reliability.** `COVERED` has no path through a truncated prompt, an unlocated quote, an open family, or a single model label. `UNRESOLVED` is a completed answer when the family is open. Revalidation already tracks revision ids (`COMPLIANCE_GAP_ANALYSIS_20261210.RESULT.md` lines 32–35) and stays.

**Accuracy.** False `COVERED` is structurally the hardest status, which matches the cost ordering in the brief. False `MISSING` is also constrained: it requires a closed family. The residual accuracy risk is the measure parser (H4) and a second reader who agrees with a bad span (H3). Two readers who share a blind spot can still both quote an appendix if appendix exclusion is wrong; that exclusion is deterministic overlap, not a third model.

**Operating efficiency.** The current path searches and judges per element. CIP-007-6 R2 was 20 elements, 42 calls, 592 seconds in the catalog's pre-grade note (`TRIAL_CATALOG_20261210.md` lines 69–71). The design reads each governing document once per requirement and asks a short span question per element against a stable prefix. Whether oMLX reuses that prefix is unproven (`LANDSCAPE_DEEP_20261210_agy-neon.md` lines 259–261 names the prefix-cache constraint). Sequential readers double the span calls and do not double residency. PageIndex's measured 2767 seconds for 15 standard questions is the cost being avoided.

**Maintainability.** The status function is a pure function of spans and curated text. A standard revision is the existing curated diff (`curated_corpus` diff command, corpus result lines 101–104). The family graph is store data the corpus already has, not a second embedding index to rebuild. The risk to maintainability is a special case for every CIP wording quirk. H4 is how that is kept from spreading: a failed parse widens `DISPUTED`, it does not add a one-off branch for Part 4.3.

**Suitability for local models.** The model copies spans from one document. It does not emit a 24-row JSON object, choose a legal conclusion, or write the recommendation unconstrained. That matches the RIRAG observation that local generation is where regulatory scores fall (`APPROACH_COMPLIANCE_HUNT_20261208.md` lines 69–70) and the failure-location observation that Qwen3.6's oracle path was not a proven ceiling (`COMPLIANCE_FAILURE_LOCATION_20261209.md` lines 3–17). Output tokens stay far under 2400 because the schema is spans. `think` stays off for the span call so reasoning tokens cannot empty the answer (`reading_transport.py` lines 424–442). Qwen4 as reader B is a second call on a model already seated elsewhere, judged by H3, not a fleet change.

**Integration effort does not outweigh the six above.** A design that scored higher on "fits the current CLI" and still let one evidence row grant `COVERED` would be the fix run again.

---

## 8. Risks and what this design is least sure of

**Least sure.** The closed-list versus open-example rule is the judgement I would reverse first. It is the right reading of the two cells the graders split on. It is not yet shown across the other standards. H4 exists to kill it cheaply.

**Second-reader independence.** Both large seated general models are Qwen-family. A shared blind spot is possible. Failure-location work already says a non-Qwen grade of the reading task has not been run (`COMPLIANCE_FAILURE_LOCATION_20261209.md` lines 17 and 39–41). If H3 passes only because both models copy the same salient sentence, the gate is weaker than it looks. A non-Qwen seat (Granite or Gemma, already in the failure-location matrix) is the honest reader B if H3 looks too easy. That is an A/B, not a swap.

**Family size on the standards with many work instructions.** CIP-010's graded parts already touch policy, change management, controls testing, OT change, and software authenticity (`DIAG` §1.2). H1 measures the bytes. If the closed family does not fit, the design must stay at `UNRESOLVED` for the overflow. Silently dropping a work instruction recreates the retrieval miss.

**`DISPUTED` as a way to avoid judgement.** If most evidence elements land there, the assistant is honest and not yet useful. The evaluation's sign-off criterion (§6) is what says so. The response is not a new score threshold.

**Template recommendations can still be wrong in wording** after the deletion check. The row shows the atom either way. A professional who signs a bad phrase has the quotes in front of them; a professional who trusts a false `COVERED` does not.

**This session did not execute H1–H5.** The store counts in the diagnosis are taken from that document, not re-measured here. If a count there is wrong, the family design still stands or falls on H1's own query.

---

## Sources

Internal, read for this design:

- `docs/findings/DIAG_COMPLIANCE_GAP_20261210.md`
- `docs/findings/COMPLIANCE_CURATED_CORPUS_20261210.RESULT.md`
- `docs/findings/COMPLIANCE_GAP_ANALYSIS_20261210.RESULT.md`
- `docs/findings/GAP_BLIND_GRADE_20261210_grok.md`
- `docs/findings/GAP_BLIND_GRADE_20261210_deepseek.md`
- `docs/research/COMPLIANCE_FAILURE_LOCATION_20261209.md`
- `docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md` (compliance sections)
- `docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` (compliance sections)
- `docs/research/LANDSCAPE_DEEP_20261210_agy-neon.md` (compliance and retrieval additions, §3.3–3.4)
- `docs/research/LANDSCAPE_DEEP_20261210_flash.md` (no separate compliance redesign; §3 does not add one)
- `docs/research/LANDSCAPE_DEEP_20261210_deep-flash.md` (§4 compliance row: no newer OSCAL/NERC fact; keep)
- `docs/research/TRIAL_CATALOG_20261210.md` (compliance goals, T002, T010, T015, T029, T041, T056, T057, T084, direction map C1–C3)
- `~/AI_Output/review/trials/pageindex_ab/receipt.json`
- `portal/modules/compliance/core/gap_analysis/` (`candidates.py`, `elements.py`, `seats.py`, `__init__.py`)
- `portal/modules/compliance/core/obligations.py`, `reading_transport.py`, `document_scope.py`
- `portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json` (CIP-004-7 R4 Part 4.3; CIP-010-4 R1 Part 1.4)
- `config/compliance/gap_analysis.yaml`, `config/backends.yaml` (Qwen3.6 and Qwen4 seat rows)

External, via those notes (not re-fetched in this session):

- LegalBench-RAG, Pipitone and Houir Alami, arXiv:2408.10343, as quoted in `APPROACH_COMPLIANCE_HUNT_20261208.md` lines 67–68.
- RIRAG-2025 / ObliQA generation scores, as quoted in the same note lines 69–70.
- LettuceDetect RAGTruth F1, as quoted in `APPROACH_COMPLIANCE_HUNT_NEON_20261208.md` lines 103–104.
- PageIndex repository claim (MIT, vectorless tree), as recorded in `TRIAL_CATALOG_20261210.md` row T002. The live receipt supersedes that claim for this corpus.
