# DESIGN — a local AI security analyst: the Dossier design

**Author:** DeepSeek V4.1 Flash 1017 · **Date:** 2026-12-10 · **Code walked at:** `d1cfe4241`

**Status:** independent design. No product code, no live run, no new test. Every claim is tagged:

- **[OURS]** — established by a receipt or a `file:line` in this repository.
- **[PUB]** — published work, cited in the Sources section (fetched 2026-12-10 unless dated otherwise).
- **[PUB·repo]** — published, but read through this repository's research notes rather than fetched again by me; treated as a lead, not as my own reading.
- **[HYP]** — a design hypothesis with no measurement behind it yet.

I did not read any other `docs/research/DESIGN_*` file. The diagnosis, the reference record, the
casefile receipt and the seven trial findings were the inputs; the current code was the inventory,
not a constraint.

---

## 0. The design in ten lines

1. An analyst does four separable jobs — **localise**, **explain**, **discriminate**, **account** —
   and the current code runs all four through one model loop.
2. Localisation is statistics over the estate. Explanation is language. Discrimination is the
   design of one observation that separates two explanations. Accounting is bookkeeping.
3. Only the middle two need a model, and only on a small, code-selected set of rows.
4. The model never writes SPL. A schema dictionary built from the estate answers questions the
   estate cannot answer, at zero query cost.
5. Roughly twenty **typed reach operators** replace free-form search, because every fact the
   reference recovered is one of them once a pivot is known.
6. Discovery is aggregate-first but **entity-weighted and self-normalised**: a host is unusual
   against its own prior window and against its in-window peers, so no benign corpus is needed.
7. A hypothesis is admitted only if it names the observation that would **refute** it
   (PEAK's testability; Heuer's diagnosticity). Code executes the observation and shows the model
   only the discriminating rows.
8. Scope is a **stage**, not a second command, and every entity it touches is recorded
   `READ / PARTIAL / UNREAD`.
9. Verdicts are `HOSTILE / BENIGN / INSUFFICIENT`; `BENIGN` requires positive benign evidence over
   the core models *and* a named read set; a dropped verdict-bearing claim forces `INSUFFICIENT`.
10. "Nothing malicious found" is a coverage-accounted statement about a read set — never the word
    *benign*.

---

## 1. Problem model

### 1.1 Four jobs, and what each cost in the reference run

The reference investigation is not one task; it is four, measured separately in
`docs/findings/DIAG_SECURITY_INVESTIGATION_20261210.md` (the diagnosis). **[OURS]**

| Job | Question it answers | What it needs | What it cost in the reference (442 queries, 353 turns, 22,016.7 s model) |
|---|---|---|---|
| **Localise** | Which entity in this estate deserves an analyst? | a distribution, and a prior window | 313 of 442 questions do not name a case-1 pivot (612.4 of 922.9 search seconds); the two 60-second queries R13/R17 read ~10⁷ events each |
| **Explain** | What do these rows mean? | the rows, and language | 264 productive queries; 8,121.2 model seconds on the turns that issued them |
| **Discriminate** | Which of two explanations fits? | one observation chosen because it separates them | challenge: 24 sessions, 248 queries, 15,155.3 model seconds — the largest single block; it re-derived the case-1 pivots rather than discriminating between hypotheses |
| **Account** | What was *not* looked at? | bookkeeping | absent in the reference; the casefile names 7 gaps and finishes anyway |

The analyst's six verbs in the brief map onto these four: *discover* = localise; *hypothesise* =
write a discriminating question; *gather* and *pivot* = reach (the same operator on a new entity);
*scope* = reach × account; *conclude* = discriminate × account.

### 1.2 Where speed and depth genuinely conflict, and where they do not

**They conflict** — coverage is linear:
- Reading `n` hosts costs `n` operator-packs. Nothing makes 200 hosts cheap in 95 seconds.
- A longer window costs more per aggregate. A day is affordable; a month is not per-entity.

**They conflict, but locally and cheaply** — genuine ambiguity:
- "Ordinary or hostile" for a Tor download, a sinkhole block, SSH noise, a port-135 scan, a
  loopback 4625 (**[OURS]** diagnosis §"Which steps needed judgement"). These need the strongest
  reasoning the seat can give. There are 1–3 per run, so pay it there and nowhere else.

