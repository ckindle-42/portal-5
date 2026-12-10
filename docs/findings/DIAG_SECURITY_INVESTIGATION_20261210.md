# DIAG — why the reference investigation was deep and expensive, and why the casefile is fast and shallow — 2026-12-10

Diagnosis only. No product code. Every **ESTABLISHED** claim is tied to the reference record, the casefile receipt, or a file:line in this worktree. **HYPOTHESIS** is labelled and is not a cause.

Sources read:

- Record `767da6769ffa4e0e9223c007f5409210` at `/Users/chris/AI_Output/review/investigations/767da6769ffa4e0e9223c007f5409210/record.json` (code stamp `12cee7f54bbe58b84f3436c9e1c0951bd643484a`). 543 results: 442 `kind=query`, 101 `kind=trace`. 8 cases, 45 findings, 24 rulings, 34 sessions, 353 model turns.
- Summary `/Users/chris/projects/portal-5/results/security_reference/investigator_botsv2_0824_reference.json` (`queries` 442, `wall` `~2h45m (20:27Z-23:12Z)`).
- Casefile receipt `/Users/chris/projects/portal-5/coding_task/scratch/casefile_btun_live_20261210.json` (host `wrk-btun`, same window, 18 Splunk queries, wall 95.065 s, 2 model calls).
- Fact list F1–F12 in `coding_task/generated/BRIEF_CASEFILE_EVIDENCE_REACH_20261210.md`.
- Prior design: `docs/research/DESIGN_HUNT_BLEND_20261208.md`, the hunt section of `docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md`, `docs/findings/SECURITY_T0{47,32,54,48,20}_20261210.md`, the security sections of `docs/research/LANDSCAPE_DEEP_20261210_*.md`, S1–S4 in `docs/research/TRIAL_CATALOG_20261210.md`.

The two runs are different jobs. **ESTABLISHED:** the reference record has no lead entity. `workspace` is `security-investigator`, `max_parts` is 3, `budget` is 25, `lead_budget` is 30, and `bootstrap` opens one investigate session per census part (`portal/modules/security/core/investigator/team.py:252-311`). The casefile receipt is one host lead (`entity.type=host`, `entity.value=wrk-btun`) through `investigate()` (`portal/modules/security/core/casefile/engine.py:389-397`). Cases 3–8 are estate judgements the casefile run was not asked to produce. The depth comparison that matches the brief is F1–F12 inside case 1.

## What wrote the record

**ESTABLISHED** field map, from this worktree (the run's code stamp is an ancestor; these writers still own the same fields):

| Record field | Writer |
|---|---|
| `id`, `source`, `window`, `budget`, `lead_budget`, `challenge`, `follow`, `results`, `cases`, `findings`, `queries` | `new_record` in `portal/modules/security/core/investigator/jobs.py:227-250` |
| `census`, `language`, `guide`, `parts`, `sessions`, `estate_hosts` | `bootstrap` in `team.py:252-311`. Census text is `spl_estate` "rarest first" (`spl_estate.py:92-96`). The guide the model saw is `evidence_splunk.py:73-84` |
| Each `results[]` entry (`number`, `kind`, `question`, `answer`, `shown`, `session`) | `loop._entry` (`loop.py:918-931`) after `loop._search` (`loop.py:1613-1628`) calls `SplunkEvidence.query` or `trace` |
| `answer.seconds`, `answer.error`, `answer.rows` | `SplunkEvidence` notes (`evidence_splunk.py:1307-1348`). "No rows matched… tstats sees only index-time fields" is the empty-result hint when no field has been remembered yet (`evidence_splunk.py:1359-1368`), including for a search that is not `tstats` |
| `sessions[].turns[]` with `response.usage` and `response.portal_timings` | `loop.observe` then `team._drive` (`team.py:650-694`) |
| `findings[]` | model `finding` tool, `loop._record_finding` (`loop.py:1442`) |
| `cases[].steps[].results` | model `case` tool, `loop._record_case` (`loop.py:1343`) |
| `rulings[]` | model `ruling` tool, `loop._record_ruling` (`loop.py:1656`) |
| `verdicts[]` | `challenge.decide` (`challenge.py:203`, `challenge.py:517`) |
| `followed_rounds` | `team.py:1119-1121` |
| `queries` 442 | sum of `sessions[].queries`. Traces do not increment it (`loop._trace_tool` says a trace uses no query, `loop.py:115-132`) |

`turns` at the top of the record is an empty list. Per-session `turns` hold the model calls. Top-level `queries` is 442 and matches the query results.

## Cost anatomy

Classification of the 442 queries, exclusive, in this order:

1. **redundant** — the normalized question (lowercase, collapsed whitespace) already occurred.
2. **error** — Splunk or the guard rejected the search (`Splunk rejected`, HTTP 400, or `Not run:`).
3. **empty** — zero rows, including the "No rows matched" note and two out-of-window guards that returned no rows.
4. **productive** — one or more rows, and the result number is named by a finding `results`, a case step `results`, a case `results`, or a ruling `evidence`.
5. **exploratory dead end** — one or more rows, and nothing above cites it.
6. **other** — none of the 442 landed here.

Search time is the sum of `answer.seconds`. Model time is that turn's `portal_timings.total_s` split evenly across the `query` actions in the turn, matched to stored results by question text. 11 query actions were sent and never stored (a session's last action after the budget); their 208.7 s sits outside the 442. Turns that issued no query are not forced into a class.

