# Security evidence diagnosis — 2026-12-11

**Status:** research only. No product change. Searches below were run read-only against the lab Splunk (`index=botsv2`, window `2017-08-24T00:00:00Z`–`12:00:00Z`). Token counts are the Qwen4 BPE over the reconstructed judge prompt, checked against the stored `prompt_tokens`.

The brief's premise that none of the four runs obtained the FTP transcript or the C2 timing holds for the casefile, Vigil, and the judgement pack. It does not hold for the original investigator. That run read `stream:ftp` and the `stream:tcp` timing table. Record `767da6769ffa4e0e9223c007f5409210`, code `12cee7f54bbe58b84f3436c9e1c0951bd643484a`, 442 queries, 34 sessions, status `complete`.

## 1. What consumes the judge prompt

The prompt is the function in `scripts/trials/sec_judgement_isolation.py` on the judgement-isolation branch (`_prompt`, lines 780–788): a fixed instruction plus `json.dumps` of `build_<host>.json` rows. Usage is in `judge_<host>/answers.json`.

Tokenizer: `tiktoken` BPE, vocab `/Volumes/data01/omlx-models/Qwen4-35B-A3B-oQ4e-mtp/tiktoken.model`, pattern from that checkpoint's `tokenization_qwen4.py` lines 32–40. Encoding the reconstructed user text and summing the regex pieces agree. Stored `prompt_tokens` is that count plus 22 on every host (156757−156735, 118136−118114, 110444−110422). The 22 is the chat wrapper; it is not in the row JSON.

| Host | Verdict | Measured prompt | Content tokens | Cited rows | Cited-row tokens | Cited share of content | Uncited row tokens |
| --- | --- | --- | --- | --- | --- | --- | --- |
| wrk-btun | malicious | 156757 | 156735 | 19 of 697 | 7932 | 5.06% | 148706 |
| wrk-klagerf | malicious | 118136 | 118114 | 13 of 519 | 7375 | 6.24% | 110642 |
| wrk-aturing | insufficient | 110444 | 110422 | 25 of 546 | 8428 | 7.63% | 101897 |

Uncited row tokens are content tokens minus the 97-token instruction and the cited rows. The instruction is also uncited.

### By step (content tokens)

| Step | wrk-btun | wrk-klagerf | wrk-aturing |
| --- | ---: | ---: | ---: |
| service | 73814 (47.09%) | 30211 (25.58%) | 46781 (42.37%) |
| scheduled_task | 25505 (16.27%) | 3650 (3.09%) | 17129 (15.51%) |
| process_creation | 0 | 31502 (26.67%) | 0 |
| entity_rows | 23991 (15.31%) | 26302 (22.27%) | 22896 (20.73%) |
| network_destination_summary | 15251 (9.73%) | 4954 (4.19%) | 6388 (5.79%) |
| external_destination_contacts | 9616 (6.14%) | 13626 (11.54%) | 11405 (10.33%) |
| other_internal_host_lookup | 3871 (2.47%) | 4691 (3.97%) | 4693 (4.25%) |
| account_change | 2668 (1.70%) | 2367 (2.00%) | 0 |
| ip_sourcetype_counts | 1580 (1.01%) | 501 (0.42%) | 716 (0.65%) |
| entity_sourcetype_counts | 343 (0.22%) | 214 (0.18%) | 318 (0.29%) |
| file_transfer_rows | 0 rows | 0 rows | 0 rows |
| dns_rows | 0 rows | 0 rows | 0 rows |

`process_creation` on wrk-btun and wrk-aturing returned 0 because the search answer could not be read (`JSONDecodeError` in `build_<host>.log`). The schtasks command line still arrived through `scheduled_task`.

### By row class

Class is the query step. `task/service` is `scheduled_task` plus `service`. `network summary` is the two aggregate network steps. `census` is the three `stats count by` steps. `raw XML boilerplate` is `entity_rows` (every one of those rows carries `_raw`).

