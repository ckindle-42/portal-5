# Landing checks — a day's landed changes, end to end

Every user-visible change that lands needs a live check through the real Open
WebUI → Pipeline path, not a unit test. `scripts/qat_landings.py` turns that
into one command per day of landings: it reads `git log` for a date range,
resolves each commit against `config/qat_landing_map.yaml` (the lane → case
map), runs exactly that selection through the existing QAT runner, and writes
one report with a row per landed change.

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