**They do not conflict:**
- *Fact recovery on a known entity.* Mean search time is 2.09 s; the 442 queries cost 922.9 s of
  Splunk and 22,016.7 s of model. The depth was never priced in seconds of index — it was priced
  in turns spent authoring SPL. That is an interface defect, not a depth/speed trade. **[OURS]**
- *Verdict integrity.* Checking a claim against rows is microseconds. The casefile concluded
  `malicious` with `grounding.passed: false`, 9 of 11 claims grounded, and seven named missing
  evidence items — including the registry value and the decode that would separate an intrusion
  from an administrator's script. **[OURS]** `coding_task/scratch/casefile_btun_live_20261210.json`;
  `engine.py:337-343`. Being right for the wrong reasons is not a trade; it is a gate defect.
- *Context size.* The casefile's whole model cost was 2,696 completion tokens and it produced the
  correct verdict on `wrk-btun`. The Explorer/Worker segmentation experiment bought picoCTF reward
  0.23→0.39 for 3.2× tokens (**[PUB·repo]** `SECURITY_T048_20261210.md` reading arXiv:2609.12839).
  Depth did not come from context; it came from *which rows were fetched*. **[HYP]** for the
  general claim; **[OURS]** for the casefile's specific 2,696 tokens.
- *Model size.* The best published defender answers 64.3% of threat-hunting questions in Windows
  telemetry and no model clears the 50%-per-tactic bar on the open-ended benchmark (**[PUB]**).

### 1.3 The two current failures need different fixes

The diagnosis **changed** the earlier blend design's split and **removed** "more sessions" as a
route to depth. I agree, and the two halves of the failure are not the same kind of thing:

- **The investigator is deep and expensive because the model is both the schema engine and the
  search engine.** 127 of 442 searches returned nothing, for 3,043 model seconds, because the
  model named a field or sourcetype the events do not answer — 23 Windows event sourcetypes, 38
  with no sourcetype, 15 `stream:` (**[OURS]** diagnosis "Empty breakdown"). The model wrote
  plausible SPL against a schema it could not see.
- **The casefile is fast and shallow because of plumbing.** One missing typed read (host→IP) meant
  the pack never contained `10.0.2.107`, so F3, F4, F5, F7 and F12 were unreachable; the process
  cap dropped the `-enc` command line; the source picker is top-20 *by volume*
  (`evidence.py:1014-1018`), so `stream:ftp` never appeared (**[OURS]** diagnosis "Casefile gap").

Neither is fixed by a different seat: T020 (context), T032 (census maps), T048 (segmentation) and
T054 (entity join) all returned **blocked — unproven; keep the incumbent**, and T047 found the
gates it was asked to add already exist. **[OURS]** `docs/findings/SECURITY_T0*.md`.

### 1.4 The missing fourth object: coverage

Three verdicts already exist in the reader schema (`malicious`/`benign`/`insufficient`,
`reader.py` reader schema; `engine.py:337-343`). What does not exist is an object that turns
"nothing found" into a statement with a denominator. The casefile records a status per *section*
(`evidence.py:194-272`), not a disposition per *entity*; the investigator records cases, not
unread hosts. Both can therefore print a conclusion whose scope is unknown.

The design adds one object — the **coverage ledger** — and makes the estate verdict a function of
it. This is what the field productised from the same lesson: Actaeon's `logs_missing`, soc-ai's
`needs_more_info`, Atlas refusing to finish while a content class is unread (**[PUB·repo]**
`LANDSCAPE_DEEP_20261210_flash.md` §1.3), and Elastic's rule that an empty result does not count
as a completed step (**[PUB]**).

---

## 2. Architecture

### 2.1 Shape

