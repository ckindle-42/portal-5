# Security analyst synthesis — 2026-12-13

**Status:** research. No product code changed. The Set-2 numbers in the lane brief are the brief's measurements; this lane did not re-run them. Mechanisms below were read from this HEAD and from `lane/sec-judgement-isolation-20261211` at `6a13d66ec` (`scripts/trials/sec_judgement_isolation.py`). That file is not in this HEAD.

**Disposition of the 2026-12-11 architecture** (`docs/research/DECISION_SECURITY_ARCHITECTURE_20261211.md`):

| Piece | This document |
|---|---|
| Deterministic retrieval, typed zeros, one judgement call, no free-form SPL | **Keep** |
| Single verdict `malicious\|benign\|insufficient`, and any gate that rewrites it | **Replace** with two axes plus code predicates |
| ≤3 model ask turns as the way to recover depth (§0.6, §2.2) | **Remove** from this path. Arm-3's menu cannot ask the question Set 2 missed |
| `benign` requires confirmed CIM coverage of three models | **Remove** |
| Wire `hunt/` (`identity`, `baselines`, `graph`, `episodes`) into the pack because it exists (§2.5) | **Do not.** Identity is reused as a string fold. The rest is the wrong job or the wrong statistic |
| `playbooks.py` / `loop.py` as the investigator program | **Remove** from this path |

## 0. What actually failed, and which code did it

Two stacks exist. Set 2 was graded by the trial harness, not by `casefile.investigate`.

The trial prompt still demands one of three labels and tells the model to abstain when the rows do not decide (`6a13d66ec` `sec_judgement_isolation.py:3136-3141`). `--symmetric-bar` adds `evidence_kind` of `attempt|effect|context` (`:3123-3134`). The gate then does this (`:3951-3978`):

- `malicious` with no lead citation becomes `insufficient` / `no_lead_evidence`.
- With the bar on, `malicious` and an empty effect-row set becomes `insufficient` / `malicious_without_effect`.
- `benign` becomes `insufficient` if any of these hold: no lead citation, no activity citation, a failed lead question, an omitted ledger question, or any other open ledger question (`benign_with_omitted_questions`, `benign_with_open_questions`).

"Effect" is the model's own label, accepted when the citation hits a lead row (`_fact_evidence_kinds`, `:3924-3947`). The gate does not read the row. A WMI consumer create or a decoded `cat /etc/shadow` dies when the model marks the fact `attempt`. A weak row survives when the model marks it `effect`. That is the symmetric bar. It is not an evidence check.

The benign veto is the coverage gate. Every ledger question must be `resolved`, or `unavailable` with `unavailable_valid`, or benign is rewritten (`:3996-4005`, `:3973-3974`). `omitted` / `fit_cut` and `member_cap` are open questions. A correct benign call on a pack that still has an unread sourcetype cannot stand. The product has the same class of veto, on a different object: `_benign_gate` refuses benign unless CIM coverage of `Endpoint.Processes`, `Authentication`, and `Network_Traffic` is `ok` or `partial`, untruncated, and non-empty (`portal/modules/security/core/casefile/engine.py:19`, `:168-227`). A Linux index with no such summaries cannot be called benign no matter what the rows say.

The product reader is the same single enum (`portal/modules/security/core/casefile/reader.py:122-157`). `_report` then collapses every decision failure to `insufficient` (`engine.py:329-343`). Phase 1 allows at most three menu follow-ups and forbids pivots (`engine.py:243-261`, `:279`). `investigate` never calls `scope_case` (`engine.py:389-417`).

So the brief's three-way split is real, and it is not one bug:

1. Gates rewrite a correct label. Verified in both gates above. The 7/9 and 2/3 counts are the brief's, not re-counted here.
2. One host label forces abstention after a correct description, because both prompts say to abstain when compromise is not proved (`reader.py:178-181`; trial `:3141`). Whether four specific Arm-1 packs contained the deciding row was not re-read here.
3. The pack never holds the deciding cell. That is §3. No schema change fixes a missing column.

