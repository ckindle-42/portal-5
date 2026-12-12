# What a security evidence pack can rule out · 12 December 2026

**Keep both repairs. They are insufficient.** A builder can identify questions worth preserving before it knows the answer. It cannot know which event will settle them. Make the existing question ledger account for what the judge actually saw. Require that ledger at the benign gate. When a question stays open, identify one read that could distinguish the alternatives or name the unavailable input. No new investigator.

## Evidence and scope

Static review. H = `scripts/trials/sec_judgement_isolation.py` on `lane/sec-judgement-isolation-20261211` at `3c382b272`. E = `portal/modules/security/core/investigator/evidence_splunk.py` at the same revision. B = that E path at design base `bfa13459e366`. Findings below distinguish recorded runs from proposed behavior.

- **Selection changed across runs.** The earlier builder lost address fields before binding, spent 41 lookups on peers for c12 and accepted routine activity on c04 despite sampling and no final omissions (`docs/research/SEC_BUILDER_ROOT_CAUSE_20261212.md:39–49,59–65`). After `a8e3e295b`, six of eleven misses lacked the column or event class, two hit time cuts, one used the wrong identity and two reached judgment. In that run c09 never selected the DNS name, c06 lost a verdict at citation validation and c10 misread an empty binding (`docs/findings/SEC_DETECTION_DIAGNOSIS_20261212.md:3–5,65–69,81–91,103–114`).
- **The later report locates c09 downstream.** The dispatch reports 5→8 correct of 19, three new wrong verdicts and eight abstentions. It attributes c01's Chrome-only benign call and c09's missing DNS to fit, and flags c15/c17 authentication semantics (`coding_task/generated/BRIEF_SEC_EVIDENCE_DESIGN_20261212.md:5–9`). Treat those as reported, without inferring four wrong verdicts or reconstructing dropped cells from IDs. The bank has 11 compromised, five benign and three noisy benign cases, with explicit time bounds and exclusions (`docs/research/SEC_EVAL_SET_20261212.md:3–7`). It is now regression material.
- **Static and iterative approaches both stopped early.** A bounded casefile missed the address and low-volume FTP source. Vigil found a destination but trusted a filtered zero. The static judge had FTP keys without the transcript. Only 5.06–7.63% of content tokens were cited in three large prompts. Citation share cannot tell which uncited rows affected interpretation (`docs/findings/SEC_EVIDENCE_DIAGNOSIS_20261211.md:13–19,167–192`). Keep typed controls and a narrow pivot. A mandatory sensor triple can discard a usable parent key, and three sessions do not establish a three-request budget (`docs/research/ROOT_CAUSE_AUDIT_20261212.md:56–76`).
- **Keep the hypothesis and verify its links.** Borrow predictions, counterevidence and source coverage from `docs/research/DESIGN_SECURITY_ANALYST_20261210_codex.md:8–11,33,45–47`. Literal grounding can run without retrieving missing evidence (`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md:144–148`). Retain the code gate and optional re-judgment proposed in `docs/research/DECISION_SECURITY_ARCHITECTURE_20261211.md:39–49`. Defer a planner and fixed ask quota.

## 1. Can we identify decisive evidence in advance?

