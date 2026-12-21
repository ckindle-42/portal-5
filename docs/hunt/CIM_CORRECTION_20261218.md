# CIM correction 2026-12-18 — Zeek conn + Kubernetes audit hunt-bed telemetry

Prepared correction for `hb_uwf_zeek24` (sourcetype `bro:conn:json`, 95,871 events) and
`hb_k8s_audit` (sourcetype `kube:apiserver:audit`, 18,478 events): search-time CIM binding only
(props EVAL aliases + eventtypes + tags). No re-ingest, no index-time change, no label change.
Apply + verification are orchestrator-owned (brief §Orchestrator owns).

## 0. Verified live (read-only REST, 2026-12-18)

Read through the repo's Splunk config (`LAB_SPLUNK_*` → `https://10.0.1.30:8089`, basic auth):

- **Installed apps** (GET `/services/apps/local`): `Splunk_SA_CIM` 8.6.0, `splunk_ta_o365` 6.0.2,
  `TA-suricata-4` 2.3.4, `Splunk_TA_nix` 10.3.1, `Splunk_TA_windows` 10.1.2,
  `TA-microsoft-sysmon` 10.6.2, `Splunk_TA_apache` 3.0.0, `Splunk_TA_aws` 8.2.0,
  `portal5_hunt_setup`. **No bro/zeek TA and no kubernetes TA** (searched the app list for
  bro/zeek/kube/corelight).
- **conf-props** has no stanza for `bro:conn:json` or `kube:apiserver:audit`
  (GET `/services/configs/conf-props`, stanza-title grep).
- **The working pattern** (quoted from the merged live configs):
  - `props.conf [suricata]`: `AUTO_KV_JSON=1`, `EVAL-src=src_ip`, `EVAL-dest=dest_ip`,
    `EVAL-src_port=src_port`, `EVAL-dest_port=dest_port`, `EVAL-transport=proto`,
    `EVAL-bytes_in=flow.bytes_toclient`, `EVAL-bytes_out=flow.bytes_toserver`,
    plus `FIELDALIAS-suricata_flow` (`flow.bytes_toclient AS bytes_in`, `flow.pkts_toclient AS
    packets_in`, `app_proto AS app`).
  - `eventtypes.conf [suricata_eve_flow]`: `search = sourcetype=suricata event_type=flow`;
    `tags.conf [eventtype=suricata_eve_flow]`: `network`, `communicate`, `session`.
  - `eventtypes.conf [o365_authentication]`: `search = sourcetype=o365:management:activity
    dataset_name=authentication`; tags `authentication`, `cloud`.
  - `eventtypes.conf [o365_change]`: `search = sourcetype=o365:management:activity
    dataset_name=all_changes`; tags `change`, `cloud`.
- **Datamodel constraints** (GET `/servicesNS/nobody/Splunk_SA_CIM/data/models/<M>`,
  `eai:data`):
  - `Network_Traffic / All_Traffic`: ``(`cim_Network_Traffic_indexes`) tag=network
    tag=communicate``
  - `Authentication`: ``(`cim_Authentication_indexes`) tag=authentication NOT (action=success
    user=*$)``
  - `Change / All_Changes`: ``(`cim_Change_indexes`) tag=change``
- **Index macros** (GET `/admin/macros/...`): `cim_Network_Traffic_indexes` =
  `(index=hb_* OR index=botsv* OR index=est_*)`; `cim_Authentication_indexes` = same;
  `cim_Change_indexes` = `()` (unrestricted). Both `hb_*` indexes pass — no macro work needed.
- **Existing bindings are owned by `portal5_hunt_setup`**: GET
  `/servicesNS/-/-/saved/eventtypes/ph_dns_suricata` → `eai:appName = portal5_hunt_setup`.
  The new stanzas go to the same app (`portal5_hunt_setup/local/*.conf`).
- **Before counts** (all-time oneshot, duplicated export rows collapsed):
  - `| tstats count from datamodel=Network_Traffic where sourcetype="bro:conn:json"` → **0**
  - `| tstats count from datamodel=Network_Traffic where index=hb_uwf_zeek24` → **0**
  - `| tstats count from datamodel=Authentication where sourcetype="kube:apiserver:audit"` → **0**
  - `| tstats count from datamodel=Change where sourcetype="kube:apiserver:audit"` → **0**
  - Control: `| tstats count from datamodel=Authentication where
    sourcetype="o365:management:activity"` → **951** (CIM path works; the gap is binding-only)