## 1. Multi-axis contract

**Change** the output. One judgement call returns four fields. Code does not collapse them into a host verdict.

```text
activity_assessment:     malicious_activity | suspicious_activity | benign_activity | insufficient_evidence
compromise_assessment:   confirmed | likely | attempted_or_unconfirmed | none | insufficient
indicators_and_techniques: [{value, kind, technique_id|null, source_row_id, derived: bool}]
scope_and_pivots:        [{entity, relation, status: read|partial|unread, row_ids|gap}]
```

Drop explanation weights. `SUPPORT_THRESHOLD = 0.8` (`engine.py:18`, `:92-98`) is mass the model assigns to itself. It is not a measurement.

### What code may change, and what it may not

Code may:

- Reject an indicator or a technique whose `value` is not a substring of the cited cell, or of a derived cell whose `parent_row_id` is that cell.
- Downgrade `confirmed` to `attempted_or_unconfirmed` when the effect predicate below is false.
- Set `compromise_assessment` to `insufficient` when `activity_assessment` is `insufficient_evidence`. The model cannot confirm a host from rows that do not show an action.
- Attach open ledger questions as `scope_and_pivots` entries with `status: unread`.

Code may not:

- Rewrite `malicious_activity` or `benign_activity` because a question is open, a CIM model is empty, or no fact was labeled `effect`.
- Rewrite `attempted_or_unconfirmed` into `insufficient`. That pair is a closed answer: the action is in the rows, the outcome is not.
- Treat the model's string `effect` as the predicate.

### Effect predicate (the only compromise upgrade)

`confirmed` requires a cited lead row, or a derived row plus its parent, where one of these is true of the cells, not of the prose:

- an authentication or API result field is an explicit success, and the same row names the new or used principal (account created, key created, logon type interactive/network with a success code);
- a process-create row's image or command is the action (including a derived decoding of that command);
- a persistence object is created (scheduled task, service, WMI consumer/binding, registry run key), not merely queried;
- a file write or a credential-file read is the command that ran, not a string that appears in a signature or a document.

Anything else that is `malicious_activity` or `suspicious_activity` stays `attempted_or_unconfirmed` or, with a second independent lead row of a different sourcetype naming the same action, `likely`. `none` is allowed only beside `benign_activity`.

### Activity rules that keep dual-use from becoming a host compromise

| Cited cell | Activity | Compromise |
|---|---|---|
| Sourcetype or event count only | `insufficient_evidence` | `insufficient` |
| Dual-use binary present, no command and no parent (installed product, `schtasks` with no action) | `suspicious_activity` | `attempted_or_unconfirmed` |
| Script or LOLBAS name only (`lolbas_test.ps1`) | `suspicious_activity` | `attempted_or_unconfirmed` |
| Process-create whose image path is a renamed system binary outside its system directory (T1036) | `malicious_activity` | `confirmed` if that row is a process-create, else `attempted_or_unconfirmed` |
| WMI `root\subscription` consumer or filter created | `malicious_activity` | `confirmed` on a create/bind event, else `attempted_or_unconfirmed` |
| Hex or base64 command that decodes to a credential read (`cat /etc/shadow`) on a process or shell row | `malicious_activity` | `confirmed` |
| Same string inside a detection signature or a file that was not executed | `suspicious_activity` at most | not `confirmed` |
| Cloud `CreateUser` / `CreateAccessKey` with a success result | `malicious_activity` | `confirmed` |
| Same API name with an access-denied result | `malicious_activity` | `attempted_or_unconfirmed` |
| SQL or IMDS payload in a request | `malicious_activity` | `confirmed` only if a later cited row shows the metadata credential used or the query result leaving; otherwise `attempted_or_unconfirmed` |
| Positive ordinary rows that explain the concerning rows (same product, same peers) | `benign_activity` | `none` |
| No such rows; silence, `NO_ROWS`, or an open question | not `benign_activity` | not `none` |

