# Blind grade — CIP gap reports of 2026-12-10 (seat grok)

Independent grade of the three live reports in
`/Users/chris/projects/portal-5/coding_task/scratch/gap_grade/`:
`gap-CIP-007-6-R2`, `gap-CIP-004-7-R4`, and `gap-CIP-010-4-R1`
(JSON is the record; the Markdown is the same grade rendered).
Judge recorded in each file: `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k`.
Verifier: `bespoke-minicheck`. Generated 2026-12-10T16:40:25Z, 16:49:19Z, and 16:55:31Z.
This seat did not open another grader's output and did not write to the store or the reports.

The brief's opening tally (CIP-007 19/34/5, CIP-004 8/19/7, CIP-010 35/23/11) is not the
element tally in these files. The JSON summaries are the tally graded here:
CIP-007-6 R2, 20 elements (7 COVERED, 7 PARTIAL, 5 MISSING, 1 NOT_STATED);
CIP-004-7 R4, 15 elements (3 COVERED, 4 PARTIAL, 7 MISSING, 1 NOT_STATED);
CIP-010-4 R1, 30 elements (12 COVERED, 3 PARTIAL, 11 MISSING, 2 NOT_STATED, 2 UNRESOLVED).
Status of the CIP-010 report is `partial` because two judge calls returned no JSON object.

## How a status was decided

Requirement text is the curated row in
`portal/modules/compliance/data/curated/nerc_cip_requirements_v1.json`:
`applicable_systems`, `verbatim_text`, and `measure_text`, each row citing
`source_pdf` and `pages`. Parent R text is the same file.

| Part | PDF | Pages |
|---|---|---|
| CIP-007-6 R2 Parts 2.1–2.4 | cip-007-6.pdf (`source_sha256` prefix `5b7820e75846`) | 2.1 p.9; 2.2 p.10; 2.3 p.11; 2.4 p.12. Measures column p.9 |
| CIP-004-7 R4 Parts 4.1–4.3 | cip-004-7.pdf (`aee6d5262bd4`) | 4.1 p.11; 4.2 pp.11–12; 4.3 p.12. Measures p.11 |
| CIP-010-4 R1 Parts 1.1–1.6 | cip-010-4.pdf (`2d2be70f9732`) | 1.1 p.6; 1.2 pp.6–7; 1.3 p.7; 1.4 p.7; 1.5 pp.7–8; 1.6 pp.8–9. Measures p.6 |

Each parent requirement says the Responsible Entity implements one or more documented
processes that collectively include the applicable parts (CIP-007-6 R2, CIP-004-7 R4,
CIP-010-4 R1 `verbatim_text`). Coverage is collective. A duty stated in the CIP Cyber
Security Policy or in the program procedure counts. A scope sentence in an unrelated
program does not create a gap, and a wider scope (Low Impact, or PCA where the part
does not name PCA) does not erase a duty the program already applies to the required systems.

Policy text is `document_texts.full_text` in the read-only store copy
`gap_store_ro.db` (165 MB, SQLite 3.x, 239 documents, 231 full texts). This sqlite
build returns error 14 on `sqlite3 -readonly` and on `file:…?mode=ro` because the
file mode is `0444`. The grade used `cp` to `/tmp/gap_store_ro.db` and read that copy.
The original file was not modified. Operator documents used for the deciding quotes
are jurisdiction `internal`, in particular:

- CIP Cyber Security Policy V13 (policy, 59,176 chars)
- LSPG Security Patch Management Procedure V11 and Work Instruction v7
- LSPG Access Management Procedure v10, Electronic and Physical Access Review Work Instruction v11, Account Management Procedure v6
- LSPG Change Management Procedure V7, Security Controls Testing v6, Software Authenticity and Integrity Verification Procedure v7