```text
estate (Splunk / DuckDB / EVTX)
  │
  ├─ L0  schema dictionary        index · sourcetype · field inventory, cached, query-validated
  │
  ├─ L1  census + localise        ~12 bounded aggregates → candidate entities
  │        score = rarity(own prior window) + new-pair + peer deviation
  │        each candidate carries its reason rows and its coverage
  │
  ├─ L2  hypothesis ledger        ACH matrix. Model proposes ≤3 hypotheses; code admits only
  │        those with a refuting observation and a plan over the operator library
  │
  ├─ L3  reach operators          ~20 typed reads. Deterministic. Each emits rows or a typed absence
  │
  ├─ L4  discriminator            model reads only the rows whose values differ between hypotheses
  │
  ├─ L5  scope                    mandatory stage: per-host packs over the reachable entity set
  │        coverage per entity: READ / PARTIAL(reason) / UNREAD
  │
  ├─ L6  verdict engine           code: clauses, gates, coverage. HOSTILE / BENIGN / INSUFFICIENT
  │
  ├─ L7  narrative                model: one write, every sentence cites row ids, gaps are a section
  │
  └─ L8  memory                   append-only disposition ledger; scoped benign memory
```

The Pipeline stays the only model gateway. The review MCP stays the analyst's surface. Nothing in
L0–L6 calls a model.

### 2.2 The five deterministic engines

**(1) Schema dictionary — the guard that answers instead of asking.**
`metadata` and `fieldsummary` already exist (`evidence.py:1014-1023`, `:1059-1071`) and are used for
*display* and for one fallback query; no query is validated against them. Change: build a cached
dictionary per index (sourcetypes, sources, index-time fields from `tstats`, raw fields from
`fieldsummary`), and make every operator declare the sourcetypes and fields it requires. A missing
requirement is answered by the dictionary at zero query cost, with the reason recorded. This is the
single cheapest change in the design and it deletes the largest class of dead searches.
**[OURS]** for the class; **[HYP]** for the fraction of it the dictionary removes (§5, validation V2).

**(2) Localisation — aggregate first, entity weighted, self-normalised.**
Twelve fixed aggregates, each one bounded query (mean search 2.09 s **[OURS]**), emitting per-entity
numbers rather than rows:

| # | Aggregate | Candidate it creates |
|---|---|---|
| A1 | events by host × sourcetype, window and prior 7 days | a host or sourcetype new in the window |
| A2 | per-user logon fan-out (4624/4648 dest count) | an account touching many hosts |
| A3 | host→IP map from traffic rows | the pivot every network read needs |
| A4 | first-seen (src,dst) pairs vs the prior window | a new conversation |
| A5 | outbound bytes/flows per host × destination | a beacon candidate |
| A6 | DNS query rarity per host (answer-count, name entropy) | a DGA or tunnel candidate |
| A7 | process-name incidence per host vs peers | a rare binary on one host |
| A8 | service installs (7045) and new scheduled tasks (4698) | persistence |
| A9 | account creation / group change (4720/4724/4732/4738) | privilege change |
| A10 | auth failure burst then success (4625→4624 by src) | a guessing/spray candidate |
| A11 | firewall/AV state changes (netsh, 4946/4947, Defender) | defence evasion |
| A12 | signature hits by host and destination (Zircolite/Sigma, one bit) | a cheap hint, never a verdict |

Scoring: for each entity and each aggregate, a rarity under a **leave-one-out empirical
distribution** — the entity's own prior window where it exists, and the in-window peer distribution
otherwise — plus a binary "new pair" bit. No attack shape, no field mapped to a security role, no
threshold that names an attack. Cold start is an explicit state, not a zero: a host with no prior
history is reported `cold`, and its peers carry it.

This is the answer to Portal's benign-comparator drought (BOTSv1/v2 has 0 unexcluded benign
seconds — **[OURS]** `docs/BULLY_REVIEW_STATE.md:78-82`): the baseline is the estate's own earlier
hours and its own peer set, both inside the same index. It also replaces the flat per-source sample
that read 0.117% of a 226.3M-event index and missed a 4,854-event scanner entirely (**[OURS]**
`docs/hunt/PRACTITIONER_REVIEW.md` §A).

**(3) Reach operators — the library that makes a fact cost one query.**
Each operator is `entity → rows`, plus a declared cost and a typed absence. The set is not invented:
it is the diagnosis's deterministic table (**[OURS]** diagnosis "Which steps needed judgement"),
turned into callable reads.

