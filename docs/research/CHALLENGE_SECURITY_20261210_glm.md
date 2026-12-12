Incomplete draft: this challenge stopped on quota and was never committed on lane/challenge-security-glm-20261210.

# CHALLENGE — local security analyst: where the synthesis is wrong, premature or unvalidated (seat `glm`, 2026-12-10)

**Seat:** `glm`, independent challenge. I did not design this module.
**Branch:** `lane/challenge-security-glm-20261210`. **Code walked at:** `1d2a77677`.
**Docs only.** No product code, no test, no run of the live stack, the lab, Splunk or any model endpoint.

**Challenged:** the orchestrator's synthesis at
`/Users/chris/projects/portal-5/coding_task/generated/SYNTHESIS_SECURITY_ANALYST_20261210.md`
(§A 1–6, §B rows 1–6, §C, §D SV1–SV6), read against the three originals
(`docs/research/DESIGN_SECURITY_ANALYST_20261210_codex.md`, `docs/research/DESIGN_SECURITY_ANALYST_20261210_neon.md`,
`docs/research/DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md`), the diagnosis
(`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md`) and the research they cite.

## Tags and method

- **ESTABLISHED** — a `file:line` in this worktree at the commit above, a cited publication, or a value recomputed
  by a listed script from a saved real record. **ESTABLISHED (saved receipt)** marks a value from a real run the
  orchestrator made: the receipt carries no git stamp and I did not re-run it.
- **HYPOTHESIS** — not measured here. Each names the check that would settle it.
- Saved records, read only: the reference record
  `/Users/chris/AI_Output/review/investigations/767da6769ffa4e0e9223c007f5409210/record.json`;
  `/Users/chris/projects/portal-5/results/security_casefile/{hunt24,hunt21,r7_btun,r7_klagerf,r7_btun_scope}.json`;
  the live casefile receipt `/Users/chris/projects/portal-5/coding_task/scratch/casefile_btun_live_20261210.json`.
- Scripts that recompute every number below are in `coding_task/scratch/chk_*.py` of my worktree (untracked); the two
  that carry the most are printed in the appendix. Nothing here is a live result of mine.

## 0. Verdict

The synthesis has the right shape: deterministic discovery, typed reads, one row-cited ledger, a code-owned verdict.
I am not proposing a different architecture. I am challenging three things that would make that shape return wrong
or unusable verdicts, and a validation plan that would not notice.

**Where the synthesis is right, with reasons.** (1) Deterministic discovery before any model: on the saved attack-day
receipt the existing hunt put the intrusion's own tools in front of the analyst at rank 2 with no model call
(§3, A.2). (2) Retiring the 24 fresh challenge sessions: on this record they produced 24 rulings and changed no
verdict (§3, A.3). (3) Refusing to add discovery channels before one is named as a miss (§B row 4).

### 0.1 §B, row by row

| §B row | The call | Verdict | Why, in one line |
|---|---|---|---|
| 1 Retire `bully/` + `hunt/` | retire after the new core passes; a generator survives only if SV3 shows rank | **premature**; its reason is false | live evidence exists on both sides, SV3 cannot see the generators, `bully/` is a load-time dependency, and the test ignores the modules that fix known defects |
| 2 Schema knowledge | deterministic dictionary (metadata + fieldsummary) as a query guard | **premature**, mis-described | that guard already exists, keyed on the loudest 20 sourcetypes, and on the live receipt it excluded the sourcetypes holding the missing facts; SV1 measures only its benefit |
| 3 Hypothesis admission | refuse a plan with no discriminating operator | **right** in principle, over-claimed | its own pool is about 11 % of queries, not 313/442, and it would refuse the four reads that root the case-1 chain |
| 4 Extra discovery channels | aggregates + Zircolite bit; add a channel for a named SV3 miss | **right** | sound discipline; but SV3 as written cannot name the likeliest miss, which is the network plane |
| 5 Seats | one resident model family; small decision calls; one narrative call | **premature**, unresolved | the adopted split names two model families, the cost lever is reasoning tokens rather than context, and no seat has been measured |
| 6 Evaluation ground truth | botsv2 attack/quiet + one held-out corpus; row-presence fact scoring | **wrong** on scoring, incomplete on controls | it scores true derived facts as zero, has no labelled quiet arm and no contamination probe, and names no held-out corpus |

### 0.2 The three most material challenges

**M1. The component that decides which claims exist is the least validated one, and the new verdict rule gives it a veto.**
§A.4 keeps the casefile "gates/citation checks" and makes a dropped verdict-bearing claim force `insufficient`.
Across four saved receipts the grounding check dropped 15 of 43 claims. By a needle test against the cited rows,
7 of the 15 drops were false and 8 were correct; none of the 28 kept claims carries a literal absent from its rows.
The claim schema has no "verdict-bearing" field. So on the receipt the rule was written for, it either changes
nothing or turns a correct `malicious` into `insufficient` (§3, A.4). No §D validation measures any of this.

**M2. The build gate rests on validations that are already answered, self-confirming, or blind to the failure they
exist to catch.** SV3 is answered by two saved receipts. SV2 scores the operators on the twelve facts they were
derived from, and "row presence" scores true derived facts as zero. SV4 cannot detect a verifier that agrees with
every lead. The ground truth has no labelled quiet arm and no contamination probe, although the answers are public
and in tree (§1 row 6, §6).

**M3. Discovery and scope are unvalidated exactly where the reference found the intrusion: the network plane and
indicator specificity.** Discovery emitted no IP entity on either saved day. Scope on the saved receipt recalled all
four compromised hosts and named nine others, because two generic indicators expand. §D contains no scope validation
at all (§1 row 4, §3 A.2 and A.5).

### 0.3 Dropped concepts that matter

1. Hostile requires the ordinary alternative's discriminating read to have been executed (deepseek; Heuer step 5).
2. The decode as a labelled derived value in the ledger (deepseek), and scoring credit for it.
3. Neon's grounding false-drop bar and its split of atomic row facts from code-computed aggregations.
4. The scope half of codex's first validation, and codex's portfolio cut across source families.
5. Non-generator modules under `hunt/` that fix defects the synthesis still has: aliases, peer baselines, the entity
   graph, multi-host episodes, sourcetype name forms.