- **Parity baseline (must not change)**:
  - `index=hb_uwf_zeek24 id.orig_h=143.88.3.11 | stats count` → **6449**
  - `index=hb_k8s_audit verb="create" | stats count` → **1251**
- **How field access works today** (measured, not assumed): `tstats count where index=hb_uwf_zeek24
  proto=*` → 0 and `eval coalesce('proto',…)` resolves the extracted value — the JSON fields are
  already search-time extracted (auto KV JSON), while `id.orig_h=143.88.3.11` also matches via
  raw term pairs. So native queries work and will keep working; only CIM naming is missing.
  - Array quirk proven live: `sourceIPs` resolves to NULL but `sourceIPs{}` carries the values
    (`mvindex('sourceIPs{}',0)` → `192.168.38.9` on 18,478/18,478 events).

## 1. Zeek `bro:conn:json` → Network_Traffic

### Vendor TA disposition (brief Do item 2, preferred option considered)

- `Splunk_TA_bro` (Splunk, Splunkbase) binds sourcetype `bro` with TSV header extraction;
  the Corelight add-on binds `corelight:*`/`bro` TSV capture formats. Neither binds the
  `bro:conn:json` sourcetype these events already carry, so installing one would either bind
  nothing or require renaming the sourcetype at index time = re-ship — which the brief forbids
  for well-formed events ("the fix is CIM binding"). Disposition: **minimal local
  props+eventtypes+tags stanza binding `bro:conn:json` in place**; no TA install.

### Field mapping (Zeek conn → CIM Network_Traffic)

| CIM field | expression | note |
|---|---|---|
| src, src_ip | `'id.orig_h'` | originator IP |
| dest, dest_ip | `'id.resp_h'` | responder IP |
| src_port / dest_port | `'id.orig_p'` / `'id.resp_p'` | |
| transport | `lower('proto')` | udp/tcp/icmp (live census: udp 18,623, tcp 1,358, icmp 19 of first 20k) |
| protocol | `lower('service')` | L7 service (dns/ssl/http/smb…; live census) |
| bytes_in | `coalesce(tonumber('resp_bytes'),0)` | server→client, mirroring TA-suricata-4 (`bytes_in=flow.bytes_toclient`) |
| bytes_out | `coalesce(tonumber('orig_bytes'),0)` | client→server, mirroring `bytes_out=flow.bytes_toserver` |
| bytes | sum of both | |
| packets_in / packets_out / packets | `orig_pkts` / `resp_pkts` / sum | |
| duration | `tonumber('duration')` | Zeek exports scientific-notation strings; `tonumber` parses them (live-verified: `9.82E-4` → 0.000982) |

Directionality follows the **live TA-suricata-4 convention** (`bytes_in = bytes_toclient`,
`bytes_out = bytes_toserver`), so both network sourcetypes stay consistent under one datamodel.
Live row proof (exact EVALs simulated on real events):
`src=143.88.0.18 dest=143.88.0.17 src_port=19646 dest_port=53 transport=udp protocol=dns
bytes_in=43 bytes_out=43 bytes=86 packets=2 duration=0.000982046127319336 conn_state=SF`.

## 2. Kubernetes audit `kube:apiserver:audit` → Change (writes) + Authentication (denied)

Live shape: verbs create 1251, delete 370, deletecollection 87, get 7357, list 890, patch 536,
update 6527, watch 1460 (= 18,478). `responseStatus.code` census (first 500): 200×364, 201×1,
403×31, 404×99, 409×5; all-time 401/403 = **81** (no 401s — all 403).

- **Change** for config writes: verbs create/update/patch/delete/deletecollection → **8,771**
  events. action created/updated/deleted; object = `objectRef.resource`; object_id =
  `requestURI`; user = `user.username`; status success/failure from `responseStatus.code`.