The five element names are built in `portal/modules/compliance/core/gap_analysis/elements.py`
lines 113–126: applicability is applicable systems plus atom conditions and exceptions,
actor is the majority atom actor, action is `verbatim_text`, timeframe is the atom
cadence (or a model extract when the atoms are empty), evidence is `measure_text` plus
atom evidence expectations. The report then judges only the top 8 retrieved sections
(`candidates.py` lines 27–40; these runs used `top_k` 8). An unlocated policy quote is
forced to PARTIAL and stored empty (`gap_analysis/__init__.py` lines 99–105). The
element becomes COVERED only when some evidence row stays COVERED after that downgrade;
otherwise any evidence row yields PARTIAL, and no evidence row yields MISSING
(`__init__.py` lines 155–163). The judge prompt treats a wider set of systems as not
COVERED (`seats.py` lines 33–44). Those three mechanisms produced the over-calls below.
This grade keeps the five elements and the verbatim-quote rule, and it does not keep
the top-8-only status, the unlocated-quote downgrade, or the rule that a wider scope
is a conflict. No code was changed.

Status used here: COVERED when the operator documents state the element; PARTIAL when
they state it and omit a detail the element text requires; MISSING when the internal
corpus was searched and the element is absent; NOT_STATED when the Part states no such
element. Measures that say "an example of evidence may include, but is not limited to"
are examples. A program that requires a record of that kind is COVERED. Actor
"Each Responsible Entity" is COVERED when the policy binds LSPG, which the applicability
sections name as the four registered entities (Cross Texas Transmission, LLC; Silver Run
Electric, LLC; LS Power Grid California, LLC; LS Power Grid New York Corporation I).

Over-call means the report's status is more severe than the source (a duty the documents
already state, graded PARTIAL, MISSING, or left UNRESOLVED). Under-call means the report
credits coverage the source does not support. None of the 65 disagreements is an under-call.

## Totals

| Report | Elements | Agree | Over-calls | Under-calls | Unjudged | Agreement |
|---|---:|---:|---:|---:|---:|---:|
| CIP-007-6 R2 | 20 | 8 | 12 | 0 | 0 | 40.0% (8/20) |
| CIP-004-7 R4 | 15 | 5 | 10 | 0 | 0 | 33.3% (5/15) |
| CIP-010-4 R1 | 30 | 14 | 14 | 0 | 2 | 46.7% (14/30) |
| All three | 65 | 27 | 36 | 0 | 2 | 41.5% (27/65) |

This seat's statuses:

| Report | COVERED | PARTIAL | MISSING | NOT_STATED |
|---|---:|---:|---:|---:|
| CIP-007-6 R2 | 19 | 0 | 0 | 1 |
| CIP-004-7 R4 | 14 | 1 | 0 | 1 |
| CIP-010-4 R1 | 27 | 1 | 0 | 2 |

The two UNRESOLVED rows are CIP-010-4 R1 Part 1.2 applicability (source: COVERED) and
Part 1.4 evidence (source: PARTIAL). They are disagreements and are not counted as
over-calls or under-calls, because the judge returned no status.

## CIP-007-6 R2

