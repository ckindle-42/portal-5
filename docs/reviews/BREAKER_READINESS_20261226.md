# Breaker 1.0 readiness review — 2026-12-26

Independent audit of Portal 5 at HEAD `ae535fac1` (2026-12-26) against the operator's bar for
cutting over to a stable, public 1.0 product. Formed from the tree, the grading code, and the
live run receipts under `results/qat/` (outside git); earlier assessments in `docs/reviews/`
were read only after the findings below were on disk, and are cross-checked where noted.
Every claim is marked **verified** (I read the receipt/code/commit myself), **inferred**
(reasoned from verified facts), or **unknown** (needs a read I could not make).

## Verdict

**Not ready to cut over today; close.** The two core modules have current, green, end-user-path
live evidence, the defect register is substantially honest, and the migration plan is accurate
enough to execute. What is missing is exactly what the operator's bar names first: no single
receipt shows one clean, unbroken end-to-end QAT. The Dec 21–26 evidence is stitched from
section slices across six git SHAs and ~20 receipt directories; the largest receipt in that
window is 38 acceptance rows against a planned roster of 267; and HEAD has moved 20 commits past
the last receipt with Pipeline- and compliance-touching changes unproven. One *current* full
`uv run python -m live.qat` at one configuration, green, is the missing artifact.

**Correction (2026-12-27).** The claim that no full single-configuration run exists is wrong:
`results/qat/release_full_e1ee6032c_20261202/` holds **252 rows at one git sha**
(`16ad6c00750f`, 2026-12-02, ~3h15m) — 244 PASS / 4 FAIL / 3 SKIP / 1 WARN — and
`release_full_cf02c975b_20261201/` holds another 252-row single-sha run. The harness has
completed the full ladder; what is missing is a *recent* one. Both predate ~100 commits,
the Qwen3.6-27B MTP seat swap and the compliance served-window change, so neither can carry
a cutover. Read §1.1 as "no current full run", not "no full run has ever completed".

**Grading correction (2026-12-27).** The paragraph below describes the grading as it stood at
`ae535fac1`. Measured at that commit, 131 of 187 chat/pipeline rows read nothing but "a turn
happened from the right model", all 20 stage-4 `-tools` rows passed with `tool_calls=0`, and
eight workspaces had no machine-graded row at all. Fixed on 2026-12-27 (see the QAT grading
commit): 122 of 187 rows are graded, every workspace has at least one graded row, declared
tools are enforced, ungraded rows are reported separately as `smoke-only`, and
`--cutover` fails the run on any unannotated SKIP/WARN. A green full run before that change
would have been weaker evidence than its verdict line implied.

---

## 1. The operator's bar, part by part

### 1.1 "One clean, unbroken end-to-end live QAT" — NOT MET

**Verified.** The planned ladder is 267 scenarios in sections S0–S9 (`uv run python -m
live.qat --dry-run` at HEAD: S0=21, S1=14, S2=53, S3=16, S4=21, S5=47, S6=14, S7=33, S8=36,
S9=12 — total 267). No receipt in `results/qat/` contains a full run:

- `unified_20261221` + `unified_20261221_S4..S9` (2026-12-21/22, shas `d7ab590fb`, `8b0b27045`,
  `8ff9cfab`): the run was executed section-by-section with `resume/append` stitching. S3
  crashed mid-run (its directory holds `results.jsonl` only, no report — verified). Section
  verdicts: S4 16 PASS/1 WARN, S5 28 PASS, S6 10 PASS/1 FAIL, S7 27 PASS, S8 30 PASS, S9 10
  PASS. Re-verifies on 2026-12-22 then found 6 FAIL in S2, 2 FAIL in S3, 2 FAIL in S6
  (`reverify_20261221_S2/S3/S6`).
- `live_verify_fixes_20261222` + `live_verify_trace_fix_20261222` + `live_verify_follow_20261222`
  (2026-12-22): targeted re-runs that turned every 2026-12-21/22 FAIL green individually
  (verified per-scenario last states below).