- **Authentication** for denied access: `responseStatus.code` 401/403 → **81** events,
  `action=result="failure"` so CIM's `Failed_Authentication` child (`action="failure" OR
  result="failure"`) matches. The base Authentication constraint's exclusion
  `NOT (action=success user=*$)` never fires here (no `action=success` rows; no `$`-suffixed
  usernames exist in the data — live census).
- **Read verbs (get/list/watch ≈ 9,707 events) stay outside CIM on purpose** — they are not
  changes or authentications. They remain on the native discovery path exactly as today
  (raw-pair field queries, e.g. `index=hb_k8s_audit verb=list | stats count`), per operator
  directive §2. No special cases beyond the two named sourcetypes.
- `kubernetes` vendor TAs were considered and rejected for the same reason as the bro TA: no
  installed TA binds this sourcetype; binding in place needs no re-ship.

Live row proof (Change, real events): `user=system:serviceaccount:kube-system:root-ca-cert-publisher
src=(empty)→192.168.38.9 via sourceIPs{} action=created status=failure object=configmaps
object_id=/api/v1/namespaces/gatekeeper-system/configmaps verb=create`;
failure rows: `src=192.168.38.11 user=system:node:kubeadm-worker1 action=failure verb=create`.

## 3. EXACT config (apply to `portal5_hunt_setup/local/`)

Splunk conf parsing strips only matching *outer* quotes of a value, so an EVAL that is just a
quoted field name must be written `EVAL-x = "'field.name'"` in conf files. REST POST bodies take
the stored value verbatim (`EVAL-x='field.name'`).

### props.conf

```ini
# CIM binding for hunt-bed Zeek conn + Kubernetes audit. Search-time only.

[bro:conn:json]
AUTO_KV_JSON = 1
EVAL-src = "'id.orig_h'"
EVAL-src_ip = "'id.orig_h'"
EVAL-src_port = "'id.orig_p'"
EVAL-dest = "'id.resp_h'"
EVAL-dest_ip = "'id.resp_h'"
EVAL-dest_port = "'id.resp_p'"
EVAL-transport = lower('proto')
EVAL-protocol = lower('service')
EVAL-bytes_in = coalesce(tonumber('resp_bytes'), 0)
EVAL-bytes_out = coalesce(tonumber('orig_bytes'), 0)
EVAL-bytes = coalesce(tonumber('orig_bytes'), 0) + coalesce(tonumber('resp_bytes'), 0)
EVAL-packets_in = coalesce(tonumber('orig_pkts'), 0)
EVAL-packets_out = coalesce(tonumber('resp_pkts'), 0)
EVAL-packets = coalesce(tonumber('orig_pkts'), 0) + coalesce(tonumber('resp_pkts'), 0)
EVAL-duration = tonumber('duration')

[kube:apiserver:audit]
AUTO_KV_JSON = 1
EVAL-user = "'user.username'"
EVAL-src = mvindex('sourceIPs{}', 0)
EVAL-dest = host
EVAL-dvc = host
EVAL-user_agent = 'userAgent'
EVAL-action = case(verb=="create","created",(verb=="update" OR verb=="patch"),"updated",(verb=="delete" OR verb=="deletecollection"),"deleted",true(),null())
EVAL-result = if(coalesce(tonumber('responseStatus.code'),200)>=400,"failure","success")
EVAL-status = if(coalesce(tonumber('responseStatus.code'),200)>=400,"failure","success")
EVAL-object = "'objectRef.resource'"
EVAL-object_category = "'objectRef.resource'"
EVAL-object_id = 'requestURI'
```

### eventtypes.conf

```ini
[zeek_conn_network]
search = sourcetype="bro:conn:json"

[k8s_audit_change]
search = sourcetype="kube:apiserver:audit" (verb="create" OR verb="update" OR verb="patch" OR verb="delete" OR verb="deletecollection")

[k8s_audit_authentication]
search = sourcetype="kube:apiserver:audit" (responseStatus.code="401" OR responseStatus.code="403")
```

### tags.conf

```ini
[eventtype=zeek_conn_network]
network = enabled
communicate = enabled

[eventtype=k8s_audit_change]
change = enabled