Global wall is not the sum. Sessions overlap (`parallel` 3, `search_parallel` 3). The completion timestamps on `response.created` span 9,310 s (2 h 35 min) from the first turn to the last. The summary file's `~2h45m (20:27Z-23:12Z)` is that file's string; this diagnosis does not re-derive the clock labels. Summed model time is 22,016.7 s across 353 turns, larger than the wall because sessions run together.

| Class | Queries | Search seconds | Model seconds on the turns that issued them | Where they sit |
|---|---:|---:|---:|---|
| productive | 264 | 497.8 | 8,121.2 | investigate 43, follow 65, connect 5, challenge 151 |
| empty | 127 | 248.0 | 3,043.3 | investigate 15, follow 38, connect 1, challenge 73 |
| error | 11 | 3.2 | 210.3 | investigate 3, challenge 8 |
| redundant | 2 | 1.3 | 17.3 | challenge 2 (R335 repeats R331 `torproject`; R486 repeats R447 `index=* 45.77.65.211 \| head 20`) |
| exploratory dead end | 38 | 172.6 | 711.9 | investigate 11, follow 13, challenge 14 |
| other | 0 | 0 | 0 | |
| **442 total** | **442** | **922.9** | **12,104.0** | |
| Turns with no query (not a query class) | 98 turns | — | 9,703.8 | investigate 659.5, follow 1,768.6, connect 349.7, challenge 6,926.0 |
| Query actions never stored | 11 | — | 208.7 | outside the 442 |

Role totals (model time is the whole turn, so the no-query turns are included):

| Role | Sessions | Queries | Search seconds | Model seconds |
|---|---:|---:|---:|---:|
| investigate | 3 (slots 0–2) | 72 | 300.0 | 1,988.2 |
| follow | 6 (slots 3–8) | 116 | 213.4 | 4,351.5 |
| connect | 1 (slot 9) | 6 | 4.2 | 521.7 |
| challenge | 24 (slots 10–33) | 248 | 405.4 | 15,155.3 |

Traces are free of the query budget and are not in the 442. **ESTABLISHED:** 101 traces, 1,387.2 s of search time inside them, 73 cited. Case 2's pre-window counts are trace rows (R105, R175, R250 on `45.77.65.211`), which `loop.grounded` refuses as the sole basis of a ruling (`loop.py:954-958`).

Mean search time is 2.09 s. Eighteen queries at 10 s or more account for 418 s. The two that hit the 60 s cap are R13 (60.1 s, dead end, 9 rows, note: stopped after reading 18,477,295 events) and R17 (60.4 s, productive because case 7 cites it, stopped after 10,356,957 events). Both are `stats count by host` across a host list with no sourcetype.

Empty breakdown, by the question text: other named sourcetype 39, no sourcetype 38, Windows event sourcetypes 23, `stream:` 15, an explicit `earliest=` 12. Ten questions mention `tstats`; three of those are errors. Emptiness here is the model naming a field or sourcetype the events do not answer, not a `tstats`-only hunt.

The 11 errors, all zero rows: R1 `tstats` not first; R70 and R79 `rex` with no named group; R262 `datamodel=*`; R425 a parenthesis the parser rejected; R473 backticks refused by `spl_guard`; R498 `head _raw`; R509, R510, R535 `where _time>=2017-08-24T00:00:00Z` (the `T` is not an operator); R540 `where` with a non-boolean `OR`.

**ESTABLISHED:** exact re-asking is not the cost. 440 of 442 questions are unique after normalization. The expensive repeat is a new SPL string aimed at a fact a previous session already returned.

