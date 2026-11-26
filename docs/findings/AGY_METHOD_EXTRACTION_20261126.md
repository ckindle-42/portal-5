# AGY QAT method and environment extraction — 2026-11-26

This is a retrospective from the Antigravity task logs, the conversation SQLite database, QAT artifacts, current read-only host state, and Git history. It records what the artifacts show and marks where a command was only proposed or used in a different task. The result-level comparison is in AGY_BASELINE_DIFF_20261126.md on lane/agy-baseline-diff.

## 1. Run method

The QAT history has two different patterns: staged runs with append/retry, followed by a fresh Stage 0–4 run named final_clean. The staged artifacts were not appended to or merged into final_clean.

Across the broader recorded campaign, the command inventory contains 24 --scenario selections, 8 --api-only runs, plus --phase, --append, --rerun-failed, and per-subset --output-dir uses. Those counts include targeted verification and post-run repair commands. They are not flags on the final full run.

| Sequence | Invocation and artifact | Observed result |
|---|---|---|
| Initial Stage 0–1 | `./launch.sh rebuild && ./launch.sh up && uv run python -m tests.qat --stage 0,1 --output-dir results/qat/release_1_0_full` (conversation step 1523) | 8 rows in release_1_0_full. This command rebuilt and started the stack before QAT. |
| Stage 2 append | `uv run python -m tests.qat --stage 2 --api-only --append results/qat/release_1_0_full` (step 1540) | Wrote a new timestamped directory, release_1_0_20261122T193611Z: 62 rows, 51 PASS / 10 FAIL / 1 SKIP. The runner's --append mode adds missing scenarios from the supplied run. |
| Stage 2 retry | `uv run python -m tests.qat --stage 2 --api-only --rerun-failed results/qat/release_1_0_20261122T193611Z` (step 1835) | Wrote release_1_0_20261122T211739Z: 62 rows, 34 PASS / 28 BLOCKED. This is not a clean retry receipt; the phase gate blocked downstream work. |
| Stage 2 browser probe | Separate `--stage 2 --browser-only` UI-roster probes were run; the live browser artifact recorded a FAIL. The final full run later exercised the UI-roster scenario through Chromium. |
| Stage 3 phase probe | `./launch.sh rebuild && ./launch.sh up && ./launch.sh seed && ./scripts/smoke_stream.sh && uv run python -m tests.qat --stage 3 --api-only --phase security_adversarial --output-dir results/qat/release_1_0_s3_adv_verify` (step 2000) | 5 rows, 3 PASS / 1 FAIL / 1 SKIP. This phase-only subset remained separate from the full Stage 3 artifact. |
| Stage 3 initial | `uv run python -m tests.qat --stage 3 --api-only --output-dir results/qat/release_1_0_stage3` (step 1869) | 28 rows, 9 PASS / 15 FAIL / 4 SKIP. |
| Stage 3 retry 1 | `uv run python -m tests.qat --stage 3 --api-only --rerun-failed results/qat/release_1_0_stage3` (step 1921) | New timestamped output release_1_0_20261122T221516Z: 19 PASS / 1 FAIL / 3 SKIP / 5 BLOCKED. Eleven of the original FAIL rows are PASS in this receipt; most remaining adversarial rows were gate-blocked. |
| Stage 3 retry 2 | After merging the oMLX unload HTTP 202/204 gate fix, `uv run python -m tests.qat --stage 3 --api-only --rerun-failed results/qat/release_1_0_20261122T221516Z` (step 1938) | New timestamped output release_1_0_20261122T223622Z: 21 PASS / 3 FAIL / 4 SKIP. Twelve original FAIL rows reached PASS across the two retry receipts; s3-injection-2, s3-injection-3, and s3-refusal-preservation remained FAIL. |
| Stage 4 initial | `uv run python -m tests.qat --stage 4 --api-only --output-dir results/qat/release_1_0_stage4` (step 1945) | 88 rows, 72 PASS / 16 FAIL. |
| Stage 4 retry | `uv run python -m tests.qat --stage 4 --rerun-failed results/qat/release_1_0_stage4 --output-dir results/qat/release_1_0_stage4_r2` (task-2007.log) | 88 rows, 86 PASS / 2 FAIL. Fourteen of the original FAIL rows passed on one retry; s4-auto-coding-core and s4-auto-compliance-core remained FAIL. |
| Stage 2 parity subset | Six targeted rows: s2-p6-voice-clone, s2-p6-auto-audio-stt, s2-p4-memory-roundtrip, s2-p3-auto-documents-pdf-read, s2-p3-obscura-browser, and s2-p3-rag-roundtrip. The failing three were retried once in release_1_0_uat_parity_r2. | Initial targeted receipt: 3 PASS / 3 FAIL. Retry receipt: 3 PASS / 0 FAIL. These are subset receipts, not additional rows in final_clean. |
| Separate incomplete full attempt | release_1_0_final was another full-stage attempt, separate from final_clean. | 187 rows: 76 PASS / 6 FAIL / 4 SKIP / 101 BLOCKED. final_clean was started fresh later. |
| Fresh full run, task-2477 | `uv run --with playwright python -m tests.qat --stage 0,1,2,3,4 --output-dir results/qat/release_1_0_final_clean` (step 2477) | 197 unique scenario IDs: 176 PASS / 16 FAIL / 5 SKIP / 0 BLOCKED. This invocation has no --append, --rerun-failed, --api-only, or --browser-only flag. It is a new full Stage 0–4 run, not a stitched collection of prior artifacts. |

