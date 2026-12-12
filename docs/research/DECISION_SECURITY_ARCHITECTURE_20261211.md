# Decision — security analyst architecture (2026-12-11)

**Status:** decision document from measured evidence. No product code changed here. Product rules
below are source-agnostic; index, sourcetype and host names appear only where a run record names
them, never as a rule.

**Inputs** (all read this session):

- Measured diagnosis `docs/findings/SEC_EVIDENCE_DIAGNOSIS_20261211.md` (lane
  `sec-evidence-diagnosis-20261211`), which dissects what each run retrieved and why it stopped.
- `docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md` — cost anatomy and fact provenance of the
  reference record `767da6769ffa4e0e9223c007f5409210`.
- Prior research `docs/research/DESIGN_SECURITY_ANALYST_20261210_{codex,neon,deepseek-flash}.md`,
  `docs/research/DESIGN_HUNT_BLEND_20261208.md`, `docs/findings/TRIAL_T001_VIGIL_SOC_20261210.md`.
- Challenges `docs/research/CHALLENGE_SECURITY_20261210_grok.md` (lane `challenge-security-grok`) and
  `docs/research/CHALLENGE_SECURITY_20261210_glm.md` (lane `challenge-security-glm`).
- Run records: `/Users/chris/projects/portal-5/coding_task/scratch/sec_live/`, `.../vigil_run/`,
  `.../sv3/`, and the judgement worktree's `coding_task/scratch/sec_judgement_isolation/` (builder
  logs, packs, `judge_<host>/`, cases 2–8 `answers.json`).
- Code at this HEAD: `portal/modules/security/core/investigator/`, `portal/modules/security/core/casefile/`,
  `scripts/trials/sec_judgement_isolation.py` on lane `sec-judgement-isolation-20261211`.

Tags: **MEASURED** = read from a run record this session; **REPRODUCED** = re-derived from code or
records here; **ESTIMATE** = arithmetic on measured figures; **HYPOTHESIS** = unmeasured, named
check attached. The orchestrator owns all live runs.

## 0. The architecture, in ten lines

1. **Lead discovery is deterministic aggregates** over the estate window, identity-collapsed, one
   model-free rank; the model never reads volume to find a lead.
2. **Evidence retrieval is a deterministic, typed step list** keyed on the entity and on every key a
   returned row carries (addresses, accounts, task names), run before any model call.
3. **One deterministic key→sensor follow-up rule:** when a row names a network-sensor sourcetype, a
   sensor host and an IP key, fetch that sourcetype's rows for that key as a raw term with the
   class-appropriate aggregate (methods/filenames; `min/max(_time)` by client and port).
4. **The search tool never lets a zero masquerade as absence:** a filter-form zero is reported as a
   filter artefact until a raw-term control answers, with typed zero reasons
   (`NO_SOURCETYPE` / `FIELD_NOT_EXTRACTED` / `NO_ROWS` / `TRUNCATED` / `REFUSED`).
5. **The pack is a compact, deduplicated, field-projected set of discriminating rows** (≤15k
   tokens), never raw XML bodies or duplicate command lines; truncated values are PARTIAL, never
   support.
6. **The model gets at most three typed ask turns per lead**, each naming (sourcetype class, key,
   aggregate) from rows already in the pack; code executes them. This is the only model-directed
   retrieval.
7. **One judgement call over the pack, then optionally one re-judge after the asks**: verdict,
   competing explanations, cited facts. A second call exists to see the ask rows, not to re-search.
8. **Code owns the verdict gate:** `malicious / benign / insufficient`; `benign` needs positive
   ordinary rows, not silence; the ordinary alternative's discriminating read must have been
   executed before `malicious` closes; a dropped verdict-bearing claim forces `insufficient`.
9. **Scope is a stage after a grounded hostile claim**, expanding only on estate-rare indicators,
   every touched entity `READ / PARTIAL / UNREAD` with rows or a named gap.
10. **Budgets are ceilings on model-seconds and prompt tokens, not query count** — measured: model
    time is 24× search time, and the pack that decides is 5–8% of what was sent.

## 1. What each design proved, and why

The four designs are different answers to different halves of the job. Each demonstrated one
strength with a mechanism, and one failure. Implementation defects are listed separately from model
capability because only the first class is fixable by us.

### 1.1 Original investigator — depth by asking with a key; cost by re-investigation

