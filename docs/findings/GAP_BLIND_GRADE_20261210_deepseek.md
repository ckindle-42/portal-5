# Independent blind grade — NERC CIP gap reports (2026-12-10)

**Seat:** `deepseek` — DeepSeek V4.1 Flash 1017 (provider `deepseek`, model id `deepseek-flash`).
I did not open any file under `docs/findings/` (I listed the directory to confirm the
target path only), and I did not see the other grader's grade.

**Subject:** the three live compliance gap reports in
`/Users/chris/projects/portal-5/coding_task/scratch/gap_grade/`:

| Report | Judge | Generated | Report status |
|---|---|---|---|
| `gap-CIP-007-6-R2.json` | `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k` | 2026-12-10T16:40:25Z | complete |
| `gap-CIP-004-7-R4.json` | same | 2026-12-10T16:49:19Z | complete |
| `gap-CIP-010-4-R1.json` | same | 2026-12-10T16:55:31Z | partial (2 elements UNRESOLVED) |

**Verdict in one line:** on the face of the operator's own documents, of 65 element slots
60 are COVERED, 4 are NOT_STATED (the requirement states no such element) and 1 is
PARTIAL; **38 of the 39 reported gaps are not gaps**. Every disagreement in this grade is
an **under-call** by the report (a claimed gap where the policy text covers the element);
there are **no over-calls**. The reports must not be used to direct remediation as written.

---

## 1. What I graded against, and how

### 1.1 The element model

The report grades five fixed element slots per Part, built in
`portal/modules/compliance/core/gap_analysis/elements.py:113-126`:

| element | the text the judge is given |
|---|---|
| `applicability` | the Part's Applicable Systems row + any conditions/exceptions from the atoms |
| `actor` | the duty-holder atom (for all 13 Parts here, the literal words **"Each Responsible Entity"**) |
| `action` | the Part's full verbatim requirement text |
| `timeframe` | the atoms' deadline/cadence, else an LLM quote; **empty ⇒ NOT_STATED** |
| `evidence` | the Part's **Measures** row (which NERC phrases as "An example of evidence may include, but is not limited to …") |

Statuses are defined in `portal/modules/compliance/core/gap_analysis/seats.py:33-37`:
COVERED = the section fully states what the element requires; PARTIAL = addresses it but
omits/weakens a detail; CONFLICTING = states something incompatible; MISSING = does not
address it. NOT_STATED (`portal/modules/compliance/core/gap_analysis/__init__.py:294-300`) means the obligation itself states no such
element. The report's element status is an aggregate
(`portal/modules/compliance/core/gap_analysis/__init__.py:155-163`): CONFLICTING if any conflict is confirmed, else COVERED if **any**
candidate is COVERED, else PARTIAL if any candidate was addressed, else MISSING.

### 1.2 The standard I applied

The brief asks me to decide each element "from the requirement text and the full policy
text". I therefore searched the **whole** operator corpus in
`gap_store_ro.db`, not only the sections the report retrieved. An element is COVERED if
some operator document states its substance; the governing procedure was checked first
and, where it exists, decides.

Conventions I applied consistently:

- **`actor`.** The element text is "Each Responsible Entity". LSPG **is** the Responsible
  Entity: `CIP Security Policy V13` §1.2, *"This Policy applies to the following LSPG
  registered entities: Cross Texas Transmission, LLC, Silver Run Electric, LLC, LS Power
  Grid California, LLC and LS Power Grid New York Corporation I"*, and every operative
  sentence reads *"LSPG shall …"*. Assigning the work to LSPG's own roles (SME, OT
  Security Operations, managers) is the entity performing it, not "a different actor".
  So I do **not** require the literal phrase "Each Responsible Entity" to appear; a policy
  that opens "LSPG shall …" satisfies the actor slot. (If the reviewer prefers the
  box-ticking reading, all 13 `actor` rows would move from COVERED to MISSING. I regard
  that reading as an artifact of the element text, not a defect in the policy.)
- **`evidence`.** NERC's Measures column is explicitly an example list ("may include, but
  is not limited to"). I read the element as *"do the documents require records that would
  demonstrate the action"*, not *"do they reproduce the example verbatim"*. I flagged the
  one place where a specific, non-example item is absent (§5, item 23). Under a strict
  "reproduce the example" reading, **CIP-004-7 R4.1 and R4.2 evidence** would also be
  PARTIAL: both rest on records held in the Change Management Solution and neither text
  says in words that the record must be dated.
- **Wider scope is not a gap.** A policy that also covers PCAs, Low Impact systems or TCAs
  is stricter than the requirement, not incompatible. The report claimed CONFLICTING in 12
  candidate judgements, all on applicability, all against a *different* document's scope;
  its verifier downgraded every one (see §4.3).
- **Implementation is out of scope.** I graded the documents, not whether LSPG follows
  them. That is an audit question and needs live evidence, which I cannot produce.