| Part | Element | Report | This seat | Agree | Call | Deciding policy sentence |
|---|---|---|---|---|---|---|
| 2.1 | applicability | PARTIAL | COVERED | no | over-call | Patch procedure 1.3: scope is High and Medium Impact BCS and associated CIP Cyber Assets, networking devices at ESP access points, EACMS, PACS, and PCAs within ESPs. Policy 1.3 lists the same High and Medium set with EACMS, PACS, and PCAs. |
| 2.1 | actor | PARTIAL | COVERED | no | over-call | Policy 3.4.2.1: "LSPG shall document and implement a patch management process." Procedure 1.4 assigns OT Security Operations, Field Operations, EMS Support, and OT Security & Compliance. |
| 2.1 | action | COVERED | COVERED | yes | — | Policy 3.4.2.1 states track, evaluate, and install, and "the identification of a source or sources that LSPG tracks … for applicable Cyber Assets that are updateable and for which a patching source exists (Part 2.1)." Procedure 3.1.2: "LSPG has identified and is tracking source(s)." |
| 2.1 | timeframe | NOT_STATED | NOT_STATED | yes | — | Part 2.1 verbatim states no cadence, deadline, or trigger. The 35-day period belongs to Parts 2.2 and 2.3. |
| 2.1 | evidence | PARTIAL | COVERED | no | over-call | Procedure 3.2.3.1: "The inventory of source locations, for each application in CIP environments, shall be maintained in the applicable patch evaluation workbook." The measure's "whether on an individual BES Cyber System or Cyber Asset basis" allows either basis. |
| 2.2 | applicability | MISSING | COVERED | no | over-call | The same procedure 1.3 scope covers the procedure that contains the 35-day evaluation (3.3). |
| 2.2 | actor | PARTIAL | COVERED | no | over-call | Procedure 3.3.1: "SMEs in conjunction with Foxguard, shall review all approved sources." The Responsible Entity is LSPG, named in 1.2. |
| 2.2 | action | COVERED | COVERED | yes | — | Procedure 3.3.2: "All patches found which have been released since the last evaluation, shall be evaluated for applicability." Policy 3.4.2 restates Part 2.2. |
| 2.2 | timeframe | MISSING | COVERED | no | over-call | Procedure 3.3.1: "At least once every thirty-five (35) calendar days." Policy 3.4.2: "At least once every 35 calendar days." The report marks the action COVERED on that policy sentence and the timeframe MISSING. |
| 2.2 | evidence | PARTIAL | COVERED | no | over-call | Procedure 3.3.4 requires the discovery data in the patch evaluation workbook (review date, release date, applicable flag). 3.8.1.2 requires reports of patches discovered and evaluated with date of release and date of initial evaluation. |
| 2.3 | applicability | PARTIAL | COVERED | no | over-call | Patch procedure 1.3, quoted above. The report graded Personnel Risk Assessment, Recovery Plans, Exceptional Circumstances, Physical Security, and Access Management scope sections. Those are other programs. |
| 2.3 | actor | COVERED | COVERED | yes | — | Policy 3.4.2: "LSPG shall." The report's grounded quote is BES Cyber Asset Reuse and Disposal, "Responsible for performing the processes outlined in this procedure," which is a different procedure. The status matches the policy. |
| 2.3 | action | COVERED | COVERED | yes | — | Procedure 3.5.1: within 35 calendar days, one of RFC installation, a dated mitigation plan, or revision of an existing plan. 3.6.2: plans include planned actions or mitigating controls and a timeframe. Policy 3.4.2 uses "and" between the three options; 3.5.1 uses "one of the following," which matches the requirement's "or." |
| 2.3 | timeframe | MISSING | COVERED | no | over-call | The same 3.5.1 and policy sentence: "Within 35 calendar days of the evaluation completion." |
| 2.3 | evidence | COVERED | COVERED | yes | — | 3.5.1 requires the RFC or the dated plan, and the note under 3.5 says mitigation plans are stored in the Change Management Solution. That is the measure's installation record or dated plan. |
| 2.4 | applicability | COVERED | COVERED | yes | — | Policy 1.3 states the High and Medium set with EACMS, PACS, and PCAs. The exception concatenated into this element's text is in policy 3.4.2: an extension approved by the CIP Senior Manager or designee. |
| 2.4 | actor | MISSING | COVERED | no | over-call | Policy 3.4.2: "LSPG shall implement the plan within the timeframe specified in the plan." |
| 2.4 | action | COVERED | COVERED | yes | — | That sentence, plus "unless a revision to the plan or an extension to the timeframe specified is approved by the CIP Senior Manager (or Designee)." |
| 2.4 | timeframe | PARTIAL | COVERED | no | over-call | The same sentence states "within the timeframe specified in the plan." Procedure 3.6.4 reviews whether the plan "is on schedule to be completed by the assigned mitigation date." |
| 2.4 | evidence | MISSING | COVERED | no | over-call | Work instruction 1.4.1.6: "Submits, updates, completes, and closes mitigation plans as required." 1.4.1.9: "Provides and reviews reports, as part compliance evidence, stored as part of the RFC." The measure's example is "records of implementation of mitigations." |

## CIP-004-7 R4