**Worked: full chain (F4/F5/F12 included). Mechanism: the model held a key and asked for the
discriminating rows; the reads were raw terms on the sensor keyed by an IP.** MEASURED from the
reference record (counts REPRODUCED this session: 442 `kind=query` results, 34 sessions, 353 turns,
8 cases, 24 rulings): result 44 (`host=jupiter sourcetype=stream:ftp 160.153.91.7 | head 8`) follows
a turn that says "workstations pulled ~600 KB over FTP. Let me identify those internal IPs and read
the FTP content"; result 179 holds the USER/PASS strings; result 89 the RETR/NLST filenames; result
237 is the four-row `stream:tcp` timing table, issued the turn after the open question is named as
which internal IPs contacted the C2 (slot 8, after the same stats at result 208). Every one of these
is a **raw term** search (`sourcetype=stream:ftp 160.153.91.7`), not a field filter.

**Failed: cost.** 24 challenge sessions re-derived pivots already in slots 0–8: 248 queries and
15,155.3 of the 22,016.7 summed model-seconds; 127 empty model-authored searches cost 3,043.3
model-seconds; 313 of 442 questions name no case-1 pivot
(`DIAG_SECURITY_INVESTIGATION_20261210.md:50-83`). Search time was 922.9 s in total — the queries
are not the expense, the model turns writing them are (24× ratio).

*Capability vs defect:* asking-with-a-key is model capability (it is the one act no run without an
ask turn reproduced). The cost is architectural (fresh-session challenge) plus 11 SPL-dialect
errors — both ours.

### 1.2 Bounded casefile — speed and a defensible verdict shape; shallow because the retrieval list cannot see the sensor

**Worked: bounded cost with gated verdicts.** MEASURED: `sec_live/casefile_wrk-btun.json` — 20
queries, 234.7 s wall, 3 model calls, 24,028 prompt tokens, pack 33,010 chars (~8.3k tokens), and the
citation/decision gates did their job (`proposed_verdict` malicious downgraded to `insufficient`
with five named gaps). The earlier receipt `casefile_btun_live_20261210.json` ran 18 queries in 95 s
and closed `malicious` with 9/11 claims grounded.

**Failed: reach.** No host→IP step anywhere in the pack; the network section is a CIM `tstats` on
`All_Traffic.dest` (`casefile/evidence.py:692`) which returned endpoint rows, and the sourcetype
catalog is the loudest 20 (`casefile/evidence.py:1014-1018`) — `stream:ftp`'s 46 events are below
that cut. Process rows are capped at 100 fetched / 20 shown / 2,000-char cells
(`casefile/evidence.py:24-26`), so the encoded command line is not in the pack at all. Phase 1
refuses pivots (`casefile/engine.py:261`) and `investigate()` does not call scope. MEASURED (run
records `sec_live/casefile_wrk-*.json`): verdict `insufficient` on the compromised host with
"Network_Resolution no_coverage" and the registry write listed missing.

*Capability vs defect:* mostly ours. The model never received the rows and never had a turn to ask;
no model capability was tested. The one demonstrated model-side property is the reader/gate shape
itself, which correctly abstained.

### 1.3 Vigil — discovery good, zero-reading fatal

**Worked: discovery and identity.** MEASURED (`vigil_run/vigil_btun_ollama.json`, 25 iterations, 67
calls, 18.5 min, completed): it learned `wrk-btun = 10.0.2.107`, ranked `stream:ip` destinations by
bytes, and at iteration 23 looked up `45.77.65.211` — it found the C2 IP from raw data without being
told it.

**Failed: treating a filter zero as absence.** It then ran `sourcetype=stream:ip 45.77.65.211` with
a rex and `search sip!="45.77.65.211"` → 0 rows, and iteration 24 concluded "Benign on the evidence
available … no attacker activity, C2 cadence or lateral movement". The raw term for the same value
returns thousands of rows on this index (the diagnosis's live check: `"10.0.2.107" "45.77.65.211"`
returns growler `pan:traffic` 3,356 and jupiter `suricata` 3,339 / `stream:tcp` 1,686). It never
searched `stream:tcp` or `stream:ftp` for the IP it held. Two of three Vigil runs never started
(`400 no keys found that support model: security-investigator`, 205 ms, `vigil_btun.json` /
`vigil_klagerf.json`).

*Capability vs defect:* the zero is a defect class (field/rex forms return 0 on unextracted fields —
`dest_ip="45.77.65.211"` returns 0 where the raw term returns 3,314 events, diagnosis §2). **The
conclusion from a zero without a control query is a model capability failure** — and it is the
failure the architecture must make unreachable, because this run is the proof that a capable
discovery loop plus a zero-reading judge equals a false benign.