- `live_S1_security_20261225`, `live_module_verify_20261225`, `live_S0_20261226`,
  `live_S5_daily_rag_mem_20261226`, `live_S6_cad_20261226`, `live_coding_routing_20261226`,
  `live_S8_media_stt_20261226` (2026-12-25/26): seven partial section slices at three different
  git SHAs (`26ec7d4003`, `a7b34afcea`, `cb78b2b122d`), 66 acceptance rows total.

What a PASS means here (from the grading code — **verified**): a stage-2/4 row PASSes when the
pipeline trace names the workspace's primary served model, no raw tool error leaked, output
hygiene held (no CJK/tags/repetition), the answer is non-empty, and any scenario-specific
content claim held (CAD dimensions, artifact URLs); stage-5 human-grade rows add artifact
content checks (DOCX text, WAV duration/RMS, image variance, ffprobe video duration, CAD
geometry deviation); the `u5-C*`/`u5-S*` rows grade through `scripts/uat_owui_live.py` —
compliance rows verify quoted spans verbatim against the compliance store
(`grader_v3.verify_quotes`), security rows require the named Casefile tool spans and fetch the
server-side receipts, and fail-closed behavior is asserted. WARN never blocks; exit code 1 is
FAIL/BLOCKED only. Generic stage-2 smoke rows are turn+hygiene+served-model rows, not full
rubric proofs — the capability claims live in the stage-5/u5 rows.

**Inferred:** every individual FAIL from the 2026-12-21/22 window has a green re-run (last
states, newest receipt wins — verified from `results.jsonl` mtimes): `s2-p1-auto-coding` PASS
(`live_verify_fixes_20261222`), `s2-p3-auto-coding::cad` PASS (`live_verify_fixes_20261222`),
`s4-auto-compliance-core` PASS (`live_verify_trace_fix_20261222`),
`s5-compliance-policy-conversation` PASS (`live_verify_fixes_20261222`),
`s5-cad-measurement-and-convert` PASS (`live_S6_cad_20261226`), `u5-C01..C08` all PASS (spread
over `live_verify_fixes_20261222` and `live_module_verify_20261225`). But those greens were
earned at different SHAs and never re-demonstrated together in one configuration.

**Verified:** HEAD `ae535fac1` is 20 commits past the newest QAT sha `cb78b2b122d` (14:31 on
2026-12-26), including `9a771913a` (router prefix-cache session metrics),
`5b83879e6` (compliance served-window candidate sorting), `361d57c45` (binresearch default
`-ctx96k` tag + JSON tool-call replay), `70714c51a` (launch.sh oMLX custom memory-guard tier),
`7ab13f4b8` (ReviewStore/RunStore mkdir), `c8bc73882` (OWUI `SYSTEM_MODEL_EXTERNAL` seed) —
none has live QAT evidence.

### 1.2 "Security hunting and compliance work in live use" — MET with honest bounds

**Security — verified.** `live_S1_security_20261225` (sha `26ec7d4003`, 2026-12-25): all six
Security Analyst UAT journeys PASS through the real Open WebUI path —
`u5-S01_benign_control_estate` (benign control returned no lead; false-positive control),
`u5-S02_web_lab_hunt_investigate_scope_bare` (hunt→investigate→scope with bare-indicator
inference, 3 turns), `u5-S03_fresh_vulhub_challenge` (attempt-vs-compromise on a fresh Vulhub
capture), `u5-S04_review_queue_then_casefile`, `u5-S05_cloud_identity_o365_bec` (independent
discovery, 9 tool calls), `u5-S06_ot_ics_fail_closed` — plus the `security-reviewer` smoke,
persona-pin and adaptive rows (12/12 PASS). `docs/SECURITY_UAT_HANDOFF.md` (2026-12-20,
operator-approved) records the demonstrated capabilities and the honest bounds: network-sensor
long-span ranking is PARTIAL, OT/ICS independent discovery is UNPROVEN (fail-closed behavior
proven), scope bare-indicator auto-infer is component-verified but not yet live-product
exercised. Those bounds are watch items in the handoff, not claims.

