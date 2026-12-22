# Hunt design 2026-12-02 — the hunter we meant to build

**Author:** OrcaCyber Ultra 1.0, lane `lane/hunt-design-orca` · **Base:** `6d52a089d` (post H7) ·
**Contract:** `coding_task/HUNT_PROBLEM_STATEMENT_R2_20261112.md` §1, §3, §5.
Evidence discipline: every code claim carries `file:line` read at this base; every data claim carries
the command that reproduces it against the on-disk corpora or the stored runs under
`/Users/chris/projects/portal-5/coding_task/scratch/hunt-universal-h1h6-e1ee6032c/` (read-only);
inferences are marked **[inferred]**. The hand-hunt log (Part 1) is committed at
`coding_task/scratch/hunt_hand_kyoushi.md`.

---

## Part 1 — Hunt by hand first

Full step-by-step log with every query, dead end and belief change: `coding_task/scratch/hunt_hand_kyoushi.md`.
Summary and the behaviour it implies:

### The chain (kyoushi_s1, before opening any key)

| # | Move | Query shape | Found |
|---|---|---|---|
| 0 | Orient: what sources/shapes exist | file listing, 3-line heads | WP intranet, ownCloud, horde, OpenVPN, dnsmasq, suricata, exim; 23–27 Mar 2021 |
| 1 | Where is the volume? | per-file day histogram (`awk` on apache logs) | intranet access.log.4 = 408,477 lines vs ~2,100/day baseline |
| 2 | Characterize the burst | top src / status / unique paths | one source (172.16.100.151), 405,544 **unique** 404 paths, dirb UA → directory brute-force |
| 3 | **What succeeded?** | 200s from that source minus asset paths | **7 GETs to `uploads/2021/03/special-<epoch>.php?wp_meta=<base64 cmd>`** — a webshell; decoded commands: `id`, `cat /etc/passwd`, `cat wp-config.php`, `mysql … wp_users`, `ls -laR /var/www` |
| 4 | How did it get there? | all POSTs in the window | `GET /`, `GET /?p=5`, `POST /wp-admin/admin-ajax.php` (python-requests) 21:12:56, filename embeds that epoch |
| 5 | Who is the source? | grep the IP in openvpn.log / suricata | .151 is the **VPN gateway NAT**; ffeichtner's cert; `MULTI: new connection by client 'ffeichtner' will cause previous active sessions … dropped` every ~2 min from 20:31 — **cert reuse from a second IP** (192.42.0.255) |
| 6 | What happened on the host? | auth.log minus cron noise | 24–26 Mar: SSH publickey ffeichtner from the NAT; **25 Mar 20:36:52 `su for msperl by www-data` (pts/1)**; 20:37:00–05 `sudo -l`, `sudo ls -laR /root/`, `sudo cat /etc/shadow`, CWD = the uploads dir |
| 7 | C2 / egress? | suricata flows from the intranet host, non-internal | **172.16.0.217 → 192.42.0.255:9999, 20:36:16–20:37:09, 20 KB up / 6.7 KB down, app_proto `failed`** — reverse shell, opened 36 s before the `su` |
| 8 | Exfil? | DNS unique-name fan-out per registrable domain; exim; cloud PUTs | DNS clean (top fan-out = ad CDNs — a **false-positive lesson**); mail clean; ownCloud payroll staging/browsing from the NAT — **ambiguous by construction** (NAT collapses attacker and employee) |

Second family (santos, brief pass): the same moves found the same attack in ~15 minutes —
webshell `yvmuplzucm-<epoch>.php?wp_meta=` (same command family), `su for gmorgan by www-data`,
`sudo cat /etc/shadow`, reverse-shell-shaped flow `192.168.104.155 → 10.229.2.216:16486`, and the
move that pays there: **15,345 unique DNS names under one registrable domain** (`kiirjekuim….biz`),
each label a base64-gzip chunk of `*_invoices.xlsx` — dnsteal exfiltration.

### Scored against the keys

kyoushi_s1 (full pass): **all ten labelled step families found before opening the keys** —
`attacker.foothold.vpn.ip`+`duplicate`, `dirb.time`, `foothold.apache.access*`, `webshell.upload.seq`
(POST to the second; the two nonce-fetch GETs not called out), `escalate.webshell.cmd.http` (7/7),
`escalate.vpn.*`, `escalate.su.login`, `escalate.sudo.*`, `reverse_shell` (found via the network flow —
a better source than the label's own anchor, which is an unrelated Apache restart line; the one
breadcrumb missed was `bash: 196: Bad file descriptor` in error.log.2, same event). The audit parallel
view was read only after the chain. No exfiltration step exists in kyoushi's labels; the DNS/mail dead
ends were correct negatives. santos (brief pass): upload, webshell cmds, su, sudo, DNS exfil, odd-port
egress found; wpscan/wpcrack/service-scan fingerprints and VPN attribution missed.