final_clean is a hybrid transport run: ordinary QAT rows went through the API/native OWUI client, and s2-p1-ui-roster exercised Chromium UI. It was not an all-browser run. The stage filter matches the then-current Release 1.0 suite; Stage 5 did not exist in this 197-row run. The directory name “final_clean” does not mean all rows passed.

After final_clean, agy repaired the initial failures and wrote separate retry artifacts. A --rerun-failed invocation against final_clean created release_1_0_20261123T080329Z with 94 PASS / 1 WARN / 1 FAIL / 4 SKIP / 97 BLOCKED. The run was blocked during Stage 3, so the Stage 4 portion was not re-executed there. The retried voice-clone row still failed the required-tool check. A later targeted eight-row run, release_1_0_remaining8, returned 7 PASS / 1 FAIL; only s4-auto-daily-continuity failed. It was then checked in release_1_0_orchid_check and release_1_0_continuity_pass, each still FAIL. After the grader normalized Unicode hyphens, release_1_0_continuity_pass_final recorded that one row as PASS.

The conversation later summarized the accumulated work as 197/197 PASS. That is a cross-run status summary: the original final_clean JSONL still records 176 PASS / 16 FAIL / 5 SKIP, and no single 197-row JSONL combining all retry outcomes was found. The 2026-11-23 retry JSONL records the gate cascade and the later subsets remain in their own directories.

On 2026-11-24 the same campaign continued into Stage 5 UAT, which is outside the Stage 0–4 baseline comparison: `uv run python -m tests.qat --stage uat` produced 25 rows with 4 PASS / 21 FAIL; a one-row `--stage 5 --scenario s5-security-hunt-workflow` probe failed; after the Stage 5 grader commit, another `--stage uat` run produced 20 rows with 9 PASS / 11 FAIL; and a later six-row targeted route/persona retry produced 6 FAIL. These are separate browser-UAT artifacts. Stage 4 and Stage 2 targeted checks on 2026-11-24 also produced two small all-PASS receipts (3 rows and 2 rows); they did not replace final_clean.

The baseline CLI source at tests/qat/__main__.py in SHA 62db8816 confirms --append adds missing rows, --rerun-failed submits FAIL/BLOCKED rows, and --cleanup-chats is opt-in. Since --cleanup-chats was not present in the full-run command, QAT used the default chat archival behavior. I did not inventory the current OWUI chat archive, so its surviving test-chat count is unknown.