| Part | Element | Report | This seat | Agree | Call | Deciding policy sentence |
|---|---|---|---|---|---|---|
| 4.1 | applicability | COVERED | COVERED | yes | — | Access Management 1.3: High Impact BCS and Medium Impact BCS with External Routable Connectivity and their associated EACMS and PACS (the procedure also names PCA and BCSI). The report's grounded quote is the Personnel Risk Assessment scope, which lists the required set. |
| 4.1 | actor | MISSING | COVERED | no | over-call | Policy 3.1.4.1: "LSPG shall document and implement an access management program." Procedure 3.1.4: the direct manager determines need from job responsibilities; OT Security Management gives final approval. |
| 4.1 | action | PARTIAL | COVERED | no | over-call | Policy 3.1.4.1: authorize "electronic access, unescorted physical access into a Physical Security Perimeter (PSP), … except for CIP Exceptional Circumstances." Procedure 3.1 states the exceptional-circumstance path and sections 3.2–3.3 provision physical and electronic access after that approval. |
| 4.1 | timeframe | NOT_STATED | NOT_STATED | yes | — | Part 4.1 verbatim states no cadence. Quarterly and 15-month periods are Parts 4.2 and 4.3. |
| 4.1 | evidence | PARTIAL | COVERED | no | over-call | Procedure 3.1.1: "An LSPG employee creates an AR in the Change Management Solution." The measure's example is dated documentation of the authorization process. The procedure is that process, and the AR is the per-person record. |
| 4.2 | applicability | MISSING | COVERED | no | over-call | Access Review work instruction 3.2.2.1 lists "High Impact BES Cyber Systems and their associated: 1. EACMS; and 2. PACS" and "Medium Impact BES Cyber Systems with External Routable Connectivity and their associated: 1. EACMS; and 2. PACS." |
| 4.2 | actor | MISSING | COVERED | no | over-call | Work instruction 3.1.1: "LSPG shall conduct reviews of individuals with active electronic access, unescorted physical access, and associated authorization records." |
| 4.2 | action | COVERED | COVERED | yes | — | Access Management 3.8.1.1: "The OT Security & Compliance team facilitates quarterly reviews of authorization records for individuals with active electronic access and/or unescorted physical access." |
| 4.2 | timeframe | MISSING | COVERED | no | over-call | Policy 3.1.4.2: "at least each calendar quarter." The report's COVERED action quote already says "quarterly reviews." |
| 4.2 | evidence | PARTIAL | COVERED | no | over-call | Work instruction steps 3 and 4: compile a system-generated list of authorization records from the change management solution and of active users, then "Verify all active users have authorization records." Evidence retained includes manager access review sheets and source access reports. The report graded the vendor remote-access procedure. |
| 4.3 | applicability | MISSING | COVERED | no | over-call | The same work instruction 3.2.2.1 list. Account Management 3.6.2 points the 15-month account review at that work instruction. |
| 4.3 | actor | MISSING | COVERED | no | over-call | Account Management 3.6.1 assigns the review to "the OT Security & Compliance team." Policy 3.1.4.3: "LSPG shall require" the verification. |
| 4.3 | action | COVERED | COVERED | yes | — | Account Management 3.6.1: review of "all user accounts, user account groups, and user role categories and their associated privileges to ensure they are correct and still necessary." |
| 4.3 | timeframe | MISSING | COVERED | no | over-call | The same sentence opens "At least once every 15 calendar months." Policy 3.1.4.3 uses the same period. The report marks the action COVERED on this sentence and the timeframe MISSING. |
| 4.3 | evidence | PARTIAL | PARTIAL | yes | — | The work instruction requires a listing of accounts and security groups, an emailed list of users and privileges, and dated manager approval in the compliance tracking tool. It does not require a summary description of the privileges of each group or role, which is one of the four items in the measure's example ("documentation of the review that includes all of the following"). |

## CIP-010-4 R1