`suspicious_activity` on a sealed benign case is over-suspicion. Report it separately. It is not a false `malicious`, and it is not cured by abstaining.

### Where this still fails or inflates false positives

- A keyword list for "harmful on its face" will call every `certutil` and every `powershell` malicious. The table above is the list. A new pattern is a new row in that table, frozen before a graded run, not a prompt sentence.
- `likely` is the soft spot. Two sourcetypes saying the same ambiguous thing (a scanner and a flow count) must not qualify. The second row has to name the same action, not the same host.
- Derived text is only as good as the decoder. A hostile log line can contain a base64 blob that decodes to an attack string the host never ran. The predicate requires the parent to be a process, shell, or script-execution row. A blob in a proxy URL is `suspicious_activity`.
- Scope on `suspicious_activity` indicators will reintroduce the measured failure: a task name and a system path each pulled in uncompromised hosts (`DECISION_SECURITY_ARCHITECTURE_20261211.md:232`, `:366-371`). Indicators enter `scope_and_pivots` only when code has counted the value's distinct hosts in the window. The cardinality bar is frozen by the orchestrator before the run. This document does not pick the number. An indicator above the bar is recorded as `unread` with reason `estate_common` and is not swept.
- The sealed set is a host label (`docs/research/SEC_EVAL_SET_20261212.md`: compromised / benign / benign-noisy). Scoring this contract against that label recreates the abstention. Acceptance needs a sealed activity label and a sealed compromise label per case. Until those exist, a run can show that the gates no longer rewrite the model; it cannot show that the axes are right.

### Acceptance, per case, four booleans

No collapsed "right/25". Report the four rates and the activity × compromise table.

- **Activity** passes only on an exact match to the sealed activity label.
- **Compromise** passes only on an exact match to the sealed compromise label.
- **Indicators** pass when every required `(kind, value)` is present with a `source_row_id` that exists in the pack, the value occurs in that cell or its derived child, and no forbidden value is present. A technique id with no source row fails the case.
- **Pivots** pass when every required entity is listed as `read`, `partial`, or `unread` with a named gap, and no entity was added from an indicator over the frozen cardinality bar.

Hard false positives, separate from over-suspicion: `malicious_activity` where the seal says `benign_activity`; `confirmed` or `likely` where the seal says `none`.

A case the old grader called a miss is a pass when the seal says `malicious_activity` + `attempted_or_unconfirmed` and the receipt says that. A case the old grader called a hit is a fail when the seal says `confirmed` and the receipt stopped at `attempted_or_unconfirmed` without the predicate.

## 2. Audit

Blunt. "It runs in production" is not a reason to reuse it for this pack.

### `portal/modules/security/core/hunt/identity.py` — REUSE, narrowly

`host_identity` (`:8-9`) keeps alphanumerics and casefolds. `build_host_aliases` (`:31-46`) groups spellings that fold to the same key and picks the highest-count display. `host_filter` (`:64-69`) ORs those spellings into SPL.

It does not merge a short name with its FQDN. `wrk-btun` folds to `wrkbtun`; `wrk-btun.frothly.local` folds to `wrkbtunfrothlylocal`. The decision's "identity-collapsed" requirement is not this function. `engine._same_lead` (`engine.py:22-30`) does fold on the first DNS label, and only to refuse a pivot; `a.example` and `a.other` match. Do not promote that rule into attribution.

Reuse the fold for punctuation and case on grid keys. Do not use it to bind an IP, a sensor host, or an account. The trial's binder is a different mistake: `_lead_kind` (`6a13d66ec:917-922`) treats any dotted string as a domain and anything else as a host.

### `baselines.py` — ADAPT one function, do not call the rest from the pack

