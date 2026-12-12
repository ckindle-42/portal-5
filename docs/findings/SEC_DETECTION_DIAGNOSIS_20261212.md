# Why compromised leads stayed insufficient · 2026-12-12

Diagnosis of the sealed re-run after `a8e3e295b`. No product code in this change. The per-case names below are diagnostic. The fixes in the last section name no host, address, domain, case or scenario.

Packs and answers are `coding_task/scratch/builder_review_d51970q7/`. Labels and the public references are the sealed set (read-only). Live checks used `SplunkEvidence.query` from this worktree: one index, the case window, `max_seconds` 20–25, `max_rows` ≤ 40, read-only SPL, no writes. A `ROWS` receipt is a finished aggregate. A `NO_ROWS` receipt carries the control count from `evidence_splunk.py`.

## What the builder asks for

A host lead is anything that is not an address and contains no dot (`scripts/trials/sec_judgement_isolation.py:758-763`). Host reads are `host="<lead>"` plus a sourcetype list (`:890-893`, `:1649-1655`). Each family contributes one summary and one sample (`:953-1002`):

- Windows keeps an allow-list of process, logon and scheduled-task codes, a 200-character command line, and `sort count | head` (`:896-919`). File-share and registry codes are not in the list.
- osquery groups by the query `name` and drops result columns (`:967-978`).
- Process samples on the `ps` family keep only `COMMAND`, `command`, `args` or `ARGS` (`:938-949`), highest count first.
- `other` and `metrics` group by sourcetype alone (`:980-1002`). `WinRegistry` does not match the windows family (`:716-743`), so it takes this path.
- An address or a dotted name gets a sourcetype count (`:1016-1021`, `:1678-1689`) plus, for an address, one Sysmon-style process join over the estate census's windows names (`:1024-1034`, `:1679-1688`).

A search that returns zero rows while a raw-term control matches is `FIELD_NOT_EXTRACTED` and is not kept (`portal/modules/security/core/investigator/evidence_splunk.py:1762-1786`). A `TRUNCATED` activity read is not retried; only `PARSE_FAILED` is, and only over half the window (`sec_judgement_isolation.py:1483-1501`). `question_status` rows are emitted for every non-`ROWS` state, including `NO_ROWS` (`:1038-1056`). `NO_ROWS` is not a failed-question state (`:142-145`).

The prompt tells the model to cite exact cell values, to use insufficient when the rows do not decide, and, for a lead pack, to return insufficient unless a benign verdict cites a positive explanation and the lead questions completed (`:2139-2156`). The gate drops `malicious` when no citation is an exact substring of a lead row (`:2555-2563`, `:2650-2654`). It drops `benign` only for a missing lead citation, a missing activity citation, or a failed lead question whose family has no retained lead row (`:2655-2664`).

## Per case

| Case | Label recorded | Deciding evidence in the index and window | In the pack | Cited | First failure |
|---|---|---|---|---|---|
| c02 | compromised → insufficient | yes | the events, not the column | no | present, column not retrieved |
| c03 | compromised → insufficient | yes | the events, not the column | no | present, column not retrieved |
| c04 | compromised → insufficient | yes | no | no | present, wide read cut at 8s |
| c05 | compromised → insufficient | yes | no | no | present, lead scoped as a host |
| c06 | compromised → insufficient | yes, and the process chain is in the pack | yes | invalid citations | in the pack; gate rejected malicious |
| c07 | compromised → insufficient | yes | no | no | present, wide read cut at 8s |
| c08 | compromised → insufficient | yes | no | no | present, event code not in the allow-list |
| c09 | compromised → insufficient | yes | no | no | present, column not retrieved |
| c10 | benign → insufficient | attack strings absent | benign activity is present | yes, as insufficient | in the pack; prompt abstained |
| c18 | compromised → insufficient | yes | sourcetype counts only | counts only | present, role columns not retrieved |
| c19 | compromised → insufficient | yes | sourcetype counts only | counts only | present, role columns not retrieved |

None of the eleven is "retrieved, then dropped by the token cap". Omitted rows (`c02` 103, `c03` 6, `c07` 32, `c09` 123) are other samples. The deciding string is not in any kept cell. `c10`'s attack-string search is a true zero, not a window miss.

### c02 — encrypted document name on the Mac

Live, `host` + the document name, 0.833s, `ROWS`: `osquery_results` 5, `ps` 1. The five osquery rows are `name=file_events` and `columns.target_path` (5), not `columns.path`, `name`, or a command field (0.569s). The one `ps` row contains the name in the event text (`…pptx.crypt_/Volumes//FROTHLY/Home/`) and not in `COMMAND` / `command` / `args`.