| Op | Read | Recovers |
|---|---|---|
| O1 | host → local IPs from traffic/4624 rows | the pivot for everything network (F1) |
| O2 | IP/domain → sensor sourcetypes present (`stream:tcp/ftp/dns`, `suricata`, `pan:traffic`) | reach into the sensor plane the CIM models miss |
| O3 | host → process rows with full command lines, distinct by `process` | F6, F10, F11 |
| O4 | command line → base64/UTF-16LE decode, labelled derived value | F6 |
| O5 | user → 4648 destinations, 4624 successes by src user | F2, F8 |
| O6 | dest host → EventID 1/4688 command lines | F8 |
| O7 | account → 4720/4724/4732/4738 events | F9 |
| O8 | command line → `/TN <task>` extraction, then 4698/106 | F10 |
| O9 | registry path → WinRegistry value read | F11 |
| O10 | IP → FTP transcript (USER/PASS/RETR/NLST) | F3, F4, F5 |
| O11 | IP × host → min/max `_time`, interval and jitter (RITA-style) | F12 |
| O12 | host → web/proxy destinations with method and URI | F7 |
| O13 | hash / path / filename → host incidence | scope |
| O14 | service install (7045) and task creation (4698) on a host | persistence |
| O15 | IDS signature by destination IP | case 6-style triage |

Every operator returns the row ids it read and one of: rows / `ABSENT_NO_SOURCETYPE` /
`ABSENT_NO_ROWS` / `ABSENT_FIELD_NOT_INDEXED` / `REFUSED_BUDGET` / `TRUNCATED(n)`. Absence becomes
evidence about *coverage*, never about the host.

**(4) Hypothesis ledger — an ACH matrix the model may write into but not score.**
A hypothesis record carries: ABLE (Actor, Behaviour, Location, Evidence — the PEAK form), the
competing explanation it must beat, the observation that would refute each, and a plan of operator
calls. The model proposes at most three. **Code admits a hypothesis only if the plan contains at
least one operator whose expected output differs between the two explanations** — the diagnosticity
test (Heuer, ACH step "Diagnostics": *some evidence will have greater diagnosticity than other
evidence; the analyst should work across the matrix, not down it*; **[PUB]**). A plan with no
discriminating call is rejected before it is executed, which is what a token budget cannot do.

Then code runs the plan and fills the matrix cell by cell. The model's next input is the matrix plus
the ids of the discriminating rows — typically under twenty rows — not a 9,000-character page.

**(5) Scope — a stage with a ledger.**
`scope.py`'s relation join is kept (`_relation_query`, `scope.py:609-622`): network and
authentication conditions built from grounded indicators, aggregated with `tstats`. It becomes
automatic: when a hostile-leaning claim is grounded, the reachable entity set is enumerated (hosts
that saw the account, the IP, the hash, the task, the path) and each is read with a two-operator
pack (process + auth) and, when it has a network pivot, two network operators. Each host gets
`READ / PARTIAL(reason) / UNREAD`. The old 60-query/1,800-second budget stays as the hard ceiling
(`evidence.py:21-22`).

### 2.3 The verdict engine

Code, not the model, decides. Three clauses:

- `HOSTILE` requires: at least one grounded **action** claim; every verdict-bearing claim grounded
  and citing rows in the pack; the discriminating observation for the benign alternative
  **executed and observed**; and no `PARTIAL` row on which the claim depends.