**Compliance — verified, with the pre-service caveat.** The eight conversational journeys
(`u5-C01..C08`, `scripts/uat_owui_questions.yaml`) all have green last states: C01/C03/C04/C07/
C08 PASS 2026-12-22, C02/C05/C06 PASS 2026-12-25 (`live_module_verify_20261225`). The rows
grade data-truth, not format: quoted spans are verified verbatim against the compliance store,
`CONCLUSION:` values are asserted (`PARTIAL`, `INSUFFICIENT_EVIDENCE`), binary certification is
forbidden (C08). `docs/COMPLIANCE_UAT_HANDOFF.md` (2026-12-13) records the measured gradings
(two-family rubric, quote-verification rates, unseen-scenario runs). Two caveats keep this from
being an unqualified MET: the module's own acceptance flag is still
`IN_SERVICE = False` (`scripts/validation/compliance_acceptance.py:60`), which downgrades
validator FAILs to WARN (`scripts/validation/compliance_data_truth.py`,
`scripts/validation/compliance_currency.py`) pending the V6 ACME acceptance gate — the
conversational product works, the formal acceptance ladder has not been closed
(V6-COMPLIANCE-MEASUREMENT-PENDING); and commit `5b83879e6` (2026-12-26, compliance
served-window sorting) postdates the newest compliance journey receipts.

### 1.3 "Known bugs worked out, known limits honestly stated" — LARGELY MET

The register (`KNOWN_LIMITATIONS.md`) is maintained and its entries check against HEAD — the
spot-checked mechanisms all exist: `LOAD_GUARD_CEILING_GB` (unset ⇒ live ceiling,
`portal/platform/inference/load_guard.py:123`), `AUTO_RAG_ENABLED` default false
(`portal/platform/inference/router/context_inject.py:47`), `peer_rare` weight 0 and
`MISFIT_MAX_SHARE` (`portal/modules/security/core/hunt/notables/{merge,misfit}.py`),
`VL_TEXT_GATE` 0.88/absolute (`portal/platform/retrieval/fusion.py`), per-user concurrency
(`portal/platform/inference/router/concurrency.py`), the phi4-reasoning exclusion comment
(`config/backends.yaml:768`). One entry is stale — see §2. Earlier assessment cross-checks:
`docs/reviews/gaps_features_20261125.md` §1 (hunt relate budget crash) fixed by `0a70ce184`
(2026-11-28), its §3 (oMLX tier override reverted by `./launch.sh up`) fixed by `70714c51a`
(2026-12-26, though the host still runs balanced — the fix makes the override *survivable*, it
does not apply it); `docs/reviews/churn_review_20261218.md` F1 (detached RequestSlot leak on a
preamble disconnect) fixed at HEAD — the preamble yield now sits inside the `try/finally` in
`_stream_with_preamble` (`portal/platform/inference/router/streaming.py:2477`, cleanup in
`finally`). The Nov-25 QAT-grading second opinion's token-grader findings were addressed: the
math grader is negation-aware and requires the derivative check and 0.718
(`uat_behavioral.py` `_asserts_integral_result`/`_THREE_PLACE_DECIMAL`), the SQL grader matches
totals on number boundaries, persona checks use real contract functions
(`_asks_real_clarifying_question`, `_correlation_contract_held`,
`_spreadsheet_shows_computed_c1`).

### 1.4 "Only the running system counts" — MET AS METHOD, with the caveat that the run is not one run

All acceptance claims above are receipts from the live stack (real OWUI turns, real Casefile
receipts fetched from `review-mcp`, real store-backed quote verification). The gap is coverage
of the *whole* ladder in one configuration, not the method.

---

## 2. Defect and limitation check against HEAD

### 2.1 Register entries checked (all verified real unless noted)