Of the 264 productive queries, 151 are challenge sessions. **ESTABLISHED:** the case-1 pivots are already in investigate and follow rows before challenge starts at slot 10. First row hit, by result number: `wrk-btun` R13 (slot 0), `10.0.2.107` R22 (slot 2), `billy.tun` R40 (slot 0), `service3` R32 (slot 0), `4648` R35 (slot 0), `160.153.91.7` R10 (slot 2), `hildegardsfarm` R25 (slot 2), `admin@hildegardsfarm.com` and `I_love_daves_basement` R179 (slot 6), `wget64` R44 (slot 2), `nc.exe` / `psexec.exe` / `dns.py` / `/download` R89 (slot 5), `-enc` and `45.77.65.211` and `HKLM:\Software\Microsoft\Network` R80 (slot 0), `svcvnc` R21 (slot 0). Challenge then spends 248 queries re-deriving them.

**ESTABLISHED:** 129 questions contain one of `wrk-btun`, `billy.tun`, `10.0.2.107`, `10.0.2.109`, `160.153.91.7`, `hildegardsfarm`, `45.77.65.211`, `svcvnc`, `winsys32`, `psexec`, `nc.exe` (310.5 search seconds). The other 313 questions (612.4 s) do not. Those 313 are the estate baseline and the challenge of ordinary cases: challenge 194, follow 63, investigate 53, connect 3.

Sampling on the run is `temperature` 1.0, `top_p` 0.95, `top_k` 20 (`record.sampling`). The model string is `Qwen4-35B-A3B-oQ4e-mtp`.

## Fact provenance

A chain is the earliest stored result whose rows contain the pivot, then the result numbers the case step cites. Sourcetype is the `sourcetype=` on that search, or the `sourcetype` cell when the row has one. "Chose it" is the session role and the case step that cites the rows. Traces are marked; they are not part of the 442.

`get.php` and `amsi` / `amsiInitFailed` occur in **zero** result rows. **ESTABLISHED:** trace R229 (`get.php`, slot 8) returned 0 rows and its error says the value appears in no event in the lookback or the window. Query R266 searched a sysmon sourcetype name for `amsiInitFailed` and returned 0 rows. Case 1 `unsupported` includes `admin/get.php` and `04:30:53`; `unshown` includes `get.php`. The reference claim still states the URL and an AMSI decode. Those two strings are the model's reading of the encoded command, and the record's own checker did not find them in shown rows.

### F1–F12 (case 1)