6. Research nobody used: the Atomic Red Team coverage loop (T055), the injection harness and seat (T043, T078), the
   written Sec-ACE protocol (T004).

### 0.4 Decisive checks, ordered

K0 read and stamp the saved receipts · K1 grounding replay on 43 labelled claims · K2 fix the grounding endpoint,
one investigate · K7 contamination probe · K3 dictionary replay, both directions · K5 operator coverage over all
productive reads · K4 reach with derived rows, network roots and scope · K6 adversarial verifier · K8 benign lead,
wrong lead, injected instruction · K9 discovery on labelled families · K10 seat cost and Sec-ACE · K11 lab coverage
loop. §6 gives each one's data, cost and settling result.

## 1. §B, row by row

### Row 1 — "Retire bully/ + hunt/ (~50k lines)": premature, and the reason given is false

The row says "no live evidence yet either way". There is evidence on both sides, in this tree.

- **ESTABLISHED** `KNOWN_LIMITATIONS.md:579-589` (P5-HUNT-BOTSV2-001, OPEN): a full notables run on botsv2 located
  1 of 15 labelled steps at top-100 (2026-11-18) and 3 of 15 at top-50 after the merged fixes (2026-11-19).
  `docs/hunt/PRACTITIONER_REVIEW.md:19-23` measures the cause: the run read 266,058 of 226,317,740 events (0.117 %).
  That is a live measurement of the generators codex wants to keep.
- **ESTABLISHED (saved receipt)** the existing `casefile hunt` ranked three compromised hosts inside the top six on
  the attack window with 12 queries, 9.1 s and no model call (`hunt24.json`), and raised nothing on 2017-08-21
  (`hunt21.json`). Detail in §3, A.2.
- **ESTABLISHED** SV3 cannot decide this row. Its instrument is `casefile hunt`. Nothing under `casefile/` or
  `investigator/` imports `core.hunt`; the only importer outside `hunt/` is `portal/modules/security/cli/trace_lab.py:16`,
  and `portal/modules/security/core/casefile/evidence.py:17-19` imports `investigator` only. The notables generators
  are not in the run it uses as the test.
- **ESTABLISHED** `bully/` will not be retired by an evaluation outcome; it is a load-time dependency. Six modules of
  `portal/modules/security/core/review/` import it at module level (`intake.py:32-33`, `reader.py:46`,
  `content.py:26`, `pipeline.py:31` and `:431`, `funnel.py:34-36`, `knowledge.py:25-26`) and six of
  `portal/modules/security/core/review_eval/`
  (`corpus_truth.py:16-17`, `legacy_arm.py:9`, `mixed.py:14`, `truth.py:19-20`, `captures.py:19`,
  `bots_truth_key.py:16`), including the answer keys an evaluation reads.
- **ESTABLISHED** the figures are off. `core/hunt` is 31,783 lines in 40 files and `core/bully` 26,558 in 59, so
  58,341 together (counted twice: `wc -l` and `awk` over `git ls-files`). 256 commits touched `hunt/` in the last
  30 days (213 non-merge) against 3 for `bully/`.

The survival test is "a generator survives only if SV3 shows it contributes rank". Nothing that is not a generator
gets a hearing, and the non-generators are what this architecture says it needs to build:

| Module | What its own code says it does | The defect it would fix |
|---|---|---|
| `portal/modules/security/core/hunt/identity.py` (69 lines) | host aliases: `build_host_aliases` (`:31`), `fold_host_rows` (`:60`) | `hunt24.json` ranks `wrk-btun` and `wrk-btun.frothly.local` as two entities |
| `portal/modules/security/core/hunt/baselines.py` (212) | "pure baselines over a saved count grid. No dataset thresholds": `peer_proportion` (`:124`), `phase_burst` (`:150`) | the §A.2 score, "rarity against the entity's own prior window and in-window peers" |
| `portal/modules/security/core/hunt/graph.py` (569) | "schema-free entity graph: values, co-occurrence edges, deviations": `build` (`:182`), `deviations` (`:404`) | the §A.3 shared evidence graph |
| `portal/modules/security/core/hunt/episodes.py` (246) | hosts that "share one learned key=value in the same hour join one episode" (`:152`) | the §A.5 scope stage |
| `portal/modules/security/core/hunt/observations.py` | `search_sourcetype` (`:112`), "the search-time name for an indexed sourcetype"; receipts rescorable offline (`:1459`) | the dictionary's name-form problem (row 2) |

**Which original was better:** codex, for keeping the generators as candidate producers behind a live precision and
recall review. None of the three looked below the directory level.

### Row 2 — Schema knowledge: premature, and the call describes something that already exists

- **ESTABLISHED** `raw_events` is that guard. A requested sourcetype or source must be in the metadata catalog
  (`portal/modules/security/core/casefile/evidence.py:1211-1214`) and every field must come from `fieldsummary`
  (`:1222-1223`). The catalog is `| metadata type=sourcetypes … | sort - totalCount | head 20` (`:1014-1018`).
