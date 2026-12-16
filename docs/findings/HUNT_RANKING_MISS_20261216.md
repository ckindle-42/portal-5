# est_k7 hunt ranking miss — 2026-12-16

## Finding

The full-history hunt made `10.132.56.171` rank first, and the Open WebUI model followed it. The follow-up did not demonstrate adverse effect. The miss is in how the ranking key compresses evidence: a single rare-destination share can outrank much broader evidence, while common burst signals lose all rank credit. In this run, the first two candidates tied on the active score fields and were ordered by the entity string. The date window also produced invalidly large burst ratios and identical “91% late” claims because the caller window began at Unix epoch, far outside the observed event period.

## Evidence and bounds

- The supplied brief identifies the neutral Open WebUI run at 2026-12-16 16:44Z, HEAD `cb3491486`, on `est_k7`. The transcript is `coding_task/scratch/security-takeover-20261215/eval-neutral-6/est_k7-owui.txt`.
- Main hunt receipt: `~/.portal5/review_state/casefiles/20261216T224437Z-a017158e.json` (`window.start=0`, `window.end=1797461077.132`, `window_selection.mode=caller`, 50 hypotheses). It reports all three components as incomplete and caps output at 50; treat its ranking as a lead order, not complete coverage or a verdict.
- The immediately preceding auto-span receipt, `~/.portal5/review_state/casefiles/20261216T223108Z-d7454c04.json`, used 2022-01-18 20:45Z through 2022-01-24 20:45Z and ranked `10.132.56.1` first and `10.132.56.171` second. The full-history and active-span lists are not a controlled comparison, but the top lead changed with the requested window.
- Follow-up receipt `~/.portal5/review_state/casefiles/20261216T224507Z-5cf57bbc.json` assessed `.171` as suspicious / attempted-or-unconfirmed. Its effect predicate recorded cloud metadata access, while the conclusion said compromise was unconfirmed. The transcript notes no endpoint process evidence, unsampled raw telemetry, unresolved root-to-mail authentication, and no proof that metadata responses yielded credentials. The IMDS flow was attributed to `.81` and `.204` on host `vpn`, not to `.171`.
- Related receipts: `~/.portal5/review_state/casefiles/20261216T220522Z-ec6a6610.json` (web/mail service `192.168.96.4`, insufficient evidence) and `~/.portal5/review_state/casefiles/20261216T220846Z-be249ea0.json` (auth lead `33`, benign / none, but several telemetry gaps).
- The brief says the actual intrusion had a different external origin and asks that its out-of-band labels not be searched. This analysis does not identify or infer that origin from those labels.

## Top 20 and why they ranked

Values below are from the full-history receipt. “Burst” is total events; peak bucket; reported peak-to-window ratio. Every row also reported `late_fraction=0.914`. The ranking implementation removes down-weighted hypotheses before computing rank credit.

| Rank | Lead | Burst: total; peak; ratio | Estate rarity: destinations; sharing; events | Rank explanation |
|---:|---|---:|---:|---|
| 1 | IP `10.132.56.171` | 23,969; 17,686; 2,192.95× | 11; 1/128; 5,735 | One active contrast: estate rarity, share 1/128. |
| 2 | IP `192.168.96.4` | 90,974; 59,577; 1,946.30× | 4,178; 1/128; 39,629 | Same active contrast and share as #1; entity-string tie-break. |
| 3 | IP `10.132.56.204` | 9,458; 7,059; 2,218.16× | 2; 2/128; 137 | Estate rarity, share 2/128. |
| 4 | IP `10.132.56.81` | 114,286; 79,595; 2,069.86× | 2,327; 2/128; 28,302 | Estate rarity, share 2/128; entity-string tie-break after #3. |
| 5 | IP `172.21.241.113` | 7,021; 5,048; 2,136.83× | 5; 2/128; 24 | Estate rarity, share 2/128. |
| 6 | IP `172.21.241.181` | 7,084; 5,219; 2,189.56× | 15; 2/128; 173 | Estate rarity, share 2/128. |
| 7 | IP `172.21.241.225` | 7,527; 5,803; 2,291.29× | 7; 2/128; 82 | Estate rarity, share 2/128. |
| 8 | IP `172.21.241.70` | 9,271; 6,188; 1,983.68× | 6; 2/128; 47 | Estate rarity, share 2/128. |
| 9 | IP `172.21.241.88` | 2,119; 1,629; 2,284.75× | 4; 2/128; 245 | Estate rarity, share 2/128. |
| 10 | User `0` | 13,461; 10,750; 2,373.45× | — | Burst fires on 21/31 accounts and late fires on 31/31; both down-weighted. |
| 11 | IP `0.0.0.0` | 467; 441; 2,806.54× | — | Burst fires on 126/128 sources and late on 128/128; both down-weighted. |
| 12 | IP `10.132.56.1` | 95; 95; 2,972.00× | — | Timing-only; burst fires on 126/128 sources and late on 128/128. |
| 13 | IP `10.132.56.240` | 15; 8; 1,585.07× | — | Timing-only; same down-weighted prevalence. |
| 14 | IP `10.132.57.136` | 115,592; 78,046; 2,006.65× | — | Timing-only despite the largest event and peak counts in this top 20; same down-weighted prevalence. |
| 15 | IP `10.9.0.10` | 386; 307; 2,363.74× | — | Timing-only; same down-weighted prevalence. |
| 16 | IP `10.9.0.14` | 941; 909; 2,870.93× | — | Timing-only; same down-weighted prevalence. |
| 17 | IP `10.9.0.18` | 1,245; 634; 1,513.45× | — | Timing-only; same down-weighted prevalence. |
| 18 | IP `10.9.0.22` | 398; 220; 1,642.81× | — | Timing-only; same down-weighted prevalence. |
| 19 | IP `10.9.0.26` | 1,590; 885; 1,654.23× | — | Timing-only; same down-weighted prevalence. |
| 20 | IP `10.9.0.30` | 960; 932; 2,885.32× | — | Timing-only; same down-weighted prevalence. |

