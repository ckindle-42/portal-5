# The case stage, attacked: how an attack is buried, where the floor sits, and what the record shows

Lane: `lane/investigator-core-review` (this worktree). Reviewed tip: `lane/investigator-followup` at
`727fb1b5a` (worktree `/Users/chris/projects/portal-5-investigator-followup`, read only). Previous
read of this lane: `505ed2b7a`; the follow-up stage's own write-up is `coding_task/FINDING_INVESTIGATOR_FOLLOWUP5_20261204.md`
there. Nothing was run live; no product code changed. Probes are in
`coding_task/scratch/cases_review/` (gitignored) and every command is repeated at the end.

Record read (read only): `~/AI_Output/review/experiments/investigations/45397a8175e74c13b22f0dc087891b13/record.json`,
made by `c27adf140`. **It is still being written** (results 709→732 and rulings 18→19 between my
first and last read), it is `status: challenging` with no digest, and it was made before the `case`
tool had `findings` or `steps` — so it shows the *old* case shape (12 cases, no findings, no steps).
That bounds what section 6 can claim: it is an analyst's reading of the report and of each case's
claim against the rows that case cites, not of `thin`/`buried` (those fields do not exist in it).

Every number below is either a probe's printed output, a record number, or a `file:line` at the tip.

## 1 — The cheapest way a real attack is buried now that a case names its findings

Four routes, cheapest first. All four are proved on code paths, not inferred from reading.

**(a) One shared host is enough, and `hostile` is the safe word.** Coverage is plain set membership
(`loop.uncovered`, `loop.py:1404-1415`): a finding no case *names* is uncovered; naming is enough.
The `thin` flag that is supposed to catch a dishonest naming asks only whether the case's words carry
*one* value the finding's words carry (`loop.speaks_to`, `loop.py:1388-1401` → `holds`). A case
whose `where` is `hoth` therefore "speaks to" every finding on `hoth`, whatever the activity.

`probe1_bury.py` §B: two hostile findings (a `backpipe` reverse shell, and album browsing) on `hoth`;
one hostile case about a *web server restart*, naming both findings, citing one restart row; three
challengers each query the host and rule hostile:

```
reply: [case 1 recorded: hostile, rests on R3]; covers findings 1, 2
thin: []  buried: []  unshown: []
uncovered -> [] [] ; unaccounted -> []
where: [(1, 'act', 3, 3)]
page mentions `backpipe`: False ; mentions `holiday-pics`: False ; mentions finding 1: False
page sections: ['# Cases to act on (1)', '# Not looked at']
```

Both findings are covered, neither is flagged, and neither finding's claim appears anywhere on the
first page. The only thing that would have caught it is the `says` mismatch: `buried` is computed
only for `case["says"] == "ordinary"` (`loop.py:1135-1139`). Run the same naming one word differently:

```
buried: [1] ; page sections: ['# Findings a person must decide (1)', '# Hostile findings a case calls ordinary (1)', '# Not looked at']
```

So the cheapest burial is: name the finding on a *hostile* case about something else on the same
host. Writing `ordinary` gets you caught; writing `hostile` does not.

**(b) The amendment cannot take a name back.** `_amend_case` unions findings and rows
(`loop.py:1244-1247`) and `_merge_steps` appends (`loop.py:1110-1116`). `probe1_bury.py` §C:

```
findings now: [1, 2] - a correction cannot drop the finding it no longer wants
rows now: [3] - and cannot drop a wrong row either
amend with findings [] and results []: [case 1 amended: hostile, rests on R3]; ...; covers findings 1, 2
findings still: [1, 2]
```

A mis-naming is permanent for the run, so a lead that named too widely once has satisfied
`uncovered` for the rest of the run and no later correction can put the finding back on the page.

**(c) A false step is corrected by adding a second, contradicting step.** Same probe, one call:

```
claim now: 'tomcat8 on hoth ran a reverse shell at 13:05, then removed /tmp/backpipe\nCorrection: the nc ran at 13:06, not 13:05'
steps now: ['tomcat8 ran nc at 13:05', 'tomcat8 ran nc at 13:06']
```

The story now asserts both times. `_merge_steps` compares whole steps for equality, so a correction
of a step is a new step; the case's story grows and the false step stays. There is no field on the
step that says which one was withdrawn — the reply only notes `covers findings …`.