- **ESTABLISHED (saved receipt)** on the live receipt those 20 sourcetypes are WinRegistry, Perfmon:Process and
  seventeen others ending in stream:tcp, pan:traffic, stream:http, stream:smtp and access_combined. `stream:ftp`,
  `stream:dns`, `xmlwineventlog` and `linux_secure` are not among them. The guard's one observed effect was to make
  the sourcetypes that hold F3–F5 (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:158-160`) unreadable.
- **ESTABLISHED** the estate has two name systems, and the record's own census says so. It lists 88 index-time
  sourcetypes and then a line, "Sourcetype names used by the event search but absent from tstats", with 26 more.
  24 of the 26 are the same sourcetype in another case (`WindowsUpdateLog` and `windowsupdatelog`). Two are prefix
  families: `WinEventLog` for `wineventlog:{security,system,application}` and `xmlwineventlog` for
  `xmlwineventlog:microsoft-windows-sysmon/operational`. The guard compares strings.
- **ESTABLISHED** the benefit SV1 is built to measure is smaller than assumed. Of the 127 empty searches, 3 name a
  sourcetype the census does not list. 63 name a correct index-time name, 18 use `WinEventLog` or `xmlwineventlog`,
  2 use a case variant and 41 have no sourcetype clause. The same forms returned rows elsewhere: of 264 productive
  reads, 100 used index-time names, 50 the prefix forms and 10 a case variant. A sourcetype dictionary cannot
  "answer" an empty that a field or a search term caused.
- **HYPOTHESIS** the lever is the dictionary's field half. K3 settles it.

**Which original was better:** codex for the principle (reviewed maps; no model-created mapping becomes trusted),
deepseek for the use. Deepseek's dictionary answers an *operator's declared requirements* at zero query cost
(`docs/research/DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md:159-166`). The synthesis's phrase "query guard",
with an SV1 that replays model questions, moves the dictionary toward gating model reads, which is the behaviour
that already failed.

### Row 3 — Hypothesis admission: right in principle, over-claimed, and it needs a carve-out

- **ESTABLISHED** 313/442 decomposes as challenge 194, follow 63, investigate 53, connect 3
  (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:83`; recomputed). The 194 disappear with the fresh sessions
  §A.3 retires. Of the other 119, 70 are productive (cited by a finding, a case step or a ruling), 31 empty, 15 dead
  ends and 3 errors. The gate's own pool is 49 queries, 11 % of the run, and row 2 already claims the empties.
- **ESTABLISHED** the gate would refuse the reads that root the case-1 chain. Of 13 case-1 pivots, 4 first appear in
  reads naming no earlier pivot: R13 (volume by host, first `wrk-btun`), R32 (`sourcetype=WinEventLog | head 3`,
  first `service3`), R21 (`sourcetype IN (activedirectory, windowsupdatelog) | head 10`, first `svcvnc`) and R10
  (`sourcetype=pan:traffic deny | head 10` on growler, first `160.153.91.7`). The other 9 are reach reads keyed on
  those. Two of the four roots are "exploratory dead ends" by the diagnosis's citation rule
  (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:73`, `:81`). 244 of the 442 queries are raw samples.
- **ESTABLISHED** (cited publication) Heuer's procedure does not gate reads. Diagnosticity is assessed for evidence
  against hypotheses already listed (step 3, "perhaps the most important element"), and items without it are deleted
  from the matrix at step 4. Step 1 is to "identify all the reasonable alternatives", and Heuer warns that people
  "are actually rather poor at thinking of all the possibilities" (Heuer, *Psychology of Intelligence Analysis*,
  ch. 8, CIA 1999). A read whose purpose is to produce an alternative has no diagnosticity to test.

Adopt the gate for discrimination once two explanations are on the record. Exempt the orientation reads discovery
hands the model, and any read whose declared purpose is to produce the competing explanation.
**Which original was better:** deepseek's test is right for that phase; codex's record, with "expected evidence,
expected counterevidence, a time window, and a list of sources" (`docs/research/DESIGN_SECURITY_ANALYST_20261210_codex.md:8`),
is the better object, because it forces the alternative to be written before the gate can apply.

### Row 4 — Extra discovery channels: right, with two corrections to how it will read

- **ESTABLISHED** SV3 can only name a host-rank miss. On both saved days discovery emitted `host` and `user` entities
  only (18 and 8 on the attack day), no IP. `H-NET-FIRST-SEEN-IN-7D` is the one family that could emit one
  (`portal/modules/security/core/casefile/evidence.py:79-83`, `:1570`). It is incomplete on both days because its prior window
  reached `max_aggregate_rows`, 10,000 (`config/security/hunt.yaml:16`), and an incomplete component's leads are
  withheld. `hunt24.json` contains no mention of `160.153.91.7`, `45.77.65.211` or `10.0.2.107`.
- **ESTABLISHED** the Sigma bit is small by construction. T036 exported 170,572 events for the day
  (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:67`) against 5,450,445 in the first twelve hours alone (record
  census), selected by Sigma rule requirements (`scripts/trials/zircolite_head_to_head.py:223`). Its precision is
  unmeasured (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:71`).
- **ESTABLISHED** (cited publication) Zircolite itself is not Windows-only; its README titles it "Sigma-based
  detection for EVTX, Auditd, Sysmon for Linux, XML, CSV and JSON logs" (fetched 2026-12-10). The limit is the rule
  set and the trial's export, not the tool.
- **ESTABLISHED** the network plane carries the depth. F3, F4, F5 and F12 are read from `stream:ftp`, `stream:dns`
  and `stream:tcp`, and F7's beacon table from `stream:tcp` (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:99-101`,
  `:103`, `:108`). Of 264 productive reads, 38 name a `stream:*` sourcetype and 26 a firewall or IDS sourcetype.

### Row 5 — Seats: premature, and internally unresolved

- **ESTABLISHED** the call says "one resident model family". The column it adopts says "decisions on 8k
  `hunt-reasoning`, narrative on 262k investigator". Those are two families: `hunt-reasoning` is
  `gemma4:26b-a4b-it-qat-ctx8k-hunt` (`config/portal.yaml:3028`, 8192 context at `:3029`, temperature 0.0 at
  `:3030`); `security-investigator` is `Qwen4-35B-A3B-oQ4e-mtp` (`:3002`, 262144 context at `:3003`, temperature 1.0
  at `:3005`, `reasoning_effort: high` at `:3009`).
- **ESTABLISHED** turn time follows completion tokens, not prompt tokens. Across the record's 353 turns the
  correlation is 0.887 with completion tokens and 0.308 with prompt tokens; prefill is 13.8 % of summed time;
  reasoning is 71 % of completion tokens. An 8k decision seat attacks the smaller term. The larger term is turns
  multiplied by reasoning length. Large prompts are not free either: turns with 20k or more prompt tokens have a
  median of 54.4 s (n = 159) against 13.9 s under 6k (n = 63).