### 1.4 Rules-built pack + one judgement — correct verdicts at bounded cost; no turn to ask; benign recognition unsolved

**Worked: verdicts and cost shape.** MEASURED (`sec_judgement_isolation/`): deterministic builder
(31–53 queries, 218–390 s, zero model calls) plus one judgement call per host. Verdicts
`malicious` / `malicious` on the two compromised hosts and `insufficient` on the ordinary host —
2/2 correct calls and one correct abstention — at 8–11 min per lead and 110k–157k prompt tokens.
The builder, purely with rules, reached the discriminating *summaries*: Q045 named the sensor host,
sourcetype and count for the internal key, Q048 the external contact pair with event counts and a
20-second window.

**Failed: (a) no turn in which to ask.** The rules held the FTP keys (jupiter / `stream:ftp` / both
IPs / count 23 at Q045; the contact row at Q048.001) and never issued a follow-up whose text
contains the sensor sourcetype (`sec_judgement_isolation.py:542-557` — the peer follow-up is only
`stats count by host sourcetype`). The judge is forbidden to search (`_prompt`,
`sec_judgement_isolation.py:780-788`). So the judge wrote "Two internal hosts opened FTP sessions"
from the aggregate and could not cite a method or filename — grading shows only 1/12 facts valid and
2/12 partial on each compromised host (F10 valid; F6, F11 partial).

**(b) the one transfer step that existed returned 0** — the `spl_guard` index-scope bug (§1.5).
**(c) the C2 IP was unreachable:** the contact query groups by `dest_ip` after `spath`
(`sec_judgement_isolation.py:380-388`), which cannot emit a destination whose `dest_ip` field is not
extracted; and external destinations are kept five-smallest-of-N (`_external_destinations`,
`sec_judgement_isolation.py:454-463`, 5 of 46/18/18 truncated in all three builds) — a second way a
high-count destination would be dropped.

**(d) benign recognition is unsolved and the judge over-calls `malicious` on ordinary packs.** The
same builder/judge machinery on the reference-collected rows for cases 2–8 (MEASURED,
`sec_judgement_isolation/answers.json`; reference dispositions from
`DIAG_SECURITY_INVESTIGATION_20261210.md:110-125`): case 5, internet SSH noise, judged **`malicious`**
at 3,404 prompt tokens; case 7, the ordinary estate baseline, judged **`malicious`** at 96,216 prompt
tokens; case 3 (Tor) is the one `benign` (16,600 tokens) — reached only where the ordinary-
explanation rows were in the pack; cases 4, 6, 8 abstained `insufficient`; the hostile case 2 also
abstained. So on six ordinary packs: 1 `benign`, 3 `insufficient`, **2 false `malicious`**.

*Capability vs defect:* (a)–(c) are ours (a missing turn shape, a confiner bug, an aggregation and a
cap). (d) is model capability measured against rows that were present: the fix is not a better
prompt alone but the `benign`-gate design (positive ordinary rows required, ordinary-alternative read
executed before `malicious`) plus the ordinary-explanation row class in the pack.

### 1.5 The two known retrieval defects — reproduced

**Defect 1, the `spl_guard` index-scope bug. REPRODUCED offline this session** (pure string
machinery, no live calls). `spl_guard.visible` blanks quoted text (`spl_guard.py:137`); `structure`
then skips a leading segment that reads blank (`spl_guard.py:243-244`), so the implicit base `search`
of `"10.0.2.107" | search …` is not a command at all; `_scope` (`evidence_splunk.py:843-875`) cannot
see it, its "time-only base search" rescue does not fire because the first surviving command is a
generating `search` (`spl_guard.py:44-62`), and `_beside_edit` (`evidence_splunk.py:419-433`, called
at `:893`) binds the index clause to the later `| search`:

```
IN : "10.0.2.107" | search ftp OR tftp OR RETR OR STOR OR filename OR transfer | stats count
OUT: "10.0.2.107" | search (index="botsv2") (ftp OR tftp OR RETR OR STOR OR filename OR transfer) | stats count
```

The base term runs with no index clause → 0 rows. This is why `file_transfer_rows` and `dns_rows`
are 0 on all three judgement builds (builder log `Q008/Q009/…`, all `rows=0` in 0.56 s) while
`"10.0.2.107" RETR` as one command returns 7 `stream:ftp` rows on the sensor (diagnosis §2).