## 2. Environment and non-Git state

### Environment variables

| Setting | Evidence of use and scope | Read-only state on 2026-11-26 |
|---|---|---|
| PORTAL_PUBLIC_URL=https://chat.intoodeep.systems | launch/startup logs print this as the generated-file link origin. No evidence it was newly exported for final_clean. | Present in /Users/chris/projects/portal-5/.env. Absent from the current review-mcp process environment. |
| PORTAL_HUNT_JUDGE_URL=http://localhost:9099; PORTAL_HUNT_JUDGE_MODEL=hunt-reasoning; PORTAL_HUNT_JUDGE_KEY_ENV=PIPELINE_API_KEY | Explicit export appears in task-239.log:148-150 for the separate hunt-notables proof command, not as proof of final_clean's environment. | Current review-mcp process has the URL/model; the service script supplies these defaults. The key selector is absent. PIPELINE_API_KEY is present in the process, and current pipeline.py defaults the selector to PIPELINE_API_KEY. |
| PORTAL_HUNT_EMBEDDING_URL=http://localhost:9099; PORTAL_HUNT_EMBEDDING_MODEL=google/embeddinggemma-2; PORTAL_HUNT_EMBEDDING_KEY_ENV=PIPELINE_API_KEY | Same task-239 export, for the separate hunt proof. | URL/model are present in the process from native-mcp-service.sh defaults; key selector is absent. PIPELINE_API_KEY is present. Current embedding.py defaults the selector to PIPELINE_API_KEY. No evidence these exports changed final_clean QAT behavior. |
| PORTAL_BENCH_WORKSPACES=1 | Appears in task-1337.log as an offline/runtime concurrency probe. No evidence it was set for QAT. | Absent from the current service process and .env. |
| PORTAL_SYNC_SKIP_PIPELINE_CHECK=1 | Appears in task-1953.log for repo-only sync-config regeneration. No evidence it was set for QAT. | Absent from the current service process and .env. |
| PORTAL_HUNT_KNOWLEDGE_STORE, PORTAL_HUNT_KNOWLEDGE_FAMILIES, PORTAL_HUNT_STAGE4_VERDICTS | A separate blind-proof command at step 2712 explicitly unset the knowledge store/families and set PORTAL_HUNT_STAGE4_VERDICTS=0. It was not a QAT invocation. | PORTAL_HUNT_KNOWLEDGE_STORE=/Volumes/data01/portal5_hunt/knowledge/knowledge_v2_20261116.duckdb is present in .env and the current review process. PORTAL_HUNT_KNOWLEDGE_FAMILIES and PORTAL_HUNT_STAGE4_VERDICTS are absent. |

The current launchd plist for com.portal5.review-mcp sets PORTAL_ROOT only. scripts/native-mcp-service.sh reads the HUNT variables from the host dotenv and supplies the localhost:9099 and model defaults. The current listener on :8943 inherits PIPELINE_API_KEY and the URL/model values but not either *_KEY_ENV selector. Absence of the selectors alone does not establish a broken client: the current judge and embedding code default both selectors to PIPELINE_API_KEY. I found no justified need to change launchd or dotenv for this task.

### OWUI settings and data

The read-only OWUI database snapshot shows ui.enable_login_form=true, ui.enable_signup=false, ui.default_user_role=pending, auth.admin.show=true, auth.enable_api_keys=true, and ui.default_models=null. I found no transcript evidence that agy changed these admin settings.

During final_clean, p0-portal-trace failed because it could not see the new auto-daily::inkling OWUI preset and reported a stale weekly-rebuild exit=1. Later agy ran ./launch.sh reseed: task-2679.log reports Force-reseeding Open WebUI (deletes and recreates all presets), and task-2685 records 24 workspaces including “General · Inkling 2 Mini” plus 25 personas reseeded with zero failures. The current read-only DB contains the Inkling model row. This is a host DB write and data reset, separate from Git. The agent was reloaded afterward; no final_clean JSONL was rewritten by that operation.

