# Challenge — local security analyst synthesis (grok, 2026-12-10)

**Seat:** grok. **Synthesis under challenge:** `coding_task/generated/SYNTHESIS_SECURITY_ANALYST_20261210.md` in the live checkout (66 lines). **Originals:** `docs/research/DESIGN_SECURITY_ANALYST_20261210_{codex,neon,deepseek-flash}.md`. **Diagnosis:** `docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md`.

No product code was edited. No live stack, lab, Splunk, or model endpoint was run. Counts below come from files already on disk.

Tags: **ESTABLISHED** means a receipt, a `file:line` in this tree, or a publication cited here. **HYPOTHESIS** means an inference the named check would settle.

## Verdict

Keep the skeleton in synthesis §A: typed reads instead of model-authored SPL, a shared row-cited ledger, a code-owned three-way verdict, Zircolite as one bit, and fresh-session challenge retired only as a default pending a bias check. That skeleton matches the diagnosis's split between mechanical pivots and the four judgements the model still has to make (`DIAG_SECURITY_INVESTIGATION_20261210.md:128-140`).

The synthesis is the wrong *control document*. It freezes discovery on a check the incumbent already passes for a narrow reason, it hangs three different decisions on that check, it adopts an admission rule with the wrong cost pool, it collapses two real seats into one family, and it authorizes a build before any benign lead or ordinary-versus-hostile measurement. The objective (proactive discovery, hypotheses, evidence, pivots, scope, defensible conclusions) is still the right objective. SV1–SV3, as written, prove a faster evidence pump.

## B. Row calls

| # | Issue | Call | Why, in one line |
|---|---|---|---|
| B1 | Retire `bully/` + `hunt/` | **premature**, and the survival test is **wrong** | Deletion-after-live-pass is the right conservatism. "No live evidence either way" is false, and SV3 does not measure those generators. |
| B2 | Schema knowledge | **right** on order, **wrong** on the kill | Dictionary before Auto-Prov matches T032 and the diagnosis. SV1's "<30% drops the dictionary" measures the retired SPL path. |
| B3 | Hypothesis admission | **premature** | Diagnosticity is the right gate once two explanations exist. It does not bound the 313 off-pivot questions, and it is the wrong gate on the first identity read. |
| B4 | Extra discovery channels | **premature** | Holding Malcolm, TSFM, and EG2 out of the first build is right. "Add one only after an SV3 miss" never fires, because SV3's kill is already missed on disk. |
| B5 | Seats | **wrong** as a consensus, **premature** as a freeze | One resident at a time on 64 GB is right. "One family" is not what the three designs agreed, and it drops the seat that already decodes JSON at temperature 0. |
| B6 | Evaluation ground truth | **premature** | Row-presence scoring is right and must name which strings are allowed to be absent. One held-out corpus plus the botsv2 pair drops the benign-lead and wrong-lead checks that decide whether the analyst is useful. |

### B1 — retirement

`bully/` is 26,558 Python lines across 59 files and `hunt/` is 31,783 across 40 (counted in this worktree). The synthesis's "~50k" is the right order of magnitude.

There is already live evidence, in two directions:

- **ESTABLISHED.** `results/security_casefile/hunt24.json` (window 2017-08-24 00:00–12:00Z, 12 queries, 9.1 s, 0 model calls) ranks `wrk-klagerf` 1, `wrk-btun.frothly.local` 2, `wrk-btun` 3, `mercury` 5, user `service3` 10. `hunt21.json` (2017-08-21 00:00–12:00Z, same cost shape) emits **0** leads while still reading 962 process-aggregate rows. T001 restates the anchor scores: hunt24 6/12, hunt21 0/12 (`docs/findings/TRIAL_T001_VIGIL_SOC_20261210.md:33-34`).
- **ESTABLISHED.** The older notables path located 3 of 15 botsv2 steps at top-50 (`docs/hunt/OPEN_PROBLEM_INDEX.md:41`; `docs/research/LANDSCAPE_DEEP_20261210_flash.md:37`) after reading 0.117% of the index (`docs/hunt/INSTRUMENT_AUDIT_BOTSV2.md:148`).

Those are different instruments. `casefile hunt` ranks current-versus-prior CIM aggregates (`portal/modules/security/core/casefile/evidence.py:1716-1766`, queries at `:1442-1478`). Notables generators are a sampled source-centric scoreboard. SV3 runs `casefile hunt` and §B then says a generator survives only if that run "shows it contributes rank". A pass does not show that a notables generator contributed. A fail does not show that it cannot. Codex's position is the one that matches the code: keep the generator *concepts* as candidate producers and require a precision/recall review of those producers (`DESIGN_SECURITY_ANALYST_20261210_codex.md:35`). Neon and deepseek's "demote or discard the orchestration" is right for the flat sampler. The synthesis's compromise (retire later) is fine as a deletion policy and wrong as a measurement policy.

