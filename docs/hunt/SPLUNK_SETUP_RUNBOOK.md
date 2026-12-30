# Splunk setup runbook — staged, costed, verifiable, reversible

Executes `docs/hunt/SPLUNK_REALISM_AND_SETUP.md` §5 (Target setup) and §8 (the operator's
decisions) against the lab Splunk. **Nothing in this document has been applied.** Every stage is
run by the orchestrator, one at a time, and each stage is gated by its own verification before
the next starts. The order is forced by the measurement in that document:
**sourcetype → TA/CIM → reindex → acceleration → summaries**.

Everything is generated from one source of truth, `scripts/lab/splunk_setup/plan.py`, so the
reindex mapping and the `props`/`transforms`/`tags`/`macros`/`savedsearches` conf files cannot
disagree:

```bash
uv run python -m scripts.lab.splunk_setup app --check      # committed app tree is in sync
uv run python -m scripts.lab.splunk_setup plan --index santos
```

---

## 0. How the lab Splunk is reached

| path | how | named key / default |
|---|---|---|
| REST (all mutations + every verification search) | `https://10.0.1.30:8089`, basic auth, `verify=False` | `LAB_SPLUNK_URL`, `LAB_SPLUNK_USER`, `LAB_SPLUNK_PASSWORD` |
| HEC (the reindex ships here) | `https://10.0.1.30:8088/services/collector/event` | `LAB_SPLUNK_HEC_URL`, `LAB_SPLUNK_HEC_TOKEN` |
| SSH (app copy, restart, `splunk show config`) | `ssh -i $LAB_SSH_KEY root@$LAB_PROXMOX_HOST` → `pct exec 301 -- docker …` | `LAB_PROXMOX_HOST` (default `10.0.0.203`), `LAB_SSH_KEY` (default `~/.ssh/portal-lab_id_ed25519`), `PROXMOX_SSH_USER` (default `root`) |

These are the keys already in `.env.example` (§ "Splunk SIEM (Proxmox LXC 301 — 10.0.1.30)");
this runbook adds none. **Never `source .env`** — export by name in the shell that runs a stage:

```bash
set -a; export $(grep -E '^LAB_SPLUNK_(URL|USER|PASSWORD|HEC_URL|HEC_TOKEN)=' .env | xargs); set +a
```

The Splunk container is `splunk` inside Proxmox LXC 301 (the repo's `lab_host.py` convention is
`ssh → pct exec`; the container name and LXC id are CLI flags, `--container splunk --lxc-id 301`).

## 1. What changes, and what does not

| # | brief item | where in this runbook |
|---|---|---|
| 1 | enable the TAs and CIM bindings for the training sourcetypes | stage 1 |
| 2 | accelerate the CIM models (optionally Change) with the doc's window | stage 3 |
| 3 | normalise sourcetypes by a reindex to explicit `sourcetype=` per input | stage 2 |
| 4 | index-time entity extraction for the training indexes, same reindex | stage 2 (conf is in stage 1) |
| 5 | route `stats.log`, perfmon and mysql noise out | stage 2 |
| 6 | one `collect` summary per index | stage 4 |
| 7 | keep one untuned index as the degradation control | `botsv2` — see below |

**New index names only.** Every reindexed event lands in `<index>_v2`
(`hb_kyoushi_s1_v2`, `hb_ait_santos_v2`, `hb_ait_russellmitchell_v2`). The four existing indexes
are never written, never cleaned and never deleted by any stage; rollback of stage 2 is a single
`DELETE` of the `_v2` index.

**The untuned control is `botsv2`.** Three independent reasons, in order of weight:

1. It **cannot** be normalised: BOTS v2 ships as pre-indexed Splunk buckets
   (`scripts/lab_bots_install.py`), there is no raw corpus on disk in
   `/Volumes/data01/portal5_hunt/corpora/` to re-ingest, so "set the sourcetype per input" has no
   input to act on.
2. It is where the degradation the hunt must keep meeting was **measured**: the same Windows
   events answer to `WinEventLog` on the raw path and `wineventlog:security` on the tsidx path
   (§4.2 of the realism doc). Keeping it untuned keeps that trap live.
3. It is 23.5 GB / 226 M events / 451 days — ≈6× the three families' bytes together (3.7 GB)
   and ≈3× their events.

The scope of every accelerated model is one macro definition carried in two places — rendered
into this app's `default/macros.conf` and written into **Splunk_SA_CIM's local config** by stage
1/3 over REST — because, measured live 2026-12-16, **the app's copy wins**: the app exports
everything (`metadata/default.meta`, `export = system`), and its `cim_*_indexes` macros outrank
Splunk_SA_CIM's own. The 2026-11-21 reading that a copy here "loses and is inert" was wrong: an
older install's app copy (`(index=hb_* OR index=botsv*)`) was still on the box and still scoped
every model, which is how the `est_*` evaluation indexes stayed outside every data model until
the six app macros were overridden over REST. The definition is `plan.cim_macro_definition()` —
the three evaluation index families, not a curated list, so a new `hb_*`/`botsv*`/`est_*` index
is in scope the moment it exists:

```spl
(index=hb_* OR index=botsv* OR index=est_*)
```

`index=botsv*` also matches `botsv2`, so the scope no longer excludes the control by index;
whether the control's events actually reach the models is what stage 5's `control_model_scope`
row probe asserts. Stage 5's macro checks assert the parser expansion carries all three families.

**Splunk 10.9 plans data-model searches more slowly (measured on 10.9.0.3, 2026-12-30).** It
prepares every index the macro names before each data-model search, even when the search names one
index; 10.2 does not. Keep the family patterns anyway: a shorter list saves time but hides an index
from the hunts as soon as it gets data. The casefile hunt runs its component searches side by side
instead.