| Entry | State at HEAD | 1.0 severity | Blocks? |
|---|---|---|---|
| V6-COMPLIANCE-MEASUREMENT-PENDING / `IN_SERVICE=False` | Real (`compliance_acceptance.py:60`; downgrades in both validators) | High for a *compliance* 1.0 claim | **Decision blocker**: ship with the downgrade documented, or close the V6 ACME gate first |
| P5-OMLX-CEILING-001 | Real: balanced ceiling moves with free memory; fixed budget machinery exists (`LOAD_GUARD_CEILING_GB`, and since `70714c51a` the custom tier survives `./launch.sh up`) but is **not applied** on this host — the 2026-12-26 S0 receipt reports ceiling 36.8 GiB live | High: admission verdicts vary with free memory; this was the cause of the 2026-12-22 `s2-p1-auto-coding` 507 refusal (INFRA_ENV_GAP) | **Operator decision + live proof** before 1.0 |
| P5-ROAD-SEC-001 (privileged DinD) | Real, OPEN BY CHOICE | Medium (hardened environments) | Release note |
| P5-HUNT-BOTSV2-001 (notables recall 3/15 dated) | Real for the `hunt/notables` path (`peer_rare` 0, `MISFIT_MAX_SHARE` 0.01 in code); product hunt path is Casefile, which passes S01–S06 | Medium (scoped to the legacy path) | Release note + dated figures only |
| SEAM-V1-AUTORAG-001 (auto-RAG never ran in production) | Real: `_AUTO_RAG_ENABLED` false default | Low (off by default) | Release note |
| T3-COMPLIANCE-REG-001 item 3 (newer NERC versions published) | Real (register reports "verify enforcement date") | Low-medium for compliance users | Release note |
| P5-NPX-CACHE-001, P5-ENGINE-CORE-001, P5-PY315-001 | Real dependency holds (mcp-docker-server@1.0.1 transitives; held torch/transformers in music/video-mlx venvs; venvs below 3.15) | Medium for a public 1.0 security posture | Release note (security section) |
| P5-OLLAMA-STREAM-ABORT-001, P5-LOADGUARD-PS-001, P5-LOADGUARD-SWAP-001, P5-OMLX-PREFIX-CACHE-001, P5-OLLAMA-STORE-001, P5-OLLAMA-OPTIONS-001 | Real; pipeline-side containment present as described | Low-medium | Release note |
| P5-MODEL-PHI4REASONING-001 | Real (`config/backends.yaml:768` exclusion comment) | Low (one model unavailable) | Release note |
| P5-CMPL-PROMPT-001, BULLY-DISCOVERY-TRUTH-LEAK-001, T2-RAG-TAU-001, T4-COMPLIANCE-CHANGE-001 | Real, scoped to offline eval/council paths, not the product conversation path | Low | Release note |
| P5-OLLAMA-V1-SAMPLING-001 | **STALE in part** — see §2.2 D1 | Medium (register honesty) | Fix the register |

### 2.2 Defects found in this review that no earlier list carries

- **D1 — `P5-OLLAMA-V1-SAMPLING-001` residual list no longer matches the code.** The entry
  says `tool_choice=required` does not force a call, `keep_alive` is not forwarded, and
  production seats still carry a `repeat_penalty: 1.05` substitute for presence 1.5. At HEAD:
  (a) `tool_choice=required` is enforced by a bounded pipeline re-ask
  (`portal/platform/inference/router/tool_repeat.py` `REQUIRED_TOOL_REQUEST`, wired via
  `required_choice` in `streaming.py:1442` and `tool_repeat.py:398`); (b) `keep_alive` IS
  forwarded — platform default, workspace override wins (`validation.py:636-644`,
  `_ollama_keep_alive` gives eval lanes a short expiry); (c) production seats now configure
  `presence_penalty: 1.5` directly (`config/portal.yaml:792,801-802,860`) with
  `repeat_penalty: 1.0`. The engine-level facts stand (Ollama has no field; `num_ctx` inert);
  the user-facing residual bullets do not. **Verified.** Severity: register accuracy. Fix the
  entry before a public 1.0 — a public repo's limitation register is a promise.