**(d) A story of many dull true steps and one false one passes (§2 has the numbers):** 12 steps with
6 contradicted still reads `act`; a step supported by 1 challenger while 2 said nothing counts as
held. And the cheapest variant of all: **name no steps.** `_case_arguments` requires `says`, `claim`,
`results` only (`loop.py:204`, `382-385`), and a case with no steps passes the step gate vacuously
(`_where(2, 0, 3, []) → act`, probe2). The story is optional; only a model that volunteers one is
held to it.

The record shows why (b) matters more than it looks: 9 of its 12 cases cite a row that holds none of
the claim's substance (section 6), and the one repair the tip adds is to pull the *named findings'*
rows into the case's rests (`loop.case_rows`, `loop.py:1373-1385`). Naming is therefore now a load
bearing act: it decides what evidence the case is allowed to rest on *and* whether the finding is
ever shown to anyone. It is the same click, and nothing verifies it.

## 2 — `_where`: is a majority of challengers and half the steps the right floor?

The arithmetic, as printed by `probe2_floor.py`:

```
roster 3: act needs hostile > 1 -> 2; _where(needed-1)=decide _where(needed)=act
12 steps,  6 contradicted, 2 of 3 challengers hostile -> act
12 steps,  7 contradicted, 2 of 3 challengers hostile -> decide
_holds(1 support, 0 contradict, 2 said nothing): True
_where(2 hostile, 0 ordinary, 3 challengers, 3 steps each supported by 1): act
_where(2, 0, 3, []): act
```

Three separate loosenesses, and they compound:

1. **Half is not a floor, it is a ceiling on failure.** `challenge._where` decides only when
   `2 * sum(_holds) < len(steps)` (`challenge.py:199`). For an even number of steps that means
   *exactly half the story may be contradicted* and the case still says `act` (12 steps, 6
   contradicted → `act`). The docstring says "a story most of whose steps no challenger could
   confirm goes to a person" — the code sends it to a person only when *more* than half is
   contradicted.
2. **A step holds on one supporter and two silences.** `_holds` is `support > contradict`
   (`challenge.py:186-187`), so 1 support / 0 contradict / 2 untouched holds, and
   `2 * holds >= n` is then satisfied for a story no challenger read whole. The tally is *marginal
   per step*: three challengers each confirming a different step of three is `act`, with no one
   having seen the arc. `probe2` prints `where: act | steps: […, (5, 1, 0, 0, 2)]` for a 5-step
   story whose step 5 exactly one challenger ever looked at.
3. **No steps, no gate.** An empty story is vacuously satisfied.

The vote floor has a smaller version of the same problem: `hostile > roster // 2` counts against
the *created* roster (`challenge.py:198`), while the votes are counted only among rulings that pass
`grounded` and `bears` (`challenge.py:239-248`). A challenger that could not cite anything is not
counted, but it still raises the majority needed. So "nine challengers, five hostile, four could not
cite" → `act`; "nine challengers, four hostile, four could not cite" → `decide` even though four of
five counted are hostile. That is not wrong, but the page's "N of M challengers cited rows for
hostile" (`render._case_head`, `render.py:269-272`) makes it look like M challengers looked.

**What I would do — a structural floor, not a number:**
- `act` requires **no step contradicted**. A contradiction with grounded rows is the stage doing its
  job; it should never be outvoted by count. Today one contradicted step of two still acts (the
  probe 3 record: `where: act` with step 2 contradicted).
- A step is *carried* only when more finished challengers support it than left it alone:
  `support > open + untouched`. That is the difference between "one read it" and "the others
  ignored it", and it needs no day-specific constant.
- `act` requires **a story**: at least one step, and every step carried or explicitly open (never
  contradicted). A case with no steps goes to `decide`, because there is nothing to be wrong.
- Count the majority against `finished` challengers, and print `hostile of finished` rather than
  `of challengers` when they differ.

Reasoned, not measured: a live run with 3 challengers will give roughly 1 step per challenger on a
12-step story, so requiring "every step carried" would push long attacks to `decide` — which is the
honest answer ("a few challengers cannot check every step"), not a loss, because `decide` still
carries the case, the steps and the tallies to the analyst.