### 1.3 The brief's summary table does not match the reports

The brief's table says CIP-007-6 R2 = 19 covered / 34 partial / 5 missing (58 rows),
CIP-004-7 R4 = 8/19/7 (34 rows), CIP-010-4 R1 = 35/23/11 (69 rows). The reports contain
**20 / 15 / 30** elements (65 total), with these distributions:

| Report | COVERED | PARTIAL | MISSING | NOT_STATED | UNRESOLVED |
|---|---|---|---|---|---|
| CIP-007-6 R2 | 7 | 7 | 5 | 1 | 0 |
| CIP-004-7 R4 | 3 | 4 | 7 | 1 | 0 |
| CIP-010-4 R1 | 12 | 3 | 11 | 2 | 2 |

I graded the elements that are actually in the files. The brief's numbers should not be
relied on; the tables in §2 and §3 are the counts from the JSON.

---

## 2. Totals

| Report | Elements | Agree | Disagree | Agreement | Under-calls (report more severe) | Over-calls |
|---|---|---|---|---|---|---|
| CIP-007-6 R2 | 20 | 8 | 12 | 40.0% | 12 | 0 |
| CIP-004-7 R4 | 15 | 5 | 10 | 33.3% | 10 | 0 |
| CIP-010-4 R1 | 30 | 14 | 16 | 46.7% | 16 | 0 |
| **Total** | **65** | **27** | **38** | **41.5%** | **38** | **0** |

- **Over-call** = the report says COVERED where I find a gap. **None.**
- **Under-call** = the report says PARTIAL/MISSING/UNRESOLVED where I find COVERED.
  All 38 disagreements are under-calls.
- Of the 39 elements the report lists as gaps (37 PARTIAL/MISSING + 2 UNRESOLVED),
  **1 is a real gap** (CIP-004-7 R4.3 evidence) and 38 are covered by text already in the
  corpus.
- CIP-010-4 R1's report-level status `partial` is caused entirely by two seat failures
  (`ValueError: the response contains no JSON object`), not by any finding. Both elements
  are COVERED on the documents.

My distribution after grading:

| Report | COVERED | PARTIAL | NOT_STATED |
|---|---|---|---|
| CIP-007-6 R2 | 19 | 0 | 1 |
| CIP-004-7 R4 | 13 | 1 | 1 |
| CIP-010-4 R1 | 28 | 0 | 2 |

---

## 3. Per-element grade

Format: report status → my status. "Agree" is Y only on an exact match. Quotes are exact
substrings of the named document's full text in the store (whitespace folded for display;
all 65 quotes were machine-verified with the pipeline's own `locate()`).

### CIP-007-6 R2 (Security Patch Management)

