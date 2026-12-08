# Hunt verdict path: code walk and open question

**Source revision:** `d723180e8765389139340816d9003c02002ddaa1` (lane base). All
code anchors below were checked at this revision. **Scope:** read-only path
review; no live hunt, model call, record write, or replay was run.

## Evidence boundary

The requested records `c058a602` and `2ffa246f` were not present under the
stated `AI_Output/review/investigations/` store or the investigator's checked
fallback stores (`portal/modules/security/core/investigator/jobs.py:223`). The
R2 governing problem statement named by the brief was not present in this
checkout or its current Git history. The brief supplies a summary of the
outcomes, but without the records' `window`, `cases`, `findings`, `results`,
`sessions`, and `verdicts` fields I cannot verify any individual trace or
classify a case from its evidence. The table below records that limit case by
case; it does not reconstruct missing facts from the summary.

The wiki MCP is not available in this worker session. I used the checked-in
generated reference and the named hunt research document for discovery before
opening the implementation.

## End-to-end path at lane base

| Stage | Code path | What the code does |
| --- | --- | --- |
| Window and investigation | `live/hunt/run.py:_execute:162` → `portal/modules/security/core/investigator/jobs.py:create:279` → `portal/modules/security/core/investigator/jobs.py:_advance:424` → `portal/modules/security/core/investigator/loop.py:instructions:315`, `portal/modules/security/core/investigator/loop.py:318` | The runner creates the record with a `Window`; the lead is told the start and exclusive end, and that earlier events are history. With case challenge enabled, the lead is asked to hand in one case per attack. |
| Rows available to a finding | `portal/modules/security/core/investigator/evidence_splunk.py:_history:208`, `portal/modules/security/core/investigator/evidence_splunk.py:query:584`, `portal/modules/security/core/investigator/evidence_splunk.py:trace:655` | Raw queries are clamped to `[window.start - history, window.end]`; `history` is the window length with a seven-day minimum and thirty-day cap. `trace` compares before-window and in-window counts over its longer lookback. These are context-bearing searches, so a returned row can be historical. |
| Finding creation and citations | `portal/modules/security/core/investigator/loop.py:_finding_tool:225`, `portal/modules/security/core/investigator/loop.py:_finding_arguments:437`, `portal/modules/security/core/investigator/loop.py:_record_finding:1418`, `portal/modules/security/core/investigator/loop.py:cited_rows:914`, `portal/modules/security/core/investigator/loop.py:_finding_values:1401` | The model supplies `says`, claim, optional `where/who/when`, and result numbers. A finding is stored only if at least one cited result was shown to that same session and returned rows. Value checks and `unshown` are recorded as flags; they do not reject an otherwise citable finding. `cited_rows` checks session, shown count, and nonempty rows, but not whether row time is inside the target window. |
| Findings assembled into a case | `portal/modules/security/core/investigator/loop.py:_case_tool:146`, `portal/modules/security/core/investigator/loop.py:instructions:315`, `portal/modules/security/core/investigator/loop.py:_record_case:1319`, `portal/modules/security/core/investigator/loop.py:_case_steps:1165` | The lead chooses the case boundary and names covered findings. The handler resolves those IDs, keeps only result numbers shown to its session (or rows belonging to the named findings in its steps), and stores the supplied claim, facts, and ordered steps. This is model-authored grouping, not a deterministic entity/time clustering pass. |
| Case quality and `when` | `portal/modules/security/core/investigator/loop.py:_record_case:1337`, `portal/modules/security/core/investigator/loop.py:_recheck_case:1225`, `portal/modules/security/core/investigator/loop.py:speaks_to:1540` | `where`, `who`, and `when` are stored as supplied strings. Recheck records unsupported values, unshown names, thin finding links, and hostile findings buried in an ordinary case; it does not parse the case's `when` against `record.window` or refuse a case for those flags. A pre-window row that is cited can therefore be represented in a finding or case. |
| Challenge sessions | `portal/modules/security/core/investigator/challenge.py:challenged:37`, `portal/modules/security/core/investigator/challenge.py:_specs:97`, `portal/modules/security/core/investigator/challenge.py:instructions:49`, `portal/modules/security/core/investigator/challenge.py:_story:130` | Up to the configured first cases receive fresh challenger sessions. Challengers see the case facts and steps, are told the same period and that earlier events are history, and query the evidence source themselves. |
| Ruling evidence checks | `portal/modules/security/core/investigator/loop.py:cited_rows:914`, `portal/modules/security/core/investigator/loop.py:grounded:930`, `portal/modules/security/core/investigator/loop.py:bears:1111`, `portal/modules/security/core/investigator/loop.py:_record_ruling:1632`, `portal/modules/security/core/investigator/loop.py:_ruling_steps:1714` | A result citation must be a shown, nonempty result from that session; a count-only trace is not a grounded query. A counted case ruling must also have query rows showing activity named by the case. Step rulings with no grounded query rows, or rows that do not bear on the step, are downgraded to `open`. The lead's findings and cases are not subjected to the challenger's exact `_counted` rule at creation. |
| Case vote and step tally | `portal/modules/security/core/investigator/challenge.py:_counted:315`, `portal/modules/security/core/investigator/challenge.py:_step_tally:281`, `portal/modules/security/core/investigator/challenge.py:_verdict:365` | `_counted` filters the case-level hostile/ordinary votes by each ruling's own grounded query rows and bearing. `_verdict` separately passes the full challenger roster to `_step_tally`; that tally reads every stored ruling's step entries. The two inputs are therefore not the same filtered set. `_verdict` passes the resulting step counts and the filtered case vote to `_where` (`portal/modules/security/core/investigator/challenge.py:371-374`). |
| Outcome label | `portal/modules/security/core/investigator/challenge.py:_hostile_majority:250`, `portal/modules/security/core/investigator/challenge.py:_where:259`, `portal/modules/security/core/investigator/challenge.py:decide:442`; `portal/modules/security/core/investigator/render.py:front_page:662` | `_where` handles one or zero challengers, step-vote direction, case-vote direction, majority conflict, and ties. The renderer places `act` under “Cases to act on”, `decide` under “Decisions wanted”, and `ordinary` under “Examined and ordinary”. |