## 3 — A challenger may now read the case's rows: does it still check for itself?

Partly. Proved by `probe3_agree.py`:

**The read is honest about replay.** A challenger can page any row the case rests on
(`loop._more`, `loop.py:1576-1577`) and the page does **not** write back onto the lead's entry
(`if mine: seen.update(page)`, `loop.py:1592-1595`): `lead row unchanged (shown still 2): True`. Rows
outside the case are refused with a sentence that tells it to query. Good.

**The check is one token deep.** A challenger must cite a query of its own (`cited_rows` requires
`entry["session"] == slot`, `loop.py:869-882`), so it cannot cite the lead's rows — but `bears`
(`loop.py:1014-1034`) accepts any row showing *one* case name, **or a question that merely keeps the
name** (`_shows` → `_keeps`, `loop.py:915-930`). The probe's challenger pages the lead's row, then
runs `index=botsv3 host=hoth | head 1`, gets a systemd restart row, and rules hostile with the lead's
own claim as its `because`:

```
ruling reply: [ruling recorded: hostile, on R10]; steps 1 support, 2 support
the ruling counted: hostile on evidence [10] - a restart row proves neither the reverse shell nor the account
bears(record, case, [11], 'hostile'): True     # rows are ["klaus"], ["bgist"]; only the question names hoth
```

That is a counted hostile vote for every step, from a row that shows nothing the case claims. It is
the same one-token weakness as `speaks_to` in section 1 — the whole stage inherits it. Three live
challengers per case (the configured count) are three buyers of the lead's vocabulary.

**Refutation by absence cannot be recorded.** `cited_rows` requires `answer["rows"]` non-empty
(`loop.py:878`). A challenger that queries for the claimed activity and gets **zero rows** — the
strongest refutation a log stack can produce — has nothing citable, so:

```
ruling reply: [ruling refused] a ruling for hostile or ordinary must cite result numbers this session was shown whose rows decide it; rule cannot_tell otherwise.
```

**And a row that does not name the case is refused twice, then silently downgraded.** The first
attempt gets `[ruling refused] none of the query rows you cite show anything this case names
(`backpipe`, `svcvnc`, `hoth`)`; the second is *recorded as `cannot_tell`* even though the model said
`ordinary` (`loop.py:1481-1488`):

```
second : [ruling recorded: cannot_tell, on R13]; steps 2 contradict
recorded as: cannot_tell | step rulings: [(2, 'contradict', None)]
```

Its *step* contradiction still reaches the tally while its case-level vote is gone. And in the end:

```
where: act | hostile 2 ordinary 0 of 3
head: 2 of 3 challengers cited rows for hostile
```

Two challengers who only queried the host, plus the one who tried to refute and was coerced into
`cannot_tell`, is `act`. The evidence rule has the same shape: `check_values`/`unshown`/`unsupported`
are recomputed for every case (`loop._recheck_case`, `loop.py:1119-1139`) and printed, but nothing
gates on them; `bears` is the only gate and it is the one-token test above.

## 4 — Every refusal left that can lose what a model knows

Printed by `probe4_refusals.py`; the paths are at the tip. Repairs are counted at `team.py:564` and
exhaust at `loop.py:730`: eight of them end the session, and for a lead end the run.