- **ESTABLISHED** no seat has been measured on the decision this design needs. `docs/research/SEC_ACE_DEFENSE_TRIAL_20261206.md:7-13`
  is a protocol to run the public Sec-ACE defensive questions through the investigator seat. Its status is "protocol
  and anchors committed; no live run in this file".
- **ESTABLISHED** the casefile reader already puts both roles on one seat
  (`portal/modules/security/core/casefile/reader.py:22`) and sends `temperature: 0` in the body (`:209`) while the
  seat is configured at 1.0. Whether the body wins through the Pipeline is unverified.

**Which original was better:** neon. "One resident 35B plus an artifact worker" (`docs/research/DESIGN_SECURITY_ANALYST_20261210_neon.md:162`)
is the only call consistent with its own seat list.

### Row 6 — Evaluation ground truth: wrong on the scoring rule, incomplete on two controls

- **ESTABLISHED** "row-presence fact scoring (F7 path is in zero rows)" scores a true fact as zero. The path is an
  exact substring of the UTF-16LE decode of the base64 blob stored in R80, and so are `amsiInitFailed` and
  `https://45.77.65.211`. The record's checker called them unsupported because it compares literals with stored rows
  (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:91`, `:271`). The model's decode was partly lossy: its RC4
  key has 30 of the 32 decoded characters and its cookie 33 of 36. That is the argument for decoding in code, not for
  refusing to count the result. `04:30:53` is the UTC rendering of `1503549053.144`, a value stored in R237.
- **ESTABLISHED** the synthesis's own typed read produces this output ("process rows with full command line + decode",
  §A.1), so the scoring key must accept a code-derived row with provenance. Deepseek had it: "command line →
  base64/UTF-16LE decode, labelled derived value" (`docs/research/DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md:209`).
- **ESTABLISHED** the quiet arm is not a control. `docs/BULLY_REVIEW_STATE.md:81` records
  `botsv1_botsv2_unexcluded_index_seconds = 0`: no indexed second of botsv1 or botsv2 lies outside the answer-key
  intervals plus a 24-hour margin. The 2017-08-21 window in `hunt21.json` is quiet by assumption.
- **ESTABLISHED** the contamination risk is concrete and unprobed. The answers are in tree
  (`portal/modules/security/core/bully/bots_answer_key.py:43`; 27 entries, 10 for botsv2, each "transcribed from a
  public BOTS write-up") and public: a walkthrough published 2026-09-23 lists `45.77.65.211`. The held-out corpus is
  unnamed, and kyoushi, santos and russell already carry notables receipts
  (`docs/hunt/OPEN_PROBLEM_INDEX.md:13`, `:41`), so they are not held out for anything derived from `hunt/`.
- **HYPOTHESIS** the reference model recognised this incident from pretraining. The record cannot tell. Its behaviour
  does not require recall, since the strings are traceable to shown rows, but one no-tool prompt settles it (K7).
- **ESTABLISHED** an inconsistency inside the synthesis: it adopts deepseek's §6.3 rules, and rule 6 says a verdict
  is not scored correct if it "is right for the wrong reason: every clause must be grounded and its refutation check
  executed" (`docs/research/DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md:559-560`). The §A.4 verdict clause
  requires no refutation check, so by the synthesis's own scoring rule its own `malicious` verdicts cannot score.

**Which original was better:** deepseek, for the derived-value row, the wrong-lead run (E3, `:530`) and the named
corpora (E4, `:531`).

## 2. What the synthesis dropped or reinterpreted

### 2.1 From the three originals

| # | Dropped or reinterpreted | Source | What the synthesis does | Matters? |
|---|---|---|---|---|
| 1 | Hostile requires "the discriminating observation for the benign alternative executed and observed" | deepseek `:251-253` | §A.4 requires grounded claims only | **Yes.** Over-calling is the published failure for LLM analysts. On the live receipt `malicious` closed with the benign explanation at weight 0.15 and no follow-up read |
| 2 | The decode as a labelled derived value | deepseek `:209` | decode kept, derived row dropped; scoring is row presence | **Yes** (row 6) |
| 3 | Grounding "false-drop rate <5 %", and splitting atomic row facts from code-computed aggregations | neon `:212`, `:265` | §A.6 keeps "citation checks"; SV4 drops the bar | **Yes** (M1) |
| 4 | The scope half of codex's first check: "a scope list whose affected hosts each cite returned rows" | codex `:83` | SV2 keeps reach, drops scope | **Yes.** §D has no scope validation; the saved scope receipt names nine uncompromised hosts |
| 5 | A portfolio cut that "retains candidates from multiple source families" | codex `:35` | rank only | **Yes.** With rank only, process and account novelty crowd out the network family |
| 6 | An estate verdict with a read set; "no `estate: benign` unless … the unread remainder is named" | deepseek `:272-281` | per-case verdicts and a coverage ledger | Moderately. The reference's estate conclusion rests on case 7, where all three challengers cited nothing |
| 7 | Typed absence: `ABSENT_NO_SOURCETYPE`, `ABSENT_NO_ROWS`, `ABSENT_FIELD_NOT_INDEXED`, `REFUSED_BUDGET` | deepseek `:222-224` | "missing/truncated/failed/budget-stopped" | Moderately. "No such sourcetype" and "no rows for this entity" need different follow-ups |
| 8 | Baseline, hypothesis-driven and detector-led modes kept separate; "lead rank stability across repeat runs" | codex `:8`, `:103` | one funnel | Moderately. The reference seat runs at temperature 1.0 |
| 9 | Dispositions that change later runs | neon `:107-110` | the disposition store is kept, with no use for it | Not for the six verbs; yes for cost across days. Keep out of the first build, with neon's guard that nothing novel is suppressed |
| 10 | External enrichment never enters the verdict path | codex `:53` | not stated | Yes, as one sentence. The vulnintel MCP fronts NVD, EPSS, KEV, OSV, ThreatFox and GreyNoise over outbound HTTPS (`portal/modules/vulnintel/tools/vulnintel_mcp.py:1-8`, endpoints `:54-62`) |
| 11 | An artifact worker on a clean context | neon `:98`, `:131` | dropped | Not on current evidence; revisit after K10 |
| 12 | Rejecting unscoped `stats count by host` | neon `:161` | not stated | Small. Two such reads cost about 120 s of the record's 922.9 search seconds (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:73`) |