### Meaning of the verdict fields

- **`act`** is the code's routing label for the case, rendered in “Cases to act
  on” (`portal/modules/security/core/investigator/render.py:672-681`). For a hostile case, `_hostile_majority` returns
  `act` when at least half the case's steps are held; for an ordinary case it
  returns `act` when any step is broken (`portal/modules/security/core/investigator/challenge.py:250-256`). `_where`
  gives the step tally precedence unless the case vote conflicts, in which
  case it can return `decide` (`portal/modules/security/core/investigator/challenge.py:259-278`). Because `_step_tally`
  and `_counted` currently use different populations, this label does not
  guarantee that every step contributing to it came from a ruling accepted by
  `_counted` (`portal/modules/security/core/investigator/challenge.py:281-332`, `365-380`).
- **`decide`** is the human-review path: it is used for a missing majority,
  one challenger, an evidence/vote conflict, or insufficiently supported
  steps (`portal/modules/security/core/investigator/challenge.py:259-278`, `portal/modules/security/core/investigator/render.py:673-684`).
- **`ordinary`** means the case was assigned the “Examined and ordinary” label
  in the rendered output (`portal/modules/security/core/investigator/challenge.py:270-278`, `portal/modules/security/core/investigator/render.py:689-692`). It is
  a disposition for the case, not a claim that every finding in the record is
  ordinary.
- **`promoted`** is a separate provenance flag: it is true when the lead
  called the case ordinary and at least one counted challenger voted hostile
  (`portal/modules/security/core/investigator/challenge.py:415`). It can accompany `decide` or another `where` value; it
  is not synonymous with `act`. The renderer uses it to say “the lead called
  this ordinary” (`portal/modules/security/core/investigator/render.py:344-356`).

The available product language aligns `act` and `decide` with analyst
work queues, and the Bully/Crogl direction says rules-based code controls
decisions while the model explains (`coding_task/bully/tasks/BULLY_MODULE_DIRECTION_V1.md:25-37`). The
Bully concept source treats new findings as unproven until validated and says
to keep negative outcomes in the accumulated record
(`coding_task/bully/BULLY_CONCEPT_SOURCE.md:76-87`, `coding_task/bully/BULLY_CONCEPT_SOURCE.md:215-219`). I could not compare these details
with the named R2 problem statement because it was unavailable.

## Requested case traces

All rows are **untraceable** because the corresponding `record.json` was not
available to read. For each case the missing record fields include at least
`verdicts[].where`, `cases[]`, `results[]`, and `sessions[].ruling`; where it
also matters, the missing fields include `window`, `findings[]`, and/or
`verdicts[].case`. No case is assigned one of the requested substantive
classifications without those fields.

