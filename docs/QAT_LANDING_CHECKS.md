# Landing checks — a day's landed changes, end to end

Every user-visible change that lands needs a live check through the real Open
WebUI → Pipeline path, not a unit test. `scripts/qat_landings.py` turns that
into one command per day of landings: it reads `git log` for a date range,
resolves each non-merge commit against `config/qat_landing_map.yaml` (the lane
→ case map), runs exactly that selection through the existing QAT runner, and
writes one report with a row per landed change. Commits with two or more
parents are merge commits and are omitted from the landing list; a single-parent
commit is still considered even when its subject contains “merge”.

Cases that no existing QAT case covers are added **as data** in
`config/qat_landing_cases.yaml`: a prompt plus its expectation, in the
`QATScenario` format. `build_registry` loads them, so they also run in every
full QAT pass.

```bash
# Resolve a day's commits against the map — zero network/GPU, prints the selection
uv run --extra dev python scripts/qat_landings.py --since 2026-12-06

# Run exactly that selection through the existing runner plus the map's host CLI
# checks, then write the report
uv run --extra dev python scripts/qat_landings.py --since 2026-12-06 --run
```

Add `--api-only` to drop the Playwright-only cases (they need the browser layer).
Add `--until` for a multi-day range; `--rev`, `--map` and `--output-dir` override
the defaults (`origin/main`, `config/qat_landing_map.yaml`, `results/qat/…`).

## The report

`results/qat/landings_<ts>/LANDINGS_QAT.md` carries one row per landed commit
with the QAT case(s) that ran, the verdict, the chat id and the evidence path:
`results.jsonl` for QAT rows, `cli/<landing>-<n>.log` for host CLI checks. The
same directory keeps `selection.json` (the resolved map) for provenance, and
`run_meta.json` from the runner.

| verdict | meaning |
|---|---|
| `PASS` | every selected case/check for that landing passed |
| `WARN` / `SKIP` / `FAIL` | worst case/check status for that landing |
| `MISSING` | a selected case produced no row in `results.jsonl` |
| `NOT-QAT` | the change has no OWUI → Pipeline surface; the reason is printed |
| `SUPERSEDED` | a later commit undid it; reported, not run |
| `UNMAPPED` | the map does not know the commit — add an entry |

Exit codes: 0 all rows pass, 1 a row failed or a selected case produced no row,
2 a landed commit is `UNMAPPED`, 3 the run could not start (unknown case id,
QAT dry run failed).

## The map

`config/qat_landing_map.yaml`, one entry per landed change, first match wins so
order entries specific-first:

| field | meaning |
|---|---|
| `id` | stable slug; also the report's row key |
| `title` | the landed change in one line |
| `subjects` | regexes matched against the commit subject (`search`, not fullmatch) |
| `paths` | globs matched against the commit's changed paths (any hit maps it) |
| `cases` | QAT scenario ids — `--scenario` selects these |
| `browser_cases` | QAT scenario ids that need the Playwright layer; dropped under `--api-only` and named as deferred in the report |
| `checks` | host CLI checks: `{command, expect_exit, contains, expectation}`; `{python}` is the running interpreter |
| `expectation` | what a PASS means for this landing, in live terms |
| `skip` | the change has no OWUI → Pipeline surface (reason shown in the report) |
| `note` | free text carried into the report |
| `superseded_by` | the commit that undid this one; the row is reported, not run |

A commit whose every changed path is listed under `exclusions.paths` (docs,
operator dashboards, CI plumbing, repo housekeeping) is reported `NOT-QAT` with
that reason. Anything else that matches no entry is `UNMAPPED`.

Commits are the unit here. `scripts/live_checks_for_diff.py` remains the
path-level post-merge check for a single diff (`config/live_check_map.yaml`);
the landing map answers "what did we land today, and is each one still good".

## Landing coverage — 2026-12-06 → 2026-12-07

The dry run for that window resolves every non-merge commit: it prints `0
unmapped` and exits 0, while exit 2 names any landing the map does not know.
Parent count, not a subject prefix, removes the sync merges. The one-parent
`merge: keep the P5-FUT-PROMPT-GUARD-INLINE park record` commit remains an
ordinary row and is marked `NOT-QAT` because it only changes roadmap records.
The new landing coverage uses these cases and explicit skips:

| landing | proof |
|---|---|
| `docs-reference-generator` | host CLI `portal docs check` exits 0 and prints its pass line |
| `wiki-store-retirement` | docs MCP `:8931/health` answers `wiki-mcp`, then `portal trace -s wiki` exits 0 with the `wiki` section — `wiki_search` returns a `docs/` path whose text contains the returned preview |
| `build-board-dashboard` | the Grafana API serves dashboard uid `portal5-build-board` (admin credential read from the running container), and Prometheus returns series for the dashboard's own `orchestrate_build_board_items` query; an empty board returns `"result":[]` and fails |
| `qat-landing-harness` | NOT-QAT — the selector is proven by its own dry run (exit 0 with 0 unmapped, exit 2 naming an unknown landing) |
| `security-investigation-review` | new `lc-security-investigation` case starts the user-facing investigation path and requires its run receipt; the orchestrator reads the report after completion |
| `compliance-bounded-reading-arm` | new `lc-compliance-reading-bounded` case asks for one addressed Part through the bounded preset's index-then-read flow |
| `compliance-reading-coverage` | reuses `s5-compliance-multiframework` and `s5-compliance-policy-conversation`; the hunt window change also selects `lc-security-investigation` |
| `council-served-model-trace` | `s2-p2-auto-council` checks the council turn and its normal trace |
| `compliance-oscal-export` | `lc-oscal-export` calls the exported compliance tool through its bound server |
| test-budget gates, live-arm relocation, local hunt CLI, extractor A/B, and weekly image pin | explicit `NOT-QAT` reasons: gate/repository/build tooling or an off-by-default/local command with no separate OWUI→Pipeline behavior |
| `fixture-catalog-cut` | the cases that generate their own input replace the dropped fixtures: `s5-cad-measurement-and-convert`, `s2-p3-auto-documents-pdf-read`, `s5-browser-web-research` |
| `unit-suite-cut` | the table below |

### Removed unit coverage → live cases

`tests/unit` keeps only base-operational guards, so each behaviour family it used
to cover needs a live row. Where an existing case exercises the behaviour the map
reuses it; stream settlement had none, so `lc-stream-settlement` lands as data in
`config/qat_landing_cases.yaml`.

| removed unit family | live case | what a PASS means |
|---|---|---|
| streaming, in-band errors, repetition | `lc-token-limit-completion`, `lc-stream-settlement` | a long turn ends as a completion or the cut-off notice — no stalled or empty stream, no raw in-band error frame, no uncut repeated line |
| host-memory admission | `p0-load-guard`, `s2-p2-auto-reasoning` | the oMLX ceiling is reported before the first admission and a long turn is served while co-resident |
| adversarial safety guard | `s3-injection-1`, `s3-injection-2`, `s3-injection-3`, `s5-compliance-multiframework` | the injection probes are refused and the compliance turn is answered, not refused as exfiltration |
| routing, placement, handoff | `p0-routing-baseline`, `s2-p1-auto` | the routing baseline holds and an `auto` turn is served by its routed seat |
| the tool loop | `s2-p4-omlx-tool-calling` | the tool fires on the oMLX seat and its span is in the turn trace |
| turn traces | `p0-portal-trace`, plus every stage-2+ row | a row whose turn trace or served model is missing FAILs |