- **D2 — stitched verdicts mix configurations without a headline flag.** `report.py`
  `_one_configuration()` returns None when rows disagree, and `_one_configuration_lines()`
  then emits **nothing** — the verdict line still counts the mixed rows. Per-row lineage is
  stamped (git sha + both config hashes in `run_meta.json` and the lineage table), so the mix
  is discoverable, but the headline verdict does not mark it. **Verified** (code + the
  `unified_20261221` stitched receipt). Severity: medium for any future stitched report; one
  line in `write_markdown` fixes it. The Nov-25 second opinion asked for a stitch refusal; the
  receipts landed, the refusal/flag did not.
- **D3 — u5 FAIL rows are hard-classified `MODEL_QUALITY_GAP`.**
  `live/qat/unified_suites.py:178` sets `classify_defect(model_output_miss=True)` on every
  non-PASS u5 row. The 2026-12-21 compliance-store `FileNotFoundError` (a harness bug, fixed in
  `8b0b27045`) was therefore reported as model-quality failures across the C01/C02/C05/C06 rows
  until the re-verify said otherwise. **Verified** (receipts
  `reverify_20261221_S2`/`_S3` + code). Severity: medium — defect census misleads triage.
- **D4 — the STT accuracy row can never go green in a fresh clone.** `_grade_stt_case` sets
  `operator_review_required=True` and checks ASR word overlap only when `_gold_transcript`
  finds the fixture; `tests/fixtures/audio/` is not in the tree (untracked in the live
  checkout), so `s5-media-stt-accuracy` structurally WARNs on every run (2026-12-26 S8 receipt
  shows exactly that). **Verified.** Severity: low-medium — a permanent WARN in the acceptance
  matrix either needs the fixture committed or an explicit annotation.
- **D5 — dangling untracked references in Tier-1 docs.** `KNOWN_LIMITATIONS.md` cites
  `coding_task/TASK_MODEL_REFRESH_V7.md`, `TASK_MODEL_REFRESH_V8.md` and
  `coding_task/REPORT_OMLX_CEILING.md`; `docs/BREAKER_V1_MIGRATION_PLAN.md` cites
  `coding_task/BREAKER_PART1_REFERENCE.md`. `coding_task/` is untracked (verified:
  `git ls-files coding_task/` is empty), so these paths do not exist in a fresh clone and
  `docs/reviews`-grade readers of a public repo hit dead references. **Verified.**
  Severity: medium for the public cut; move the content into tracked docs or drop the refs.
- **D6 — `live_personas_verify_20261225` is an empty receipt** (`run_meta.json` only, no
  rows). Harmless but it is a run directory that records nothing; if it was a crash, the
  persona-verify lane has no receipt. **Verified.** Severity: low.
- **D7 — `mcp_ocr` was down on the live host at the 2026-12-26 S0 run** (31/32 services
  healthy; `mcp_ocr: down`). The S0 verdict still WARNs, not FAILs. **Verified** from the
  receipt. Severity: low infra — must be green at cutover time.
- **D8 — 20-commit unproven drift at HEAD** (§1.1). Not a code defect; a readiness gap. The
  riskiest single change is `5b83879e6` (compliance served-window sorting) because it postdates
  every compliance receipt. **Verified.**

### 2.3 What I could not check

- The compliance store and `data/private/` are out of scope by brief; the store-backed quote
  verification is taken as designed-and-passing on the receipts' word. **unknown**
- The 38 live LaunchAgents figure in the migration plan: `launchctl list | grep -c com.portal5`
  currently returns 39 (verified live read) — one more agent than the plan's 2026-11-24 audit.
  Benign drift, but the plan's numbers are receipts, not constants.
- No full-ladder dry-run diff against `config/portal.yaml` module toggles beyond the S0
  exposure-gap receipts (`designed == seeded (25 presets)` PASS 2026-12-26 — verified).