The pack has the osquery aggregate and not the path: `Q010.004` is lead `file_events` count 269, actions and user only. The judge cited `Q008.001`, `Q008.002`, `Q010.001`, `Q010.039` and abstained. It discussed ordinary processes, osquery packs and a plist name. It never saw the document name. `Q008` and `Q010` are `TRUNCATED` (first 50 of 323 and of 54). That truncation is not what removed the path: the path was never a selected column (`:967-978`).

### c03 — USB file name on the other Mac

Live, the file name on the lead that day, 0.563s: `osquery_results` 5, all `columns.target_path`, `name=file_events` (0.559s). The public C2 names are not on this host field; they are not the host evidence.

`Q009.010` is that same `file_events` row, count 5, in the pack, with no path. The judge cited it as a monitoring pack and abstained on truncation plus plist names. The five events are the file. The column that distinguishes them was not retrieved.

### c04 — patent name and mailboxes on the workstation

Live, the three public strings on the lead, 0.553s: `WinEventLog` 2, `WinRegistry` 4, `xmlwineventlog` 5. The two classic events are EventCode 4688 and the string is in `Process_Command_Line` (2 of 2, 0.561s), which the windows read already coalesces (`:909-913`). Registry event text holds the document name and `data="http://www.berkbeer.com/"`. `xmlwineventlog` is EventCode 1 (5).

`Q007` `windows_activity` is `TRUNCATED`: stopped at 8s after 13,270 events, 21 rows. None of those rows contains the document name, the mailbox or the domain. `Q009` `other_activity` completed and kept sourcetype counts, including registry, with no value. The command-line read would have kept the 4688 rows had it finished. It was cut first. The registry copy was then aggregated away (`:980-990`).

The judge cited routine process and task rows and returned insufficient. It did not discuss the document or the mailboxes.

### c05 — account, not a hostname

The lead has no dot, so it is built as a host (`:758-763`). Live, `host="<account>" | stats count` is `FIELD_NOT_EXTRACTED`, count 0, control 352: the string is in the index, not in the host field. The same window's bare term is on other sensors: `mysql:transaction:details` 578 (the account and `updatexml` sit in the statement text), `stream:http` 193 of which 146 match `form_data`, `access_combined` 24 of which 4 match `uri` (0.544–0.557s).

The pack's host-scoped windows and other reads are `FIELD_NOT_EXTRACTED` (controls 3 and 263) and were discarded. `Q005` mention counts and `Q010` destination counts are `context`. No cell contains the account or `updatexml`. The judge's stated reason is the one the rows support: every row is context, and the lead questions did not complete. That abstention is correct for this pack. The failure is the scope.

### c06 — webshell process chain is in the pack

Live on the lead: `3791.php` and `poisonivy` sum to 0. `40.80.148.42` is on `iis` (20,968) and `xmlwineventlog` (191). `imreallynotbatman` is on `iis` (12,052). Of the IIS rows that match either string, `c_ip` holds the address on 20,967 and `cs_uri_stem` holds the site name on 113 (0.547s). Those columns are not in the pack. `Q009.001` is `iis` count 22,401 only (`:980-990`).

The process chain is in lead rows. `Q007.003` is `w3wp.exe` → `php-cgi.exe` as the Joomla pool. `Q007.006` is `php-cgi.exe` → `cmd.exe` (count 8) with command lines `dir`, `move` of a jpeg, and `move` to `imnotbatman.jpg`. The model returned `malicious`. Its interpretation was that this chain "is the signature pattern of web-shell / remote-command execution against the web application, not of normal application logic." Every citation is a labeled concatenation (`parent: …; process: …`), and none of those strings is a substring of one cell, so `_valid_citation` rejects them (`:2555-2563`). The gate recorded `insufficient` / `no_lead_evidence` (`:2650-2654`). `failed_lead_question_ids` is empty. The prompt asked for exact values (`:2153`); the gate is what changed the recorded verdict.

### c07 — ransomware name on two process-create events

Live on the lead: `WinEventLog` 2 and `xmlwineventlog` 2. The classic pair is EventCode 4688 and `Process_Command_Line` (2 of 2). The XML pair is EventCode 1 (2). Both codes are on the windows allow-list (`:905-908`).

`Q007` is `TRUNCATED` after 12,500 events, 21 rows. No kept cell contains the name. The judge saw compiler and diagnostic processes, called the read incomplete, and abstained. The column the read already asks for was not in the partial result.

### c08 — ransomware name on a file-share event

Live on the lead: `WinEventLog` 986, all EventCode 5145, all `Relative_Target_Name` (0.549s). 5145 is not on the allow-list (`:905-908`). `Q007` also timed out at 8s after 12,500 events and returned 0 rows, so the allow-list was never the only thing that went wrong, but a finished allow-list search still cannot emit 5145. `Q009` is a registry count. The judge abstained because the lead rows are one registry count and two truncated DNS destinations, and the windows questions failed (`failed_lead_question_ids` `Q006`, `Q007`). The name was not there to cite.