| Part | Element | Report | Mine | Agree | Deciding quote | Source |
|---|---|---|---|---|---|---|
| Part 2.1 | applicability | PARTIAL | COVERED | N | "The scope of this procedure includes the following categories of High and Medium Impact Critical Infrastructure Protection (CIP) Cyber Assets (CAs)" | Patch Mgmt Procedure §1.3 |
| Part 2.1 | actor | PARTIAL | COVERED | N | "LSPG shall document and implement a patch management process to" | CIP Security Policy §3.4.2.1 (roles: Patch Mgmt Procedure §1.4) |
| Part 2.1 | action | COVERED | COVERED | Y | "The LSPG patch management process for tracking, evaluating, and installing security patches for applicable CIP Cyber Assets (CAs) are described in this procedure" | Patch Mgmt Procedure §3.1.1 |
| Part 2.1 | timeframe | NOT_STATED | NOT_STATED | Y | — no cadence in the Part | — |
| Part 2.1 | evidence | PARTIAL | COVERED | N | "The inventory of source locations, for each application in CIP environments, shall be maintained in the applicable patch evaluation workbook" | Patch Mgmt Procedure §3.2.3.1 |
| Part 2.2 | applicability | MISSING | COVERED | N | "The scope of this procedure includes the following categories of High and Medium Impact Critical Infrastructure Protection (CIP) Cyber Assets (CAs)" | Patch Mgmt Procedure §1.3 |
| Part 2.2 | actor | PARTIAL | COVERED | N | "Performs Security Patch Discovery and Initial Evaluation, in conjunction with Foxguard, in accordance with this procedure" | Patch Mgmt Procedure §1.4.1.3 |
| Part 2.2 | action | COVERED | COVERED | Y | "All patches found which have been released since the last evaluation, shall be evaluated for applicability" | Patch Mgmt Procedure §3.3.2 |
| Part 2.2 | timeframe | MISSING | COVERED | N | "At least once every thirty-five (35) calendar days, SMEs in conjunction with Foxguard, shall review all approved sources for new patches" | Patch Mgmt Procedure §3.3.1; CIP Security Policy §3.4.2.1 |
| Part 2.2 | evidence | PARTIAL | COVERED | N | "All data collected or created during the discovery and initial evaluation process for security patches, by Foxguard, shall be entered directly into the applicable patch evaluation workbook" | Patch Mgmt Procedure §3.3.4 |
| Part 2.3 | applicability | PARTIAL | COVERED | N | "For all identified applicable security or potential security patches" | Patch Mgmt Procedure §3.5.1 (+§1.3 scope) |
| Part 2.3 | actor | COVERED | COVERED | Y | "Creates a mitigation plan(s) and/or revises an existing mitigation plan(s) in the Change Management Solution for any patch not able to be installed within 35 days of evaluation" | Patch Mgmt Procedure §1.4.1.12 |
| Part 2.3 | action | COVERED | COVERED | Y | "For all identified applicable security or potential security patches, within thirty-five (35) calendar days of the evaluation, one of the following actions shall be taken" | Patch Mgmt Procedure §3.5.1 |
| Part 2.3 | timeframe | MISSING | COVERED | N | "within thirty-five (35) calendar days of the evaluation, one of the following actions shall be taken" | Patch Mgmt Procedure §3.5.1; CIP Security Policy §3.4.2.1 |
| Part 2.3 | evidence | COVERED | COVERED | Y | "Creation of a dated mitigation plan" | Patch Mgmt Procedure §3.5.1.2 |
| Part 2.4 | applicability | COVERED | COVERED | Y | "unless a revision to the plan or an extension to the timeframe specified is approved by the CIP Senior Manager (or Designee)" | CIP Security Policy §3.4.2.1 |
| Part 2.4 | actor | MISSING | COVERED | N | "The LSPG CIP Senior Manager, or delegate, will be responsible for approving any new or revised mitigation plan" | Patch Mgmt Procedure §3.6.7 |
| Part 2.4 | action | COVERED | COVERED | Y | "LSPG shall implement the plan within the timeframe specified in the plan" | CIP Security Policy §3.4.2.1 |
| Part 2.4 | timeframe | PARTIAL | COVERED | N | "implement the plan within the timeframe specified in the plan" | CIP Security Policy §3.4.2.1; Service Request WI §2.2.6 |
| Part 2.4 | evidence | MISSING | COVERED | N | "Mitigation Plan will move to Fulfillment stage. Implement the patch and attach required evidence" | Service Request WI §2.2.5 |

### CIP-004-7 R4 (Access Management)

| Part | Element | Report | Mine | Agree | Deciding quote | Source |
|---|---|---|---|---|---|---|
| Part 4.1 | applicability | COVERED | COVERED | Y | "The scope of this procedure includes access management associated with High Impact BCS and Medium Impact BCS with External Routable Connectivity and their associated" | Access Mgmt Procedure §1.3 |
| Part 4.1 | actor | MISSING | COVERED | N | "Approves or rejects requests for physical and/or electronic access for their direct reports" | Access Mgmt Procedure §1.4.3.2 |
| Part 4.1 | action | PARTIAL | COVERED | N | "access management program based upon need, for authorizing electronic access, unescorted physical access into a Physical Security Perimeter (PSP)" | CIP Security Policy §3.1.4.1 |
| Part 4.1 | timeframe | NOT_STATED | NOT_STATED | Y | — no cadence in the Part | — |
| Part 4.1 | evidence | PARTIAL | COVERED | N | "An LSPG employee creates an AR in the Change Management Solution" | Access Mgmt Procedure §3.1.1 |
| Part 4.2 | applicability | MISSING | COVERED | N | "Medium Impact BES Cyber Systems with External Routable Connectivity and their associated: 1. EACMS; and 2. PACS" | Access Review WI §3.2.2.1 |
| Part 4.2 | actor | MISSING | COVERED | N | "Responsible for performing quarterly and annual access reviews as outlined in this work instruction" | Access Review WI §1.4.1.1 |
| Part 4.2 | action | COVERED | COVERED | Y | "LSPG shall conduct reviews of individuals with active electronic access, unescorted physical access, and associated authorization records, including BCSI access, on a quarterly basis" | Access Review WI §3.1.1 |
| Part 4.2 | timeframe | MISSING | COVERED | N | "on a quarterly basis and at least once every 15 calendar months" | Access Review WI §3.1.1, §3.1.4 |
| Part 4.2 | evidence | PARTIAL | COVERED | N | "Verify all active users have authorization records and that that access was authorized prior to being granted" | Access Review WI §3.2 step 4 |
| Part 4.3 | applicability | MISSING | COVERED | N | "Medium Impact BES Cyber Systems with External Routable Connectivity and their associated: 1. EACMS; and 2. PACS" | Access Review WI §3.2.2.1 |
| Part 4.3 | actor | MISSING | COVERED | N | "Responsible for performing quarterly and annual access reviews as outlined in this work instruction" | Access Review WI §1.4.1.1 |
| Part 4.3 | action | COVERED | COVERED | Y | "annual reviews (not to exceed 15 calendar months) for accuracy and business need of user accounts, group accounts, user role categories, and their specific privileges" | Access Mgmt Procedure §3.8.1.3 |
| Part 4.3 | timeframe | MISSING | COVERED | N | "at least once every 15 calendar months, verification that all user accounts, user account groups, or user role categories, and their specific associated privileges are correct and are necessary" | CIP Security Policy §3.1.4.3; Access Mgmt Procedure §3.8.1.3 |
| Part 4.3 | evidence | PARTIAL | PARTIAL | Y | "Email list of users, privileges, and current provisioning to direct managers for review and approval" | Access Review WI §3.2 step 7 |

