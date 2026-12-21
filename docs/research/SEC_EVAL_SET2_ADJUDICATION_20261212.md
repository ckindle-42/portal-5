# Security evaluation set 2 adjudication — 2026-12-12

## Decision

Keep the existing labels for the 25 usable cases. Confirm `s2_10` as account-level attack activity but drop it from host-lead scoring: the sealed lead `111111111111` is an AWS account ID, not a host. A candidate EC2 instance ID appears in all 12 events, but the current builder's static field-selection path does not establish that it will include the deciding events, and the brief prohibits running `build`. Keep the sealed input unchanged and record the case as dropped for this evaluation set.

| Final usable label | Cases | Count |
| --- | --- | ---: |
| compromised | s2_01–s2_09, s2_11–s2_13 | 12 |
| benign | s2_14–s2_20 | 7 |
| benign-noisy | s2_21–s2_26 | 6 |
| **Usable total** |  | **25** |

Decisions across all 26: 25 `confirmed`, 1 `drop`, 0 label relabels. The machine-readable adjudication is at `coding_task/scratch/sec_eval_set2/sealed/adjudication.jsonl`, beside workspace copies of the sealed inputs. The copied `cases.jsonl` and `reference.jsonl` retain their source SHA-256 values; neither input was edited. Nothing under `coding_task/` is tracked.

## Method and provenance

All cases were marked `held_out: true` in the sealed input. The brief explicitly ordered read-only adjudication of these records. I read the source set and reference rows from the other workspace by absolute path, copied only `cases.jsonl`, `reference.jsonl`, and `sha256sums.txt` into this workspace's ignored scratch directory, and wrote the adjudication beside those copies. Source and copy hashes match:

- `cases.jsonl`: `17d963103b339ea23bfbd131e86a8006126d37657900a4522497f3d7480988e4`
- `reference.jsonl`: `adbe34652309ffab4282dc6e11d42016889c4d9e7ad4a6e93b6fa4a23a8467f0`

For live checks I used the repository's `SplunkEvidence` client with one case index at a time, a `Window(start, end)` matching each case's UTC interval, `max_seconds=12`, and bounded rows. The current client validates the window, scopes the named index, and returns explicit states including `ROWS`, `NO_ROWS`, and `TRUNCATED` (`portal/modules/security/core/investigator/evidence_splunk.py:864-966`). It also uses `Window` bounds for census operations (`:1033-1072`). Only read-only Splunk searches were run. I loaded only `LAB_SPLUNK_*` settings into process memory; no values were printed or written.

The brief names `portal/modules/security/core/evidence_splunk.py`; at this HEAD that path does not exist. The current implementation is `portal/modules/security/core/investigator/evidence_splunk.py` as cited above. `coding_task/PLATFORM_FACTS.md` is also absent in this workspace. I reviewed the checked-in archived security capability and surface units instead: `docs/_archive/units/unit-capability-review.md:35-43` and `docs/_archive/units/unit-surface-security-review-product.md:22-45`.

## Code walk and buildability

Pipeline first: the chat route is registered at `portal/platform/inference/router/app.py:73`; `portal/platform/inference/router/handlers.py:1942-1960` describes request processing and candidate dispatch, with candidate acquisition at `portal/platform/inference/router/handlers.py:1336` and the load-wait hook at `portal/platform/inference/router/handlers.py:1973-1976`. `portal/platform/inference/cluster_backends.py:490-560` supplies workspace, general fallback, and remaining backend candidates. `portal/platform/inference/load_guard.py:848-875` owns load admission, and `portal/platform/inference/ollama_native.py:616-724` translates Ollama chat requests and guards oMLX pass-through. None of those call paths changes this data-label decision, so no product or Pipeline files changed.

For the security evidence path, `SplunkEvidence` is implemented at `portal/modules/security/core/investigator/evidence_splunk.py:864-966`. The harness reviewed from `lane/sec-judgement-isolation-20261211` is `scripts/trials/sec_judgement_isolation.py`:

- `_lead_kind` calls any dotted value a `domain` and any undotted non-IP value a `host` (`:900-905`).
- Host leads get a `tstats` host census; a positive result makes the builder host-scoped (`:1813-1829`).
- The raw-mention census searches the entity term by sourcetype (`:944-948`). When no host census is available, the builder switches to party/mention reads (`:1875-1895`, `:1998-2029`).
- A positive host census gates the `host_scoped` path (`:2193-2260`). `build_lead_pack` receives `index`, `entity`, `start`, and `end` (`:2484-2515`); its CLI exposes `--index`, `--entity`, `--start`, and `--end`, but no typed-lead argument (`:3452-3456`).
- Party activity is selected from field-summary columns classified by `_activity_role` (`:493-549`, `:555-586`). `_single_activity_read` returns no activity query if it finds no recognized lead fields (`:1178-1185`).

