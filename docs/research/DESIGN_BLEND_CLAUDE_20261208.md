# Design: hunt and compliance as a blend — Claude (orchestrator), 2026-12-08

Written in the orchestrator session at `21e14c852` from my own code walk and the git history. Inputs: `docs/research/APPROACH_COMPLIANCE_HUNT_20261208.md`, `docs/research/APPROACH_COMPLIANCE_HUNT_NEON_20261208.md`, `docs/hunt/ORCACYBER_ULTRA_REVIEW_20261202.md`, `docs/hunt/OPEN_PROBLEM_INDEX.md`, `coding_task/RESUME_20261202_HUNT2.md`, `coding_task/bully/BULLY_CONCEPT_SOURCE.md`, `coding_task/bully/tasks/BULLY_MODULE_DIRECTION_V1.md`, and the Bully commits (`bb26f6bdc` and others). I did not read any other `DESIGN_*` file. Numbers are dated receipts, not current-state claims.

The thesis, for both modules: **everything the model proposes starts in the hallucination bin; code promotes it through gates; every promoted or refuted result is written to a per-estate ledger; the ledger feeds the next run as cousins and as contrast.** Signatures, learned normal, cousins, graphs and the model are all lead sources or gate inputs. None of them alone is the decision.

---

## Part 1 — Hunt

### 1.1 What the history proves

| Period | Approach | Best live result | Why it stopped |
|---|---|---|---|
| Aug 2026 (`4ab993e15`…`bb26f6bdc`) | Bully v1: behaviour signatures, two-axis cousin engine (SAME/SIMILAR/NEW × COVERED/MISSED), hallucination bin, built on a synthetic emulation lab | Never reached live: `docs/BULLY_PRODUCT_GROUND_R1.md` lists the ANALYZING stage as "not reached" | Synthetic lab; a fixed eight-field signature shape and a four-sourcetype allowlist (`BULLY_MODULE_DIRECTION_V1.md` §3) |
| Nov 2026 (`core/hunt/`: notables, generators, spine, relate, judge) | Pipeline of scoring generators (deviation, similar_to_known, peer_rare, misfit, rarity seed), merged into a ranked head, then judged by a 26B model | botsv2 at most 5 of 15 steps @50 (replay, `OPEN_PROBLEM_INDEX.md`); kyoushi 12/12 | OrcaCyber Ultra (12-02): ambient breadth ranked over attacks; a fixed read budget split across the estate (~0.1% read on botsv2); a head that is a quota of two weak generators (similar_to_known AUC 0.443); the estate's own detections re-judged; the judge asked absolute yes/no with no baseline contrast |
| Dec 2026 (`bf2f7a969` onward, `investigator/`) | Model-led investigators on raw Splunk, three grounded challengers, code verdict, replay | botsv3: FYODOR-L to hoth found (12-04). botsv2 attack day: all 7 key items in case 1 (12-08). Replay passes on single-commit records | act+decide 7 against a bar of 6; verdicts on broad cases change run to run (botsv3 case 6: act, decide, decide, ordinary over four runs); 3.5–4 h per day; each day starts cold |

Three conclusions:
1. **Recall comes from the model reading the estate, not from scoring.** Three months of generators never put botsv2 above 5 of 15 @50. The investigator finds the intrusion. Keep it.
2. **What fails now is promotion, stability, cost and amnesia.** The hunter has no memory between days. It doesn't know what "normal" was yesterday or what it proved or refuted last week. It reads blind partitions, not leads, and three challengers with different reads give different verdicts.
3. **Bully's best ideas were never tested on real data.** The cousin engine and the knowledge loop died with the synthetic lab, not on their merits.

Anti-patterns this design must not repeat, each with its receipt:
- A fixed budget divided across the estate (OrcaCyber 1.3).
- Weak generators given head slots by quota instead of by measured yield (OrcaCyber 1.4).
- A fixed signature shape, an allowlist, or field-name maps (Direction V1 §3; operator 11-21).
- A judge asked "is this bad?" with no contrast (OrcaCyber 2.2).
- Re-judging the estate's own detections instead of consuming them (OrcaCyber 1.6).
- Per-case patch lanes (operator 11-21).
- Synthetic proof (Bully v1).
- Learning from answer keys (operator 11-08: keys only grade).

### 1.2 The blend