### CIP-010-4 R1 (Configuration Change Management)

| Part | Element | Report | Mine | Agree | Deciding quote | Source |
|---|---|---|---|---|---|---|
| Part 1.1 | applicability | PARTIAL | COVERED | N | "Medium Impact BCS and their associated EACMS, PACS, and PCAs" | Security Controls Testing §1.3 |
| Part 1.1 | actor | MISSING | COVERED | N | "LSPG will follow the OT Change Management procedure to issue an RFC to develop the baseline configuration" | Security Controls Testing §3.3.1; OT Change Mgmt WI §1.4.5 |
| Part 1.1 | action | COVERED | COVERED | Y | "Develop a baseline configuration for all in-scope CIP Cyber Assets, individually or by group, which shall include all required baseline configuration components" | Security Controls Testing §3.3.2 |
| Part 1.1 | timeframe | NOT_STATED | NOT_STATED | Y | — no cadence in the Part | — |
| Part 1.1 | evidence | MISSING | COVERED | N | "Develop and document baseline configuration in the Change Configuration Monitoring Solution or Protection Asset Tool per Cyber Asset capability" | Security Controls Testing §3.3.3 |
| Part 1.2 | applicability | UNRESOLVED | COVERED | N | "Medium Impact BCS and their associated EACMS, PACS, and PCAs" | Security Controls Testing §1.3 |
| Part 1.2 | actor | MISSING | COVERED | N | "Responsible for reviewing an RFC form assigned to them for thoroughness and accuracy" | OT Change Mgmt WI §1.4.1-§1.4.3 |
| Part 1.2 | action | COVERED | COVERED | Y | "Create a RFC to establish a baseline configuration or to implement changes that deviate from the existing baseline configuration" | Security Controls Testing §3.6.1 |
| Part 1.2 | timeframe | NOT_STATED | NOT_STATED | Y | — no cadence in the Part | — |
| Part 1.2 | evidence | COVERED | COVERED | Y | "Records of all approved changes are kept in the Change Management Solution" | Change Mgmt Procedure §3.8.1 |
| Part 1.3 | applicability | PARTIAL | COVERED | N | "Medium Impact BCS and their associated EACMS, PACS, and PCAs" | Security Controls Testing §1.3 |
| Part 1.3 | actor | MISSING | COVERED | N | "Creates and maintains baseline documentation" | OT Change Mgmt WI §1.4.5(a) |
| Part 1.3 | action | COVERED | COVERED | Y | "For any changes that deviate from the existing baseline configuration, update the baseline configuration in the designated baseline system of record as necessary within 30 calendar days of the completion of the change" | Security Controls Testing §3.6.2 |
| Part 1.3 | timeframe | MISSING | COVERED | N | "within 30 calendar days of the completion of the change" | Security Controls Testing §3.6.2 |
| Part 1.3 | evidence | COVERED | COVERED | Y | "update the baseline configuration in the designated baseline system of record" | Security Controls Testing §3.6.2.1-§3.6.2.2 |
| Part 1.4 | applicability | MISSING | COVERED | N | "Medium Impact BCS and their associated EACMS, PACS, and PCAs" | Security Controls Testing §1.3 |
| Part 1.4 | actor | MISSING | COVERED | N | "The SME identifies the applicable CIP-005 and CIP-007 security controls that could be impacted by the baseline configuration change" | Security Controls Testing §3.10.5-§3.10.7 |
| Part 1.4 | action | COVERED | COVERED | Y | "Prior to the change, determine required cyber security controls in CIP-005 and CIP-007 that could be impacted by the change" | CIP Security Policy §3.7.1.1 |
| Part 1.4 | timeframe | COVERED | COVERED | Y | "Prior to the change, determine required cyber security controls in CIP-005 and CIP-007 that could be impacted by the change" | CIP Security Policy §3.7.1.1 |
| Part 1.4 | evidence | UNRESOLVED | COVERED | N | "Attach to the RFC all evidence documentation" | Security Controls Testing §3.10.9 |
| Part 1.5 | applicability | COVERED | COVERED | Y | "Part 1.5, for High impact BES Cyber Systems only" | CIP Security Policy §3.7.1.1 |
| Part 1.5 | actor | MISSING | COVERED | N | "LSPG will follow the OT Change Management procedure" | Security Controls Testing §3.3.1; §1.4 |
| Part 1.5 | action | PARTIAL | COVERED | N | "Where technically feasible, for each change that deviates from the existing baseline configuration for applicable CIP Cyber Assets, test the change prior to implementing the change" | Security Controls Testing §3.11.1 |
| Part 1.5 | timeframe | COVERED | COVERED | Y | "test the change prior to implementing the change" | Security Controls Testing §3.11.1 |
| Part 1.5 | evidence | COVERED | COVERED | Y | "Any differences between the test environment and the production environment must be documented, including a description of the measures used to account for any differences in operations between the test and production environments" | Security Controls Testing §3.11.5 |
| Part 1.6 | applicability | MISSING | COVERED | N | "High Impact Bulk Electric System (BES) Cyber Systems (BCS) and their associated Protected Cyber Assets (PCA), Electronic Access Control or Monitoring Systems (EACMS), and Physical Access Control Systems (PACS)" | Software Authenticity Procedure §1.3.1-§1.3.2 |
| Part 1.6 | actor | MISSING | COVERED | N | "Validates the authorized source is used to obtain applicable software, firmware, and security patches" | Software Authenticity Procedure §1.4.1 |
| Part 1.6 | action | COVERED | COVERED | Y | "LSPG will verify the identity of the software source, and verify the integrity of the software obtained from the software source" | Software Authenticity Procedure §3.1.1 |
| Part 1.6 | timeframe | MISSING | COVERED | N | "Prior to a change that deviates from the existing baseline configuration associated with applicable baseline items established in CIP-010 R1, Part 1.1" | Software Authenticity Procedure §3.1.1 |
| Part 1.6 | evidence | COVERED | COVERED | Y | "LSPG has created a software verification form within the Change Management Solution to document the identity and integrity verification methods used or to document that a method for verification does not exist" | Software Authenticity Procedure §3.1.5 |