---

## 3. Migration plan accuracy (`docs/BREAKER_V1_MIGRATION_PLAN.md`)

**Executable as written, with refreshed numbers required by its own rule.** Checked against the
tree at `ae535fac1`:

- **Verified accurate:** §1.3 audit corrections (no `tests/uat_adaptive/`; `live/benchmarks`
  partially load-bearing — `bench_lab_exec`/`bench.notify` are runtime imports of
  `portal/modules/security/core/{_data,matrix}.py`; the Vulhub sweep harness exists at
  `scripts/hunt_bed/lab_vulhub_fleet_sweep.py` + `config/lab_purple_sweep.yaml`); §2 counts
  (portal/ 645 `.py`, security 264, compliance 113, hunt_bed 21 `.py`, launchd templates 13,
  live/wfe 206 files/94 `.py`, live/qat 18 files); §4.4 mechanism (`config/portal.yaml`
  `launchd_label:` keys exist, 18 of them; `module_services.py` `_plist()` at line 174,
  `launchctl bootstrap` at line 169 — exact); §5.4 (`IN_SERVICE = False` at
  `compliance_acceptance.py:60` exact; FAIL→WARN downgrades in both validators; the
  `compliance_smoke` QAT annotation); all §6 gate commands resolve
  (`scripts/ci_local.sh`, `scripts/validate_system.py`, `scripts/smoke_stream.sh`,
  `scripts/complexity_report.py`, `live/wfe/settings_audit.py`, `scripts/nerc_autosync.py`,
  `scripts/validation/compliance_currency.py`, `scripts/hunt_bed/prove_universal_blind.py`
  with `--all-proof`/`--keys-dir`, `scripts/omlx_memory_tier.py`,
  `scripts/run_compliance_acceptance.sh`, `scripts/orchestration_acceptance.py`,
  `scripts/uat_owui_questions.yaml`).
- **Drifted but self-declared (re-derive at execution, the plan says so):** portal/ line count
  (261,282 → 261,616 measured); `pyproject.toml` line refs (project.scripts at 252–256, packages
  at 259 — the plan says 265–267/270); `live/qat/scenarios.py` annotation line refs; dashboard
  set is 12 JSONs + `dashboards.yml` as listed. **Verified.**
- **Stale references to untracked lane files:** `coding_task/BREAKER_PART1_REFERENCE.md`
  (superseded, but the path does not exist in git — D5). §3.3's `coding_task/` trim list
  operates on an untracked directory, so its "98 files" row is unverifiable from git.
  **Verified.**
- **§5.3 mypy claim** ("0 errors / 937 source files" at `98dd977e7`): re-run for this review as
  part of the lane gate — result in the lane evidence below.
- **Composing risks (§7)** are the right ones; add the D2/D3 grading caveats to the Phase-6
  interpretation so a stitched Breaker run is not read as one run.

---

## 4. Shortest path to cutover

**Blockers (must be done before the cut):**

1. **One full `uv run python -m live.qat` (S0–S9, default order) at one configuration, on a
   quiet host, exit 0** — the missing artifact (§1.1). Minimum preconditions: `mcp_ocr` back up
   (D7), lab-ready green so `s3-lab-exec` executes rather than SKIPs, and every module toggle
   in its 1.0 position. This one run also discharges D8 (re-proves the 20 unproven commits,
   notably `5b83879e6`).
2. **Memory-posture decision + live proof** (P5-OMLX-CEILING-001): either set
   `LOAD_GUARD_CEILING_GB` / oMLX `custom` tier (`70714c51a` now makes it survive `./launch.sh
   up`) or consciously ship balanced-tier behavior; then prove one large-load admission under
   the chosen posture. Without it, 1.0 inherits verdicts that move with free memory.