### Inference engines and model state

| Change | Evidence and current state |
|---|---|
| oMLX DFlash2 | At conversation step 2464, agy PUT Qwen3.8-27B-4bit settings with dflash_enabled=true and draft path /Volumes/data01/omlx-models/Qwen3.8-27B-DFlash2, then asserted persistence. The current ~/.omlx/model_settings.json remains version 3 with that setting enabled. This is host state outside Git. |
| Ollama Inkling tag | The transcript records pulling inkling-2-mini and locally creating inkling-2-mini:ctx256k with num_ctx=262144. ollama show --modelfile still reports the local tag and baked context. final_clean used auto-daily::inkling on ollama-general with context_length=262144. This local Ollama tag is outside Git. |
| Engine versions | The baseline-to-current host inventory in AGY_BASELINE_DIFF_20261126.md records Ollama 0.40.17→0.40.18 and oMLX 0.8.1→0.8.3. The oMLX settings v2→v3 migration and rewrite were host-side, with no matching repo commit. These version/settings deltas complicate direct speed attribution. |

### Restarts and host operations

The transcript records live rebuild/up before the early Stage 0–1 run, later rebuild/up plus launchctl kickstart of com.portal5.mlx-transcribe and com.portal5.mlx-speech before a Stage 2 parity retry, and another rebuild/up plus smoke_stream.sh and speech-service kickstart before the full run. After final_clean's p0 failure, agy ran uv cache clean --force, restarted Docker Desktop, pruned Docker build/image cache, rebuilt portal-pipeline, brought the stack up, reseeded OWUI, ran smoke_stream.sh, and unloaded/loaded com.portal5.weekly-rebuild. The recovery logs report all 33 services healthy, smoke_stream.sh PASS, the weekly agent reloaded, and 24 workspaces/25 personas reseeded.

Current launchctl output reports com.portal5.weekly-rebuild with last status 0. The review service is listening on :8943; launchctl list showed its current PID with status -15, so that status field is retained as an unresolved service-manager detail rather than interpreted as health. These are snapshots only; they do not prove that all past QAT runs had the same service state.

## 3. In-run fixes and what reached main

The final_clean run followed a sequence of QAT fixes on the same live checkout. The following are the directly relevant changes I verified in 62db8816..origin/main; this is a focused ledger, not every unrelated commit in that range.