---

## 4. Quote verification

### 4.1 The quotes the report kept

- **101 evidence rows** were retained across the three reports (39 + 20 + 42).
- **75** carry a non-empty `policy_quote`. **All 75 appear verbatim in the cited
  document's full text** — exact substring, 0 misses, 0 near-misses.
- Offsets reconcile for **74 of 75**: `section[policy_quote_start:policy_quote_end]` equals
  the stored quote exactly. The one exception is CIP-010-4 R1 / 1.5 / evidence, candidate 4
  (`LSPG Security Controls Testing §3.11`): the candidate records
  `char_end - char_start = 304` but `supplied_chars = 1650`, so the stored span cannot
  contain the quote at offsets 1139-1379. The quote itself is still verbatim in the
  document; the candidate's `char_end` is the inconsistent field (see §7, finding 7).
- **101/101 `obligation_quote` values are exact substrings of the element text.**
- Verdict: every quote the report *cites* is real and correctly attributed. The report
  does not invent quotations that it then prints.

### 4.2 The quotes that never made it into the report

26 of the 101 evidence rows carry an **empty** `policy_quote` with verifier mode
`quote_not_located` (12 in CIP-007-6 R2, 5 in CIP-004-7 R4, 9 in CIP-010-4 R1). The
pipeline's `locate()` failed, so it stored no quote and silently downgraded the row to
PARTIAL (`portal/modules/compliance/core/gap_analysis/__init__.py:99-105`). I reconstructed each section from the candidate's
`char_start`/`char_end` and re-ran the pipeline's own `locate()` on the judge's quote
(preserved, truncated to 300 chars, in `verifier.detail`):

- **25 of 26 do not occur in the cited section at all.**
- 1 of 26 matches only because its first 300 characters are contiguous; the rest was
  unlocatable, so that quote too was broken.

The cause is visible in the text: the judge joined non-contiguous sentences. Example,
CIP-007-6 R2 Part 2.2 / action (Patch Mgmt Procedure §3.3) — the judge returned

> "At least once every thirty-five (35) calendar days, SMEs in conjunction with Foxguard,
> shall review all approved sources for new patches using the applicable patch evaluation
> workbook. All patches found which have been released since the last evaluation, shall be
> evaluated for applicability."

The source has the clause number `3.3.2` between `workbook.` and `All patches…`, so the
quote is not contiguous. The judged status was COVERED; the pipeline could not locate the
quote and recorded the row as PARTIAL. In this instance the element still aggregated
COVERED from the CIP Security Policy row, but the same mechanism silently removed the
judge's status from 26 rows across the three reports. (The 2.2 **timeframe** element is a
different failure: its eight candidates never included the patch procedure at all — see
§7, finding 4.)

### 4.3 The verifier

- 75 minicheck rows: **43 supported, 32 not** (`bespoke-minicheck`, threshold 0.5,
  `config/compliance/gap_analysis.yaml`).
