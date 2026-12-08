# Hunt verdict path: code walk and open question

**Source revision:** `81c14b6b856d2a8f86fa4adb2510767f0a295bcc` (`origin/main` before the lane's documentation commit). The requested merge was already up to date. Investigator code is unchanged since R1; the code anchors below were rechecked at this revision. **Scope:** read-only path review; no live hunt, model call, record write, or replay was run.

## Evidence boundary

The R2 handoff supplied read-only copies of the two complete records and the
Stage B3 attack receipt under `coding_task/scratch/hunt_records/`. I read the
records directly: the attack record has 12 cases and 12 verdicts; the quiet
record has 13 cases and verdicts. Their `window`, `cases`, `findings`,
`results`, `sessions`, `rulings`, and `verdicts` fields support the traces
below. The Stage B3 receipt also has all 12 attack cases. The R2 governing
problem statement named by R1 remains unavailable in this checkout; the
product statement below is retained verbatim from R1. No record contents were
copied into tracked files beyond short claim labels.

The wiki MCP is not available in this worker session. I used the checked-in
generated reference and the named hunt research document for discovery before
opening the implementation.

## End-to-end path at lane base

| Stage | Code path | What the code does |
| --- | --- | --- |
| Window and investigation | `live/hunt/run.py:_execute:162` → `portal/modules/security/core/investigator/jobs.py:create:279` → `portal/modules/security/core/investigator/jobs.py:_advance:424` → `portal/modules/security/core/investigator/loop.py:instructions:315`, `portal/modules/security/core/investigator/loop.py:318` | The runner creates the record with a `Window`; the lead is told the start and exclusive end, and that earlier events are history. With case challenge enabled, the lead is asked to hand in one case per attack. |
| Rows available to a finding | `portal/modules/security/core/investigator/evidence_splunk.py:_history:208`, `portal/modules/security/core/investigator/evidence_splunk.py:query:584`, `portal/modules/security/core/investigator/evidence_splunk.py:trace:655` | Raw queries are clamped to `[window.start - history, window.end]`; `history` is the window length with a seven-day minimum and thirty-day cap. `trace` compares before-window and in-window counts over its longer lookback. These are context-bearing searches, so a returned row can be historical. |
| Finding creation and citations | `portal/modules/security/core/investigator/loop.py:_finding_tool:225`, `portal/modules/security/core/investigator/loop.py:_finding_arguments:437`, `portal/modules/security/core/investigator/loop.py:_record_finding:1418`, `portal/modules/security/core/investigator/loop.py:cited_rows:914`, `portal/modules/security/core/investigator/loop.py:_finding_values:1401` | The model supplies `says`, claim, optional `where/who/when`, and result numbers. A finding is stored only if at least one cited result was shown to that same session and returned rows. Value checks and `unshown` are recorded as flags; they do not reject an otherwise citable finding. `cited_rows` checks session, shown count, and nonempty rows, but not whether row time is inside the target window. |
| Findings assembled into a case | `portal/modules/security/core/investigator/loop.py:_case_tool:146`, `portal/modules/security/core/investigator/loop.py:instructions:315`, `portal/modules/security/core/investigator/loop.py:_record_case:1319`, `portal/modules/security/core/investigator/loop.py:_case_steps:1165` | The lead chooses the case boundary and names covered findings. The handler resolves those IDs, keeps only result numbers shown to its session (or rows belonging to the named findings in its steps), and stores the supplied claim, facts, and ordered steps. This is model-authored grouping, not a deterministic entity/time clustering pass. |
| Case quality and `when` | `portal/modules/security/core/investigator/loop.py:_record_case:1337`, `portal/modules/security/core/investigator/loop.py:_recheck_case:1225`, `portal/modules/security/core/investigator/loop.py:speaks_to:1540` | `where`, `who`, and `when` are stored as supplied strings. Recheck records unsupported values, unshown names, thin finding links, and hostile findings buried in an ordinary case; it does not parse the case's `when` against `record.window` or refuse a case for those flags. A pre-window row that is cited can therefore be represented in a finding or case. |
| Challenge sessions | `portal/modules/security/core/investigator/challenge.py:challenged:37`, `portal/modules/security/core/investigator/challenge.py:_specs:97`, `portal/modules/security/core/investigator/challenge.py:instructions:49`, `portal/modules/security/core/investigator/challenge.py:_story:130` | Up to the configured first cases receive fresh challenger sessions. Challengers see the case facts and steps, are told the same period and that earlier events are history, and query the evidence source themselves. |
| Ruling evidence checks | `portal/modules/security/core/investigator/loop.py:cited_rows:914`, `portal/modules/security/core/investigator/loop.py:grounded:930`, `portal/modules/security/core/investigator/loop.py:bears:1111`, `portal/modules/security/core/investigator/loop.py:_record_ruling:1632`, `portal/modules/security/core/investigator/loop.py:_ruling_steps:1714` | A result citation must be a shown, nonempty result from that session; a count-only trace is not a grounded query. A counted case ruling must also have query rows showing activity named by the case. Step rulings with no grounded query rows, or rows that do not bear on the step, are downgraded to `open`. The lead's findings and cases are not subjected to the challenger's exact `_counted` rule at creation. |
| Case vote and step tally | `portal/modules/security/core/investigator/challenge.py:_counted:315`, `portal/modules/security/core/investigator/challenge.py:_step_tally:281`, `portal/modules/security/core/investigator/challenge.py:_verdict:365` | `_counted` filters case-level hostile/ordinary votes by each ruling's own grounded query rows and bearing. `_verdict` separately passes the full challenger roster to `_step_tally`; every stored ruling's step entries contribute, including a `cannot_tell` ruling excluded from the case vote. It then passes both populations to `_where` (`challenge.py:367-380`). |
| Outcome label | `portal/modules/security/core/investigator/challenge.py:_hostile_majority:250`, `portal/modules/security/core/investigator/challenge.py:_where:259`, `portal/modules/security/core/investigator/challenge.py:_cover:353`, `portal/modules/security/core/investigator/challenge.py:decide:442`; `portal/modules/security/core/investigator/render.py:front_page:662` | `_where` handles no/one challenger, step-vote direction, case-vote direction, majority conflict, and ties. After that, `_cover` changes `ordinary` to `decide` when counted rulings do not support every step without contradiction. The renderer places `act` under “Cases to act on”, `decide` under “Decisions wanted”, and `ordinary` under “Examined and ordinary”. |

### Meaning of the verdict fields

- **`act`** is the code's routing label for the case, rendered in “Cases to act
  on” (`portal/modules/security/core/investigator/render.py:672-681`). For a hostile case, `_hostile_majority` returns
  `act` when at least half the case's steps are held; for an ordinary case it
  returns `act` when any step is broken (`portal/modules/security/core/investigator/challenge.py:250-256`). `_where`
  gives the step tally precedence unless the case vote conflicts, in which
  case it can return `decide` (`portal/modules/security/core/investigator/challenge.py:259-278`). Because `_step_tally`
  and `_counted` currently use different populations, this label does not
  guarantee that every step contributing to it came from a ruling accepted by
  `_counted` (`portal/modules/security/core/investigator/challenge.py:281-332`, `365-380`). The later `_cover` gate applies only to `ordinary`; it changes that label to `decide` when counted rulings fail to support every step without contradiction (`challenge.py:336-362`).
- **`decide`** is the human-review path: it is used for a missing majority,
  one challenger, an evidence/vote conflict, or insufficiently supported
  steps (`portal/modules/security/core/investigator/challenge.py:259-278`, `portal/modules/security/core/investigator/challenge.py:353-362`, `portal/modules/security/core/investigator/render.py:673-684`).
- **`ordinary`** means the case was assigned the “Examined and ordinary” label
  in the rendered output (`portal/modules/security/core/investigator/challenge.py:270-278`, `portal/modules/security/core/investigator/render.py:689-692`). It is
  a disposition for the case, not a claim that every finding in the record is
  ordinary.
- **`promoted`** is a separate provenance flag: it is true when the lead
  called the case ordinary and at least one counted challenger voted hostile
  (`portal/modules/security/core/investigator/challenge.py:415`). It can accompany `decide` or another `where` value; it
  is not synonymous with `act`. The renderer uses it to say “the lead called
  this ordinary” (`portal/modules/security/core/investigator/render.py:344-356`).

The available product language aligns `act` and `decide` with analyst
work queues, and the Bully/Crogl direction says rules-based code controls
decisions while the model explains (`coding_task/bully/tasks/BULLY_MODULE_DIRECTION_V1.md:25-37`). The
Bully concept source treats new findings as unproven until validated and says
to keep negative outcomes in the accumulated record
(`coding_task/bully/BULLY_CONCEPT_SOURCE.md:76-87`, `coding_task/bully/BULLY_CONCEPT_SOURCE.md:215-219`). I could not compare these details
with the named R2 problem statement because it was unavailable.

## Requested case traces

The attack record is `coding_task/scratch/hunt_records/c058a602b9694f2da563452a06a97e39.record.json`; its selected window is `[2017-08-24T00:00Z, 2017-08-25T00:00Z)`. The quiet record is `coding_task/scratch/hunt_records/2ffa246f8f2f4325bba2589c8c02af27.record.json`; its window is `[2017-08-21T00:00Z, 2017-08-22T00:00Z)`. Ranges are UTC and end-exclusive, as stored in each record's `window`.

In the tables, `C#` and `V#` identify `cases[number=#]` and `verdicts[case=#]`; the exact claim/time, stored verdict, and source result references are at those fields. `S#` is `sessions[slot=#].ruling`; its evidence IDs lead to `results[number].answer.rows`. `V#.rests` is the case's own results, step results, and covered findings' results (`portal/modules/security/core/investigator/loop.py:1517-1529`); challenger evidence is `V#.rulings[].evidence`. `G+B` means the ruling had at least one same-session shown query result with rows and the result rows bore on the case or its supported steps, meeting `_counted` (`loop.py:914-936, 1111-1120, 1619-1624`; `challenge.py:315-333`). `?` marks `cannot_tell`, which is excluded from the case vote even if grounded; its recorded step entries still reach `_step_tally`. `CN` is `verdicts[].cited_nothing`, computed as finished roster sessions minus counted rulings, so it does not always mean the ruling cited literally no result. All listed cases had three challenger slots. In table branch notes, `challenge.py` is `portal/modules/security/core/investigator/challenge.py`.

The step tuple `H/O/tie` counts case steps leaning hostile, leaning ordinary, or tied after `_step_votes` (`challenge.py:243-247`); for a hostile lead, support leans hostile, and for an ordinary lead, contradiction leans hostile. These are step counts, not raw vote counts. Temporal tuples `I/X/M/U/Tr` count distinct result IDs in the order in-window, outside-window, mixed across both, query rows without a time that can be read from the stored answer, and trace aggregates. They count result IDs, not raw events. `Tr` contains counts rather than source-native event rows; `U` is not assigned to either time bucket. The row groups were derived from stored `results[].answer.columns/rows`; they are not replay output.

### Attack day

| Case and record fields | Claim and `when` | Case vote, step tally, and rulings feeding it | `_where` branch and final path | Cited result timing (I/X/M/U/Tr) | Classification |
| --- | --- | --- | --- | --- | --- |
| A1 — C1/V1; S19–21 | Intrusion chain: C2, FTP staging, service-account abuse, and WMI PowerShell on Aug 24. `when`: 03:18–04:31Z, with C2 at 03:28–04:30Z. | H/O=3/0 of 3 counted; finished 3/3; CN=0. Steps H/O/tie=11/0/4. S19–21: hostile, G+B, all counted; all three rulings feed steps. | Hostile-side steps win, `challenge.py:265-269`; `_hostile_majority` meets the hostile half-steps rule, `challenge.py:250-256`; `act`. | Lead `V1.rests`: 36/0/1/6/19. Challengers `V1.rulings[].evidence`: 25/0/4/1/9. | **correct-actionable** — in-window rows support the same-morning intrusion. |
| A2 — C2/V2; S22–24 | MACLORY ransomware delivery and two encryption waves. `when`: Aug 18–19; the case says no `.crypt` recurrence in Aug 24 window. | H/O=3/0 of 3; finished 3/3; CN=0. Steps H/O/tie=9/0/3. S22–24: hostile, G+B, all counted; all feed steps. | Hostile-side steps win, `challenge.py:265-269`; hostile half-steps rule, `challenge.py:250-256`; `act`. | Lead: 5/28/5/5/13. Challengers: 1/17/4/5/18. Five in-window lead IDs are routine MACLORY telemetry/network checks. Challenger R583 is an in-window venus/`yeast_recipes` SMB read/listing from wrk-btun, without `.crypt`; S24 marks the related steps open. | **real-not-actionable-in-window** — the ransomware event is historical; R583 may be context for the separate current intrusion case, but does not show a repeat encryption wave. |
| A3 — C3/V3; S25–27 | Failed Administrator logons, with claimed duplicate replays removed. `when`: Aug 1 baseline, bursts Aug 18–19 and Aug 24 03:46–03:47Z. | H/O=1/1 of 2 counted; finished 3/3; CN=1. Steps H/O/tie=2/0/3. S25: `cannot_tell`, G+B, excluded from case vote but has a non-open step; S26 hostile G+B and S27 ordinary G+B counted. | Hostile-side steps win, `challenge.py:265-269`; hostile lead has fewer than half of steps held, `challenge.py:250-256`; `decide`. | Lead: 14/0/4/4/4. Challengers: 8/7/9/8/4. | **other** — the Aug 24 failures are real, but hostile probing versus ordinary/replayed authentication is split; `decide` leaves that call to an analyst. |
| A4 — C4/V4; S28–30 | Hourly Mercury 4625 pattern with repeated record number/source port, classified ordinary. `when`: Aug 17–24, including the window. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=0/2/0. S28–30: ordinary, G+B, all counted; all feed steps. | Ordinary-side steps win, `challenge.py:270-273`; `ordinary` survives `_cover` because counted votes cover the steps, `challenge.py:353-362`. | Lead: 3/0/1/0/0. Challengers: 10/0/4/5/3. | **other** — current repeated failures are explained as replayed telemetry and receive the ordinary disposition. |
| A5 — C5/V5; S31–33 | Official Tor Browser installed and launched by the named user. `when`: Aug 24 04:17–04:31Z. | H/O=2/1 of 3; finished 3/3; CN=0. Steps H/O/tie=4/1/0. S31 ordinary and S32–33 hostile, all G+B and counted. | Hostile-side steps win, `challenge.py:265-269`; hostile half-steps rule, `challenge.py:250-256`; `act`. | Lead: 17/0/0/3/7. Challengers: 17/0/3/0/12. | **other** — source rows show a current, user-initiated Tor Browser run; the record does not establish that this behavior is hostile. |
| A6 — C6/V6; S34–36 | Ambient SSH/password and phpMyAdmin scanning against Linux/web hosts, with no confirmed success. `when`: Aug 1–24; probes continue in-window. | H/O=2/1 of 3; finished 3/3; CN=0. Steps H/O/tie=3/0/1. S34–35 hostile, S36 ordinary; all G+B and counted. | Hostile-side steps win, `challenge.py:265-269`; hostile half-steps rule, `challenge.py:250-256`; `act`. | Lead: 4/2/2/4/3. Challengers: 11/4/4/9/5. | **real-not-actionable-in-window** — real ambient probing is present in-window, but no successful intrusion is established. |
| A7 — C7/V7; S37–39 | `98.229.101.186` Wget traffic described as background automation. `when`: Aug 1–24, including 2,948 in-window requests. | H/O=0/2 of 2; finished 3/3; CN=1. Steps H/O/tie=0/2/2. S37 `cannot_tell`, G+B, excluded; S38–39 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` for uncovered/contradicted steps, `challenge.py:336-362`. | Lead: 8/0/0/1/5. Challengers: 8/0/2/8/4. | **other** — the traffic is current and described as automation; incomplete step support keeps the ordinary claim in human review. |
| A8 — C8/V8; S40–42 | Cassiopeia MySQL root dual-hash configuration/weak-password anomaly. `when`: snapshots Aug 18 and Aug 24; monitoring is current. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=0/1/2. S40–42 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` because some steps lack counted support, `challenge.py:336-362`. | Lead: 4/0/1/2/1. Challengers: 12/3/5/5/3. | **other** — the case describes a long-standing configuration issue, not an intrusion; its disposition remains open on step coverage. |
| A9 — C9/V9; S43–45 | Large Neptune medrec WebLogic POST burst, considered a possible scheduled load test. `when`: Aug 24 22:00–24:00Z. | H/O=0/2 of 2; finished 3/3; CN=1. Steps H/O/tie=2/1/0. S43–44 ordinary G+B counted; S45 `cannot_tell`, G+B, excluded but contributes two contradict and one support step entries. | Hostile-side steps win; the ordinary case vote is a majority, so `_where` returns `decide`, `challenge.py:265-268`. | Lead: 5/0/0/2/0. Challengers: 7/0/4/12/4. | **other** — the burst is in-window, but the record leaves its cause unresolved for the analyst. |
| A10 — C10/V10; S46–48 | Estate admin access and GlobalProtect/P2P attributed to legitimate internal administration. `when`: Aug 19 history plus Aug 24 sessions. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=0/3/1. S46–48 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` for incomplete/contradicted step coverage, `challenge.py:336-362`. | Lead: 6/5/1/0/5. Challengers: 13/7/6/0/6. | **other** — current administration is present alongside history; policy and completeness questions remain for a person. |
| A11 — C11/V11; S49–51 | Windows-host failures and background noise, led as ordinary. `when`: window plus history. | H/O=1/1 of 2; finished 3/3; CN=1; `promoted=true`. Steps H/O/tie=1/2/2. S49 ordinary G+B counted; S50 `cannot_tell`, G+B, excluded but has non-open step entries; S51 hostile G+B counted. | `_where` first selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` on counted step coverage, `challenge.py:336-362`. | Lead: 9/0/2/2/0. Challengers: 10/1/5/9/2. | **other** — the 1–1 counted vote split and promotion flag make human review appropriate. |
| A12 — C12/V12; S52–54 | Remaining estate traffic led as routine, including web, monitoring, and authentication events. `when`: Aug 24 window plus history. | H/O=1/1 of 2; finished 3/3; CN=1; `promoted=true`. Steps H/O/tie=1/2/4. S52 `cannot_tell`, G+B, excluded but has a non-open step; S53 ordinary and S54 hostile G+B counted. | `_where` first selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` on counted step coverage, `challenge.py:336-362`. | Lead: 23/3/4/12/5. Challengers: 11/0/3/10/7. | **other** — a 1–1 counted vote split and promotion flag leave the routine claim for the analyst. |

### Quiet day: every `act` and `decide` case

Cases 1–11 meet the requested `act`/`decide` filter. Case 12 is `ordinary` and case 13 is `unchallenged`, so neither is included.

| Case and record fields | Claim and `when` | Case vote, step tally, and rulings feeding it | `_where` branch and final path | Cited result timing (I/X/M/U/Tr) | Classification |
| --- | --- | --- | --- | --- | --- |
| Q1 — C1/V1; S19–21 | MACLORY ransomware delivery and encryption waves. `when`: Aug 18–19; the case's step 7 also says uTorrent continued through Aug 21 22:58Z. | H/O=3/0 of 3; finished 3/3; CN=0. Steps H/O/tie=6/0/2. S19–21 hostile G+B and counted. | Hostile-side steps win, `challenge.py:265-269`; hostile half-steps rule, `challenge.py:250-256`; `act`. | Lead: 0/15/1/3/10. Challengers: 3/24/0/0/11. R374 is an Aug 21 daily chart with zero `.crypt` hits; challenger R500/R513 show in-window PAN/uTorrent activity. | **other** — ransomware evidence is historical, but current P2P may be a separate policy concern; it does not establish current encryption. |
| Q2 — C2/V2; S22–24 | STARRAIDERS/172.16.0.1 SMB credential guessing and data transfer against venus. `when`: Aug 19 05:12–06:34Z, before the window. | H/O=3/0 of 3; finished 3/3; CN=0. Steps H/O/tie=6/0/2. S22–24 hostile G+B and counted. | Hostile-side steps win, `challenge.py:265-269`; hostile half-steps rule, `challenge.py:250-256`; `act`. | Lead: 1/12/0/4/10. Challengers: 0/27/0/1/9. The one in-window lead result is R229, unrelated jabbah HTTP traffic; step 8 says no STARRAIDERS/172.16.0.1 rows in-window. | **real-not-actionable-in-window** — the hostile event is dated Aug 19 and the current-window trace is explicitly empty for this device. |
| Q3 — C3/V3; S25–27 | Continuous growler firewall login guessing, including 1,026 failures in the window; no success claimed. `when`: Aug 1–21. | H/O=2/1 of 3; finished 3/3; CN=0. Steps H/O/tie=1/0/2. S25–26 hostile and S27 ordinary, all G+B and counted. | Hostile-side steps win, `challenge.py:265-269`; hostile claim lacks support on half its three steps, `challenge.py:250-256`; `decide`. | Lead: 3/2/1/2/1. Challengers: 8/3/3/7/1. | **real-not-actionable-in-window** — repeated ambient login attempts are current, but no successful access is established. |
| Q4 — C4/V4; S28–30 | Sustained phpMyAdmin password guessing; 854 in-window flows, no 200 responses claimed. `when`: Aug 1–21. | H/O=3/0 of 3; finished 3/3; CN=0. Steps H/O/tie=1/0/2. S28–30 hostile G+B and counted. | Hostile-side steps win, `challenge.py:265-269`; fewer than half the three steps are held, `challenge.py:250-256`; `decide`. | Lead: 1/0/0/5/4. Challengers: 6/2/4/6/6. | **real-not-actionable-in-window** — current ambient credential guessing is present, but no successful login is claimed. |
| Q5 — C5/V5; S31–33 | `.crypt` rename of a bait torrent on MACLORY, possibly incident-response packaging. `when`: Aug 19 05:17–05:47Z, before the window. | H/O=2/0 of 2; finished 3/3; CN=1; `promoted=true`. Steps H/O/tie=1/2/1. S31 and S33 hostile G+B counted; S32 `cannot_tell`, G+B, excluded but contributes support steps. | Ordinary-side steps win, but hostile case votes exceed half the roster; `_where` returns `decide`, `challenge.py:270-272`. | Lead: 0/4/0/2/2. Challengers: 0/14/1/0/3. | **other** — the rename is real but its purpose is disputed and all cited event rows precede the selected window. |
| Q6 — C6/V6; S34–36 | Mercury's recurring MERCURY$ failed logons, attributed to its own machine-account retry behavior. `when`: Aug 1–21, including the window. | H/O=0/2 of 2; finished 3/3; CN=1. Steps H/O/tie=0/2/2. S34 and S36 ordinary G+B counted; S35 `cannot_tell`, grounded but not bearing, excluded; its steps are open. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` for step coverage, `challenge.py:336-362`. | Lead: 11/5/5/5/3. Challengers: 6/8/3/5/1. | **other** — in-window self-authentication failures have a benign explanation; remaining step gaps keep review open. |
| Q7 — C7/V7; S37–39 | 98.229.101.186 and a malware-download referrer attributed to a deterministic client. `when`: Aug 1–21. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=1/2/2. S37–39 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` for unsupported step coverage, `challenge.py:336-362`. | Lead: 14/1/5/4/7. Challengers: 9/2/7/8/2. | **other** — substantial in-window traffic is explained as automation, with some details still held for a person. |
| Q8 — C8/V8; S40–42 | 10.0.1.120:8014 attributed to the Symantec Endpoint Protection Manager channel. `when`: Aug 1–21, with in-window examples. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=1/3/0. S40–42 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` for unsupported/contradicted step coverage, `challenge.py:336-362`. | Lead: 4/2/2/3/5. Challengers: 11/6/7/1/3. | **other** — the current rows identify a monitoring channel, not an intrusion; review remains because of step coverage. |
| Q9 — C9/V9; S43–45 | Estate web/network baseline with scans and prior klager logins. `when`: Aug 21 window plus Aug 18–19 activity. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=0/3/1. S43–45 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` because counted step support is incomplete, `challenge.py:336-362`. | Lead: 8/5/0/5/6. Challengers: 2/7/5/11/6. | **other** — background scanning and baseline traffic are present; no successful intrusion is claimed and review is coverage-driven. |
| Q10 — C10/V10; S46–48 | VPN/P2P activity attributed to the account owner's own workstation; a policy concern, not an intrusion. `when`: Aug 14–21. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=0/4/0. S46–48 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` for incomplete/contradicted step support, `challenge.py:336-362`. | Lead: 4/6/2/2/5. Challengers: 9/6/6/0/2. | **other** — a live user activity and policy question, with no hostile disposition by the counted case votes. |
| Q11 — C11/V11; S49–51 | Estate monitoring/infrastructure baseline. `when`: Aug 21 window with Aug 1–21 history. | H/O=0/3 of 3; finished 3/3; CN=0. Steps H/O/tie=0/2/4. S49–51 ordinary G+B and counted. | `_where` selects `ordinary`, `challenge.py:270-273`; `_cover` changes it to `decide` because some steps lack counted support, `challenge.py:336-362`. | Lead: 21/8/2/19/12. Challengers: 9/1/2/6/11. | **other** — the current rows are monitoring/infrastructure activity; the record holds the routine conclusion on step completeness. |

None of the traced `act`/`decide` cases is classified **ungrounded**: every counted hostile/ordinary case vote had grounded query rows that bore on the case. The `cannot_tell` and incomplete-coverage distinctions remain visible above rather than being turned into an ungrounded classification.

## Problem statement

Which cases represent activity the analyst should act on in the selected
window, using source-native rows that actually support the claimed activity,
while keeping earlier history as context, preserving real hostile activity,
and leaving split, unsupported, or time-misaligned evidence for a person to
decide? The next change must make the decision answer that product question
consistently across findings, cases, and challenger rulings: evidence eligibility
and disposition should be controlled by code, the investigation should remain
auditable at its source, and the analyst should retain the final call. This is
consistent with the Bully validation and negative-recording principle and the
Crogl-inspired code-controlled, model-explained direction
(`coding_task/bully/BULLY_CONCEPT_SOURCE.md:76-87`, `coding_task/bully/tasks/BULLY_MODULE_DIRECTION_V1.md:25-37`).

## Candidate directions, ranked

These are options for the orchestrator and operator to weigh, not settled
changes. Every proof must include the two stored days and one unseen day. In all
directions the intrusion in attack-day case 1 must remain `act`.

1. **Make window membership explicit in the action decision while retaining
   history for context.** **Property:** an event found only before the selected
   window cannot by itself make the case an action for that window; historic
   rows remain available to explain recurrence and sequence. The traces support
   this first: two of the five `act` cases other than attack-day case 1 are
   unambiguously history-only for the selected event (attack C2 and quiet C2).
   Quiet C2's sole in-window case result is unrelated jabbah HTTP traffic, and
   its step 8 records zero in-window STARRAIDERS/172.16.0.1 events. Attack C2's
   in-window lead rows are routine checks; its sole in-window challenger result
   R583 shows a venus share read/listing from wrk-btun, not `.crypt`, and S24
   marks those steps open. That SMB row can be context for current case 1, but
   does not establish a new ransomware wave. Quiet C1's ransomware evidence is also dated Aug 18–19,
   but challenger results R500/R513 show in-window PAN/uTorrent activity; that
   may merit a separate policy decision, not a current-ransomware claim. Attack
   C1 has 36 in-window lead result IDs and remains the positive guardrail. This follows from the query
   lookback and the supplied case `when` being stored without a window
   eligibility check (`portal/modules/security/core/investigator/evidence_splunk.py:208-210`, `portal/modules/security/core/investigator/evidence_splunk.py:584-619`; `portal/modules/security/core/investigator/loop.py:1337-1353`).
   **Live proof:** take fresh held receipts for `c058a602`, `2ffa246f`, and one
   unseen day; inspect each case's `window`, `when`, claimed activity, cited
   result/step IDs, and source-row timestamps. History-only cases should not
   be routed to `act`; attack C1 must remain `act` on its in-window intrusion
   rows. **Risk:** an intrusion can cross a window boundary, so historical
   context must remain available to explain a current chain; a rule based only
   on the case's top-level `when` could hide activity that did occur in-window.

2. **Use a single eligible evidence set for the case vote and step vote.**
   **Property:** a step should affect `where` only when its ruling qualifies
   under the same grounded-row and bearing requirements as a counted case
   vote. This remains a concrete code seam (`docs/research/IMPROVEMENT_20261207.md:250-267`; `portal/modules/security/core/investigator/challenge.py:281-332`, `365-380`). In the seven traced cases with `CN=1`, five excluded `cannot_tell` rulings still contain non-open step entries: attack C3, C9, C11, C12 and quiet C5. The other two (attack C7 and quiet C6) contribute only open entries. **Risk/evidence limit:** a simple filter is unsafe: when the actual quiet C5 record is passed through the current pure verdict helpers with only counted rulings' step entries, its output changes from `decide` to `act`; the excluded S32 had grounded, bearing step support but was `cannot_tell`. Preserve the analyst's hold for that case unless live evidence justifies another disposition. **Live proof:** fresh held receipts for both records and one unseen day; compare the full `verdicts[].steps`, case vote counts, `cited_nothing`, ruling evidence, and matching source rows. Unsupported steps must not independently move a case to action; quiet C5 must not be promoted by a naive filter; attack C1 must remain `act`.

3. **Keep reproducibility as a separate receipt gate before interpreting outcome drift.** **Property:** replayable records must reproduce their cases and labels; a digest mismatch is recorded as a reproducibility failure, not treated as outcome evidence. R1's brief reported `RuntimeError: record differs from its completion digest` for both records, but this follow-up did not run replay or recompute either digest. This remains the research note's H2 direction (`docs/research/IMPROVEMENT_20261207.md:269-287`). **Live proof:** retain the complete held records for both days and one unseen day, and report code, source, window, model/backend, digest result and verdicts. Interpret outcome drift only after the receipt passes. Attack C1 must remain `act` in a fresh live result. **Risk:** receipt integrity does not reduce over-raising by itself, and the R1 replay report is unverified against these newly supplied copies.

No direction proposes a scenario dictionary or a threshold tied to these
datasets.

## Replay failure location

The R1 brief reported `RuntimeError: record differs from its completion
digest` for both records. In `portal/modules/security/core/investigator/replay.py:151-159`, `replay()` checks
that the status is complete and that the stored digest equals
`record_digest(record)`; that exception is raised at line 158 before the
recording source is created at line 159 or investigation is re-derived. This
follow-up did not run replay or recompute the digests, and did not change it.