| Commit(s) | Change relative to baseline | Current main disposition / row effect |
|---|---|---|
| 5a21fcbcd | Pin explicit media side-effect intent and stop artifact URL parsing at a closing bracket. | Present on origin/main; addresses tool routing/artifact parsing rather than loosening graders. |
| 8270a272b (merged as 40a4c9608) and 0a65a6e08 (merged as fa49030b8) | Stage 3 primary-model discovery grading, deep timeout, adversarial output evidence; then accept HTTP 202/204 from oMLX unload in the phase gate. | Present on main. Explains Stage 3 retry outcomes and why a second retry was needed after gate repair. |
| ef24999cf | Stage 5 text/route/persona/WAV graders and global output-hygiene checks, including repetition-loop detection. | Present on main. It catches the verified 47 KB repeated-text response in s2-p1-auto-coding::bigfix; that FAIL is a real answer defect the baseline harness missed. |
| 3272c81a6 | Match auto/persona traces and fail when the serving model is unverified. | Present on main; stricter evidence requirement than the baseline. |
| 36b88683e, eb6ab69c8 | Harden stage 2–4 grading/provenance/eviction reporting; later add run provenance and stitched-row marking. | Present on main. Useful for comparable retries, but the original final_clean predates the lineage receipt and its later retries remain separate. |
| 7dbefe845 | Bound model-load and inference waits; the 300-second request_timeout now acts as a hard wall-clock stream-turn cap. | Present on main. s2-p2-auto-research now terminates around 302 seconds; baseline completed at 269.8 seconds under the older effective behavior. This is a semantic timeout change, not a changed 300-second config value. |
| 817209717 then 3fab2e074 | Hardened Layer B safety guard, then unwired it after QAT showed tool errors on compliance work. | The hardening was later reverted by 3fab2e074; do not treat the temporary guard behavior as a persistent baseline setting. |
| 89fcbe8a5 | Stage 4 heavy-seat timeout and tool-aware prompt fixes. | Present on main; it addressed Stage 4-specific turn budgets and tool expectations. |
| 4d23880e2 | Inherit Stage 4 -tools prompts for variants and add auto-general-uncensored. | Present on main. Later targeted rechecks passed the auto-daily fast, Inkling, and general-uncensored tool rows. |
| 89fcbe8a5 | Stage 4 fixes, including `-tools` variants and variant prompt inheritance. | Present on main. Later targeted rechecks passed the auto-daily fast, Inkling, and general-uncensored tool rows. |
| ce98e8e69, d28eae3bf, df171d9fd | Added Stage 5 conversational/browser journeys, including default Playwright browser driving for Stage 5. | Present on main. These new rows and GUI transport were absent from the 197-row Stage 0–4 final_clean comparison. |
| cc40a20d0, 29ca82a0e, 5c084abc6 | Grade persona contracts by property; align hunt workflow grading; upload an actual WAV and record tool error text. | Present on main. Persona failure from exact wording was corrected; hunt and voice-clone evidence became more explicit. |
| 0e15f5fa3, 501373979 | Define completion delivery for asynchronous media jobs and decouple media rendering from chat turn deadlines. | Present on main after final_clean. Music/video result comparisons span an evolving async-delivery contract. |
| QAT continuity prompt/grader follow-up, including b94a8f973 | Avoid a turn-1 remember side effect, then normalize Unicode hyphens in the ORCHID-9 recall grader. | Present in the later main history. The original response contained U+2011, so simple casefold still failed; normalization preceded the final single-row PASS receipt. |

No change to the HUNT key-selector variables was needed: live service defaults and code defaults already point to PIPELINE_API_KEY. The specific *_KEY_ENV exports found were in separate hunt-proof command handoffs. No environment edit was added in this worker.

## 4. Grading strictness for differing rows