### The behaviour the product must reproduce

1. **Orient cheaply** (source shapes, volumes) — but never stop at volume: kyoushi has a 400 k burst, santos does not.
2. **Separate tool noise from outcome**: enumerate the *successes* (200s on non-asset paths; POSTs), not the failures.
3. **Recognize sequence shapes, not strings**: "page fetch → POST to an ajax/upload endpoint → GETs with new params on a fresh path" is the upload→shell shape; it fired on both families with different filenames, different paths, different accounts.
4. **Pivot on entities across sources, in time order**: NAT IP → VPN session log → cert; shell path → host auth log; host → outbound flows. Each pivot is a bounded query whose result is recorded hit / miss / not observable.
5. **Check DNS fan-out per registrable domain** for exfil (benign tops out ~100 unique names/domains on this estate; the attack was 15 k under one domain).
6. **Attribution through NAT requires a time-join against the session log** — without it the hunter either misses the attacker or accuses the employee.
7. **Dead ends are information**: recording "DNS clean, mail clean" is what justified committing to the real exfil path.

Wall-clock honesty: the kyoushi chain is ~25 shell queries, santos ~12 with the moves carried over.
Machine-equivalent budget analysis in Part 4.6.

---

## Part 2 — What our hunter does instead

Live path walked end to end at `6d52a089d`: `review_mcp.py` `hunt_*` → `product_jobs.start` →
stages `cards → behaviours → notables → relate → judge` (`product_jobs.py:411-443`) → `leads_view` /
`case_view`. Move by move against Part 1:

| Hand move | Where the product makes it | Verdict |
|---|---|---|
| 0 Orient | `cards_stage` (`run.py:454`): the model answers "what is this source, which fields are actors/actions/objects" per source | **Made, and good** — this is S0 done properly |
| 1 Volume triage | `behaviours_stage` (`run.py:557`): census read; `BEHAVIOUR_TOTAL_EVENTS = 400_000` (`behaviours.py:69`) split across sources/windows (`per_window_events`, `behaviours.py:784`; pre-U3 it diluted a wide estate to noise — U3 `816e05147` floors each source and lets the planner trim) | **Made, but as a census** — it reads everything equally instead of asking where the rare thing is |
| 2 Separate noise from outcome | `generators.py:51` `GENERATORS = ("alerts", "peer_rare", "deviation")` + `misfit` + `similar` | **No place to make it.** No generator asks "what succeeded?" — a 200-on-fresh-path after a failure burst is not rare, not an alert, not a deviation from the source's own history (the webshell GET is 7 lines in a 400 k-line day), and not a misfit shape. The load-bearing hand move has no generator. |
| 3 Sequence shapes | none. `aggregate_events` groups every read event into `(source, actor, action, object)` counts (`behaviours.py:834-858`, `GROUP BY ALL` over the role tuple); notables carry `first_seen/last_seen` only | **No place.** The unit of evidence has no order, so "fetch → POST → GET-with-params" cannot be expressed |
| 4 Pivot on entities ± time | `relate_stage` (`relate.py:2511`): seeds → identity-neighbour requests → `build_cases` | **Half-made, structurally wrong.** It unions notables sharing an entity value into components — cases reach **795 members** (santos top case, score 512, `rank 37`, `unjudged: true`; reproduced: `cases.json` in the stored run). The pivot is a join, not a hypothesis with a before/after question. Two investigator implementations that *do* pivot on values exist and the live path calls **neither**: `hunt/investigate.py` (imported only by the older `jobs.py:36`, itself only used for `compact` by the product path) and `bully/investigation_pivot.py` (scripts only) |
| 5 DNS fan-out | deviation generator on dnsmasq counts; no per-registrable-domain unique-name measure | **No place** — the santos exfil (77 k labelled lines) surfaces only as generic "deviation" noise, if at all |
| 6 Attribution via session log | none — entities are values; no source-to-source time-join discipline | **No place** |
| 7 Record dead ends | coverage receipts (`censored`, `unavailable:*`) | **Made** for reads, **not** for hypotheses: no record of "asked, looked, not there" per pivot |
| Chain as deliverable | `case_view` shows an anchor, member count, 20 evidence rows (`product_jobs.py:1112-1150`) | **Wrong object**: the case is a bucket, not an ordered chain; the analyst cannot read "who, from where, through what, to what, in order" |

Facts reproduced today (commands in the scratch log / reproducible from the stored run
`hunt-universal-h1h6-e1ee6032c`):