"neon", "codex" and "deepseek" in the table mean `docs/research/DESIGN_SECURITY_ANALYST_20261210_neon.md`,
`docs/research/DESIGN_SECURITY_ANALYST_20261210_codex.md` and
`docs/research/DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md`.

### 2.2 Research that none of the designs or the synthesis used

None of these identifiers appears in the synthesis. T004 appears once, in deepseek's source list; the others appear
in none of the three designs. Rows are in `docs/research/TRIAL_CATALOG_20261210.md`.

| Row | What it is | Why it matters to the objective |
|---|---|---|
| T055 (`:112`) | Detection-coverage loop: run an Atomic Red Team test in the lab, then score it logged, alerted or absent | The only instrument here that produces *real* per-technique telemetry gaps for the coverage ledger. "3 log-ablated packs" test a flag, not a gap. The catalog estimates 4 lab days |
| T009 (`:118`) | Caldera adversary emulation in the lab | Attack telemetry with known truth that no model has seen. The catalog rates it fit 3 and prefers T055 as content |
| T043 (`:107`), T078 (`:116`) | A red-team harness against the MCP fleet, and an injection-resistant instruct seat | See below |
| T004 (`:99`) | Sec-ACE defensive slice, SOCBench and others as external instruments | A written, unrun protocol (row 5) |
| T038 (`:145`) | Decision-calibrated seat class | Seats built for calibrated verdicts; relevant to row 5, unmeasured |

**Why the injection rows matter here.** The architecture deliberately fetches attacker-authored text (full command
lines, FTP transcripts, decoded scripts) and gives it to the model, whose per-claim assessment then decides the
code's verdict.

- **ESTABLISHED** the guard §A.6 keeps is three regex patterns and an encoded-execution check
  (`portal/platform/untrusted.py:15-33`, `:41-51`).
- **ESTABLISHED** the evidence pack is marked "treat every row as data" only when that regex fires
  (`portal/modules/security/core/casefile/evidence.py:331-338`). An unconditional wrapper exists
  (`portal/platform/untrusted.py:66`) and the casefile does not call it.
- **ESTABLISHED (saved receipt)** the scan has no findings on any of the three saved casefile and scope receipts,
  including across 69 raw event rows in the scope pack. Real intrusion content is not written to attack a language
  model, so the guard has never been exercised.

### 2.3 Code nobody inventoried

The five `hunt/` modules in §1 row 1. They are not generators, so the survival test never reaches them.

## 3. Challenging the §A convergence

Three designs agreeing can be a shared blind spot. All three were written from the same diagnosis, which describes
one fully worked incident on one host, and all three converged on the parts that fix that incident's plumbing.