| # | what the model did | file:line | what it gets | what is lost |
|---|---|---|---|---|
| 1 | `claim` under 20 chars | `loop.py:356` | `ValueError: case needs claim: …` | a repair; 8 repairs → run `exhausted` (verified: `lead after 8 repairs: exhausted`) |
| 2 | `says` misspelt / `results` not a list | `loop.py:354,360` | ValueError | same |
| 3 | a finding given as `12.0` | `loop.py:379` | `ValueError: case findings must be whole numbers` | same |
| 4 | a step with no `what` | `loop.py:340` | `ValueError: each step needs what` | the whole case call |
| 5 | one wrong finding number | `loop.py:1191` → `_no_finding` | `[case not recorded] no finding 95: …` | **the claim, the story and the coverage, all of it** (`cases recorded: 0`) |
| 6 | no rows and no findings | `loop.py:1193` | `[case not recorded] name the findings … or cite the result numbers` | the case call |
| 7 | amends a case number that is not there | `loop.py:1183` | `[case not amended] there is no case 99 …` | the amendment |
| 8 | amends another session's case | `loop.py:1231` | `[case not amended] case 1 was handed in by another session.` | the amendment |
| 9 | a finding whose rows do not cite this session | `loop.py:1275` | `[finding not recorded] cite the result numbers this session was shown …` | the finding (only prose in the handoff survives) |
| 10 | a 21st finding from one session | `loop.py:1292` | `[finding not recorded] at most 20 findings from one session; put the rest in your handoff.` | findings 21+ leave the record; verified 20 on record |
| 11 | one malformed step ruling | `loop.py:431` | `ValueError: each step ruling needs step …` | **the whole ruling, including the hostile/ordinary verdict** |
| 12 | `evidence` as one integer | `loop.py:423` | `ValueError: ruling evidence must be a list of result numbers.` | the ruling |
| 13 | hostile/ordinary with no citable row | `loop.py:1460,1465` | `[ruling refused] …` | the vote (see §3: absence cannot be a ruling) |
| 14 | a row naming nothing the case names | `loop.py:1481-1488` | first refusal, then `cannot_tell` | the vote, silently relabelled |
| 15 | a case claim over 1,500 chars | `loop.py:369-374` | cut, `claim_cut` told | the tail of the claim (verified: `claim cut at 1500 :: 1502`) |
| 16 | more than 20 steps | `loop.py:383` | first 20 kept, `steps_cut` told | steps 21+ (verified: `steps kept: 20 steps_cut: 25`); the finding doc says 12 |
| 17 | a step `what` over 240 chars / `open` over 600 | `loop.py:341,387` | cut silently | the tail (verified 240/600) |
| 18 | a handoff over 8,000 chars | `loop.py:1548` | cut, `handoff_cut` told | the last lines of what it knows (verified 8000/9000) |
| 19 | report before every non-ordinary finding is named | `loop.py:1636-1642` | `_still_open` lists **8** then `| and N more`; `record["lead_told"]` set once | the other N−8 names are never said again (verified: 30 findings → 8 lines; the record: `lead_told` 55, 39 findings never named to the lead) |
| 20 | a 21st `trace` / a query over budget | `loop.py:1704,1709` | `Trace is used up …` / `Query budget used …` | a read, not the record |

Two are worse than they look. **#5** is the one the brief asks about: a lead that misnumbers a
finding — likeliest right after a follow-up round renumbers them — loses the whole case, not the
number. **#19** is the missing-numbers case: the gate is one-shot (`lead_told` at `loop.py:1636`), so
the second `report` call is taken with the remaining 22 findings named nowhere in the conversation.
The record proves the live shape of it: `lead_told count: 55`, and 39 of its 94 findings were never
named to the lead at all.

Hunters → lead → challengers, in that order, the ones I would remove: #10, #11, #19, #5.

## 5 — Replay with parallel hunters and challengers: what is still order-dependent

The earlier probe, unedited, at this tip (`coding_task/scratch/followup_review/order_probe.py`):

```
the two interleavings send the same round-2 request: True
  pairs tested 56, decisions that flip with the rows present 0
```

New probe for the challenge stage (`probe5_order.py`), two cases × three challengers, same rulings
appended in two different session and ruling orders:

```
where per case, order A: [(1, 'act', 2, 0), (2, 'act', 2, 0)]
where per case, order B: [(1, 'act', 2, 0), (2, 'act', 2, 0)]
the same verdicts: True
the same first page: True
digest equal when only results/rulings arrive in another order: True
digest unequal if the session list itself is reordered: True
forward: [{'number': 1, 'session': 2}, {'number': 2, 'session': 1}]
reversed: [{'number': 1, 'session': 2}, {'number': 2, 'session': 1}]
```

So: nothing I can find is order-dependent in the completed state. `_finish` sorts results and rulings
(`team.py:844-848`), `check_values` sorts each value's rows (`render.py:83-90`), and the session list
is only ever appended in creation order (`team.py:222`, `challenge._append` `challenge.py:105-123`),
which is why reordering it changes the digest and nothing else does. The record itself cannot be
replayed to prove this: it is `challenging` with no digest, and `replay.py:153-156` refuses both.