[eventtype=k8s_audit_authentication]
authentication = enabled
```

`zeek_conn_network` carries exactly the tags the live `Network_Traffic / All_Traffic` constraint
requires (`tag=network tag=communicate`); `k8s_audit_change` the `Change` constraint
(`tag=change`); `k8s_audit_authentication` the `Authentication` constraint (`tag=authentication`).

## 4. Apply commands (orchestrator)

### Option A — file drop + reload (recommended; survives app upgrades)

Append the three stanzas above to
`$SPLUNK_HOME/etc/apps/portal5_hunt_setup/local/props.conf`, `…/local/eventtypes.conf`,
`…/local/tags.conf` (create files if absent; merge keys if a stanza exists), then:

```bash
$SPLUNK_HOME/bin/splunk reload props
$SPLUNK_HOME/bin/splunk reload eventtypes
$SPLUNK_HOME/bin/splunk reload tags
```

### Option B — REST (same content, no file access needed)

```bash
export SPLUNK=https://10.0.1.30:8089
export AUTH="admin:${LAB_SPLUNK_PASSWORD}"   # the lab .env holds the password

# --- props [bro:conn:json] (POST creates the stanza; re-POST updates keys) ---
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/configs/conf-props" \
  --data-urlencode "name=bro:conn:json" \
  --data-urlencode "AUTO_KV_JSON=1" \
  --data-urlencode "EVAL-src='id.orig_h'" \
  --data-urlencode "EVAL-src_ip='id.orig_h'" \
  --data-urlencode "EVAL-src_port='id.orig_p'" \
  --data-urlencode "EVAL-dest='id.resp_h'" \
  --data-urlencode "EVAL-dest_ip='id.resp_h'" \
  --data-urlencode "EVAL-dest_port='id.resp_p'" \
  --data-urlencode "EVAL-transport=lower('proto')" \
  --data-urlencode "EVAL-protocol=lower('service')" \
  --data-urlencode "EVAL-bytes_in=coalesce(tonumber('resp_bytes'), 0)" \
  --data-urlencode "EVAL-bytes_out=coalesce(tonumber('orig_bytes'), 0)" \
  --data-urlencode "EVAL-bytes=coalesce(tonumber('orig_bytes'), 0) + coalesce(tonumber('resp_bytes'), 0)" \
  --data-urlencode "EVAL-packets_in=coalesce(tonumber('orig_pkts'), 0)" \
  --data-urlencode "EVAL-packets_out=coalesce(tonumber('resp_pkts'), 0)" \
  --data-urlencode "EVAL-packets=coalesce(tonumber('orig_pkts'), 0) + coalesce(tonumber('resp_pkts'), 0)" \
  --data-urlencode "EVAL-duration=tonumber('duration')"