- **Loss table** (`hunt_loss_table_build_baseline.json`, 55 labelled steps): read 11, notable 7,
  case 6, evidence 4, judged-no 14, **surfaced 13**. Nine of the 13 are the loud web scan
  (dirb/attacker_http/foothold × 3 families); the other four are one russell `sudo` event under four
  labels. **The quiet steps — webshell upload, webshell commands, su, reverse shell — all die before
  or at the case stage** (e.g. kyoushi `webshell_upload` rank 12, `lost_at: case`;
  `reverse_shell` rank 225, `lost_at: case`).
- **Judge instability on identical evidence**: russell case#7 `p_yes=0.9995`, santos case#20
  `p_yes=0.0158`; both are 3-member cases whose only evidence shape is
  `sudo: pam_unix(sudo:session): session opened for user root by (uid=0)`. Same event type, same
  prompt, opposite verdicts — the itemwise judge with no contrast cannot calibrate across families.
- **Case order**: `CASE_ORDER_HEAD = 50` (`judge_notables.py:682`) — cases outside the structural
  top-50 are never judged or re-ordered (wheeler's pure attack case judged 0.996 sat at rank 66/69,
  per the U1 falsifier note `4affdc0c4`).
- **Case score is an unbounded signal count**: `signals = observations + flows + transitions`
  (`relate.py:1690`), weights all 1.0 (`relate.py:60`) — the santos 795-member case scores 512.
  The last review modelled this as source breadth; the dominant term is member count.
- **Episodes are built and unconsumed**: `spine.py` builds them (kyoushi receipt: 25,811 episode
  units); `grep` for consumers finds only case-builder filler and verification. No generator reads
  them. `hunt/episodes.py` (246 lines) is imported only by `engine.py:416` (the retired R1 path).
- **No verdict path**: `notables/verdicts.py:226 record_verdict` has **no caller**; the
  `hunt_verdicts` table is never written; `review_verdict` (`review_mcp.py:168`) writes the review
  service's concern store — a different system. Stage-4 priors (`relate.py:2181 _apply_stage4`) are
  behind `PORTAL_HUNT_STAGE4_VERDICTS` (default off, `verdicts.py:58`) reading that empty table.
- **Size**: `hunt/notables/` = 23,387 lines; `hunt/` total 31,727; `bully/` 26,558 (brief said
  ~35 k — it has since been reduced; both remain too large to reason about).

---

## Part 3 — Why we went in circles (short and blunt)

The history in one line each (from `docs/hunt/*` and the git log, 276 hunt commits since 1 Nov):

1. **R1 (statistics alone, host-hour unit)** — failed on structured data because rare ≠ suspicious
   and the unit was wrong. Diagnosis correct; the *lesson drawn* ("learn from labels") was right but
   was then implemented as *more aggregation*, not as *sequence*.
2. **R2 notables (problem statement §5)** — the design was right on paper (episodes, relate-reason-
   prune, model over candidate chains) and **built in name only**: notables stayed vocabulary
   aggregates; relate became a union; the model judged buckets itemwise. Every later doc reviewed the
   code in front of it and proposed repairs *to the aggregation pipeline* rather than asking where the
   paper design's steps went.
3. **OrcaCyber plan / deep dives 2-3 (`ORCACYBER_HUNT_PLAN.md`, `a87c4207c` lineage)** — correctly
   identified the census read and the vocabulary unit, and prescribed **more machinery in the same
   shape**: value enumeration, flows from lists, case admission tightening. Slices S0–S7, D0–D10, H1–H7
   made the pipeline *honest* (receipts, budgets, censoring — genuinely good, keep) without changing
   what a notable *is*. The scoreboard kept improving "recall of what was read" while the product
   question ("can it find the quiet chain?") stayed unanswered — measurement of the wrong unit.
4. **The last Ultra review (origin/main `4b6491cb9`, U1–U12)** — right diagnosis (breadth-dominated
   case score, unused episodes, census budget, itemwise judge), and its U1 falsifier even recorded
   that only 2 of wheeler's 69 cases hold keyed evidence. But its roadmap is *calibration of the
   existing pipeline* (re-weight, LOFO, listwise prompts). **[inferred]** None of U1–U12 creates the
   missing move — "what succeeded / what followed on which entity" — so the quiet steps stay
   unfindable; the weights would be tuned around a hole.
5. **The pattern across all of it**: each round asked "what is wrong with this code?" and got a
   repair list; nobody re-ran the hand hunt and asked "which of my moves has no home in the code?"
   That is what Part 2's table is. The operator's phrase — "the model doesn't have enough data to
   know if this then that" — is exactly it: **the pipeline never gives anything a before/after on an
   entity**, so no amount of judging can reconstruct a chain.

What was *wrong* in past recommendations (explicitly): "keys grade only" (R1 — locked out the one
distinguishing resource); host-hour ranking (R1); "case score = source breadth" (last review — the
dominant term is member/signal count); "judge the top-50 harder" (U5 listwise — **[inferred]** without
chain-shaped cases and contrast it will keep flipping identical evidence); "episodes as a P2 generator"
(U8 — episodes are the *unit*, not a generator to bolt on late).

