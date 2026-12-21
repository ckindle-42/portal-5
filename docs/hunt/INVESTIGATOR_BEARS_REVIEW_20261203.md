# A ruling's evidence must bear on its case — attack on `c8e6a27a3`

2026-12-03, lane `lane/investigator-bears`, worktree `/Users/chris/projects/portal-5-investigator-bears`
(read only), tip `c8e6a27a3`, base `48a17b4ed`. Code under test:
`portal/modules/security/core/investigator/loop.py` (`named` 708, `distinctive` 715, `_spread` 649,
`bears` 725, `_keeps` 631, `_record_ruling` 824), `challenge.py` `_verdict` 181, `replay.py` 130–149.
Records read only: the quiet-day run `21b14aaafa904e8e9677e94807d2fb2d/record.json` (661 results,
10 cases, 30 rulings). Nothing here is a live run: no estate, no model, no Splunk, no service.
Probes are `coding_task/scratch/investigator_bears_review/` (`probe.py`, `probe_replay.py`), output
captured beside them. `probe.py`: **37 PASS, 6 FAIL** — five are the recorded `_keeps` mismatches in
§3.2 and one is the live record not replaying (§3.1); no other check fails.

## The rule, checked

A case's names are its literals plus each fact's head *when the hunt's results show it*; each name is
counted across the hunt's and lead's results only, `(shown, outside its busiest session)`; the rarer
half (names with `outside ≤` the median-of-lower-half) is distinctive; a hostile/ordinary ruling
counts only when a cited query shows one of those names in a shown row or keeps it in its question.

Verified on the quiet-day record (`probe.py` §0):

- `challenge.decide` reproduces all ten stored verdicts (act/ordinary/decide, counts and roster).
- **25 of 25 counted stored rulings bear on their own case**; the other five stored rulings are
  `cannot_tell` (one of those, slot 32, does not bear — it does not need to). The finding's "all 30
  rulings still bear" is one line too strong; nothing turns on it.
- **7 of 90 ordered case pairs accept the other's cited evidence** — reproduced exactly, and the same
  seven the finding names: 3→10 and 10→3 `221.226.117.24` (the same guessing run, honest), 3→4 and
  10→4 `linux_secure`, 4→5 `cassiopeia`, 4→7 and 5→7 `ssl`.
- The ranking is **a pure function of the hunt**: `distinctive` for all ten cases is identical with
  every challenger's result deleted. This is the property the change exists for, and it holds.

Two stale numbers in `coding_task/FINDING_INVESTIGATOR_BEARS_20261203.md`, not defects in the code:
its before/after table ("6 of 270") belongs to the superseded 1-in-20 rule — at the tip the same
ruling × case measure prints **15 of 270**, all from the seven pairs above; and its two quoted
scripts no longer run as written (`bears2_after.py` calls `loop._room`, deleted by this change;
`cross_bears.py` prints **46 of 270**, not the 39 quoted). The final-rule paragraph's 7/90 is correct.

## 1. How a real attack is still filed "examined and ordinary" most cheaply

The floor tests **bearing**, not **support**: `bears` (`loop.py:725`) never reads the finding, the
`because`, or whether the row distinguishes hostile from ordinary. Any row that carries a
distinctive name is a vote, whatever it says.

### 1.1 An honest but lazy model: one query, one number, one ordinary vote