- The 32 unsupported rows were downgraded from the judge's COVERED/CONFLICTING to
  PARTIAL. Not all are wrong, but at least one is a plain false negative: element text
  "High Impact BES Cyber Systems", quote beginning "1.3.1 High Impact BES Cyber Systems
  and associated: 1.3.1.1 Electronic Access Control or Monitoring (EACMS) …" scored 0.
- **14 document-conflict claims (8 + 6 + 0) — all `UNVERIFIED`** by the conflict verifier.
  Separately, 12 candidate judgements claimed `CONFLICTING`, every one of them on
  applicability. They all share one shape: the obligation is compared with a *different*
  document's scope. CIP-007-6 R2 2.3 applicability was marked CONFLICTING against the
  Physical Security Plan because that plan *also* covers Low Impact systems and PCAs;
  CIP-004-7 R4 4.1 applicability was marked CONFLICTING against the Physical Security Plan
  and the CIP Cyber Security Policy for the same reason. Wider scope is not incompatible
  with the requirement. Because the verifier refused all 14 conflict claims and all 12
  claimed-CONFLICTING statuses, no element could ever aggregate to CONFLICTING
  (`portal/modules/compliance/core/gap_analysis/__init__.py:155-163`).

### 4.4 Two elements were never judged

CIP-010-4 R1 / 1.2 applicability and 1.4 evidence have `error = "ValueError: the response
contains no JSON object"` with empty evidence. Both are covered on the documents (§3).
The report-level `partial` status is caused by these two seat failures alone.

---

## 5. Recommendation verdict — every reported gap

39 elements are listed as gaps. Verdicts: **Correct** = real gap and the recommendation
fixes it; **Unnecessary** = no gap exists, the cited text already says it; **Misconceived**
= demands a literal phrase or box-tick the requirement does not need; **Wrong** = misstates
the requirement or would weaken the documents; **Contradictory** = listed as a gap while
the recommendation says none is needed; **None issued** = UNRESOLVED with no text.

### CIP-007-6 R2

| # | Gap | Verdict | Why |
|---|---|---|---|
| 1 | 2.1 applicability | Unnecessary | Patch Mgmt Procedure §1.3 already states exactly High/Medium + EACMS/PACS/PCAs. |
| 2 | 2.1 actor | Misconceived | §1.4 assigns the whole procedure to named LSPG roles; "LSPG shall" in the policy is the Responsible Entity. |
| 3 | 2.1 evidence | Unnecessary | §3.2.3.1 already requires the source inventory in the patch evaluation workbook. |
| 4 | 2.2 applicability | Unnecessary | Same §1.3 scope. |
| 5 | 2.2 actor | Misconceived | §1.4.1.3 assigns discovery/evaluation to LSPG SMEs; SMEs are LSPG personnel, not a different actor. |
| 6 | 2.2 timeframe | Unnecessary | §3.3.1 and CIP Security Policy both say "At least once every 35 calendar days". |
| 7 | 2.2 evidence | Unnecessary | §3.3.4/§3.3.5 record every evaluation, with Review Date and Patch Evaluation Date. |
| 8 | 2.3 applicability | **Wrong** | Driven entirely by unrelated documents retrieved for "scope". Acting on it would delete Low Impact and TCA scope from the Physical Security Plan and OT CIP Exceptional Circumstances — weakening documents that legitimately cover them. |
| 9 | 2.3 timeframe | Unnecessary | §3.5.1 says "within thirty-five (35) calendar days of the evaluation". |
| 10 | 2.4 actor | Misconceived | §3.6.7 assigns plan approval to the CIP Senior Manager; §1.4.1.12 assigns plan creation. |
| 11 | 2.4 timeframe | Unnecessary | Policy states "implement the plan within the timeframe specified in the plan"; Service Request WI §2.2.2.6/§2.2.6 track the date. |
| 12 | 2.4 evidence | Unnecessary | Service Request WI §2.2.5 requires the patch implemented and evidence attached before closure. |

### CIP-004-7 R4

| # | Gap | Verdict | Why |
|---|---|---|---|
| 13 | 4.1 actor | Unnecessary | Access Mgmt Procedure §1.4 assigns requester, direct manager, OT Security Management, PACS and OT administrators. |
| 14 | 4.1 action | Unnecessary | §3.1-§3.3 are a step-by-step authorisation, approval and provisioning procedure; the "mere reference" premise is false. |
| 15 | 4.1 evidence | Unnecessary | The AR in the Change Management Solution is the authorisation record; §3.7.1 reviews every AR. |
| 16 | 4.2 applicability | Unnecessary | Access Review WI §3.2.2.1 restates the requirement's scope word for word. |
| 17 | 4.2 actor | Unnecessary | Access Review WI §1.4.1.1 assigns the reviews to OT Security & Compliance; §1.4.3 to managers. |
| 18 | 4.2 timeframe | Unnecessary | §3.1.1 "on a quarterly basis"; §3.1.4 the tool generates the task every 3 months. |
| 19 | 4.2 evidence | Unnecessary | §3.2 steps 3, 4, 7 and 9 compare authorisation records to the provisioned lists and produce the workbook. |
| 20 | 4.3 applicability | Unnecessary | Same §3.2.2.1 scope. |
| 21 | 4.3 actor | Unnecessary | Same §1.4.1.1 assignment. |
| 22 | 4.3 timeframe | **Wrong** | The premise is inverted: "not to exceed 15 calendar months" *is* "at least once every 15 months". The documents already say "at least once every 15 calendar months" (Policy §3.1.4.3). Removing the phrase would not improve compliance and the reasoning is wrong. |
| 23 | 4.3 evidence | **Correct** | The only real gap. Access Review WI §3.2 requires lists, assignments and dated manager approvals, but no text requires item 2 of the measure — a summary description of privileges per group/role. The recommendation is specific and grounded; it could be narrowed to item 2. |