| Fact | Minimal chain | Sourcetype | Pivot | Step that chose it | Deterministic step | Judgement |
|---|---|---|---|---|---|---|
| F1 origin wrk-btun / 10.0.2.107 / billy.tun | R13 host counts (rows include wrk-btun; dead-end class because case 1 does not cite R13) → R22 pan:traffic row with `src_ip` 10.0.2.107 → R40 Security log `billy.tun`. Case step 1 cites R119 for the session process | pan:traffic on growler; WinEventLog Security; xmlwineventlog | host, then IP, then user | investigate slot 0 and slot 2, before case step 1 (03:29, wrk-btun, results R119) | host inventory; IP from a traffic row; user from 4688/sysmon | which host to follow in an estate with no lead |
| F2 service3 used by billy.tun | R32 first `service3` cell → R35 EventCode list including 4648 → step 7 cites R230, R228, R56 | WinEventLog Security | user `billy.tun` → user `service3` | follow, case step 7 (03:55, six hosts) | 4648/4624 aggregate by src user, dest host | calling the credential stolen |
| F3 FTP from 160.153.91.7 / hildegardsfarm.com | R10 pan:traffic `deny` rows already contain 160.153.91.7 → R25 stream:dns for that IP → step 3 cites R168, R179, R186, R89, R100 | pan:traffic, then stream:dns, then stream:ftp on jupiter | IP, then domain | follow slot 5–6, case step 3 (03:36, wrk-btun → :21) | IP→domain via stream:dns; IP→FTP methods via stream:ftp | following a denied IP seen on the firewall sensor |
| F4 FTP login and password | same stream:ftp rows; R179 cells contain `admin@hildegardsfarm.com` and `I_love_daves_basement`. Trace R198 counts the password | stream:ftp | IP → FTP USER/PASS fields in `_raw` | follow slot 6, case step 3 | parse FTP methods from stream:ftp | none for the bytes; the bytes are in the row |
| F5 `/download` and the seven tools | R44 first `wget64` in stream:ftp → R89 NLST/RETR names (`nc.exe`, `psexec.exe`, `dns.py`, and the rest) | stream:ftp on jupiter | dest IP | follow slot 5, case step 3 | RETR/NLST extraction | none for the names |
| F6 encoded PowerShell (AMSI, UA, RC4, cookie) | R80 xmlwineventlog command line on venus contains `-enc` and the base64. Plaintext `amsi` and `get.php` are not in any row. One stream:tcp row (R324) contains the letters `rc4`; this diagnosis does not treat that as the key | xmlwineventlog | host venus + user service3 + EventID 1 | investigate slot 0, finding 1 and case step 8 | pull process command lines; base64-decode | what the decoded script is |
| F7 C2 45.77.65.211:443 /admin/get.php | R80 command line contains the IP. R237 stream:tcp `stats by src_ip dest_port` is the beacon table (10.0.2.107, 1686 packets, 443). R250 trace is the same IP across sensors. `admin/get.php` is absent from rows | xmlwineventlog, then stream:tcp on jupiter | IP | investigate slot 0 for the IP; follow slot 8 for the beacon table (case steps 1 and 14, results include R237, R250) | command-line URL/IP extract; stream:tcp group by src_ip | the URL path, which the trace did not confirm |
| F8 same backdoor on wrk-klagerf, venus, mercury | R80 venus command line; step 9 cites R89, R230, R191 for klagerf; step 13 cites R243, R248, R235, R231 for mercury | xmlwineventlog and WinEventLog on each host | user service3, then each dest host | follow slots 3 and 5, case steps 8, 9, 13 | for each 4648 dest host, read EventID 1 command lines | deciding the command lines are the same backdoor |
| F9 local svcvnc, and FROTHLY\svcvnc on mercury | R21 rows contain `svcvnc` (slot 0, Active Directory / WindowsUpdateLog sample). Step 4 cites R233, R40, R47 (4720/4732 on wrk-btun). Step 13 cites the domain account on mercury | WinEventLog Security 4720/4724/4732/4738 | account name | investigate slot 0, then follow, case steps 4 and 13 | 4720/4732 by account name | none for the account events |
| F10 scheduled task Updater | the string is inside the R80 command line (`/TN Updater`). Step 5 cites R241, R235 (schtasks and the SYSTEM run) | xmlwineventlog | host + `Updater` | follow slot 8, case step 5 | extract `/TN` from schtasks command lines | none for the task name |
| F11 payload in HKLM\Software\Microsoft\Network debug | the path is inside the same R80 / R241 command line (`(gp HKLM:\Software\Microsoft\Network debug).debug`). No query returns the registry value's contents | xmlwineventlog command line | the `gp` path in the task action | case step 5 | read that registry value from WinRegistry | what the value stores |
| F12 beacons stop together 04:30:53–04:31:31 | R237 `max(_time)` per src_ip on stream:tcp to 45.77.65.211. Step 14 cites R237, R250, R132. The literal `04:30:53` is in case 1 `unsupported` | stream:tcp | dest IP | follow slot 8, case step 14 | min/max `_time` by src_ip for that dest | that "stopped together" is one action |

### Cases 2–8

Each row is one handed-in step. The chain is the step's own `results`.

| Case | Step | Chain | Sourcetype / pivot | Deterministic | Judgement |
|---|---|---|---|---|---|
| 2 hostile, C2 before the window | 1, results R105, R107, R138, R250 | trace of 45.77.65.211, then gacrux access_combined / apache_error / netstat | IP; trace `before` counts | trace plus a raw read of the sourcetypes the trace names | whether pre-window forum traffic is the actor |
| 2 | 2, results R175, R250 | same IP, sensor trace only | IP | trace | "stray contact" vs targeting |
| 3 ordinary, Tor on wrk-aturing | 1, R217, R152, R171 | stream:dns for the mirror IPs; trace `dist.torproject.org` | domain, then answer IP | DNS query/answer extract | that the mirrors are the official ones |
| 3 | 2, R193, R206, R205, R202, R218, R221 | process create for firefox.exe/tor.exe; suricata and stream:tcp :9001; trace of a relay IP | host, process, dest port | process-name and dest-port filters | ordinary vs tied to the intrusion |
| 4 ordinary, ust-af.com | 1, R97, R99, R23, R65 | traces of the domain and 195.22.26.248; suricata alert; stream:http in a two-minute window | domain, sinkhole IP | trace plus one narrow HTTP read | benign-blocked |
| 5 ordinary, SSH noise | 1, R19, R24, R37, R41, R73, R143 | linux_secure samples, `Accepted` count, auditd/linux_audit | host gacrux, eridanus | failed-vs-accepted auth count | "background noise" |
| 6 ordinary, port 135 | 1, R23, R46, R133, R134, R135, R154, R96 | suricata signature, then WinEventLog 4624 showing 10.0.1.1 as GROWLER, trace of 10.0.1.1 | IP → host via 4624 workstation | IP→host from 4624; signature count | monitoring vs scan |
| 7 ordinary, estate baseline | 1, 28 result numbers from slots 0–5 | per-host samples (mysql, access_combined, smtp, pan:system, symantec, powershell, weblogic) | each estate host from the census part | a fixed per-sourcetype sample | "nothing hostile" across unread remainder. Verdict `where` is `decide`, hostile votes 0, ordinary votes 0, `cited_nothing` 3 |
| 8 ordinary, mercury 4625 | 1, R255, R257, R251, R165, R170, R133 | 4625 samples and an aggregate by source address; trace of 10.0.1.220 | host mercury, source IP | 4625 group by status and source | loopback misconfig vs attack. `thin` is `[5]` |