`peer_proportion` (`:124-132`) is the fraction of other hosts whose count is strictly lower. That is loudness. A C2 address with 1,124 events looks ordinary or hot, which is the opposite of the rarity the venus pack needed. `cycle_lag` / `phase_burst` (`:61-72`, `:150-158`) need a dense hourly episode and return `None` when the primary episode is wider than `CYCLE_HOURS` (65,536, `:15`, `:111-113`). Useful for an estate volume cycle. Useless as a destination rarity.

`counts_by_hour` (`:205-212`) already maps `(entity, hour)` to `{host: count}`. The rarity signal is the size of that host set across the window, computed from a bounded `tstats`, not from `peer_proportion`. Adapt that reduction. Leave the FFT cycle code on the hunt.

### `graph.py` — ADAPT the record shape, DISCARD the raw builder as pack enrichment

`values` (`:33-35`) splits `_raw` on Splunk major breakers (`:23-29`, citing the 9.4 segmenters spec). A dotted IPv4 survives as one token, because `.` is not a breaker. `notables` (`:561-568`) then drops every `first_seen` deviation. The hour an address first appears is the hour a new C2 is visible, and it is excluded. `peer` on a `Notable` (`:536`) is the max `peer_volume` among deviations that have history, which is again loudness (`_peer_share`, `:289-297`).

`_record_event` (`:149-172`) builds nodes from raw text, 64 values and 512 edges per event. Running that over the rows that already buried `45.77.65.211` in tens of thousands of tokens repeats the noise. Do not put this graph in the judge prompt.

The record worth keeping is smaller than the file: for a value, distinct hosts, first hour, and whether any edge is new. Compute it from the aggregate grid in §3(d). Do not import `build` or `notables`.

### `episodes.py` — DISCARD for this job

`accumulate` (`:152-161`) groups seed observations into host runs and unions hosts that share a `key=value` in one hour. `to_lead` (`:231-246`) emits the strongest seed's host as the lead. That is estate discovery. Set 2 already has a lead. Promoting the busiest host in a shared episode is how a domain controller becomes the story. The file issues no searches (`:1-2`), which is why it looks reusable, and it still depends on `Observation` rows this pack does not have.

### `observations.py` — DISCARD as a pack dependency

`observe` (`:1361-1385`) runs full-index structural and value grids through `HuntExecutor`. The builder root-cause already measured unbound peer expansion as the cost (`docs/research/SEC_BUILDER_ROOT_CAUSE_20261212.md:59-61`). Calling `observe` to decorate one lead reopens that. `_score_series` (`:511-568`) scores novelty and burst-z per host-hour of a count series. It does not score "few hosts touch this address".

Keep the hunt product. Do not import it from the analyst pack.

### `playbooks.py` — DISCARD for the analyst

`load_playbook` / `validate_playbook` (`:21-86`) require `scope.targets`, lab-action budgets, and non-empty `stop_conditions`. `resolve_phases` (`:89-120`) returns only phases whose `depends_on` is empty, and the caller is told to loop. The string condition parser treats `and` and `or` the same (`:130`) and only matches `\w+` (`:132-136`), so a path, an IP, or a dotted field never matches. The only runtime caller is `loop.py`, which is a perceive-decide-act lab loop (`portal/modules/security/core/loop.py:1-10`, `:362-377`). The YAML on disk is pentest and firmware assessment (`playbooks/security/`), not a detection recipe.

Arm-3 failed closed for a simpler reason than a bad playbook. `cmd_ask` accepts at most three requests, each a `(sourcetype_class, key)` already in the pack catalog and an aggregate in `{methods, filenames, methods_filenames, timing}` (`6a13d66ec:50-51`, `:3210-3242`). Decode, an omitted sourcetype, and an event sample of a party are not in that menu. A second model turn cannot return a row the menu refuses to fetch. 0/5 resolved is what that menu does. This lane did not re-read the five receipts.

### `casefile/`