**A model that could not see an index never reads as "nothing found".** After each data-model
search the shared Splunk clients call `portal/modules/security/core/siem/cim_scope.py`. The answer
is marked incomplete, and the hunt, investigation, scope and risk-hunt receipts say why under
`not_covered`, when the search names no index or one outside the macro's patterns, the macro is not a plain pattern
list, a summaries-only search met unfinished summaries, or the check itself failed.

**Measured volumes** (from the three ingest receipts, `<corpus>_ingest/receipt.json`;
regenerate with `uv run python -m scripts.lab.splunk_setup inventory`; the full table is
`scripts/lab/splunk_setup/inventory.json`):

| index | events in | kept for `_v2` | dropped as noise | files kept | source files |
|---|---:|---:|---:|---:|---:|
| `hb_kyoushi_s1` | 24,504,858 | 2,465,043 (10.1 %) | 22,039,815 | 218 | 225 |
| `hb_ait_santos` | 25,143,873 | 4,474,600 (17.8 %) | 20,669,273 | 250 | 380 |
| `hb_ait_russellmitchell` | 25,522,335 | 4,191,003 (16.4 %) | 21,331,332 | 257 | 380 |

The kyoushi "kept" number reproduces the realism doc's independently measured huntable volume
(~2.5 M) — the classifier and the doc agree.

**After D6 the shipper copies and the journald system export are routed out as well** (stage 2
below), so the `_v2` index holds less than this table's "kept" column: kyoushi 2,425,851
(9.9 %, 211 files), santos 2,573,164 (10.2 %, 207 files), russellmitchell 2,261,780 (8.9 %,
214 files). Those three totals come from the receipts through the same `plan.build_reindex_plan`
the reindex uses — `plan`/`reindex` are offline, the live `eventcount` after a re-ship is the
proof.

---

## Stage 0 — preflight (read-only)

**Command** (≈1 min, 0 disk):

```bash
uv run python -m scripts.lab.splunk_setup preflight | tee coding_task/scratch/splunk_setup/preflight.json
```

It reads `/services/server/info`, the seven TAs' enable state, whether each `_v2` index exists,
and the acceleration state of the seven models (via `| rest /services/data/models`).

**Expected:** `version` starts `10.9`; every TA in `apps` is `false` except `Splunk_TA_nix` /
`Splunk_TA_aws` (already enabled today); every `_v2` index is `false`; every model shows
`acceleration.enabled = 0`.

**Rollback:** none — read-only.

**Record the pre-state** (the proof afterwards that the original indexes did not change):

```spl
| eventcount summarize=false index=botsv2 OR index=hb_kyoushi_s1 OR index=hb_ait_santos OR index=hb_ait_russellmitchell
```
→ four rows; copy the counts into `coding_task/scratch/splunk_setup/preflight.json`.

---

## Stage 1 — app, TAs, CIM bindings, new indexes (~3–5 min, <10 MB)

**What it does** (`apply`): renders the app from `plan.py` — its `default/macros.conf` now
carries the six `cim_*_indexes` scopes — streams it into
`/opt/splunk/etc/apps/portal5_hunt_setup`, enables the TAs, writes the same definitions into
`Splunk_SA_CIM`'s local `macros.conf` (REST), creates the three `_v2` indexes,
extends the HEC token's index allowlist, and restarts Splunk. Each step reads state first and
writes only on a difference, so re-running it is a no-op.

**Command** (from the repo root, on the orchestrator host):

```bash
uv run python -m scripts.lab.splunk_setup apply --dry-run        # prints every action first
uv run python -m scripts.lab.splunk_setup apply
```