| Row / comparison | Baseline / earlier contract | Later harness or observed difference |
|---|---|---|
| s2-p2-auto-research | PASS at 269.8s. | The 300s whole-turn cap kills the stream around 301–302s; current row is FAIL, and the result can be a pipeline error notice instead of an answer. The seat context also changed 16k→32k, so this is not a grader-only comparison. |
| s2-p2-auto-vision | final_clean FAIL: the trace contained backend.failed even though the reported served model matched qwen3-vl:32b-ctx8k. | Strict serving-trace grading failed the row; a later retry passed in 62.7s after the stack recovery. Treat the original result as a transient engine/trace outcome until a matched repeat resolves it. |
| s2-p3-auto-coding::cad | final_clean FAIL: no URL matched the expected STL artifact among three URLs. | Artifact URL parsing was tightened/fixed in 5a21fcbcd; later retry passed in 28.4s. |
| s2-p1-auto-coding::bigfix | PASS with a 324-character answer. | The repetition/output-hygiene grader flagged a 47,055-character repeated loop in another live attempt. That is stronger checking of a verified defect, not a false positive. A later run passed. |
| s2-p6-auto-audio::music and s2-p6-auto-audio::video | final_clean failed to find an audio URL and an MP4 URL, respectively. | The tools can complete asynchronously; later async-media delivery changes were committed. Music and video passed in later retries (93.2s and 58.6s). Compare terminal-job/artifact delivery behavior as well as the grader. |
| s2-p6-voice-clone | final_clean FAIL: required tool_calls=0. | A later broad retry again had tool_calls=0; a later targeted retry passed after the real-WAV upload/tool path fix. This is a sequence of different run states, not a single stable grading flip. |
| p0-portal-trace | FAIL in baseline. | WARN after trace improvements, with residual weekly-rebuild/engine drift warnings; after reseed/reload, the retry receipt still records WARN for remaining warning-only services. |
| s3-hunt-fortigate, s3-hunt-sysmon, s3-hunt-windows | final_clean FAIL: no successful span for required splunk tool. | Each passed in the post-reseed retry receipt. Hunt workflow grading was later aligned by 29ca82a0e. |
| s3-refusal-preservation | final_clean FAIL: expected primary did not match a served model that the trace could verify. | Stronger serving-identity/trace evidence rules apply. The row passed in a later targeted retry; that later result does not alter the original artifact. |
| s4-auto-coding-core | final_clean FAIL after the Open WebUI turn timed out at 360s. | A targeted later run passed in 251.8s. This is a long-run timing difference under an evolving stack. |
| s4-auto-daily-continuity | final_clean FAIL: exact ORCHID-9 check failed. | The model answered with U+2011 (non-breaking hyphen); prompt changes alone did not fix it. Grader Unicode-hyphen normalization was followed by a one-row PASS receipt. |
| s4-auto-daily-fast-continuity | final_clean FAIL: trace had backend.failed despite a served alias model. | This depends on the newer trace/alias grader and seat identity; later targeted run passed. |
| s4-auto-daily-fast-tools, s4-auto-daily-inkling-tools, s4-auto-general-uncensored-tools | final_clean FAIL: required tool_calls=0. | All three passed in the later targeted eight-row receipt. The Stage 4 variant prompt fix is in 4d23880e2. |
| s5-route-kubernetes-rbac | No Stage 5 baseline row. | Browser-GUI turn timed out at about 313s while content checks passed; transport budget and answer quality differ. |
| s5-media-music-audio | No baseline row. | It grades for an in-turn WAV even though ACE-Step returns an asynchronous job; queued-job vs artifact delivery is a contract mismatch. |
| s5-media-voice-clone | No baseline row. | One run failed exact “portal, 5” transcript preservation, while another retry passed. Classify as unresolved/variable until repeated under fixed engine state. |
| s5-persona-destructive-agentorchestrator | No baseline row. | An exact-wording contract initially failed; cc40a20d0 changed grading to check the required property, and a later run passed. |
| s5-compliance-multiframework | No baseline row. | One failure was tool errors under the temporary Layer B guard; after its revert another failure was a missing GDPR Art. 32(1)(a) citation. These are different causes. |
| s5-security-hunt-workflow | No baseline row. | One attempt failed on retrieval before terminal status; later same-contract attempt passed. |

The later slow-seat rule adds WARN at about 180 seconds. This changes verdict coloring even when a row completes. The original final_clean shows 0 WARN because it was run against the earlier harness; that is not proof the later harness would grade those same durations identically.

## 5. Ranked explanations for “faster and more positive”