| File | Verdict | Why |
|---|---|---|
| `evidence.py` | **ADAPT** the pack and the prior-window aggregate. **DISCARD** CIM-as-the-evidence and the coverage rewrite | `EvidencePack.add` keeps status, truncation, and row ids (`:226-250`). `DISPLAY_LIMIT` 20, `ROW_LIMIT` 100, `PACK_CELL_LIMIT` 2000 (`:24-26`) still drop a long command. `coverage` (`:601-631`) writes `coverage[key]` only at `:630`, and the keys of `MODEL_ROOTS` are unique, so the branches at `:614-623` that read `coverage.get(key)` never run. `_escu_context` (`:420-477`) loads a local YAML description and does not search; keep it as untrusted context. `hunt` (`:1716-1766`) ranks CIM first-seen and sets `automatic_investigation.performed` false. Network grouping is `All_Traffic.dest` (`:1448-1450`), which is the sensor miss already measured. |
| `reader.py` | **ADAPT** citation checking. **DISCARD** the verdict enum and the second model | `WORKSPACE = "security-investigator"` (`:22`). `ground_claims` (`:519-575`) posts every claim to Ollama `bespoke-minicheck` (`config/security/hunt.yaml:9-11`, threshold 0.5) and on any exception falls back to literal markers (`:542-548`). That is a second seat the 2026-12-11 decision already refused, and the fallback drops claims for numbers and punctuation. Keep "the value must occur in the cited cell". Drop the scorer. |
| `engine.py` | **ADAPT** the gate into the predicates in §1. **DISCARD** the collapse and the follow-up loop | `_decision_failures` (`:114-133`) and `_benign_gate` (`:190-240`) are the product form of the trial veto. `_report` (`:337-343`) maps any failure to `insufficient`. `_follow_up_read` (`:265-296`) is Arm-3's ancestor: three menu calls, then another read. |
| `scope.py` | **ADAPT** extraction. **DISCARD** the entrance condition | `_indicators_from_case` (`:423-463`) already pulls ip, domain, host, registry, task, account, hash, command, and path from cited malicious rows, and it refuses to run unless the investigation verdict is `malicious`, the citation gate passed, and MiniCheck ran (`:427-433`). A suspicious address never becomes a pivot. There is no host-cardinality filter. `scope_case` (`:898-911`) is a real bounded sweep and is unreachable from `investigate`. |
| `cli.py` | **ADAPT** only the printed fields | It calls `investigate`, `hunt`, and `scope_case` (`:12-14`). No judgement logic worth a second opinion. |
| `__init__.py`, `__main__.py` | **Leave** | Re-exports and a module entry. Nothing to reuse and nothing to delete in this lane. |

`security-investigator` is `Qwen4-35B-A3B-oQ4e-mtp` at temperature 1.0, top_p 0.95, top_k 20, `reasoning_effort: high`, context 262,144 (`config/portal.yaml:2997-3012`). `--card-sampling` on the trial only omits the temperature-0 override (`6a13d66ec:3321-3331`, `:4199-4201`). Sampling did not choose the columns. Do not spend the next lane on it.

## 3. Four pack fixes

All four are properties of the trial builder at `6a13d66ec`. The product casefile has the older form of the same holes (CIM sections, no party sample, no decoder). Fix the builder. Do not add a model turn to compensate.

### (a) Linux / AIT `other_activity`

`_source_family` (`:875-902`) sends a sourcetype to `other` when its name contains none of `collectd`, `osquery`, `ps`, `windows`, `wineventlog`, `auditd`, `syslog`, `secure`, `sshd`, `sudo`, `auth`. AIT sources with names outside that list never reach `linux_auth` or `linux_ps`.

For `other`, `_host_activity_specs` (`:2245-2260`):

- sorts members by ascending count (`_ordered_members`, `:1115-1116`), keeps `OTHER_CENSUS_MEMBERS` (4, `:122`), and registers the tail as `omitted` / `member_cap` (`:2156-2163`) without a search;
- calls `_single_activity_spec`, which registers `unavailable` / `no_activity_fields` with `unavailable_valid=True` when the field census returned rows and `_activity_role` recognized none (`:2193-2211`).