Three residual, non-order effects worth knowing:
- **Result numbers are completion order.** Two runs of the same hunt quote different `R` numbers, so
  the page text and `rests` differ between runs even when the verdicts agree. Replay is exact against
  the run's own numbering, not against a rerun.
- **Duplicate step entries make `untouched` negative** (`_step_tally`, `challenge.py:229`): a
  challenger that rules the same step four times prints `-3 said nothing` (probe5).
- **A cut stage freezes partial verdicts** (`challenge.run`, `challenge.py:167-168`): the record's
  own page would read `not tested: the stage stopped after 0 of 3 challengers finished` for cases 8–12
  while cases 1–6 read `act`. Not order-dependent, but stage-length-dependent — the same record read
  a minute later changes which cases are decided.

One page defect found while checking independence (`render._same_model_line`, `render.py:247-264`):
the line that tells the analyst every challenger is the lead's own model requires *all* challengers to
have a recorded model. On the record as it stands (14 of 36 challengers have `model: None`) it prints
nothing; with those removed it reads `All 22 challengers answered as Qwen4-35B-A3B-oQ4e-mtp, the
investigator's own model: one model's reading, checked 22 times`. The honesty line disappears exactly
while the stage is running, and would disappear for good if one challenger never got a model.

## 6 — The record, as an analyst

Read at `45397a81…/record.json` while its challenge stage ran: 12 cases (11 hostile, 1 ordinary), 94
findings, 726 results when probe 6 ran and 732 at the last read, 19 of 36 rulings, `status: challenging`, no digest. The lead is
`Qwen4-35B-A3B-oQ4e-mtp`; every challenger that has answered is the same model.

**The story is good. The citations are not.** `probe6_record.py` asks, for each case, which recorded
result holds the subject it claims, and whether that is the result the case cites:

| case | its subject is in | it cites | held by a cited row? |
|---|---|---|---|
| 1 | `colonelnew` R89, `backpipe` R164/R186/… (33 results) | R498, R492, R491 | no — only the 17-POST count (R498) |
| 2 | `808389` R194/R197/R382/R541 | R491, R505, R507 | no |
| 3 | `tomcat7`, `usersWithLoginPrivs` R500/R501 | R492, R495, R500, R501 | **yes** |
| 4 | `fodhelper` R164, `hdoor` R230, `iexeplorer` R164/… (35) | R491, R497, R508 | no |
| 5 | `ABUNGST-L`, `DestinationHostname` R493 | R491, R493 | partly — see below |
| 6 | `Quarentined` R201/R645, `SPF` R201, messagetrace R277 | R491 | no |
| 7 | `showcase.action` R164/R180/… (30) | R493, R497, R508 | no |
| 8 | `New-MailboxSearch` R113/R116, `SOX` R116 | R491, R496 | no (only the one TransportRule row) |
| 9 | `BRUCE BIRTHDAY` R39/R253, `aad:signin` R120, `104.207.83.63` R116 | R491 | no |
| 10 | `AKIAJOG…` R506, `RunInstances` R18/… | R506 | **yes** |
| 11 | `AuthorizeSecurityGroupIngress` R85, `11211` R85/R90, `sg-0849…` R85 | R494 | no |
| 12 | `frothlywebcode` R171/R191/…, `PutBucketAcl` R171 | R494 | no |

Eight of twelve cases cite no row that holds any part of the activity they describe (case 1's R498
does hold one step, case 5's R493 part of its window, and cases 3 and 10 are cited properly). Cases 11 and 12 both cite **R494**,
which is `index=botsv3 host=gacrux.i-0920036c8ca91e501 | timechart span=30m count` — a per-half-hour
event count for one host. It cannot show a security-group rule being opened, 104,054 bytes served, an
S3 ACL, or a compliance finding. Cases 6 and 9 cite only **R491**, a `trace` of 45.77.53.176: 22 rows
of `host, source, count, first, last`. No SMTP, no SPF, no subject, no AAD sign-in, no OneDrive lure.
The record's own value check says so on every case (`case 12: unshown 8, unsupported 16`; case 4: 22
and 40) — the page prints those lines, and nothing acts on them. That is the gap the `case_rows` union closes (§1a) and
the reason the naming it depends on has to be verified: the values exist in the record, in results the
case does not cite.