| Part | Element | Report | This seat | Agree | Call | Deciding policy sentence |
|---|---|---|---|---|---|---|
| 1.1 | applicability | PARTIAL | COVERED | no | over-call | Change Management 1.3 and Security Controls Testing 1.3: High Impact BES Cyber Systems and associated EACMS, PACS, and PCAs, and Medium Impact BES Cyber Systems and associated EACMS, PACS, and PCAs. |
| 1.1 | actor | MISSING | COVERED | no | over-call | Policy 3.7.1.1: "LSPG shall develop, document, and implement a configuration change management process." |
| 1.1 | action | COVERED | COVERED | yes | — | Security Controls Testing 3.3.2: develop a baseline, individually or by group, including operating system or firmware, commercially available or open-source application software, custom software, logical network accessible ports, and security patches applied. Policy 3.7.1 lists the same five items as Parts 1.1.1–1.1.5. |
| 1.1 | timeframe | NOT_STATED | NOT_STATED | yes | — | Part 1.1 verbatim states no period. The 30-day period is Part 1.3. |
| 1.1 | evidence | MISSING | COVERED | no | over-call | Security Controls Testing 3.3.5: "Document the baseline configuration for all in-scope CIP Cyber Assets in a designated baseline system of record prior to the installation in the production environment." The measure allows a spreadsheet or a record in an asset management system. |
| 1.2 | applicability | UNRESOLVED | COVERED | no | unjudged | Change Management 1.3, quoted under 1.1. The judge error is "ValueError: the response contains no JSON object." |
| 1.2 | actor | MISSING | COVERED | no | over-call | Security Controls Testing 3.6.1: the SME creates the RFC; "RFC approval is required prior to implementing any changes that result in a deviation from the existing baseline configuration." Policy 3.7.1 binds LSPG. |
| 1.2 | action | COVERED | COVERED | yes | — | That 3.6.1 sentence. The report's grounded quote is only the emergency path in Change Management ("documents the RFC as an emergency"). The general rule is 3.6.1. |
| 1.2 | timeframe | NOT_STATED | NOT_STATED | yes | — | Part 1.2 verbatim states no period. "Prior to implementing" is a sequencing rule of the action, and the report correctly left timeframe empty. |
| 1.2 | evidence | COVERED | COVERED | yes | — | Change Management 3.8.1: "Records of all approved changes are kept in the Change Management Solution including any which may impact CIP baselines." The element's text appends the atom field "documented evidence" after the measure; the measure itself is the change-request example. |
| 1.3 | applicability | PARTIAL | COVERED | no | over-call | Change Management 1.3, same High and Medium list with EACMS, PACS, and PCAs. |
| 1.3 | actor | MISSING | COVERED | no | over-call | Policy 3.7.1 binds LSPG to the process that includes the 30-day update. Security Controls Testing 3.6.2 is the step. |
| 1.3 | action | COVERED | COVERED | yes | — | Security Controls Testing 3.6.2: "update the baseline configuration in the designated baseline system of record as necessary within 30 calendar days of the completion of the change." |
| 1.3 | timeframe | MISSING | COVERED | no | over-call | The same sentence states "within 30 calendar days." Policy 3.7.1: "Update the baseline configuration within 30 calendar days of completing the change (Part 1.3)." The report marks the action COVERED on the procedure sentence and the timeframe MISSING. |
| 1.3 | evidence | COVERED | COVERED | yes | — | 3.6.2 places the updated baseline in the system of record within 30 days of completion. That is the measure's "updated baseline documentation with a date that is within 30 calendar days." |
| 1.4 | applicability | MISSING | COVERED | no | over-call | Security Controls Testing 1.3 states the High and Medium set with EACMS, PACS, and PCAs, and 3.10 is the control-testing section of that procedure. |
| 1.4 | actor | MISSING | COVERED | no | over-call | Security Controls Testing 3.10.5: "The SME identifies the applicable CIP-005 and CIP-007 security controls." Policy 3.7.1 binds LSPG. |
| 1.4 | action | COVERED | COVERED | yes | — | Policy 3.7.1: prior to the change, determine CIP-005 and CIP-007 controls that could be impacted; following the change, verify they are not adversely affected; document the results. Procedure 3.10.5–3.10.7 and 3.10.9 are the same three steps. |
| 1.4 | timeframe | COVERED | COVERED | yes | — | Policy 3.7.1: "Prior to the change, determine required cyber security controls." The report's located quote is the traceability appendix of Change Management ("1.4.1. Prior to the change…"), which copies the standard. The body sentence is the one above. |
| 1.4 | evidence | UNRESOLVED | PARTIAL | no | unjudged | 3.10.9: "Attach to the RFC all evidence documentation, which may include but is not limited to" a Security Event Monitoring Report, a Security Controls Monitoring Report, and a Device Baseline Configuration Comparison Report. The measure's example is "a list of cyber security controls verified or tested along with the dated test results." The attachment is optional ("may include") and the dated list is not required. The judge error is "ValueError: the response contains no JSON object." |
| 1.5 | applicability | COVERED | COVERED | yes | — | Curated `applicable_systems` for Part 1.5 is only "High Impact BES Cyber Systems." Policy 3.7.1 limits the test to "High impact BES Cyber Systems only." |
| 1.5 | actor | MISSING | COVERED | no | over-call | Policy 3.7.1 binds LSPG to that High Impact test. |
| 1.5 | action | PARTIAL | COVERED | no | over-call | Policy 3.7.1: where technically feasible, before production, test in a test environment or in production in a manner that minimizes adverse effects and models the baseline, "to ensure that required cyber security controls in CIP-005 and CIP-007 are not adversely affected," and document results and test-versus-production differences. The High Impact limit matches Part 1.5's applicable systems. |
| 1.5 | timeframe | COVERED | COVERED | yes | — | The same policy sentence: "prior to implementing any change in the production environment." The report's located quote is again a traceability line ("R1 Part 1.5.1 Prior to implementing any change…"). |
| 1.5 | evidence | COVERED | COVERED | yes | — | Security Controls Testing 3.11.5: differences between the test environment and the production environment "must be documented, including a description of the measures used to account for any differences." Policy 3.7.1 requires documenting the test results and those differences. The measure is an example ("may include, but is not limited to"). |
| 1.6 | applicability | MISSING | COVERED | no | over-call | Software Authenticity procedure 1.3.1.1–1.3.1.2: High Impact BCS and associated PCA, EACMS, and PACS, and Medium Impact BCS and associated PCA, EACMS, and PACS. The required set is High and Medium BCS with EACMS and PACS. PCA is additional. The contract note in `applicable_systems` limits what the part does not require; the procedure's silence on procurement terms leaves the duty in place. |
| 1.6 | actor | MISSING | COVERED | no | over-call | Procedure 3.1.1: "LSPG will verify the identity of the software source, and verify the integrity of the software obtained from the software source." |
| 1.6 | action | COVERED | COVERED | yes | — | 3.1.1 opens "Prior to a change that deviates from the existing baseline configuration" and applies "when a method [to] do so is available to LSPG from the software source." 3.1.2 names operating system or firmware (1.1.1), commercially available or open-source software (1.1.2), and security patches (1.1.5). |
| 1.6 | timeframe | MISSING | COVERED | no | over-call | 3.1.1 starts with "Prior to a change." The report marks that action COVERED and this timeframe MISSING. The timeframe element text is that lead-in. |
| 1.6 | evidence | COVERED | COVERED | yes | — | 3.1.5: a software verification form in the Change Management Solution "to document the identity and integrity verification methods used or to document that a method for verification does not exist." 3.1.3 covers automated repository settings and manual MD5 comparison. That matches the measure's change-request record or automatic mechanism. |

