# Root cause audit · 12 December 2026

**Decision.** Keep the index repair and controlled comparison for simple field misses. Change what qualifies as evidence for document identity and coverage. Replace the heading heuristic as an exclusion rule and the sensor triple as a prerequisite. Defer a fixed ask budget until a missed decision can be attributed to the lack of a turn.

**Recurring cause.** A partial observation acquires more authority than it earned. A sampled family list can exclude a document, a silent extractor can erase its identity, and a field miss can end an investigation. Even positive evidence can be too weak. Matching deadlines do not establish matching duties, and method counts do not establish transcript contents. The common remedy is to narrow what each observation licenses. More context alone cannot explain Q27, and more reasoning turns cannot recover a key that the available operations never expose.

## Evidence and limits

Static review at `a5311ad2b`. Findings below separate observed records and source behavior from causal judgments and proposed comparisons. No live execution. Line references use these paths.

- **C** = `portal/modules/compliance/core/document_scope.py`, **R** = `portal/modules/compliance/core/requirement_reader.py`, **D** = `docs/findings/COMPLIANCE_FAILURE_DIAGNOSIS_20261211.md`.
- Under `/Users/chris/projects/portal-5/coding_task/scratch/compliance_bank/`, **L** = `runs/live_len.jsonl`, **G** = `runs/live_len_grade.jsonl`, **K** = `adjudication.jsonl`, **P** = `runs/live_scope.jsonl`. Read the nested result text and join by question identity. L predates retained extracts (D:3–13, R:237–245). P is separate corroboration, never a reconstruction of L.
- **E** = `portal/modules/security/core/investigator/evidence_splunk.py`, **S** = sibling `spl_guard.py`, **T** = `scripts/trials/sec_judgement_isolation.py` at **ebe5e7b9e** on the trial branch. **N** = `docs/findings/SEC_EVIDENCE_DIAGNOSIS_20261211.md`, **F** = `docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md`. Security measurements below come from these published receipt analyses.
- **A** = `docs/research/DECISION_SECURITY_ARCHITECTURE_20261211.md`, **B** = `/Users/chris/projects/portal-5/coding_task/generated/BRIEF_SEC_S2_COMPACT_ASK_20261212.md`. B:27–44 describes experiments. Neither proposal gets credit for a result in advance.

## Compliance

### Q29 · Appendix heading — symptom fix

**Observed.** L:29, G:29 and K:25 agree on the conclusion label alone. Of nine selected documents only the policy contributed passages. It lists mitigations. The omitted v11 plan §3.2 prohibits third-party assets, decisive for “if any.” Its only family mention at 17,737 names an older edition and points elsewhere. It is a useful discovery clue, weak authority for the answer (D:49–56).

**Later evidence.** P:29 selects 11 documents, retains a 135-character v11 §3.2 extract containing the prohibition and ends by applying “if any” to the ban. This is evidence of recovery on this instance. It neither isolates the regex as the only changed variable nor supplies a new independent grade. The two additional selections here measure documents for one question, distinct from documents gaining families across the corpus.

**Mechanism.** The 9,267 characters were a sample. C:44–49,83–112 takes a 9,000-character prefix and later matching sections in order, debiting 3,000 after appending whole sections. A section straddling the boundary cannot qualify for the extra read. Adding “appendix” still loses unrecognized headings and later matches after exhaustion. R:28–50 treats this open-ended sample as a closed family list except for a policy name exception. That exclusion is the deeper error.

**Replace** heading-based discovery of explicit references with a full-text pass of the existing family matcher (C:49–61) for candidate selection. Retain existing positive scope candidates. A mention permits reading, never proves applicability. This removes position dependence for recognized references only. Before building, inventory current revisions with family hits outside the sample, compare gained key documents against incidental references and extra extract cost, and count deciding documents with no literal hit separately. If those dominate, this proposal is inadequate. Require the actual §3.2 prohibition in the extract and rationale, with no loss on previously correct questions. The dispatch reports two gains among seven re-reads (`coding_task/generated/BRIEF_ROOT_CAUSE_AUDIT_ASTRA_20261212.md:7–9`), while the `e74ed31a4` merge message reports seven gains. Different stages may be counted. Reconcile revision-level before/after rows before using either as recall.