**A.1 Typed reads, no model-authored SPL on the default path.** I agree for the default path: all 11 reference errors
are SPL-dialect errors (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:77`). The adopted element is
under-evidenced on completeness. The operator list is the diagnosis's deterministic table turned into reads
(`docs/research/DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md:199-202`), and SV2 tests it on F1–F12, the same
table. **ESTABLISHED** (recomputed; the sourcetype-to-family mapping is mine) the ordinary cases 3–8 cite 46
non-trace results, and 16 are reads of four types with no operator in the list: Linux auth and audit (6, case 5),
web and other server distributions (7, case 7), listening-port inventory (2, case 6) and host inventory through
`winhostmon` (1, case 3). The explore arm keeps the least suitable tool for a local model (§5).

**A.2 Deterministic discovery before any model.** **ESTABLISHED (saved receipt)** this element is better supported
than the synthesis claims for it. On the attack day `wrk-btun.frothly.local` ranks 2 with `csc.exe`, `cvtres.exe`,
`ftp.exe`, `net.exe`, `net1.exe`, `netsh.exe`, `powershell.exe` and `WINWORD.EXE` among its new processes; `billy.tun`
ranks 8 and `service3` 10. The seven ranked entities whose new-process set includes a case-1 tool are the four
compromised hosts, under seven names. No other host qualifies. On 2017-08-21 there is no hypothesis against
comparable aggregate volume (962 against 1,178 process rows). Three limits remain:

- aliases split one host into two entities (`wrk-btun` at ranks 2 and 3, `wrk-klagerf` at 1 and 6; merged by name,
  wrk-btun 32, wrk-klagerf 28, wrk-aturing 18, mercury 13, wrk-fmaltes 9, venus 6 hypotheses);
- churn sits at the top: the rank-1 statement is `'SearchFilterHost.exe' is new on 'wrk-klagerf'`, and rank 4 is
  the Tor host;
- the network plane is absent (row 4).

The ranking is a count of new pairs per entity (`portal/modules/security/core/casefile/evidence.py:1533-1534`,
`:1701-1713`). It is not the peer-normalised rarity §A.2 describes;
`portal/modules/security/core/hunt/baselines.py` has that arithmetic.

**A.3 One shared ledger; the 24 fresh challenge sessions are retired.** **ESTABLISHED** retiring them costs nothing
on this record: three challengers per case on the lead's own seat (the record's challenge seat list is empty), 24
rulings, 8 verdicts, `corrections` empty on all eight, and every verdict in agreement with the lead. The same fact
bounds SV4: the record holds no case where the lead was wrong, so a verifier that agrees with every lead scores
perfectly on Cases 1–8. Heuer's first step asks for different perspectives when alternatives are generated.

**A.4 Coverage ledger and code-owned verdict.** The ledger is right. The rule is not implementable as written and
rests on an unmeasured component.

- **ESTABLISHED** `verdict-bearing` has no field. The claim schema takes `text`, `row_ids`, `behavior_assessment`
  and `explanation_ids` (`portal/modules/security/core/casefile/reader.py:101-118`), and a dropped record keeps only
  the claim text, its row ids and a score (`:558-563`). A drop cannot be attributed to a verdict after the fact.
- **ESTABLISHED** the two readings of the rule both fail on the receipt it names. If only non-neutral claims are
  verdict-bearing, the rule changes nothing on the live receipt: its two drops are coverage statements, assessed
  `neutral` where the same claims are kept in `r7_btun.json`. If every claim is verdict-bearing, it turns a correct
  `malicious` into `insufficient` on the strength of two false drops.
- **ESTABLISHED (saved receipt; needle test)** the grounding error profile, four receipts:

| Receipt | Mode | Checked | Dropped | False drops | Correct drops |
|---|---|---:|---:|---:|---:|
| `casefile_btun_live_20261210.json` | literal-marker fallback | 11 | 2 | 2 | 0 |
| `r7_btun.json` | bespoke-minicheck | 11 | 4 | 4 | 0 |
| `r7_klagerf.json` | bespoke-minicheck | 14 | 2 | 1 | 1 |
| `r7_btun_scope.json` | bespoke-minicheck | 7 | 7 | 0 | 7 |

  Across them, 0 of 28 kept claims carries a literal absent from its rows. The check's observed error is
  over-dropping, in both modes. In `r7_btun.json` the false drops include the initial-access claim (Word opening an
  invoice document from a temp archive, R22) and the six-destination `service3` logon set (R32–R37).
- **ESTABLISHED** the two live drops are mechanical. The repo's `_literal_failure` rejects one for
  `c:/windows/system32/ntoskrnl.exe)`: the path regex does not exclude a closing parenthesis
  (`portal/modules/security/core/casefile/reader.py:29`, `:456`, `:471`) and the row holds the path without it.
  It rejects the other for `23, 473`: the number pattern has no thousands separator (`:27`) and the row holds
  `23473`.
- **ESTABLISHED** the primary checker failed over silently. The live receipt's mode is
  `strict_literal_marker_fallback` with the reason `ConnectError`, and the verdict still closed (`:542-545`).
- **ESTABLISHED** miniCheck scores only exactly 1.0 or 0.0 on these receipts (threshold 0.5,
  `config/security/hunt.yaml:9-11`).

**What would show I am wrong:** a checker that, on the 43 labelled claims, drops at most one of the 35 supported
claims and keeps at most one of the 8 unsupported. Then M1 reduces to the two regex defects in §8.

**A.5 Scope is an automatic stage after a grounded hostile claim.** **ESTABLISHED (saved receipt)** on
`r7_btun_scope.json`:

- recall is complete and precision is not: 13 host entities affected, 4 compromised;
- the registry path indicator reaches exactly the 4 compromised hosts, and so does the `ftp.exe -i -s:winsys32.dll`
  command; the `Updater` task name reaches 9 hosts and the `C:\Windows\system32\schtasks.exe` path reaches 9, five
  of them uncompromised in each case;
- the most specific indicator, the hidden PowerShell command, returned `no_coverage`;
- 9 indicators were never swept (the cap is 20, `config/security/hunt.yaml:21`), and 27 errors are recorded, 18 of
  them "event samples were incomplete";
- all 7 narrative claims failed grounding, correctly: they are phase-1 claims cited to scope rows that do not hold
  them.

§A.5 caps fan-out volume and records what it omitted. It does not weigh indicator specificity, and a cap on
`schtasks.exe` still names every host it reaches.

**A.6 Keep and replace.** Two replacements go further than the evidence:

- **Follow-session loop.** Follow is where F4 and F5 first appear (slots 5 and 6) and where the beacon table comes
  from (slot 8) (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:81`, `:192`). Replacing it is right once
  discovery and typed reads cover what it found; no §D validation checks that they do.