- `BENIGN` requires: a positive benign explanation with grounded support ≥ 0.8 (keeping
  `engine.py:190-240`'s gate, threshold at `engine.py:18`); confirmed core-model coverage; **and**
  every candidate the localiser raised either refuted with a cited row or declared `UNREAD` by
  name. A host nobody read is not a host cleared.
- `INSUFFICIENT` is everything else, with `gaps[]` machine-readable: `NOT_READ`,
  `NO_TELEMETRY`, `CAP_TRUNCATED`, `MODEL_DROPPED`, `BUDGET_STOPPED`.

Three rules fix defects visible in the receipt:

- **R1 (dropped claim):** a claim tagged *verdict-bearing* that the grounder drops forces
  `INSUFFICIENT`. Today a `malicious` verdict survives `grounding.passed: false`
  (`engine.py:331-343`; receipt `grounding.grounded_claims: 9 / checked: 11`). **[OURS]**
- **R2 (truncated row):** a value cut by a cell or row cap is `PARTIAL`, not supported. The `-enc`
  command was cut by `PACK_CELL_LIMIT = 2_000` (`evidence.py:26`). **[OURS]**
- **R3 (citation):** no clause may rest on a row absent from the pack's reference set — the
  mechanism exists (`reader.citation_failures`, `engine.py:66-71`); it is applied to verdict-bearing
  claims only, and its failure is fatal.

The estate verdict is a separate object over the lead set:

```text
estate = {window, candidates, leads_open, hostile, benign, insufficient,
          entities_read, entities_unread, coverage_by_model, stopped_by}
```

"It found nothing" is then `hostile = 0` **with** a read set — a sentence an analyst can check.
There is no `estate: benign` unless every read entity has positive benign support and the unread
remainder is named.

### 2.4 What is discarded, and what is kept

| Current element | Disposition | Why |
|---|---|---|
| Model-authored SPL as the primary path (`loop.py` tool loop; `jobs.py:308` Pipeline call) | **Discard from the default path**, keep behind `--explore` | 127 empty searches / 3,043 model s; 313 off-pivot questions. It remains the only route to a *new class* of evidence no operator covers, so it is kept as a declared exploration arm |
| `challenge.py` fresh-session re-investigation (`decide` `:599`, `_hostile_majority` `:329`) | **Replace** with a matrix re-read + citation check | 248 queries / 15,155 model s re-derived pivots already in slots 0–8. Keep `_counted`'s idea (`:438`) as the citation filter, and its grounded-vs-tally distinction (`:519-523`) |
| 60 queries / 1,800 s as the *stopping rule* | **Keep as ceiling**, replace as stopping rule | Budget exhaustion is not a conclusion; the new stop is "no open clause can change" + coverage target |
| `raw_catalog()` top-20 by volume (`evidence.py:1014-1018`) | **Replace** with the dictionary + per-operator requirements | `stream:ftp` never appeared; the loudest names were WinRegistry, Perfmon, mysql |
| Follow-session-per-finding (`team.py:1049-1068`, `_follow` `:1105`) | **Replace** with per-entity operator packs | It did buy F4/F5 (slots 5–6) — the same facts arrive deterministically from O10 |
| Flat per-source sampling in `hunt/notables` (0.117% read) | **Demote** to one candidate generator | 3 of 15 labelled steps at top-50 on botsv2 **[OURS]** |
| CIM-only `tstats` joins as the network path (`ENTITY_FIELDS`, `evidence.py:49-52`) | **Keep for entity relations, not for sensor facts** | The casefile's Network_Traffic returned ntoskrnl destinations, not `stream:*` |
| 100 row / 20 display / 2,000-char caps as content policy | **Keep as caps, change the semantics** | Truncation becomes `PARTIAL` evidence, and process operators carry their own row budget |
| `EvidencePack` / `QueryBudget` / `prompt_text` / quoting / untrusted guard | **Keep** | `evidence.py:194-373`; the untrusted-content guardrail is a real defence |
| `citation_failures`, `ground_claims`, `_benign_gate`, `_core_coverage` | **Keep and extend** | `reader.py`, `engine.py:136-240` |
| `scope.py` relation join | **Keep, promote to a stage** | `scope.py:609-622` |
| `SplunkEvidence`, `spl_estate.census` (rarest-first) | **Keep** | The only estate inventory that lists rare names first |
| `review_mcp` analyst-owned verdict store, queue, replay | **Keep** | The analyst is the only writer of truth; replay checks consistency |
| Sigma `risk_hunt` round-trip per query | **Demote to A12** | The incumbent failed to export one botsv2 day; Zircolite scanned it in 55 s for 36 rules **[OURS]** live receipt in `TRIAL_T036_ZIRCOLITE_20261210.md` |

### 2.5 Where the ideas come from, and what each one changes here

| Source | Idea taken | What it changes in this design | What it does **not** change |
|---|---|---|---|
| PEAK (Bianco, Splunk SURGe 2023) **[PUB]** | a hypothesis must be *testable*; ABLE; "scope the hunt, set a maximum duration"; baseline vs hypothesis-driven vs model-assisted hunts | hypothesis record format; the deliberate-stop rule; localisation as a baseline ("Embers") arm | no agent harness, no Splunk assistant, no cloud |
| Heuer, ACH (CIA, 1999) **[PUB]** | diagnosticity; work *across* the matrix; the least inconsistent hypothesis survives; auditable trail; weakness — the evidence set is static and flat | the admission test (a plan with no discriminating call is refused) and the matrix as the model's only hunting surface | no numeric scoring of hypotheses presented as probability; the analyst still decides |
| Cyber Defense Benchmark (arXiv:2604.19533) **[PUB]** | 3.8% mean malicious-event recall for the best frontier model; 106 procedures; no model clears 50% per tactic | reduce and rank before asking a model; never ask a model to read a raw index | not a Portal score; different task, different models |
| Sec-ACE (Cisco, 2026-12-02) **[PUB·repo]** | no model answers more than 64.3% of threat-hunting questions | the seat is not the lever; the ledger and the reads are | no seat change proposed |
| SOCBench / LogLM (DeepTempo, 2026-06-30) **[PUB]** | frontier LLMs flag 36–86% of fully benign traffic; per-flow F1 27–42 points below verdict F1; "let the LLM work on top of a recognition layer" | the model never classifies volume and never produces the benign verdict; benign needs positive evidence, not model silence | LogLM itself is licence-gated and not proposed (§8) |
| ExCyTIn-Bench (ICML 2026) **[PUB·repo]** | questions generated from a known path; best reward 0.606; partial credit along the path | every verdict clause must resolve through named rows; a clause is a path, not a sentence | not the question generator, not the Sentinel tables |
| Elastic triage notes (2026) **[PUB]** | an empty result does not count as a completed step; a finding citing an id absent from the index is dropped | typed absence; R3 fatal citation | not their agent, not their product |
| Actaeon / soc-ai / Atlas **[PUB·repo]** | `logs_missing`; `needs_more_info`; a coverage ledger blocks a finished run | the coverage ledger and the `INSUFFICIENT` vocabulary | no code copied (licences verified in T047) |
| Vigil / ATHF / HEARTH **[PUB·repo]** | append-only disposition ledger; hypothesis library | L8 memory; optional hypothesis seeds for the baseline arm | Vigil as a runtime was **rejected**: it replaces exactly the guarantees the casefile already has (T001) |
| KAIROS / ORTHRUS / Auto-Prov **[PUB·repo]** | provenance edges that must reproduce from rows; attribution pruning; per-sourcetype extraction synthesis | the "edge only if row-reproducible" rule in the ledger; dictionary construction as a synthesis problem | no GNN, no second resident model |
| RITA v5 **[PUB·repo]** | beaconing by interval regularity and jitter | O11, the operator that recovers F12 | no Zeek estate; the operator reads what Splunk already holds |
| Zircolite / Sigma **[PUB + OURS receipt]** | 36 SigmaHQ rules over one botsv2 day in 55 s; the incumbent path failed on the same day | A12 as one cheap bit and a source hint | a match is never a verdict and a miss is never negative |
| TSFM (Chronos-2 / Timestral) **[PUB·repo]** | <500 MB probabilistic quantile envelopes | optional A1/A5 time-series axis only | not required for the design to work |

### 2.6 What is actually new in the combination

Individually, everything above is borrowed. The combination I did not find published is:
an **ACH-driven, coverage-accounted, operator-compiled** analyst on one local seat, where
(a) the schema dictionary *answers* questions instead of sending them; (b) a question is refused
unless it can change a verdict; (c) localisation needs no benign corpus because it normalises
against the estate itself; (d) an estate verdict is a function of a coverage ledger; and (e) each
reference fact is one typed query rather than one authored search. **[HYP]** on novelty; the
component claims are cited above.

### 2.7 Who decides what

| Code decides | The model may decide | The analyst decides |
|---|---|---|
| which operators exist, what they read, their cost and caps | which candidate to open first (from the ranked list) | whether the case is real (CONFIRMED / BENIGN / UNSURE) |
| the dictionary guard; query validity; budgets; ceilings | which competing explanation to test, and the refuting observation | the scope of a benign disposition |
| whether a hypothesis is admitted (diagnosticity) | how to read an ambiguous row set (ordinary vs hostile) | whether a named gap is acceptable |
| the matrix cells: observed / absent / truncated | the wording of the narrative, citing row ids | — |
| the verdict clause, gate and coverage object | — | — |
| memory eligibility (only an analyst disposition moves strong memory) | — | — |

---

## 3. Cost control

### 3.1 The anatomy being controlled

From the diagnosis's classification of all 442 queries (**[OURS]**):

| Class | Queries | Search s | Model s on the turns that issued them |
|---|---:|---:|---:|
| productive | 264 | 497.8 | 8,121.2 |
| empty | 127 | 248.0 | 3,043.3 |
| error | 11 | 3.2 | 210.3 |
| redundant | 2 | 1.3 | 17.3 |
| exploratory dead end | 38 | 172.6 | 711.9 |
| **total** | **442** | **922.9** | **12,104.0** |
| turns that issued no query | — | — | 9,703.8 |

Two facts do the work: **model seconds are 24× search seconds**, and **exact repeats are not the
cost** (440 of 442 questions were unique). The expense is a new SPL string aimed at a fact a
previous session already had.

### 3.2 Five levers, each tied to a measured line

1. **No model-authored SPL.** Every question becomes an operator call. The 127-empty class
   disappears because a name the estate does not hold is answered by the dictionary, not by Splunk.
   Targets the 3,043 model s, not the 248 search s — which is the point.
2. **A relevance gate.** A hypothesis plan with no discriminating call is refused before execution.
   Targets the 38 dead ends (711.9 s) and most of the 313 off-pivot questions, because an
   estate-wide question with no verdict it could change is not admissible.
3. **Verification is a re-read, not a re-investigation.** The adversary reads the same matrix and
   must cite a contradicting row. Targets challenge's 248 queries / 15,155.3 model s with ≤1 call.
4. **Operators carry the fact.** The 264 productive queries become the operator calls that carry a
   claim; each is one query at ~2.09 s. No 60-second `stats count by host`.
5. **Turns fall by an order of magnitude.** 353 turns for the reference; 4–7 per lead here
   (D1 select, D2 hypothesise, D3×1–3 discriminate, D4 narrate, plus one adversarial read).

### 3.3 The arithmetic, stated as an estimate

Reference: 442 queries, 922.9 search s, 22,016.7 model s, ~165 min wall. **[OURS]**
Casefile: 18 queries, 41.6 search s, 2 model calls, 53.5 model s, 95.1 s wall. **[OURS]**

Dossier, per lead: ~30–40 operator queries (63–84 s at the measured mean) + 12 localisation
aggregates amortised across the lead set + 5–7 model calls. At the record's observed mean of ~62 s
per turn on the 35B seat **[OURS]** that is ~5–7 min, but most of those calls are 8k-context JSON
decisions on `hunt-reasoning`, not 262k-context narrative turns; the honest range is **2–6 min per
lead**, and the narrative is the only expensive call. Estate day: 12 aggregates (~30 s) plus
`k` leads at 2–6 min each.

Casefile comparison: this design costs roughly 2–4× the casefile's wall time and is predicted to
recover 2–4× the facts (§5). Reference comparison: it should cost roughly **5–10%** of the
reference's model time for the same lead. **[HYP]** — the arithmetic is shown so the estimate can
be falsified, not so it can be quoted.

### 3.4 The stopping rule

A run stops when **(a)** every open candidate clause is `SUPPORTED`, `REFUTED` or declared
`UNTESTED` with its reason, **and (b)** coverage meets the target the analyst set, **or** the hard
ceiling is hit. The receipt records which criterion stopped it. Budget exhaustion produces
`INSUFFICIENT`, never a verdict — the inverse of the casefile's current behaviour, where 18 queries
end in `malicious` with seven named gaps. **[OURS]**