### Q24 · “Model limitation” — mislabelled as a complete explanation

**Observed.** The extractor did err. The plan was among 15, its 20,608 characters fit, and a normal stop after one completion token returned NONE despite the purpose and R4 mapping. Only the policy's 607 characters survived. Its obsolete OT title displaced the current LSPG title (L:24, G:24, K:24, D:27–32). P:24 repeats the plan miss. The dispatch's 1/43 is a reported denominator (`coding_task/generated/BRIEF_ROOT_CAUSE_AUDIT_ASTRA_20261212.md:10`), distinct from all extract calls (D:11).

**Mechanism.** R:15–18,224–228 asks for numbered passages bearing on the duty even when the question asks which document implements it. R:53–77 already has current titles and revision IDs. R:81–90,229–256 passes document identity only with surviving passages and treats NONE as complete. The reason for the token is unknown. The design explains why a reference list could become the sole identity evidence.

**Change** the existing extraction instruction for identity questions to include the document's own title and purpose or implementation mapping. Preserve selected current titles as candidate metadata in the answer, even for NONE. Require direct support before claiming implementation, otherwise abstain. Compare instruction alone and metadata alone against the same bank, including similarly titled non-implementers. Score exact revision, supporting quote and false identifications separately. A correct filename guess fails.

**Receipt caution.** P:24 also records a 114-character Pipeline timeout message as an extract from a different document with `complete=true`. R:81–90,233–248,262–270 explains how ordinary nonempty text can survive. Exclude that message from evidence. It cannot explain the earlier plan NONE in L:24.

### Q27 · “Model limitation” — mislabelled as a reason to stop

**Observed.** L:27 quotes both sides and infers equivalence. G:27 and K:27 reject COVERED. D:40–43 infers passage presence. P:27 independently preserves the 1,986-character extract including §§3.1.5 and 3.3.1. Identifying the control center elsewhere does not direct the notice to its operator.

| Required comparison (K:27, D:42–43) | Procedure (P:27) |
| --- | --- |
| Operator of identified primary control center | Operator of site |
| Identification and R2 completion date | Applicability changes and assessment date |
| Qualifying center outside owner control, clock from R2 completion | Site applicability change outside LSPG control, clock from third-party assessment |

**Mechanism and change.** This is a real reasoning error over available words. R:20–25 requires quotes but asks what is missing only after choosing a non-COVERED conclusion. R:250–270 accepts the answer directly. Replace that asymmetric instruction with a requirement to demonstrate each material condition against operative text before claiming coverage, explicitly identifying unsupported equivalences. Keep one answer call. Compare identical preserved inputs on both genuine paraphrases and near matches, checking false gaps alongside false coverage. If the same error persists, the model explanation gains weight. No receipt isolates prompt causality.