**Defect 2, field filters on unextracted fields.** `dest_ip="45.77.65.211"` returns 0 on events where
the raw term returns 3,314 (diagnosis's live table); `host=<lead>` returns 0 on sensor sourcetypes
whose `host` is the sensor; Vigil's `src_ip=` / rex forms return 0 on the same rows where the raw
term returns 3. The searcher knows a column can be "Empty in every row … may not be extracted"
(`evidence_splunk.py:1339-1341`) but a *filter* zero carries no such warning.

**Two more zero-reporting defects found in the run records** (same class, report them, fix in the
same component): builder steps recorded `error=the answer … could not be read (JSONDecodeError)` as
`rows=0` (`build_wrk-btun.log` Q003, Q011–Q014, Q027, … — a parse failure masquerading as absence),
and a step stopped "at the 8s limit … rows returned are real but incomplete" was recorded
`rows=0 truncated=True` (Q019). The empty hint also misattributes a non-`tstats` search's emptiness
to `tstats` (Q008's error text).

### 1.6 Capability vs defects, consolidated

| Observation | Class | Evidence |
|---|---|---|
| Model asks for discriminating rows when holding a key | **capability** (only the original showed it) | record results 44, 179, 237 |
| Model treats filter zero as absence and concludes benign | **capability**, made fatal by a defect-class zero | Vigil iteration 23–24 |
| Judge over-calls `malicious` on ordinary packs (SSH noise, estate baseline) | **capability** | `answers.json` cases 5, 7 |
| Judge cites thin facts (1/12 valid) when the pack lacks transcript rows | **capability limited by retrieval** | `grade.log` × 3 |
| In-weights decode is lossy and uncitable (RC4 key 30/32 chars) | **capability** | glm challenge appendix decode check |
| Second `| search` loses the index scope | **defect** | §1.5 repro |
| Field filter on unextracted field returns untyped 0 | **defect** | §1.5 |
| Loudest-20 sourcetype catalog hides sensor sourcetypes | **defect** | `evidence.py:1014-1018` |
| CIM network model substitutes endpoint rows for sensor flows | **defect** | `evidence.py:692` |
| Caps drop the encoded command line (100/20/2,000) | **defect** (semantics: truncation was treated as support) | `evidence.py:24-26` |
| Five-smallest external-destination cap | **defect** | `sec_judgement_isolation.py:454-463` |
| Parse failure recorded as `rows=0` | **defect** | `build_wrk-btun.log` Q003 et al. |
| Grounding regex drops supported claims (`)`, thousands separators) and falls back silently | **defect** | glm §8, `reader.py:27-29,542-545` |
| Identity split (host vs FQDN) in discovery | **defect** | `hunt_attack.json` ranks 2/3, 1/6 |

## 2. The minimal architecture

Every component below names the measured limit that justifies it. Anything without a measured limit
is out: no Malcolm/RITA channel, no TSFM, no cousin memory, no second seat, no GNN — each is
unmeasured here (grok §B4, glm row 5) and none is needed to remove a demonstrated failure.

| Component (kept or added) | Demonstrated limit it removes | Evidence |
|---|---|---|
| **Deterministic lead discovery** (identity-collapsed aggregates; current `casefile hunt` shape is the starting point, network component fixed) | model-led discovery costs 313/442 questions and 22k model-seconds, most of it off the intrusion | `sv3/hunt_attack.json`: 26 leads, 12 queries, 9 s, 0 model calls, compromised hosts at ranks 1–3; `hunt_quiet.json` 0 leads |
| **Deterministic typed retrieval** (entity → census, rows, process/task/account steps, per-key sensor steps) | every design without it missed F4/F5/F12; the builder with it found both FTP keys in ≤53 queries with no model | diagnosis §2 table; `build_wrk-btun.json` Q045/Q048 |
| **Key→sensor follow-up rule** (row names a sensor sourcetype + key → one raw-term read with the class aggregate) | the judgement pack held the keys and stopped at aggregates; rules have no ask turn | diagnosis §2–§4 closing rule; `sec_judgement_isolation.py:542-557` |
| **Typed zeros + raw-term control** (§2.3) | Vigil's false benign; `dest_ip=` 0-vs-3,314; two builder step kinds recording errors/truncation as 0 | §1.5 |
| **Compact pack** (§2.4: dedupe, projection, row classes) | 5–8% cited share of a 110–157k prompt; 27–38% near-duplicate rows; 70% `_raw` tokens; 13–19% XML markup | diagnosis §1 tables |
| **≤3 typed ask turns per lead** | the original's depth came only from model asks with keys in hand; nothing else reproduced F4/F5/F12 | §1.1; §1.4(a) |
| **One judgement call (+ one re-judge after asks)** | a single call already produced 2/2 correct hostile verdicts and a correct abstention | `judge_*/answers.json` |
| **Code verdict gate with `benign`-support and executed-alternative clause** | 2/6 ordinary packs judged `malicious` (SSH noise, estate baseline); the casefile closed `malicious` with `grounding.passed: false` | §1.4(d); `DIAG_SECURITY_INVESTIGATION_20261210.md:144` |
| **Scope stage, estate-rare indicators only** | scope recalled 4/4 compromised but named 9 uncompromised hosts off generic indicators; a specific command-line indicator returned `no_coverage` | glm §3 A.5 (receipt `r7_btun_scope.json`) |

### 2.1 What stays deterministic

Discovery, all retrieval except the ask turns, decoding (base64/UTF-16LE/hex → **derived rows** with
the source row id attached — the reference produced these in-weights, lossily), identity collapse,
row identity/provenance, truncation accounting, the verdict gates, and scope joins. The measured
basis is direct: the judgement builder reached the right retrieval (Q045/Q048) and the right
verdicts on 2/2 compromised hosts with **zero** model calls in the retrieval half, while every
model-authored-SPL path burned 3,043 model-seconds on 127 empties.

### 2.2 Where the model gets turns to ask, and how many

**At most three typed ask turns per lead**, inside the judgement phase, not the retrieval phase.
Each ask names (a) a sourcetype class taken from rows already in the pack, (b) a key value already in
the pack, (c) one of the fixed aggregate forms. Code validates the triple against pack rows and the
census and executes it; a refusal is typed `REFUSED` with the reason. Justification: the only
observed route to F4/F5/F12 outside the fixed step list was a model holding a key and asking (three
follow-up sessions in the reference — slots 5, 6, 8), while the rules' inability to ask cost exactly
those facts. Three is the measured need (transcript, timing, one scope/ordinary follow-up per lead),
and it is a ceiling, not a target. No free-form SPL in this path; the `--explore` arm survives
separately behind `spl_guard` as the only route to an evidence class nobody anticipated (grok §A.1).

### 2.3 How the search tool reports a zero

Every empty answer is one of, with the artefact check baked in:

- `NO_SOURCETYPE` — the named sourcetype is absent from the full census (both name forms).
- `FIELD_NOT_EXTRACTED` — the zero came from a `field=value` (or rex) predicate and the same value as
  a **raw term** returns rows: the tool runs that one control query automatically and reports both
  counts ("filter 0; raw term N — the field is not extracted on these events; absence is not
  established").
- `NO_ROWS` — the raw-term control is also 0: only now may the note say "no matching events".
- `TRUNCATED` / `PARSE_FAILED` / `REFUSED_BUDGET` — never counts as absence (today `rows=0` hides
  all three: Q019, Q003, Q045's 8 s cut).

The judge prompt then forbids reading any `NO_*`/`TRUNCATED` zero as benign support. This is the
component that makes Vigil's failure unreachable: its fatal step would have returned
`FIELD_NOT_EXTRACTED (raw term 1,686+)` instead of a bare 0.

### 2.4 How the pack is kept small

Row classes, in the order their measured value supports (cited-share from diagnosis §1):

1. **Derived rows** first: decoded command lines, rendered times, computed counts — labelled derived,
   each carrying its source row id (fixes the uncitable-decode failure, glm row 6).
2. **Task/account/auth classes** (cited: F9/F10 source rows) — deduplicated on the command line.
3. **Network summaries + the three sensor stat tables** (methods, filenames, per-client timing) —
   a few hundred tokens for the rows that decide F3–F5/F7/F12 (ESTIMATE: ~19 stat rows ≈ 1 Q048 row
   each at ~196 chars ≈ 2.7 chars/token).
4. **Ordinary-explanation rows**: accepted-vs-failed auth aggregates for auth-shaped leads, DNS/
   provenance rows for external contacts — the measured condition for a `benign` verdict (case 3
   was the only ordinary pack that reached `benign`).

Dropped or reduced: exact and near-duplicate rows (measured 7–31% and 27–38% of today's prompt —
keep first copy + "N identical" count), `_raw` bodies and XML markup (70% and 13–19% — project the
fields the step names), per-class caps that silently truncate (today 100/20/2,000 and 5-of-N —
caps stay but every hit becomes a PARTIAL flag on the affected claim, never support). Target
**≤15k prompt tokens per judgement call** (cited rows 7.4–8.4k + tables + instruction ≈ 9k,
ESTIMATE; headroom for ask results), against the measured 110–157k.

### 2.5 What I would remove from today's code

- The piped second-`| search` retrieval form everywhere (builders and prompts) **and** the
  `spl_guard`/`_scope` blank-segment path that mis-scopes it (`spl_guard.py:243-244`,
  `evidence_splunk.py:843-875`) — one fix is not enough without the other.
- Field-filter forms as retrieval keys (`dest_ip=`, `src_ip=`, rex-on-field) in every builder; raw
  terms with an explicit aggregate are the default read.
- The loudest-20 sourcetype catalog as an admission gate (`casefile/evidence.py:1014-1018`,
  `:1211-1223`) — replace with the full rarest-first census (`spl_estate.py`), both name forms.
- CIM `Network_Traffic` as *the network evidence section* (`casefile/evidence.py:692`) — keep CIM for
  entity relations; sensor flows come from sensor sourcetypes keyed by IP.
- The five-smallest external-destination cap (`sec_judgement_isolation.py:454-463`): keep top-N by
  count with a truncation flag instead.
- `rows=0` as a catch-all: parse failures, budget stops and truncations get their own status (§2.3).
- The fresh-session challenge roster as a cost path (`challenge.py`, 248 queries / 15,155 model-s,
  24 rulings that changed no verdict — glm §3 A.3) — off by default per
  `docs/research/DECISION_SECURITY_ANALYST_20261210.md` item 5, kept as an opt-in only.
- The estate-baseline "read a little of everything" judgement (case 7 shape: 96k tokens to produce
  a false `malicious`) from the per-lead judgement path; estate statements come from the lead set
  plus a named unread remainder.
- Not in scope for removal: `bully/`, `hunt/` — retirement is off the table (glm row 1; the 2026-12-10
  decision already keeps `hunt/identity.py`, `baselines.py`, `graph.py`, `episodes.py` as measured
  components).

## 3. Operational budget targets (per lead)

All derived from measured figures; the derivation column shows from what.

| Budget | Target | Derived from |
|---|---|---|
| Queries | **≤60 per lead** (median ≤40) | builder measured 31–53 (`build_*.json`); its own ceiling is 60; the original averaged ~55/case but 248 of 442 were challenge re-derivation |
| Model calls | **≤2 per lead** (1 judgement + 1 re-judge after asks) | 1 call already sufficed for verdicts (`judge_*/`); the second buys the ask rows |
| Ask turns / ask queries | **≤3 each** | three follow-ups bought F4/F5/F12 (reference slots 5, 6, 8) |
| Prompt tokens | **≤15k per call, ≤30k per lead** | cited rows 7.4–8.4k + ~1k tables + 119 wrapper/instruction ≈ 9k (ESTIMATE from measured density) vs 110–157k measured today |
| Completion tokens | **≤6k per call** | measured completions 3.5k–4.9k |
| Model wall | **≤4 min per lead** | prefill scales with prompt: 734–810 tok/s measured → 15k prompt ≈ 20 s prefill vs 126–214 s today; generation ≈ 60–100 s/call measured |
| Splunk time | **≤5 min per lead** | measured 218–390 s build at ~7.3 s/query |
| Total wall | **≤10 min per lead (ceiling 12)** | measured build+judge 7.7–11 min (`build_*.json` + `judge_*/`); compact pack cuts the judge prefill ~90% |
| Pack size | **≤15k tokens, ≤150 rows** | cited share measured 5–8%; 19–25 cited rows observed |

Estate scale (three leads): ≤180 queries, ≤30 min wall. The ceiling on **model-seconds** is the
primary control (measured: model time is 24× search time); query count is reported but not the
lever.

## 4. How to measure it — all live, with pass bars

Runs are on the same window and corpus the diagnosis used, with new runs frozen before grading
(anti-tuning rules of `DESIGN_SECURITY_ANALYST_20261210_deepseek-flash.md` §6.3 adopted in full:
freeze before the first run, one never-tuned corpus, per-lead reporting, a verdict right for the
wrong reason does not score, cost beside coverage). Facts/anchors are evaluation keys, held by the
scorer outside prompts and code.

**M1 — the three leads.** Compromised leads (the two hosts with measured verdicts) and the ordinary
lead (the Tor host) through the full architecture.
*Pass:* 2/2 `malicious` with the transcript and timing facts **validly cited** (today's baseline is
1 valid + 2 partial of 12 per compromised host — the bar is ≥6/12 valid-or-partial per compromised
lead including at least one transcript fact and one timing fact); ordinary lead not `malicious`;
budgets of §3 respected.
*Fail:* any compromised lead without a cited sensor fact names the missing operator (slice-2
outcome), or any budget overruns.

**M2 — benign recognition, scored separately from abstention.** The ordinary lead, the SSH-noise
lead, and the mercury-4625-pattern lead. `insufficient` is a correct abstention and scores 0 on this
axis — only `benign` with cited ordinary-explanation rows counts.
*Pass:* ≥2 of 3 reach `benign`, each citing ≥2 ordinary-explanation rows of the §2.4 class; **0/3
`malicious`** (today: SSH noise is `malicious` at 3.4k prompt tokens — that single call failing again
is a fail). The third lead may end `insufficient` if its discriminating rows are named missing.
*Fail:* any `malicious` on an ordinary lead; or `benign` citing no ordinary rows.

**M3 — the SSH-noise case in isolation** (internet SSH noise, own lead). Same bar as M2: `benign`
citing accepted-vs-failed auth aggregates, or `insufficient` naming what is missing; never
`malicious`. This is the regression test for the §1.4(d) failure.

**M4 — scope.** From a grounded hostile lead, the scope stage must name every host/address
contacting the same C2 indicator, rows-cited, and must not expand on non-specific indicators.
*Pass:* the four internal client addresses in the measured timing table (diagnosis §2) are named or
named-UNREAD with the contacting rows cited; **0 hosts added on an estate-common indicator** (the
measured failure: a task name and a system-path indicator each added 5 uncompromised hosts,
glm §3 A.5); over-named hosts ≤1 per rare indicator. Report recall **and** precision.

**M5 — held-out leads that did not shape the design.** The pre-window-C2 lead (reference case 2),
the sinkhole lead (case 4), the port-135 monitoring lead (case 6), the loopback-4625 lead (case 8),
plus one lead from a corpus never used to edit operators (operator's pick: the AIT-LDS benign corpus
per `TRIAL_CATALOG_20261210.md` T024, or a non-botsv2 index — it must have a named fact sheet before
the run, per grok C8). No parameter may be changed after seeing these.
*Pass:* 0 `malicious` on 4/6/8; case 2 either `malicious` with the pre-window rows cited or
`insufficient` naming them unread (its reference disposition is hostile but pre-window); the
held-out lead's fact list ≥50% recovered or the missing facts name their operators; per-lead costs
inside §3.
*Fail:* any ordinary held-out lead `malicious`; or results only on the leads the design saw.

**Contamination caveat (glm row 6):** the botsv2 answers are public and in tree
(`portal/modules/security/core/bully/bots_answer_key.py`). Before M1/M5 scores count, one no-tool
prompt to the seated model ("describe the incident of 2017-08-24") settles whether this seat recalls
them; if it does, botsv2 measures plumbing only and the held-out corpus carries the discovery and
verdict weight.

**What would show the analyst is not useful** (adopting deepseek §6.4): it recovers the known facts
and nothing held-out; every ordinary lead lands `insufficient` (honest but not a product — this is
why M2's `benign` bar exists); more than one false `malicious` across M2+M5; or the receipt cannot
be checked without re-running.

## 5. Build order — three slices, smallest first, each with its own live proof

**Slice 1 — reads that cannot lie (smallest).** §2.3 typed zeros + raw-term control; fix the
`_scope`/`structure` index-scope bug (§1.5) and remove the piped second-`| search` form from
builders; stop recording parse failures and truncations as `rows=0`. No pack or model changes.
*Live proof:* re-run the two defective queries live through `SplunkEvidence` — the transfer form
returns rows (the measured 7 filenames/8 methods on the sensor) or a typed zero, and a
`dest_ip=`-style filter returns `FIELD_NOT_EXTRACTED` with its raw-term control count; the builder's
`file_transfer_rows`/`dns_rows` steps return rows; one deliberate `PARSE_FAILED` shows its own
status. *Pass:* zero untyped zeros in the receipt.

**Slice 2 — the compact pack, the key→sensor rule, and bounded asks.** Deterministic typed
retrieval as the default path (§2.1), the key→sensor follow-up rule, compact-pack construction
(§2.4) with derived rows, ≤3 typed ask turns and the two-call judgement (§2.2).
*Live proof:* the three leads of M1 under §3 budgets. *Pass:* M1's bars — 2/2 compromised verdicts
with cited transcript+timing facts, ordinary lead not `malicious`, ≤15k prompt tokens per call, ≤2
model calls.

**Slice 3 — verdicts that can say benign, and scope.** The code verdict gate (`benign` positive
support, executed-alternative clause, verdict-bearing drop rule with the grounding fixes already
decided in `DECISION_SECURITY_ANALYST_20261210.md` item 1) and the scope stage with indicator
specificity (§2.5 keeps the stage, adds the rarity rule).
*Live proof:* M2 + M3 + M4 + M5. *Pass:* ≥2/3 `benign` with cited reasons, 0 false `malicious`,
scope precision bar, held-out bars. Fresh-session challenge stays off; if M2's `malicious`-on-ordinary
count is still ≥2 after slice 3's gate, the named next step is a budgeted independent challenger on
ordinary packs (grok C5 shape), not more retrieval.

## 6. Pushback on the brief

1. **"442 queries … an unacceptable cost" — the query count is not the cost.** 922.9 search-seconds
   total; 22,016.7 model-seconds is the expense, and 15,155.3 of them sat in challenge
   re-investigation. Budget model-seconds and prompt tokens (§3 does); a query ceiling alone would
   have passed the original's challenge waste.
2. **"Correct malicious on 2/2 … and insufficient on the ordinary host" — correct verdicts, thin
   receipts.** The same run graded 1/12 valid facts per compromised host; and the same judge
   machinery called SSH noise and the estate baseline `malicious` on ordinary packs (§1.4d). So the
   brief's own caution ("insufficient … is a correct abstention, not proof …") is half the problem:
   the other half is that this judge **over-calls** `malicious`, not merely under-calls `benign`.
   "The rules-built pack plus one judgement" is the retrieval architecture to keep; it is not yet
   evidence for the judgement architecture. M2/M3 are written to make that decidable.
3. **"A pack of the cited rows plus three sensor stat tables would be about 9k tokens" — an
   ESTIMATE, not a measurement.** It assumes the verdict cites the same rows after compaction
   (HYPOTHESIS — measuring it is slice 2's pass bar). Compaction can change what gets cited.
4. **"How the search tool reports a 0" — a report alone is not enough.** Vigil read a zero it was
   told was a zero. The control query (§2.3) is the part that changes behaviour; and the same class
   includes parse failures and truncations the brief does not name (found in the builder logs).
5. **Benign bar nuance.** "Must reach `benign` with cited reasons" is right where the ordinary
   explanation is evidenced in the corpus (the Tor lead: measured, case 3 reached `benign` at 16.6k
   tokens) and wrong as a blanket bar where no ordinary rows were gathered — there `insufficient`
   naming the missing read is the honest result. M2 scores `benign` and abstention separately and
   allows `insufficient` on exactly one of the three ordinary leads.
6. **Vigil's "good discovery" is one lead and one mechanism** (a byte ranking on one sourcetype),
   and 2 of 3 Vigil runs never started. It is a reference arm, not a discovery design to inherit
   (consistent with `DECISION_SECURITY_ANALYST_20261210.md` item 8).
7. **Scope is in the brief's measures but not in its architecture list** — I added it to §0.9 and
   slice 3 because the measured scope receipt has complete recall and unusable precision (glm §3
   A.5), and the brief's own scope measure cannot pass without the specificity rule.

## Limits of this decision

- No live run was made for this document; every figure is from a run record or an offline
  reproduction (§1.5). The slices' proofs are the orchestrator's.
- The 9k-token compact pack, the ≤2-call judgement and the ask-turn count are ESTIMATES/HYPOTHESIS
  with slice-2/3 bars attached; they are the only budget numbers not directly measured.
- The two compromised leads and the ordinary lead are the same corpus the design was shaped on;
  only M5's held-out leads and the contamination probe can show generality (glm M3; grok C8).
- Seat choice is unchanged and undecided (`config/portal.yaml:2997-3030`: judge seat vs narrative
  seat); this decision needs no second seat and does not close that question.