### CIP-010-4 R1

| # | Gap | Verdict | Why |
|---|---|---|---|
| 24 | 1.1 applicability | Contradictory | Listed as a gap; recommendation begins "No recommendation required". The element is in fact COVERED (Security Controls Testing §1.3). |
| 25 | 1.1 actor | Misconceived | §3.3.1 "LSPG will follow…"; §1.4 assigns the roles. |
| 26 | 1.1 evidence | Unnecessary | §3.3.3/§3.3.4.2 require the baseline documented per Cyber Asset in the monitoring solution or the baseline system of record. |
| 27 | 1.2 applicability | None issued | Seat failure, not a finding. Covered by §1.3. |
| 28 | 1.2 actor | Unnecessary | OT Change Mgmt WI §1.4.1 (SME), §1.4.3 (Department Manager), §1.4.2 (CAB). It also proposes a "Configuration Control Board" the operator does not have. |
| 29 | 1.3 applicability | Contradictory | Listed as a gap; recommendation says "No recommendation required". Element is COVERED. |
| 30 | 1.3 actor | Misconceived | OT Change Mgmt WI §1.4.5 assigns baseline documentation; the policy names LSPG. |
| 31 | 1.3 timeframe | Unnecessary | Security Controls Testing §3.6.2 states the 30-day bound. |
| 32 | 1.4 applicability | Unnecessary | §1.3 scope covers both classes. |
| 33 | 1.4 actor | Misconceived | §3.10.5-§3.10.8 assign all three 1.4 actions to the SME. |
| 34 | 1.4 evidence | None issued | Seat failure, not a finding. Covered by §3.10.9. |
| 35 | 1.5 actor | Misconceived | Policy and §3.3.1 name LSPG; §1.4 assigns the executor. |
| 36 | 1.5 action | **Wrong** | CIP-010-4 R1.5 applies to **High Impact BES Cyber Systems only** (curated `applicable_systems`; Policy §3.7.1.1 "for High impact BES Cyber Systems only"). "Without limiting the scope to only High impact" asks the operator to go beyond the standard; the rest of the recommendation (test prior to implementing, document differences) is already in §3.11.1-§3.11.5. |
| 37 | 1.6 applicability | Unnecessary | Software Authenticity §1.3.1-§1.3.2 states the scope (wider, including PCAs). The second clause about procurement contracts imports the standard's Note, not an applicability duty. |
| 38 | 1.6 actor | Unnecessary | §1.4.1/§1.4.2 assign the verification tasks. |
| 39 | 1.6 timeframe | Unnecessary | §3.1.1 states "Prior to a change that deviates from the existing baseline configuration…". |

**Tally:** 1 Correct, 3 Wrong, 2 Contradictory, 2 None issued, 31 Unnecessary/Misconceived.

---

## 6. The five most consequential disagreements

1. **CIP-007-6 R2.2 timeframe — report MISSING, truth COVERED.**
   Patch Mgmt Procedure §3.3.1: *"At least once every thirty-five (35) calendar days,
   SMEs in conjunction with Foxguard, shall review all approved sources for new patches
   using the applicable patch evaluation workbook."* CIP Security Policy §3.4.2.1 repeats
   it. The element's eight candidates were seven "Review and Approval" / "Password
   Requirements" sections plus an IDS rules clause; the procedure was never offered. Acting
   on this recommendation would add a redundant 35-day clause and tell an auditor a control
   is missing when the procedure states it.

2. **CIP-004-7 R4.2 applicability — report MISSING, truth COVERED.**
   Access Review WI §3.2.2.1: *"High Impact BES Cyber Systems and their associated:
   1. EACMS; and 2. PACS • Medium Impact BES Cyber Systems with External Routable
   Connectivity and their associated: 1. EACMS; and 2. PACS"* — the requirement's scope
   verbatim. The document was retrieved for the *action* element but never for
   applicability, which retrieved only "Scope" sections from unrelated documents. This is
   a retrieval-recall failure, not a policy gap.