The hunt24 receipt also shows what a pass of SV3 would bless. See §D.

### B2 — schema

**ESTABLISHED.** T032 stopped because an LLM-synthesized map had no validation contract, and because `tstats` cannot see raw extracted fields (`docs/findings/SECURITY_T032_20261210.md:7-18`). The diagnosis's change to that trial is sharper: F3–F5 needed `stream:ftp` on the sensor, keyed by an IP a traffic row already held, not a synthesized field map (`DIAG_SECURITY_INVESTIGATION_20261210.md:177`). Codex's "unknown stays unknown until a sample is checked" (`DESIGN_…_codex.md:33`) and deepseek's dictionary-as-guard (`DESIGN_…_deepseek-flash.md:159-166`) agree with that. Neon's Auto-Prov step is a published pattern (arXiv:2603.17100, cited by neon) and is **HYPOTHESIS** on this estate (`SECURITY_T032_20261210.md:19`). Dictionary first, model maps only after a row-verified check on an unseen index: **right**.

The "why" is not. SV1 replays 442 model-authored questions and drops "the dictionary lever" below 30%. The adopted architecture has already removed model-authored SPL from the default path (§A.1). A dictionary that explains few of those 127 empties would falsify deepseek's claim that the dictionary *deletes that class* (`DESIGN_…_deepseek-flash.md:365-366`, V4 at `:502-511`). It would not falsify the dictionary as the guard on typed operators, which is the role §B assigns it. Deepseek's own pass bar was "≥60% of empties name a sourcetype or field the dictionary would call absent", with fail only under 30%, and with three labels (present / absent / not named). The synthesis keeps the fail threshold, drops the pass bar, and drops the three-way label. Empties that name a sourcetype the estate *does* contain are reasoning failures (`DIAG_SECURITY_INVESTIGATION_20261210.md:75`: 39 other named sourcetype, 38 no sourcetype, 23 Windows event sourcetypes, 15 `stream:`). Those still need a menu the operator can see. They are not a reason to skip the guard.

`stream:ftp` USER/PASS live in `_raw`, not as indexed fields (deepseek risk 7, `DESIGN_…_deepseek-flash.md:613-616`). A metadata dictionary will not parse them. The operator needs a per-sourcetype parser. That is the piece of Auto-Prov that survives even if synthesis is deferred. **HYPOTHESIS** until SV2 shows the FTP transcript operator returning USER/PASS with row ids.

### B3 — admission

Deepseek's rule: code admits a hypothesis only when the plan contains an operator whose expected output differs between two explanations (`DESIGN_…_deepseek-flash.md:226-233`), citing Heuer's diagnosticity and PEAK's testability. That is the strongest of the three *once two explanations exist*. Codex's "falsifiable claim with expected evidence and counterevidence" (`DESIGN_…_codex.md:8`) is the right gate on the first hop, before a second explanation is honest. Neon states PEAK/ABLE and does not refuse a plan in code.

The synthesis's reason — "the only proposal that bounds off-pivot questions structurally (313/442)" — does not follow from the diagnosis.

**ESTABLISHED.** 313 of 442 questions do not name a case-1 pivot. Their role split is challenge 194, follow 63, investigate 53, connect 3 (`DIAG_SECURITY_INVESTIGATION_20261210.md:83`). The 194 are the fresh-session challenge the synthesis already retires in §A.3 (248 challenge queries, 15,155.3 model-seconds, `:69`). An admission test never sees them. The 63 are follow-sessions, which §A.6 also replaces, and which are where F4 and F5 first appear (`:193`). The 53 are estate questions during investigate. A diagnosticity test on a hypothesis ledger does not decide which host the localiser opens.

Deepseek §3.2 lever 2 makes the same over-claim ("targets … most of the 313"). The synthesis adopted the over-claim and dropped the author's own limit: Heuer's matrix assumes a static flat evidence set and cannot represent subordinate argumentation (`DESIGN_…_deepseek-flash.md:307,576`). Forcing a discriminating operator *before* identity resolution refuses the read both explanations need. Host→IP is that read (`DIAG_SECURITY_INVESTIGATION_20261210.md:131`, F1). **HYPOTHESIS:** a local model asked for a discriminating operator on the first pack will refuse O1 or name a fake pair. The check is in §D.

### B4 — extra channels