### c09 — miner name in a DNS query

Live, `sourcetype=stream:dns` on the lead: `query` `coinhive.com` 4 and five `wsNNN.coinhive.com` values at 2 each (0.549s). The network sample groups by destination address and port (`:1005-1013`), not by `query`. No pack cell contains `coinhive`. `Q014` is `TRUNCATED` (first 50 of 467) and 123 further destination rows were omitted by the token cap; those rows are addresses, not query names. The judge discussed VPN, StickyKeys pack names and a truncated process list, and abstained. It did not see the DNS name.

### c10 — benign workstation, attack strings absent

Live, the lead plus the published attack strings for this window: `NO_ROWS`, control 0 (1.133s). The loss is not a missed attack. Lead process rows are in the pack (`Q007` `ROWS`, 22 rows, not truncated). The judge cited them, described Windows components and installed products, and still returned `insufficient`. Its procedural reason:

> the only question_status rows supplied are host_binding and host_binding_fallback, and both carry state NO_ROWS, so the questions that read the lead did not complete with rows; no benign verdict can be issued on that basis

Those rows are `S002` and `S003`. `NO_ROWS` is a finished empty binding (`:1549-1563`), and the gate does not treat it as a failed question (`:142-145`). `failed_lead_question_ids` is empty, and the activity citations would have satisfied the benign gate (`:2655-2664`). The prompt's sentence that any question_status state forbids benign (`:2143-2145`) is what the model applied. It also kept a second, substantive abstention: RealVNC with a hash on the command line, `cscript`, and `schtasks /change /enable` are dual-use, and no row explains them. The prompt tells the model to abstain when the rows do not decide (`:2154`). The gate did not fire.

### c18 — address as a party

Live, `stream:tcp`: four internal sources to the lead on port 443 (1,686, 627, 519, 482) in 0.560s. `sourcetype=xmlwineventlog` + `xmlkv`: host `venus`, EventCode 3, 519 (1.092s). The Sysmon operational sourcetype the process read actually queried has 0 events for the address (1.126s). Estate `tstats` for this window lists `xmlwineventlog:microsoft-windows-sysmon/operational` and does not list `xmlwineventlog` (0.549s). Search and `tstats` disagree on the name, which `evidence_splunk.py` already warns about (`:1885-1886`). The process read uses only the `tstats` names (`:1679-1688`), so its control is 0 and it returns `NO_ROWS`.

The pack's lead rows are `Q003.001`–`Q003.006`: counts by sourcetype (`pan:traffic` 6,579, `suricata` 5,547, `stream:ip` 3,314, `stream:tcp` 3,314, `xmlwineventlog` 519, `stream:dns` 3). No source, destination, port or process. The judge said exactly that and abstained. The counts are real. They are not the deciding fields. `party_activity` never asks for them (`:1016-1021`).

### c19 — domain as a party

Live, the domain in the window, 0.555s: `suricata` 23, `stream:http` 12, `stream:dns` 6, `stream:smtp` 6, plus two endpoint sourcetypes and one registry event on the workstation. Short extracts of the event text show the DNS keys `query` and `name`, the HTTP key `site`, and the SMTP keys `sender_domain` / `sender_mailfrom` plus the mailbox in the header (0.55s each). `Q003` keeps one count per sourcetype and the sensor host. The judge cited those counts and said there is no DNS name, HTTP target or mail party, so the rows do not separate a benign correspondence from exfiltration. That reading of the pack is right. The role columns were not requested (`:1016-1021`). A domain does not run the windows or mail reads (`:1678-1689`).

## Cause groups

Eleven cases, four mechanisms. Not one bug.

| Group | Cases | Count | First failure |
|---|---|---:|---|
| Activity or party aggregate never selects the column that holds the activity | c02, c03, c08, c09, c18, c19 | 6 | present, not retrieved |
| The windows read does select the command column, and the 8s cut returns a partial set without the rare rows | c04, c07 | 2 | present, not retrieved |
| A lead that is not an indexed host is host-scoped, and `FIELD_NOT_EXTRACTED` then drops the raw term | c05 | 1 | present, not retrieved |
| The deciding rows are in the pack and the recorded verdict is insufficient | c06, c10 | 2 | judge side: gate, then prompt |

`c04` also loses a second copy in registry counts. That is group 1, and it is not the first loss: the command-line read ran first and was cut. `c06` also loses the IIS address and URI columns (group 1). That did not decide the recorded verdict: the model had already said malicious from the process rows.