| Record | Case | `where` path from record | Classification |
| --- | --- | --- | --- |
| `c058a602` | 1 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 2 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 3 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 4 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 5 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 6 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 7 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 8 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 9 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 10 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 11 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `c058a602` | 12 | untraceable: `record.json` missing | untraceable: missing case, verdict, ruling, result, and window fields |
| `2ffa246f` | reported act case A (number unavailable) | untraceable: `record.json` missing | untraceable: missing `verdicts[].case/where`, ruling, result, and window fields |
| `2ffa246f` | reported act case B (number unavailable) | untraceable: `record.json` missing | untraceable: missing `verdicts[].case/where`, ruling, result, and window fields |

## Problem statement

Which cases represent activity the analyst should act on in the selected
window, using source-native rows that actually support the claimed activity,
while keeping earlier history as context, preserving real hostile activity,
and leaving split, unsupported, or time-misaligned evidence for a person to
decide? The next change must make the decision answer that product question
consistently across findings, cases, and challenger rulings: evidence eligibility
and disposition should be controlled by code, the investigation should remain
auditable at its source, and the analyst should retain the final call. This is
consistent with the Bully validation and negative-recording principle and the
Crogl-inspired code-controlled, model-explained direction
(`coding_task/bully/BULLY_CONCEPT_SOURCE.md:76-87`, `coding_task/bully/tasks/BULLY_MODULE_DIRECTION_V1.md:25-37`).

## Candidate directions, ranked

These are options for the orchestrator and operator to weigh, not settled
changes. Every proof must include the two stored days and one unseen day. In all
directions the intrusion in attack-day case 1 must remain `act`.

1. **Use a single eligible evidence set for the case vote and step vote.**
   **Property:** a step can affect `where` only when the originating ruling
   qualifies under the same grounded-row and bearing requirements as a counted
   case vote; an unsupported challenger cannot move an otherwise quiet case to
   `act`. The existing H1 proposal describes this seam
   (`docs/research/IMPROVEMENT_20261207.md:250-267`; code: `portal/modules/security/core/investigator/challenge.py:281-332`, `portal/modules/security/core/investigator/challenge.py:365-380`).
   **Live proof:** fresh held receipts for `c058a602`, `2ffa246f`, and one
   unseen day; inspect the full records' `verdicts[].where`, `steps[]`,
   `rulings[]`, `cited_nothing`, each ruling's `evidence`, and the matching
   `results[]` rows. The quiet-day action cases must not be raised solely by
   step entries from rulings excluded from the case vote; attack-day case 1
   must still be `act` on its supporting rows. **Risk:** tightening eligibility
   can demote a real intrusion if its case-level citation is weak even when a
   step has useful evidence; case 1 is the required guardrail.

2. **Make window membership explicit in the action decision while retaining
   history for context.** **Property:** an event found only before the selected
   window cannot by itself make the case an action for that window; historical
   rows remain available to explain recurrence and sequence. This follows from
   the current query lookback and unbounded case `when` field
   (`portal/modules/security/core/investigator/evidence_splunk.py:208-210`, `portal/modules/security/core/investigator/evidence_splunk.py:584-619`; `portal/modules/security/core/investigator/loop.py:1337-1353`).
   **Live proof:** on the two stored days and one unseen day, inspect each
   case's `window`, `when`, cited result/step IDs, and the event timestamps in
   those result rows. A history-only case should not be routed to `act`, while
   case 1 must remain `act` on evidence inside the attack window. **Risk:** an
   intrusion may cross the window boundary; discarding historical context
   rather than limiting its role could hide a real chain, including context
   useful to case 1.

3. **Keep reproducibility as a separate receipt gate before interpreting
   outcome drift.** **Property:** a held record either re-derives the same cases
   and labels or reports an explicit reproducibility failure; no new baseline
   or case-count tuning is inferred from a record that did not pass its own
   digest check. This is the research note's H2 direction
   (`docs/research/IMPROVEMENT_20261207.md:269-287`). **Live proof:** make held receipts for
   the two stored days and one unseen day, and retain the complete source
   records; show their code, source, window, model/backend, and verdicts. A
   replay may be used only if it passes the digest guard. Case 1 must remain
   `act` in the live attack-day record. **Risk:** receipt integrity does not
   itself reduce over-raising, and current supplied receipts are reported to
   fail before replay reaches investigation logic.

No direction proposes a scenario dictionary or a threshold tied to these
datasets.

## Replay failure location

The supplied brief reports `RuntimeError: record differs from its completion
digest` for both records. In `portal/modules/security/core/investigator/replay.py:151-159`, `replay()` checks
that the status is complete and that the stored digest equals
`record_digest(record)`; the reported exception is raised at line 158 before
the recording source is created at line 159 or investigation is re-derived.
This walk neither ran nor changed replay.