**Steps that are wrong or overclaimed:**
1. **Case 5, its start time.** The claim is "from 10:01:04 to 11:59:24, ~7-second sessions [R493]".
   R493 is `… | head 10` — ten rows, newest first — and the six rows shown run `11:59:24` down to
   `11:58:53` (`is 10:01:04 anywhere in R493's shown rows: False`). The end is witnessed; the start
   and the 7-second cadence are not. What it should have opened next: `| stats min(_time) as first
   max(_time) as last count by host`, the form the same lead used correctly for case 1's R498.
2. **Case 1, the step that is right and the story that is not.** R498 does show 17 POSTs,
   11:05:43→11:34:01 from 192.168.8.103 — the one step in the record that survives its citation. The
   command story (whoami, eBPF, `colonelnew`, `backpipe`, `nc`) is in R89/R164/R186/R230 and cited
   nowhere.
3. **The report's negatives.** "no Remove-TransportRule anywhere [R496]" is a negative drawn from a
   `| table` query over one sourcetype with no `stats dc` over the estate; it may be true, but the
   record does not hold the query that would establish "anywhere". The report cites 19 of the 732
   results recorded.
4. **Case 3 is the honest one**, and worth saying: the two-record contradiction (a UID-0 `tomcat7`
   present at 10:24:58, created at 11:24:44) is stated as a contradiction with both rows cited
   (R500's last shown row is indeed `2018-08-20T09:35:46`, R501 is the `useradd`), and its `open`
   line says what is unresolved. That is the shape every other case should have had.

**What the page would have said, as read** (tip's `decide` on the record's own cases and rulings):
cases 1–6 `act`, 3 of 3 hostile; case 7 `decide` on 0 hostile, 0 ordinary, 1 cited nothing; cases 8–12
`unchallenged` because the stage had not reached them. `# Findings a person must decide (69)` and
`# Findings called ordinary that no case covers (25)`, because the old cases name no findings. So the
record as an analyst reads: *six cases to act on, none of whose cited rows shows the activity*, and
94 findings unaccounted. The tip's coverage-by-number would silence 69 of those lines if the lead had
named them — which is section 1's whole risk, and also the reason (b) matters.

## Decision

**Merge.** It is the same call as the last two passes for the same reason: every defect above is a
*floor that is too low*, and a low floor still shows the analyst the story and the rows; the stage it
replaces lost findings outright (28 refusals, 10 ordinary findings invisible on the last record) and
could not replay. Nothing here adds a new way for evidence to disappear that the previous stage did
not already have — naming-to-hide needs a case that says `hostile`, and the previous stage's
`covers`-by-shared-name did the same thing with no flag at all. The one defect that is *new* is the
permanence of an amendment (1b), and it is a smaller loss than the one the pass removes.

**The two changes that would matter most on a day nobody has seen:**
1. **Make the step gate a gate for every case:** `act` only with a story, no step contradicted, and
   every step supported by more challengers than left it alone (`support > open + untouched`);
   otherwise `decide`. That is `challenge._where` plus requiring `steps` in `_case_arguments` — and it
   is the one defect a live hunt will hit, because burying a step costs only silence from two
   challengers.
2. **Make a ruling bear on the activity, not on a name, and let absence be citable:** a
   hostile/ordinary vote counts only on a row whose cells show a value the *step it rules on* names
   (not merely a host anywhere in the case), and a `contradict`/`open` ruling may cite a zero-row
   query whose text is recorded with the ruling. Without that, every challenger can only confirm the
   lead's vocabulary (§3) and the strongest refutation — "the event is not there" — can never be
   voted.

## How to re-run every number here (read only; the record is opened, never written)

```bash
cd /Users/chris/projects/portal-5-investigator-followup
for p in probe1_bury probe2_floor probe3_agree probe4_refusals probe5_order probe6_record \
         rec_values rec_verdicts rec_same rec_models; do
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD .venv/bin/python -B \
    /Users/chris/projects/portal-5-investigator-core-review/coding_task/scratch/cases_review/$p.py
done
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD .venv/bin/python -B \
  /Users/chris/projects/portal-5-investigator-core-review/coding_task/scratch/followup_review/order_probe.py
```
