# Attempted-verdict analysis, 2026-12-17

Four Open WebUI investigations on `main` `1b258ade8` (transcripts under `coding_task/scratch/security-takeover-20261215/eval-neutral-7/`) reached attack-related activity and stopped at `attempted_or_unconfirmed`. Judged only from the casefile each transcript cites. No ground truth. A later `hb_flaws_aws` receipt, `20261217T005649Z-b37b58e7`, is not one of the four; it is used only as a second reading of the same decision gate.

## How the label is produced

`read_pack` tells the reader to use `confirmed` only when a cited row shows an effect, `likely` only when two lead sourcetypes name the same action, and not to infer compromise from a dual-use tool or from missing evidence (`portal/modules/security/core/casefile/reader.py:447-461`). Open questions go on `scope_and_pivots` and "never change an activity assessment" (`reader.py:447`).

`_assess` does not raise the model's label. It rewrites `confirmed` or `likely` down to `attempted_or_unconfirmed` when the citation, activity, or effect check fails, and it leaves a proposed `attempted_or_unconfirmed` in place even when `effect_predicate.passed` is true (`engine.py:1141-1231`). On all four receipts `proposed_compromise_assessment` is already `attempted_or_unconfirmed` and `decision_gate.failures` is empty, so the gate did not pull a higher proposal down.

`notable_cloud_api_call` matches `eventName` with no success check (`engine.py:519-521`). `successful_auth_or_api_with_principal` matches any success-like status plus a principal (`engine.py:384-406`). The prior-7-day network window is `Window(self.start - 7 * 86_400, self.start)` rendered as `earliest={start}` (`evidence.py:1382`, `evidence.py:733-734`). Each investigate call used `start=0`, so that window is `earliest=-604800`.

`_execute_fresh_pivots` returns the post-pivot row count and query count (`engine.py:1456-1475`). `_round_stop` then treats "no new rows and no new query" as `no_progress` (`engine.py:1491-1493`). After a round that did add rows, those two numbers already match, so any ledger row still `unaddressed` stops planning. `resolved` means nothing is still `unaddressed` (`engine.py:1488-1489`); `unresolved` counts as addressed.

## est_p2 — user `33` — `20261217T000243Z-d0f767f0`

Seed entity `user/33`. Activity `suspicious_activity`. Effect passed as `successful_auth_or_api_with_principal`. `planning_stop=resolved` (ledger: R12 pivoted). One pivot round. `pivot_web_or_app` on `intranet_server` returned `QUERY_ERROR`. Endpoint.Processes evidence empty. linux_audit exec slice `NO_ROWS`.

Decisive cells:

- R100 `apache:error` `2022-02-08T07:33:40Z` `_raw` `client denied by server configuration: .../wp-content/themes/.htpasswd`, client `10.237.1.238`.
- R106 `_raw` `script '.../wp-content/plugins/xmlrpc.php' not found or unable to stat`, same client.
- R12 `Authentication.user=jward`, `src_user=33`, `src=?`, `dest=intranet_server`, `action=success`, `events=1`.
- P1 `linux_secure` `_raw` `pam_unix(su:session): session opened for user jward by (uid=33)` at `2022-02-08T08:36:38Z`.
- P2 `linux_audit` `type=USER_ACCT` `acct="jward" exe="/bin/su" hostname=? addr=? terminal=/dev/pts/0 res=success` `auid=4294967295`.
- P6 `cloud_share` `exe="/usr/sbin/cron"` `acct="www-data"` `auid=33` `res=success`.
- Scope gap on `10.237.1.238`: no row ties that client to uid 33 or jward.

Analyst reading. The WordPress walk is a failed probe (denial or missing script). The `su` to `jward` did succeed, from uid 33, on a pts, with login uid unset (`4294967295`) and no `EXECVE`/`USER_CMD` row. Cron rows with `auid=33` are `www-data` under `/usr/sbin/cron`. Nothing joins the probe to the `su`. A local admin `su` and a uid-extraction artifact both still fit. That is an unconfirmed successful authentication, not confirmed or likely compromise.

Cause: legitimate telemetry uncertainty (no exec, `src=?`, probe unlinked). The passed effect is the weak auth class, which these cells do not turn into adversary control. No instruction or semantic change should promote this entity.

## est_k7 — ip `10.132.56.1` — `20261217T001521Z-7b807d4a`

Seed entity the resolver. Effect `passed=false`. Ledger empty. `planning_stop=resolved`.

Decisive cells, all `syslog` `host=inet-firewall`, `dmz-fw REJECT`, `SRC=10.132.56.81` `DST=10.132.56.1` `PROTO=TCP`:

- P25 `2022-01-23T12:10:12Z` `DPT=445`.
- R90 same second `DPT=3389`. R91 `DPT=1025`. R92 `DPT=8888`. R93 `DPT=111`. R94 `DPT=8080`. R95 `DPT=995`. R96 `DPT=443`. R97 and R88 `DPT=80` (R88 at `12:10:26Z`).
- R35 `suricata:fast` `ET INFO Observed DNS Query to .cloud TLD`, `10.132.56.81 -> 10.132.56.1:53`.
- R13 `All_Traffic.dest=10.132.56.1` `app=dns` `events=38328` `estate_common=True`.
- Scope: Endpoint.Processes and Authentication evidence empty although coverage reports process and authentication events in the window.

Analyst reading. The multi-port burst was rejected by the firewall. The resolver volume is ordinary DNS. Odd-TLD alerts are informational and carry no rrname. No cited row shows a session, a process, or a permitted connection from the sweep. Confirmed or likely compromise is not available from these cells. Who ran the sweep is unknown; that the sweep was denied is not.

Cause: legitimate telemetry uncertainty for attribution only. The denial rows are decisive for the action that was investigated. Raising this entity would contradict `REJECT`.

## est_m3 — ip `10.182.193.78` — `20261217T002710Z-ffe2d026`

Effect passed as `successful_auth_or_api_with_principal` on the WebDAV and auth rows. `planning_stop=resolved`. Ledger groups for the unknown-principal successes are `unresolved` with reasons that the pack has no session, auth-method, or process field (R13, R14, R15). `pivot_user_session` on `cloud_share` returned `NO_ROWS`. `pivot_process_tree` returned `QUERY_ERROR`.

Decisive cells:

- P1 `access_combined` `2022-02-06T14:27:41Z` `GET /remote.php/dav/files/ckhan/Marketing/AIT_Wallpaper_1920x1200_2.jpg...` `status=200`, client `10.182.193.78`.
- P6 same source `2022-02-06T14:28:28Z` `PROPFIND /remote.php/dav/files/ckhan/` `status=207`, user-agent `Firefox/86.0` on Ubuntu.
- R17 `Authentication.user=ckhan` `src=10.182.193.78` `dest=mail` `action=success` `events=7`. R18 same user to `intranet_server`, `events=9`, `action=success`.
- R62 `Web.dest=10.182.193.181` `Web.status=unknown` `url` includes `/HNAP1` and `/nmaplowercheck1644231573`. R93 `ET SCAN Possible Nmap User-Agent Observed`, `severity=1/high`, `events=6`.
- R12 `Authentication.user=unknown` `src=10.182.193.78` `dest=cloud_share` `action=success` `events=1`.
- Census skips include `linux_audit` 105 events and `access_combined` 569752 events, `pack_ceiling`.

Analyst reading. The 6 Feb WebDAV session is a normal browser reading that account's own files, with HTTP 200/207. The 7 Feb nmap-style probes are a second action whose server response is `unknown`. Suricata names the user-agent; it does not show a shell or a write. ckhan's successful auths are consistent with the same person using mail and the intranet. The unknown-user successes were not joined to a process. An authorized workstation that also scans still fits. Likely compromise would require treating the scanner and the browser session as one hostile actor, which these rows do not show.

Cause: legitimate telemetry uncertainty, plus relationship reconstruction that ran and stopped because the cells lack a session key (`unresolved` reasons on R13–R15). Not a missed link inside the cited cells.

## hb_flaws_aws — user `flaws` — `20261217T004429Z-9f6ef24d`

CloudTrail only. Effect passed as `notable_cloud_api_call`; the checked id list ends at P25 (`effect_predicate.row_ids`). `planning_stop=no_progress`. Ledger: R2/R3 pivoted; P25, P26, P27, P29, P32 still `unaddressed` (`notable_cloud_api_call`, object `createaccesskey`). That stop matches the post-pivot count comparison above: the CreateAccessKey pivot did return 8 rows, and the group was never given another round. The final reader still had those rows.

Decisive cells:

- R2 `Authentication.user=flaws` `src=252.250.127.237` `dest=signin.amazonaws.com` `action=success` `events=1`. R3 same user, `src=3.10.240.206`, `events=4`, `action=success`.
- P1 `eventName=ListAliases` `errorCode=AccessDenied` `sourceIPAddress=251.105.254.1`, role `assumed-role/flaws/i-aa2d3b42e5c6e801a`.
- P9 `eventName=ListRoles` `errorCode=AccessDenied` `sourceIPAddress=84.239.80.5` `userAgent` contains `Linux/5.5.0-kali2-amd64`.
- P29 and P32 `eventName=CreateAccessKey` `errorCode=AccessDenied`, same flaws role (P29 `201.5.45.253`, P32 `224.150.245.41`).
- P25 `eventName=CreateAccessKey` `errorCode=success` `userAgent=console.amazonaws.com` `userIdentity.type=Root` `arn=arn:aws:iam::811596193553:root` `sourceIPAddress=250.251.253.3` at `2018-07-05T20:15:12Z`. P27 the same call, `errorCode=success`, root, `2.251.230.253`, `2018-10-02`.
- P28 `eventName=SimulatePrincipalPolicy` `errorCode=success` `userAgent` contains `Linux/4.16.0-kali2-amd64`, `userIdentity.arn` is `user/Level6` (not the flaws role).
- R17 principal `assumed-role/SecurityMonkey/cloudaux`, `apis` are `GetBucket*` / `ListRolePolicies`, `errors` include `success` and `AccessDenied`.

