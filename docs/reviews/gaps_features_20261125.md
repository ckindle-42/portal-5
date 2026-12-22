# Stability gaps and missing features vs current state — 2026-11-25

> Status 2026-12-21: §1 (relate budget crash) was fixed on 2026-11-28 by `0a70ce184`. §2 (cleanup audit
> misses hidden builds) was fixed on 2026-12-21. Every other claim needs re-checking against main before use.

Scope per brief: `KNOWN_LIMITATIONS.md`, the RESUME docs in `coding_task/`, and recent incident
receipts in `docs/receipts` and `docs/reports`. Reviewed on lane `lane/BRIEF_REVIEW_GAPS_FEATURES`
at HEAD `98821d053` (branched from `origin/main`). Offline only — the live stack was not
contacted; every claim below is from code, config, git history and committed receipts, and each
finding names the live check that would confirm it.

**Scope note (read first):** the brief names "the RESUME docs in `coding_task/`" as scope. No file
matching `*RESUME*` exists in `coding_task/`, and `git log --all --diff-filter=AD --
'coding_task/*RESUME*'` returns nothing — no RESUME doc was ever committed under that name. The
closest standing material (per-lane state, findings, verdicts) lives in the `FINDING_*.md`,
`REPORT_HUNT_*` and `REPORT_OMLX_CEILING.md` files that were read instead. If the orchestrator
meant a different corpus, that part of the scope was not covered.

Sibling reviews of the same day (`docs/reviews/routing_stability_20261125.md`,
`trace_telemetry_20261125.md`, `trace_general_a_20261125.md`, `trace_platform_20261125.md`,
`safety_refusal_20261125.md`, `qat_grading_*_20261125.md`) already own the router/trace/QAT/safety
code defects; this review cross-references them and does not re-list their findings.

Governing lesson applied: every grader, trace match and fixture is suspect until the code proves
it — the two receipt-flagged judge/instrument findings below (§5, §8) are that class.

---

## 1. Ranked findings

### 1. A budget-exhaustion crash still ends a hunt run with no judge, cases or receipts

- **File:** `portal/modules/security/core/hunt/notables/relate.py:1640` and `:1656`; raise sites
  `portal/modules/security/core/hunt/jobs.py:70`, `executor.py:522`, `:533`, `:625`, `:633`
  (`HuntDeadlineExceededError`, `executor.py:58`, subclass of `HuntBudgetExceededError`).
- **Claim:** the relate stage's two boundary handlers catch only `(FileNotFoundError, ValueError)`.
  A `HuntDeadlineExceededError` raised anywhere inside relate propagates out of the stage and ends
  the process: the judge never runs, the case builder's output is lost, and the receipts for what
  was read are never written.
- **Failure scenario (observed, three rounds):** botsv2 `--stage all` died at relate in R1
  (crash), R2 (zero behaviour reads) and R3 (`HuntDeadlineExceededError` exit 1) —
  `docs/receipts/HUNT_DESIGN_CHECK_20261125.md` §2 and §3 F3. R3's numbers: 339 of 2,000 requests
  spent, 733 s wall against a 720 s clock, exit 1, `promoted_unjudged == 0` passing vacuously.
  Four clock fixes in three days each moved the dominant cost item; the budget condition itself
  still terminates the process.
- **Severity:** stability. **Confidence:** high — the catch list is in the code at HEAD and the
  exception class is raised from five sites; the live recurrence is the receipts.
- **Live check:** `uv run python -m portal.modules.security.core.hunt.notables --index botsv2
  --stage all ...` (the literal command from `HUNT_DESIGN_CHECK_20261125.md` §c). Today: exit 1 at
  relate with no judge block. After a fix: a completed run with partial receipts and a judge block
  over the notables that exist.
