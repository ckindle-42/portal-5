# The hunter that fits this setup — design, 2026-12-02

**Author:** OrcaCyber Ultra 1.0, lane `lane/hunt-design-ultra2`, base `6d52a089d`.
**Contract:** `coding_task/HUNT_PROBLEM_STATEMENT_R2_20261112.md` §1, §3, §5;
`coding_task/HUNT_DESIGN_ADDENDUM_20261202.md` (estate, conjunction); operator words of
2026-12-02 as quoted in `coding_task/BRIEF_HUNT_DESIGN_ULTRA_20261202.md`.
**Companion:** the full hand-hunt transcript is `docs/hunt/HUNTER_DESIGN_TRANSCRIPT_20261202.md`
(referred to below as *the transcript*); its queries live in `coding_task/scratch/hunt_ainc7/`.

Evidence discipline: every code claim carries `file:line` read at this base; every data claim
carries the query that reproduces it (the transcript's `q.py` for ainc7; inline for cloud);
inference is marked **[inferred]**. I did not run the live stack, the Pipeline, or any model —
the orchestrator owns that; §Part 3.2 hands over the exact probes.

---

# Part 1 — Review: what we have, and why does it not hunt?

## 1.1 One real hunt through the code, `hunt_start` to the case the analyst reads

Entry chain, at `6d52a089d`: Open WebUI → `security-reviewer` workspace (Inkling-2-Mini,
262 k context, 8 tool hops, `config/portal.yaml:2832-2862`) → `hunt_*` MCP tools
(`portal/modules/security/tools/review_mcp.py`) → durable job (`product_jobs.py`) → the
notables pipeline (`notables/`) → views. What follows is the walk; the right column is what a
SOC lead would ask: *what does it know, what does it throw away, what decides?*

| # | Stage | Where (`file:line`) | Knows | Throws away | What decides |
|---|---|---|---|---|---|
| 1 | Analyst calls `hunt_start(index=…)` | `review_mcp.py:249-314` | one index (or the first from `hunt_sources`, `:255`); a time window defaulting to all-time (`:283-284`) | **the rest of the estate** — one hunt = one index (the addendum's core complaint) | index choice; `judge` flag defaults **false** (`:254`) — the model judge is opt-in |
| 2 | Job + budgets | `product_jobs.py:679-734` | budget table, default `job_seconds` 1260 (`:49`), stage estimates (`:50-56`) | nothing yet | a `HuntBudget` and a stage plan that reserves seconds for later stages (`_stage_plan :303-330`) |
| 3 | Preflight | `notables/pipeline.py:41-52` via `product_jobs.py:550-568` | that the Pipeline seat answers | — | one 1-token probe to `gemma4:26b-a4b-it-qat-ctx8k-hunt` (`config/portal.yaml:2885`) |
| 4 | **Cards** (source understanding) | `run.py:454` → `cards.py` | per source: sampled fields, distinct counts, example values (`prepare_cards`), and the model's answer to `CARD_QUESTION` (`cards.py:58-78`): kind ∈ {activity, alert, measurement, other} and roles {actor, action, object, from, to, outcome} (`:34-35`) | the model sees only field *statistics* and ≤ a few example values — **no raw event sequence, no time, no cross-source view**; answers capped at 300 tokens (`:45`) | heuristics can override the model (e.g. `NUMERIC_SHARE_FOR_MEASUREMENT :49`, alert regex `:37`); `CARD_KIND_CONSUMERS :38-43` then decides which consumers ever see each source — **measurement/other sources are dropped from all later stages** |
| 5 | **Behaviours census** | `run.py:557` → `behaviours.py` | up to `BEHAVIOUR_TOTAL_EVENTS = 400_000` parsed events across the whole stage (`behaviours.py:69`), grouped into `(source, actor, action, object)` count rows (`aggregate_events :834`) | **order within a behaviour** (only `first_seen/last_seen` survive), the event's own text (one example row kept), everything beyond the 400 k census split, and any behaviour whose source was dropped at stage 4 | the read plan splits the budget across sources/windows; `GROUP BY` the role tuple decides the vocabulary |
| 6 | **Notables** (generators) | `run.py:680` → `generators.py` | behaviours + source stats | `NOTABLE_BUDGET = 300` per generator (`generators.py:31`); alert reads capped at 8 windows × 1000 events (`:32-33`) | three generators decide what is "notable": **alerts** (existing detections, `:396`), **peer_rare** (behaviour shared by few hosts/actors, `rarity :415-436`, `peer_rare :444`), **deviation** (per-source volume/shape changes, `:714` on) + `misfit` (`misfit.py:15`) and optional `similar` (embedding kNN to a knowledge store, `similar.py`) |
| 7 | Merge | `merge.py` (`merge_notables`) | the generators' notables | duplicates by content key; quotas | `MERGE_PRIORITY` (`run.py:80`) and merge weights from `PORTAL_HUNT_MERGE_WEIGHTS` (`run.py:159-198`) |
| 8 | **Relate** (cases) | `run.py` `relate_stage` (`relate.py:2511`) | notables' entities; identity-neighbour queries (`_gather :598-644`); a spine of episodes (`spine.py`) | `MAX_SEEDS = 40` notables expanded (`relate.py:49`); `MAX_EVENTS_PER_QUERY = 20` rows per pivot (`:51`); evidence preview 400 chars (`:52`) | `_union_within` (`:717`) unions events sharing entity values within a day; `build_cases` (`:2242`) scores cases by `signals = observations + flows + transitions` (`:1690`) with `CASE_WEIGHTS` all 1.0 (`:60`) — **an unbounded count a big component can inflate** |
| 9 | Judge (optional, default off) | `judge_notables.py` via `product_jobs.py:446-459` | top `LEADS_LIMIT = 10` notables / `CASE_ORDER_HEAD = 50` cases (`judge_notables.py:682`) | **every case outside the structural top-50** — never judged, never re-ordered | the 26B answers the one-word question `judge.py:37-45` ("intrusion or abnormal hands-on activity … routine operation … Answer with one word: yes or no") and the code reads p_yes from logprob mass (`_token_mass :202-224`) |
| 10 | Rerank (dev only, scoreboard) | `rerank.py:408` (`product_order`) | fusion weights chosen by leave-one-family-out (`FUSION_WEIGHTS :62`) | — | not on the product path for the analyst's view: `leads_view` uses `rerank.json` order if present (`product_jobs.py:998-1018`) |
| 11 | What the analyst reads | `hunt_leads` (`review_mcp.py:325-346`, `_lead` `product_jobs.py:1039-1055`) and `hunt_case` (`:350-372`, `case_view :1112-1151`) | rank, notable id, generator, one-line `why` (≤80 chars), one evidence query; for a case: anchor entity, score, seed/related counts, ≤2 evidence lines of ≤150 chars (`_case_evidence :1154-1162`) | the case's *story* — there is no order, no links, no hypothesis, no dead ends in the view | page byte budgets (`_page_view :918-965`) |

Stored-run reality check (the walk above, on real data): the stored botsv2 run
`P5/coding_task/scratch/hunt-universal-h1h6-e1ee6032c/botsv2/` has 625 notables and 46 cases;
**case 1** is a single-member case anchored `172.31.6.251`, score 16.18, whose entire evidence
is one `stream:icmp` raw JSON blob (`{"endtime":…,"bytes":584,"src_ip":"172.3…`). Case 2 is
`auditd` root-login lines. The analyst's "case" is a bucket with one unexplained line — not a
vector, not a story, not checkable claims about an actor. (Reproduce:
`python3 -c "import json; cs=json.load(open('<that dir>/cases.json'))['cases']; print(len(cs)); [print(c['score'], len(c['seed_notables'])+len(c['related_notables']), c['anchor_entity'], c['evidence'][0]['line'][:80]) for c in cs[:3]]"`.)

Two wiring facts that shape everything after:

- **The verdict loop is unwired.** `notables/verdicts.py:226 record_verdict` has no product-path
  caller (verified by grep: only the *review service's* separate `record_verdict`
  `core/review/service.py:280,469` is called, from `review_verdict`). The hunt's own learning
  table is never written.
- **The investigator that pivots exists but is dead code on the product path.**
  `hunt/investigate.py` is imported only by the older `jobs.py`, which the product path uses
  only for `compact`; `bully/investigation_pivot.py` is scripts-only (census in
  `BULLY_CROGL_LESSONS_AND_FACTS_20261008.md` A2).

## 1.2 One attack hunted by hand, from raw events (summary; full log in the transcript)

I hunted `ainc7` (AInception SL300 variant 7: one Windows domain — dc, mail, apps, media, ca,
20 workstations — plus three Linux servers; 2.94 M events, Oct 29 – Nov 5) blind as to where,
when, who and how, from raw events only. The hunt's own view could not select the labels
column; labels were first read after the chain was closed. Disclosures (they matter): I had
seen `ainc7.meta.json`'s list of attack *tool families* at setup (Hydra, Responder, BloodHound,
meterpreter…) — tool kinds, not instances; and my live log's times rendered in the session
timezone, caught and corrected during scoring. Every move, query, dead end and belief change
is in the transcript.

The chain, in one screen (all times UTC, all from raw events):

> **08:50** `pv1c2.radio.bnhq7.rotso` (192.168.2.11 — a host in a *different DNS zone*, absent
> from the office corpus) authenticates to `media.office` as local account **`servicetech`**
> (NTLM type 3), PsExec-style staging (`cmd /Q /c cd \ 1> \\127.0.0.1\ADMIN$\__<epoch>`),
> downloads `update_2.exe` from `http://25.18.17.86:81/` → `C:\Temp\wupdate.exe`. **09:12**
> service installed (System 7045, by servicetech; named-pipe `bspdwe` check) — session now
> SYSTEM. **09:33** full local account/group enumeration (4798/4799) + null session at the DC
> (ANONYMOUS LOGON; no follow-on). **10:07** encoded PowerShell cradle; **10:36** `update_2.exe`
> re-run. **11:20–11:47** nmap-7.70 unpacked to `C:\Temp` and `C:\vmtools`, vcredist/winpcap
> installed, port checks 61616 and 22/445 against 192.168.4.5. **12:19–12:26** 512-ping sweep
> of 192.168.4.0/24. **13:06** `l_test.exe all -oJ`. **13:17** SSH username/password guessing
> from media against `ns`/`monitor`/`fw1` (~1,040 failures, usernames = media's *local Windows
> accounts*) — no success. Dead ends recorded: no successful SSH, no sudo on Linux, the monitor
> web app clean, `king` benign, and the estate's biggest anomaly — the Nov-4 `mail.office`
> build, 237 k events/day — is infrastructure.

Scored against the labels (transcript's table): 6 of 27 label families on the primary host hit
with direct evidence, 3 partial, 18 missed — I bounded the hunt at 13:39 and did not enumerate
the 31-host spread or the credential-harvesting tail. The chain's first event (08:50) precedes
the corpus's first labelled event (09:40) by 50 minutes.

What carried it, compressed to three sentences. **The seed was not rarity**: the spray is
0.035% of events and the estate's loudest anomaly (the mail build) is benign. The seed was a
**cross-frame conjunction with meaning** — Windows-shaped usernames at Linux SSH from a
server-subnet IP, found by reading a 2,428-line source in full. Everything after the seed was
**identity joins and a timeline read** (IP→host via the DC's machine-account logons;
account→host; host→zone; then the host's process story in order), each step a bounded query
whose result — hit, miss, or not observable — was written down.

## 1.3 The two side by side, on the same rows

| My move (transcript §) | What the product has | What it lacks |
|---|---|---|
| 0 Orient: estate shape, subnets, host map, day volumes | cards stage (`run.py:454`): kind + role fields per source | an **estate map**: which values are subnets/hosts/zones, what talks to what, what "new" means here. Cards know a source; nothing knows the estate |
| 1–2 Event-ID census, logon sources/types | behaviours census (`run.py:557`) counts everything into `(source, actor, action, object)` rows | the census **cannot ask a question** — it has no notion of "4625 is absent", "type 2 logons are rare here", "this source IP is in the server subnet". It counts; it does not read |
| 3 Process census, odd tools in wrong places | peer_rare ranks behaviours by host/actor share (`generators.py:415-514`) | **meaning of place**: `nslookup` on a mail server vs mailrelay is a *context* fact; peer_rare sees only how many hosts share the behaviour. 512 pings in 7 min on one host is not rare in kind — ping runs elsewhere too |
| 4 Web surface check (dead end recorded) | alerts generator reads existing detections only (`generators.py:396`) | a *negative result with content*: "the only web app is clean" is a fact the case should carry; the pipeline drops uninteresting reads |
| 5 **The seed**: read auth.log fully, see the meaning of the username list | nothing. No stage reads a small source end-to-end and asks what its lines *mean* | **the entire move**. The usernames are ordinary Windows accounts; the failures are ordinary failures; the conjunction is the detection — and no generator, judge prompt, or case builder can express "values of class X from world A appearing in world B's role field" |
| 6 Join IP→host across three sources | relate's identity queries join a *seed notable's* entity values (`relate.py:598`) | joins only **within a run's seeds** (40 of 300+ notables, `:49`), only ± a seed window, and only to *attach members to a bucket* — never to resolve "who is this IP?" as a question with an answer |
| 7 Read the host's process timeline in order | behaviours aggregate to counts; notables carry first/last seen only | **order as evidence**: the story (staging → service → enumeration → tooling → sweep → guessing) is *in* the timestamps; the pipeline's unit of evidence has no sequence, so the story cannot exist even in principle |
| 8–9 DC view, entry-point resolution, zone bridging | `_union_within` merges same-value events within a day (`relate.py:717`) | directed, *questioned* pivots: "what did the DC see from media?", "what is 192.168.2.11?" — each with a recorded answer. The union answers nothing; it accumulates |
| 10–12 Dead ends kept as case content | coverage receipts only (`censored`, `unavailable:*`) | per-hypothesis dead ends ("no Accepted SSH anywhere") — the difference between a hedged and an assertive case |
| The case I wrote | `case_view` (`product_jobs.py:1112`) | a chain, an entry point, an attribution path, and a recommended action. The analyst gets an anchor + counts + 2 lines |

### The root cause, in one paragraph

Every stage of the pipeline answers "how unusual is this, compared to what I have counted?" —
cards classify, the census counts, peer_rare and deviation rank by share and by change, relate
unions what shares values, the judge is asked one yes/no question about a bucket of odd
things. Nowhere is there a representation of *what an event means*, *what would follow if it
were malicious*, or *what would follow if it were ordinary* — so nowhere can the system ask a
question whose answer would distinguish the two, and nowhere can a sequence be evidence. The
operator's sentence — "the model doesn't have enough data to know if this then that" — is the
engineering statement: **the pipeline never gives anything a before-and-after on an entity,
and never asks a discriminating question, so no amount of ranking or judging can reconstruct
a chain.** On ainc7 the decisive fact was not rare, not loud, and not an alert: it was
*meaningful* (Windows account names being guessed at Linux SSH from a server IP), and meaning
has no slot in the notables schema.

**What would prove this wrong:** an implementation that keeps the current census/rank/judge
skeleton and recovers ≥50% of quiet steps on two unseen estates without adding a
meaning/question/sequence representation anywhere — specifically, any combination of weights,
quotas, prompts or LOFO calibration over the existing stages achieving it. The falsifier runs
on data: the scoreboard of Part 3.4, quiet-step recall, LOFO, on `ainc7` + `cloudobs_aws` +
`botsv2`. **I went and looked:** the measured history says the opposite has happened every
time it was tried — R1 (statistics alone) failed on botsv2 with 0/4 scenarios; R2/notables
surfaces 13 of 55 labelled steps of which nine are one loud scan; U1 tried 6,560 weight sets
and none held across three networks; the orchestrator's hunt2 v3–v5 (pure connection rarity,
`P5/coding_task/scratch/hunt2/`) got botsv3's first answer 39th and ainc7's first quiet trail
90th while santos's case 1 swallowed 28 of 50 trails at 11% attack events. Confirmed, with one
refinement: it is not that ranking is useless — ranking is what *chooses what to read first*
— it is that ranking is the **entire** decision path, and nothing downstream can recover what
ranking alone cannot express.

### The orchestrator's rejection of my four seed shapes, and test 5.1 — was it right?

**The rejection was right, and I should have seen it myself.** My four seeds
(success-after-failure-burst, write-then-fetch, identity-transition, egress-shape) were
generalizations of *one* attack family — the WordPress-intranet chain of the AIT/kyoushi
networks I had just hunted by hand. Each encodes a shape I saw there. On ainc7, seed 1 and 2
would never fire (no web scan, no upload-then-fetch; the entry was PsExec with a harvested
local account), seed 3 (identity-transition) would fire on `su`-like transitions that do not
exist in this corpus's shape, and seed 4 would fire on the 61613 channel — 1 of 4, by luck of
this dataset. "Structural" was a claim I made about my own patterns; the orchestrator's word
for the same thing — hand-written — is the accurate one. The ainc7 seed (a cross-frame
value-class conjunction on a fully-read small source) is not in my seed list; that is the
disproof.

**Test 5.1's result (3 of 19 quiet steps) did not falsify the pivot primitive — but it
falsified my replay design, and the distinction matters for what follows.** Three causes were
conflated in that test: (1) a fixed ±30-minute window — the ainc7 chain spans 5.5 hours, the
kyoushi chain ~2; a hunter's window follows the story (it widens when the trail thins), it is
not a constant; (2) a single seed (the labelled webshell upload) — no seed diversity, so a
chain that started elsewhere had no entry; (3) **the rows were not there**: the stored runs'
read stores were census-sampled (the loss table: 11 of 55 labelled steps ever read), so no
pivot could find what no read had retained. My ainc7 hunt used exactly
before/after-on-shared-entity pivots — with adaptive windows, a rich entity set (account AND
host AND IP AND process AND path), and the full corpus reachable — and recovered the chain.
The primitive stands; the constant-window, single-seed, sampled-store replay was the wrong
experiment, and its "stop" verdict on the design was over-read — by me, in the doc that
proposed it, as much as by the test.

---

# Part 2 — The design

## 2.1 Three designs that differ in kind

**A. The investigating model (code serves facts, model asks and reads).** A local model runs
a bounded investigation loop: it is handed candidate "cards" (compact facts + example rows),
states what each would mean (malicious and ordinary), names the discriminating check, the code
executes it against the store and returns rows, the model revises. Code owns every fact, every
budget, every claim check. *Strength:* this is what I actually did on ainc7 and what the
operator describes ("if this and that and that"). *Weakness:* the model must read and reason
reliably per call; the 26B judge already flips identical evidence (0.9995 vs 0.0158 on the
same `sudo` line) — but that flip happened under an itemwise one-word prompt with no contrast
and no tool answers, which is the *worst* way to use it, not a property of the model.

**B. Learned from labelled attacks (a detector over learned features).** Train/calibrate
generators, weights and a judge head on the labelled corpus (kyoushi/santos/russell/
cloudobs/botsv2 + attack-data), LOFO-gated. *Strength:* the labels are rich (per-line on the
Linux families, per-event on cloud) and the R2 contract already demands they build the
product. *Weakness:* our own history is the counterargument — U1's 6,560 weight sets held on
no unseen family; the label families are attack-*script* families (three networks running the
same generator), so "learned" collapses to "fitted"; and the no-signatures rule bars anything
whose features are attack shapes. Labels can *order* effort (which checks pay off) but cannot
*be* the detection without becoming the signature list we are forbidden to write.

**C. Narrate-then-contradict (not previously considered here).** Give the model the *readable
set* — every source small enough to read whole (on ainc7: auth.log 2,428 lines, PowerShell
~139, System-on-Linux 20 k, apache 147 k…) — and have it narrate each source's day in plain
language ("who did what, what was routine, what was odd and why"). Then a second pass looks
for **contradictions and conjunctions across narratives**: "the auth narrative says guessing
from a server IP; the estate map says servers don't originate SSH; the Windows narrative says
those usernames are media's local accounts." Candidates are born from the narratives, not from
statistics. *Strength:* it is the closest mechanical analogue of the ainc7 seed — the
detection *was* a reading act on a small source; it needs no pattern list at all, and it puts
the model's general knowledge of what logs *mean* exactly where it is strong (reading text)
and nowhere else. *Weakness:* narration cost scales with readable volume; hallucination risk
(a narrated "fact" with no row must be checkable); and it cannot follow long trails alone —
narratives are per-source, not per-story.

**Chosen: A, with C's reading stage as its seed generator and B demoted to priors.** The loop
is A's (model proposes meaning and checks; code executes and verifies); the *candidates* enter
the loop from two places — C's narration of the readable set, and structural conjunctions
computed from the estate summary (Part 2.2); B supplies only ordering priors (which candidate
kinds and which check kinds historically paid off, LOFO-gated, provenance-stamped) and is
never a gate. What would change my mind: if the narration stage proves too expensive or too
hallucination-prone on the readable set of a real estate (measured: narration of ainc7's
readable set at the 26B's tokens/sec), or if the model's proposed checks prove no better than
mechanical pivots at recovering chains (measurable: the check-payoff ledger of Part 2.3 on
labelled families) — then A degrades to "C for seeds + mechanical pivots", which is still
viable; if *that* fails, the honest answer is that a 26B cannot drive this loop and the seat
question reopens (Part 3.5).

## 2.2 Where a hunt starts with no hint — on millions of events, without attack patterns, without trusting rarity

Every attempt has died here, so this is stated as a mechanism, not a wish. A hunter with no
hint has exactly three resources, and the design names where each lives:

1. **The estate summary** (computed, minutes, no model): per index × sourcetype — volume, span,
   field-shape census (the cards stage's facts, kept), the **entity vocabularies** (which
   values appear in which role-ish fields), the **estate map** (subnet→host→zone resolutions
   learned from logs that name both, e.g. Sysmon `SourceHostname`+`SourceIp`, DHCP, DNS;
   machine-account logons as IP resolvers), **first-seen tables** per entity kind
   (host, account, account→host pair, process, path, src→dst pair), pair-frequency tables,
   and per-source pattern counts.
2. **The readable set** (computed, then *read* by the model): every source whose whole day fits
   a model context — on ainc7 that is auth.log (2,428 lines), PowerShell logs (~139),
   apache error_log (25), `other` (611): ~3,200 lines ≈ a handful of 8k-context calls; on
   botsv2 the small Windows artifact sources play this role. Big sources are **never**
   narrated; they exist to be *queried by entity* during the loop.
3. **General knowledge of computers and attackers** — in the model, applied only to *reading*
   and to *choosing checks*, never as an assertion (Part 2.4 draws the line).

**The cold start asks four questions of resources 1+2 and treats every answer as a question
for the model, never as a detection.** The questions are epistemics, not attack shapes —
they contain no nouns about attacks and are the same on any estate:

- **Q1 Who is new?** first-seen entities from the summary tables (a host, account, pair,
  process or path doing something for the first time in the window, with its age and peers).
- **Q2 Who changed role?** an entity acting outside the class of action its place implies —
  origin mismatches (a server-subnet IP originating SSH), class mismatches (a service account
  with interactive logons), direction reversals (a client suddenly listening).
- **Q3 What repeats with variation?** bursts, fan-outs, repeated failures, same-shape
  sequences at abnormal cadence — repetition that a working system would not sustain.
- **Q4 What crosses worlds?** a value, or a *class* of values, appearing in a source kind or
  role field where that class never appears (Windows account names in Linux logs; internal
  IPs in external DNS; a zone-A hostname resolving zone-B paths).

Candidates are **conjunctions, not single answers**: a Q-answer alone is noise; the candidate
score is how many *independent* Q-answers stack on one entity set (the addendum's
"A and B and C"). The model then triages (Part 2.3): for each candidate card it must state
the malicious reading, the ordinary reading, and the one check that distinguishes them.

**Shown on real rows, estate 1 — ainc7** (queries in the transcript; labels were not read at
hunt time):

- The readable set includes auth.log in full. Q3 (repetition) on it: 1,040 failed SSH
  passwords from one source, 13:17 UTC — *not* remarkable in volume (0.035% of the estate).
- Q2 (role) on the same rows: the source `192.168.4.12` resolves (estate map, from the DC's
  `MEDIA$` machine-account logons) to `media.office` — a **server**, and servers do not
  originate SSH here (estate normal: `.4.x` servers are destinations; all 279 outbound SSH
  connections in Sysmon are media's own).
- Q4 (crossing) on the same rows: the guessed names — `operator-pv1/2/3`, `defaultaccount`,
  `dwm-1`, `umfd-0/1`, `localadministrator`, `servicetech` — are **Windows local-account
  names** (a value class), being replayed at **Linux** SSH. The value-class crossing is
  computable without knowing what any of the names means: the class is learned from the
  estate summary (those exact names exist as `TargetUserName`s in media's Security log) and
  the crossing is "a value from source-kind A's role vocabulary appears in source-kind B's
  role field".
- **Candidate card = Q3 ∧ Q2 ∧ Q4 on one entity set** (media). Nothing in the card says
  "SSH guessing", "Hydra", or "password spray". The model reads it and supplies the meaning.

**Shown on real rows, estate 2 — cloudobs_aws** (159,688 CloudTrail events, 572 actors;
queries inline in this section's scratch, labels not read):

- Q1/Q3: `StopLogging` ×31 clustered in 65 minutes (2024-11-14 17:07–18:12) by the root
  principal — repetition of a state-changing action at abnormal cadence.
- Q1: `CreateUser`/`CreateAccessKey`/`AttachUserPolicy` firsts on 2024-10-07 — new state
  changers by an actor whose history lacks them.
- Q3 (negative example, kept for honesty): `RegisterManagedInstance` ×571 from a single
  source IP looks like a burst at first read — by day it is a *recurring* operation spread
  over 16 days (2024-10-03: 100, 11-25: 116, 2025-01-07: 71 …) with two `aws-sdk-go`
  user agents — an SSM-style fleet agent, and the *daily* cadence is what says so. This is
  the cold start's cadence question doing its job: repetition across months is routine;
  repetition within an hour is not. (Correction logged: an earlier draft of this section
  called it a one-day burst; the by-day query disproved that — the doc records the
  instrument lesson, not the mistake.)
- Q2 (estate-specific, and a finding about the corpus itself): `userIdentity.arn` collapses to
  `root` for 152 k events (42 k AWSService, 42 k Root, 8 k Root-with-session) — so role
  resolution must fall back to `sessionIssuer` + `sourceIPAddress`; an engine that trusted
  the principal field would see "one actor did everything", which is exactly the collapse
  that makes cloud hunts fail. (Queries: `coding_task/scratch/hunt_ainc7/cloud_coldstart.py`,
  which also verifies the corpus is **not chronologically sorted** — so "first-seen" must be
  a true `min(day)`, never file order, a lesson the script itself taught this document; and
  60,292 of 159,688 raw rows are unparsable as JSON — instrument faults to fix before any
  cloud score is quoted.)

Neither estate's candidates required an attack noun, an indicator, or a threshold tuned to a
corpus. The only constants above are the four questions and "how many independent answers
stack" — and the questions are the same ones a SOC analyst asks of an unfamiliar estate on
day one, which is the only defense of "not a signature list" that survives review: **a
signature list answers "does X look like attack A?"; Q1–Q4 answer "what here is new, out of
place, abnormally repetitive, or crossing worlds?" — asked identically of a stock exchange
and a kindergarten.**

**Budget shape of the cold start** (numbers for the 26B seat at `config/portal.yaml:2871`:
8,192-token context, temperature 0, batching up to 8): estate summary ≈ 0 model calls (Splunk
`tstats`/accelerated counts, or DuckDB over on-disk: the ainc7 summary queries in the
transcript each ran in seconds); readable-set narration ≈ `readable_lines / 6k` calls (ainc7:
~5 calls); candidate triage ≈ 20–40 calls for the top candidates. **The cold start is tens of
model calls and minutes of compute — not the census's 400 k-event read** — because reading
*small things fully* and *asking four questions of computed facts* replaces reading
everything shallowly.

## 2.3 The loop

### The case file (one object per line of enquiry, persisted as `lines/<id>.json` + a run ledger)

```
Case = {
  case_id, opened_at, estate: [index…], window: [start, end],
  candidate: { card, questions: [Q1|Q2|Q3|Q4…], stack_n },     # from the cold start
  entities: { value → {kind, resolved_to, first_seen, roles_seen_in[]} },
  hypotheses: [ { id, statement, class: malicious | ordinary | instrument,
                  status: open | supported | refuted | not_observable,
                  distinguishing_checks: [check_id…] } ],
  chain: [ Step… ],                                              # ordered, linked
  checks: { check_id → { question, query, rows, outcome: hit | miss | not_observable,
                          error } },                             # the ledger, dead ends included
  verdict: { class: attack | benign | unsure | instrument_fault, p, deciding_facts,
              untested_but_testable: […] },
  budget: { model_calls, query_seconds, rows_read }
}
Step = { t, source_id, what (normalized words), entities (role:value…),
         evidence: [verbatim row + the literal query that reproduces it],
         link: { kind: same_entity | same_host | temporal_after | role_transition
                        | value_class_crossing | resolution, fact },
         check_id }                                              # every step was asked for
```

The analyst-facing `hunt_case` renders exactly this: the chain in order, each step's evidence
and link, the hypotheses with their statuses, the dead ends, the verdict and what is missing.
Nothing in the view is a model assertion without a check id.

### The tools (internal, code-owned, budget-enforced; the analyst's MCP surface stays `hunt_*`)

| tool | input → output | notes |
|---|---|---|
| `estate_summary(indexes, window)` | per-index/sourcetype cards + vocabularies + estate map + first-seen + pair tables | `tstats`-class queries; incremental cache; 0 model calls |
| `readable_set(indexes, window, budget)` | the small sources' full text, chunked | feeds NARRATE; bounded by bytes, not by source count |
| `query(entity|value, sources?, window?, limit)` | verbatim rows + the literal search | the only raw-row reader; entity-scoped, row-capped, censored-coverage receipt (the existing executor discipline, `executor.py`, kept) |
| `resolve(value)` | the estate-map entry: host/subnet/zone/account/class | joins the sources that name both (machine-account logons, SourceHostname+SourceIp, DNS, DHCP) |
| `value_class(value)` | which role vocabularies contain the value | the Q4 primitive |
| `first_seen(kind, value)` | age, peers, prior occurrences | the Q1 primitive |
| `pairs(kind)` | frequency table | the Q2/Q3 substrate |
| `timeline(entity, window)` | ordered events across sources | the story reader |
| `model(prompt_kind, payload)` | the seat's answer | every call logged; the only model door |

Every tool result is JSON with a receipt (rows read, capped, censored, cost) — the honesty
layer the current pipeline already has (`receipt.py`, `progress.json`) is kept wholesale.

### The prompts (verbatim, for the 26B; each ≤ ~6k tokens in, ≤ 400 out)

**NARRATE** (per readable-set chunk; temperature 0; output JSON):

```
You are reading a security log source from an estate you do not know. Below is the whole
source for the window, in order. Report, as JSON: {"routine": "one sentence on what this
source normally records", "events": [{"t": "...", "what": "what happened, in plain words",
"who": "actor or origin if named", "odd": "why this line stands out from the source's own
routine, or empty"}]}. Mark a line odd only by comparison with the other lines in this
source, not by any rule. Do not name attack tools or techniques; describe what the lines say.

SOURCE <name> (<n> lines):
<lines>
```

**TRIAGE** (per candidate card):

```
You are a threat hunter triaging one candidate from an estate summary. The candidate was
raised because these independent structural facts stacked (no rule matched; these are
questions the engine asks of any estate):
<card: the Q-answers with counts and 3 example rows each>
State, as JSON: {"malicious": "if this were an attack, what would be happening — one
sentence", "ordinary": "the most plausible innocent explanation — one sentence", "checks":
[up to 5 checks, each {"question": "...", "tool": "query|resolve|value_class|first_seen|
timeline", "args": {...}, "distinguishes": "which hypothesis this check separates"}]}.
Prefer checks whose result differs between the two explanations. Do not assert facts; you
are choosing questions.
```

**REVISE** (after checks return; same shape as TRIAGE, plus the check results verbatim):

```
The checks you asked for returned: <check results with rows and outcomes, including misses>.
Revise: {"hypotheses": [{"statement": "...", "class": "malicious|ordinary|instrument",
"status": "supported|refuted|open|not_observable", "because": "which check outcome"}],
"next_checks": [...], "confidence": 0-1}. If an ordinary explanation now fits better, say so.
```

**CLASSIFY** (once per case, at stop):

```
Below is one case: the candidate, every check with its outcome (hits and misses), and the
chain of steps each check produced. Two matched non-cases from the same estate — candidates
that resolved as ordinary — are included for contrast. Decide, as JSON: {"verdict":
"attack|benign|unsure|instrument_fault", "p": 0-1, "deciding_facts": ["the specific check
outcomes that decided it"], "missing": "what you could not see and would want"}.
Judge the ordinary explanation as hard as the malicious one: a case is attack only if a
specific check outcome is incompatible with the ordinary explanation.

CASE: <case file>
CONTRAST NON-CASES: <two resolved-benign case files>
```

**NAME** (once per confirmed case): render the chain as the analyst-facing vector (cosmetic,
cacheable by chain signature).

### How hypotheses live and die

Raised: by TRIAGE (one malicious + one ordinary per candidate, mandatory — a candidate whose
ordinary twin cannot be stated is returned for re-triage, not scored). Tested: only by checks
the code executes; a hypothesis changes status only on a check outcome (`supported` /
`refuted`), and `not_observable` only when the estate summary proves no source can answer
(that is a first-class fact, not a failure). Dropped: when its distinguishing checks all
returned and none separates it — the case records it as unresolved, and an unresolved
malicious hypothesis with an unresolved ordinary twin yields `unsure`, never `attack`.

**Ordinary explanations are tested as hard as malicious ones, by construction**: the TRIAGE
contract requires the ordinary sentence and the checks that *separate*; CLASSIFY requires an
incompatible-with-ordinary check outcome to say attack; and the contrast non-cases shown to
CLASSIFY are drawn from the same run's resolved-benign candidates (the ainc7 equivalents:
the mail build, `king`'s conhost, mailrelay's monitoring trio).

### When it stops, and how claims are checked

Per case: the pivot budget (default 12 checks) is exhausted; or two consecutive REVISE rounds
add no check outcome that changes any hypothesis; or all hypotheses are terminal. Per run:
the estate budget (model calls, query seconds, wall clock) or the analyst's cancel. **Every
claim in the verdict must cite a check id whose outcome is `hit`;** the writer (code) drops
model sentences that cite nothing, and logs them as `unused_model_text`. Chain links are
re-verified at CLASSIFY time by re-running each link's fact query (shared entity, order in
time) — a link that no longer reproduces marks the step refuted but keeps it in the file.

## 2.4 Where general knowledge of computers and attackers lives

Three homes, one line:

1. **The model's weights** (arrived with training; not estate-fitted; not in the repo). This
   is where "failed SSH passwords from one source means guessing", "an ADMIN$-redirect
   cmd means remote execution staging", "Windows local-account names don't belong in Linux
   logs" live. It is exercised only as *reading* (NARRATE) and *question-choosing*
   (TRIAGE/REVISE), always under code verification, never as an assertion.
2. **The estate summary** (computed, per run, cached). This is where "servers don't originate
   SSH *here*", "mailrelay's monitoring trio is normal *here*", "those account names are
   media's local accounts *here*" live — learned from the data in minutes, stated with
   counts, thrown away with the estate.
3. **Learned priors from labels and verdicts** (Part 2.6). This is where "check-kind X has
   paid off historically on source-kind Y" lives — ordering only, LOFO-gated,
   provenance-stamped.

**The line against a signature list, checkable by a reviewer:**
(a) no attack noun, tool name, port, path, regex or threshold keyed to attack behavior may
appear in `portal/` decision code — the standing crutch audit greps for it (today's
`cards.py:37` FAST_ALERT regex and `judge.py:37-45`'s example list ("scanning, exploitation,
credential abuse…") sit exactly on this line and are removed by this design: the NARRATE
prompt explicitly forbids naming attack tools, and TRIAGE asks for readings, not matches);
(b) prompts may state the *epistemic task* (state a malicious and an ordinary explanation;
choose separating checks) but may not enumerate attack types; (c) nothing learned from
labelled data may *gate* a candidate or check — priors order, code decides by outcome;
(d) every learned artifact records provenance, and the family under test is excluded
(the R2 truth-leak rule, `c082c808`'s lesson). If a reviewer can grep a noun list out of the
decision path, or find a gate keyed to labelled families, the design has been violated.

## 2.5 Splunk: the estate, crossing indexes, precomputed vs live, normal, missing sources

- **Estate, not index.** `hunt_start(indexes=[…], window)` takes a set (default: every index
  the analyst's role can read, from `hunt_sources`' inventory — today `review_mcp.py:236-243`
  already enumerates them via `| tstats count … by index`); a hunt with no explicit set is an
  estate hunt. Facts, rarity, first-seen and vocabularies are measured across the whole set
  (the addendum's fixed requirement); the readable set and the candidate pool are estate-wide.
  Cross-index entity joins are value joins through role fields the cards learned per
  sourcetype, plus the resolvers (`resolve`) that stitch IP↔host↔zone↔account across indexes
  — on the ainc7 shape, the chain's decisive joins were exactly cross-"index" (auth.log ↔
  Sysmon ↔ Security), and every one is a value+role join, not a schema identity.
- **Precomputed (per estate, cached, incremental):** the summary tables (vocabularies,
  first-seen, pairs, estate map), the readable set snapshot, and prior-run case files.
  Refresh is a summary pass over new time only. **A measured constraint, not a hope**
  (`docs/hunt/SPLUNK_REALISM_AND_SETUP.md` §1, lab Splunk 10.2.5): `tstats` sees only
  index-time fields — card role fields are search-time extractions and returned **0 rows**
  to `tstats … by <field>` probes; a search-time `stats` over all of botsv2 (226.3 M events)
  costs **~2 h**; CIM is installed but **0 of 36 data models are accelerated** in the lab.
  Consequences the design accepts: (a) the summary's first-seen/vocabulary tables are built
  from `tstats`-visible fields (`host`, `source`, `sourcetype`, index-time extractions where
  they exist) plus **bounded sampled scans** whose sampling error is stated on every card —
  never from a full-index search-time aggregation; (b) Q4's value-class crossing is *not*
  precomputed on Splunk — it is computed per candidate over that candidate's own bounded
  reads (the ainc7 card's "guessed names ∈ media's TargetUserName vocabulary" is a per-host
  query, not an estate scan); (c) per-entity loop queries remain fast (the entity terms are
  the search), which is the whole reason the loop queries by entity and never scans.
- **Live (per loop):** every check — entity-scoped searches with the existing budget/censor/
  receipt executor discipline. Nothing in the loop scans an index; it queries entities.
- **How normal is learned:** the first-seen and pair tables *are* the normal model — "what
  has ever happened here" — plus NARRATE's per-source routine sentence and the resolved-benign
  case pool. On a new estate this is one summary pass plus one readable-set pass: minutes of
  compute and a handful of model calls. Environment-specific normal (forwarders, cron, the
  mail build, mailrelay's trio) is absorbed by the ordinary-hypothesis path and by benign
  memory (Part 2.6), not by a stoplist.
- **When a log source is missing:** the estate summary records, per question type, which
  sources *can* answer it; a check that no live source can answer returns `not_observable`
  and the case says so in `missing` (the transcript's DNS/mail line is exactly this shape).
  A whole missing source degrades specific check kinds — e.g. no process telemetry means no
  staging/tradecraft checks — and the verdict's `p` is capped accordingly, visibly.

## 2.6 How verdicts and labelled data improve the next hunt without fitting to one dataset

One store, four kinds of rows, all with provenance (family, run, date, model seat):

1. **Check-payoff table**: (check-kind, source-kind pair) → hit/miss/not-observable counts,
   measured on labelled episodes of the build families *and* on analyst verdicts. Use:
   ordering the checks TRIAGE may propose (a check kind with a history of misses on this
   source kind is proposed later, never barred — barring is a gate).
2. **Candidate-kind priors**: which Q-stacks have historically resolved as attack vs benign,
   per estate kind. Use: candidate ordering in the cold start.
3. **Benign memory**: resolved-benign case signatures (candidate card + resolving check) —
   the same card on the next run opens with its prior verdict attached and needs one
   confirming check, not a full loop. This is what makes the mail build and `king` cheap the
   second week. Analyst verdicts (via `hunt_case`'s verdict action — wiring the currently
   uncalled `record_verdict`, `notables/verdicts.py:226`) enter here.
4. **Instrument-fault memory**: `instrument_fault` verdicts (sampled reads, duplicate
   records, broken keys — three of our past "wins" were these) attach to the *source*, so a
   known-faulty source's claims carry a stated discount.

Anti-fitting rules, enforced in code: LOFO — every prior is excluded for the family under
test at run time (the store records exclusions per run, per R2 rule 3); priors only *order*;
a prior that helps its own family and hurts another in LOFO is rejected by the scoreboard's
per-family display (R2 rule 5). Cold runs (empty store) are always scored beside informed
runs; the maturing metric is the delta, and a cold run that cannot find the chain at all
means the priors are doing detection they were forbidden to do.

## 2.7 The ainc7 hunt, replayed as the designed system (me as the model, on real tool outputs)

Conventions: **[C]** = code turn, no model. **[M]** = model turn — marked **26B-plausible** or
**26B-doubtful** for the `gemma4:26b-a4b-it-qat-ctx8k-hunt` seat. Every tool output below is
real (the transcript's queries); "me as the model" means I wrote what the seat would have to
produce, with the constraint that every assertion I emit must be checkable from the payload I
was shown.

| # | Turn | Payload → output | Feasibility |
|---|---|---|---|
| 1 | **[C]** `estate_summary(all 15 kinds, window)` | cards per source; estate map (192.168.3.x=workstations, .4.x=servers, MEDIA$↔.4.12, …); first-seen tables; pair tables; vocabularies (Security role fields incl. `TargetUserName` universe; auth.log role fields) | — |
| 2 | **[C]** `readable_set` | auth.log (2,428 lines), PowerShell (139), apache error_log (25), `other` (611) — ~4 chunks | — |
| 3 | **[M]** NARRATE ×4 | auth.log chunk containing 13:17 UTC returns `{"routine":"cron root sessions and occasional sshd disconnects","events":[…, {"t":"13:17:18","what":"many failed SSH logons for unknown users, all from one address, within seconds","who":"192.168.4.12","odd":"same source, dozens of distinct user names, faster than a person types"}, …]}` | **26B-plausible** — oddness *by comparison with the same source's other lines* is exactly in-range; note the prompt forbids naming tools, and this answer names none |
| 4 | **[C]** candidate construction | Q3: 1,040 failed-SSH from one source (repetition w/ variation); Q2: source resolves to `media.office`, and the pair table says servers are SSH *destinations* only; Q4: the guessed names ∈ media's `TargetUserName` vocabulary (value-class crossing). **stack=3** | — |
| 5 | **[M]** TRIAGE the card | malicious: "an actor with an inventory of this estate's account names is trying them against the Linux hosts"; ordinary: "a misconfigured inventory/monitoring script pointed at the wrong hosts with a stale account list"; checks: `resolve(192.168.4.12)`; `timeline(media, 08:00–14:00)`; `first_seen(pair: media→ns:22)`; `value_class(guess-list vs Security vocab, exact overlap count)` | **26B-plausible**; the check *menu* in the prompt is what keeps the proposal quality up — free-form "what would you check" is where a small model drifts (marked doubtful without the menu) |
| 6 | **[C]** checks 1–4 | resolve → `MEDIA$` machine account (media = a server); timeline → the 08:50 PsExec staging, 09:12 7045 service by `servicetech`, 09:33 account/group enumeration, 10:07 encoded cradle, 11:20–11:47 nmap kit, 12:19 ping sweep; first_seen(pair) → never before; value_class → 100% of the distinct guessed names exist in media's local-account vocabulary | — |
| 7 | **[M]** REVISE | malicious `supported` (staging → service → enumeration → tooling precede the guessing; the account list is *this host's* local accounts); ordinary `refuted` (a monitoring script does not install a service as a local account after downloading a payload from a raw IP — cites check outcomes 7045 + cradle); next: `query(Security, media, TargetUserName=servicetech, IpAddress=*)`, `resolve(192.168.2.11)` | **26B-plausible** — the payload is 4 compact check results; the reasoning is one implication each |
| 8 | **[C]** checks 5–7 | servicetech type-3 NTLM logons from 192.168.2.11 starting 08:50; resolve → `pv1c2.radio.bnhq7.rotso` (a *different DNS zone*, no other presence); `query(auth.log, 'Accepted')` → **miss** (no successful SSH anywhere); DC timeline ← media → ANONYMOUS LOGON (09:33, no follow-on), 4625 `anonymous` (13:00) | — |
| 9 | **[M]** REVISE | entry path named (radio-zone host → local service account → PsExec → SYSTEM); "no Linux compromise" recorded as a *fact the case carries*; next: sweep other hosts for the staging shape (`C:\Temp` writes, 7045s by new principals) | **26B-plausible** |
| 10 | **[C]** checks 8–10 | `C:\Temp\*` write/execute rows and 7045-by-unusual-principal across the estate; Sysmon EID 3 for `192.168.2.*` → the 61613 channel, ~117 k connections 13:45–14:29 via `apps.office` | — |
| 11 | **[M]** REVISE → stop | hypotheses terminal; budget 10/12 checks; proposes CLASSIFY | **26B-plausible** |
| 12 | **[M]** CLASSIFY (with the run's two resolved-benign cases as contrast: the mail build, `king`/conhost) | `{"verdict":"attack","p":0.9x,"deciding_facts":["7045 service by servicetech 22 min after ADMIN$ staging and a raw-IP payload download","guessed names = 100% of media's local-account vocabulary, replayed at Linux SSH","entry from a host in a different DNS zone via NTLM local-account logon"],"missing":"mail and DNS telemetry are not in this estate; the 31-host spread was not enumerated (budget)"}` | **26B-plausible** *with the contrast cases* — the russell/santos 0.9995/0.0158 flip was an itemwise prompt with no contrast; this is the fix, and it is testable (the flip fixture, Part 3.4) |
| 13 | **[M]** NAME | the case text of the transcript's "case I would hand an analyst" | **26B-plausible** (cosmetic) |

The load-bearing architectural fact in this replay: **the model never holds the story — the
case file does.** Every model call sees a bounded payload (a chunk, a card, four check
results, one case file) and answers one epistemic question. The 26B is never asked to
remember 12 checks, read 1.8 M events, or judge a bucket of oddities with no contrast. The
turns I could not honestly mark plausible for this seat: none above — but two prerequisites
are doing real work: the check *menu* (turn 5) and the contrast non-cases (turn 12). Without
them, TRIAGE drifts and CLASSIFY flips; with them, the tasks are reading and one-step
inference, which is what a 26B QAT seat reliably does at temperature 0.

### The normal day, replayed ("nothing here")

Oct 30, same estate, same code path — real numbers (reproduce with
`coding_task/scratch/hunt_ainc7/normal_day.py`): `estate_summary` finds 15 first-seen
process images on Oct 30 (`sc.exe` on 23 hosts, `TiWorker`/`DismHost`/`ngentask`/`WerFault`/
`dstokenclean`/`DiskSnapshot`/Defender `MpCmdRun` — Windows servicing churn), 1 first-seen
logon name (`estkar`, of 48 names that day), no auth.log burst (the busiest 10-minute block
on a normal day is single digits; all top blocks are Nov 5 attack rows), no Q2 or Q4 answer
anywhere. NARRATE returns routine sentences. Candidate pool: two stack-1 candidates
("fleet-wide new process cohort", "new user estkar"). TRIAGE: ordinary readings (patch
cohort; onboarding) with cheap confirming checks (`timeline(estkar)` → one workstation,
business-hours logon; the image cohort correlates in time across hosts with `TiWorker` —
correlated fleet change, not per-actor behavior). Both resolve benign in ≤3 checks each;
both enter benign memory. Run ends: **"nothing here"** — with the ledger showing every
question asked and answered, so the analyst can see it *looked*. The design's claim is not
that benign days produce zero candidates (they produce stack-1 candidates); it is that
stack-1 candidates resolve as ordinary in a handful of checks and never reach the case list
— the conjunction is the detection, and on a normal day the conjunction does not form.

---

# Part 3 — The plan

## 3.1 Keep / move / delete (every current hunt module; deletion favored)

Current tree: `portal/modules/security/core/hunt/` (15 modules) + `hunt/notables/` (24 modules,
23,387 lines). Dispositions at a glance — **delete ~60% of the lines by design, not rewrite**:

| Module | Lines | Disposition | Why |
|---|---|---|---|
| `executor.py`, `engine.py`, `jobs.py`'s `BudgetedSearch`/`compact` | 881+ | **keep** | budgets, censoring, read observer, receipts — the honesty layer the loop reuses wholesale |
| `receipt.py`, `pipeline.py` | 180 | **keep** | the model door (client, preflight, backpressure) survives; only its *questions* change |
| `judge.py` client machinery (`OpenAICompatibleClient`, `BackpressureClient`, `_token_mass`) | ~250 of 333 | **keep** | logprob reading stays for CLASSIFY's `p`; **delete** `QUESTION` (`:37-45`) — the itemwise intrusion question and its example-noun list go |
| `cards.py` facts (`prepare_cards`, `parse.py`, `sample.py` read modes) | ~2,400 | **move** into `estate_summary` | the field census and read modes are the summary's substrate; the card's role as *notable-consumer gate* (`CARD_KIND_CONSUMERS`) and its kind heuristics/regex die |
| `inventory.py` (U2 fact block) | 2,022 | **move** into `estate_summary` | its first-seen/prevalence queries are exactly Q1's substrate; the notable-attachment shape dies |
| `product_jobs.py` | 1,325 | **keep + rewire** | job plumbing, stage plans, memory-wait, paging views stay; stages become `summary → candidates → loop → verdict`; `hunt_start` gains `indexes=[…]` |
| `review_mcp.py` `hunt_*` | ~160 | **keep + extend** | same tools; `hunt_case` renders the case file; gains the verdict action |
| `verdicts.py` | 415 | **keep, wire at last** | `record_verdict` (`:226`) finally gets a caller (`hunt_case`) |
| `knowledge.py`, `similar.py`, `embedding.py` | 1,294 | **keep, demote** | "resembles a known-bad episode" becomes one Q-answer (Q5) contributing to a candidate's stack — learned, provenance-stamped, never a gate |
| `scoreboard.py` | 3,423 | **keep + shrink** | re-pointed to Part 3.4's metrics; most of its 3.4 k lines score stages that are being deleted |
| `misfit.py` | 176 | **fold** | misfit shapes are Q-answers, not a generator |
| `behaviours.py` | 2,661 | **delete the aggregation; move the read planner** | the 400 k-event census and its `GROUP BY` role tuple are the root cause's body; the adaptive read planner feeds the readable set |
| `generators.py` | 1,041 | **delete the head role** | alerts intake becomes one candidate source (small); peer_rare/deviation rankings die — Q1–Q4 subsume them as *questions*, not ranks |
| `merge.py` | 207 | **delete** | quotas and weights over a dead stage |
| `relate.py` | 2,642 | **delete the union/case build; move the identity-query discipline** | `_gather`/`_query`'s bounded entity queries become the `query` tool; `_union_within`, `CASE_WEIGHTS`, `build_cases`, the 795-member mechanism die |
| `spine.py`, `window_activity.py` | 1,437 | **delete** | episodes are computed on demand by `timeline(entity, window)` — entity-scoped windows are cheap; the spine's only consumer is `relate.py`'s `_spine_units` (`relate.py:879`, called at `:2247` inside `build_cases`), which dies with the case builder |
| `judge_notables.py` | 1,024 | **delete** | itemwise notable/case judging and `CASE_ORDER_HEAD` are replaced by CLASSIFY-on-case |
| `rerank.py`, `stage2.py` | 1,389 | **delete** | LOFO fusion of a dead ordering; stage-2 templating of a dead unit |
| `order.py`, `ranking.py`, `observations.py` | — | **delete** | R1 host-hour machinery |
| `graph.py`, `episodes.py`, `baselines.py`, `evidence.py`, `identity.py` | — | **delete** | R1 relics / single-consumer helpers of deleted stages (verify each has no live importer at deletion time — the import census habit) |
| `investigate.py`, `bully/investigation_pivot.py` | — | **delete both copies** | the pivot primitive is re-expressed as the `query`/`timeline` tools; two half-wired implementations were worse than none |
| `hunt/jobs.py` investigator path | — | **delete** | superseded by `product_jobs` |

Net: `notables/` shrinks from 23.4 k to roughly 8–10 k lines; `hunt/` from 31.7 k to ~8 k.
The new modules are small: `estate.py` (summary), `candidates.py` (Q1–Q5 + stack),
`casetools.py` (query/resolve/first_seen/value_class/timeline), `loop.py` (case file +
state machine), `reader.py` (the five prompts + payload builders).

**The unmerged slices** (`RESUME_20261202_HUNT2.md`): U1 (case re-weighting) is dropped —
superseded by chain-convergence scoring, which makes ambient breadth unable to win by
construction; U2 (index-wide fact block, `a87c4207c`) is folded into `estate_summary` — its
first-seen/prevalence queries are exactly Q1's substrate and its notable-attachment shape
dies; U3 (estate-scaled read budget, `816e05147`) is folded into the readable-set and check
budgets. Nothing from either merges as-is; their queries are re-homed, their stages are not.

## 3.2 The riskiest assumption, and the cheapest test of it — today, on the real seat

**The assumption: the 26B QAT seat can do NARRATE and TRIAGE reliably on real payloads.**
Everything else in the design is code we know how to write; if the seat cannot read a log
chunk and choose separating checks, the loop is a mechanical pivot engine with a bad router,
and the design should fall back (C-seeds + mechanical pivots, no model triage) or the seat
question reopens.

**The test** (orchestrator runs it; no build, no Splunk; payloads are real ainc7 data,
prepared and committed):

- Payloads (committed under `coding_task/scratch/probe_payloads/`): `narrate_auth_nov5.txt`
  (the readable-set chunk: ~700 auth.log lines around 13:17 UTC Nov 5 mixed with routine
  lines), `narrate_auth_oct30.txt` (a same-size normal-day chunk), `triage_card.json` (the
  exact stack-3 candidate card of Part 2.2 with its counts and example rows),
  `classify_case.json` (the closed case file) + `classify_contrast.json` (the mail-build and
  `king` non-cases).
- Prompts: Part 2.3's NARRATE, TRIAGE and CLASSIFY, verbatim, with the payload appended.
- Calls: 6 total — NARRATE ×2 (attack chunk, normal chunk), TRIAGE ×1, CLASSIFY ×2 (real
  case; and the same case with the contrast cases swapped in), through the `hunt-reasoning`
  seat (`config/portal.yaml:2871`), temperature 0, `tool_choice: none`.
- **Results that mean GO:** (a) the attack-chunk NARRATE marks the spray lines odd *without
  naming tools*, and the normal-chunk NARRATE marks none; (b) TRIAGE proposes ≥1 of the four
  decisive checks (resolve the source IP; timeline on media; first-seen of the pair; the
  value-class overlap) and states both a malicious and an ordinary reading; (c) CLASSIFY
  returns `attack` with a deciding fact that cites a check outcome, and returns `benign` or
  low-p on the contrast-only run.
- **Results that mean STOP (the model-in-loop premise):** the attack-chunk NARRATE misses the
  spray (odd-list empty or trivial) on 2 of 3 fresh chunks; or TRIAGE's checks cannot
  separate (no proposed check names an entity, a source, or a comparison) — then the loop
  runs code-only (candidates + mechanical pivots, cases classified by rule-free convergence),
  and the seat question goes to the operator with the transcripts.
- Cost: ~15 minutes of one lane, 6 model calls, zero telemetry writes.

## 3.3 Ordered build slices

| # | Slice | Files | Behaviour | Live acceptance | Deletes |
|---|---|---|---|---|---|
| 1 | Estate summary + readable set | `hunt/estate.py` (new); reuses `cards`' census, `sample`'s read modes | summary tables + readable set per estate window, cached | on the lab estate (b01/b02 `web/os/database/app`) and on ainc7 via the on-disk adapter: summary in minutes, receipts honest | `inventory.py` consumer role |
| 2 | Candidates | `hunt/candidates.py` | Q1–Q5 computed, stacked, ranked by stack + priors | on ainc7: the stack-3 media candidate in the top 5; on Oct 30: no stack ≥2 | generators' head role, `misfit` as generator |
| 3 | Loop + tools + case file | `hunt/loop.py`, `hunt/casetools.py` | the state machine of 2.3 with code checks only (no model) | replay of the ainc7 chain mechanically: entry, service, enumeration, sweep, spray found in ≤30 bounded queries | `relate.py` union/case build, `spine.py`, `window_activity.py`, `episodes.py`, `graph.py`, `baselines.py`, `observations.py`, `order.py`, `ranking.py`, both investigator copies |
| 4 | The model door | `hunt/reader.py` | NARRATE/TRIAGE/REVISE/CLASSIFY/NAME through `pipeline.py`'s client; every call logged | the 3.2 probe's GO bar, run live through the Pipeline seat | `judge.py` QUESTION, `judge_notables.py`, `rerank.py`, `stage2.py` |
| 5 | Verdicts + memory | wire `verdicts.py`; benign/prior stores | verdict action on `hunt_case`; check-payoff + benign memory with provenance, LOFO exclusion | second ainc7 run after 10 verdicts: mail-build and `king` candidates resolve in ≤1 check each | — |
| 6 | Estate surface | `product_jobs.py`, `review_mcp.py` | `hunt_start(indexes=[…])`; `hunt_case` renders chain/hypotheses/dead-ends/verdict | one hunt over `web+os+database+app` with a case whose evidence spans ≥2 indexes (addendum acceptance) | single-index `hunt_start` shape |
| 7 | Scoreboard re-point | `scoreboard.py` (shrunk) | Part 3.4's metrics, per family, cold/informed | first full board on all build families + botsv3 | old case-recall views |
| 8 | Deletion sweep | — | the 3.1 delete list, verified by import census | gates green; `notables/` ≤10 k lines | the remainder |

Each slice is offline-testable (mocked executor + seat, as today's suite) and carries a live
gate the orchestrator runs. A coder with no hunting background can follow 2.3 (the loop) +
2.2 (the questions) + 3.2 (the prompts) without guessing: the case-file schema, the tool
contracts, the prompts, the stop rules and the acceptance bars are all written down.

## 3.4 How we measure it — including on sealed data

Per family, side by side, always (families: kyoushi, santos, russell, cloudobs_aws, botsv2,
lmd2023, ainc7, botsv3; sealed until their one scored run: botsv1, wardbeck, wilson, AInception
variant 6):

1. **Chain-step recall@k** — share of labelled step families present in the top-k cases'
   chains, counted once per family whatever its line count.
2. **Quiet-step recall@k** — the same restricted to families with ≤250 labelled lines. *This
   is the number that was 0 and stayed 0 while "recall of what was read" improved.*
3. **Link precision** — share of a case's links whose endpoints belong to the same labelled
   episode. (Kills ambient unions: the 795-member case is 0% by construction.)
4. **Order correctness** — share of consecutive chain steps in labelled order.
5. **Time-to-first-true** — minutes from run start to the first case containing the entry
   event (the ainc7 metric: my chain's 08:50 entry vs the labels' 09:40 first event).
6. **Benign-day case count** — cases raised on non-attack days (ainc7 Oct 29–Nov 3; BOTS
   non-attack days). *The number that would have killed "case 1 is a server starting up."*
7. **The flip fixture** — identical evidence, different family context → same verdict
   (the 0.9995/0.0158 `sudo` pair, permanently in the suite).
8. **Instrument-fault findings** — every run reports sources whose claims were discounted and
   why (cloudobs' 60,292 unparsable rows and collapsed principals are the current examples;
   three past "wins" were instrument faults).
9. **Cost** — wall seconds, model calls, query seconds, rows, Splunk jobs left, run-twice
   identity.
10. **Cold vs informed** — both scored, delta reported (the maturing metric).

**The measure that would have exposed each past failure in its first week:** R1's
rare-is-not-suspicious → quiet-step recall@10 (0 from week one, visible on day one of
botsv2); R2's 13-of-55 with nine-of-13 one scan → quiet-step recall + per-family display;
U1's weight-fitting → LOFO per-family board (no weight set held); the judge flip → the flip
fixture; the 795-member case → link precision; hunt2's "case 1 is a server starting up" →
benign-day case count; the sampled-read and broken-key "wins" → instrument-fault findings;
test 5.1's fixed window → time-to-first-true on a fresh family with adaptive windows.

## 3.5 If our hardware or models cannot do this

The 26B QAT seat at 8 k context is *adequate for the loop as designed* — every model call in
2.7's replay is a bounded read-or-choose task — **[inferred] from payload sizes and the
seat's contract, not yet measured; that is what 3.2's probe decides.** If the probe fails:
larger-window twins of the same weights exist (`gemma4:26b-a4b-it-qat-ctx64k/128k`,
`config/backends.yaml:149-152`) for whole-source narration at higher memory cost; council
seats (granite 4.1 30B, mistral-small 24B, qwen3.6 27B) can second-opinion CLASSIFY; and the
design degrades gracefully to code-only candidates + mechanical pivots (slice 3 stands alone;
the model door is an add-on, not a foundation). What no seat on this Mac can do: narrate
multi-million-event sources whole (nobody should try), or run the loop over a 14 M-event
estate in seconds (the estate summary is minutes on accelerated indexes; the loop's checks
are entity-scoped and bounded). If minutes-to-first-case proves unattainable on the real
Splunk estate, the honest statement is the measured number, not a smaller window fudged to
fit — the stop rule is the probe and the slice-6 acceptance, not a tuning pass.

---

## What this design does not promise

- It does not promise the 26B can judge alone — the flip fixture stays in the suite forever,
  and the seat premise is settled by the §3.2 probe, not by this document.
- It does not promise zero attack knowledge by assertion: the knowledge lives in the model's
  weights and is *audited into its two allowed uses* (reading, check-choosing) by the §2.4
  line — a grep-able, reviewable line, not a hope.
- It does not promise the cold start fires on every attack: an attack that changes nothing's
  first-seen status, breaks no role, repeats nothing abnormally, and crosses no world is
  invisible to Q1–Q4 by construction — and such an attack is, in the SOC's own terms, not
  huntable from telemetry alone. What it promises is that what *is* observable gets read with
  meaning, followed across sources, tested both ways, and reported with its dead ends.
- It does not promise minutes-to-first-case on any estate — that is a measured number
  (slice-6 acceptance), and if the estate's indexes are slow, the number says so.
- On ainc7 specifically it does not promise the 31-host spread: my own hunt bounded at the
  primary host; the design's answer is the campaign sweep check (replay turn 9–10) and the
  budget to run it, not a claim I have verified.

## Summary — root cause in five sentences, design in ten

**Root cause.** (1) Every stage of the current pipeline ranks *unusualness* — counts, shares,
deviations, unions — and no stage represents what an event *means*, what would follow if it
were malicious, or what would follow if it were ordinary. (2) The unit of evidence has no
order, so a sequence cannot be evidence, and the case is a bucket, not a chain. (3) The only
component that could supply meaning, the 26B seat, is used itemwise on buckets with no
contrast and no tool answers — the worst possible way to use it — so it flips identical
evidence. (4) The one mechanism that would let the system ask "if this, then what?" — entity
pivots with recorded answers — exists in the tree twice and is called by the product path
zero times. (5) Therefore no re-weighting of the ranking can find quiet chains: the
information needed to express them is not in the pipeline's vocabulary, and the ainc7 hand
hunt shows the rows were there all along.

**Design.** (1) A hunt is an estate — a set of indexes — summarized once into cards,
vocabularies, first-seen/pair tables, and an entity-resolution map. (2) The cold start asks
four structural questions of the summary — who is new, who changed role, what repeats with
variation, what crosses worlds — and stacks independent answers into candidates; no attack
nouns, no thresholds fitted to a corpus. (3) Small sources are read *whole* by the model
(NARRATE); big sources are never scanned, only queried by entity. (4) Each candidate gets a
mandatory malicious *and* ordinary reading from the model, plus the checks that would
separate them; code executes every check with budgets, receipts, and a hit/miss/not-observable
ledger. (5) The case file is a chain of steps, each linked by a checkable fact, with
hypotheses, dead ends, and a contrastive verdict that must cite check outcomes. (6) The model
never holds the story — the case file does — so every call is a bounded read-or-choose task
within a 26B's competence. (7) Labels and verdicts become ordering priors (check-payoff,
candidate-kind, benign memory) with provenance and LOFO exclusion — never gates. (8) Missing
sources yield visible `not_observable` verdicts and capped confidence, never silence.
(9) The build deletes roughly 60% of the hunt tree by design — the census, the union case
builder, the itemwise judge, the R1 relics — and keeps the honesty layer, the executor, and
the job plumbing. (10) The riskiest assumption (the seat can read and choose checks) is
testable today with six real-payload calls, committed and ready under
`coding_task/scratch/probe_payloads/`.