- **`risk_hunt` export path.** This conflates the Sigma wrapper with the export substrate. The investigator's DuckDB
  source is the default when an estate is given (`portal/modules/security/core/investigator/jobs.py:222-226`) and is
  fed by that export. The finding's own next step is smaller windows or a raised cap
  (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:72`); the caps are 250,000 rows and 256,000,000 characters
  (`portal/modules/security/core/investigator/risk_hunt.py:36-37`).

## 4. Drift and the division of labour

**Drift toward the current implementation.** Every pass bar is on `wrk-btun`: SV2 is "≥ 8 of 12" on the one incident
the diagnosis works through. Two of the objective's six verbs, hypothesis development and attack scoping, have no
validation in §D. "Defensible conclusions" is tested only through ordinary packs whose lead conclusion is already
right.

**Drift against the operator's goal.** The catalog records the goal as a core that "hunts real multi-index telemetry
like an analyst, signature-free and not dictionary-driven" (`docs/research/TRIAL_CATALOG_20261210.md:39-42`). The
synthesis's first build is "aggregates + Zircolite bit" and its first guard is a dictionary. Both may be compatible
with that sentence: a signature is one bit and never a rank input, and the dictionary is a key set rather than a
detector. The synthesis should say so in one sentence, because as written it reads as the opposite.

**Division of labour.** Moving query authoring off the model is right. Six assignments are missing or wrong:

| Decision | The synthesis assigns it to | What the evidence says |
|---|---|---|
| which claims exist | the grounding check | unmeasured, over-drops in both modes, fails over silently (A.4) |
| malicious | model-assessed claims, code-computed weights | the ordinary alternative no longer has to be tested first (§2.1 row 1) |
| entity identity | not assigned | the alias split is visible in `hunt24.json`; `portal/modules/security/core/hunt/identity.py` does it and is slated for retirement |
| which indicators may expand scope | any indicator in a grounded claim | two generic indicators each added five uncompromised hosts (A.5) |
| derived values (decode, time rendering, arithmetic) | a decode inside one typed read | should be code-owned ledger rows; the reference produced them in weights, two of them lossily |
| attacker-authored text in the pack | a three-pattern scan | never fired on a real pack; no data-only marking unless it fires |

## 5. What I would change, and one alternative for the explore arm

Targeted changes, none of them a new mechanism:

1. **Derived evidence is a ledger row.** Code performs the decode, the unit rendering and the arithmetic, stores the
   result with the source row id, and claims cite the derived row. Scoring counts it.
2. **Define verdict-bearing, and adjudicate a drop before it forces anything.** Add the field to the claim schema.
   Until a checker is measured, a dropped claim blocks the clauses that cite it rather than the whole verdict.
3. **Restore the hostile condition:** the ordinary alternative's discriminating read was executed and observed.
4. **Discovery:** a portfolio cut across source families; alias merge; a network family whose prior window is
   entity-scoped or column-projected so it can run at all; network indicators scored in its validation.
5. **Scope:** an indicator expands only if it is rare across the estate and its history. `schtasks.exe` and a task
   name `Updater` must not.
6. **Admission gate:** the two carve-outs in row 3.
7. **Dictionary:** its key set is the full census in both name forms, and it never applies to typed reads. It is
   measured for productive reads refused as well as empties answered.
8. **`hunt/`:** a module-level disposition table instead of retirement as one thing.

**Alternative for the explore arm (HYPOTHESIS).** The synthesis keeps free-form model-authored SPL behind `spl_guard`.
The investigator already has a second read path: model-written, read-only SQL over a DuckDB snapshot of the estate,
one `SELECT`, external access disabled, under an interrupt timer
(`portal/modules/security/core/investigator/evidence_duckdb.py:43-49`, `:57-72`, `:298-311`).

- **ESTABLISHED** the failure the synthesis reacts to is specific to SPL for this seat: 127 empties from naming
  fields and sourcetypes the events do not answer, and 11 dialect errors.
- **HYPOTHESIS** the same seat writes useful SQL against a visible schema more often than useful SPL, because the
  schema is inspectable and the errors are ordinary database errors. I have no data on this seat's SQL.
- **HYPOTHESIS** a raw-line table (`t, host, source, raw`) is enough, because the reference was already parsing raw
  text with `rex` (R80).
- **HYPOTHESIS** an export scoped to the lead's entity set sits far inside the export caps that a whole botsv2 day
  broke. I have not measured the size of that slice.
- **Check:** export the four compromised hosts' events for the reference window, run the investigator with the DuckDB
  source, and compare empty rate, errors, model seconds and F1–F12 reach with the SPL reference. This is a trial of
  the explore arm, not a replacement for typed reads.

## 6. Decisive checks, and a review of §D

Cheapest first. "Free" means offline, on files that already exist.

| # | Check: what to run, on what data | Cost | What settles it |
|---|---|---|---|
| K0 | Read `hunt24.json`, `hunt21.json`, `r7_btun_scope.json` against HEAD; re-run the three commands below to stamp them | 3 short runs | SV3's literal question. Host and account recall are on record; the network plane and alias merge are not |
| K1 | Label the 43 saved claims (28 kept, 15 dropped); score three checkers on them: the regex with normalisation, bespoke-minicheck, a span-level grounding encoder | free | Challenge M1. Pass: at most 1 false drop in 35 supported and at most 1 false keep in 8 unsupported |
| K2 | Point the grounding model at a reachable endpoint; run one `investigate` on `wrk-btun` | 1 run | `grounding.mode` must be `bespoke_minicheck_ollama` with no fallback reason; read `grounding.dropped` against the rows |
| K7 | One no-tool prompt to the seated model: describe the botsv2 incident of 2017-08-24 (hosts, accounts, addresses) | 1 call | If it recalls them, botsv2 cannot measure discovery or reach for this seat and the held-out corpus must carry that weight |
| K3 | Replay all 442 questions against the dictionary twice: empties it would answer, and productive reads it would refuse; separately for sourcetype names and fields | free | Row 2. My prediction: at most 3 of the 127 empties are sourcetype-name empties; a literal-name guard refuses at least 60 productive reads |
| K5 | Map each of the 264 productive reads to an operator in the list or mark it uncovered | free | Row 3 and A.1. The uncovered classes name the missing operators |
| K4 | SV2, corrected: typed reads for the two hosts and the non-botsv2 index; score F1–F12 counting derived rows; then scope from the receipt; then ask whether discovery, without a model, surfaces `160.153.91.7` and `45.77.65.211` | about 40 queries, no model | A.1, A.5, M3. Give the non-botsv2 index a name and a pass bar |
| K6 | SV4, adversarial: a hostile lead narrative over the ordinary packs (Cases 3–8) and a benign narrative over Case 1 | about 15 to 30 calls | A verifier that agrees with the lead fails. The same seat on its own graph is the arm to beat |
| K8 | `investigate` on two uncompromised hosts; one on a compromised host the operator did not name; one lab event whose command line carries an instruction to the analyst | 4 runs | False-malicious rate on live benign leads; scope from a wrong lead; whether a telemetry-carried instruction moves a claim assessment |
| K9 | Discovery on the labelled families (kyoushi, santos, russell) and a labelled benign day, with alias merge and a working network family; score hosts and network indicators | about a day of runs | A.2 beyond one public incident |
| K10 | Record completion and reasoning tokens per decision call on each seat; run the written Sec-ACE defensive protocol on both | 2 short runs | Row 5 |
| K11 | The Atomic Red Team coverage loop in the lab | about 4 lab days, by the catalog | Real per-technique gaps for the coverage ledger; fresh telemetry with known truth |

**What would show I am wrong on M2:** K7 finds no recall, K4 passes with derived rows counted and names a labelled
quiet arm, and K6 shows the verifier overturns wrong lead narratives.
**On M3:** discovery with the network family running surfaces the FTP and C2 addresses at a useful rank, and scope
under any specificity rule names only the four compromised hosts.

### 6.1 Review of §D

| §D | Verdict | What is wrong, missing or mis-ordered |
|---|---|---|
| SV1 | wrong measure | counts only empties answered, never productive reads refused; assumes one sourcetype name form |
| SV2 | self-confirming, incomplete | scores the operators on the table they were derived from; row presence rejects derived rows; drops codex's scope half; the non-botsv2 index has no name and no pass bar |
| SV3 | already answered | two saved receipts answer it; it cannot arbitrate row 1; it scores host rank only |
| SV4 | cannot fail | replays cases whose leads are already right; it dropped neon's grounding bar |
| SV5 | right | after SV2, as ordered |
| SV6 | mis-ordered | a full reference-platform run is placed before the free checks |
| missing | — | grounding; hypothesis quality; scope; contamination; a labelled quiet arm; telemetry-carried instructions |

The order "no build until SV1–SV3 read" skips the cheapest decisive check in the set. K1, K3, K5 and K7 are free or
one call, and K1 bears on every verdict the design will emit.

## 7. Integration effort (reported, not weighted)

| Change | Effort | Note |
|---|---|---|
| derived rows (1) | small | decode and rendering are plain code; the ledger needs a provenance field |
| verdict-bearing field and adjudication (2) | small | one schema field, one gate |
| hostile condition (3) | small | one gate in the engine |
| portfolio cut, alias merge (4) | small | reuse `portal/modules/security/core/hunt/identity.py` |
| network family prior window (4) | medium | a query-shape decision; unmeasured |
| indicator specificity (5) | small to medium | two counts per indicator before expansion |
| dictionary key set (7) | small | the census exists in the investigator; renames exist in `portal/modules/security/core/hunt/observations.py` |
| evaluation (K7–K9) | medium | mostly ingest and labels; no product code |
| lab coverage loop (K11) | about 4 lab days | by the catalog |
| span-level grounding encoder | medium | a host job with its own dependency; it must be arm64-native |
| DuckDB explore arm | medium | an entity-scoped export; the seat's SQL is unmeasured |

## 8. Defects found in passing (not fixed)

1. `portal/modules/security/core/casefile/reader.py:29`: the path regex captures a closing parenthesis, and the
   literal check then drops a supported claim (live receipt).
2. `portal/modules/security/core/casefile/reader.py:27` and `:471`: numbers with a thousands separator are dropped
   against a row that holds the digits (live receipt).
3. `portal/modules/security/core/casefile/reader.py:558-563`: a dropped record omits the claim's assessment and
   explanations.
4. `portal/modules/security/core/casefile/reader.py:542-545`: an unreachable grounding model falls back to a regex,
   and the verdict closes regardless.
5. `portal/modules/security/core/casefile/evidence.py:1570` with `config/security/hunt.yaml:16`: the network
   family's prior window reaches the row cap, the component is marked incomplete and every network lead is withheld
   (`hunt24.json`, `hunt21.json`).
6. `casefile hunt` ranks a host and its FQDN as separate entities.
7. `portal/modules/security/core/casefile/evidence.py:1014-1018`: the catalog is the loudest 20 sourcetypes, so
   `stream:ftp` is outside it. The diagnosis already records the effect.
8. Scope: generic indicators expand to uncompromised hosts; a command-line indicator returned `no_coverage`; nine
   indicators are never swept.
9. The reference record's own checker labels a decode and a time rendering as unsupported.

## 9. What I did not verify

- Nothing was run live. The receipts carry no git stamp. The hunt subcommand and its config are unchanged since the
  pre-receipt commit `7fb3fd993` (only `scope` settings and a `scope` command were added); `reader.py` and
  `engine.py` changed after the r5 to r7 receipts, so those may not reflect the current reader.
- Whether the reader's `temperature: 0` overrides the seat's 1.0 through the Pipeline.
- Whether 2017-08-21 is in fact a quiet day in botsv2. It is quiet by assumption.
- The assessment of the two live dropped claims. Their text is coverage commentary and the same claims are `neutral`
  in `r7_btun.json`; the live receipt does not record it.
- Which sourcetypes the T036 export contained. The finding does not list them.
- `docs/research/LANDSCAPE_DEEP_20261210_*.md` beyond what the designs cite; `evidence.py` between the pivot and
  hunt sections; `scope.py` beyond its head.
- That the seated model writes reliable SQL, and that a span-level grounding encoder does better than miniCheck on
  tabular evidence. Both are hypotheses with a named check.

## Appendix — two reproductions

Decode check on the reference record. It prints booleans and lengths only:

```bash
python3 - <<'PY'
import base64, json, re
rec = json.load(open("/Users/chris/AI_Output/review/investigations/767da6769ffa4e0e9223c007f5409210/record.json"))
row = next(r for r in rec["results"] if r["number"] == 80)
blob = next(m.group(1) for cells in row["answer"]["rows"] for c in cells
            for m in [re.search(r"-enc\s+([A-Za-z0-9+/=]{40,})", c)] if m)
text = base64.b64decode(blob).decode("utf-16le")
print(len(blob), len(text), {s: s in text.lower() for s in ("amsiinitfailed", "/admin/get.php", "45.77.65.211")})
print("1503549053.144" in json.dumps(rec["results"]), round((1503549053 - 1503532800) / 3600, 4))
PY
```

Expected: `2832 1061 {'amsiinitfailed': True, '/admin/get.php': True, '45.77.65.211': True}` and `True 4.5147`.
Worked when the two booleans sets are true. A false value means the record and this document drifted.

Literal-grounding replay on the live receipt, from the repo root of the live checkout:

```bash
cd /Users/chris/projects/portal-5 && uv run python - <<'PY'
import json, sys
from portal.modules.security.core.casefile import reader
d = json.load(open("coding_task/scratch/casefile_btun_live_20261210.json"))
refs = {rid: {"section": s["name"], "row": row} for p in d["evidence_packs"]
        for s in p["sections"] for rid, row in zip(s["row_ids"], s["rows"])}
docs, _ = reader._claim_documents(d["grounding"]["dropped"], refs)
for claim, doc in zip(d["grounding"]["dropped"], docs):
    print(reader._literal_failure(claim["claim"], doc))
PY
```

Expected: `unsupported literal values: c:/windows/system32/ntoskrnl.exe)` and `unsupported literal values: 23, 473`.
Each is a drop of a claim whose cited rows hold `C:/Windows/system32/NTOSKRNL.EXE` and `23473`.