- **Proposed brief:** make budget exhaustion per-stage, non-sticky and non-fatal, as the design
  check already scopes it (§3c companion): `relate` and `judge` catch
  `HuntDeadlineExceededError` (and `HuntBudgetExceededError`), emit the receipts for what was
  read, and let the judge run on the notables that exist — a partial run with honest receipts
  beats an exit 1 with none. Pair it with wall-second pricing of the plan (the receipt's other
  half) so the exception becomes rare rather than merely graceful. Unit-testable offline with a
  budget stub that raises at the relate boundary; live proof is the botsv2 literal above.

### 2. The model-store cleanup audit cannot see the store's hidden builds — the exact bytes the 2026-10-28 incident taught us to count

- **File:** `scripts/model_cleanup_audit.py` (whole module: zero references to `manifests`,
  `manifests-v2` or `llamacpp` — grep-confirmed 2026-11-25); contrast
  `scripts/model_upstream.py:95-117,184,350`, which reads both stores.
- **Claim:** the audit that exists to report reclaimable disk walks tags only. Ollama 0.40 keeps
  half the installed tags' manifests solely in `manifests-v2/` and writes hidden engine builds at
  `manifests/registry.ollama.ai/library/llamacpp/<config-sha>` that `ollama list` never shows.
  The committed receipt measured four orphaned llamacpp builds on this store carrying
  **2.3–18.4 GiB each**, surviving daemon restarts (`KNOWN_LIMITATIONS.md`,
  `unit-known-limitations-ollama40-model-store`, evidence block 2026-10-28). None of those bytes
  can appear in a cleanup-audit report, so the one store class that accumulates without any prune
  is also the one the audit is blind to.