## Quote verification

101 evidence rows.

Located policy quotes. 75 rows store a non-empty `policy_quote`. All 75 locate, typography-folded the way `portal.modules.compliance.core.gap_analysis.seats.locate` folds, in the full text of the cited document revision. 74 of 75 also locate inside the cited section's `char_start`–`char_end`.

The one section-boundary miss is CIP-010-4 R1 Part 1.5 evidence, LSPG Security Controls Testing, section path `3.11` "Identification of Security Controls Test Environment" (chars 24009–24313). The quote begins "3.11.5 Any differences between the test environment and the production environment must be documented…" and is in the document at the next span, path `3.11.2` (chars 24313–25659). The words are verbatim in the policy. The named section span does not contain them.

Empty policy quotes. 26 rows have `policy_quote` empty and verifier mode `quote_not_located` (CIP-007: 12, CIP-004: 5, CIP-010: 9). The report therefore does not cite a located quote for those rows. `verifier.detail` holds up to 300 characters of what the judge offered, often with an ellipsis. As a single string, 25 of those 26 details do not locate. Split on the ellipsis, or cut to the first 60 characters where the stored detail is truncated mid-sentence, the underlying words do locate in the cited document, with one join to treat separately:

- CIP-007-6 R2 Part 2.1 evidence, Security Patch Management Work Instruction. The stored detail is "3.1.2 Access the authorized patch source." That string is not contiguous. The document has heading 3.1.2 "Foxguard performs patch discovery" and step 3.1.2.1 "Access the authorized patch source." The step is verbatim. The joined citation is not.