Holding Malcolm, Chronos/Timestral, and the EG2 conformal funnel out of the first build is right. Malcolm's API latency and parity with `stream:*` are unmeasured (synthesis §C; neon states the same at `DESIGN_…_neon.md:269`). T036's 36 Zircolite matches have unmeasured precision, including high-volume rules such as `Failed Logon From Public IP` (`docs/findings/TRIAL_T036_ZIRCOLITE_20261210.md:67-71`). TSFM residual recall on this estate is **HYPOTHESIS** (`docs/research/TRIAL_CATALOG_20261210.md` T005).

The trigger is wrong. "Add a channel only for a named SV3 miss" uses the incumbent `casefile hunt` as the miss detector. That hunt already places compromised hosts in the top 10 (B1). Under the synthesis's kill line there is no miss, so beacon regularity, peer rarity, and auth fan-out never join the rank. hunt24's top of the board is one feature: `H-PROC-NEW-IN-7D`. Rank 4 is `wrk-aturing`, an ordinary Tor host in the diagnosis (`DIAG_SECURITY_INVESTIGATION_20261210.md:118`). Codex's portfolio cut — keep generator families separate so one noisy detector cannot monopolize the budget (`DESIGN_…_codex.md:35,39`) — is the design that matches this receipt. Neon already grades the 36 rules offline, with zero new queries, before fusion (`DESIGN_…_neon.md:200-203`). That grade is absent from §D.

### B5 — seats

The three designs do not agree on one family.

- Codex: one planner, optional skeptic only when coverage is complete and the decision would change (`DESIGN_…_codex.md:45`).
- Neon: one resident `Qwen4-35B-A3B-oQ4e-mtp`, plus a clean-context artifact worker, at most two calls per case (`DESIGN_…_neon.md:96-99`).
- Deepseek: decision calls on `hunt-reasoning`, narrative on `security-investigator` (`DESIGN_…_deepseek-flash.md:431`).

**ESTABLISHED** from `config/portal.yaml`:

- `security-investigator` is `Qwen4-35B-A3B-oQ4e-mtp`, `context_limit: 262144`, `temperature: 1.0` (`:2997-3005`). The reference record used that model at temperature 1.0, `top_p` 0.95, `top_k` 20 (`DIAG_SECURITY_INVESTIGATION_20261210.md:85`).
- `hunt-reasoning` is `gemma4:26b-a4b-it-qat-ctx8k-hunt`, `context_limit: 8192`, `temperature: 0.0`, because the hunt parses JSON (`:3014-3034`).