On the live record, case 2 (a real attack: 176 GETs from `52.18.181.43`, a new address, "zero
occurrences in the prior 20 days") is filed **examined and ordinary** with three ordinary rulings.
The cheapest of them needs no rows at all: **R305** is a real case-2 challenger result,
`index=botsv2 sourcetype=stream:http host=jabbah 52.18.181.43 | stats count`, whose single row is
`["176"]`. It carries no case name (`_row_shows` false for every distinctive name); it bears only
because the question names the address (`_keeps`, `loop.py:631`). Fed through the real
`_record_ruling` on a copy, it records: `[ruling recorded: ordinary, on R9002]`, and `decide` keeps
case 2 ordinary (H=0 O=3). The stored ruling's own words are the shape of the failure: *"a single
one-shot burst rather than a sustained/scanning pattern"* — it read the attack's rows and called them
ordinary, and the floor counted it because the rows showed the attack's address.

### 1.2 An attacker who writes logs: one planted benign row per vote

A minimal record (`probe.py` §2: one hunt result, one case naming the brute-force address and its
host, three challengers) shows the path end to end: two challengers each query
`index=botsv2 sourcetype=access_combined 221.226.117.24 | head 5` and get the attacker's planted
benign web request; each rules ordinary citing it; `decide` returns **examined and ordinary**
(H=0 O=2). Cost: one log line and one query per vote.

The ranking does not charge the attacker for this. `_spread` (`loop.py:649`) skips every result whose
session role is `challenge`, so a planted row the *challengers* find is invisible; a planted row the
*lead* also read costs a two-name case one unit and does not demote the name (measured: the case's
`distinctive` set is unchanged after one hunt-visible planted row). An attacker only has to plant
outside the sources the lead's hunt happened to search.

### 1.3 Cheapest of all, and already in the record: a generic token does the work

The extractor keeps generic words and drops the attack's own marker. Case 1 names
`root/admin`, `admin` survives the rarer half (5 rows, outside 2 — `['179.132.142.232',
'admin', '172.31.7.219', '35.166.192.148', 'altair']`), and `admin` is carried by rows about other
hosts: R142 (growler `pan:system`, "User admin failed authentication"), R127 (gacrux web), R30
(MACLORY lastlog). `bears(R, case 1, [142])` is **True**; a re-attributed copy of R142 records an
ordinary ruling for case 1, and that **single vote moves case 1 from `act` to `decide`** (2H/1O).
One query, no contact with altair. Meanwhile the one token that identifies this attack's UA,
`Jorgee`, is not a name at all: `_candidates` keeps `Mozilla` (common, dropped) and loses the bare
word (`probe.py` §1a prints the candidate list).

The same hole swallows a case written in prose: `where: "the finance workstation"`, `who: "a service
account"` yields names `['the', 'a']`, and `distinctive` keeps **`the`** — the rarer of the two — so a
live lead row about venus's registry ("event_status=(0)The operation completed successfully.", R18)
bears on it (`probe.py` §1c; 23 live query results carry the word). A case with no specific name at
all still has a "distinctive" one.

## 2. A sound ruling this rule would wrongly refuse

The brief's four candidates, each run (`probe.py` §3.0–3d):

| candidate | refused? | evidence |
| --- | --- | --- |
| names the hunt never showed | **no** | a literal never shown is kept by `distinctive` (not in `seen`); a ruling on a row showing `203.0.113.9` is recorded |
| one busy host | **no** | a single seen name is its own median, so `growler` alone is always distinctive; R528 bears |
| narrowed search with zero rows | **yes** | R259 (`stream:http src_ip=179.132.142.232 | head 10`, 0 rows) is not citable — `cited_rows` → `[]`, `[ruling refused] … rule cannot_tell otherwise` |
| another spelling | **no** | `172.31.4.249:22`↔`172.31.4.249.22`, `2,765`↔`2765`, `17.249.92.13:5223`↔`17.249.92.13.5223`, ISO `T`↔space all match; only a defanged `52[.]18[.]181[.]43` does not, and that spelling is not in the estate |

The zero-row refusal is the one that bites a *sound* ruling: "first seen, zero prior occurrences" is
the only honest basis for an ordinary verdict on a new address, and it can never be cited as a query
(`cited_rows`, `loop.py:585`). The floor forces the model to find a non-empty row that agrees with it.

**The real wrong refusal is a case with no extractable name.** `named` keeps literals and *shown*
fact heads; a case whose facts are prose that the hunt never echoed has no names at all, so
`distinctive` is empty and `bears` is false for every row (`any(...)` over nothing). Probe: a case
`{claim: "Long-lived outbound connection", where: "workstation7", who: "svc-backup", when: "steady"}`
gets `named=[]`, and R451's netstat rows — which plainly show the connection — do not bear. Every
hostile/ordinary ruling is refused, the second attempt is forced to `cannot_tell`, and the case can
never leave `decide`; the refusal message lists no names, so the challenger is not told why. This is
unappealable and silent. A case with two ubiquitous names is fine (the rarer half always keeps one);
a case with none is unreachable.

The busy-host rejection (3c) is real but weak: case 7's `growler` and `52.40.10.231` are dropped, so a
`| stats count` row (6,463) is refused — but a count alone does not decide ordinary, and a challenger
that names `10.0.1.200` in its query bears through `_keeps`. Report it as a limitation, not a hole.

## 3. Replay with parallel challengers, and `_keeps`

### 3.1 Replay is deterministic

`probe_replay.py` runs the challenge suite's own scripted model through the real stage on a temp
DuckDB estate (no live system): three challengers in parallel, mixed ruling; then the record is
mutated and re-signed.

- the new-code record replays: `re-derived consistently`;
- global result order reversed + re-signed: replays;
- ruling order reversed + re-signed: replays, and `decide` is identical;
- ranking unchanged with every challenger result removed (§0) — so nothing a parallel challenger
  searches can move another challenger's verdict, and replay re-derives the same answer.

The live quiet-day record **does not** replay under this code: `recorded request differs from
reconstructed history` at the lead's first turn (request digest, not `checks`). It was last written 09:53,
before the lane tip was authored (11:42); I did not establish which prompt/tool difference is responsible, so this
is not evidence against the change — but it means the orchestrator must exercise replay on a **fresh**
run, and the finding's "old records are not replayed … because of `checks`/`unshown`" is not the
failure that actually occurs first.

### 3.2 `_keeps` can be fooled, and the cheap path is the exclusion

Five of eleven SPL spellings get the wrong answer (`probe.py` §5). It **accepts searches that exclude
the name**: `| where NOT src_ip IN ("52.18.181.43")`, `| where src_ip NOT IN (…)`,
`| where NOT (match(src_ip,"^10\\.") OR src_ip="52.18.181.43")`, and
`| where NOT (foo="bar" OR src_ip="52.18.181.43")` all return `keeps=True` — the `_NEGATED` regex
(`loop.py:616`) only looks at the text immediately before the match, so a `NOT` whose group contains a
call or another disjunct is invisible. A row from such a query returns everything *but* the case;
`bears` accepts it and `_record_ruling` records it. It also **refuses a phrase that keeps the name**:
`index=botsv2 "NOT 52.18.181.43"` (a search *for* that phrase) is read as an exclusion. The simplest
fix is one line: drop the question arm of `_shows` (require the name in a row); that removes the
count-row vote of §1.1 and every `_keeps` acceptance, at the cost of requiring a real row.

## 4. As an analyst: is "rarer half" the right idea for this floor?

No. It ranks frequency inside one record, not specificity, so it certifies the wrong vocabulary:

1. `admin`, `pts`, `ssl`, `linux_secure`, `auditd`, `9.0`, `section`, `load`, `the` are all
   "distinctive" because they are the least-common token *of their case*; six of the ten live cases
   rest on one such token (§1.3). A licence plate and a version string rank the same.
2. It can never come back empty for a case with one name, and always keeps at least one, so it does
   not bound evidence — it bounds the vocabulary, and every case gets a vote it can spend.
3. Rank identifiers by shape, not count: an IP/CIDR, a `host:port`, a URL host, an account, a file
   path or hash is something an event can be *about*; a bare English word or a version number is not.
   A case whose only surviving names are not of those shapes should refuse to count, not fall back.
4. Compare within the row's own sourcetype: `growler` is background in `pan:traffic` and evidence in
   `linux_secure`; a global count cannot tell them apart, which is why `cassiopeia` is "outside 0"
   (16 rows, one hunt session) and `ssl` survives while `splunk` does not.
5. Put the load on the ruling: require the name in a shown **column** (no question arm), require the
   challenger to name the field it read, and refuse aggregates (`| stats count`) as bearing — a count
   cannot distinguish hostile from ordinary, so it should not be a vote either way.

## 5. Decision

**Merge.** The change removes two real faults — a hard-searched case making its own names look common
(case 1 losing `179.132.142.232`, case 6 left with no distinctive name) and a count that moved while
challengers ran, which replay cannot reproduce — and both are demonstrated fixed: the ranking is now
a function of the hunt alone, a new-code record with three parallel challengers replays under result
and ruling permutation, and it narrows the superseded rule's wrong pairings (the author measured 42 before, 0 after; I
reproduced the tip's 7/90 pairs and 15/270 ruling-case acceptances, not the before number). It
refuses no counted ruling on the live record. Every hole in §1–§3 — bearing without support, generic
tokens, the question arm, exclusion acceptance, the nameless case — predates this commit and is not
made worse by it; they are the next change (`named`/`distinctive`/`_shows`), not this one. If the
reviewer wants one cheap gate before merge, delete the question arm of `_shows` (`loop.py:644`): it
kills the one-query count vote and every `_keeps` acceptance without touching the ranking.