`_activity_role` (`:81-137`) matches command, path, share, IP, user, URL, process, and a few body fields. It does not match `exe`, `comm`, `proctitle`, `syscall`, or `a0`. Those are the columns an audit event uses. The question is then closed as legitimately empty, and the benign gate treats a valid unavailable as resolved (`:3999-4002`). The event was never read. `member_cap` is not a token decision: the brief's packs were a few thousand tokens, and the tail was dropped at four names.

`other_summary` is `stats count by sourcetype` (`:1087-1089`). `fit_cut` (`:1348-1350`, `:1364-1366`) means a produced row was absent after `_bounded_build_rows`. That function keeps every row only when the token count is within 12,000 and the row count is within 150 (`:34-36`, `:816-828`). Above 150 rows it fills from `_read_fair_order`, and `_pack_tier` ranks non-lead context last (`:794-801`). A short prompt can still drop `other_summary` because the row cap filled with higher tiers. `_fit_row_prefix` is invoked twice on the same inputs (`:830-831`); the second call does not change the result.

**Fix.** One sample per census member, rarest first, stopping when the next sample would pass 12,000 tokens or 150 rows, not at four names. If `_activity_role` returns nothing and the census listed fields, `by` the top fields by `distinct_count` (the field census already returns `field`, `count`, `distinct_count`, `:1104-1111`). Do not register `no_activity_fields` as `unavailable_valid` when the census saw fields. Keep `other_summary` only as a denominator row, tiered with the sample so a count cannot evict the sample and a sample cannot be deleted while the prompt is under the ceiling.

### (b) `party_activity` when the lead is not an indexed host

`_lead_kind` plus `host_indexed` choose the branch (`:917-922`, `_lead_reads` `:2109-2127`). A host that is not indexed, and every address or domain, gets `party_activity` = `_address_activity_spl`: a raw term and `stats count by sourcetype` (`:1244-1248`). No event text, no command, no message. Phase two then tries `party_st_activity` per sourcetype (`:2284-2316`), which again returns nothing when the role list misses, and records `no_activity_fields`. Four sourcetype counts and a timing row are the whole lead. That is the `s2_06` shape (`host_indexed` false, a few hundred tokens, no payload).

**Fix.** When `host_indexed` is false, do not run host-scoped family reads (the builder already skips them). Replace `_address_activity_spl` as the sample. Keep it as the denominator. The sample is `head` of distinct values of the census fields, with `_raw` omitted, for the sourcetypes in the denominator, rarest first, under the same 12,000 / 150 ceiling. One extra search per sourcetype that has a field, zero when the census is empty. An empty census stays `unavailable` and the activity axis stays `insufficient_evidence`. It does not become benign.

### (c) Decode in code, before the model

Neither stack decodes a command. The trial imports `base64` to load a tokenizer (`6a13d66ec:7`, `:474`). The product's only derived rows are network first-seen aggregates (`evidence.py:819-829`). The 2026-12-11 decision already required derived rows because in-weights decode is lossy (`DECISION_SECURITY_ARCHITECTURE_20261211.md:205`, `:235-239`). It was not built.

PowerShell `-EncodedCommand` is base64 of a UTF-16LE string ([about_PowerShell.exe](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_powershell_exe), parameter `-EncodedCommand`, retrieved 2026-12-13). Hex-encoded argv is the same class of transform.

**Fix.** After the activity sample is projected, and only on lead cells, run one decoder:

- a PowerShell `-enc` / `-EncodedCommand` argument, base64, UTF-16LE;
- a standalone base64 token long enough to be a command, tried as UTF-8 and then UTF-16LE, kept only if the result is mostly printable;
- an even-length hex token, kept only if the result is printable text.

Emit a derived row `{parent_row_id, encoding, decoded_text, derived: true}` capped at 500 characters, with the parent id. Do not search the decoded text. A citation of the derived row checks equality against a fresh decode of the parent cell, not against the model's paraphrase. The effect predicate in §1 then sees `cat /etc/shadow` as a cell. The symmetric bar's `evidence_kind` string is not consulted.

