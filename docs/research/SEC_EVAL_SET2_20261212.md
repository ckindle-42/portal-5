# Security eval set 2 — 2026-12-12

Fresh 26-case held-out security evaluation set built from read-only `SplunkEvidence` (`portal/modules/security/core/investigator/evidence_splunk.py`) queries against lab Splunk, grounded in public BOTS write-ups, Splunk Attack Data YAML metadata, and AIT-LDS v2.0 ground-truth labels. No `build`/`answer` runs or model calls were executed.

## Files and integrity

Because `/Users/chris/projects/portal-5` is outside this lane's workspace, all scratch artefacts were written inside this worktree under `coding_task/scratch/sec_eval_set2/` (gitignored):

- `coding_task/scratch/sec_eval_set2/sealed/cases.jsonl` — 26 cases (`id`, `lead{type,value}`, `index`, `window`, `label`, `held_out`).
  - `sha256`: `17d963103b339ea23bfbd131e86a8006126d37657900a4522497f3d7480988e4`
- `coding_task/scratch/sec_eval_set2/sealed/reference.jsonl` — separate label-evidence file (authoritative source, SPL query, receipt path, quoted deciding evidence, scenario, tags) never read by the builder.
  - `sha256`: `adbe34652309ffab4282dc6e11d42016889c4d9e7ad4a6e93b6fa4a23a8467f0`
- `coding_task/scratch/sec_eval_set2/sealed/sha256sums.txt` — recorded digests.
- `coding_task/scratch/sec_eval_set2/searches/*.json` — bounded Splunk query receipts.

## Composition and coverage

- **Total**: 26 cases (all `held_out: true`), zero lead or window overlap with the 19-case set 1 (`coding_task/scratch/sec_eval_set/sealed/cases.jsonl`).
- **Label mix**: 13 `compromised` (50.0%), 7 `benign` (26.9%), 6 `benign-noisy` (23.1%).
- **Indexes**: `attack_data_refresh_20261107` (6), `botsv3` (5), `botsv2` (4), `botsv1` (4), `hb_ait_russellmitchell` (4), `hb_ait_santos` (3). Held-out corpora (`hb_ait_wheeler`, `hb_cloudobs_aws`) were not touched.
- **Required difficulty classes**:
  - **Sparse coverage (6 cases)**: `EC2AMAZ-1QDNI6F` (16 events), `DC01.snapattack.labs` (4 events in window), `attackbox.lan.local` (6 events), `EC2AMAZ-6MV6IEF` (7 events), `111111111111` (12 CloudTrail events), and `hb_ait_russellmitchell` `internal_share` (2 deciding `audit.log` `unit=put` lines amidst 30k+ `eve.json` events).
  - **Internet SSH / brute-force noise with no real success**: `botsv3` `gacrux.i-0920036c8ca91e501` (`Invalid user` from 5+ public IPs, `Accepted`/`session opened` `NO_ROWS`), `botsv2` `mercury` on `2017-08-12` (416 `EventCode=4625` failed logons), plus perimeter firewall deny noise on `botsv3` `frothly-fw1` and `botsv1` `192.168.250.1`.
  - **Crowded hosts**: `botsv2` `cassiopeia`, `botsv3` `hoth` and `frothly-fw1`, `botsv1` `192.168.250.1`, `hb_ait_russellmitchell` `intranet_server`, `mail`, and `webserver`, `hb_ait_santos` `intranet_server`, `cloud_share`, and `webserver`.

## Dropped candidates

- `botsv3` `mars.i-08e52f8b5a034012d` as `benign-noisy`: initially considered for `linux_secure` `Invalid user` noise (80 events), but checking `Accepted` logins revealed `Accepted publickey for ec2-user` from `157.97.121.132` (same IP as `web_admin` CloudTrail activity) and `91.207.175.249`, plus `osquery:results` S3 exfiltration to `frothlywebcode`. Reclassified and included as `compromised` (`s2_04`).
- `hb_ait_russellmitchell` `inet-firewall` on `2022-01-21` as `benign-noisy`: `labels/inet-firewall/logs/dnsmasq.log` begins labeling `dnsteal` exfiltration queries on `Jan 21 00:00:09`. Dropped.
- `botsv2` `jabbah` on `2017-08-21`/`2017-08-22` as `benign`: matched 37–38 indicator hits across `access_combined` and `stream:http`. Dropped.
- `botsv2` `neptune` on `2017-08-22`: only 4 events (`FIELD_NOT_EXTRACTED` on `tstats` check). Dropped in favour of `wrk-klagerf`.
