---
id: unit-capability-review
kind: mixed
title: "Security Review MCP \u2014 durable, evidence-grounded analyst review"
sources:
- type: code
  path: config/portal.yaml
  section: mcp_fleet
- type: code
  path: config/portal.yaml
  section: workspaces
- type: code
  path: config/personas/securityreviewer.yaml
- type: code
  path: portal/modules/security/tools/review_mcp.py
- type: code
  path: portal/modules/security/core/review/service.py
- type: code
  path: portal/modules/security/core/investigator/*.py
- type: code
  path: portal/modules/security/core/review_cli.py
- type: code
  path: scripts/native-mcp-service.sh
- type: code
  path: scripts/validation/review_program.py
claims: []
confidence: high
tags:
- capability
- mcp
- security
- review
---

# Security Review MCP — durable, evidence-grounded analyst review

## What

The host-native Review MCP runs on port 8943 and exposes eight lifecycle tools:
start, status, result, cancel, verdict, queue, explain, and doctor. It reads
already-indexed Splunk telemetry, stores durable run and verdict records under
`PORTAL5_REVIEW_DIR` (default `~/AI_Output/review`), and marks unfinished runs
`INTERRUPTED` after a process restart.

The `security-reviewer` workspace and `securityreviewer` persona bind those
tools to a read-only analyst workflow. T3's installed reviewer default is
`no_reader`: the review engine does not make a model verdict. The chat model
helps the analyst use the tools; the analyst owns every verdict.

## Value

An analyst can start a review, check its progress, inspect candidate evidence,
record a verdict, and see unresolved work through the same Portal workspace,
CLI, and MCP lifecycle. Durable state survives process restarts, while an
unfinished run is explicitly marked `INTERRUPTED` instead of appearing live.

## Evidence contract

`review_explain` returns a concern's claims and the exact event text the
reviewer saw for every cited event. A missing event quote is an error, not a
blank citation. `review_verdict` records an analyst decision and updates the
open queue. Neither a machine opinion nor a concern candidate is an analyst
decision.

## Investigating an estate

Splunk is the normal case. Call `investigation_start(start, end)` with a window
as UTC dates (`2026-08-20`, or `2026-08-20T13:00:00Z`) or epoch seconds; the end
is exclusive. Pass `indexes` to read only those indexes, or leave it out to read
every index the credential can see. A name that does not exist is answered with
the names that do, and an empty or backwards window is answered in the same
way, not raised. A recorded DuckDB file containing `events(t, host, source,
raw)` (the optional `index` column preserves index identity) is read instead
when `estate` names it; it is snapshotted up to the window end, and history
before the start stays available in both sources.

Every search the model writes is read as a pipeline at every bracket depth, its
first command included: only read-only commands are allowed, the `lookup()`
function is refused, and every pipeline that reads events — a subsearch,
`tstats`/`mstats`/`metadata`, an implicit search — is confined to the indexes the
analyst named by intersecting the source's own index clause with the model's
filter. `index=*`, a wildcard, `index IN (...)`, `index!=`/`NOT` and an `OR` are
safe inside that intersection; a search that names an index the source does not
have returns nothing from it and the answer says which indexes it read. A reader
whose index is an argument rather than a filter (`metadata`, `eventcount`) gets
the one index beside it, or is refused when the source has several; a bracket in
a command argument (`spath path=files[]`, `stats by qc[3]`) is a value, not a
subsearch. The Splunk connection checks its certificate unless
`LAB_SPLUNK_VERIFY` turns that off; this lab's self-signed certificate is the
documented exception, and the check script's `--insecure` overrides the setting.

`parts` (at most six by default) sets how many parts the estate is divided into,
`parallel` (three) how many sessions work at once and `lead_budget` how many
queries the connecting session gets. Each session runs independently: it does
not wait for the others between turns, so a round costs its own model calls, not
the slowest session's. Pass the returned `id` to `investigation_follow(run_id)`
to check progress or resume after a restart. `investigation_read(run_id)` gives
the report, the value checks and the coverage list; `result` gives one numbered
result and `turn` (with `session`) a model exchange. Pages continue at
`next_offset`. `investigation_cancel(run_id)` stops at the next checkpoint
(a request already in flight can finish). `investigation_hold(run_id)` keeps a
run past the store's twenty most recent for as long as it is evidence;
`investigation_hold(run_id, false)` releases it.

Answers show whole rows: about 9,000 characters per reply (one longer event is
shown whole up to 16,000, then cut in place and says so), up to 200 rows per
query and about 256 KiB of row text; a longer field or answer is cut in place
and says so, and the trailer names how many rows were shown and that `more`
continues the answer for free. A raw-event answer shows `_time`, `index`,
`sourcetype`, `host` and `_raw` and hides the search server's own bookkeeping
fields. A model `LIMIT` reports how many rows match without it, and `more` reads
the next rows of a numbered answer for free. `trace(value)` is free and numbered
like any answer, at most twenty values per session: every host and source where
one literal value appears, counted before and inside the window. The `before_days`
column counts distinct prior UTC days with matches. Splunk traces search up to
30 prior days. Snapshot traces use the history present in the snapshot. The record keeps
every returned row; the value check uses only the rows the model was shown, and each match says which session
produced that row. Coverage counts only the hosts in rows a reply actually
showed, and only when the estate itself holds that host; the view says per part
how many hosts were opened and how many the 200-entry list could not name. A
completion digest covers the whole record, and `replay` re-derives the run from
it: a match means the record is consistent with its own history, not that it is
authentic.

Each session's prompt is bounded by the seat's declared window, shared between
the sessions that run together (the connecting session, alone, may use the whole
window); the oldest answers shorten first and say so. A request is pinned to the
backend that serves the seat's model hint itself, so a busy or memory-limited
engine is waited out with back-off and fewer sessions at once rather than
answered by another engine. An answer from another model is discarded and the
turn retried; a refusal or a model change that does not clear pauses the run as
`paused` with the reason in its status, and `investigation_follow` (or
`--resume ID`) continues it from the last recorded answer.

When the estate divides into more than one part, code groups hosts by which
sources they send and how much, never by what the events mean; both sources use
the same grouping. The smallest part merges into the part with the least to look
at (fewest hosts plus sourcetypes), so no session is handed a part that is
already everyone else's. One session of the same loop investigates each part and
hands over notes; then one session, given the parts and every handoff,
re-checks across them and writes the report. A handoff is at most 4,000
characters, is fenced line by line as a colleague's notes rather than evidence,
and cannot reproduce a part boundary or a line of the loop's own framing. A
handoff that has to be cut says so in its own last line, and the session view
reports its original length. Result
numbers are unique across the whole investigation, so the lead cites and
re-reads a colleague's answer. The report view lists, per part, the hosts and
sources whose rows were actually shown and the hosts that were not opened, so
"nothing found" can be told apart from "not looked at" — a page read with
`more` counts the hosts it showed.

The lead records each case and each dismissal worth checking with its observed
facts and result numbers. The workspace's `investigation_challenge` setting
selects the seats, sides' roster size and query limits. Fresh challengers
receive the claim and their assigned side. Each must open and cite its own
rows to support a hostile or ordinary ruling. Conflicting readings or too few
cited rulings go to the analyst. A supported hostile reading reopens a
dismissal. The first page includes decisions, the evidence each rests on,
missing observations the challengers named, and coverage. The full report
and numbered rows remain available through `investigation_read`.

The CLI uses the review workspace's configured `investigation_start` seat.
Running it prints the record path and ID before contacting the Pipeline.

```sh
uv run python -m portal.modules.security.core.investigator \
  --start 2026-08-20 --end 2026-08-21                 # Splunk, every readable index
uv run python -m portal.modules.security.core.investigator \
  --indexes botsv3 --start 1787270400 --end 1787356800
uv run python -m portal.modules.security.core.investigator \
  --estate /path/estate.duckdb --start 2026-08-20 --end 2026-08-21
```

Use `--resume ID` to continue (also from a `paused` run), `--replay ID` to check a
completed record offline, `--cancel ID` to stop at the next checkpoint, and
`--hold ID` / `--release ID` to control retention. Replay re-derives the request
history, numbered queries, responses, report and value checks. Each checked
literal maps to the results containing it, with the session that produced each
row. An empty list flags a missing literal. A re-derived match says the record is
consistent with its own history; it is not proof the run happened as written.

## Embedder changes

`review_doctor` reports each stored calibration's embedder identity, Splunk
reachability and index counts, reasoning models, database integrity, and the
last run's status. When the embedder identity changes, `review_doctor(fix=true)`
rebuilds anchor vectors from stored card text and refits similarity nulls from
the private recorded benign slice. A run refuses stale calibrations and gives
the analyst the doctor repair command.

`PORTAL5_REVIEW_EMBEDDING_DIM` selects the EG2 Matryoshka dimension used by the
review embedder (default 768; supported dimensions are 768, 512, 256, and 128).
Changing it changes the embedder identity; `review_doctor(fix=true)` reprojects
the anchor index and refits the benign null before new runs are accepted.

## Why

The earlier hunt loop could leave work marked `running` without a process that
owned its lifecycle. A durable run store gives each request a terminal state,
progress record, result, and restart boundary. Separating candidate evidence
from analyst verdicts keeps machine output from silently becoming ground truth.

The host-native MCP reads indexed telemetry from Splunk for reviews and a
configured DuckDB estate for investigations. It uses the loopback embedding
service and the private local review directory.

## CLI

The same service is available through
`python -m portal.modules.security.core review run|status|result|verdict|queue|explain|doctor`.
The `review_program` system check runs both review test suites and validates
the derived review state.