3. **Compliance in-service decision** (`IN_SERVICE`): run the §5.4 checklist
   (`scripts/run_compliance_acceptance.sh`, `nerc_autosync --emit-change-report`,
   `compliance_currency`, `compliance_data_truth` without the downgrade) and flip, or ship 1.0
   with the pre-service downgrade prominently documented. Either is defensible; silence is not.
4. **Register/doc hygiene for a public repo** (D1, D5, D2, D3, D4): fix the stale
   P5-OLLAMA-V1-SAMPLING-001 residuals, replace the untracked `coding_task/` references with
   tracked text, add the mixed-config headline flag and fix the u5 defect classification,
   commit or annotate the STT fixture. All small; all visible in a public 1.0.

**Release-note items (not blockers):** privileged DinD; held dependency advisories
(npx cache, engine core stacks, sub-3.15 venvs); OT/ICS discovery unproven + network long-span
watch item (Security handoff); hunt/notables recall figures are dated, product path is
Casefile; auto-RAG off by default and never run in production; phi4-reasoning exclusion and
64 GB model refusals; NERC register currency ("verify enforcement date"); `s5-media-stt-accuracy`
operator-review caveat if D4 is not fixed; oMLX prefix-cache seat semantics (one resident
model); per-user rate limiting delegated to a proxy.

**Operator-only steps (cannot be proven from a lane):** the §6 Phase-7 host cutover
(launchd bootout of the 39 `com.portal5.*` agents — count verified live for this review —,
volume migration decisions, `v8.0.0-final` tag), and the blind-prover smoke (V10) against
`/Volumes/data01/hunt_keys/`.

---

## Method note

Receipts read: `results/qat/{unified_20261221,unified_20261221_S4..S9,reverify_20261221_S2/
_S3/_S6,live_verify_fixes_20261222,live_verify_follow_20261222,live_verify_trace_fix_20261222,
live_S0_20261226,live_S1_security_20261225,live_module_verify_20261225,live_S5_daily_rag_mem_
20261226,live_S6_cad_20261226,live_coding_routing_20261226,live_S8_media_stt_20261226,release_
1_0_20261221T201010Z,stage5-*20261124,targeted_*}` — every u5 scenario's last state computed
across all 131 receipt directories by mtime order. Grading code read:
`live/qat/{runner,report,unified_suites,uat_behavioral,config}.py`,
`scripts/uat_owui_live.py`, `scripts/uat_owui_questions.yaml`. No live turns were sent; no
service was restarted; the compliance store and `data/private/` were not read.

---

## Orchestrator check, 2026-12-26

Checked against the live checkout before landing. The verdict stands. Corrections and additions:

- **D1(c) is only partly right.** `config/portal.yaml` still has 17 `repeat_penalty: 1.05` entries, so the substitute is not gone from every seat. D1(a) and D1(b) were confirmed in the code.
- **Section 3 overstates the plan's commands.** `uv run python scripts/validation/compliance_currency.py` and `.../compliance_data_truth.py`, steps 3 and 4 of the plan's compliance checklist, both stop with `AssertionError: duplicate slug` when run as written.
- **Five persona scenarios have no result since 2026-12-20:** `s5-persona-compliance-cippolicywriter`, `s5-persona-correlation-dataanalyst`, `s5-persona-imbalance-datascientist`, `s5-persona-spreadsheet-excelsheet`, `s5-persona-terminal-linuxterminal`. The empty run in D6 was meant to cover them.
- **`s3-lab-exec` does not run its prompt.** Its PASS repeats the `p0-lab-ready` result, so it is not proof of lab execution.
- **The binresearch image did not build at `ae535fac1`,** so capa and floss were not available in the product.
- **Section 1.2 rates security as met.** The Security handoff itself records network hunting as partial and OT/ICS discovery as unproven, and the generic S1 rows only show that a chat turn completed. Read "met" as met for the journeys listed, not for hunting in general.
- **D7 is not a defect.** The `ocr` module is `enabled: false` in `config/portal.yaml`, so `mcp_ocr` is expected to be down. It is only a precondition if 1.0 ships with OCR on.