The top 20 are 19 IP entities and one user entity (`0`). Most IPs are internal ranges. The first nine all gain their only active rank contrast from estate rarity. The 11 remaining leads have no non-down-weighted contrast; their timing evidence contributes no rank credit and their relative order is the entity-string tie-break. Thus the many internal source addresses dominate the list even though the rank key has discarded the timing contrasts that describe their volume.

## External origin, VPN, authentication, and web representation

- No public IP lead appears in the top 20. The top-50 receipt has public-address entities `34.232.32.206` at #47 and `63.33.100.70` at #48, each with two observed events and only the same 0.914 late-first-appearance contrast. The receipts do not connect either address to the actual external source.
- The follow-up tied internal VPN-host peers `.204` and `.81` to IMDS requests; they ranked #3 and #4. These are leads on the VPN path, not evidence that the external origin itself ranked there.
- `192.168.96.4` ranked #2 and a separate casefile described it as a mail/cloud web service with many inbound TLS alerts, but left web and endpoint evidence unresolved. It is a represented web/service candidate, not a proven link to the intrusion.
- Authentication entity `33` ranked #46, below the top 20. User `0` ranked #10, but its evidence is a prevalent unknown-action account pattern. Neither receipt establishes that these are the intrusion's external-origin authentication identity.

## Generic defect and proposed correction

The ranking key in `portal/modules/security/core/casefile/evidence.py` (`_contrast_key`, `_rank`) first prefers the number of distinct non-down-weighted contrast types, then uses only the minimum estate-sharing fraction for rarity, latest fraction, and peak ratio. It does not score rarity breadth or event mass. For #1 and #2 the active key is the same: one contrast and 1/128 sharing; the stored receipt does not expose `rank_signals`, but these leads have no other stored hypothesis to add one. The final entity-name tie-break therefore puts `.171` ahead of `.96.4`, even though #2 has 4,178 rare destinations / 39,629 events against #1's 11 / 5,735. The ranking rewards the most extreme single share, not the amount or breadth of supporting evidence.

The time values are a separate coverage defect, not the reason #1 beat #2: `_within_temporal` normalizes against the caller's entire `[0, now]` interval. That creates 2,972 weekly buckets across roughly 57 years, although the associated telemetry is concentrated in January 2022. It reports every top-20 first appearance as 91% late and inflates sparse-window burst ratios. Prevalence down-weighting prevents those time values from deciding this top-20 order, but `review_mcp._compact_hunt_lead` drops the `down_weighted` flag and does not expose the within-window rare-destination count; it preserves rank and compressed contrast reasons. The model can therefore see these figures without seeing why the ranker itself disregarded them.

Proposed generic fix for the orchestrator's ranking work:

1. Score each contrast with bounded evidence strength and breadth, not only contrast presence and its single most-rare share. Use prevalence to attenuate common patterns rather than erase every entity's signal; retain counts and event mass so one weak rare occurrence cannot automatically beat thousands of similarly rare observations.
2. Compute burst and first-seen measures against measured component coverage. When coverage for the requested interval is unknown or sparse, mark timing evidence unsupported instead of treating unobserved time as zero activity.
3. Include the score rationale, coverage basis, and down-weight status in MCP compaction so rank is reviewable and not mistaken for a verdict.

On other estates this should demote sparse/backfilled-window artifacts, preserve signal from unusually large bursts even when the pattern is common, and order equally rare leads by corroboration breadth and strength. Continuous, covered windows should retain meaningful timing contrasts; records without coverage should remain unknown. No dataset-specific rule follows from this case. The ranking change and live verification belong to the orchestrator.

## Code walk

- `portal/modules/security/core/casefile/evidence.py`: `_within_span`, `_within_temporal`, `_within_down_weight`, `_contrast_key`, `_rank`, `_hunt_entry`.
- `portal/modules/security/tools/review_mcp.py`: `_contrast_reason`, `_compact_hunt_lead`, `_compact_hunt_for_mcp`, `casefile_hunt`.
- Main and follow-up receipts above; transcript at `coding_task/scratch/security-takeover-20261215/eval-neutral-6/est_k7-owui.txt`.

No code or test change was made. Wiki MCP retrieval tools were not exposed in this session; docs discovery preceded the code walk. The analysis has not changed or proven live ranking behavior.