This uses the identifier lookup idea in `docs/research/DESIGN_COMPLIANCE_ASSISTANT_20261210_codex.md:19–21` and the distinction between mention and satisfaction in `docs/research/CHALLENGE_COMPLIANCE_20261210_deepseek-flash.md:43–47`. A larger prompt is an uncontrolled alternative given the family sizes in `docs/research/CHALLENGE_COMPLIANCE_20261210_agy.md:15`. [Liu et al.](https://aclanthology.org/2024.tacl-1.9/) found position sensitivity in retrieval tasks. That motivates varying position in a comparison, without diagnosing this model.

## Security

### Index placement · 69d26459f — root cause

**Keep.** T:391–399 used a quoted base then a piped search for transfer and DNS. N:144–152 records the submitted index on the later filter and the contrasting seven transfer rows. [Splunk's index documentation](https://help.splunk.com/?resourceId=Splunk_Indexer_Setupmultipleindexes) explains why an unspecified index depends on defaults. S:137–156,241–248 masks quotes and skips the apparently blank first segment. Search itself is generating (S:44–62), so the former exception missed it (E:857–863 at `69d26459f^1`). E:919–937,1196–1225 now places the restriction up front for that shape, independent of search vocabulary. Verify actual submitted base scope and matching row identities against equivalent single-stage reads for both classes. This repairs query construction only.

### Typed zeros and raw control · a5311ad2b — root cause for a simple filter miss

**Keep the comparison, narrow the interpretation.** N:125–142 reports zero on the destination field versus four raw-term timing groups totaling 3,314 events. Vigil separately saw raw hits, then treated a filtered zero as benign evidence (N:171–182). E:1670–1703,1718–1727,1740–1766 separates failed reads, checks source presence and compares eligible equalities within the time bounds. This changes the observation behind a zero. It cannot establish benign activity (A:47–49).

**Boundary.** A positive raw count establishes a discrepancy. The value might occur in another role. E:404–405,421–433,496–506,517–538 gathers positive equalities including host, joins exact values as raw terms and can discard downstream semantics. An inequality like Vigil's final exclusion need not supply any exact term. With none, E:1740–1744 can return NO_ROWS without a control. A:255–268 therefore overstates general coverage. Restrict absence claims to the executed predicate. Use the existing uncertain/error path for unsupported comparisons. Before widening, compare actual emitted controls for simple, disjunctive and computed filters against known matching events, retaining role, scope and incomplete status.

### Sensor triple — symptom fix

**Observed.** The designs failed at different stages. The bounded casefile never got the address, Vigil got an address but used endpoint identity on sensor data, and the judge stopped at a peer census (N:91–104,167–192). T:513–557 confirms that stopping point. Q045 carries host and source with the IP as query target. Q048.001 carries addresses and source but no host in its grouping (T:526–528, N:187–188). Requiring all three in one projected row can lose both routes. B:28–36 does not explicitly preserve sensor host in the projection.

**Replace** the terminal peer count with a source-specific read using the already bound query key and returned source, retaining the parent query ID. Use host only when needed to disambiguate. Do this before projection. For timing, first establish destination reachability. T:384–388 coalesces several fields, T:452–462 ranks only emitted destinations, and N:190,225 reports the relevant address absent. Raising the cap cannot recover a missing candidate. An internal client key alone cannot establish common destination across clients.

**Before building**, trace parent key, sensor, role and destination through the existing rows, including truncated Q045. Compare with reference results 89, 179 and 237 (N:156–165) and repeat on held-out and ordinary leads. Require source-linked transcript evidence under appropriate redaction, directory and file evidence, and per-client times for the same destination. Method counts cannot prove F4's argument values, filenames alone cannot establish F5's directory, and the last measured stop is 04:30:56.647Z (F:100–101,108, N:119–142). Score partial facts honestly. If destination discovery fails, fix the summary's field choice first using observed source fields.

### Up to three asks — symptom fix

**Defer the number.** The missing capability is choosing a discriminating read when the evidence leaves alternatives open. The reference already opened FTP in session 2 and repeated timing in results 208 and 237 (N:158–165). Three sessions do not measure three necessary requests. A:245–253,453–460 calls the number both measured and hypothetical. B:37–40 specifies a batch of up to three before rejudging. A batch cannot condition request two on result one. Pack-only validation also cannot name a missing destination directly.

**Smallest change.** Keep typed execution. Use the existing judgment's unresolved alternative to select one supported read whose outcomes distinguish the explanations. If no such key survives, report the missing input. Omit asks where deterministic reads settle the question. Before adding turns, compare identical compact packs with zero asks, one, then additional requests only for documented residual misses. Record incremental grounded facts, corrected and newly wrong verdicts, refusals, tokens and elapsed time on attack, quiet and held-out leads. Uncited rows (N:13–19) are not independently proven dispensable.

This separates first identity discovery from discrimination as argued in `docs/research/CHALLENGE_SECURITY_20261210_grok.md:21` and `docs/research/DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md:20–26`. Preserve row-backed relationships (`docs/research/DESIGN_SECURITY_ANALYST_20261210_codex.md:10–11`) and check omissions before trusting a census (`docs/research/CHALLENGE_SECURITY_20261210_glm.md:45`).