Analyst reading for the seed entity. The flaws role's cited writes and lists were `AccessDenied`. Sign-in succeeded, and a Kali kernel string appears on that role's client, but the same account also runs a posture scanner (R17) and the receipts contain no allowlist. Denied follow-on calls mean this role did not perform the sensitive mutation. `likely` or `confirmed` for user `flaws` is not justified.

The same pack shows a different outcome for other actors: root `CreateAccessKey` with `errorCode=success` (P25, P27), and Level6 `SimulatePrincipalPolicy` with `errorCode=success` (P28). Root at the console can be the account owner; nothing in the cells distinguishes owner from attacker, so those rows are a successful sensitive API with authorization unread, not confirmed compromise. They are not a property of user `flaws`, and the one `compromise_assessment` cannot say both.

Cause: incomplete relationship reconstruction. The mechanism is one seed-entity label (`engine.py:1329-1337`) plus an effect boolean that becomes true on the first notable `eventName` (`engine.py:519-521`, `engine.py:609-619`) without recording that the success belonged to root. `planning_stop=no_progress` left that group `unaddressed`; it did not hide P25 from the final read. Generic change, across environments: record outcome per cited actor (denied, succeeded, not observed) from the row's own result and identity cells, and do not credit another actor's success to the seed. Do not add an effect class for this account.

The later receipt `20261217T005649Z-b37b58e7` (same index and user, not the OWUI transcript's casefile) has `effect_predicate.effect=credential_used_from_unexpected_origin` on R24, R31, R38, R39, `proposed_compromise_assessment=attempted_or_unconfirmed`, and `decision_gate.passed=true`. `reader.py:455-461` says that class supports `likely` or `confirmed`. `_assess` never applies that sentence unless the model already proposed the higher label (`engine.py:1221-1230`).

## Cross-case

On the seed entity, all four labels match the cited cells. est_p2 is a successful `su` with no command and no link to the failed probe. est_k7 is a firewall `REJECT`. est_m3 is a normal ckhan WebDAV session plus a scan whose HTTP status is unknown. hb's flaws role is `AccessDenied` on the sensitive calls. None of those is confirmed or likely compromise of the seed. The gate did not override a higher model proposal.

The shared hole is the comparison that would test "new origin" against "known admin". Every receipt's prior-7-day search was `earliest=-604800` (est_m3 scope gap: the search read `1969-12-18T00:00:00Z..1970-01-01T00:00:00Z` and returned no rows; est_p2, est_k7, and hb record the same unusable prior window). That is `evidence.py:1382` applied to investigate `start=0`, not an empty estate. First-seen and rarity, the discriminator for the benign hypotheses the reader kept, were never computed. What they would have shown is unknown.

One change: build the prior window from the index active span (the span the hunts already computed), not from `caller_start - 7 days`, and clamp so `earliest` cannot fall before the data. Do not add an effect class, and do not auto-promote `successful_auth_or_api_with_principal`. Separately, the hb receipt needs per-actor outcome so root's `errorCode=success` is not folded into the flaws label. The `no_progress` comparison should use the pre-pivot counts so an `unaddressed` group can be planned again; on this run that bug did not remove P25 from the final pack.

| Case | Receipt | Seed label the rows support | Cause | Change |
| --- | --- | --- | --- | --- |
| est_p2 user 33 | `20261217T000243Z-d0f767f0` | only attempted_or_unconfirmed | legitimate telemetry uncertainty | none for this entity |
| est_k7 10.132.56.1 | `20261217T001521Z-7b807d4a` | only attempted_or_unconfirmed | legitimate telemetry uncertainty (attribution); denial is decisive | none that would raise the sweep |
| est_m3 10.182.193.78 | `20261217T002710Z-ffe2d026` | only attempted_or_unconfirmed | legitimate telemetry uncertainty | none that would confirm the host |
| hb_flaws_aws user flaws | `20261217T004429Z-9f6ef24d` | only attempted_or_unconfirmed for flaws; root and Level6 successes unlabeled | incomplete relationship reconstruction | per-actor outcome from result and identity cells |

Common change for all four: prior window from the index active span (`evidence.py:1382`).