# --- props [kube:apiserver:audit] ---
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/configs/conf-props" \
  --data-urlencode "name=kube:apiserver:audit" \
  --data-urlencode "AUTO_KV_JSON=1" \
  --data-urlencode "EVAL-user='user.username'" \
  --data-urlencode "EVAL-src=mvindex('sourceIPs{}', 0)" \
  --data-urlencode "EVAL-dest=host" \
  --data-urlencode "EVAL-dvc=host" \
  --data-urlencode "EVAL-user_agent='userAgent'" \
  --data-urlencode "EVAL-action=case(verb==\"create\",\"created\",(verb==\"update\" OR verb==\"patch\"),\"updated\",(verb==\"delete\" OR verb==\"deletecollection\"),\"deleted\",true(),null())" \
  --data-urlencode "EVAL-result=if(coalesce(tonumber('responseStatus.code'),200)>=400,\"failure\",\"success\")" \
  --data-urlencode "EVAL-status=if(coalesce(tonumber('responseStatus.code'),200)>=400,\"failure\",\"success\")" \
  --data-urlencode "EVAL-object='objectRef.resource'" \
  --data-urlencode "EVAL-object_category='objectRef.resource'" \
  --data-urlencode "EVAL-object_id='requestURI'"

# --- eventtypes ---
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/saved/eventtypes" \
  --data-urlencode "name=zeek_conn_network" \
  --data-urlencode 'search=sourcetype="bro:conn:json"' \
  --data-urlencode "disabled=0"
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/saved/eventtypes" \
  --data-urlencode "name=k8s_audit_change" \
  --data-urlencode 'search=sourcetype="kube:apiserver:audit" (verb="create" OR verb="update" OR verb="patch" OR verb="delete" OR verb="deletecollection")' \
  --data-urlencode "disabled=0"
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/saved/eventtypes" \
  --data-urlencode "name=k8s_audit_authentication" \
  --data-urlencode 'search=sourcetype="kube:apiserver:audit" (responseStatus.code="401" OR responseStatus.code="403")' \
  --data-urlencode "disabled=0"

# --- tags ---
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/configs/conf-tags" \
  --data-urlencode "name=eventtype=zeek_conn_network" \
  --data-urlencode "network=enabled" --data-urlencode "communicate=enabled"
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/configs/conf-tags" \
  --data-urlencode "name=eventtype=k8s_audit_change" \
  --data-urlencode "change=enabled"
curl -k -u "$AUTH" -X POST "$SPLUNK/servicesNS/nobody/portal5_hunt_setup/configs/conf-tags" \
  --data-urlencode "name=eventtype=k8s_audit_authentication" \
  --data-urlencode "authentication=enabled"
```

REST conf writes take effect at the next search dispatch; a `splunk reload props` /
`reload eventtypes` / `reload tags` afterwards is harmless if run.

### Rollback

Delete the created stanzas (DELETE
`…/configs/conf-props/bro%3Aconn%3Ajson`, `…/configs/conf-props/kube%3Aapiserver%3Aaudit`,
`…/saved/eventtypes/<name>`, `…/configs/conf-tags/eventtype%3D<name>` — or remove the appended
file lines + reloads). Datamodel counts return to 0; nothing else changes (search-time only).

## 5. Verification searches (orchestrator, after apply)

Cheapest first; all all-time (no time range).

1. **CIM eligibility (the fix)** — datamodel counts go 0 → non-zero with these exact numbers:
   ```
   | tstats count from datamodel=Network_Traffic where sourcetype="bro:conn:json"     → 95871
   | tstats count from datamodel=Network_Traffic where index=hb_uwf_zeek24            → 95871
   | tstats count from datamodel=Change where sourcetype="kube:apiserver:audit"       → 8771
   | tstats count from datamodel=Authentication where sourcetype="kube:apiserver:audit" → 81
   ```
2. **Parity gate (must be able to fail on a side effect)** — native field queries UNCHANGED:
   ```
   index=hb_uwf_zeek24 id.orig_h=143.88.3.11 | stats count  → 6449  (was 6449)
   index=hb_k8s_audit verb="create" | stats count           → 1251  (was 1251)
   ```
   Any other number = unintended side effect → roll back.
3. **Existing bindings untouched (controls)**:
   ```
   | tstats count from datamodel=Authentication where sourcetype="o365:management:activity" → 951
   | tstats count from datamodel=Authentication where index=est_t5                          → 30736
   | tstats count from datamodel=Network_Traffic where index=est_t5                         → 506064
   | tstats count from datamodel=Change where index=hb_o365_bec                             → 4040
   ```
4. **Investigator CIM route fields resolve** (the fields `risk_hunt` aggregates by):
   ```
   | tstats count from datamodel=Network_Traffic where Network_Traffic.src_ip=143.88.0.18 by Network_Traffic.dest  → non-zero rows
   | tstats count from datamodel=Change where Change.object="configmaps" by Change.user                            → non-zero rows
   ```
5. **Alias rows are real, not projected display artifacts** (eval-context proof):
   ```
   index=hb_uwf_zeek24 | eval s=coalesce(src,"NULL") | stats count(eval(s!="NULL")) as with_src, count as total   → with_src = total
   index=hb_k8s_audit | eval s=coalesce('sourceIPs{}',"NULL") | eval srcc=coalesce(src,"NULL") | stats count(eval(srcc!="NULL")) as with_src, count as total   → with_src = total
   ```
6. **Native path still primary for reads** (operator directive §2):
   ```
   index=hb_k8s_audit verb=list | stats count    → 890
   index=hb_uwf_zeek24 uid=* | stats count       → unchanged vs pre-apply run of the same query
   ```

## 6. Open items for the orchestrator

- `EVAL-src = mvindex('sourceIPs{}', 0)` relies on the auto-extracted array name
  `sourceIPs{}` (verified in search eval; props EVAL runs in the same engine — verification
  search 5 is the proof point after apply).
- `bytes_in`/`bytes_out` directionality mirrors the live TA-suricata-4 stanza
  (`bytes_in=flow.bytes_toclient`); if the operator prefers the alternate CIM convention
  (`bytes_in` = client→server), swap `resp_bytes`/`orig_bytes` in the two EVALs — counts are
  unaffected either way.
- If a props stanza for either sourcetype is added later by a TA install, merge rather than
  shadow (btool precedence): the EVAL keys here are additive aliases.