---

## Part 4 — The design

### 4.1 The hunt loop as a state machine

The object is a **Line of Enquiry (LoE)** — one hypothesis about one actor on one entity:

```
LoE = { hypothesis, actor/entities, window, chain: [Step], open_pivots, budget, state }
Step = { kind, source_id, entities, t, evidence rows, the literal query, link: how it connects to the previous step }
```

States and transitions:

| State | Entered by | The question | Exit |
|---|---|---|---|
| **SEED** | a seed generator fires (4.4) | what is odd here, minimally stated? | → EXPAND with the seed's own entities ± window |
| **EXPAND** | loop core | "if this is an attack: what came before, what follows, on which entity?" — one *pivot query* at a time | each pivot returns rows → **HIT** (new Step appended, link recorded) / **MISS** (recorded, never silently dropped) / **NOT-OBSERVABLE** (source can't answer; recorded) |
| **PROPOSE** | after each round of pivots (or 2 hits) | the 26B model ranks the next pivots (see 4.2) | → EXPAND with the top-k proposals as bounded queries |
| **TEST** | a pivot would add a step kind already present, or the chain touches ≥3 source kinds | code checks each link (shared entity value, order in time, row exists — the checkable facts) | link holds → keep; link fails → mark the step refuted, do not delete it |
| **CLASSIFY** | budget per LoE spent (default 12 pivots), or 2 consecutive rounds with no hit, or the model proposes nothing further | the 26B judges the *chain*, contrastively (4.2) | **confirmed / refuted / inconclusive** with the model's p and the code's link audit |
| **DONE** | classification written | — | the chain + per-pivot ledger is the case |

What ends as a case: a confirmed or inconclusive chain with ≥2 held links of different link types
(same-actor, same-object, same-host, temporal-after, session-flow). A refuted chain is still written
(it is negative knowledge for memory). Cases are ranked by **convergence** — the number of
*independent link types* that held and the number of distinct source kinds on the chain — both
log-scaled and capped, never raw counts (the 795-member failure cannot recur: a member that adds no
new link type adds no score).

### 4.2 The line between code and model

The 26B seat (`gemma4:26b-a4b-it-qat-ctx8k-hunt`, `config/backends.yaml:141`; ~8 k usable context,
2–17 s/call, one request at a time) can do three things reliably and nothing else in this loop:

**(a) PLAN — rank pivot proposals.** Input: the chain so far, compact (one line per step: kind,
source kind, entities, t) + the inventory's source kinds. Output: JSON list of ≤5 pivots
`{source_kind, entity, direction: before|after|co_temporal, why}`. The model proposes *queries*,
never facts. Honest because the code executes and records hit/miss; a proposal type that misses on
build families is measured and its prior decays (4.5).

Real prompt (chain from Part 1, santos):

```
You are directing a security investigation. Below is the current chain of confirmed steps,
one per line: KIND | SOURCE | ENTITY | TIME. After it, the kinds of log source available.

CHAIN:
webshell-upload | apache-access | intranet-server, 192.168.104.155 | 2022-01-17 11:22:58
webshell-command | apache-access | intranet-server | 2022-01-17 11:23:00-11:23:41

SOURCES AVAILABLE: apache-access, apache-error, auth (su/sudo/sshd), auditd, dns-resolver,
netflow (suricata), vpn-session-log, webmail, mail-transfer, file-share-api

Name the 5 most valuable NEXT checks, each as: source, entity, direction (before|after|around),
and one sentence why. Prefer checks that would distinguish an attack from routine operation.
Answer as a JSON array of {"source","entity","direction","why"}.
```

Expected shape (verified by hand — these are the pivots that produced the santos chain):

```json
[{"source":"auth","entity":"intranet-server","direction":"after","why":"web shells are followed by host-level actions"},
 {"source":"netflow","entity":"intranet-server","direction":"after","why":"command execution is often followed by outbound C2"},
 {"source":"apache-access","entity":"192.168.104.155","direction":"before","why":"how the shell was uploaded"},
 {"source":"dns-resolver","entity":"intranet-server","direction":"after","why":"data egress over DNS"},
 {"source":"vpn-session-log","entity":"192.168.104.155","direction":"around","why":"attribute the source address"}]
```

**(b) CLASSIFY — contrastive chain verdict.** Input: the chain + per-step evidence excerpt (≤160
chars each, ≤6 k total) **plus two matched benign chains** drawn from the same source kinds and hosts
by the code (nearest-neighbour chains that a seed generator fired on and that died with ≤1 link —
free negatives from the same run). Output: `{"verdict":"attack|benign|unsure","p":0-1,"the_one_deciding_fact":"..."}`.
The contrast is what fixes the russell-0.9995/santos-0.016 flip: the model is shown what routine
`sudo session opened` chains look like next to this one.

**(c) NAME — render the vector for the analyst.** One call per confirmed case: the ordered chain in
analyst words. Cheap, cosmetic, cacheable by chain signature.

What must stay **code**: every fact (row existence, shared entity, order in time), every budget, the
link audit, the hit/miss ledger, seed generators, convergence scoring, memory writes. The model never
asserts a fact, and nothing in the decision path is a hand-written string list (seeds are structural
shapes; the prompt above names source *kinds* the inventory learned, not sourcetypes).

What the 26B **cannot** do here: judge isolated notables itemwise (proven: the 0.9995/0.0158 flip),
read raw events in bulk (context), or be trusted with an assertion (no verification path). Do not ask
it to.

### 4.3 Where "if this, then that" comes from without a hand-written table

Three sources, in order of authority:

1. **Structure (code, no attack knowledge)**: "before/after on a shared entity" is domain-free. The
   pivot set is generated mechanically from the seed's entities × the inventory's source kinds ×
   direction. This alone reconstructs most of the hand chains — my santos pass used it exclusively
   once the shapes were known.
2. **The model's own attack knowledge (PLANNING calls)**: proposes *which* of the mechanical pivots
   are worth the budget. Honest on unseen data because a proposal is only ever a query: its result is
   recorded as hit/miss/cannot-tell, and per-proposal hit rates are measured per source-kind pair on
   the build families (leave-one-family-out). A proposal type that only helps the family it was
   measured on is rejected by the LOFO gate — the same rule the contract applies to any learned
   artifact.
3. **Labelled chains (transition priors)**: the labelled corpora carry ordered step names
   (`attacker.foothold.vpn.ip → dirb → webshell.upload → webshell.cmd → su → sudo → reverse_shell`).
   A stated, repeatable procedure learns P(next step kind | current step kind, source kind pair) from
   the build families and uses it only to **order** the mechanical pivot queue, never to gate a pivot.
   Stored with provenance; the family under test is excluded at run time (R2 rule 3). No strings are
   stored — the table is keyed on (step-kind, source-kind) pairs.

### 4.4 Starting points: how they are found, how many, and the generator stack

Four **seed generators**, all structural, each cheap (index-accelerated counts, no raw scans):

1. **success-after-failure-burst** (the dirb→shell move): in request/response sources, per (source
   IP, vhost): N failures then a 2xx on a path/param not seen for that (source IP, vhost) before.
   N and "not seen before" are per-source robust statistics (median/MAD), not constants fitted to a
   corpus.
2. **write-then-fetch** (the upload move): a POST/PUT to an endpoint followed within a short window
   by GETs from the same origin to a path involving a fresh token (e.g. a new filename) with query
   params. Pure sequence shape; no path dictionary.
3. **identity-transition** (the su/cert move): in session/auth sources, a transition where the
   initiating principal differs in class from the target (service→named user; named user→root) with a
   non-shell CWD, or the same credential active from two origins at once (kyoushi's cert-reuse
   signal). Role classes come from the cards' learned field kinds, not a name list.
4. **egress-shape**: per registrable domain, unique-name count above the source's own robust
   baseline (santos: 15 k vs ~100); outbound flow with unidentified app protocol to a non-standard
   port from a host that just had an identity transition (the :9999/:16486 reverse shells).

Also kept as weak seeds: existing detections (`alerts` — p=1 by construction, never judged) and
`misfit` shapes. **Demoted to seed-only**: `deviation` (the R1 census instinct) — it may open an LoE
but never ranks one.

How many are enough: measured on the two hand-hunt families, **3–10 seeds per estate-day** is the
workable range (kyoushi: 3 — scan, upload-pair, egress; santos: ~6). The census's thousands of
notables are the wrong currency; the budget should be spent on depth per seed, not breadth of
first-level observations. **Is the current generator stack worth keeping?** As *seed generators*:
alerts yes, misfit yes, deviation demoted, peer_rare and similar-to-known fold into seeds 1-4's
statistics and the knowledge store respectively. As the *head-ranking* machinery (merge quotas,
`DEFAULT_WEIGHTS`) — no, deleted.

### 4.5 Memory: verdicts and labels change the next hunt

One store, three kinds of rows, all with provenance (family, run, date):

- **chain outcomes**: (chain shape signature → confirmed/refuted/inconclusive, from analyst verdicts
  *and* from labels on build families — labels stand in for the analyst there, per the contract).
- **pivot hit rates**: (step-kind, source-kind pair → hit/miss counts), LOFO-gated.
- **benign environment facts**: chains refuted with high confidence become the contrast pool and
  suppress the same seed next time (forwarders, cron, the `sudo tail -F` user model — the recurring
  pattern seen on three hosts in kyoushi).

A cold run (empty store) uses structure alone (source 1 of 4.3) and is *expected* to be shallower —
it is scored as "cold". An informed run adds sources 2-3 priors. Both are scored on the same
scoreboard, side by side, and the maturing metric is the delta. The verdict loop is finally *wired*:
`hunt_case` gains a `verdict` action that writes to the store (today `record_verdict`
`notables/verdicts.py:226` has no caller — the missing link, fixed by making the case view the
writer's entry point).

### 4.6 Data model, queries, budgets, one worked example

**Data model**: `LoE` and `Step` as in 4.1, persisted per run as `lines/<id>.json` + a run-level
`chain_ledger.jsonl` (every pivot with its outcome — the "cannot tell" record). Splunk reads stay
bounded: seeds use `tstats`/accelerated counts (`dc()`, `count by`, first-seen) — 0.5–5 s each on the
tuned indexes; expansions are `search` with `entity=value earliest=... latest=...` bounded to the
pivot window, capped rows, censored-coverage receipt (the existing executor discipline,
`executor.py`, kept).

**Honest budget** (from the hand hunt: ~25 queries kyoushi, ~12 santos; 26B at 2–17 s/call):

| Stage | Per LoE | Estate-day with 5 LoEs |
|---|---|---|
| Seeds (tstats counts) | — | 20–60 queries ≈ 60–180 s |
| Expansions (bounded searches) | 8–12 ≈ 10–40 s | 50–120 s |
| PLANNING calls (26B) | 2–4 ≈ 10–60 s | 40–200 s |
| CLASSIFY calls (26B, contrastive) | 1 ≈ 5–17 s | 5–17 s |
| **Total** | | **≈ 3–9 minutes** — the "minutes" goal is reachable *only* with selective reads; a census cannot afford the loop |

Model calls per hunt: 15–25 (vs. today's judge-everything). Peak memory: the loop holds chains, not
event stores — bounded by construction (the DuckDB read store stays for verification only).

**Worked example, end to end, santos, real rows** (every row reproduced in the scratch log):

```
SEED  write-then-fetch (seed 2):
  apache-access intranet.smith.santos.com
  172.21.128.119 "GET /" 200 · "GET /?p=5" 200 · "POST /wp-admin/admin-ajax.php" 200
  → 2022-01-17 11:22:58, then GETs with params on fresh path uploads/2022/01/yvmuplzucm-*.php
EXPAND (code pivot: same origin, before, 10 min):
  → the three-line upload sequence itself (rows above)
EXPAND (code pivot: same host, after, auth):
  Jan 17 11:58:17 intranet-server su[20749]: Successful su for gmorgan by www-data   ← HIT
  Jan 17 11:58:29 intranet-server sudo: gmorgan … COMMAND=/bin/cat /etc/shadow        ← HIT
EXPAND (code pivot: same host, after, netflow):
  2022-01-17T12:10:28 192.168.104.155 → 10.229.2.216:16486 proto=failed 40,542B up    ← HIT
EXPAND (code pivot: resolver, after, per-domain fan-out):
  15,345 unique names under kiirjekuimkpcrcioastvkeodpnimx.biz (gzip chunks of *_invoices.xlsx) ← HIT
PROPOSE (26B, after 2 hits): "check VPN session log around the source address" → executed:
  openvpn.log sessions for the window → source is the VPN NAT; sfitzgerald/gmorgan certs active  ← HIT (attribution)
TEST: 4 links hold: same-host-after (×2), egress-after, session-attribution; 3 source kinds
CLASSIFY (26B, contrastive): chain vs 2 benign chains (dovecot logins, ownCloud syncs from the
  same sources) → {"verdict":"attack","p":0.9x,"the_one_deciding_fact":"service account su to a
  named user followed by root sudo and an unidentified-protocol egress within 14 minutes"}
CASE: 6 steps, ordered, every link a checkable fact with its query. Convergence: 4 link types,
  4 source kinds → rank 1 by any sane rule — and *nothing in this chain required a dictionary*.
```

### 4.7 Keep / move / delete, per module

**Keep** (the expensive, load-bearing plumbing): `executor.py` (budgets, censoring, read observer),
`engine.py`, `cards.py` (orientation), `parse.py`, `inventory.py` (field lists → pivot targets),
`spine.py` + episodes (**now consumed as the Step supply for identity/time continuity**),
`sample.py` (read modes), `receipt.py`/`progress` honesty layer, `scoreboard.py` (re-pointed, 4.8),
`knowledge.py`/`similar.py` (known-bad knowledge → seed input), `misfit.py` (seed), `product_jobs.py`
job plumbing, `review_mcp.py` hunt_* surface, `judge.py` client machinery (logprobs, backpressure,
memory wait).

**Move**: the pivot primitive — one implementation, extracted from `investigate.py` /
`investigation_pivot.py`, becomes the loop's EXPAND step (the two current copies die).

**Delete** (or fold until gone): `behaviours.py` census aggregation as the head source (the read
planner part stays for seeds); `generators.py`'s deviation/peer_rare head-ranking role;
`merge.py` quotas + `DEFAULT_WEIGHTS`; `relate.py` component-union case building and `CASE_WEIGHTS`
(replaced by chain convergence — this is the 795-member case deleted by design); `judge_notables.py`
itemwise case judging + `CASE_ORDER_HEAD` (replaced by classify-on-chain); `rerank.py`, `stage2.py`,
`order.py`, `ranking.py`, `window_activity.py`; `hunt/episodes.py` (R1 relic), `observations.py`,
`baselines.py`, `graph.py` (R1 host-hour machinery); `jobs.py`'s Investigator path.
Expected size: `notables/` from 23.4 k to roughly 8–10 k lines. Smaller system, by deletion not
rewriting.

### 4.8 How to measure it so progress cannot be faked

The metric that would have exposed this failure in week one — **chain recall**, not case recall:

> For each labelled episode, did any confirmed/inconclusive case contain its steps **as an ordered
> chain with held links**, counted per *step* (once, whatever its line count) and per *link*?

Concretely, per family, side by side, always:

1. **Chain step recall@k** — share of labelled steps present in the top-k cases' chains (today's
   equivalent: 13/55 surfaced, and 9 of those are one loud scan).
2. **Link precision** — share of a case's links that connect steps of the *same labelled episode*
   (kills ambient unions: a 795-member case is all-links-wrong by construction).
3. **Quiet-step recall** — recall restricted to steps with ≤250 labelled lines (the contract's own
   ledger finding: the quiet steps are 1–250 lines). This is the number that was 0 and stayed 0
   while "recall of what was read" improved.
4. **Order correctness** — share of consecutive case steps in the labelled order.
5. Judge quality on chains: contrastive AUC + the flip test (same evidence, different family → same
   verdict; the 0.9995/0.0158 pair becomes a regression fixture).
6. Cost: wall seconds, model calls, Splunk jobs left, run-twice identity (unchanged).
7. Honesty: cold vs informed columns, provenance of every learned prior, and the pivot ledger
   (hit/miss/cannot-tell per query — the dead ends are now first-class output).

Failure bar for the whole design: if quiet-step recall@10 on a leave-one-family-out run is not
strictly above the census baseline within two slices, the loop is wrong, not under-tuned.

---

## Part 5 — Prove it before we build it

### 5.1 The cheapest experiment that could show this design is wrong (one day, on-disk, no build)

**"The pivot replay"** — does mechanical before/after-on-shared-entity, with zero model calls,
recover the hand chains from the stored runs' own read stores?

- **Inputs**: the stored runs `hunt-universal-h1h6-e1ee6032c/{kyoushi,santos,russell}` (their
  `behaviours.duckdb` event stores already contain the attack rows — the loss table proves the rows
  were *read*; they were never *chained*), plus the on-disk corpora for one fresh family (santos) to
  avoid designing on the stored runs alone.
- **Steps** (a ~150-line script under `coding_task/scratch/`, no product code):
  1. Take the labelled webshell-upload row (the one fact both families share; taken from the *labels*
     only for scoring, never as an input).
  2. Run only the mechanical pivot set of 4.3-source-1: same host ±30 min in every other source kind
     in the store; same origin IP ±30 min; then one more hop from each hit.
  3. Score against the labels: how many of the episode's other labelled steps (su, sudo, reverse
     shell, exfil) appear in the pivot results, in order, with the link facts holding?
- **Result that would make us stop**: if the mechanical pivots recover <50 % of the quiet steps of
  the *same episode* from data the pipeline already read, then "go and look" is not the missing move —
  the reads themselves are, and the design's premise (the rows are there; the relating is not) is
  false. If they recover ≥80 % (what the hand hunt suggests: the store contains every step my chain
  used), the loop is worth building and the model's only job is choosing *which* pivots to spend
  Splunk budget on.
- **Cost**: a day of one lane, zero Splunk, zero models.

### 5.2 The thin vertical slice (must work before anything else is built)

**One LoE, end to end, on one quiet attack, on the live stack**: seed 2 (write-then-fetch) fires on
santos's three-line upload; the code pivots (auth, netflow, dns) and appends the su/sudo/egress/exfil
steps; one PLANNING call and one contrastive CLASSIFY call through the Pipeline; `hunt_case` returns
the six-step chain with every link's query. Acceptance: the chain contains the labelled upload, su,
sudo, and exfil steps in order, each link reproducible by re-running its recorded query, wall time
<10 min, Splunk jobs left 0, run twice → identical chain. Nothing else is built until this passes.

### 5.3 Ordered build plan

| # | Item | Files | Behaviour | Acceptance (live) | Deleted by it |
|---|---|---|---|---|---|
| 1 | **LoE core**: state machine, Step, chain ledger | new `hunt/loe.py` (small), `product_jobs.py` wiring | runs the loop of 4.1 with code pivots only | 5.2's slice on santos | — |
| 2 | **Seed generators 1–4** | new `hunt/seeds.py` over `cards.py`+`inventory.py` facts | structural seeds with robust per-source statistics | seeds fire on all three build families' quiet attacks with ≤10 seeds/estate-day; no seed fires on a proof family's benign days >5×/day | deviation/peer_rare head role |
| 3 | **Pivot engine** | extract from `investigate.py`/`investigation_pivot.py` into `hunt/pivots.py` | bounded before/after/co-temporal queries, hit/miss/cannot-tell ledger | the 5.1 replay result reproduced live on santos | `hunt/investigate.py`, `bully/investigation_pivot.py` usage |
| 4 | **Model calls**: PLANNING + contrastive CLASSIFY | `judge_notables.py` replaced by `hunt/loe_model.py`; `judge.py` client kept | prompts of 4.2, cache by chain signature | flip test passes (same evidence → same verdict cross-family); judge AUC on chains > itemwise baseline | itemwise `judge_all`/`judge_cases`, `CASE_ORDER_HEAD` |
| 5 | **Cases are chains**: convergence ranking + `case_view` renders the ordered vector | `relate.py` shrunk to verification; `product_jobs.case_view` | chain output per 4.6 | top-5 case purity >0 on wheeler stored-run re-score; quiet-step recall@10 above census baseline on all build families LOFO | component-union `build_cases`, `CASE_WEIGHTS`, `merge.py` quotas |
| 6 | **Memory + verdict wiring** | `verdicts.py` writer wired to `hunt_case`; `knowledge.py` | chain outcomes, pivot rates, benign pool with provenance | second run after 10 analyst verdicts differs measurably (maturing metric); cold/informed both scored | — |
| 7 | **Scoreboard re-point** | `scoreboard.py` | chain step recall, link precision, quiet-step recall, order, flip test, cost | per-family table, LOFO honesty columns, printed by `--stage all` | old case-recall views |
| 8 | **Census demotion** | `behaviours.py` read planner stays; aggregation→seed input | seeds + spine supply steps; no 400 k split | no family regression in seeds' firing rate; wall time and memory down | `window_activity.py`, `order.py`, `ranking.py`, `stage2.py`, `rerank.py`, `observations.py`, `baselines.py`, `graph.py`, `hunt/episodes.py` |

Each item is offline-testable against stored runs (mocked executor/client, as the current suite
does) and carries a live gate the orchestrator runs. A capable coding model with no hunting
background can implement each from this table plus 4.1–4.6 without guessing: the state machine, the
prompts, the pivot set, the acceptance bars and the deletions are all stated.

### 5.4 The running slices U1, U2, U3 — merge, change or drop?

- **U1 (case scoring that breadth cannot win)** — **change/supersede**. Its diagnosis is confirmed
  (the falsifier note is right: signal count dominates, the top-50 cutoff strands judged cases), but
  re-weighting the bucket score is calibration of the wrong object. The chain/convergence design
  subsumes it: a member that adds no new link type adds no score, so ambient breadth *cannot* win by
  construction, not by weight-fitting. Keep U1's LOFO discipline for the convergence weights.
- **U2 (index-wide fact block)** — **keep and merge**. It is exactly the seed generators' fuel
  (`dc(host)`, first-seen, prevalence per value) and the distinctiveness input for convergence. It
  moves from "fact block on a notable" to "facts the seed statistics and pivot priors read". Already
  implemented (`a87c4207c`); no rework, only new consumers.
- **U3 (read budget that scales with the estate)** — **keep**. The loop makes it *more* important,
  not less: seeds and pivots are the budget's customers now. Already implemented (`816e05147`);
  the census's share of the budget shrinks to what seeds need.

---

## What this design does not promise

- It does not promise zero dictionaries by assertion: the seeds are structural, the prompts name
  learned source kinds, and the transition priors are keyed on step/source kinds — but the **audit
  for literals is a standing gate** (the last review's crutch audit list is the checklist).
- It does not claim the 26B can judge alone; the flip fixture stays in the suite forever.
- Exfiltration *detection* on kyoushi stays honest: there is none in the labels, and the ownCloud
  payroll ambiguity is reported as ambiguous (attribution through NAT is a time-join, and sometimes
  the answer is "cannot tell" — which the ledger now records as a first-class outcome).