| Class | wrk-btun | wrk-klagerf | wrk-aturing |
| --- | ---: | ---: | ---: |
| task/service | 99319 (63.37%) | 33861 (28.67%) | 63910 (57.88%) |
| process | 0 | 31502 (26.67%) | 0 |
| raw XML boilerplate | 23991 (15.31%) | 26302 (22.27%) | 22896 (20.73%) |
| network summary | 24867 (15.87%) | 18580 (15.73%) | 17793 (16.11%) |
| census | 5794 (3.70%) | 5406 (4.58%) | 5727 (5.19%) |
| account | 2668 (1.70%) | 2367 (2.00%) | 0 |

### By sourcetype (top of wrk-btun; the other two have the same shape)

wrk-btun: WinEventLog 61502 (39.24%), xmlwineventlog 44689 (28.51%), stream:smb 15846 (10.11%), pan:traffic 6070 (3.87%), suricata 5686 (3.63%), stream:tcp 5498 (3.51%). stream:ftp is four aggregate rows, not a transcript. wrk-klagerf is led by xmlwineventlog 48832 (41.34%) and WinEventLog 41452 (35.09%). wrk-aturing is led by xmlwineventlog 43903 (39.76%), WinEventLog 22810 (20.66%), stream:smb 15856 (14.36%).

### XML markup, raw text, duplicates

A token is markup when its BPE piece sits inside `<...>` or `&lt;...&gt;`.

| Host | Markup tokens | Markup share | `_raw` field tokens | `_raw` share | Exact-duplicate extra | Near-duplicate extra |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| wrk-btun | 20241 | 12.91% | 110119 | 70.26% | 10938 (6.98%), 16 extra rows | 42942 (27.40%), 97 extra rows |
| wrk-klagerf | 22346 | 18.92% | 83176 | 70.42% | 37144 (31.45%), 61 extra rows | 45295 (38.35%), 78 extra rows |
| wrk-aturing | 20895 | 18.92% | 74888 | 67.82% | 10157 (9.20%), 18 extra rows | 38000 (34.41%), 90 extra rows |

Near-duplicate: drop `_time`, `first`, and `last`, and strip timestamps inside `_raw`. The second and later copies are the extra. On wrk-klagerf the exact copies alone are 31% of the prompt: the same command lines are returned by `process_creation`, `service`, and `entity_rows`.

The markup share is the tags. The rest of `_raw` is the message body (labels and values together). That body is about 70% of the prompt and is where the cited command lines sit.

### What the reply actually used