Cap: at most one derived row per parent cell, first successful decoder. A failed decode is absence of a derived row, not a `NO_ROWS` question.

### (d) Rarity before the prompt, not a graph of the raw pack

The venus failure mode is a high-count address with no host cardinality and no co-occurrence, sitting in a raw dump. `peer_proportion` and `notables` do not compute that, and they drop the first-seen hour (§2).

**Fix.** One `tstats` (or one `stats`) over the case window, on the indexed or extracted destination field the census already showed, `count` and `dc(host)` by that value, `head` the values with the smallest host cardinality and then the highest count. Attach three numbers to each lead network row that names a destination: `estate_hosts`, `first_hour` against the prior 7 days (the casefile hunt already has the prior-window shape, `evidence.py:1445-1446`), and `lead_count`. Sort those rows ahead of raw repeats. Do not attach a graph, a neighbour list, or a z-score. If the destination field is not extracted, the typed-zero control already in `evidence_splunk.py` stands; do not fall back to raw-segment `graph.values` over the pack.

A value seen on one host is the row the model sees first. A value seen on most hosts is eligible for `estate_common` and is not a pivot (§1).

## 4. Planning without a loop

**Remove** ask turns and **remove** `loop.py` from this path. The depth Set 2 lacked is a column, a sample, and a decode. Those are builder steps. A model that can only request `methods` or `timing` for a key already in the pack cannot request them.

The practical combination:

1. **Deterministic recipe, not a playbook file.** A table in the builder, keyed by facts the census already computed: `host_indexed`, family, whether any activity field was recognized, whether any cell matched a decoder. Each row is one sample shape from §3. No `depends_on`, no re-entry, no `resolve_phases`. Alert context stays `_escu_context`: a description block marked untrusted (`reader.py:192`). It cannot satisfy the effect predicate and it cannot satisfy an indicator.
2. **One judgement call** on `security-investigator` (Qwen4-35B), temperature 0 for any graded arm. Card sampling stays an ungraded comparison. The schema is §1. The call does not return follow-ups.
3. **One optional re-read, not a search.** Only when activity is `malicious_activity` or `suspicious_activity`, compromise is `insufficient` or `attempted_or_unconfirmed`, and the pack contains a derived row. The second call sees the derived rows and their parents, nothing else. `hunt-reasoning` is `gemma4:26b-a4b-it-qat-ctx8k-hunt` at temperature 0 with an 8,192 context (`config/portal.yaml:3014-3031`). The Foundation-Sec seat is `Q8_0-ctx8k`, also 8,192 (`config/portal.yaml:2411-2417`). Neither can hold the pack. Both can read a handful of derived lines. The re-read may confirm the activity label. It may not set `confirmed`; only the predicate can. If the predicate is false, the re-read is skipped and the first call stands.

No third call. If the axes disagree with the predicate, the predicate wins and the disagreement is a field on the receipt, not a reason to ask the model again.

## 5. What the orchestrator can check

This lane did not run Splunk or a model. A live check is a fresh Set-2 directory, frozen labels that include both axes, temperature 0, the four builder changes, and no ask command.

What would show the diagnosis was wrong:

- a Set-2 pack whose `other_activity` question is `evidence_present` and whose cells contain `exe` or `proctitle` under the current role list;
- a `host_indexed: false` pack whose `party_activity` rows contain an event payload rather than sourcetype counts;
- a lead cell with `-EncodedCommand` or a hex argv that already has a derived sibling in the current builder;
- an Arm-3 receipt whose accepted ask aggregate was something other than `methods`, `filenames`, `methods_filenames`, or `timing`.

What would show the contract was wrong: a sealed benign case reaching `confirmed` or `likely` after the predicate is applied, or a sealed `malicious_activity` + `attempted_or_unconfirmed` case still recorded as a single `insufficient` because a ledger question was open.