**No. Preserve alternatives and the ability to inspect what was skipped.** H:2229–2284 runs summaries and field censuses before activity reads. H:1997–2052 limits members and skips sources without usable keys. H:545–598 selects up to four activity columns and coalesces them (limit H:125). H:1081–1115,1151–1178 clips commands at 200 characters, limits groups and can slice multivalues. A successful query can already be a sample because [Splunk head](https://help.splunk.com/en/splunk-enterprise/search/spl-search-reference/10.6/search-commands/head) returns the first N results. Fitting more tokens cannot recover those losses.

**Remove inferred outcomes from evidence.** H:1131–1138 aliases `values(action)` to `outcomes`. It does not compute the literal `success`. [Splunk values](https://help.splunk.com/en/splunk-enterprise/spl-search-reference/9.4/statistical-and-charting-functions/multivalue-stats-and-chart-functions) returns distinct values per field. Separate sets of actions, users and peers cannot establish their pairing. The reported c17 Q023.009 count of 74 therefore cannot establish 74 accepted logins. The origin and meaning of the action value remain unverified (dispatch:7).

Keep source names and values, sensor, event time, query and row IDs, grouping keys and transformations. Mark absent fields unknown. Keep counts as group counts. Require same-event evidence for peer, account and acceptance before asserting an authenticated account, and separate evidence for subsequent activity. Put interpretation in the cited judgment. Apply the same rule to command and task sets (H:1111–1114).

## 2. Does the judge know what disappeared?

**Only partly.** H:1214–1258,2404–2444 stores censuses, query states, retained IDs and omissions, but only non-ROWS statuses become status rows. H:1477–1484,2721–2743,2837–2849 sends scoped rows without the ledger. Two accounting gaps matter even after better ranking.

1. H:630–661,686–715 projects and merges across identical signatures without preserving every contributing query ID. H:718–797 fits a priority prefix, retaining only ID and step for rejects. The Windows output names `commandlines` and `task_names` (H:1112) differ from the singular priority keys (H:474–475,724–733). Verify actual priority before attributing any specific loss.
2. H:2357–2376 refits with statuses but returns the **first** omission list. H:2437–2441 sets `pack_truncated` from that list. A row displaced only by statuses can vanish with the flag false. This is a reachable code path, not a measured cause for c01. Ask repacking appends new omissions and rebuilds the ledger from surviving rows (H:3052–3073).

**Smallest change.** Extend H:1235–1258 in place. Register each lead question before member limits, missing-key skips or the query break (H:2027–2051,2105–2108). Key it by bound lead/role, index, interval, source, activity class and required fields. Seed required classes from the lead question and observed sources before ranking. Include identity where needed, each distinct lead activity class and any countercheck required by the competing explanation. An incomplete census leaves an explicit unknown remainder. Exclude unrelated context with a recorded reason. A model cannot waive a gap.

Track planned/unread and why, executed predicate and state, sampled or clipped fields, returned IDs, duplicate-to-representative mapping, final shown IDs and cuts by stage. Mark upstream totals unknown unless measured. Reconcile each query's returned IDs to shown, equivalent merged or omitted after **every** fit including asks. A merge counts as coverage only for the same role, scope and required fields. Reserve space for a compact per-class summary and gap IDs in the scoped prompt. Keep detail private. Fit one representative per required class before filling by priority, flag remaining distinct losses even within represented classes. If the summary cannot fit, block closure. Keep the 12k base and default 15k answer ceiling, measuring the actual scoped text (H:34–36,2483–2488,2841–2849).

## 3. Can we distinguish benign from missing or removed evidence?

**Not from identical surviving observations.** E:1711–1723,1747–1759,1772–1787,1810–1823 separates cuts, missing sources, extraction discrepancies and empty predicates. Unlike B:517–538,1740–1756, E:571–593,1777–1780 can decline an unsupported control. Keep that distinction. Even a completed zero concerns only the submitted predicate. Neither a missing source nor a time gap identifies deletion. Require independent collection, retention or integrity records for that conclusion. Without them report coverage unknown.

H:2725–2731 forbids benign on failed lead reads, but H:3198–3219 ignores a failure if **any** lead row covers its family. H:3141–3181,3265–3298 checks a citation on an activity-bearing row. The cited cell need not explain the concern. Malicious can pass on token presence across keys and values (H:3222–3237,3276–3278).

Pass the same ledger to H:2869–2875 and the prompt. Permit benign **for the scoped activity only** when a cited explanation addresses the concern and all required questions are covered. Veto on unknown scope, missing required telemetry, unresolved cuts, hidden distinct alternatives or unsupported fields. Clear a gap only with equivalent coverage of that question, including time and role. A narrower retry (H:1665–1695) covers only its subset. Empty optional binding or discarded unrelated context alone need not veto. Require explicit row/field/value links for each deciding claim on either verdict. A supported hostile observation can stand despite unrelated omissions. A gate can enforce links and coverage, while semantic sufficiency still needs judgment. Record original verdict, downgrade reason and gap IDs.

## 4. What should insufficient return?

**One discriminating next read or an explicit blocker.** H:2735–2743 has no next-read slot. The separate ask command selects up to three catalog requests for methods, filenames or timing (H:129–130,2746–2767,2780–2812,3450–3461). It cannot request an authentication event through those forms.

Add to the first judgment the unresolved alternatives, gap ID, parent query/row, observed key and role, allowed read form, required fields and what each result would change. For a gate downgrade use the first blocking gap even if the judge proposed no read. Prefer redisplaying omitted evidence from the current build if available. Otherwise let code resolve one validated request against the original bounds. For example, for Q023.009 request the original authentication source and interval filtered to the observed peer and sshd, returning event time, peer, account, action, result and source message evidence together under redaction. Explicit acceptance supports access, failures support attempts only, missing linkage stays unresolved. Never invent an account or search for the expected label.

Reuse validation and execution (H:2780–2812,3022–3057), adding the bounded event projection where supported. No free-form SPL. Allow one read at most (8 seconds, 50 rows per H:3459–3461 defaults), one refit and one re-judgment. Reject repeats, missing keys or unavailable sources with a named blocker. If still undecided, stop. Ship ledger and veto first, measure incremental value of the read separately.

## Live decision for the orchestrator

Freeze the two repairs, model and served route, limits, windows and scoring before opening fresh leads. Compare repairs alone, then ledger plus gate, then one follow-up on identical initial reads. Run serially. Use the 19 for regression only. Independently seal new hostile, ordinary and noisy cases across different sources, including real sparse coverage, ambiguous authentication and crowded classes. Keep reference rows and labels outside the builder. Independently verify deciding events and source availability with bounded reads. Where available compare the same real lead under narrower evidence visibility without altering source data. Score visibility separately from incident truth.

Trace each reference fact through source, query, projection, final prompt, citation and gate. Compare logged omissions to the actual final prompt including status and ask refits. Record false benign, false malicious, grounded correct, unresolved, unavailable inputs, valid requests, recovered facts, new errors, searches including controls, tokens and elapsed time per arm. Count every missing run. Reject any unaccounted loss, unsupported outcome or benign closure across a required gap. Require fresh recoveries with cited deciding rows and no new wrong verdicts or loss of supported ordinary resolutions. Universal abstention fails. If only known cases improve, generalization remains unproven.

Current baseline commands for each authorized blind input in the harness checkout with credentials supplied by the orchestrator (E:1897, H:2819–2823,3114–3131,3415–3448,3470–3478). The proposed arms require implementation first.

```bash
out=$(mktemp -d coding_task/scratch/sec-proof.XXXXXXXX) &&
uv run python scripts/trials/sec_judgement_isolation.py build --index "$INDEX" --entity "$LEAD" \
  --start "$START" --end "$END" --max-pack-tokens 12000 --out "$out/pack.json" &&
uv run python scripts/trials/sec_judgement_isolation.py answer --packs "$out/pack.json" --out "$out/answer.json"
```

Inspect `queries`, `question_ledger`, `omitted_rows`, actual supplied rows and `answer.verdict_gate` alongside raw output (H:2437–2444,2867–2884,3290–3298). A completed call alone earns no credit.