No stored policy quote was found to be absent from the cited document. The failures are locate failures: ellipsis, a 300-character cut, a heading joined to a child step, and the 3.11 / 3.11.5 span boundary. Several of those unlocated details are the sentences this grade uses (procedure 3.3.1 on the 35-day evaluation, policy 3.7.1 on the Part 1.5 test, Account Management's neighbor sentences). The downgrade in `__init__.py` lines 99–105 turned those into PARTIAL or, when every candidate downgraded, into MISSING.

Obligation quotes. Where the element text is a single curated field, the obligation quote locates in that field. Three constructions are not one contiguous span of the PDF text:

- Applicability for CIP-007-6 R2 Part 2.4 joins `applicable_systems` to the atom exception "unless a revision to the plan or an extension to the timeframe specified in Part 2.3 is approved by the CIP Senior Manager or delegate." Each piece is in the curated row (systems in `applicable_systems`, exception in the Part 2.4 verbatim). The join is `elements.py` lines 113–126.
- Applicability for CIP-004-7 R4 Part 4.1 joins the systems to the atom exception "except for CIP Exceptional Circumstances: 4.1.1." Both pieces are in the curated Part 4.1 text. The atom stores a truncated exception (`exceptions_json` ends at "4.1.1.").
- Evidence for CIP-010-4 R1 Part 1.2, and the element text for Part 1.4 evidence, append the atom `evidence_expectation` "documented evidence" after the measure. The measure locates in `measure_text`. "documented evidence" is the atom field, not a further sentence of the measure. Both Part 1.2 evidence quotes in the report are that joined string, so they do not locate as one span in the curated measure.

## Recommendation verdicts

The brief asks for a verdict on every PARTIAL or MISSING recommendation: correct, specific, and grounded in the requirement's wording. UNRESOLVED rows have no recommendation.

A recommendation is incorrect when it tells the operator to add a sentence the governing document already contains, or when it tells the operator to change a document that is not the program for that part, or when the change would depart from the requirement.

CIP-007-6 R2. All twelve recommendations are incorrect.

- 2.1 applicability, 2.2 applicability: the patch procedure 1.3 and policy 1.3 already name High and Medium BES Cyber Systems and associated EACMS, PACS, and PCA.
- 2.1 actor, 2.2 actor, 2.4 actor: the recommendation demands the token "Responsible Entity" or a fresh assignment to employees and contractors. Policy 3.4.2 already binds LSPG, and procedure 1.4 already names the roles. Part 2.2's recommendation also says a group such as SMEs cannot be the actor. Procedure 3.3.1 assigns the evaluation to those SMEs acting for LSPG, which is what "one or more documented process(es)" allows.
- 2.1 evidence: 3.2.3.1 already requires the source inventory in the patch evaluation workbook.
- 2.2 timeframe, 2.3 timeframe: policy 3.4.2 and procedure 3.3.1 and 3.5.1 already state "at least once every 35 calendar days" and "within 35 calendar days of the evaluation."
- 2.2 evidence: 3.3.4 and 3.8.1.2 already require the dated evaluation record.
- 2.3 applicability: the recommendation would edit the Personnel Risk Assessment procedure and the Recovery Plans to add PCA, strip Low Impact and Transient Cyber Assets out of Exceptional Circumstances and the Physical Security Plan, and widen Access Management past external routable connectivity. Part 2.3 is the patch program. Its procedure 1.3 already includes PCA. Extra Low Impact scope in other programs is outside this part.
- 2.4 timeframe: the recommendation would revise the Service Request Work Instruction. Policy 3.4.2 already requires implementation within the plan timeframe unless the CIP Senior Manager or designee approves an extension.
- 2.4 evidence: the work instruction already requires completing and closing mitigation plans and storing compliance evidence on the RFC.

CIP-004-7 R4. Ten recommendations are incorrect. One is partly correct.

- 4.1 actor and 4.1 action: procedure 3.1–3.3 and policy 3.1.4.1 already state need determined by the manager, OT Security Management approval, electronic access, unescorted physical access into a PSP, and the exceptional-circumstance path.
- 4.1 evidence: the recommendation specifies a record format. The measure says the evidence example "may include, but is not limited to, dated documentation of the process." The AR in the change management solution is that record.
- 4.2 applicability, 4.3 applicability: work instruction 3.2.2.1 already lists the applicable systems in the requirement's words.
- 4.2 actor, 4.3 actor: "LSPG shall" and the named OT Security & Compliance role already assign the work.
- 4.2 timeframe: policy 3.1.4.2 already says "at least each calendar quarter." The recommendation's "specific dates or intervals within each quarter" is not in the requirement.
- 4.2 evidence: the recommendation describes the comparison of a system-generated authorization list with a system-generated access list, for everyone with access and not only vendor representatives. Work instruction steps 3 and 4 already require that comparison for employees, contractors, and vendors. The report had retrieved the vendor procedure.
- 4.3 timeframe: Account Management 3.6.1 and policy 3.1.4.3 already say "at least once every 15 calendar months."
- 4.3 evidence, partly correct. The four items are the measure's example ("includes all of the following"), so the recommendation is grounded in the requirement's measure. The work instruction already requires the dated account and group listing, who is assigned, and dated manager verification. It does not require a summary description of each role's privileges. That one item is the real remainder.

CIP-010-4 R1. Twelve recommendations are incorrect. Two say "no recommendation required," which is the right outcome and the wrong document.

- 1.1 applicability and 1.3 applicability: the text says no document change is required because BES Cyber Asset Reuse and Disposal lists the systems. The status is still PARTIAL, and the program that states the scope is Change Management 1.3 and Security Controls Testing 1.3. The outcome (do not edit) matches the source. The citation does not.
- 1.1 actor, 1.2 actor, 1.3 actor, 1.4 actor, 1.5 actor, 1.6 actor: each asks the documents to name "the Responsible Entity." Policy 3.7.1 and the procedures already bind LSPG and name the SME or the approval on the RFC.
- 1.1 evidence: 3.3.5 already requires the five baseline items in a designated baseline system of record. The recommendation asks for a spreadsheet or an asset-management record as if neither existed.
- 1.3 timeframe: 3.6.2 and policy 3.7.1 already say within 30 calendar days of completing the change.
- 1.4 applicability: Security Controls Testing 1.3 already states the High and Medium set with EACMS, PACS, and PCA.
- 1.5 action: incorrect, and it points the wrong way. It says the documents must require the test for each baseline change "without limiting the scope to only High impact BES Cyber Systems." Curated Part 1.5 `applicable_systems` is "High Impact BES Cyber Systems" (cip-010-4.pdf pages 7–8). Policy 3.7.1's "High impact BES Cyber Systems only" matches the standard. Following the recommendation would widen the obligation.
- 1.6 applicability: the software procedure already names High and Medium BCS with EACMS and PACS. The contract note is a limit on the part, not a missing control. Asking the policy to disclaim procurement terms and vendor performance adds the note; it does not close a hole in the duty.
- 1.6 timeframe: 3.1.1 already starts "Prior to a change," and the action row is COVERED on that sentence.

Part 1.2 applicability and Part 1.4 evidence have no recommendation. For 1.4 evidence, a grounded recommendation would require the RFC to carry a dated list of the CIP-005 and CIP-007 controls identified before the change and the results of the verification after it. 3.10.9 already attaches evidence and leaves the contents optional.

## What this means for the design

Keep the five elements, the curated text as the requirement, and the rule that a policy quote used as proof must locate verbatim in the operator document.

Change the status rule. A timeframe that is inside a sentence already located for the action is the same words; these reports mark that action COVERED and that timeframe MISSING on Parts 2.2, 2.3, 4.2, 4.3, 1.3, and 1.6. An unlocated quote should stay unlocated. It should not, by itself, become the element status when the same sentence is in the full document (`__init__.py` lines 99–105 and 155–163). Applicability should be read from the program that implements the part, not from every scope section the search returns. A wider set of systems is not a conflict with a minimum obligation (`seats.py` lines 42–44 is the rule that produced the Part 2.3 applicability recommendation). The actor element should treat the named registered entity as "Each Responsible Entity."

The recommendation seat then stops writing fixes for sentences the policy already contains. The Part 1.5 action recommendation is the one that would change the program against the standard.