This explains several non-empty cases that a raw-term-only check would wrongly call empty: `s2_02`, `s2_11`, `s2_12`, `s2_13`, and `s2_20` have positive host-indexed counts even where the raw mention census returned `NO_ROWS`. Conversely, `web_admin` is inferred as a host but has no indexed host; the dotted hostnames `mars.i-08e52f8b5a034012d`, `DC01.snapattack.labs`, `attackbox.lan.local`, and `gacrux.i-0920036c8ca91e501` are inferred as domains despite being typed hosts. Their exact values and deciding activity are present in live queries and the untyped party/raw-term path can search them. This is a harness design limitation, not evidence that those cases are empty.

The brief prohibited `build` and `answer`, so no evidence pack or judged outcome was produced. Buildability below means that the exact index/value is present in the live evidence and the inspected code has a query path for it. It does not claim the bounded pack will retain every decisive row; that must be checked by the orchestrator before scoring.

## Case decisions

All quotes below are from real bounded Splunk results inside the case window, except where an AIT label file is named explicitly. `NO_ROWS control=0` means the specific searched indicator/query returned no rows; it is not proof that no unrelated malicious activity exists. The full lead, index, window, evidence quote, and SPL are recorded in the JSONL.

### Compromised

| Case | Decision | Independent evidence and finding |
| --- | --- | --- |
| s2_01 | confirmed | `botsv2/venus`: `EventCode=3`, `Image=...\\WindowsPowerShell\\v1.0\\powershell.exe`, `DestinationIp=45.77.65.211` in the 2017-08-25 window. Host census and raw mention were positive. |
| s2_02 | confirmed | `botsv2/cassiopeia`: 2017-08-15 MySQL `SQL_TEXT` is a `REPLACE INTO mybb_sessions` row with a script-bearing `location` and callback URL `http://45.77.65.211:9999/...`. The raw mention census was `NO_ROWS`, but the host `tstats` census and exact cookie query returned rows, so this is not an empty lead. |
| s2_03 | confirmed | `botsv3/aws:cloudtrail`: at `2018-08-20T09:16:12Z`, `GetSessionToken` for `web_admin` from `35.153.154.221` returned `success`; exact `userIdentity.userName=web_admin` stats show 576 `RunInstances` attempts with service/permission errors. The case is a compromised identity even though the attempts did not establish compute. A separate published hunt also reports that the result-bearing API attempts failed and that no compute was hijacked ([independent BOTSv3 hunt](https://github.com/Ntandolis431/threat-hunt-botsv3)). The raw `UpdateAccessKey success` row initially associated by a broad term belongs to `bstoll`, not `web_admin`, and is excluded. The declared user type is ignored by the current build CLI; exact raw-term CloudTrail search still finds `web_admin`. |
| s2_04 | confirmed | `botsv3/mars.i-08e52f8b5a034012d`: `osquery:results` at `2018-08-20T14:15:19Z` records `python /home/ec2-user/tools/s3-upload.py --bucket frothlywebcode --file frothly_web_memcaced.tar.gz --target frothly_html_memcached.tar.gz`. The dotted host is inferred as `domain` by the harness, while the live query finds its host and activity. |
| s2_05 | confirmed | `attack_data_refresh_20261107/EC2AMAZ-1QDNI6F`: Sysmon `EventCode=20 WmiConsumerEvent` records an ActiveScript consumer; `EventCode=21 WmiBindingEvent` follows at `2026-10-05T09:37:12.215Z`. The exact window also includes the filter event. |
| s2_06 | confirmed | `attack_data_refresh_20261107/DC01.snapattack.labs`: `2026-08-20T15:46:52.925Z EventCode=4781 OldTargetUserName=Administrator NewTargetUserName=strt SubjectUserName=DC01$`. Raw mention and host census are positive; the dotted value is nevertheless inferred as `domain`. |
| s2_07 | confirmed | `attack_data_refresh_20261107/attackbox.lan.local`: in-window Sysmon rows include PowerShell running `C:\\Temp\\lolbas_test.ps1`, `msiexec.exe` connecting to `52.22.41.90:443`, and `cmd.exe` connecting to `137.117.109.130:443`. Raw mention and host census are positive; the dotted value is inferred as `domain`. |
| s2_08 | confirmed | `attack_data_refresh_20261107/EC2AMAZ-FKEOM7G`: Sysmon shows `32cmd.exe` with `OriginalFileName=Cmd.Exe` and `mypon.exe` with `OriginalFileName=py.exe` in the 2026-09-22 window. |
| s2_09 | confirmed | `attack_data_refresh_20261107/EC2AMAZ-6MV6IEF`: PowerShell `EventCode=4104` downloads from `tinyurl.com/dmt1-731` and GitHub and writes `udt.bat` to Startup as `WindowSecuryt.bat` in the 2026-09-15 window. |
| s2_10 | **drop** | The source YAML describes 12 successful `SendSSHPublicKey` calls against an EC2 instance and maps the activity to T1021.004/T1021.008 (`/Volumes/data01/portal5_hunt/corpora/corpus_expand_20261107/attack_data_refresh/datasets/attack_techniques/T1021.008/aws_ec2_multiple_ssh_public_keys_uploaded/aws_ec2_multiple_ssh_public_keys_uploaded.yml:4-22`). The live query finds 12 events for `requestParameters.instanceId=i-0123456789abcdef0`, while Splunk's `host` value is the account ID `111111111111`. AWS defines account IDs as 12-digit account identifiers ([AWS account identifiers](https://docs.aws.amazon.com/accounts/latest/reference/manage-acct-identifiers.html)) and `SendSSHPublicKey`'s `InstanceId` as the EC2 target instance ([AWS API reference](https://docs.aws.amazon.com/ec2-instance-connect/latest/APIReference/API_SendSSHPublicKey.html)). That instance ID is a candidate lead, but `_activity_role` does not classify `instanceId` as a lead field and `_single_activity_read` produces no query without a recognized field (`scripts/trials/sec_judgement_isolation.py:493-549`, `:1178-1185`). A raw search proves the value exists, not that the current bounded build includes the deciding rows. Since `build` is prohibited here, drop this record from host scoring while retaining the account-level attack truth as compromised. The API call makes a temporary SSH public key available to the specified EC2 user; these CloudTrail rows do not establish a subsequent OS login ([AWS API reference](https://docs.aws.amazon.com/ec2-instance-connect/latest/APIReference/API_SendSSHPublicKey.html)). |
| s2_11 | confirmed | `hb_ait_russellmitchell/intranet_server`: live `auth.log` evidence includes successful `su` for `jhall` by `www-data` and `sudo jhall COMMAND=/bin/cat /etc/shadow`. The AIT label file `.../russellmitchell/labels/intranet_server/logs/auth.log` physical rows 1-8 map original event lines 145-152 to `attacker_change_user` and escalation labels. Host `tstats` is positive although the raw mention census is `NO_ROWS`. |
| s2_12 | confirmed | `hb_ait_russellmitchell/internal_share`: two in-window `audit.log` events are `SERVICE_START`/`SERVICE_STOP` for `unit=put`, both `res=success`. The AIT label file `.../russellmitchell/labels/internal_share/logs/audit/audit.log` physical rows 1-2 map original lines 667-668 to `dnsteal`, `exfiltration-service`, and `attacker`. Host `tstats` is positive although raw mention is `NO_ROWS`. |
| s2_13 | confirmed | `hb_ait_santos/intranet_server`: live `auth.log` includes successful `su` for `gmorgan` by `www-data`. The AIT label file `.../santos/labels/intranet_server/logs/auth.log` physical rows 1-12 map original event lines 185-196 to `attacker_change_user` and escalation labels. Host `tstats` is positive although raw mention is `NO_ROWS`. |

### Benign

| Case | Decision | Independent evidence and finding |
| --- | --- | --- |
| s2_14 | confirmed | `botsv1/we4999srv` has in-window Security=750, Sysmon=24, System=1 events. The exact-window search for the listed BOTSv1 attack indicators returned `NO_ROWS control=0`. |
| s2_15 | confirmed | `botsv1/we4781srv` has Security=773 and Sysmon=24 events in-window. The same exact-window BOTSv1 indicator family returned `NO_ROWS control=0`. |
| s2_16 | confirmed | `botsv1/we8406srv` has Security=516 and Sysmon=28 events in-window. The same exact-window BOTSv1 indicator family returned `NO_ROWS control=0`. |
| s2_17 | confirmed | `botsv2/wrk-klagerf` has xmlwineventlog=3,170, WinEventLog=1,628, and WinHostMon=953 events on 2017-08-22. The exact-window search across 21 named BOTSv2 indicators returned `NO_ROWS control=0`. |
| s2_18 | confirmed | `botsv3/hoth` has syslog=203,857, osquery:info=82,904, and osquery:results=79,098 events in the specified 09:00–16:00Z window. The exact-window search for coin-mining, mimikatz, and failed-SSH indicators returned `NO_ROWS control=0`. |
| s2_19 | confirmed | `hb_ait_russellmitchell/mail` is active: stats.log=535,811, eve.json=25,965, horde-access.log=7,672, syslog=4,051, audit.log=1,857, auth.log=169. The AIT `labels/` tree has no `mail/` host directory. |
| s2_20 | confirmed | `hb_ait_santos/cloud_share` is active: stats.log=637,108, eve.json=16,848, other_vhosts_access.log=10,966, system.journal=1,702. The AIT `labels/` tree has no `cloud_share/` host directory. Raw mention is `NO_ROWS`, but the host-indexed `tstats` census is positive. |

### Benign-noisy

| Case | Decision | Independent evidence and finding |
| --- | --- | --- |
| s2_21 | confirmed | `botsv3/gacrux.i-0920036c8ca91e501` has SSH `Invalid user` noise, including `default`, from external addresses. The exact-window query for `Accepted` or `session opened` returned `NO_ROWS control=0`: there is no accepted SSH line from the noisy sources in the window. |
| s2_22 | confirmed | `botsv3/frothly-fw1` has 20,479 `Inbound TCP connection denied` rows; 20,406 are from `34.215.24.225`. The exact-window allowed-connection search returned `NO_ROWS control=0`. |
| s2_23 | confirmed | `botsv1/192.168.250.1` has Fortigate traffic. A live sample includes `2016-08-15T23:59:57Z action=deny subtype=forward src=171.97.239.66`; four following samples are also denies. The exact-window BOTSv1 attack-indicator search returned `NO_ROWS control=0`. A broader 12-second aggregate was `TRUNCATED` after 350,000 events, so I do not claim an exact deny total. |
| s2_24 | confirmed | `botsv2/mercury` has 416 EventCode=4625 failed logons in-window: 399 from `10.0.1.100`, 17 from `10.0.1.220`. The exact-window BOTSv2 indicator search returned `NO_ROWS control=0`. |
| s2_25 | confirmed | `hb_ait_russellmitchell/webserver` has 438 Suricata `fast.log` Priority 3 events, including `SURICATA TLS invalid record/traffic` and `SURICATA TLS invalid handshake message`. The AIT `labels/` tree has no `webserver/` host directory. These are protocol-decode alerts; no successful exploit is evidenced by this source. |
| s2_26 | confirmed | `hb_ait_santos/webserver` has 1,127 Suricata `fast.log` alerts, including generic TLS invalid-record/handshake alerts. The AIT `labels/` tree has no `webserver/` host directory; no successful exploit is evidenced by this source. |

## Source scope and limitations

The official [Splunk BOTS v1](https://github.com/splunk/botsv1/blob/master/README.md), [BOTS v2](https://github.com/splunk/botsv2), and [BOTS v3](https://github.com/splunk/botsv3/blob/master/README.md) pages describe their datasets and installation/search context. In the material reviewed, they do not provide exhaustive per-host benign labels for these exact windows. For the BOTS benign cases, `confirmed` therefore means that the lead is active, the named campaign indicators did not match inside the case window, and no reviewed source marked that host involved; it is not a claim that every sourcetype was exhaustively cleared. Likewise, absence of a host directory in the AIT labels tree is scoped to that label tree.

One s2_23 Fortigate aggregate timed out and returned a lower bound. The case still has direct sampled deny evidence and a completed exact-window indicator negative; the truncated aggregate is not used as proof of a total. No `build`, `answer`, model, Pipeline, service action, or live write was run. The orchestrator owns acceptance and judged runs.

## Design finding

Keep the 25 usable labels and drop `s2_10` from host scoring. Before using typed leads as a benchmark axis, change the harness interface to accept and respect the lead type instead of inferring it from dots, and extend activity-field selection for resource identifiers such as EC2 `instanceId`; require the built pack to show a lead-associated deciding row. Do not change Portal routing, memory/load guards, engines, or `SplunkEvidence`; the issue is in the trial harness's lead-kind selection and benchmark metadata. No harness or product changes were made in this research task.