Cited steps, wrk-btun: account_change 4, external_destination_contacts 5, entity_rows 4, scheduled_task 3, network_destination_summary 2, service 1. The malicious reply hangs on Q005.036 / Q005.037 (Updater schtasks, encoded parent, `C:\temp\download\`) and Q004.001–Q004.006 (svcvnc created, enabled, password reset, added to Administrators). Those rows are a few kilobytes each (Q005.036 is 4858 characters). The network citations are aggregates: Q048 is `stream:ftp` `10.0.2.107 → 160.153.91.7:21` count 184, and Q051 is `stream:tcp` to `185.35.202.221:9001`. The reply calls that FTP and calls `185.35.202.221:9001` repeated contact. It does not have a USER, PASS, filename, or `45.77.65.211` row to cite.

Exact citation strings that occur whole inside the cited row are 112, 331, and 323 tokens. Fifteen to eighteen citations are cut prefixes, so that value-level count is a floor. The row-level share above is the figure for "cited material".

Pack string coverage versus the graded reply (`judge_<host>/grade.log`):

| Host | Strings present in the pack | Graded valid / partial |
| --- | --- | --- |
| wrk-btun | F1 F6 F8 F9 F10 F11 (6/12). Missing F2 F3 F4 F5 F7 F12 | valid 1/12 (F10), partial 2/12 (F6 F11) |
| wrk-klagerf | F6 F8 F9 F10 F11 (5/12) | valid 1/12 (F10), partial 2/12 (F6 F11) |
| wrk-aturing | F6 partial, F8 present | valid 0/12, partial 0/12, verdict insufficient |

"About half of F1–F12" is the pack's string coverage on the two compromised hosts. The reply's graded facts are F10 plus two partials. The other half was never in the prompt. `45.77.65.211` occurs in zero rows of all three packs.

## 2. Where F4, F5 and F12 live

Ran with `SplunkEvidence(indexes=("botsv2",))` against the lab host in the live checkout's `LAB_SPLUNK_*` settings. This worktree has no `.env`; a first attempt to `portal5-lab-splunk` failed DNS. Counts are from the second run. Password and USER argument values were not requested.

The lead hostname is not a key onto the sensor:

| Search | Rows |
| --- | --- |
| `host=wrk-btun sourcetype=stream:ftp \| stats count` | 0 |
| `host=wrk-btun sourcetype=stream:tcp \| stats count` | 0 |
| `"wrk-btun" sourcetype=stream:ftp \| stats count` | 0 |
| `host=wrk-btun "45.77.65.211" \| stats count by sourcetype` | 0 |
| `"wrk-btun" "45.77.65.211" \| stats count by sourcetype host` | 0 |
| `"wrk-btun" ftp \| stats count by sourcetype host` | 3, all on wrk-btun: xmlwineventlog 2, WinEventLog 1 |

The address is the key. `"10.0.2.107" ftp | stats count by sourcetype host` returns stream:ftp on jupiter 23, pan:traffic on growler 18, and one row each of stream:ip, stream:tcp, and suricata.

F4 and F5, sensor `host=jupiter sourcetype=stream:ftp`. The window holds 46 `stream:ftp` events on jupiter. `10.0.2.109` accounts for 23 of them.

`host=jupiter sourcetype=stream:ftp 160.153.91.7 | stats count by method`:

| method | count |
| --- | ---: |
| PORT | 16 |
| RETR | 14 |
| TYPE | 4 |
| CWD | 2 |
| NLST | 2 |
| PASS | 2 |
| QUIT | 2 |
| USER | 2 |

`10.0.2.107` alone: PORT 8, RETR 7, TYPE 2, and one each of CWD, NLST, PASS, QUIT, USER.

`stats count by filename` on `160.153.91.7`: `dns.py`, `nc.exe`, `psexec.exe`, `python-2.7.6.amd64.msi`, `wget64.exe`, `winsys64.dll`, and one `.hwp` name, each count 2. Seven filenames. That is F5. F4 is the two USER rows and two PASS rows in the same sourcetype; the method counts are the row counts, and the argument cells were not fetched.

F12, sensor `host=jupiter sourcetype=stream:tcp`, raw term, not the field:

| Search | Result |
| --- | --- |
| `sourcetype=stream:tcp host=jupiter "45.77.65.211" \| stats count min(_time) as first max(_time) as last by src_ip dest_port` | 4 rows |
| `sourcetype=stream:tcp host=jupiter dest_ip="45.77.65.211" \| stats count` | 0 |
| `"10.0.2.107" "45.77.65.211" \| stats count by host sourcetype` | growler pan:traffic 3356, jupiter suricata 3339, jupiter stream:ip 1686, jupiter stream:tcp 1686 |

The four timing rows, rendered in UTC from the epoch:

| src_ip | dest_port | count | first | last |
| --- | --- | ---: | --- | --- |
| 10.0.2.107 | 443 | 1686 | 2017-08-24 03:28:47.345Z | 2017-08-24 04:30:56.647Z |
| 10.0.2.109 | 443 | 627 | 2017-08-24 03:55:13.209Z | 2017-08-24 04:30:55.788Z |
| 10.0.1.101 | 443 | 519 | 2017-08-24 03:54:52.169Z | 2017-08-24 04:30:53.144Z |
| 10.0.1.100 | 443 | 482 | 2017-08-24 03:55:25.268Z | 2017-08-24 04:30:56.360Z |

The four streams stop within 04:30:53.144Z–04:30:56.647Z. These epochs match result 237 of the original record (`src_ip`, `dest_port`, `count`, `first`, `last`). The literal `04:31:31` is not in this table.

`dest_ip="45.77.65.211"` returns 0 because that field is not extracted on these events. The same 3314 events (1686+627+519+482) are visible to a raw term. A `stats by dest_ip` after `spath` cannot emit this destination.

The judgement builder's file-transfer step is a different zero. Its query is a quoted term piped into `| search ftp OR tftp OR RETR OR STOR OR filename OR transfer` (`sec_judgement_isolation.py` lines 391–394). Live, that form returns 0 even for `"10.0.2.107"`. The same tokens in one command, `"10.0.2.107" RETR`, return 7 `stream:ftp` rows on jupiter.

Cause, reproduced locally with `_scope`: `spl_guard.visible` blanks quoted text, and `structure` then skips a leading segment that looks blank (`spl_guard.py` lines 241–247). The index clause is attached to the later `| search`, not to the base term (`evidence_splunk.py` `_beside_edit`, lines 419–433). The submitted search is:

```
search "10.0.2.107" | search (index="botsv2") (ftp OR tftp OR RETR OR STOR OR filename OR transfer) | stats count
```

The base term is searched with no index. `dns_rows` uses the same shape and also returned 0 on every host.

### How far each implementation got

**Original investigator.** It walked the path and opened the rows.

- Result 12, session 2: raw term `160.153.91.7` returns jupiter `stream:ftp` with 46 events inside the window, growler `pan:traffic` 38, jupiter `stream:tcp` 20.
- Result 22: `host=growler sourcetype=pan:traffic 160.153.91.7 | stats count by action src_ip dest_ip app` returns `10.0.2.107` and `10.0.2.109` as the FTP clients.
- Result 44, same session, turn 8, after that DNS and byte count: `index=botsv2 host=jupiter sourcetype=stream:ftp 160.153.91.7 | head 8`. The turn says: "DNS resolves `hildegardsfarm.com` → `160.153.91.7`, and workstations pulled ~600 KB over FTP. Let me identify those internal IPs and read the FTP content."
- Result 179: `host=jupiter sourcetype=stream:ftp "160.153.91.7" NOT "loadway" | head 20 | table _time method method_parameter reply_code filename loadway bytes_in bytes_out`. The stored rows include the password string (result ids 179, 198, 284).
- Result 89: the RETR/NLST names, including `nc.exe`.
- Result 237, follow slot 8: `host=jupiter sourcetype="stream:tcp" 45.77.65.211 | stats count min(_time) as first max(_time) as last by src_ip dest_port | sort count desc | head 20`. The turn before it names the open question as which internal IPs contacted the C2. Slot 6 had already run the same stats (result 208).

Stop point for F4, F5, and F12: it did not stop. It issued the raw-term sensor search after the summary.

**Bounded casefile** (`coding_task/scratch/sec_live/casefile_wrk-btun.json`, 20 queries, 235 s, verdict insufficient). Network evidence is `tstats` on datamodel `Network_Traffic` grouped by `All_Traffic.dest` (`casefile/evidence.py` lines 690–692). The section `Network_Traffic evidence` has four rows: `FROTHLY.LOCAL`, `10.0.2.255`, `venus.frothly.local`, `wrk-btun`, app `NTOSKRNL.EXE`. CIM coverage for that model lists `pan:traffic`, `symantec:ep:packet:file`, and `symantec:ep:traffic:file`. `stream:ftp` is absent. The sourcetype census is the loudest 20 and includes `stream:tcp` only as a volume name; `stream:ftp` (46 events) is below that cut. `10.0.2.107`, `160.153.91.7`, and `45.77.65.211` appear in none of the btun sections. The process section does contain `"C:\Windows\system32\ftp.exe" -i -s:winsys32.dll` (claim R26). `missing_evidence` then asks for the parent of `ftp.exe` and for registry and IDS rows. It does not ask for the sensor transcript.

Stop point: learned an endpoint command that implies FTP. Never learned the address. The network section's model returns endpoint rows, so the sensor sourcetype is never a key. Same shape on wrk-klagerf (Network_Traffic evidence 0 rows) and wrk-aturing.

**Vigil** (`vigil_run/vigil_btun_ollama.json`, 67 calls, completed, verdict benign). `vigil_btun.json` and `vigil_klagerf.json` failed in 205 ms with `400 no keys found that support model: security-investigator` and issued no search. The completed run is btun only. `stream:ftp` does not occur in that file.

It learned `10.0.2.107` and said so ("wrk-btun = 10.0.2.107"). It then searched the sensor with the workstation's host field and with extracted fields:

- `host=wrk-btun sourcetype=stream:ip OR sourcetype=stream:tcp` → 0 rows. The turn notes the telemetry under that host is Windows logs.
- `sourcetype=stream:ip (src_ip=10.0.2.107 OR dest_ip=10.0.2.107)` → 0.
- `sourcetype=stream:ip 10.0.2.107 | head 3` → 3. The raw term works. The next `src_ip=10.0.2.107` stats returns 0 again.
- Iteration 22 raw-term `stream:ip` plus a rex for `"src_ip"` returns 30 destinations by bytes. Iteration 23 looks up `45.77.65.211` (with `205.203.133.8` and `8.254.221.12`). It had the C2 IP.
- The follow-up is `sourcetype=stream:ip 45.77.65.211` with a rex and `search sip!="45.77.65.211"` → 0. No `stream:tcp` stats. No `stream:ftp`.
- Iteration 24 concludes: "Benign on the evidence available: wrk-btun (10.0.2.107) … no attacker activity, C2 cadence or lateral movement."

Stop point, F4/F5: never learned `stream:ftp`. The opening hypothesis (iteration 3) was "compromised … C2 beaconing", and the searches that followed stayed on process logs, DNS, and `stream:ip`. F12: learned the C2 IP, searched it with a rex filter that returned 0, treated that 0 as absence, and stopped because the turn budget was done.

**Judgement pack.** The rules already held the FTP keys and did not open them.

- IP candidates from the first 50 `entity_rows` of `"wrk-btun"` are `10.0.2.101`, `10.0.2.103`, `10.0.2.109`, `10.0.2.255`. `10.0.2.107` is not in that set. It shows up later as a peer.
- Q045 `other_internal_host_lookup` target `10.0.2.107`: `"10.0.2.107" | stats count by host sourcetype`. Truncated at 8 s after 211,576 events. One returned row is `host=jupiter sourcetype=stream:ftp count=23`.
- Q048 `external_destination_contacts` target `160.153.91.7`: 50 of 66 rows. Q048.001 is `src_ip=10.0.2.107 dest_ip=160.153.91.7 dest_port=21 sourcetype=stream:ftp count=184 first=1503545774.801 last=1503545794.249` (03:36:14.801Z–03:36:34.249Z). The judge cited this row.
- `file_transfer_rows` and `dns_rows` are 0 for every target, with the "No rows matched" note. That is the scoped `| search` form above, including the targets that are the wrong addresses.
- `45.77.65.211` is in no row. The contact query groups by `dest_ip` after `spath`. The live `dest_ip=` filter for that address returns 0, so this step cannot see the beacon. External destinations kept are the five smallest counts (`_external_destinations`, lines 452–462), out of 46. That cap is a second way a high-count destination would be dropped if the field had been extracted.

The peer follow-up for a new internal address is only `stats count by host sourcetype` (lines 542–557). There is no later query whose text contains `sourcetype=stream:ftp` or `sourcetype=stream:tcp`. The judge has no search tool (`_prompt` forbids anything but the supplied rows).

Stop point, F4/F5: learned the address, the sensor host, the sourcetype, and a count, and stopped at the aggregate. The one step that was meant to fetch the transfer returned 0 because the index clause never reached the base term. F12: the key was never in the pack. A field filter of the kind the builder uses returns 0 on this data even when the raw term returns 3314 events.

## 3. Did anyone holding a hypothesis go and get the discriminating rows

**Original, yes.** Slot 2 turn 8, quoted above, had the domain, the external IP, and a byte count, and the next action is `sourcetype=stream:ftp` on jupiter. Slot 8 turn 7 had the C2 claim and named the missing piece as which internal IPs contacted it; the action is the `stream:tcp` `min`/`max` stats. Result 237 is that table.

**Casefile, no.** The btun pack contains the `ftp.exe -i -s:winsys32.dll` command and a verdict-bearing claim on it. The network section ran and returned four local destinations. Nothing in the 20 queries is a sensor sourcetype keyed by an address. The design has no step that can add one (`evidence.py` builds a fixed section list).

**Vigil, no.** Iteration 3 states the hypothesis "wrk-btun was compromised … C2 beaconing". Iteration 23 holds `45.77.65.211` from a `stream:ip` byte ranking and looks the IP up. The search it runs next returns 0, and iteration 24 concludes benign. It did not search `stream:tcp` or `stream:ftp` for that IP.

**Judgement builder, no.** It is rules, not a hypothesis step. Q045 and Q048 are the discriminating summary (sensor, sourcetype, both IPs, event count, a 20-second window). The next queries are more aggregates and the empty `| search` transfer step. The judge then writes "Two internal hosts opened FTP sessions to 160.153.91.7 on port 21" from Q048 and cannot cite a method or a filename, because those cells were never fetched.

## 4. Conclusion

The blind spot is not one cause, and it is not shared by the original investigator. That run is slow because it spent 442 queries across 34 sessions, and those queries include the ones that work.

The three later runs miss the same rows. The shared retrieval fact is: the transcript and the beacon timing are raw terms on `host=jupiter`, sourcetypes `stream:ftp` and `stream:tcp`, keyed by an IP. `host=<lead>` returns 0. `dest_ip=<C2>` returns 0. A second `| search` keyword filter returns 0 on this source because the index scope binds to that second command. Each run then stops for its own reason:

| Run | F4 / F5 | F12 |
| --- | --- | --- |
| Original | Reached the `stream:ftp` method and filename rows (results 44, 89, 179) | Reached the four-row `stream:tcp` timing table (result 237) |
| Casefile | Saw `ftp.exe` on the endpoint. Network model returned local `All_Traffic.dest` rows. Never had the IP | C2 IP never in the pack. Command lines that would carry it are past the display cap |
| Vigil | Never searched `stream:ftp` | Learned `45.77.65.211`, searched `stream:ip` with a rex that returned 0, concluded benign |
| Judgement pack | Held jupiter / `stream:ftp` / both IPs / count 23 (Q045, Q048) and did not open the sourcetype. The transfer step returned 0 | C2 IP never retrieved. `dest_ip=` would have returned 0 anyway |

Reasoning is the gap only where a model was holding the key and chose not to ask. That is Vigil, after iteration 23, and it is also the original's success: it asked. The casefile and the judgement pack never give the model a turn in which it can ask. Their gap is the query list.

Smallest evidence-backed change: when a row already names a `stream:*` sourcetype, a sensor host, and an IP, issue one follow-up of that sourcetype with the IP as a raw term. For the transcript, `stats count by method` and `stats count by filename` (or a short `table` of those fields). For timing, `stats count min(_time) max(_time) by src_ip dest_port`. Do not filter `dest_ip=`. Do not add a second `| search`. No case-specific strings. The confiner bug (`spl_guard.py` 241–247 plus `_beside_edit`) is why today's transfer step is empty; fixing it makes `"<ip>" RETR` return the 7 rows, and it does not by itself run that search for an IP the summary already found.

Token cost of keeping cited rows plus that follow-up. Cited rows are 7932, 7375, and 8428 content tokens, plus the 97-token instruction and the 22-token wrapper. The follow-up that distinguishes F4, F5, and F12 is the method table (8 rows), the filename table (7 rows), and the timing table (4 rows). At the observed density of about 2.7 characters per token, those stat rows are a few hundred tokens, on the order of one Q048 row (196 characters). A pack of the cited rows plus those three tables is about 9k tokens on wrk-btun, against the 156757 that was sent. Dropping near-duplicate `_raw` copies removes a further 27–38% of today's prompt and still leaves the uncited service XML, which the reply did not use.

The rarest-five external-destination cap (`sec_judgement_isolation.py` lines 452–462) is not why `45.77.65.211` is missing from the pack: `dest_ip=` returns 0, so the summary never had that destination to keep or drop. The cap still drops high-count destinations whose field is extracted. Vigil's klagerf file never searched; the benign conclusion is the btun run. The `agentic_*.json` files are a separate attempt that stopped on a pipeline timeout, and they are not the 442-query record.