`apply` renders the app **without** `datamodels.conf`: acceleration is stage 3, after the data
exists (the doc's forced order), and the model object lives in Splunk_SA_CIM, so stage 3 writes it
there over REST rather than into this app. The committed tree under
`scripts/lab/splunk_setup/app/portal5_hunt_setup/default/` is exactly what the renderer produces,
at every stage; `app --check` proves it.

**The conf files it installs** (committed, generated — `scripts/lab/splunk_setup/app/portal5_hunt_setup/default/`):

| file | what it binds |
|---|---|
| `props.conf` | `INDEXED_EXTRACTIONS=json` for `suricata`; index-time `TRANSFORMS-ph_ix_*`; search-time `EVAL-*` aliases to CIM names |
| `transforms.conf` | one regex per index-time field (auditd `acct`/`exe`/`addr`/`terminal`/`uid`/`auid`; auth `user`/`src`; access-log `c_ip`/`c_user`/`vhost`/`cs_method`/`cs_uri_stem`/`sc_status`; fast-log `signature`/`src`/`dest`; dnsmasq `dns_query`/`src`) — one `[ph_ix_*]` stanza per field, each with `WRITE_META = true` |
| `fields.conf` | `INDEXED = true` for every index-time field, incl. the JSON keys the doc names (`alert.signature`, `dns.rrname`, `http.url`, …) |
| `eventtypes.conf` + `tags.conf` | the CIM tag constraints: `authentication`, `web`, `ids`+`attack`, `network`+`communicate`, `network`+`resolution`+`dns`, `endpoint`+`process`+`report` |
| `macros.conf` | the six `cim_*_indexes` scopes — one family definition for all six, the same text stage 1 writes into Splunk_SA_CIM (the app's copy wins: see §1) |
| `metadata/default.meta` | `export = system`: the accelerator runs in `Splunk_SA_CIM`, so app-scoped tags would be invisible (see below) |
| `datamodels.conf` | **not shipped** — the model object belongs to Splunk_SA_CIM, and a copy here loses to it; stage 3 writes the acceleration into the CIM app over REST |
| `savedsearches.conf` | one `collect` per tuned index (stage 4) |

The `cim_*_indexes` macros are rendered into this app (`default/macros.conf`) **and** POSTed by
`apply` to `/servicesNS/nobody/Splunk_SA_CIM/configs/conf-macros/<macro>` — one definition for
all six, `plan.cim_macro_definition()`: `(index=hb_* OR index=botsv* OR index=est_*)`. The
families, not a curated list, are the point: measured live 2026-12-16, the box still carried an
older install's app copy (`(index=hb_* OR index=botsv*)`) and it **won** over Splunk_SA_CIM's
REST-written list, so every `est_*` evaluation index was silently outside every data model —
the 2026-11-21 claim that an app copy "loses and is inert" was wrong. Both copies now carry the
same definition from one source, so whichever wins, the scope is the same; `cim` (stage 3)
rewrites Splunk_SA_CIM's copy and rebuilds acceleration without reshipping.

**The app's eventtypes and tags must be global, not app-scoped.** Knowledge objects default to
`sharing = app`, which makes them visible only when a search runs in that app's context. Data-model
acceleration runs its base search as `nobody` in `Splunk_SA_CIM`, so the 2026-11-21 install left
every `ph_*` tag invisible to it: `tag=process tag=report` returned 28 events in the app's own
context and 0 in `Splunk_SA_CIM`'s. The app now ships `metadata/default.meta` with
`export = system`; the same measured pair must answer the same number in both contexts after
`apply`. Vendor TAs (TA-nix's `authentication`, TA-suricata's `dns`) were already global, which is
why only *some* models populated before the fix.

**The CIM app's lookup files arrived with a `.default` suffix.** Every one of its 31 lookup CSVs
is `lookups/<name>.csv.default` on the box, while `transforms.conf` names `<name>.csv`; the
`Network_Resolution` DNS object therefore fails at `lookup cim_dns_reply_code_lookup`
(`summary.last_error`, `summary.complete = 0`, `summary.size = 0` for hours). `apply` runs
`host.ensure_lookup_file` for `cim_dns_reply_codes2.csv`: it copies the `.default` file into place
when the plain name is absent and is a no-op once it is present. It repairs only the file this
model needs — the other 30 are the same defect and will bite any future model that uses one.

The same precedence applies to acceleration, and stage 3 is where it lands. `apply --accelerate`
POSTs `acceleration = true`, `acceleration.earliest_time = -10y`,
`acceleration.cron_schedule = */10 * * * *` and `acceleration.max_concurrent = 1` to
`/servicesNS/nobody/Splunk_SA_CIM/configs/conf-datamodels/<Model>`. Measured live 2026-11-21:
with those four keys in `portal5_hunt_setup/default/datamodels.conf`, the model endpoint
(`GET /servicesNS/nobody/Splunk_SA_CIM/datamodel/model/<Model>`) still reported
`enabled: False`, earliest `-1y`/`-3mon`, and no summary was built. The same four keys written into
Splunk_SA_CIM's local conf made it report `enabled: True`, `-10y`. `install_app` therefore removes
the stale `default/datamodels.conf` of an earlier install (a tar extract overwrites, it never
deletes), and `verify --accelerate` asserts the model endpoint — not the row.

**Index-time fields need `WRITE_META = true`.** A `TRANSFORMS-*` stanza extracts the value, but
without `WRITE_META` Splunk keeps it out of the tsidx — so `tstats` cannot group by it — and
because `fields.conf` marks the same names `INDEXED = true`, search-time extraction does not fill
the gap either. The failure is silent: `| tstats … by acct` returns 0 rows and no error. Measured
live 2026-11-21 on the first `santos` reindex; the orchestrator's `WRITE_META` hotfix then
answered `by acct exe` on a single HEC probe event. Every `[ph_ix_*]` stanza the renderer emits
now carries the flag, and stage 5's `verify` asserts the **rows**, not the conf text. The flag is
an index-time setting, so it cannot be applied to an index that was already built — that index has
to be dropped and re-shipped (stage 2).

**The index-time `user` and `auid` are the field's value, not the rest of the record.** A
filebeat `system` module re-ship of a host's `auth.log` is one JSON object per line, so the
username is followed by `","@version":"1",…` with no whitespace: `\S+` after `for user ` used to
swallow the whole remainder into `user` (measured offline on the shipper copies: 1,090 of 2,227
captures on santos, 1,075 of 2,230 on russell). The class is now `[A-Za-z0-9_.@-]+` — a username
never contains a quote — and 0 of those captures exceed 64 bytes. `auid` is extracted beside `uid`
as `(?:^|\s)auid=(\d+)`: `\bauid` would also match the `old-auid=` field that precedes it in a
`type=LOGIN` record and record the pre-change id instead. Stage 5's `user_clean` and
`auid_indexed` assert the rows.

**Access logs arrive in two Apache shapes, one sourcetype.** `other_vhosts_access.log` (the
`cloud_share` host, all three families) is `vhost_combined` — `vhost:port client - - [date] …` —
while every other `*access.log` is plain `combined` — `client - - [date] …`. Both stay
`access_combined` (the runbook mapping and the CIM `web` tag are per data type, not per LogFormat)
and the `c_ip`/`c_user` regexes carry an optional `vhost:port ` prefix. The prefix is
`[^\s:]+:\d+ `, not `\S+:\d+ `, so an IPv6 client (`::1`, 21,963 lines in the three families) is
not eaten as a vhost and the address stays in `c_ip`. The vhost goes to its own indexed field
`vhost`, aliased to the CIM Web `site` field (`EVAL-site`); `dest` is still `host`. Stage 5's
`vhost_indexed` probe fails if `vhost` never reached the tsidx.

**Why not a sourcetype split:** the shape is a `LogFormat` choice, not a filename property — the
same estate serves vhost access both ways: `webserver` writes
`cloud.smith.santos.com-access.log` in `combined` (a bare `%h` first token) while `cloud_share`
writes `other_vhosts_access.log` in `vhost_combined`. A name-matched second sourcetype would
mis-route the first shape and would need the CIM `web` tag, an eventtype, and the index-field set
duplicated for it; one sourcetype keeps every `sourcetype=access_combined` hunt and the Web model
whole.

**Host attribution and config files (AIT family).** Splunk's defaults `[syslog] TRANSFORMS =
syslog-host` and `[postfix_syslog] TRANSFORMS-host = syslog-host` rewrite `MetaData:Host`
from the token after the timestamp, so the envelope host (the gather-directory name) was
replaced by the hyphen syslog header (`intranet-server`, `taylorcruz-mail`), an exim queue id,
or `Start`/`End`. `ingest_canonical.py`'s `syslog*` name match also shipped `configs/` files
(`syslog.conf`, `syslog.service`) as `syslog` events with ingest time. The app now carries
these scoped stanzas (all rendered from `plan.py`/`conf.py`):

| stanza | key | effect | scope |
|---|---|---|---|
| `[syslog]` | `TRANSFORMS =` (empty) | default `syslog-host` transform off: the envelope host survives | index-time; needs reindex |
| `[syslog]` | `EVAL-host = case(host=="...", "...", …, true(), host)` | hyphen header host maps to the canonical gather-directory host | search-time; existing indexes |
| `[postfix_syslog]` | `TRANSFORMS-host =` (empty) | no queue-id / `Start` / `End` host on new events | index-time; needs reindex |
| `[postfix_syslog]` | `EVAL-host = case(...)` | hyphen header host maps to canonical host | search-time; existing indexes |
| `[source::/configs/...]` | `EVAL-sourcetype = "ph_config"` | already-indexed config files leave `sourcetype=syslog` | search-time; existing indexes |

Measured 2026-12-16: the app-level empty `TRANSFORMS` keys did **not** stop the rewrite on the
box — `Splunk_TA_nix`'s `syslog-host` transform outranks app-level overrides for these stanzas —
so the clearing was applied at `etc/system/local/props.conf`, the one layer above every app:
`[syslog] TRANSFORMS =` (empty) and `[postfix_syslog] TRANSFORMS-host =` (empty). Why it matters:
HEC sets an explicit host on every shipped event, so the `syslog-host` rewrite would clobber the
canonical host with the hyphen header, an exim queue id, or `Start`/`End`. The app's own stanzas
stay in the render; `system/local` is the layer that wins.

`plan.HOST_ALIASES` is the header-to-canonical map. `tstats … by host`/`by sourcetype` reads
the tsidx metadata written at index time: canonical host and clean sourcetype there need a
reindex (`DELETE` the `_v2` index, `apply`, `reindex --ship`) or a re-ingest of the five zip AIT
indexes; queue-id/`Start`/`End` hosts cannot be repaired at search time. `ingest_canonical.py`
drops `/configs/` trees (reason `config`) so future ingests add no config-file events. Apply
with `apply` (restarts Splunk) or REST `POST` to
`/servicesNS/nobody/portal5_hunt_setup/configs/conf-props/<stanza>`; rollback deletes those
`configs/conf-props` rows (`DELETE`, URL-encoded stanza name) or removes the app and restarts.

The 2026-11-21 hotfix lives in the box's `local/transforms.conf`. `local/` wins over `default/`,
so once the regenerated app is installed that copy is redundant and would silently override any
later change to the default. Remove it, then re-install:

```bash
ssh -i $LAB_SSH_KEY root@$LAB_PROXMOX_HOST \
  "pct exec 301 -- docker exec -u splunk splunk rm -f /opt/splunk/etc/apps/portal5_hunt_setup/local/transforms.conf"
uv run python -m scripts.lab.splunk_setup apply      # re-installs default/ and restarts Splunk
```

**Why the window is `-10y` and not a SOC's `-30d`:** `acceleration.earliest_time` is relative to
*now*; these corpora are 2021-03 and 2022-01. A `-90d` window would accelerate nothing at all and
every `tstats summariesonly=true` would return 0 rows — the exact silent failure the doc warns
about (§6 rule 4).

**Retention on the new indexes** (`INDEX_SETTINGS`): `frozenTimePeriodInSecs = 365000000`
(≈11.5 y), `maxTotalDataSizeMB = 20000`. A 10-day retention, as the doc's §5.5 suggests for the
*families' data span*, is measured from **event time**: on 4-year-old events it would freeze and
delete the entire index during ingest. The span is small; the retention must cover 2021–2022.

**Verification** (expect each line to match):

```bash
ssh -i $LAB_SSH_KEY root@$LAB_PROXMOX_HOST \
  "pct exec 301 -- docker exec -u splunk splunk /opt/splunk/bin/splunk show config props" \
  | grep -c 'INDEXED_EXTRACTIONS = json'          # >= 1  (our stanza is loaded)
```

```bash
ssh -i $LAB_SSH_KEY root@$LAB_PROXMOX_HOST \
  "pct exec 301 -- docker exec -u splunk splunk /opt/splunk/bin/splunk show config transforms" \
  | grep -c 'WRITE_META = true'                   # >= the renderer's [ph_ix_*] stanza count
```
→ compare against `grep -c '^\[ph_ix_' scripts/lab/splunk_setup/app/portal5_hunt_setup/default/transforms.conf`.
Fewer means the installed app (or a stale `local/` copy) lost the flag — see the `WRITE_META`
paragraph above. This is still a conf check; the property itself is stage 5's `entity_indexed`.

```spl
| rest /services/data/indexes | search title=*_v2 | table title maxTotalDataSizeMB frozenTimePeriodInSecs
```
→ exactly 3 rows; `frozenTimePeriodInSecs = 365000000`.

```spl
| rest /servicesNS/nobody/Splunk_SA_CIM/configs/conf-macros | search title=cim_Web_indexes | table title definition
```
→ one row whose `definition` is the stage 1 family scope, `(index=hb_* OR index=botsv* OR
index=est_*)`; the app's own `default/macros.conf` carries the same text. (`index=botsv*` also
matches `botsv2`, the control — what the models actually answer there is stage 5's
`control_model_scope` row probe, not this scope.)

**The conf row is not the proof.** Splunk_SA_CIM's `()` default still exists behind that row and
still wins if the local override is not the one being resolved. The property is the **parser
expansion**, and `verify` reads it from the parser endpoint
(`POST /servicesNS/nobody/search/search/parser`, `q` = the invocation) — the response's
`normalizedSearch`, which is what a search job runs but never returns in its job content:

```bash
uv run python -m scripts.lab.splunk_setup verify | tee coding_task/scratch/splunk_setup/verify.json
```
→ one row per check, `{"name", "ok", "detail"}`. The first six rows are
`"name": "cim_macro:cim_<Model>_indexes"`, each `"ok": true` with a `"detail"` that carries all
three families (`index=hb_*`, `index=botsv*`, `index=est_*`). **Fail if** an expansion is
`litsearch ()` or omits a family — an empty `()` is the 2026-11-21
finding (the override did not land in Splunk_SA_CIM's local config).
A check that errors is one `"ok": false` row; the run still reports every other check and exits 1.
`rollback` restores the seven defaults (`definition = ()`).

```spl
| tstats count where index=hb_ait_santos by sourcetype
```
→ **unchanged** ~126 rows (the original index is untouched; no event was written to it).

**Rollback** (≈2 min, deletes nothing but the app):

```bash
uv run python -m scripts.lab.splunk_setup rollback --index santos --dry-run   # shows what changes
uv run python -m scripts.lab.splunk_setup rollback --index santos
```

It resets the seven `cim_*_indexes` macros in Splunk_SA_CIM to CIM's own `()` default (a no-op for
`cim_Change_indexes` unless `--with-change` was applied), deletes the model acceleration row stage 3
writes there (a no-op before stage 3), and prints, for you to run: remove
`/opt/splunk/etc/apps/portal5_hunt_setup`, restart, and
`POST …/apps/local/<ta>/disable` for every TA the stage enabled.

---

## Stage 2 — reindex each family into `<index>_v2` (one stage per index)

**What it does:** ships each input named in the existing ingest receipt, byte-for-byte (same
record splitter, same timestamp parser, same host/source as `scripts/hunt_bed/ingest_native.py`),
with an **explicit sourcetype** from the mapping table, into `<index>_v2`. Noise files are not
shipped at all.

**Why the receipt and not a directory walk:** the receipts *are* the definition of what is in the
index today. Re-globbing the corpus would change the host/file set (the original kyoushi ingest
included 11 of the 32 host directories), and `keys.jsonl` joins on `(host, source, line)`. Using
the receipt keeps the digests identical — verified offline on one file per corpus: the reindex's
`sha256("host|source|raw")[:24]` equals `digests.jsonl` (`acme_mail/auth.log`,
`cloud_share/apache2/error.log`, `cloud_share/apache2/error.log.1`). Pointing the hunt at `_v2`
therefore needs **no** key rebuild.

**Cost** (measured ingest rates from the receipts: 52 k ev/s kyoushi, 31 k ev/s santos/russell;
the events-shipped column is pre-D6 — after the shipper-copy routing below it is 2,425,851 /
2,573,164 / 2,261,780, i.e. slightly faster):

| stage | events shipped | duration | disk added (estimate) |
|---|---:|---|---|
| `kyoushi` | 2,465,043 | ≈50 s send + index lag → **2–4 min** | ≈0.2–0.5 GB |
| `santos` | 4,474,600 | ≈145 s + lag → **3–5 min** | ≈0.4–0.9 GB |
| `russellmitchell` | 4,191,003 | ≈136 s + lag → **3–5 min** | ≈0.4–0.9 GB |

Disk is an estimate: kept events × ~104 B/event compressed (botsv2's measured 23.5 GB / 226 M),
then +40–100 % for index-time extraction (doc §5.4 — an estimate, to be measured on the first
index). Each `_v2` index is capped at 20 GB (`INDEX_SETTINGS`) against ≈0.5 GB of data, so there
is no capacity risk.

**Commands** (per index; `santos` shown):

```bash
uv run python -m scripts.lab.splunk_setup plan --index santos      # routing table + files_resolvable
uv run python -m scripts.lab.splunk_setup reindex --index santos   # dry run: reads + parses only
uv run python -m scripts.lab.splunk_setup reindex --index santos --ship
```

`plan` must print `"files_missing": []` and `files_resolvable` = 250 (santos) / 218 (kyoushi) /
257 (russellmitchell) before anything is shipped. `--ship` refuses to start when the target index
already holds events (re-running would duplicate them); `--resume` continues a stopped run from
`coding_task/scratch/splunk_setup/reindex/<index>.receipt.json`.

**Noise routing (brief item 5).** Dropped from `_v2` by default:
`stats.log` (89 % / 81 % / 82 % of each family) and the metricbeat `system.*` metric files
(`-system.{cpu,diskio,filesystem,fsstat,load,memory,network,process,…}.log`, the Linux analogue of
perfmon). **Also dropped: the filebeat `system`-module re-ships** —
`*-system.{auth,service,syslog}.log` under `/logstash/<host>/`, one JSON object per line, a copy of
a host log that its own `/auth.log`, `/syslog` and `journal/` already hold — **and the journald
system export** (`system.journal.txt`), which duplicates the host's own `syslog`/`audit.log`. On
santos the `system.service` re-ship alone is 1,856,634 events, **41.5 % of the tuned index**, all
of it metricbeat service-state JSON indexed as `syslog`; routing it out is what takes `syslog`
from 1,982,990 events to 84,674 and the index from 4,474,600 to 2,573,164. A **per-user** journal
(`user-<uid>.journal.txt`) is *not* a copy — 2,161 lines on santos share no message body with the
system journal — so it stays in `syslog`. `botsv2`'s `perfmon:*`/`mysql:*`/`collectd` cannot be
routed at index time — it is pre-indexed and is the untuned control; the hunt must still classify
that noise structurally (realism doc §6 rule 9), which is a read-policy requirement, not an index
setting. `--keep-metrics` ships the metric files into `_v2` instead (for a before/after
comparison) — default is out.

**Verification** (after the index's `reindex` returns):

```spl
| eventcount summarize=false index=hb_ait_santos_v2
```
→ `count` = **2,573,164** (± a few events; HEC is exact per event, and the count settles within
~1 min). The pre-D6 expectation here was 4,474,600 — the difference is the 1,863,907 filebeat-copy
events and the 37,529 journal events the routing change drops (kyoushi 2,425,851, russellmitchell
2,261,780; a `reindex --ship` that still lands the old total means the app on the box is the old
one).

```spl
| tstats count where index=hb_ait_santos_v2 by sourcetype
```
→ **≤ 16 rows**, one per data type. **Fail if** any name matches `^\d{4}-\d{2}-\d{2}-` (the
per-day names survived) or the row count is anywhere near 126.

```spl
| tstats count where index=hb_ait_santos_v2 sourcetype="stats.log"
```
→ 0 rows (noise routed out).

```spl
| tstats count where index=hb_ait_santos_v2 by acct | head 5
```
→ >0 rows with real account names. This is the whole point of stage 2+4: an **entity field in the
tsidx**, which the lab has never had (`user`/`src`/`acct` were search-time only, §2.6).
**Fail if 0 rows** — that is the 2026-11-21 failure: the transform extracted the field but did not
write it to the metadata (`WRITE_META`), and `fields.conf`'s `INDEXED = true` stopped the
search-time fallback from filling the gap. Fix stage 1's `transforms.conf`, then rebuild this
index — the flag acts at index time, so `rollback --index santos` (run the printed `DELETE`),
then **`apply`** (recreates the index a `DELETE` removed), then `reindex --index santos --ship`
again; a restart alone changes nothing already indexed. `verify --index santos` now fails
on exactly this, by row count. `reindex --ship` refuses to run until the index is back: measured
2026-11-21, a rebuild that shipped 7,260,795 events into the three deleted `_v2` indexes read
`shipped == expected` in its receipts while the indexer dropped every batch
(`Received event for unconfigured/disabled/deleted index=… Dropping them as lastChanceIndex …
is not configured`, 09:30:37–09:38:10 UTC) — HEC 200-acks a batch for an index the box no longer
has, so the receipt can never prove landing.

```spl
| tstats count where index=hb_ait_santos_v2 by c_ip | sort - count | head 5
```
→ client addresses only (`10.…`, `172.…`, `::1`). **Fail if** a value carries a `host:port` —
that is the vhost, and the index was built before the vhost-aware `c_ip` transform: drop and
re-ship it (stage 1, "Access logs arrive in two Apache shapes").

```spl
| tstats count where index=hb_ait_santos_v2 by vhost
```
→ the three `cloud.dmz.*` vhosts and their ports (44,244 events on santos; 54,349 on kyoushi;
27,500 on russellmitchell). **Fail if** 0 rows — `vhost` never reached the tsidx, same index-time
rule as above. Only `other_vhosts_access.log` has the field; the plain `combined` logs have no
vhost to record.

```spl
| tstats count where index=hb_ait_santos_v2 sourcetype="suricata" by event_type
```
→ rows for `alert`, `flow`, `dns`, `http` (JSON index-time extraction working).

**Rollback** (instant, deletes only the copy):

```bash
uv run python -m scripts.lab.splunk_setup rollback --index santos
# curl -X DELETE $LAB_SPLUNK_URL/services/data/indexes/hb_ait_santos_v2
```

Re-running the stage after a rollback is a clean re-ingest from the corpus (the corpus is on
disk and unchanged) — but the `DELETE` above removes the index, and only `apply` recreates it:
re-run `apply` before `reindex --ship`, which now refuses a target the box does not have.

---

## Stage 3 — accelerate the six models over `-10y` (~5–15 min, 100–300 MB)

**What it does:** re-renders and installs the app, restarts, then writes each model's acceleration
into **Splunk_SA_CIM**'s local `datamodels.conf` over REST — `acceleration = true`,
`acceleration.earliest_time = -10y`, `acceleration.cron_schedule = */10 * * * *`,
`acceleration.max_concurrent = 1` so the build is serial on a 14-core VM. The write goes where the
model object lives, because a copy in `portal5_hunt_setup` loses to the CIM app's own defaults
(measured 2026-11-21). It is idempotent: `apply` reads the model endpoint first and writes only
when that does not already report enabled over `-10y`. The `*/10` cron then builds the summaries —
`apply` does not wait for the build. `Change` is opt-in (`--with-change`) and is **not**
recommended here: its volume is `winregistry`, which only exists in `botsv2`, which is the control.

**Cost:** a build is one search per model over its events. Measured `tstats`-class scan rates put
each family's six-model build at ~10 s per model (doc §5.3), so **~3 min of compute** plus up to
10 min waiting for the `*/10` cron tick. Summary size is the doc's 5–15 % assumption, scaled to
these volumes: **≈100–300 MB** total, against ~1.5 GB of `_v2` data. Verified after the build
from `/services/admin/summarization`, not before.

**Command:**

```bash
uv run python -m scripts.lab.splunk_setup apply --accelerate     # re-render + install + restart
```

**Allowlist extension without a reship.** `Splunk_SA_CIM` sets `acceleration.manual_rebuilds`, so
a macro edit does not backfill a summary that is already built. `cim` writes the six macros and,
only when a definition changed, disables then re-enables each model over `-10y`. It does not
create, delete, or reship an index. A second run writes nothing.

```bash
uv run python -m scripts.lab.splunk_setup cim --dry-run
uv run python -m scripts.lab.splunk_setup cim
```

Worked: the first run's model actions say `rebuilt over -10y`, and the second run's actions are
all `changed: false`. Did not work: `verify` reports `expansion does not name` a family, or
`control_model_scope` returns rows.

`--accelerate` refuses to run until every `_v2` index holds events (it reads `eventcount` for
each), so the "accelerate an empty index" mistake cannot happen silently. It also enables the
`Change` model if `--with-change` is passed.

**Verification:**

```bash
uv run python -m scripts.lab.splunk_setup verify --accelerate | tee coding_task/scratch/splunk_setup/verify.json | head -60
```
→ six `{"name": "acceleration:<Model>", "ok": true, "detail": "reports enabled=True -10y; want
enabled -10y"}` rows. **Fail if** one is `"ok": false` with `reports enabled=False -1y` (or
`-3mon`) — that is the 2026-11-21 finding: the four keys were written into the app, not into
Splunk_SA_CIM, and the model endpoint never saw them.

```spl
| tstats summariesonly=true count from datamodel=Authentication by Authentication.user
```
→ **> 0 rows in ≈0.1 s, scanCount 0** (a summary read, not a scan). Before the change the same
query returned 0 rows in 0.12 s; unaccelerated (`summariesonly=false`) the model took 199.9 s to
count 2.59 M events on `botsv2`.

```spl
| rest /services/admin/summarization by_tstats=t | table summary.id summary.size summary.complete
```
→ six model-root entries with `summary.complete = 1`, keyed `DM_Splunk_SA_CIM_<Model>`; child
objects (`DM_Splunk_SA_CIM_Endpoint.Processes`, …) are separate ids. `summary.size` replaces the
5–15 % assumption with a measurement — record it. It is 0 for `Endpoint`'s root (`Ports`, no
listening-port data in the corpus); `Endpoint.Processes` draws on the 28 auditd `SYSCALL` records
and should be non-zero after the rebuild — completeness, not size, is the property. (`datamodel_name`, `title` and
`summary_size` are not fields on this endpoint; a query on them returns no rows, which reads as
"nothing is accelerated".)

**Control probe (the degradation must survive):**

```spl
| tstats summariesonly=false count from datamodel=Authentication by Authentication.user
  earliest=2017-08-01 latest=2018-10-30
```
→ **0 rows** (and `scanCount` 0). The family scope no longer excludes `botsv2` by index
(`index=botsv*` matches), so this row probe is what asserts the control stayed out of the models.
`summariesonly=false` is the point — with `true` the probe would return 0
rows whether or not the control is covered. If this returns the 2.59 M events the realism doc
measured, botsv2's events are reaching the models and the control is broken — fix before continuing.
Second check: `| rest /services/admin/summarization by_tstats=t | table summary.id summary.earliest_time summary.latest_time`
must show no entry covering 2017-08..2018-10.

**Rollback:**

```bash
uv run python -m scripts.lab.splunk_setup rollback --dry-run   # shows what changes
uv run python -m scripts.lab.splunk_setup rollback
```
→ deletes each model's local row in Splunk_SA_CIM, so the model reports the CIM default again
(`enabled: false`, its own `earliest_time`). Existing summaries stop being maintained and are
removed by Splunk after the window; no index is touched. Re-running `apply` **without**
`--accelerate` no longer turns acceleration off — it never wrote it.

---

## Stage 4 — one `collect` summary per index (~1 min, <1 MB)

**What it does:** enables the three saved searches installed in stage 1, one per tuned index,
each writing per-entity first/last seen to the (currently empty) `summary` index:

```spl
index=<index>_v2 sourcetype="linux_audit"
| stats count dc(host) as hosts min(_time) as first_seen max(_time) as last_seen by acct
| addinfo
| collect index=summary marker="hunt_entities_index=<index>, hunt_source=portal5_hunt_setup"
```

`marker` is a comma+space-separated key=value string (that is the only form Splunk parses into
fields), and `addinfo` supplies the fields `collect` wants for a manual/backfill run.

**Cost:** the summary search reads only `linux_audit` (19–25 k events per family) — **<10 s per
index** — against the doc's "one scan per day" budget.

**Command:**

```bash
uv run python -m scripts.lab.splunk_setup summary --run-now
```

**Verification:**

```spl
index=summary hunt_entities_index=hb_ait_santos | stats count | head 1
```
→ a non-zero count (the marker is parsed at search time, so use `search`, **not** `tstats` — a
`tstats by hunt_entities_index` returning nothing would be the silent-zero trap this whole setup
exists to remove). Then `index=summary hunt_entities_index=hb_ait_santos | head 1 | fields *`
→ fields `acct`, `count`, `hosts`, `first_seen`, `last_seen`.

**Rollback:** disable the searches (`rollback --index santos` prints the call); optionally
`index=summary hunt_entities_index=<index> | delete` (needs the `can_delete` role).

---

## Stage 5 — the full verification pass

```bash
uv run python -m scripts.lab.splunk_setup verify --index santos --accelerate | tee coding_task/scratch/splunk_setup/verify.json
```

Run it once per tuned index. Each pass runs the six `cim_*_indexes` parser expansions, the six
`acceleration:<Model>` model-endpoint probes (`--accelerate`), the acceleration window and
summary-completeness checks, the three per-index `summary` rows, the chosen index's
`entity_indexed:<index>` (`by acct`), `vhost_indexed:<index>` (`by vhost`),
`service_log_absent`, `user_clean` (`by user | where length(user) > 64`) and
`auid_indexed` probes, its events / sourcetypes / accelerated-model probes, and the three
control probes. It prints one JSON row per
check — `{"name", "ok", "detail"}`, with the logs on stderr — and **fails on a probe that returned
fewer rows than it declares** (or, for an absence probe, more), not only on a failed job. A check
that raises is one `"ok": false`
row; it never aborts the pass. What "worked" looks like, in one place:

| check | expected | what a failure means |
|---|---|---|
| `cim_macro:cim_<Model>_indexes` ×6 | the expansion carries all three families (`index=hb_*`, `index=botsv*`, `index=est_*`) | the definition is not what the parser resolves — re-run `cim`, and check the app's own `default/macros.conf` (the app copy wins: §1) |
| `acceleration:<Model>` ×6 (`--accelerate`) | the model endpoint reports `enabled` over `-10y` | the row is not in Splunk_SA_CIM's local conf — re-run `apply --accelerate`; a row in the hunt app reports `enabled: False` |
| `acceleration_window` | all six models at `-10y` | `datamodels.conf` did not land — re-run `apply --accelerate` |
| `summaries_complete` | six `DM_Splunk_SA_CIM_<Model>` ids, `summary.complete = 1` | the build has not finished (or never started) — `/services/admin/summarization`; a `summary.last_error` names the cause |
| `summary_index:<index>` ×3 | >0 rows for `hunt_entities_index=<index>` | a `collect` search never ran — `summary --run-now` |
| `eventcount index=<i>_v2` | = the table's kept count | a file failed to ship — `--resume` |
| `tstats … by sourcetype` on `_v2` | ≤16 rows, no date-in-filename names | mapping missed a class |
| `entity_indexed:<i>_v2` (`tstats … by acct`) | >0 rows | the transform did not write meta (`WRITE_META` missing) or the index predates the fix — rebuild the index, a restart cannot repair it |
| `vhost_indexed:<i>_v2` (`tstats … by vhost`) | >0 rows | the vhost was left in `c_ip` or the index predates the vhost transform — drop and re-ship it |
| `service_log_absent` (`tstats … source="*system.service.log" …`) | 0 rows | a shipper copy or journal export was shipped — the index predates the routing change; drop and re-ship it |
| `user_clean` (`tstats … sourcetype=linux_secure by user \| where length(user) > 64`) | 0 rows | the index-time `user` regex swallowed the record (a JSON line, or an index built before the JSON-safe class) — rebuild the index |
| `auid_indexed` (`tstats … sourcetype=linux_audit by auid`) | >0 rows | `auid` never reached the tsidx — the index predates the transform; rebuild it |
| `tstats summariesonly=true from datamodel=Authentication` | >0 rows, scan 0 | tags or acceleration missing |
| `tstats … index=botsv2 sourcetype="WinEventLog" by host` | 0 rows | the control was normalised — stop |
| `tstats … index=botsv2 sourcetype="wineventlog:security" by host` | >0 rows | the two-name split changed — stop |
| `tstats … from datamodel=Authentication` (`summariesonly=false`) over 2017-08..2018-10 | 0 rows, scan 0 | the allowlist lets the control into CIM — stop |

Then re-measure the four rows of the realism doc's §3 table on a `_v2` index and record the
before/after in that document — the numbers there are what the next slice (S1 Tier B) is
accepted against.

---

## 6. What is measured and what is estimated

| number | status |
|---|---|
| events in / kept / dropped per index; file counts | **measured** from the three ingest receipts |
| the sourcetype → data-type mapping (227 names → 15 data types) | **measured** against those receipts; every name classified, none unmapped; 14 are shipped (`stats.log` dropped, `metricbeat:system` opt-in) |
| digest parity with `digests.jsonl` | **checked** on one real file per corpus (3 of 3 match) |
| ship duration | **estimated** from each corpus's own measured ingest rate |
| `_v2` disk use | **estimate** (104 B/event proxy, +40–100 % extraction) until `dbinspect` after stage 2 |
| acceleration build time | **estimate** from the doc's measured scan rates; `cron */10` adds up to 10 min of waiting |
| summary size | **assumption** (doc's 5–15 %); replaced by `summary.size` after stage 3 |
| macro precedence over the CIM defaults | **measured live 2026-12-16** — the app copy **wins**: the 2026-11-21 "loses" reading was wrong (an older install's app copy was still scoping every model and silently excluded `est_*` until the six app macros were overridden over REST), so the app render ships the same `cim_*_indexes` definitions stage 1/3 write into Splunk_SA_CIM's local conf, and `verify` asserts the parser expansion |
| acceleration precedence over the CIM defaults | **measured live 2026-11-21** — the four keys in `portal5_hunt_setup/default/datamodels.conf` left the model endpoint at `enabled: False` / `-1y`; the same keys in Splunk_SA_CIM's local conf report `enabled: True` / `-10y`, so stage 3 writes them there and `verify --accelerate` asserts the endpoint |
| that an index-time field reaches the tsidx | **measured live 2026-11-21** by the orchestrator — without `WRITE_META` the `santos_v2` `tstats … by acct` answered 0 rows; with it, one HEC probe event answered `by acct exe`. Not yet re-measured on a full re-shipped index |
| that the live Splunk accepts this conf | **unproven** — no stage was run |
| that a JSON shipper copy corrupts `user` under `\S+`, and not under `[A-Za-z0-9_.@-]+` | **measured offline** on the corpora bytes (2026-11-21): 1,090 of 2,227 captures on santos and 1,075 of 2,230 on russell exceed 64 bytes under the old class, 0 under the new; no live index has been rebuilt with it yet |
| the `auid` capture | **measured offline** on the corpora bytes: `(?:^|\s)auid=(\d+)` matches every `linux_audit` line (25,090 kyoushi / 24,034 santos / 18,692 russell, 5–6 distinct ids); `\bauid` returns the `old-auid=` value instead |

## 7. Promotion (after stage 5 passes)

Only after `verify` is clean: point the hunt's `--index` at `<index>_v2` for the families and
re-run S1 Tier A/B. Then, and only then, consider mirroring the setup onto `botsv2` (which needs a
from-raw reindex that does not exist on disk — i.e. it needs the BOTS archive re-ingested, not
this script). The original indexes stay as they are until a `_v2` index has produced a scored run.