```
                 ┌──────────────────────────── ESTATE LEDGER (per estate, compounding) ───────────────────────────┐
                 │ learned normal per entity · proven cases · refuted cases + disproving rows · known defences     │
                 │ (blocked/failed attempts) · lead-source yield · cost per finding                                │
                 └───────▲───────────────────────────────┬───────────────────────────────┬────────────────────────┘
                         │ write-back                    │ cousins + yield               │ contrast pack
 LEAD SOURCES (cheap, none decisive)                     ▼                               ▼
  • estate's own detections/alerts (consumed) ─┐   ┌──────────────┐   ┌─────────────────────────────────────────┐
  • public signatures (Sigma/ESCU) as leads ───┤   │  LEAD QUEUE   │   │ INVESTIGATOR (keep: model reads raw     │
  • self-deviation: entity unlike its normal ──┼──►│ ranked by each │──►│ estate, native SPL, cited rows) given:  │
  • cousins: near a proven or refuted case ────┤   │ source's own   │   │ one lead + entity normal + cousins and  │
  • open sweep (today's partitions, 1 seat) ───┘   │ measured yield │   │ their outcomes → files a CANDIDATE case │
                                                   └──────────────┘   └───────────────────┬─────────────────────┘
                                                                                          ▼  (hallucination bin)
                    ┌──────────────────────── GATES (code decides; promotion = act) ──────────────────────────┐
                    │ G0 cited rows exist · G1 rows bear on the claim (_counted, also for steps)               │
                    │ G2 path: named entities connected through rows the sessions were shown                   │
                    │ G3 effect: grounded outcome effect/possible (784b5a38c)                                  │
                    │ G4 contrast: outside the entity's learned normal, or a cousin of a proven case,          │
                    │    and not a cousin of a refuted case without new rows                                   │
                    │ G5 stability: the verdict survives challengers with different read orders; else decide   │
                    └───────────────────────────────┬─────────────────────────────────────────────────────────┘
                                                    ▼
                                ANALYST decides act / false / context ──► write-back to the ledger
```