## Which steps needed judgement

**ESTABLISHED** from the chains above. A deterministic typed operation can do the read once a pivot is known:

- entity→events: census host list, then `stats count by sourcetype` for one host (the reference's wide version of this hit the 60 s cap).
- IP→host and host→IP: a pan:traffic or stream row, or a 4624 workstation field, or a trace. F1's address, F3's FTP server, F6's beacon, and case 6's growler all arrived that way.
- process tree and command line: xmlwineventlog EventID 1 or WinEventLog 4688, parent image plus command line.
- auth graph: 4624 and 4648 by src user and dest host (F2, F8's logons).
- account and task: 4720/4732 and schtasks `/TN` (F9, F10).
- decode: base64 in the command line (F6). The record never stores the decoded AMSI text, so a decode step is still missing in the product.
- FTP transcript: stream:ftp methods on the sensor, keyed by dest IP (F3–F5).

**ESTABLISHED:** the model had to judge (1) which census host or odd IP to follow when the job is a whole window, (2) whether a second host's command line is the same backdoor, (3) ordinary vs hostile for Tor, the sinkhole, SSH, port 135, and mercury 4625, (4) the decoded meaning of the payload, including strings the rows do not contain.

The casefile run was given the host, so judgement (1) was already spent by the caller. Judgement (2)–(4) is what a later reader is for, after the typed reads exist.

## Casefile gap

Receipt cost: wall 95.065 s, 18 Splunk queries, 41.591 Splunk seconds, 2 model calls, 53.468 model seconds, pack 32,549 characters. Verdict `malicious`, 9 grounded claims of 11 checked, grounding mode `strict_literal_marker_fallback`. `followup_notes` is empty. `scope_command.available` is true and the command was not part of this run.

**ESTABLISHED** query accounting against `EvidenceCollector.build_pack`: 6 CIM coverage `tstats` + 6 entity `tstats` (`evidence.py:666-724`) + prior-window network coverage and destinations (`evidence.py:753-778`) + two `| metadata … | sort - totalCount | head 20` (`evidence.py:1014-1018`) + one `fieldsummary` + one raw fallback (`evidence.py:1117-1140` calling `_fallback_query` at `1099-1116`) = 18. The receipt has 19 sections because "Network destination first-seen comparison" and "Casefile section result counts" are derived, not searches. The fallback section is 0 rows, status `no_coverage`, elapsed 0.557 s, and its error text is the generic empty hint that mentions `tstats`. **ESTABLISHED:** that sentence does not mean the fallback command was `tstats`. At this HEAD the fallback is a `search` of `sourcetypes[:3]` plus the quoted entity and `| head 16`. The receipt's metadata rows, in order, are WinRegistry, Perfmon:Process, mysql:server:stats. **HYPOTHESIS:** those three plus `"wrk-btun"` are why the fallback returned nothing. The receipt does not store the SPL string.

The second model call is the grounding attempt. Mode `strict_literal_marker_fallback` means `_ollama_score` raised and the literal-marker check ran (`reader.py:536-548`). It is not a second evidence read. `engine._follow_up_read` only reads again when a follow-up is accepted (`engine.py:265-296`). Phase 1 rejects a pivot: `engine.py:260-261` returns "phase 1 does not expand pivots".

Token counts in the receipt pack (the evidence sections serialized): `wrk-btun` 37, `billy.tun` 20, `service3` 6, `updater` 1, `frombase64` 1, `ftp.exe` 2, `winsys32` 1, `debug` 2. Zero occurrences of `10.0.2.107`, `160.153.91.7`, `hildegardsfarm`, `admin@hildegardsfarm`, `i_love_daves`, `nc.exe`, `psexec.exe`, `wget64`, `dns.py`, `amsi`, `45.77.65.211`, `get.php`, `svcvnc`, `-enc`.

Network_Traffic evidence is four rows: dest `FROTHLY.LOCAL`, `10.0.2.255`, `venus.frothly.local`, `wrk-btun`, app `C:/Windows/system32/NTOSKRNL.EXE` on three of them. The host-keyed CIM query (`ENTITY_FIELDS` Network_Traffic host = `All_Traffic.src`, `All_Traffic.dest`, `host`, `evidence.py:49-52`) did not return stream:tcp or stream:ftp.

| Fact | What the pack has | Chain step the casefile lacks |
|---|---|---|
| F1 | hostname and `billy.tun` on Endpoint.Processes and as Authentication `src_user`. The address 10.0.2.107 is absent | host→IP. The reference's first address row is pan:traffic `src_ip` on growler (R22), then a trace |
| F2 | six successful Authentication rows, `src_user=billy.tun`, `user=service3`, dest hosts named. `Authentication.src` is `unknown` on those rows | nothing required for the brief's FOUND grade. The 4648 raw event and the source IP are unread |
| F3 | `ftp.exe -i -s:winsys32.dll` in a process command line. No dest IP, no domain | stream:ftp (or pan:traffic) keyed by the host's IP. Metadata top 20 never names `stream:ftp`; the loudest names are WinRegistry, Perfmon, mysql, collectd |
| F4 | no FTP USER/PASS | the same stream:ftp transcript (R179) |
| F5 | no tool names | stream:ftp NLST/RETR (R89) |
| F6 | the schtasks action's `FromBase64String((gp HKLM:\Software\Microsoft\Network debug).debug)`, cut in the displayed cell. No `-enc` blob, no AMSI plaintext | the 100-of-162 process cap, the 20-row display cap, and the 2,000-character cell cap (`evidence.py:24-26`) dropped the long command line, and there is no decode |
| F7 | no 45.77.65.211. Network rows are ntoskrnl and the domain | stream:tcp/http on the sensor, keyed by 10.0.2.107, plus the command line that contains the IP (R80, R237) |
| F8 | the service3 logons to venus, mercury, wrk-klagerf, and three swept hosts. No process rows for those hosts | a read of each dest host. `investigate()` does not call `scope_case`, and phase 1 forbids pivots |
| F9 | no `svcvnc` | WinEventLog 4720/4732 on wrk-btun and the lateral hosts (reference R233, R40) |
| F10 | the Updater schtasks command is in the shown process rows | none for the task name. The later SYSTEM execution is unread |
| F11 | the registry path appears inside that same command. The value's bytes do not | a WinRegistry read of that value |
| F12 | no beacon timestamps | stream:tcp min/max `_time` by src_ip for 45.77.65.211 (R237) |

The brief's sentence that the raw fallback "uses tstats" and therefore cannot see raw events is the generic hint, not the command. **Change** that premise. The fallback did run as a raw search and still added no fact, because it searched the three loudest sourcetypes rather than the sourcetypes the reference census lists rarest-first and rather than the sensor sourcetypes that hold FTP and the beacon.

## What this does to the current design

| Prior decision | This record | Disposition |
|---|---|---|
| Blend design: keep the investigator as the question layer; code checks reads; add candidate context before the narrative (`DESIGN_HUNT_BLEND_20261208.md` decision and the code/model table) | The model did choose every next search. That choice is 22,016.7 s of model time and 127 empty searches. The facts that distinguish case 1 are typed pivots once the first IP or user is known | **Change** the split for those pivots. Host→IP, stream sourcetype by that IP, 4624/4648 by user, EventID 1 command line, 4720 by account, schtasks `/TN`, and base64 decode are code. Keep the model for which lead to open and for ordinary vs hostile. Keep Pipeline as the model gateway |
| Approach note: keep the query path, rewrite the act rule (`APPROACH_COMPLIANCE_HUNT_20261208.md` §3.1) | Case 1 verdict `where` is `act`. The cost and the F3–F7 gap are the query path and the missing typed reads, not the act tally | **Change.** The act rule is a separate defect. Leaving the query path as it is keeps the 442-query shape |
| T032 census and extraction maps, blocked (`SECURITY_T032_20261210.md`) | The investigator already has a full rarest-first census (`spl_estate.py:92`). The casefile has a 20-row volume catalog (`evidence.py:1016-1017`). The missed facts are in sourcetypes that catalog cuts off before it reaches them | **Keep** the direction "casefile should see the census". **Change** the blocked LLM map: F3–F5 did not need a synthesized field map. They needed `stream:ftp` on the sensor, keyed by an IP a traffic row already showed |
| T054 entity-keyed CIM join, blocked as already present (`SECURITY_T054_20261210.md`) | `scope.py:609-622` does join Authentication and Network_Traffic with `tstats`. This investigate receipt never called it. The reference's FTP and beacon joins are raw `stream:ftp` and `stream:tcp`, which the CIM Network_Traffic section did not return | **Change** the hope that another CIM `tstats` join recovers F3, F5, F7, F12. Those rows are raw sourcetypes on jupiter and growler. **Keep** scope for the lateral hosts (F8, F9), and run it from the lead instead of leaving it as a second command |
| T047 downgrade and missing-logs vocabulary, no such ledger in casefile (`SECURITY_T047_20261210.md`) | Case 1 stayed hostile/act while `unsupported` lists `admin/get.php`. The casefile closed `malicious` on the truncated process slice while `missing_evidence` lists the FTP dest, the decode, and the registry value | **Keep.** A hostile label with named gaps is what both runs already do. It does not by itself recover the missing rows |
| T048 more model contexts (`SECURITY_T048_20261210.md`) | The reference already splits work into 34 sessions. Challenge alone is 15,155.3 model seconds. Depth of F4/F5 arrived in follow sessions 5 and 6, then challenge re-searched the same pivots with new SPL | **Remove** "more sessions" as the way to get F3–F12. The casefile's one reader is the cheap part (53 s). The missing rows were never fetched |
| T020 wider hunt-reasoning context, blocked (`SECURITY_T020_20261210.md`) | Exact repeated SPL is 2 queries. `_fit` does shorten old tool rows to 240 characters (`loop.py:720-731`), so a session can forget a row it already saw | **Keep** the incumbent. **HYPOTHESIS:** compaction caused some of the differently worded re-searches. This record does not separate that from challenge's fresh-session design (`challenge.py` opens new sessions per case) |
| S1 strongest path T032+T054 (`TRIAL_CATALOG_20261210.md` direction map) | See T032 and T054 rows | **Change** the combination. The measured gap is raw sensor sourcetypes joined on the host's IP, plus the other hosts' process and account events, plus a decode. A volume census and a CIM join do not substitute for those three |
| Landscape: aggregate-first census, hypothesis ledger, keep Qwen4 (`LANDSCAPE_DEEP_20261210_agy-neon.md` §0–§1; `LANDSCAPE_DEEP_20261210_flash.md` security seats) | Census-first is what the reference did, and it still spent 313 questions off the case-1 pivots. A ledger would not have created the stream:ftp rows. The seat completed the run | **Keep** the seat. **Change** aggregate-first as a complete answer: after the census, the expensive part is unbounded model SPL. A ledger helps a second run; this cost is inside one run |

## Causes

**ESTABLISHED causes of cost**

1. Challenge is a fresh investigation of each case. 24 sessions, 248 queries, 405.4 search seconds, 15,155.3 model seconds (the largest block of the 22,016.7 s summed model time). The case-1 pivots are already in slots 0–8.
2. Model time dwarfs search time. 127 empty searches cost 248 s in Splunk and 3,043 s in the model that wrote them. Authoring SPL is the metre, not the index.
3. The job is an estate window, so most questions are not the intrusion. 313 of 442 questions do not name a case-1 pivot (612.4 of 922.9 search seconds).
4. Follow is a new session per non-ordinary finding (`team.py:1049-1068`), two rounds, budget 20. That is 116 queries and 4,351.5 model seconds. It is also where F4 and F5 first appear (slots 5 and 6), so the same mechanism buys the depth.
5. A few unscoped aggregates dominate search time. R13 and R17 alone are about 120 s and read on the order of 10^7 events, because the model asked `stats count by host` across a host list. The guide already tells it that `tstats` is the index-only form (`evidence_splunk.py:77`). It used `tstats` in 10 of 442 questions.

**ESTABLISHED causes of shallowness on this casefile receipt**

1. No host→IP step. The pack never contains 10.0.2.107, so it cannot ask the questions that returned F3, F4, F5, F7, and F12.
2. The raw fallback reads the three loudest sourcetypes and returned 0 rows. `stream:ftp`, `stream:tcp`, `stream:dns`, and `suricata` are how the reference read the network facts, on jupiter and growler, by IP.
3. Process rows are capped (100 fetched, 20 shown, 2,000-character cells), so the `-enc` command is not in the pack. There is no decode.
4. One host only. Authentication names the other hosts; phase 1 does not pivot, and `scope` was not run, so F8 and F9 have no process or account rows.
5. The controller accepts `malicious` from the rows it has. The receipt lists the FTP dest, the decode, and the registry value as missing and still finishes. Nothing in the 18 queries goes back for them.

**HYPOTHESIS**

- Compaction in `_fit` caused some differently worded repeats. Exact repeats are too rare to establish that.
- The fallback's 0 rows are specifically the quoted short hostname against WinRegistry, Perfmon, and mysql. Plausible from the code and the metadata order; the SPL is not in the receipt.
- A CIM field map would have extracted stream:ftp. The Network_Traffic section returned ntoskrnl destinations, which cuts against that hope for this index.

## RESULT

done

## WHAT CHANGED

- `docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md`: the diagnosis. No product code, no tests.

## EVIDENCE

Counts come from one pass over the record and the receipt in this session. Class sums: 264+127+11+2+38 = 442. Search seconds sum to 922.9. Model seconds on query turns 12,104.0, on no-query turns 9,703.8, on 11 unstored query actions 208.7, total 22,016.5 against 22,016.7 from `portal_timings.total_s` (rounding). Turn `created` span 9,310 s. Casefile pack token counts and the 18-query accounting are from the receipt's sections plus `evidence.py` as cited.

## ORCHESTRATOR RUNS

No live search is required to accept this diagnosis. The records already hold the queries.

To re-check the class totals from the same file:

```bash
python3 - << 'PY'
import json, re
p="/Users/chris/AI_Output/review/investigations/767da6769ffa4e0e9223c007f5409210/record.json"
d=json.load(open(p))
qs=[r for r in d["results"] if r["kind"]=="query"]
assert len(qs)==442
cited=set()
for f in d["findings"]: cited.update(f.get("results") or [])
for c in d["cases"]:
    cited.update(c.get("results") or [])
    for s in c.get("steps") or []: cited.update(s.get("results") or [])
for ru in d["rulings"]: cited.update(ru.get("evidence") or [])
seen=set(); n={"redundant":0,"error":0,"empty":0,"productive":0,"dead":0}
for r in qs:
    key=re.sub(r"\s+"," ",r["question"].lower()).strip()
    e=r["answer"].get("error") or ""; rows=r["answer"].get("rows") or []
    if key in seen: n["redundant"]+=1
    elif e.startswith("Splunk rejected") or e.startswith("the search server") or e.startswith("Not run:"): n["error"]+=1
    elif not rows or e.startswith("No rows matched"): n["empty"]+=1
    elif r["number"] in cited: n["productive"]+=1
    else: n["dead"]+=1
    seen.add(key)
print(n, "sum", sum(n.values()))
PY
```

Worked: the printed dict is productive 264, empty 127, error 11, redundant 2, dead 38, sum 442. A different dict means the classifier here and the file drifted.

The casefile gap is already in `/Users/chris/projects/portal-5/coding_task/scratch/casefile_btun_live_20261210.json`. A new live run is the next design's proof, not this diagnosis.

## UNPROVEN

- That the running casefile process was this worktree's HEAD. The 18-query shape matches `build_pack` here; the receipt does not record a git stamp.
- The fallback SPL text. Inferred from `_fallback_query` and the metadata row order.
- Clock labels 20:27Z–23:12Z. Taken from the summary file, not recomputed.
- Whether `_fit` compaction caused any of the non-identical re-searches.
- Whether `rc4` in R324 is the payload key.
- Any claim that a code change would raise F1–F12. No code was changed and no lab query was run.

## OPEN / RISK

- Productive is "some handed-in claim cites the result", so challenge re-proof and case 7's baseline list inflate it. The role split is the cost signal.
- Case 1 `svcvnc` first appears in R21, a 10-row sample of Active Directory and WindowsUpdateLog. Later steps cite the 4720 rows. The first hit is real text in that result; it is a weak place to start the chain.
- The reference decoded `admin/get.php` and AMSI without those strings in any row. Scoring F7 as a fully evidenced fact overstates the record. The IP and port are evidenced. The URL path is not.