3. **CIP-004-7 R4.3 timeframe — report MISSING, and the recommendation would loosen the
   control.** CIP Security Policy §3.1.4.3: *"LSPG shall require, at least once every 15
   calendar months, verification that all user accounts, user account groups, or user role
   categories, and their specific associated privileges are correct and are necessary"*;
   Access Mgmt Procedure §3.8.1.3: *"annual reviews (not to exceed 15 calendar months)…"*.
   The report recommends *"removing phrases like 'not to exceed' if they imply less
   frequent reviews"*. "Not to exceed 15 months" is a maximum interval — the same bound as
   "at least once every 15 months". This recommendation rests on a misreading and should
   be rejected.

4. **CIP-010-4 R1.3 timeframe — report MISSING, truth COVERED.**
   Security Controls Testing §3.6.2: *"For any changes that deviate from the existing
   baseline configuration, update the baseline configuration in the designated baseline
   system of record as necessary within 30 calendar days of the completion of the
   change…"*. The report retrieved the wrong sections for the timeframe anchor.

5. **CIP-007-6 R2.3 applicability — report PARTIAL, truth COVERED, and the recommendation
   is actively harmful.** The governing text is Patch Mgmt Procedure §3.5.1 (*"For all
   identified applicable security or potential security patches…"*) read with the §1.3
   scope. Instead the judge compared unrelated documents' scopes and recommended
   *"removing references to 'Low Impact BES Cyber Systems' and 'Transient Cyber Assets
   (TCA)' from the applicability sections of 'OT CIP Exceptional Circumstances' and the
   'Physical Security Plan'"*. Both documents legitimately cover those classes; deleting
   them would weaken valid controls to satisfy a misread obligation.

(Honourable mention: **CIP-010-4 R1.5 action** — the report recommends broadening testing
to all changes "without limiting the scope to only High impact BES Cyber Systems", but
Part 1.5 applies to High Impact only.)

---

## 7. What this grade does and does not establish

**Established from the documents:** every Part in the three reports has a documented
process, actor, cadence and record set in the operator corpus, with one thin spot (4.3
evidence, item 2). Of the report's 39 gaps, 38 are coverage/retrieval/verification
artifacts, not policy omissions. The report's printed quotes are all genuine; the quotes
that would have carried the verdict were non-contiguous and were dropped without any
signal.

**Not established:** that LSPG executes these processes. Every element here is a paper
check. Audit readiness needs live evidence (AR records, quarterly review workbooks, patch
evaluation workbook entries, baseline records, software verification forms), which is the
orchestrator's live run, not this grade.

**Structural findings for the orchestrator, outside the grading brief:**

1. `_evidence()` downgrades a CONFLICTING judgement to PARTIAL when the verifier does not
   support it (`portal/modules/compliance/core/gap_analysis/__init__.py:116`), and `_aggregate()` can only return CONFLICTING when a
   conflict *is* verified (`portal/modules/compliance/core/gap_analysis/__init__.py:155-160`). With a verifier that rejects every conflict, the
   CONFLICTING status is unreachable. The 12 false-conflict judgements here were all silent.
2. A quote that cannot be located is recorded as PARTIAL with no error and no retry
   (`portal/modules/compliance/core/gap_analysis/__init__.py:99-105`). 26% of quotes hit this. The element loses the candidate that would have
   grounded it, which is one reason 2.2 timeframe reads MISSING.
3. The judge is told to copy "an exact contiguous copy" (`portal/modules/compliance/core/gap_analysis/seats.py:38-40`) but joins
   sentences across clause numbers (`3.3.1 … 3.3.2`) and inserts ellipses. A
   multi-span-per-clause contract, or sentence-level judging, would remove the defect.
4. Retrieval is the larger failure. Candidates are fetched by searching the **element
   text** (`portal/modules/compliance/core/gap_analysis/candidates.py:36-39`), so for a short or abstract slot it returns lexically
   similar but unrelated sections and never the governing clause. For CIP-007-6 R2 2.2
   `timeframe` ("At least once every 35 calendar days") the 8 candidates were seven
   "Review and Approval" / "Password Requirements" sections plus an IDS rules clause — the
   patch procedure's §3.3.1 was not offered at all. For 2.2 `applicability` the 8 were
   scope sections of seven other documents; the patch procedure's own §1.3 never appeared.
   Every MISSING element in these reports had 8 candidates and all 8 were marked
   "does not address", so both recall and judgement failed together.
5. `run` status `partial` for CIP-010-4 R1 is caused only by two JSON parse failures; the
   markdown report presents it as a finding.
6. The brief's summary table does not reconcile with the reports (§1.3).
7. One candidate records `char_end - char_start = 304` while `supplied_chars = 1650`
   (CIP-010-4 R1 1.5 evidence, candidate 4), so the stored span cannot contain the quote
   whose offsets are 1139-1379. The section index's `text` and its `char_start/char_end`
   disagree for that section; the quote is still verbatim in the document.