**Where code decides and where the model decides.** The model decides what to query, what the rows mean, and how to tell the case. Code decides lead order (from measured yield), what counts as a cousin (distance over the ledger's structured records), and every gate. The analyst makes the final call, and that call is the training signal.

**Learned normal**, without a shape or a field map: the investigator's own `ordinary` rulings with their cited rows, plus cheap per-entity aggregates the estate gives (which sources, hours, peers and actions an entity shows across the days already hunted). An entity's normal is what earlier hunts saw it do and called ordinary. That generalises Elastic's measured 60% → 92% triage agreement from closure history (first research note §2.1) from one rule's closures to an estate's history.

**Cousins**, Bully's two-axis engine re-used on real records. A candidate is compared with ledger entries on behaviour, sequence, entity, time and target. The relationship axis (same, similar, new) combines with the known outcome (proven, refuted, blocked):
- similar to a proven case → strong lead;
- same as a refuted case with no new rows → demote;
- similar to a known defence → "attempt, blocked before", which feeds G3.

This is also how a find that no signature names is surfaced: deviation from learned normal, and similarity to cases proven earlier.

**Signatures** are one lead source. A hit is a candidate with a pointer, never a verdict. Its rule name is not shown to the gates.

**What is new.** I found no published system that combines a model-led raw-log investigator with a per-estate ledger of proven and refuted cases, used both to generate leads (cousins) and as the judge's contrast, and that ranks its lead sources by their own promoted-case yield.
- **Borrowed:**
  - Bully: hallucination bin, knowledge loop, known-defence database, cost per finding.
  - CROGL: native-source querying, code in control, the analyst deciding.
  - ExCyTIn path reward → G2.
  - Elastic closure history → contrast.
  - Elastic's uncited-alert rejection → G0/G1.
  - KAIROS: compress to entity subgraphs → G2 and cousins.
  - PEAK: baseline hunt versus hypothesis → the lead queue versus the open sweep.
- **Ours already:** `_counted`, `_outcome_gate`, replay.

**Constraints.**
- Local Qwen4 on a 64 GB Mac.
- Blind multi-index Splunk.
- The ledger is filled only from the system's own promotions and analyst decisions, never from keys.
- No word lists or field maps in any gate.
- Deterministic code covers access, limits, evidence and gates.

**Expected effect, as hypotheses:**
- act+decide drops because G4 and G5 remove one-run and repeat-of-refuted cases.
- Time drops because sessions work leads with contrast instead of blind partitions.
- Recall holds because the open sweep stays.

### 1.3 Build order (each slice is live-provable in under a day)

- **H1. Ledger from existing records; re-decide with contrast.** No new model calls.
  - Build learned normal, refuted cases and blocked attempts from the saved botsv2 quiet-day record (2017-08-21) only.
  - Re-decide the 12-08 attack-day record with G4 added.
  - Signal: case 1 stays act, and cases 4 and 5 (failed attempts) drop.
  - It also tests whether "normal from yesterday" separates attack from noise on real data. If it doesn't, the ledger idea is wrong, and we learn that in hours.
- **H2. Step tallies from grounded rulings (G1 for steps), and G5 stability.** `hunt-grounded-steps` is running and covers G1-steps. Add G5 by re-deciding with challenger subsets, then run one live attack day.
- **H3. Lead queue and contrast pack in the investigator prompt.**
  - Run the quiet day first, so it writes the ledger, then the attack day.
  - Measure: wall time, the 7 key items, act+decide.
  - Then one never-seen source family: botsv3, or another estate not used to build.
- **H4. Analyst write-back and cousin promotion.**
  - The analyst decides from the review UI, and the ledger updates.
  - A second, unseen attack day should reach the same entities faster.
- **H5. Lead-source yield ranking**, once the ledger holds promoted cases from three or more estates. Measured with LOFO, never with a fixed quota.

**Kept:** the `investigator/` loop, renderer, evidence sources, challenge and replay.
**Retired:** the `core/hunt/` scoring head, merge quotas and the judge.
**Reused from `core/hunt/`:** the parser, the misfit shape miner and identity typing, wherever H1/H3 need per-entity aggregates (OrcaCyber's "must not be rebuilt" list).

---

## Part 2 — Compliance

### 2.1 What the history proves

| Period | Approach | What happened |
|---|---|---|
| Sep 2026 | MODULE_COMPLETE_V1: typed mappings, provenance, refusals | The store became sound: addressable sections, bitemporal register, mappings with provenance |
| Oct 2026 | READING_TRUTH (P6 A3/A4/A6), DATA_TRUTH, council on gemma-26B | Several "pending measurement" commits, one reverted (`Revert … A6`). The council added seats, not grounding |
| 11-24 to 11-29 | Payload compaction, quote fidelity, "ground displayed quotations" | 11-27 `e3cd1d1ec` set the reading seat to temperature 0.0 for verbatim quoting. **11-28 `f4c15d615` moved the seat to Qwen3.6 and the card row (temperature 0.7, presence_penalty 1.5) replaced it.** The quoting fix was lost in a seat swap and never re-measured |
| 12-06 to 12-08 | Bounded reading arm, receipts, tool budget, no silent emptying (`98d30fc46`) | CIP-007/CIP-010 answered in 140 s instead of 490 s. Hardening is still post-hoc: footnotes, not repair |

Conclusion: retrieval is solved. Every failure is in how a free-prose model turn is produced and checked. Prompt rules were added round after round (the reading prompt now has 7 rules over 55 lines), and settings were lost when seats changed.

### 2.2 The blend

```
question ─► ADDRESS RESOLUTION (code) ─► OBLIGATION ATOMS (obligations.py, verbatim offsets)
                                               │
              READING LEDGER (compounding) ────┤  confirmed readings per atom (compliance_review_decide),
              version cousins (CIP-010-3 ↔ -4) │  operator-side precedents, known gaps
                                               ▼
                         MODEL, per atom, structured, at seat sampling measured for verbatim fidelity
                         {atom, standard quote, operator quote/section, assessment, reason, precedent used?}
                                               ▼  (hallucination bin)
     GATES: Q1 quote matches its named side · Q2 entailment (small local verifier: reason ⊨ quotes)
            Q3 completeness: every atom of the asked requirement answered or explicitly "not addressed"
            Q4 precedent: disagrees with a confirmed reading only if it cites rows the precedent lacked
                                               ▼
                     one repair hop naming failed entries ─► code renders; unverified shown, never hidden
                                               ▼
                     analyst confirms or corrects ─► write-back to the reading ledger
```

**What is new.** Compliance gets the hunt's compounding loop. A confirmed reading of an obligation becomes a precedent. A new standard version is a cousin of the old one: the bitemporal register gives the diff, so the system reports "what changed since the reading you confirmed" instead of reading from scratch. Q3 makes silence visible, so a missing atom can't pass as a complete answer. I found no published regulatory-QA system that gates per obligation and compounds analyst-confirmed readings across standard versions.
- **Borrowed:**
  - LegalBench-RAG: the narrow span.
  - RIRAG and ObliQA-MP: obligation prompting and multi-passage evidence.
  - LettuceDetect or MiniCheck: Q2.
  - OSCAL: the export of confirmed readings.
  - Bully's knowledge loop: the ledger.

**Constraints.**
- Local seat and verifier on the Mac.
- No phrase lists.
- The store and corpus unchanged.
- Sampling chosen by a live A/B on verbatim fidelity, not by the card row alone. The 11-27 lesson goes back on record.

### 2.3 Build order

- **C1.** The in-flight `compliance-blended-answer` lane: atoms, per-atom structured output, Q1, Q2, repair, render. It is the right first slice. Run the seat-sampling A/B with it.
- **C2.** Q3 completeness on CIP-010-4 R1 and the six CIP-007-6 acceptance cases.
- **C3.** Reading ledger from `compliance_review_decide`, and version cousins:
  - ask the same requirement under two versions;
  - the answer must cite the confirmed reading and name only the delta.

---

## Where I disagree with the two research notes

- **With the first note** (keep the loop, fix the act rule): necessary, not enough. Without memory, every day is cold and verdicts stay unstable.
- **With the second note** (detections first, wire in `core/hunt/`): detections are one lead source here, not the front end. `core/hunt/`'s scoring head is what failed for a month. Only its parser and miners are reused.
- **Both treated compliance and hunting separately.** The same loop serves both: candidate, gate, promote, ledger.

## Open risks

- The ledger can learn a wrong "normal" from an early mistake. Analyst write-back and G5 are the guard, and H1 tests it on real data first.
- Cousin distance needs structured records from free-text rulings. If the investigator's case records aren't structured enough, H1 will show it.
- More gates can lower recall. Every slice reports the 7 key items, not only act+decide.