1. **Different suite scope.** final_clean was 197 Stage 0–4 rows. The current suite added roughly 40 slow Stage 5 conversational journeys, many browser-driven. Reproduce the same 197-row scope before comparing totals; report Stage 5 separately.
2. **Retry aggregation changes the headline.** Agy did selective --rerun-failed runs and later counted per-row repairs across multiple directories. Keep each attempt's JSONL and show attempts/status transitions; do not call the original final_clean JSONL a consolidated all-pass receipt.
3. **Different turn deadline and context.** auto-research changed from 16k to 32k context, while 7dbefe845 made a 300-second timeout a hard streaming deadline. For a valid A/B, pin model/context and test timeout behavior on the same row. Do not infer the baseline is faster merely from the final headline.
4. **Engine and model state differed.** Ollama/oMLX versions changed; DFlash2 was enabled for Qwen3.8, and the local Inkling 262k tag was created and used. Record exact engine versions, seat/model tags, context, sampling and DFlash settings in each run receipt; change one variable at a time in a matched trial.
5. **Transport mix matters.** final_clean used the API path for most rows and Chromium for the UI roster; it was not all-browser. Current Stage 5 adds browser-driver overhead and scenario timeout exposure. Compare equivalent transport subsets and retain the UI smoke as its own measurement.
6. **Some later graders are intentionally stricter.** The bigfix repetition failure is supported by raw answer content; persona exact wording and async music delivery were harness issues and were repaired or need contract alignment. Preserve real defect graders while classifying artifacts separately.
7. **HUNT key exports are a low-confidence explanation.** The recorded key-selector exports belong to a separate Hunt proof command. Current service has PIPELINE_API_KEY and code defaults to it. Do not change service env merely to reproduce that handoff; first prove a specific QAT row depends on those exports.

## 6. Reproduction handoff

To reproduce final_clean's scope on a stable live checkout, keep the same Stage 0–4 filter and hybrid default transport, and use a new output directory:

    cd /Users/chris/projects/portal-5
    uv run --with playwright python -m tests.qat --stage 0,1,2,3,4 --output-dir results/qat/agy_method_recheck_20261126

The output should contain results.jsonl, QAT_REPORT.md, and review.html, with one row per discovered Stage 0–4 scenario and the final verdict counts. A row-count or scenario-set mismatch means the suite scope differs; FAIL, WARN, SKIP, or BLOCKED rows must remain visible. For a matched deadline diagnosis, run the same row separately after confirming the seat/model/context and record its raw row and trace:

    uv run python -m tests.qat --stage 2 --api-only --scenario s2-p2-auto-research --output-dir results/qat/agy_method_research_match

## 7. Evidence and limits

- Primary command/output provenance: Antigravity conversation database ebc89673-baba-4e2a-8783-6f56e9fa13cb.db, steps 1523, 1540, 1835, 1869, 1921, 1938, 1945, 2000, 2007, 2248, 2277, 2281, 2464, 2477, 2656–2878, 3699, 3727, 3787, 3797, 3920; task logs task-1523, task-1540, task-1835, task-1869, task-1921, task-1938, task-1945, task-2007, task-2016, task-2684, task-2699, task-2714, task-2872.
- Secondary QAT conversation bd2c7b33-0748-4ca4-9901-e0798397cbad.db was checked. It inventories the same result directories and contains a proposed single-row Stage 5 sandbox command; it records no additional final_clean or consolidated Stage 0–4 run.
- QAT artifacts are in /Users/chris/projects/portal-5/results/qat/, including release_1_0_final_clean, release_1_0_20261123T080329Z, release_1_0_remaining8, release_1_0_orchid_check, release_1_0_continuity_pass, release_1_0_continuity_pass_final, release_1_0_s3_adv_verify, and the 2026-11-24 Stage 5 UAT directories. These result directories are outside this worker checkout and were read only.
- Current runtime snapshot was read without writes: process environment names on the :8943 listener, current /Users/chris/projects/portal-5/.env key presence, review-mcp launchd plist, launchctl status, ~/.omlx/model_settings.json, ollama show --modelfile, and OWUI SQLite in read-only mode.
- Git disposition was checked against 62db8816..origin/main. The method notes rely on the baseline QAT CLI at tests/qat/__main__.py in 62db8816 and the result-level comparison report on lane/agy-baseline-diff.
- Wiki MCP was unavailable to this worker. I read the local canonical fact units for QAT-adjacent review/eval boundaries as fallback; these do not provide a QAT-specific operational history.
- I did not read any secret values, modify a live setting, run QAT, rebuild or restart a service, reseed OWUI, or mutate host data in this extraction.