## What to keep, and the smallest fix for each group

Keep census-directed reads, explicit case bounds, no unbound peer expansion, source confinement, and the rule that a time cut is not absence. Keep the benign gate's demand for a cited activity row and for no failed activity family. Do not add a planner or a model turn. The four fixes below are properties of any lead. They do not name a dataset.

**1. An activity sample groups by the column that distinguishes the activity.** A query name, a sourcetype, or a count is the summary, not the sample. The sample keeps the extracted process command, file path, registry value, DNS query, HTTP target, mail party, or flow endpoints — whichever of those the sourcetype actually returned — and the sensor. Learn the column from a narrow sample of that sourcetype when it is not one of those roles. The windows allow-list has to include the file-object code as well as process and logon, or a separate file-name read has to, constrained to that code so it does not `xmlkv` every windows sourcetype. The address process join must use the sourcetype names the mention search returned, not only the `tstats` names. Cost: no new search when the column is already on the event; one narrow sample per family when it is not (≤8s, one head). Replacing `stats by name` or `stats by sourcetype` does not add a search. Token cost stays inside the current 12,000-token pack only if the distinct-value head stays the same size as today's head. Longer path values can push a full host to the cap; rank those rows as lead activity, which the packer already does (`:651-658`). A file-name read added beside the process read is one extra search (≤8s, ≤50 rows) on a lead whose census has a windows family.

**2. A time-cut activity read is retried once, narrower, and is not the sample by itself.** The retry is one sourcetype or one event class, projects the activity column from group 1, and prefers rare distinct values over the highest count. Today's retry exists only for `PARSE_FAILED` and it retries the same text on half the window (`:1483-1501`). Cost: at most one extra search per truncated activity read (+8s). Zero prompt tokens. Do not turn the cut into a zero.

**3. Host scope follows the host census.** Run the indexed `host=` count first. If that host has no events, do not bind it and do not run host-scoped family reads. Read it as a party: the sensor, and the extracted field that contains the lead. On `FIELD_NOT_EXTRACTED`, one follow-up returns that field instead of only a status row. The control has already shown the term is present (`evidence_splunk.py:1783-1786`). Cost: the host census already runs. Failed host-scoped reads go away. The follow-up is +1 search and one row only when a projection missed a term the control found (≤8s).

**4. The prompt and the gate agree, and a citation can name more than one cell.**

- `NO_ROWS` is a completed empty result. The prompt must not treat every `question_status` row as a reason to refuse benign. Reserve that refusal for the states the gate already uses (`TRUNCATED`, `ERROR`, `PARSE_FAILED`, `REFUSED`, `FIELD_NOT_EXTRACTED`). Cost: a few dozen instruction tokens. No search.
- For `malicious`, accept a lead citation when every substantive token in the cited value occurs in the cited row, not only when the whole labeled string is one cell. A value shaped as `parent: …; process: …` fails today when those paths sit in separate cells. Cost: none at search or prompt time. Risk: a citation that borrows a single long token from a lead row would pass; require more than one token when the value has more than one, which still accepts a parent and a process from the same row.
- An installed dual-use tool is not, by itself, a third veto on top of the gate. The prompt's "otherwise return insufficient" (`:2143-2145`) is doing more work than the gate. Narrowing that sentence to the gate's three benign conditions is the whole prompt change. Risk: a real remote-access backdoor whose rows look like an installed product can be called benign if the model cites those rows. The gate still requires the citation to be a real activity cell.

## Judge side, only where the pack already had the evidence

**c06.** The model concluded malicious. The recorded abstention is the gate, reason `no_lead_evidence`. The stated interpretation was that `php-cgi.exe` under the web pool spawning `cmd.exe` as `IUSR` is a webshell pattern. The citations do not match the cells, so the gate is applying the rule the prompt stated. Fix 4 is the change; the retrieval of IIS `c_ip` and `cs_uri_stem` is group 1 and would not have saved this verdict on its own.

**c10.** The model concluded insufficient. The gate's `reason` is null because the original verdict was already insufficient. The stated procedural reason is the `NO_ROWS` binding status, quoted above. The prompt caused that. The gate would have kept a benign verdict that cited the activity rows. The model's other stated reason is the unexplained dual-use rows. That is the same prompt sentence, not the gate.

**c02, c03, c04, c07, c08, c09, c18, c19.** The model abstained, and the pack did not contain the deciding column. Those abstentions match the rows. They are not a judge failure. `c03` is the sharp form: the file-event row is in the pack (`Q009.010`) and is useless without the path. `c18` and `c19` state, correctly, that a sourcetype count cannot decide.

**c05.** The model abstained because no row is lead. That is true of the pack. The miss is earlier.