"All agree no parallel teams" is true of the 24 challenge sessions. It is not agreement on weights, context, or temperature. One resident *at a time* on 64 GB is the constraint neon states (20.9 GiB for the Qwen seat, `DESIGN_…_neon.md:180`) and it is the right memory rule. Putting both the JSON decision and the narrative on the 262k temperature-1.0 seat drops the contract that exists so hunt answers parse. T020 already returned "blocked — unproven; keep the incumbent" on widening `hunt-reasoning` (deepseek's reading of that finding, `DESIGN_…_deepseek-flash.md:104-106`). Keeping the 8k temperature-0 *call shape* is compatible with one resident if the weights are whatever is already loaded; swapping the Gemma seat out without a parse-rate measurement is a new hypothesis. The skeptic is SV4's question. Folding it away in §B before SV4 contradicts §C.

### B6 — evaluation

Row-presence scoring is the right response to the diagnosis: `get.php` and `amsi` / `amsiInitFailed` occur in zero result rows (`DIAG_SECURITY_INVESTIGATION_20261210.md:91,271`). F7's gradeable part is the IP and the beacon table. F6's gradeable part is the `-enc` blob plus a code decode stored as a derived row. A derived decode is not "a row the estate returned". If the scorer accepts only raw rows, the decode operator everyone adopted cannot pass. The synthesis mentions the URL path in the evaluation cell and leaves SV2 as "F1–F12 by row presence" with a kill at `<8/12`. Those two sentences will be implemented differently by two readers.

Deepseek's anti-tuning rules (§6.3: freeze before E1, one corpus never used to choose a parameter, report per lead, a verdict right for the wrong reason does not score) are the part worth adopting. The synthesis adopts the slogan and the smaller corpus. Dropped from the pre-build set: deepseek V3's two benign leads and one wrong-named lead (`DESIGN_…_deepseek-flash.md:489-499`), neon's log-ablation before a benign label (`DESIGN_…_neon.md:210-213`), and any instrument other than botsv2 plus one unnamed held-out corpus. SV2's "one non-botsv2 index" has no fact sheet. A clean `ABSENT` on every operator is a pass under "executes cleanly" and teaches nothing about generalization. The index used to edit operators cannot also be the held-out corpus (deepseek rule 2).

**ESTABLISHED** limit on "botsv2 quiet": `docs/BULLY_REVIEW_STATE.md:80-81` records `botsv1_botsv2_unexcluded_index_seconds: 0`. A second botsv2 window with no case-1 anchors is not a benign corpus. hunt21's 0 leads is a property of this ranker on that 12-hour window, not a labelled quiet estate. Neon pointed at AIT-LDS for the benign arm (`DESIGN_…_neon.md:231`). That corpus is catalogued as T024. The synthesis's attack/quiet pair does not replace it.

## What was dropped or reinterpreted

### From the originals, silently

| Dropped or narrowed | Better source | Matters to the objective? |
|---|---|---|
| Scope runs from an evidenced indicator, before the verdict | Codex says both things. Line 11: expand only from evidenced indicators. Line 41: a read of a newly evidenced host does not wait for a verdict. Line 51: make scope an automatic follow-on for a supported malicious case. The synthesis took line 51. The diagnosis supports lines 11 and 41: phase 1 forbids pivots, `investigate()` does not call scope (`DIAG_…:148,163`), and `engine.py:382-385` offers scope only when `verdict == "malicious"`. Follow slots 5–6 are where F4 and F5 first appear (`DIAG_…:193`). | **Yes.** A hostile-first scope investigates the lead you already believe. The FTP depth and the second host's process rows were bought by reads that happened before a finished verdict. |
| Identity is part of the rank, not a later join | Deepseek risk 6 (`DESIGN_…_deepseek-flash.md:609-612`). hunt24 stores `wrk-btun` and `wrk-btun.frothly.local` as ranks 3 and 2, and the same split for klagerf, aturing, mercury, venus. | **Yes.** Top-10 of entities is not top-10 of hosts. Scope and coverage double-count. ORTHRUS is named in the landscapes and used by nobody as a concrete identity operator. |
| Generator portfolio, disagreement preserved | Codex (`DESIGN_…_codex.md:35,39`). | **Yes**, for proactive discovery. One new-process counter already monopolizes hunt24. |
| PARTIAL taints the claim that depends on it, not the run | Deepseek R2 and the HOSTILE clause (`DESIGN_…_deepseek-flash.md:253-259,266-267`). | **Yes.** §A.4 also says any truncated / budget-stopped result yields `insufficient`. §C then flags INSUFFICIENT saturation as unsettled. The saturating rule is already adopted. hunt24 marks `network_traffic` incomplete because the prior window hit `row_cap` 10000 (`baseline_rows.network_traffic.prior_7d: 10000`). Under the saturating rule that estate verdict is `insufficient` before a model starts. |
| Temperature-0 JSON decision versus temperature-1.0 narrative | Deepseek §7, and the seat that exists (`portal.yaml:3005` vs `:3030`). | **Yes**, for reliability of the "small decision calls". |
| Optional skeptic held until SV4, not deleted in §B | Codex; neon's highest uncertainty (`DESIGN_…_neon.md:263`). | **Yes.** §A.3 says the 24 sessions "are retired". §C says confirmation bias is open. Both cannot be the architecture. |
| Benign requires the localiser's other candidates refuted or named `UNREAD` | Deepseek BENIGN clause (`DESIGN_…_deepseek-flash.md:254-257`) and the separate estate object (`:272-280`). | **Yes**, for the estate conclusion. §A.4's "positive ordinary evidence + coverage" can clear one host while unread leads remain. |
| Two benign leads and one wrong lead before build | Deepseek V3. | **Yes.** This is the precision and pivot test. It is not in SV1–SV3. |
| Grade the 36 Zircolite rules against the attack steps, offline | T036 `:71`; neon V2(a). | **Yes**, before the bit is allowed to move rank. |
| Do not port `_hostile_majority` / ungrounded `_step_tally` | `challenge.py:329-335` (ordinary acts when any step is broken), `_verdict` at `:517-525` (`_counted` for the case vote, `_step_tally` for the steps). Approach note states the same defect (`docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md:15-17`). Codex requires one counted set for both (`DESIGN_…_codex.md:51`). | **Yes**, as a constraint on the replacement. "Replace `challenge.py`" does not say the tally bug stays buried. |
| Vulnintel stays off the default verdict path | Codex (`DESIGN_…_codex.md:53`), because `vulnintel_mcp.py` calls remote endpoints. | **Yes** for the zero-cloud constraint. Not a capability gain. Easy to violate if the new analyst "uses the MCP fleet". |
| Three hunt entry modes stay distinct (baseline, hypothesis, detector-led) | Codex, citing PEAK (`DESIGN_…_codex.md:8,71`). | **Moderate.** An operator who arrives with a hypothesis has no entry in §A. The objective includes hypothesis development, not only alert-free ranking. |
| Human disposition is demote-only and is the only writer of strong memory | Neon ledger (`DESIGN_…_neon.md:105-109`); Vigil pattern, rejected as a base by neon and deepseek, kept as a pattern. | **Moderate** for a second run, **no** for the first demonstration. The diagnosis says a ledger would not have created the missing `stream:ftp` rows (`DIAG_…:183`). Dropping memory from v1 is acceptable if it is named. It is not named. |
| Stopping rule is "no open clause can change", budget is a ceiling | Deepseek §3.4 (`DESIGN_…_deepseek-flash.md:395-400`). | **Moderate** for cost. §A.4 makes budget-stopped mean `insufficient`, which fixes the casefile finishing `malicious` with gaps (`DIAG_…:201`). It does not stop the run when more reads cannot change a clause. |
| Artifact worker for bulky decode, same weights, clean context | Neon (`DESIGN_…_neon.md:98`); T048 measured the pattern on picoCTF and returned unproven for security packs (`docs/findings/SECURITY_T048_20261210.md`, as cited by the designs). | **No** as a first build. Code decode (S11 below) matters more than a second context. |

### In the research, and in none of the four documents as a scheduled check

| Research | Why it matters |
|---|---|
| **Detection coverage, T055.** Atomic test in the lab, then "logged / alerted / absent" against the estate (`TRIAL_CATALOG_20261210.md` T055). | The coverage ledger cannot tell `ABSENT_NO_SOURCETYPE` from "the attack did not do this" unless some technique is known to have been present and is scored logged-or-not. None of the designs schedule that. It is the honest denominator for operator absence. **Matters.** |
| **Search + sandbox, not decode-into-context.** Splunk conf26: 3/3 versus 0/3 at ~20× fewer tokens (`LANDSCAPE_DEEP_20261210_flash.md:110`, S11). Neon cites it. The synthesis puts "decode" in the operator list and never says the model is forbidden to cite an in-weights decode. The reference's `get.php` claim is that failure mode (`DIAG_…:91`). | **Matters.** The citable decode is the code artifact, with the source row id attached. |
| **No IOC from model memory (SHERLOCK).** `LANDSCAPE_DEEP_20261210_flash.md:53`. | Same defect as the previous row. Citation of a row id does not stop a string that never appears in the row or the derived artifact. |
| **Decision-calibrated seat class, T038.** Temperature-0 JSON, calibration measured on Portal verdicts (`TRIAL_CATALOG_20261210.md` T038). | This is the research backing for keeping `hunt-reasoning`'s contract. The synthesis's one-family call does not engage it. **Matters** for B5. |
| **atomic-evtx de-artifacting.** Models recognize Atomic Red Team tool names; the corpus ships a benign control (`LANDSCAPE_DEEP_20261210_flash.md:116`). | botsv2 facts are full of famous names (`nc.exe`, `psexec.exe`). Row-presence scoring on those names does not show the analyst can work when the names are ordinary. Neon mentions the benign control; nobody makes de-artifacting a rule. **Matters** for the held-out corpus, not for SV2. |
| **Cotool's 59 botsv3 questions** (`APPROACH_COMPLIANCE_HUNT_20261208.md:53`). Guided question-answering, frontier scores around 65%, no open-weight row. | A cheap reach check on a second estate with a published answer key. It is not an open-day hunt, and the approach note says so. Using it as the "held-out corpus" would narrow the objective. Scheduling it as a reach instrument beside the open day would not. Nobody did. **Moderate.** |
| **ProvICS: no single modality caught all 32 events; three-modality fusion caught 32/32** (`LANDSCAPE_DEEP_20261210_flash.md:104`). | External support for codex's portfolio, on a different domain. **HYPOTHESIS** that it transfers to Splunk. It argues against freezing a one-feature ranker. |
| **Actaeon's small-model cliff** (7B found 0/4 and a 4B found 1/4 planted threats, `LANDSCAPE_DEEP_20261210_flash.md:54`). | Supports staying on the 26B/35B seats. Consistent with B5's "do not add a small classifier". Not a reason to merge the two seats. |

Dropped concepts that do **not** matter to this objective: Vigil as a runtime base (T001 is unproven; see SV6), LogLM weights (licence-gated, T046), Hayabusa as a second Sigma engine, GNNs (KAIROS), MISP/OpenCTI, Caldera, and a compounding memory store on the first demonstration.

## A. Where agreement is a blind spot

1. **Typed operators as the default read path — keep, and label it partially established.** The diagnosis's deterministic column is **ESTABLISHED** for F1–F12 once a pivot is known (`DIAG_…:128-136`). Completeness of any finite library on a technique nobody wrote an operator for is **HYPOTHESIS** (deepseek risk 2). `<8/12` on two botsv2 hosts does not measure that. The `--explore` arm is the right escape (all three; deepseek is the one that says it is the only route to a new mechanism).

2. **"The model never reads volume" — right as a refusal, under-evidenced as a discovery system.** Cyber Defense's best frontier model recalled 3.8% of malicious events on raw logs (arXiv:2604.19533, cited by all three and by `APPROACH_COMPLIANCE_HUNT_20261208.md:49`). SOCBench's frontier false-positive rates on benign traffic are 36–86% (`LANDSCAPE_DEEP_20261210_flash.md:59`). Neither paper measured this seat or these aggregates. Codex tags local top-k as **HYPOTHESIS** (`DESIGN_…_codex.md:72`). hunt24 shows that one prior-window process-novelty aggregate *does* surface the compromised hosts and also surfaces an ordinary host, splits identities, and leaves `network_traffic` truncated. Adopting "bounded aggregates scored by rarity" as if that receipt were the design over-claims what was measured.

3. **Retiring the 24 challenge sessions — cost is established, accuracy is not, and §A states it as done.** 15,155.3 model-seconds re-derived pivots already in slots 0–8 (`DIAG_…:69,81,189`). That kills "more sessions" as the depth strategy (`DIAG_…:181`). It does not measure whether a verifier who sees the lead's graph rubber-stamps cases 3–8. Neon says this is the highest uncertainty (`DESIGN_…_neon.md:263`). The honest status is: off by default, restored if SV4 fails. §A.3's "are retired" is ahead of the evidence.

4. **Code-owned `malicious` / `benign` / `insufficient` — the strongest convergence, and it should stay.** **ESTABLISHED** defect: `_decision_failures` on a malicious proposal checks citations, explanation weight, and a grounded malicious behaviour claim (`engine.py:114-133`). It does not read `grounding.passed`. The report stores that audit (`engine.py:377`) and still assigns `malicious` when `decision_failures` is empty (`engine.py:337-343`). `grounding["passed"]` is true only when every checked claim is kept (`reader.py:569`). The diagnosis's receipt closed `malicious` with `grounding.passed: false` and 9 of 11 claims grounded (`DIAG_…:144`). R1 (a dropped verdict-bearing claim forces `insufficient`) is the fix. Apply it on a named receipt. Do not bundle it into the dictionary threshold.

5. **Zircolite as one cheap bit — right, and not yet graded.** Speed is **ESTABLISHED** (170,572 events, 36 rules, 55.5 s total, while `risk_hunt` died on the export cap; `TRIAL_T036_ZIRCOLITE_20261210.md:67-70`). Precision is not. Using the bit in a rank before the offline grade repeats the hunt24 failure mode with a second noisy feature.

6. **Shared row-cited graph — keep.** The expensive repeat was a new SPL string aimed at a known fact, not a duplicate string: 440 of 442 questions were unique (`DIAG_…:79`). The graph is how verification stops re-deriving. It is not, by itself, how ordinary-versus-hostile stays accurate.

## Drift, and who decides

The objective is an analyst. The build gate is "no build until SV1–SV3". Those three checks are a dictionary replay of the old questions, typed reads of two named compromised hosts, and the incumbent ranker. Hypothesis quality, pivot-before-verdict, benign false alarms, and ordinary-versus-hostile sit at SV4 or nowhere. That is the implementation gap (empty SPL, missing `stream:*`, shallow casefile) promoted to an architecture. The diagnosis already separated those jobs (`DIAG_…:7-13`: the reference had no lead; the casefile had one host). A design that passes SV2 and the existing hunt24 receipt can still be a faster casefile.

Division of work, as it should be, taken from the diagnosis's judgement list (`DIAG_…:138`) and deepseek's table (`DESIGN_…_deepseek-flash.md:332-339`):

| Owner | Work |
|---|---|
| Code | Census, dictionary guard, operator execution, decode, row ids, truncation flags, identity collapse, coverage ledger, admission of a plan once two explanations exist, verdict, citation. |
| The local model | Which ranked lead to open; which explanation to test; whether a row set is ordinary or hostile (Tor, sinkhole, SSH noise, port 135, mercury 4625); what a code-decoded script means; the narrative, citing row ids. |
| The human, through `review_mcp` | Whether the case is real, and the scope of any benign disposition. |

§A.1 says the model chooses which operators to run, and §A.2 says discovery finishes before any model. Both can be true. The failure mode is implementing "small decision calls" as another threshold, because every pre-build check is no-model and the four judgements have no receipt. Temperature 0 and a JSON schema are what make those calls small. A 262k temperature-1.0 narrative seat is the wrong place for them (B5).

A different shape is not required. Layers of deterministic discovery, typed reach, a ledger, and a code verdict are the right shape. The wrong parts are the scope trigger, the single-feature rank, the admission rule's scope, the seat collapse, and the validation order.

## D. What is wrong, missing, or mis-ordered

| Check | Verdict on the check | What is wrong |
|---|---|---|
| SV1 dictionary replay + R1/R2 | **Mis-bundled.** R1/R2 are free and decisive. The 30% rule answers a different question than the one §B uses the dictionary for. | Split them. Keep deepseek's three labels. A low absent-share drops the "dictionary deletes the 127" claim only. |
| SV2 typed reads, `<8/12` | **Right experiment, wrong score sheet.** | State F7 as IP and port, F6 as blob plus derived decode, and require `wrk-btun` and `wrk-btun.frothly.local` to collapse. The extra index needs a named fact or it is not a result. |
| SV3 incumbent hunt, top-10 or quiet≈attack | **Wrong instrument, and already readable.** | It does not implement §A.2. Its kill ("discovery stays model-led") would abandon the adopted aggregates because a different ranker failed. On the receipts it does not fail, and a pass would freeze a one-feature ranker. It is also the survival test for notables (B1) and the trigger for new channels (B4). Three decisions, one proxy. |
| SV4 shared-graph verifier | **Necessary, mis-ordered, and confounded.** | Build is allowed after SV3, so the accuracy question is post-build. Pre-challenge rows may lack the ordinary-explanation evidence; a flip to `malicious` is then missing evidence, not bias. The kill is one-sided (two ordinary flips). False `benign` and universal `insufficient` are not kills. |
| SV5 dictionary on botsv3 or Zeek | **Right, and it must not tune the held-out corpus.** | Run it as a development index. Hold a different corpus for the score. |
| SV6 Vigil head-to-head | **Right as a reference, wrong as "before the architecture is final".** | T001 is **ESTABLISHED** unproven: harness committed, Vigil columns empty (`TRIAL_T001_VIGIL_SOC_20261210.md:1-4,36`). Desk rejection by neon and deepseek is not evidence. The casefile side of the comparison already exists (the four rows in that finding). SV6 should add the Vigil arm only. It should not gate operator work. §C's "before the architecture is final" contradicts "no build until SV1–SV3" unless the build is disposable. |

### Ordered decisive checks

These replace SV1–SV6 as the order of decision. Live commands are for the orchestrator. The first check is a read of receipts this seat already summarized.

**C0 — Read the ranker you were about to re-run. Free. Already done against these paths; re-read if the files move.**

```bash
python3 - << 'PY'
import json
from collections import Counter
for name in ("hunt24", "hunt21"):
    d = json.load(open(f"/Users/chris/projects/portal-5/results/security_casefile/{name}.json"))
    hy = d.get("hypotheses") or []
    print(name, "leads", len(hy), "incomplete", d.get("incomplete_components"),
          "network_prior_rows", d["baseline_rows"]["network_traffic"]["prior_7d"])
    for h in hy[:12]:
        q = Counter(s.get("query_id") for s in h.get("hypotheses") or [])
        print(f"  {h['rank']:>2} {h['entity_type']} {h['entity']} {dict(q)}")
PY
```

Worked, this seat, 2026-12-10: hunt24 has 26 leads, `network_traffic` incomplete, prior-window network rows at the 10000 cap; ranks 1–5 are `wrk-klagerf`, `wrk-btun.frothly.local`, `wrk-btun`, `wrk-aturing`, `mercury`, all on `H-PROC-NEW-IN-7D` except where later ranks switch to auth pairs. hunt21 has 0 leads, the same incomplete network component, 962 process rows in window. A different print means the file moved.

Settles: SV3's kill ("compromised host not top-10, or quiet ≈ attack") is already false on these two files. It does not settle usefulness. Usefulness fails if, after collapsing `host` and `host.frothly.local`, an ordinary host remains inside the top 5 **and** the opened lead's pack still cannot see `stream:*` because `network_traffic` was the truncated component. That second half is C2.

**C1 — R1 on one named receipt. Free. Do this before any dictionary work.**

Receipt: `/Users/chris/projects/portal-5/coding_task/scratch/casefile_btun_live_20261210.json` (the diagnosis's receipt: `verdict` `malicious`, `grounding.passed` false, 9/11). Do not substitute `results/security_casefile/r7_btun.json`, which T032 describes as a different grounding fraction (`docs/findings/SECURITY_T032_20261210.md:20`).

Apply: if any verdict-bearing claim is in `grounding.dropped`, the stored verdict must become `insufficient`. Worked: the diagnosis already records the drop, so R1 flips this receipt. Confirm the dropped text. If the dropped claim is the network-destination sentence and C2's host→IP plus sensor profile would have supplied those rows, R1 costs one operator. If the dropped claim is the in-weights URL, R1 is the gate and the operator will not "recover" it.

**C2 — Operator reach, with a written score sheet. ~40 read-only queries, no model. This is the depth claim.**

Window `botsv2` 2017-08-24 00:00–12:00Z. Leads: `wrk-btun`, then `wrk-klagerf`. Operators limited to host→IP, sensor sourcetype by that IP, process command lines with a code base64/UTF-16LE decode stored as a derived row, FTP transcript, stream:tcp min/max `_time` by src for 45.77.65.211, 4648/4624 by user, 4720/4732 by account.

Pass: at least 8 of the 12 facts under this sheet, at most 40 queries — F7 scores the IP and port only; the path `admin/get.php` scores only if the code decode emitted it and cites the source row; F6 scores the `-enc` blob plus that derived row; `wrk-btun` and `wrk-btun.frothly.local` are one entity. Fail: the failed fact names the missing operator, or the two host strings remain two entities. A pass here is plumbing. It is not the analyst.

**C3 — Two benign leads, no model for the reads, model only if a verdict is produced. The check SV1–SV3 skip.**

Hosts the diagnosis already called ordinary: `wrk-aturing` and the mercury 4625 pattern (`DIAG_…:118,125`), plus one wrong-named lead (`wrk-klagerf` opened as if it were the only host, which is what hunt24's rank 1 invites). Pass: zero `malicious` on the ordinary leads; the wrong lead's receipt either cites the true peer (`wrk-btun` / `billy.tun` / `service3`) or names it `UNREAD`. Fail: any `malicious` on an ordinary lead. That failure means precision is the constraint, and rarity ranking does not get to be the discovery system until it is recalibrated. This is deepseek V3, and it belongs before a build, not inside SV4.

**C4 — Dictionary replay, three labels, claim narrowed.**

One live `metadata` + `fieldsummary` pass, then the 442 saved questions classified present / absent / not named. Report the absent share of the 127 empties. Below 30% absent: drop the sentence "the dictionary deletes the empty class". Do not drop the operator guard. Also report how many of the 15 `stream:` empties are "sourcetype absent" versus "sourcetype present, question wrong". The second bucket is the menu problem, and it survives either percentage.

**C5 — Shared-graph verifier, only after C2 has a pack, and only with the confound named.**

Use the pre-challenge rows for cases 1–8. Before scoring bias, list whether each ordinary case's disconfirming rows (Tor mirrors, sinkhole, GROWLER as 10.0.1.1, loopback 4625) are in that pack. If they are absent, a `malicious` flip is a coverage failure, and the fix is the read, not a second investigator. Kills: two or more ordinary cases flip to `malicious` when the disconfirming rows were present; any case-1 hostile pack flips to `benign`; every case returns `insufficient`. A kill restores a budgeted skeptic (codex), not the 24-session roster.

**C6 — Zircolite grade, offline, from the T036 output already saved.**

Grade the 36 matched rules against the botsv2 attack steps. Pass for "one bit in the rank": the bit changes top-5 membership relative to C0 after identity collapse, and it does not by itself outrank the intrusion with a high-volume rule. Fail: the bit is provenance only, attached to the lead, forbidden to move rank. Neon V2(a). Zero new Splunk queries.

**C7 — Vigil, reference only, after C2 and C3.**

The command T001 already wrote (`docs/findings/TRIAL_T001_VIGIL_SOC_20261210.md:49-54`). Compare facts, queries, and wall time to the casefile rows in that same finding. A Vigil win on facts at lower model-seconds reopens the base. A failure to boot on arm64 closes T001 and leaves the skeleton standing. It does not validate Portal's discovery.

**C8 — Held-out, last, frozen.**

One corpus not used in C2–C6. Not the non-botsv2 index if operators were edited to pass it. Prefer a benign-heavy set (T024 AIT-LDS or the atomic-evtx benign control) so "quiet" is not another botsv2 morning. Score per lead. A pooled mean on `wrk-btun` is not a result (deepseek rule 3).

## Integration effort (not weighted)

Medium, and smaller than a new architecture: the kept surface in §A.6 is real (`SplunkEvidence`, `spl_guard`, `spl_estate`, casefile gates, `scope.py` join, `review_mcp`). The new surface is a dictionary guard, an operator table, an identity collapse, a coverage object, and a verdict change for R1. Retiring 58k lines of `bully/` and `hunt/` is a deletion project with its own proof, not part of the first useful analyst. Codex's 4–8 engineer-weeks (`DESIGN_…_codex.md:126`) is **HYPOTHESIS** and is not evidence about capability.

## Where this is cheapest to settle

The cheapest place the synthesis is wrong is C0: the discovery decision is written as if `hunt24.json` and `hunt21.json` did not exist, and as if a pass of that ranker would mean §A.2 works. It exists, the kill condition is already false, and the ranker is one truncated CIM feature with split identities. Fix the score sheet and the order before building operators around it.
