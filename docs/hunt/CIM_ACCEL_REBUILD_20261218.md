# CIM acceleration rebuild — zeek and k8s old buckets (2026-12-18)

Read-only inspection of Splunk 10.2.5 (`build` `1d180ea50aed`) at `https://10.0.1.30:8089`.
Nothing here was executed. The orchestrator runs the trigger.

The tag bindings are already in the expanded model search. The accelerated summaries are
complete buckets that were summarized before those tags matched, so they record zero for
the new sourcetypes and the scheduler will not reopen them. `acceleration.backfill_time=-10y`
does not invalidate a complete bucket. There is no per-index rebuild, and this host has no
`rebuild` or `accelerate` custom action.

## What is wrong

`acceleration.manual_rebuilds=true` tells `summarize` not to rebuild a complete summary whose
stored search no longer matches the current data-model search. A partial summary is still
rebuilt. `acceleration.backfill_time` only shortens the *initial* column-store window; it
must be more recent than `acceleration.earliest_time`, and when it is unset the platform
backfills to `earliest_time`. It does not rebuild buckets that already exist.

Sources: [datamodels.conf.spec, Splunk Enterprise 10.2](https://help.splunk.com/en/data-management/splunk-enterprise-admin-manual/10.2/configuration-file-reference/10.2.6-configuration-file-reference/datamodels.conf)
(`acceleration.manual_rebuilds`, `acceleration.backfill_time`) and
[Accelerate data models, 10.2](https://help.splunk.com/en/splunk-enterprise/manage-knowledge-objects/knowledge-management-manual/10.2/use-data-summaries-to-accelerate-searches/accelerate-data-models)
(automatic rebuilds are off → use Rebuild on the Data Model Manager). The same manual's
[Manage data models](https://help.splunk.com/en/splunk-enterprise/manage-knowledge-objects/knowledge-management-manual/10.4/build-a-data-model/manage-data-models)
page (the page the 10.2 article points at; the copy read was the 10.4 URL) says Rebuild
deletes the entire acceleration summary and rebuilds it, and that disable-then-re-enable
does that too.

Live state, 2026-12-18, `GET` only:

| Model | Acceleration | Summary |
|---|---|---|
| `Network_Traffic` | enabled, `earliest_time=-10y`, `cron_schedule=*/10 * * * *`, `manual_rebuilds=true`, `backfill_time=-10y`, `allow_old_summaries=true`, `max_concurrent=1`, `max_time=3600` | `DM_Splunk_SA_CIM_Network_Traffic`, `summary.complete=1`, 511 buckets, size 867672064, `is_inprogress=false`, last run 33.399s at 2026-12-18T21:50:01Z |
| `Authentication` | same keys as Network_Traffic | `DM_Splunk_SA_CIM_Authentication`, `summary.complete=1`, 511 buckets, size 103116800, last run 19.655s |
| `Change` | **disabled**, `earliest_time=-1y`, `cron_schedule=2-57/5 * * * *`, `backfill_time=-10y`, `manual_rebuilds=true` | no `DM_Splunk_SA_CIM_Change` entry |

`cim_Network_Traffic_indexes` and `cim_Authentication_indexes` are
`(index=hb_* OR index=botsv* OR index=est_*)`. `cim_Change_indexes` is `()`, which the
parser in `Splunk_SA_CIM` normalizes to `litsearch ()`.

The current Network_Traffic expansion contains `sourcetype="bro:conn:json"`. The current
Authentication expansion contains
`sourcetype="kube:apiserver:audit" ("responseStatus.code"="401" OR "responseStatus.code"="403")`.
The model *definition* is still the tag constraint (`tag=network tag=communicate`, and
`tag=authentication NOT (action=success user=*$)`). The new eventtypes changed the expanded
search. They did not change the JSON constraint, and `manual_rebuilds=true` stops
`summarize` from rebuilding the complete summary that was stored under the old expansion.

Bucket proof (`GET .../admin/summarization/tstats:DM_Splunk_SA_CIM_Network_Traffic/details`,
511 entries): `hb_uwf_zeek24` has 2 buckets, both `summary_complete=true`, both
`summary_size=0`, both not hot. Their time bounds are the index bounds
(2024-02-28T04:00:37Z through 2024-11-05T23:59:46Z). `hb_k8s_audit` on the Authentication
summary is the same shape: 2 buckets, `summary_complete=true`, `summary_size=0`.
Of the 511 Network_Traffic buckets, 450 are complete and 61 are hot. Hot buckets keep
receiving new data (that is the ~30s cron). Complete buckets are closed.

`GET` of `.../rebuild` and `.../accelerate` on both
`/servicesNS/nobody/Splunk_SA_CIM/datamodel/model/Network_Traffic` and
`/servicesNS/nobody/Splunk_SA_CIM/data/models/Network_Traffic` returns HTTP 500
`custom action 'rebuild'|'accelerate' is not supported by this handler`. The advertised
model links are `edit`, `disable`, `_reload`. The summary entity's links are
`remove`, `details`, `reschedule`, `touch`.

## Counts read on this pass

Raw searches (not `tstats from datamodel`). Each also logged
`Could not load lookup=LOOKUP-splunk_security_essentials`; the count still returned.
That string is also `summary.last_error` on every accelerated model and is pre-existing.

| Search | Count |
|---|---|
| `index=hb_uwf_zeek24 sourcetype=bro:conn:json tag=network tag=communicate` | 95871 |
| `index=hb_k8s_audit sourcetype=kube:apiserver:audit tag=authentication` | 81 |
| `index=hb_k8s_audit sourcetype=kube:apiserver:audit ("responseStatus.code"=401 OR "responseStatus.code"=403)` | 81 |
| `index=hb_k8s_audit sourcetype=kube:apiserver:audit tag=change` | 8771 |
| `index=hb_k8s_audit` total, sourcetype `kube:apiserver:audit` | 18478 |
| `index=hb_uwf_zeek24` total | 95871 |

`tstats` against the data model does not see those events:

| Search | Count | Note |
|---|---|---|
| `summariesonly=true` Network_Traffic `index=hb_uwf_zeek24` | 0 | |
| `summariesonly=false` Network_Traffic `index=hb_uwf_zeek24` | 0 | info: `Your search includes results from old datamodel summaries` |
| `summariesonly=true` Network_Traffic `index=est_t5` | 506064 | |
| `summariesonly=true` Authentication `index=est_t5` | 30736 | |
| `summariesonly=true` and `false` Authentication `index=hb_k8s_audit` | 0 | `false` carries the same old-summary info message |
| `summariesonly=false` Change `index=hb_k8s_audit` | 8771 | no summary exists, so this search read events |
| `summariesonly=true` Change `index=hb_k8s_audit` | 0 | acceleration is off |

`allow_old_summaries=true` is why `summariesonly=false` still returns 0 for zeek and k8s
auth: the complete size-0 buckets cover that time range, so `tstats` does not fall through
to events. A raw `search index=... tag=...` is the parity check. A datamodel `tstats` is not,
until those buckets are gone.

## Trigger — Network_Traffic, then Authentication

One model at a time. Do not start Authentication until Network_Traffic's checks pass.
Do not delete any other summary (`Endpoint`, `Endpoint.*`, `Web`, `Intrusion_Detection`,
`Network_Resolution`). Do not disable Change and do not edit `cim_Change_indexes` in this
step. Do not change props, eventtypes, or tags.

`DELETE` is the trigger because it removes the summary entity (`rel=remove` on the live
entry). With acceleration left enabled, the next `*/10` run is a creation against an absent
summary, which `manual_rebuilds` does not block. A conf toggle that leaves the tsidx in
place would hit `manual_rebuilds` and skip the complete buckets again.
`scripts/lab/splunk_setup/rest.py` `rebuild_datamodel_acceleration` (disable then re-enable
on `configs/conf-datamodels`) is the fallback below, not the first call.

Credentials: `LAB_SPLUNK_URL`, `LAB_SPLUNK_USER`, `LAB_SPLUNK_PASSWORD`. Do not print them.

```bash
# Preflight. Expect one entry, summary.complete=1, summary.id as named.
curl -sk -u "$LAB_SPLUNK_USER:$LAB_SPLUNK_PASSWORD" \
  "$LAB_SPLUNK_URL/servicesNS/nobody/Splunk_SA_CIM/admin/summarization/tstats%3ADM_Splunk_SA_CIM_Network_Traffic?output_mode=json"

# Deletes the Network_Traffic summary only. Acceleration stays enabled.
curl -sk -u "$LAB_SPLUNK_USER:$LAB_SPLUNK_PASSWORD" -X DELETE \
  "$LAB_SPLUNK_URL/servicesNS/nobody/Splunk_SA_CIM/admin/summarization/tstats%3ADM_Splunk_SA_CIM_Network_Traffic?output_mode=json"
```

Poll until the zeek count is 95871 and `est_t5` is back to 506064. The summary id is absent
immediately after the DELETE, then reappears on the cron (`*/10`, `max_time=3600`,
`max_concurrent=1`). `summary.is_inprogress=true` means a build is running. The 33s figure
is the incremental run against the existing summary; it is not the rebuild duration. The
model population below has to be re-summarized, and the search also walks non-matching
events in those indexes (`botsv2` alone is 226337781 events, 23539 MB).

```bash
curl -sk -u "$LAB_SPLUNK_USER:$LAB_SPLUNK_PASSWORD" \
  "$LAB_SPLUNK_URL/servicesNS/nobody/Splunk_SA_CIM/admin/summarization/tstats%3ADM_Splunk_SA_CIM_Network_Traffic?output_mode=json"
```

```spl
| tstats summariesonly=true count from datamodel=Network_Traffic where index=hb_uwf_zeek24
| tstats summariesonly=true count from datamodel=Network_Traffic where index=est_t5
| tstats summariesonly=false count from datamodel=Network_Traffic where index=hb_uwf_zeek24
```

Worked: summariesonly zeek `95871`, est_t5 `506064`, the `summariesonly=false` zeek search
no longer logs `old datamodel summaries`, and a details `GET` shows `hb_uwf_zeek24`
`summary_size` greater than 0. Did not work: `summary.complete=1` again while zeek is still
0 (the size-0 buckets came back — run the fallback once), or `summary.last_error` is a new
message other than the existing lookup error.

Then the same DELETE for Authentication:

```bash
curl -sk -u "$LAB_SPLUNK_USER:$LAB_SPLUNK_PASSWORD" -X DELETE \
  "$LAB_SPLUNK_URL/servicesNS/nobody/Splunk_SA_CIM/admin/summarization/tstats%3ADM_Splunk_SA_CIM_Authentication?output_mode=json"
```

Worked: summariesonly Authentication `index=hb_k8s_audit` is `81`, `index=est_t5` is `30736`,
and the old-summary info message is gone. Did not work: same pattern as above.

### Fallback, only if a DELETE'd model returns to complete with the new index still at 0

This is the disable-then-re-enable the Manage data models page describes, written to the
conf stanza the model endpoint already reports (`Splunk_SA_CIM` local). Run it for the one
model that failed. Leave `manual_rebuilds` at true; do not send it as false.

```bash
curl -sk -u "$LAB_SPLUNK_USER:$LAB_SPLUNK_PASSWORD" -X POST \
  "$LAB_SPLUNK_URL/servicesNS/nobody/Splunk_SA_CIM/configs/conf-datamodels/Network_Traffic" \
  -d output_mode=json -d acceleration=false

curl -sk -u "$LAB_SPLUNK_USER:$LAB_SPLUNK_PASSWORD" -X POST \
  "$LAB_SPLUNK_URL/servicesNS/nobody/Splunk_SA_CIM/configs/conf-datamodels/Network_Traffic" \
  -d output_mode=json \
  -d acceleration=true \
  -d acceleration.earliest_time=-10y \
  -d 'acceleration.cron_schedule=*/10 * * * *' \
  -d acceleration.max_concurrent=1
```

Substitute `Authentication` for the second model. Then poll the same checks. Do not run this
fallback against a model whose DELETE has not been tried, and do not run it against Change.

## Verification that the events themselves did not move

These must stay at the counts above, before and after the DELETE. They do not read the summary.

```spl
index=hb_uwf_zeek24 sourcetype=bro:conn:json tag=network tag=communicate | stats count
index=hb_k8s_audit sourcetype=kube:apiserver:audit tag=authentication | stats count
index=hb_k8s_audit sourcetype=kube:apiserver:audit tag=change | stats count
```

Expected: `95871`, `81`, `8771`.

## Blast radius

The summary is one object per model, not per index. Deleting it makes
`tstats summariesonly=true` return 0 for every index in that model until the new summary
covers them. Measured Network_Traffic summariesonly counts that go to 0:

| index | count |
|---|---|
| botsv2 | 2241477 |
| hb_ait_wilson | 706711 |
| est_m3 | 706711 |
| est_t5 | 506064 |
| hb_ait_shaw | 506064 |
| est_p2 | 471232 |
| hb_ait_harrison | 471232 |
| est_k7 | 455649 |
| hb_ait_wardbeck | 455649 |
| hb_ait_russellmitchell_v2 | 413473 |
| est_r9 | 413465 |
| hb_ait_fox | 413465 |
| hb_kyoushi_s1_v2 | 335015 |
| hb_ait_santos_v2 | 334566 |
| botsv3 | 194458 |
| est_w2 | 2186 |
| est_w1 | 1229 |
| hb_cado_eks | 978 |
| hb_case_8407 | 827 |
| hb_corp_multivendor | 15 |

Authentication's hole is the same kind. The large rows: botsv2 1637849, est_m3 36281,
hb_ait_wilson 36281, est_t5 30736, hb_ait_shaw 30736, est_k7 29073, hb_ait_wardbeck 29073,
est_r9 25172, hb_ait_fox 25172, hb_kyoushi_s1_v2 24614, est_p2 23728, hb_ait_harrison 23728,
hb_ait_santos_v2 23107, hb_ait_russellmitchell_v2 17734, botsv3 1472. Smaller indexes
(est_w1, est_w2, hb_o365_bec, hb_flaws_aws, hb_robotdog_audit, and single-digit rows) are
on that summary too.

`portal/modules/security/core/hunt/notables/sample.py` (`accel_probe_query`,
`accel_localise_query`, `source_accel_localise_query`) and
`portal/modules/security/core/hunt/notables/inventory.py` issue
`tstats summariesonly=true`. Those probes read 0 for the model being rebuilt.
Casefile datamodel counts in `portal/modules/security/core/casefile/` use
`summariesonly=false`; after the DELETE they should scan events for ranges the new summary
does not cover yet, which is slower and is the correct fallback. They are not a fallback
today, while the size-0 buckets still exist.

Other models stay accelerated. Props, eventtypes, tags, and indexed events are not modified
by a summary DELETE.

## Change is not this rebuild

Change has no summary to delete. `summariesonly=true` is 0 because acceleration is off.
`summariesonly=false` already returns 8771. Enabling it is a first build, not a rebuild of
old buckets.

Do not enable it while `cim_Change_indexes` is `()`. That macro is the CIM empty default
(`litsearch ()`), so the acceleration search would be `tag=change` with no index allowlist.
`scripts/lab/splunk_setup/plan.py` keeps Change out of `ACCELERATED` for that reason
(`ACCELERATED_OPTIONAL`). Turning it on with the family macro
`(index=hb_* OR index=botsv* OR index=est_*)` would also summarize `tag=change` on
`botsv*`, which is the volume the setup runbook left opt-in. That macro edit plus an enable
is a separate decision; it is not required to repair zeek or k8s authentication.

## Rollback

A summary DELETE has no conf change to undo, and the removed tsidx is not restored from
this host. Events and tags are untouched, so the repair is to let the cron finish: the new
summary is the old population plus the newly tagged events. Abort an in-progress build for
one model by posting `acceleration=false` to that model's
`configs/conf-datamodels` stanza, then post the enable keys from the fallback to resume.
Do not `DELETE` a second model to undo the first.

If the fallback disable was posted and the enable was not, the rollback is the enable POST
above. Confirm with `GET /servicesNS/nobody/Splunk_SA_CIM/datamodel/model/Network_Traffic`
that `acceleration` parses as `"enabled": true` and `earliest_time` is `-10y`.