- **Failure scenario:** the operator asks "what can I reclaim from the model store" and runs the
  audit; the answer omits the multi-GiB orphaned builds indefinitely, while disk fills. The
  2026-10-28 incident (a `manifests/`-only walk deleted a live tag's weights) showed the cost of
  a half-sized reference set in the delete direction; this is the same blindness in the report
  direction.
- **Severity:** missing-feature (disk, recurring). **Confidence:** high — audit-source grep plus
  the receipt's measured orphan set. Not verified live from this lane.
- **Live check:** `ollama list | wc -l` vs `ls ~/.ollama/models/manifests-v2` entries vs
  `ls ~/.ollama/models/manifests/registry.ollama.ai/library/llamacpp/`; then
  `uv run python scripts/model_cleanup_audit.py` and confirm no llamacpp build appears.
- **Proposed brief:** add a report-only section to `model_cleanup_audit.py` that lists each
  hidden `llamacpp/<sha>` build, resolves whether its config digest matches any installed tag in
  either store (reusing `model_upstream`'s both-store walk and `ollama show` facts), and
  categorises orphaned builds with their blob sizes under the module's existing KEEP-biased
  posture. Deletion stays a human decision, exactly like every other audit category.

### 3. The oMLX memory-tier override is reverted on every `./launch.sh up` — a documented mitigation the tooling cannot apply or keep

- **File:** `launch.sh:71-72` (unconditional `omlx_memory_tier.py balanced` on every up);
  `scripts/omlx_memory_tier.py:26` (`TIERS = ("safe", "balanced", "aggressive")` — `custom` not
  settable).
- **Claim:** `P5-OMLX-CEILING-001`'s mitigation is a fixed budget: oMLX `memory_guard_tier:
  custom` with `memory_guard_custom_ceiling_gb` on the host, and/or `LOAD_GUARD_CEILING_GB` in the
  pipeline. launch.sh actively resets the host half to `balanced` on every stack start, and the
  tier script cannot write `custom` at all, so the only path is a hand edit of
  `~/.omlx/settings.json` after every `./launch.sh up`. The register itself records this
  (`KNOWN_LIMITATIONS.md:202`: "`launch.sh up` rewrites the tier to balanced (`launch.sh:54`) and
  `scripts/omlx_memory_tier.py` cannot set `custom`" — line number now drifted to 71). The
  consequence is live: the seat-fit report flipped a seat in and out of `never_fit` as the
  balanced ceiling moved 29–34 GiB in minutes (register, 2026-11-16), which a fixed tier would
  have prevented.
- **Failure scenario:** the operator applies the documented mitigation by hand; the next routine
  `./launch.sh up` silently reverts it; the guard budgets against a moving ceiling again and a
  load verdict becomes a property of the night, not of the model set. Nothing logs the revert as
  a policy change.
- **Severity:** stability (measurement validity — the register explicitly says QAT/memory runs on
  a moving ceiling are suspect). **Confidence:** high for the mechanism (code + register); the
  operator's current host state is a live check.
- **Live check:** `cat ~/.omlx/settings.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["memory"]["memory_guard_tier"])'`, then run `./launch.sh up` and read it again — if it
  was `custom`, it now reads `balanced`.
- **Proposed brief:** let launch.sh honour an explicit operator tier instead of forcing
  `balanced`: if `OMLX_MEMORY_TIER` (or the existing `OMLX_MEMORY_GUARD_TIER` propagation path
  from CLAUDE.md rule 15) is set in `.env`, pass it through to `omlx_memory_tier.py`; else default
  to `balanced` exactly as today, and log which tier was applied and why. Extend
  `omlx_memory_tier.py`'s `TIERS` with `custom` plus a required `--ceiling-gb` so the documented
  mitigation becomes one auditable command. Applying the custom tier stays an operator decision;
  the change only stops the tooling from silently undoing one.

### 4. `phi4-reasoning:plus` is still excluded on a crash recorded four Ollama majors ago

- **File:** `config/backends.yaml:567-569` (exclusion comment); `KNOWN_LIMITATIONS.md`
  `P5-MODEL-PHI4REASONING-001`.
- **Claim:** the limitation's own untried mitigation is "upgrade/downgrade Ollama to a different
  llama.cpp vendor commit and retest". Since the crash was recorded, this host moved Ollama
  0.33.x → 0.35.0 → 0.40.0 (2026-10-07 receipt) → 0.40.5 → 0.40.8 (2026-10-22, updater receipt in
  `P5-ENGINE-TCC-001`) — four vendor bumps, each a new llama.cpp. The retest has never been
  recorded. The tag is already pulled and paid for; the exclusion is one comment.
- **Failure scenario:** none today (the exclusion holds). The cost is a specialist reasoning seat
  kept out of the `reasoning` group on evidence that predates every engine currently installed.
- **Severity:** missing-feature. **Confidence:** high that the retest is unrecorded (git history
  and receipts); the crash's persistence is unknown.
- **Live check (cheap, bounded):** `ollama run phi4-reasoning:plus "Say OK."` — an abort-trap /
  `llama-server process has terminated` reproduces the limitation (update the register's date
  line); a coherent reply clears it, and the `reasoning` group admission becomes a seat-process
  decision (`docs/MODEL_SEAT_PROCESS.md`), not a documentation gate.
- **Proposed brief:** none needed beyond the run — if it loads, retire the entry through the
  register's resolved process and let the seat decision go through the normal process; if it
  still aborts, stamp the retest date and engine version into the entry so the next engine bump
  re-arms the same one-command check.

### 5. The santos judge AUC is inverted (0.186) and nothing in the scoreboard flags a below-chance judge

- **File:** `portal/modules/security/core/hunt/notables/scoreboard.py:694` (`_auc`), `:725`
  (`_judge_block`, `labelling: "bad = the notable covers a labelled line; good = it covers none"`);
  receipt `docs/receipts/HUNT_DESIGN_CHECK_20261125.md` header: "Still open: the santos judge AUC
  is inverted (0.186 in the off-tree table)".
- **Claim:** the scoreboard prints judge AUCs but never checks their direction. Under the printed
  labelling, a functioning judge scores covered notables above uncovered ones, so AUC should sit
  above 0.5; 0.186 means the judge ranks *worse than chance* on santos — either a real judge
  inversion on that family or mislabelled `covered` flags in the keys. The three `_auc`
  implementations in the module (`scoreboard.py:694`, `stage2.py`, `similar.py:76`) are
  code-consistent on sign (verified by read), so the inversion is data-side — which is exactly
  the class the governing lesson says to treat as suspect: a grader can invert a family's verdict
  and nothing fails.
- **Failure scenario:** a verdict document quotes santos judge numbers from an instrument whose
  separation is anti-correlated with truth; ranking decisions (which generator to promote) are
  made from a signal pointing backwards, and the receipt chain records only the raw AUC.
- **Severity:** breaks-results (for that family's verdicts). **Confidence:** medium — the 0.186
  is quoted from an off-tree receipt table this lane cannot open (the proofs are deliberately
  kept out of the repo); the absence of any direction guard is code-verified.
- **Live check:** rerun the santos scoreboard per `HUNT_DESIGN_CHECK_20261125.md` §c commands and
  read `judge.auc_by_generator`; any block below 0.5 with `judged` above a small-n floor is the
  finding.
- **Proposed brief:** give the scoreboard a direction assertion: when a judge AUC block has
  `judged >= 20` and AUC < 0.5, print a flagged line (and a `judge_auc_below_chance` receipt
  field) instead of a bare number, and pin the sign convention with a unit test on synthetic
  labels (a perfect judge must score > 0.5 through `_judge_block`). Do not auto-flip anything —
  the fix for an inverted family is to find what the labels or the judge got wrong, not to
  silently invert the metric.

### 6. The MiniMax music fallback cannot be installed and fails at job time with no availability signal

- **File:** `KNOWN_LIMITATIONS.md` `P5-ENGINE-CORE-001` (music holds `mlx==0.30.6` from the
  ACE-Step lock; `mlx-audio==0.6.6` requires `mlx>=0.32.4`; the installer "refuses it loudly and
  leaves the fallback uninstalled") + `P5-MUSIC-MINIMAX-001`; code path
  `portal/modules/media/tools/music_worker.py:226-227` (`engine == "minimax"` dispatch) with the
  worker-boundary `except Exception` turning the `ImportError` into an error JSON at job time.
- **Claim:** the fallback engine is selectable by config and by a model's own output, but no host
  can currently install it, and nothing surfaces that until a job fails. The module's advertised
  capability ("MiniMax fallback" in docs and `music_models`-style rosters) is dead weight until
  the ACE-Step lock bumps `mlx`.
- **Failure scenario:** a user asks the music workspace for a clone/cover of a task ACE-Step
  handles poorly; the route picks `engine=minimax`; the worker returns
  `ModuleNotFoundError: mlx_audio`-shaped error JSON. The operator sees a failed job, not a
  "fallback unavailable since the lock conflict" state.
- **Severity:** missing-feature (degrade-gracefully rule: it does not crash, but the unavailable
  state is invisible). **Confidence:** high on the lock conflict (register, 2026-11-19 sweep) and
  the job-time failure path (code).
- **Live check:** `POST :8912` a job with `engine: "minimax"` — the error JSON confirms the
  failure mode; `portal config show` / module states shows nothing about the fallback's
  availability today.
- **Proposed brief:** surface engine availability at the module boundary: on music service start
  (or in the worker's capabilities/handshake), probe `import mlx_audio` once and report
  `minimax_available: false` with the reason (held `mlx==0.30.6` vs required `>=0.32.4`) into the
  module-state surface the wiki's `unit-fact-module-states` already reads, so the roster and
  `portal config show` stop advertising an uninstallable engine. Keep the job-time error as the
  backstop.

### 7. The guarded oMLX quantization run exists only as a hand-pasted heredoc in a receipt

- **File:** `docs/receipts/INKLING2_ABLITERATED_OQ_20261124.md` §"Final oQ run and model proofs
  1–4" (a 40-line inline Python heredoc: RSS sampled at 1 Hz, SIGINT at a 54 GB stop threshold, no
  wall-clock timeout, hard-coded `/Users/chris/omlx-live/venv` interpreter and `/Volumes/data01`
  paths). Companion: `scripts/inkling2_repack.py` *was* committed with tests — the quantize step
  was not.
- **Claim:** the project keeps model-quantization (the highest-RSS, longest host operation in the
  platform) as an unpasteable-at-scale receipt snippet. Every future oQ candidate repeats the
  hand-run with edited paths and thresholds; a lost receipt loses the guard, and nothing stops an
  unsampled run.
- **Failure scenario:** the next repack→quantize qualification runs the quantizer bare (no RSS
  guard, no stop threshold) because the wrapper lives in prose; the round-1 failure mode (peak RSS
  blowing past a ceiling mid-calibration) recurs unobserved and takes the host's memory with it
  while other jobs run.
- **Severity:** missing-feature (operator tooling). **Confidence:** high (receipt is the
  evidence; the script's absence is `ls scripts/ | grep quant`).
- **Live check:** n/a (the wrapper's first real use *is* the pending Inkling oQ run the receipt
  already scopes for the orchestrator).
- **Proposed brief:** commit `scripts/omlx_quantize_guarded.py` — the receipt's wrapper
  generalised: `--venv`, `--model`, `--output`, `--rss-stop-bytes`, `--sample-interval-s`
  (defaults from the receipt), passing the quantizer kwargs through; unit-test the sampling loop
  against a stub child. The pending Inkling final oQ run then executes the committed tool instead
  of the heredoc, and its receipt cites a script that exists at a path.

### 8. Merged hunt fixes are not required to be graded before the next wave starts

- **File:** `docs/receipts/HUNT_DESIGN_CHECK_20261125.md` §1 (wave table: "post-R3 fixes … never
  graded live in a committed verdict"; §2 "cycling"; caveat: "those two fixes are therefore
  *unproven*, not *proven insufficient*").
- **Claim:** the program's own receipts identified the pattern — fixes land, a new corpus wave
  starts, and the fix's grading receipt never lands — after three unanimous "falls short" rounds.
  Nothing in the repo enforces the loop closure: `docs/hunt/OPEN_PROBLEM_INDEX.md` tracks per-lane
  state, but no check distinguishes "merged and graded" from "merged, ungraded".
- **Failure scenario:** the next verdict quotes outcomes that include ungraded fixes and credits
  or blames them; or, as in R1–R3, the same root cause survives three rounds because each wave's
  fix tail was evaluated only by the next wave's implicitly different code.
- **Severity:** missing-feature (process guard). **Confidence:** high (committed receipts; the
  index format is in-tree).
- **Live check:** `git log --since=2026-11-18 --oneline | grep -i "hunt"` vs
  `docs/hunt/OPEN_PROBLEM_INDEX.md` + committed verdicts — count merged hunt fixes with no
  referencing verdict receipt.
- **Proposed brief:** add a "graded-by" field to `OPEN_PROBLEM_INDEX.md` entries (verdict receipt
  path + date, or `ungraded`), and give the next hunt plan's intake step one rule: a wave's plan
  may not cite a fix as proven unless its index entry carries a committed grading receipt. Cheap,
  documents-only, and it converts the receipt's observation into a standing guard.

### 9. Large model pulls still have no stall guard (`P5-MLX-EVAL-004` unchanged)

- **File:** `KNOWN_LIMITATIONS.md` `P5-MLX-EVAL-004` ("a stall-detection wrapper … is **not** a
  committed script — the codebase has no such wrapper today"); pull sizes today:
  `scripts/lib/services.sh:389` (MFLUX pack ~15–33 GB), `:560` (LTX-2.5 pack ~51 GB).
- **Claim:** the limitation invited promotion of the throwaway wrapper "if large-model pulls
  become a recurring pain point". Pull sizes have grown (51 GB single packs), the pulls are
  invoked by committed launch commands, and the wrapper still does not exist; a mid-transfer CDN
  stall is invisible until a human notices a frozen blob.
- **Failure scenario:** `./launch.sh pull-video-mlx-models` stalls at hour 1 of 3; the command
  sits with a stale close-wait socket; the operator's session ends; nothing retries or alerts.
- **Severity:** missing-feature (low — recurrence since 2026-07-12 unproven). **Confidence:**
  high on absence (grep); the stall rate is unmeasured.
- **Live check:** start a large pull and stall the transfer (or observe a real one); today
  nothing in the repo notices.
- **Proposed brief:** promote the pattern as `scripts/pull_with_stall_guard.py` (poll the
  in-flight blob's size every 10 s, kill and retry after 90 s without growth, capped retries),
  wired behind the launch.sh pull commands as an opt-in env flag first. Do not build it ahead of a
  second observed stall without the operator asking — the limitation deliberately left this
  conditional.

### 10. Workspace retention: `workspace-clean` remains a planned command, six months on

- **File:** `KNOWN_LIMITATIONS.md:928` ("`./launch.sh workspace-clean --age=Nd` is a planned but
  not yet implemented command"); `launch.sh:602` usage string (workspace-init/status/show only);
  roadmap already registered as low-priority (`unit-p5-roadmap-workspace-clean-utility-low-priority`).
- **Claim:** `${AI_OUTPUT_DIR}` grows unbounded and the documented cleanup command was never
  built; operators remove generated files by hand when the volume fills. Registered already, so
  this is a reminder with evidence, not a new discovery.
- **Severity:** missing-feature (low; already roadmap-ranked). **Confidence:** high.
- **Live check:** `du -sh ~/AI_Output/generated/*` over time; the absence of any cleanup command
  in `./launch.sh help`.
- **Proposed brief:** implement the planned command as designed (`--age=Nd`, per-category totals,
  dry-run default, never touches `uploads/` without a flag), matching the shared-workspace rules
  (CLAUDE.md rule 11). Keep it low-priority as registered.

### 11. Register/doc drift (small, fixed in this lane; two live checks remain)

- **(a)** `KNOWN_LIMITATIONS.md` §`devstral:24b Runtime VRAM Footprint` describes a model no
  config can reach: `config/backends.yaml` registers only `devstral-small-2:latest-ctx8k`
  (:379, :499), `config/portal.yaml` names only the `devstral_coder` variant hint
  (`devstral-small-2:latest-ctx8k`, portal.yaml:1696-1698), and `config/bench_workspaces.yaml`
  has no devstral entry. The wiki unit for it already sits in
  `portal_wiki/archive/` (`historical: true`). **Fixed in this lane** (register retirement +
  archive + CHANGELOG, per the register's own resolved process). See §2a for the contradiction
  this uncovered.
- **(b)** `KNOWN_LIMITATIONS.md:902` roadmap note ("evaluate `/api/chat` as the chat URL") is
  answered by events: since 2026-09-25 Ollama backends are served from `/api/chat` by
  `OllamaNativeTransport` (`portal/platform/inference/ollama_native.py:565`,
  `P5-OLLAMA-V1-SAMPLING-001`), which delivers sampling/think/stop but **deliberately does not
  forward `num_ctx`** (`portal/platform/inference/router/validation.py:441-450` — honouring it
  would reload a resident model on mismatch). The limitation's baked-tag rule therefore stands,
  and the entry should say the evaluation happened. **Fixed in this lane.**

### 12. Residuals carried, not re-litigated (one line each)

- `P5-LOADGUARD-SWAP-001` remaining gap needs an oMLX-side unload signal (engine feature, not
  repo-fixable); re-check on the next oMLX bump whether a status surface now names unloads.
- Compliance client timeouts still do not cancel server-side work (watchdog incident residual,
  `docs/reports/INCIDENT_20261007_WATCHDOG_RESET.md`); the memory guard bounds the damage, the
  wasted compute remains.
- Ollama `tool_choice: "required"` has never applied on Ollama seats (upstream, recorded in
  `P5-OLLAMA-V1-SAMPLING-001` residual limits).
- Auto-RAG enabling waits on the P1 `[GATE]` answer (per-workspace KB routing) —
  `SEAM-V1-AUTORAG-001`; the code is ready, the decision is operator-owned.
- CIP register rebuild on newer published versions waits on enforcement-date confirmation
  (`T3-COMPLIANCE-REG-001` item 3); the currency probe already flags rather than serving stale.

---

## 2. Contradiction found while verifying (needs one live command to settle)

- **Files:** `config/MODEL_CATALOG.md:346` ("`devstral:24b` — DROPPED (not installed; pruned
  2026-10-28)") vs `config/model_inventory.snapshot` (a committed `ollama list` capture, refreshed
  by `scripts/reconcile_security_arm.py`'s model-pull phase per
  `scripts/validation/blue_orchestration.py:240-250`, mtime 2026-11-26 08:42) which still lists
  `devstral:24b`.
- **Claim:** the catalog says the model was pruned from the store on 2026-10-28; the inventory
  snapshot regenerated yesterday still contains it. One of the two is wrong (or the snapshot is
  appended-to rather than rewritten, or the model was re-pulled). §1.11a's retirement does not
  depend on which is true — no workspace, variant, alias or bench lane can route to the tag
  (config-verified), so it cannot load into a seat — but the store-fact should be settled before
  anyone cites either document.
- **Severity:** nit (doc/config drift with store implications). **Confidence:** high that the two
  committed artifacts disagree; unknown which is right.
- **Live check:** `ollama list | grep devstral` — present → fix MODEL_CATALOG's heading (dropped
  from catalog, still installed, unseated) and leave the snapshot; absent → refresh the snapshot
  with `scripts/reconcile_security_arm.py` and validate-system check BB stays green. Either way
  the catalog body text at `:348` ("is registered in `config/backends.yaml`…") is stale against
  HEAD and should be rewritten in the past tense when the heading's claim is confirmed.

---

## 3. Closed since their receipts (positive reconciliations, not findings)

- Ollama log rotation — the watchdog incident's residual ("/opt/homebrew/var/log/ollama.log is
  3.3 GB and has no rotation") is closed: `scripts/rotate_logs.py` covers that path
  (:28), is wired to launchd `com.portal5.log-rotate`
  (`deploy/launchd/com.portal5.log-rotate.plist`), and `up` installs it hourly on Apple Silicon
  (`docs/ADMIN_GUIDE.md:135`).
- The 2026-11-19 ENOSPC sweep-scratch leak (~22 GB per interrupted run) is fixed in
  `[Unreleased]` (per-image temp dir under data01 with startup sweep + signal cleanup).
- The routing-baseline specialist-intent regression the re-bless audit found is fixed on main
  (`scripts/routing_regression.py` applies `claim_pre_layer`; `--assert-baseline` prints PASS,
  86/86 — `docs/receipts/REBLESS_AUDIT_20261125.md`).
- Engine-order policy is settled by receipt: priority-10 oMLX aliases preferred, the three
  compliance councils explicitly Ollama-first, `hunt-reasoning` oMLX-first via batching —
  `docs/receipts/ENGINE_ORDER_AUDIT_20261125.md`; the orchestrator owns the live route proof.

---

## 4. Verification ladder status

- Per-commit gate (`uv run pytest tests/unit/ -q && uv run ruff check . && uv run ruff format
  --check .`): run on this lane for every commit; real output in the lane's dispatch report.
- Live: **not run** — this lane never touches the stack (worker contract §0). Every finding
  above names the orchestrator check that would confirm it; §1.4 and §2 are the two cheapest
  (one `ollama run`, one `ollama list`).
