# Live harness inventory: production-path identity, traces, outcomes, and preflight

Audit completed 2026-12-05 on the lane rebased onto origin/main. This is a code
inventory and handoff. The worker contract prohibits live requests from this
worktree; no stack, engine, MCP, or external judge endpoint was contacted.
Line anchors below refer to this lane's current HEAD.

## Summary

The shared client in scripts/prodpath.py is now the common production chat
transport for bench_security_qat.py, bench_seat_ab.py, memory_canary.py, and
wfe_production_smoke.py. It resolves route and expected identities from config,
streams with a correlation ID and usage, fetches the matching Pipeline trace,
checks the served workspace/outcome/backend/model, and has a same-path preflight.
The security UAT was migrated in this lane to use the shared identity and trace
checks while keeping its deliberately non-streaming Pipeline request shape.

Several other tools have different stated purposes: direct-engine capability
probes, memory stress sequencing, browser/session/artifact acceptance, WFE
instrument economics, or tool-scope exercises. Their distinct semantics should
remain explicit. The unresolved production chat gaps are the engine UAT's
missing per-shot expected-model trace check, the swap UAT's lack of trace
outcome validation, QAT's custom fallback trace selection, and the WFE live
shortcut's fixed trace delay. Proposed briefs are listed below; they are not
claimed as verified live failures.

## Shared prodpath contract

| Concern | Implementation |
|---|---|
| Accepted Pipeline outcomes | scripts/prodpath.py:23 accepts complete, ok, and safety_refusal. Callers may impose stricter task-specific rules. |
| Route and target | scripts/prodpath.py:102 and :133 resolve OWUI versus Pipeline and derive target identities from effective configuration and backend fallbacks. |
| Trace selection | scripts/prodpath.py:302-339 matches an exact correlation/request/turn/chat ID first; if absent, it falls back to workspace aliases and a time window, excluding OWUI task traces. |
| Served identity | scripts/prodpath.py:427-472 checks workspace, outcome, backend, engine, model, and configured fallback identities. |
| Streaming and economics | scripts/prodpath.py:502-572 sends streaming requests with include_usage, a generated correlation ID, and captures output, usage, wall time, and first-token time. Prompt-token count falls back to the matched trace at :413-424. |
| Preflight | scripts/prodpath.py:574-625 performs a small streamed request per target and applies status, stream, token, trace, outcome, and identity checks. |

The shared client does not make every caller's scoring policy identical.
Pipeline execution success is a transport/identity condition; QAT and WFE also
have human or task-level verdicts that must retain their own meaning.

## Harness inventory

Each entry records route/ID, stream mode, trace and served-model check,
accepted result, token/timing data, and preflight. “N/A” means that component
does not submit a model chat turn.

### Benchmarks and memory canary

#### scripts/bench_compliance_thinking.py

- ID/route: scripts/bench_compliance_thinking.py:38-45 posts native Ollama
  /api/chat requests for configured model tags. It does not resolve an OWUI
  workspace or Pipeline route.
- Streaming and trace: non-streaming; no Pipeline trace or served-model
  validation.
- Accepted result: checks the native thinking capability and response shape
  (HTTP success plus separated thinking content), not a production outcome
  enum.
- Tokens and timing: records native eval_count and wall duration; no prompt
  usage normalization or first-token timing.
- Preflight: each seat's native capability call is its probe. It is not a
  production-route preflight.
- Disposition: retain as a direct-engine feature test. Migrating it to
  prodpath would change the question it answers.

#### scripts/bench_seat_ab.py

- ID/route: scripts/bench_seat_ab.py:962-1002 selects a configured workspace
  and arm model, then calls Pipeline with model=<arm>. Target expectations
  come from prodpath.configured_target.
- Streaming and trace: streamed through prodpath.stream_chat with exact
  correlation ID, tool audit enabled, and matched Pipeline trace. The
  candidate turn checks status and shared trace identity/outcome. The
  independent judge request at :642-670 is a separate non-streaming call and
  validates the judge's served trace separately.
- Accepted result: Pipeline must satisfy prodpath's accepted outcome and
  identity set, then the benchmark applies task-specific graders; a
  successful transport is not itself a benchmark pass.
- Tokens and timing: captures usage, prompt_tokens, wall time, first-token
  time, Pipeline timings, and tool calls.
- Preflight: preflight_arms at :1503-1517 probes each selected arm before the
  benchmark.

#### scripts/bench_security_qat.py

- ID/route: scripts/bench_security_qat.py:45-49 uses OWUI for selectable
  security personas and Pipeline for the non-OWUI purpleteam variant.
  Expected seat and fallback identities are config-derived.
- Streaming and trace: streamed requests use prodpath and the correlated
  Pipeline trace; trace_failures at :276-290 checks the served identity.
- Accepted result: shared Pipeline success and identity checks plus the
  security-task grader. Refusal is valid only for the designated
  refusal-preservation case; availability turns reject safety_refusal.
- Tokens and timing: records prompt usage, wall/first-token timing, tools,
  and task-specific response measures.
- Preflight: selected seats are preflighted before scoring at :417-430.
- Retired predecessor: coding_task/artifacts/bench_security_qat.agy.py is
  documented in this script's module comment as the archived direct-engine
  scratch predecessor. Keep it archived; do not treat it as a second current
  production harness.

#### scripts/bench_supervisor.py

- ID/route: scripts/bench_supervisor.py:844-890 wraps
  portal.modules.security.core in a subprocess. It does not select a
  production chat workspace itself; downstream behavior is delegated.
- Streaming and trace: no chat transport or Pipeline trace in the supervisor.
  It monitors the child run and uses native Ollama only for failure triage
  (:251).
- Accepted result: delegates row verdicts to the child module and emits
  supervisor state for liveness, stalls, and corrections.
- Tokens and timing: not normalized by the supervisor; row economics belong
  to the child benchmark and its receipt.
- Preflight: child/process health and stall checks are not seat identity
  preflight.
- Disposition: keep as an orchestration and log-supervision layer. Inventory
  the child benchmark separately when its chat path is changed.

#### scripts/memory_canary.py

- ID/route: scripts/memory_canary.py:311-323 derives a target for each
  configured seat and lets prodpath resolve OWUI or Pipeline route.
- Streaming and trace: streams through prodpath and checks the exact/fallback
  trace with shared served-identity validation.
- Accepted result: HTTP 200, no stream error, measured prompt tokens in the
  configured fill band, and a successful trace on an allowed configured
  identity. The canary's pair-level memory/eviction verdict is additional.
- Tokens and timing: records prompt_tokens, fill ratio, wall time, outcome,
  backend, and model. It does not currently persist first-token time in the
  canary row.
- Preflight: preflight_pairs at :469-490 runs the shared preflight and context
  calibration before paired stress turns.

### UATs

#### scripts/uat_binresearch_v3.sh

- ID/route: no chat ID; tests the BinResearch MCP/toolchain path and a
  containerized project flow.
- Streaming and trace: no model chat stream or Pipeline trace.
- Accepted result: shell/MCP/project assertions and process exit status.
- Tokens and timing: none.
- Preflight: local temporary project and container/tool availability checks;
  not a seat preflight.
- Disposition: separate non-chat UAT.

#### scripts/uat_engines.py

- ID/route: scripts/uat_engines.py:491-520 sends Pipeline requests using
  engine/model values selected from current config; --only selects one served
  ID and skips design checks.
- Streaming and trace: normal shots are non-streaming. A separate streaming
  probe at :524-539 checks for stream chunks and [DONE]. fetch_trace exists at
  :541-552, but run_shots at :555 onward does not fetch a trace for each shot.
- Accepted result: judge_shot at :172-230 currently accepts HTTP 200,
  non-empty text, and presence of any x-portal-route model. It does not
  require that route model to equal the selected expected model. Disabled
  variants have their own expected-404 check.
- Tokens and timing: wall time only; no normalized prompt/completion tokens
  or per-shot trace timing.
- Preflight: main runs a host-quiet check; it does not preflight each shot's
  served identity. The separate stream probe is a feature assertion, not a
  seat preflight.

#### scripts/uat_security.py

- ID/route: scripts/uat_security.py:231-263 resolves config-backed security
  targets and sends requests to Pipeline with the existing variant parameter.
- Streaming and trace: intentionally non-streaming to preserve this UAT's
  response contract. _request at :136-190 adds a unique correlation ID;
  _trace_failures at :197-228 fetches that trace and delegates expected
  workspace/outcome/backend/model checks to prodpath.trace_failures.
- Accepted result: enabled seats require HTTP 200, non-empty answer, and a
  successful correctly served trace; availability shots reject unexpected
  safety_refusal. Disabled IDs retain expected-404 behavior. Design/alias
  checks remain in the suite.
- Tokens and timing: wall duration and response text; no normalized token
  usage because the request remains non-streaming.
- Preflight: main applies host-quiet preflight (:419-454). It does not first
  issue separate per-seat prodpath preflight prompts.
- Lane change: this fixes a confirmed false-pass path. Before the change, a
  healthy fallback could return HTTP 200 and text while the named seat was
  not served; the shot passed without checking trace identity. Existing unit
  coverage was updated, not expanded.

#### scripts/uat_swap.py

- ID/route: scripts/uat_swap.py:140-190 resolves candidate seats and their
  expected engine/model from config and BackendRegistry; each request carries
  the generated workspace/model selection.
- Streaming and trace: non-streaming Pipeline calls at :495-584. The request
  correlation ID is retained in the step result, but the step does not fetch
  or validate the corresponding Pipeline trace.
- Accepted result: judge_step at :423-490 accepts the expected route-model
  header and non-empty answer, plus narrowly documented load-guard refusals
  where the captured host log supports that result.
- Tokens and timing: wall duration and response/guard details; no normalized
  token counts or trace timings.
- Preflight: the whole run uses host_quiet before size calibration and
  sequential/concurrent/pinned sequences (:962-989); it does not validate
  each step's trace outcome.

### WFE scripts

#### scripts/wfe_campaign.sh and scripts/wfe_sweep_unattended.sh

- ID/route: these are campaign launchers. The campaign matrix resolves
  workspace, arm, and model in tests/wfe/campaign.py; they do not implement a
  second chat client. wfe_campaign.sh supports campaign/canary invocation.
- Streaming and trace: delegated to tests/wfe.runner. The unattended wrapper
  may stop, restore, and supervise the shared stack; it is operator-run only.
- Accepted result, economics, and preflight: delegated to campaign and
  runner behavior below. The sweep performs arm and service preflights.
- Disposition: do not delete as duplicates of the runner; preserve the
  distinct launch and unattended recovery responsibilities. Never execute
  the unattended wrapper from this worktree.

#### scripts/wfe_production_smoke.py

- ID/route: scripts/wfe_production_smoke.py:257-287 submits user-facing OWUI
  workspace IDs using the configured preset and system prompt.
- Streaming and trace: streams OWUI turns and matches a Pipeline trace;
  trace_reasons at :290-309 checks workspace, served identity, outcome,
  required tools, and audit evidence.
- Accepted result: HTTP/stream success plus the configured served identity,
  accepted production outcome, required tool evidence, and smoke assertions.
- Tokens and timing: prompt tokens from stream/trace and measured TTFT, wall
  duration, and decode rate.
- Preflight: preflight_workspaces at :312-326 validates the workspaces before
  smoke turns.

#### scripts/wfe_garble_probe.py

- ID/route: replays captured requests directly to Ollama /api/chat or oMLX
  /v1/chat/completions (script lines 121-145); it does not resolve OWUI or
  Pipeline workspace identity.
- Streaming and trace: non-streaming direct-engine diagnostic, no Pipeline
  trace.
- Accepted result: counts/labels output corruption for a replay. It is
  explicitly diagnostic and not WFE row evidence.
- Tokens and timing: no shared prompt-token or trace timing receipt.
- Preflight: direct endpoint/request validation only.
- Disposition: retain as a distinct direct-engine replay tool.

#### scripts/wfe_surface_audit.py

- ID/route: inspects configured workspaces, tool schemas, and OWUI model
  export; it does not issue model chat turns.
- Streaming and trace: N/A; no Pipeline trace or served-model decision.
- Accepted result: severity/status rows for static/configuration and MCP
  surface checks.
- Tokens and timing: none.
- Preflight: performs connectivity/schema checks, not chat-seat preflight.

#### scripts/wfe_supervise.py

- ID/route: reads campaign rows and health/status information; it does not
  submit model turns.
- Streaming and trace: N/A; reads existing receipts rather than matching
  request traces.
- Accepted result: supervisor classification of stalled/incomplete campaign
  work and row state.
- Tokens and timing: reports existing row data; no new measurement.
- Preflight: health and progress checks only.

#### scripts/wfe_disposition_backfill.py

- ID/route: no chat request. It audits or writes disposition/registry
  receipts.
- Streaming and trace: N/A.
- Accepted result: registry and receipt consistency.
- Tokens and timing: none.
- Preflight: its verify path checks registry state, not a seat.
- Disposition: a state-reconciliation utility, not a duplicate harness.

### tests/qat package

- ID/route: the CLI is tests/qat/__main__.py:71 onward. OWUI journeys use
  workspace/preset IDs through OWUIClient; the direct Pipeline variant path
  sends the base::variant workspace from tests/qat/runner.py:1432-1480.
- Streaming and trace: OWUIClient._stream_turn at
  tests/qat/owui_client.py:385-412 streams turns, persists/polls chat task
  completion, and looks up the correlation-linked trace. Its resolver at
  :778-815 uses exact correlation when present, then workspace/time fallback.
  Pipeline variant turns also stream and use the package's model-failure
  check. The browser UI layer separately drives the real browser.
- Served model and outcomes: runner._primary_model_failure at
  tests/qat/runner.py:322-380 checks expected primary/fallback policy, with
  explicit exceptions for adversarial pre-model refusals and auto-council.
  Stage/scenario verdicts are PASS, WARN, FAIL, SKIP, or BLOCKED; there is no
  one global Pipeline outcome whitelist shared with prodpath. The QAT verdict
  and the underlying Pipeline execution outcome must stay separate.
- Tokens and timing: streamed completion duration and bytes are recorded;
  turn durations are stored by the runner. Trace data can contain usage, but
  QAT does not normalize every journey to prodpath's prompt-token field.
- Preflight: stage 0 and the inter-phase gate cover host/services/engines and
  environment state. A stage-only or scenario-only run can select a narrower
  path, so the orchestrator must verify the chosen selector includes the
  required preflight.
- Distinction: QAT preserves OWUI chat IDs, task polling, uploads, browser
  behavior, artifacts, and multi-turn state. Replacing OWUIClient wholesale
  with the simpler prodpath receipt would lose those acceptance dimensions.

### tests/wfe package

#### Campaign runner, arms, and canary

- ID/route: tests/wfe/runner.py:836-916 supports native engine wires and an
  optional Pipeline mode; Pipeline request IDs are workspace plus selected
  arm/model. tests/wfe/campaign.py:2726-2796 freezes/checks per-row
  workspace/arm identity. The plan and arm matrix determine which task and
  expected seat are measured.
- Streaming and trace: runner.chat at :1049-1170 streams the selected
  native-engine or Pipeline wire, retains stall detection, extracts usage,
  and in Pipeline mode fetches the exact-correlation trace through
  pipeline_served at :894-929.
- Served model and outcomes: identity drift is checked by the campaign and
  manifest. tests/wfe/schema.py:27-68 classifies PASS, FAIL, REFUSED,
  TRUNCATED, BUDGET_EXHAUSTED as model-quality outcomes; TOOL_ERROR,
  HARNESS_ERROR, BLOCKED as instrument outcomes; PENDING_REVIEW and
  EXCLUDED_SETUP as unrun. These are task/fitness outcomes, not replacements
  for prodpath's transport outcome set.
- Tokens and timing: tests/wfe/schema.py:75-104 defines prompt/completion/
  total tokens, load, wall, prefill, TTFT, reasoning/answer splits, tool time,
  and total time. The runner captures native or Pipeline economics where the
  engine returns them.
- Preflight: tests/wfe/campaign.py:2798-2868 checks Pipeline build/services,
  backend/model identity per workspace, and frozen content identity.
  preflight_arm and tests/wfe/canary.py add per-arm canary checks before
  longer runs. The launcher can also preflight local arms and fixture paths.
- Migration decision: retain the engine-native modes and custom stall,
  tool, attachment, eval-scope, and economics handling. A focused proposed
  brief may route only the Pipeline mode through prodpath after proving it
  preserves these extra request/receipt fields.

#### Live E2E shortcut and supporting package paths

- tests/wfe/e2e/live.py:50-105 extends the rig with live prerequisites and
  direct Pipeline requests. Its chat shortcut at :80-105 is non-streaming,
  uses exact X-Correlation-ID, then waits a fixed one second before reading
  /v1/trace/{cid}. It checks deployed build and MCP services in preconditions.
- The shortcut's acceptance is scenario assertions over HTTP/content/tool
  behavior; it does not use prodpath's complete/ok/safety_refusal outcome and
  served-identity validator. It records no normalized token or streaming
  economics for those direct shortcut calls.
- tests/wfe/e2e/rig.py is the fixture rig for offline/fake-engine runs; the
  live subclass is a separate route and should not be confused with a
  production smoke.
- tests/wfe/realuse_paths.py:195-230 preflights named fixture/upload paths.
  It is not service or seat preflight. tests/wfe/production_surface.py
  registers scoped production MCP tools for the row and does not submit the
  model turn itself.
- tests/wfe/compliance_preflight.py directly probes native Ollama settings
  and measured context capacity for a compliance workload; it is intentionally
  not a production OWUI/Pipeline route check.
- tests/wfe/settings_audit.py is config/request-surface audit support. Its
  direct probes are engine-specific and do not replace a production trace.
- tests/wfe/judge.py is a post-run local Ollama judge and
  tests/wfe/judge_cloud.py a separate OpenAI-compatible cloud judge. They
  grade recorded answers, do not represent the candidate seat's served-model
  trace, and do not supply candidate token/timing receipts. The cloud path
  explicitly refuses security, compliance, and detection suites.

## Findings and proposed briefs

### H-1 — Security UAT used to pass a healthy wrong seat; fixed in this lane

- File: scripts/uat_security.py:197-228 and :231-263.
- Claim: checking HTTP 200 and non-empty content did not prove the named
  security workspace was served. A Pipeline fallback can produce a healthy
  answer while the requested seat silently resolves elsewhere.
- Concrete failure scenario: request enabled auto-security; the configured
  seat is unavailable, an unintended fallback returns HTTP 200 with text, and
  the old shot verdict is PASS despite the wrong model/backend.
- Severity/confidence: breaks-results; high confidence from the old check
  path and the new trace validator.
- Fix: attach a correlation ID, fetch its trace, and call
  prodpath.trace_failures. The request remains non-streaming, preserving the
  UAT's existing wire contract.
- Live confirmation: run the command under Orchestrator runs and confirm
  enabled shot records include a correlated trace with the configured served
  identity and accepted outcome; missing/mismatched trace must fail the shot.

### H-2 — Engine UAT does not compare the served model with the selected model

- File: scripts/uat_engines.py:172-230, :491-552, :555-615.
- Claim: per-shot acceptance checks that x-portal-route contains a model but
  not that it is the selected expected model; the per-shot trace helper is
  not called by run_shots.
- Concrete failure scenario: --only auto-security selects model A, Pipeline
  routes to model B, and B returns HTTP 200 with non-empty content and its own
  route header. The shot passes even though the engine under test was never
  served.
- Severity/confidence: breaks-results; high confidence by source inspection.
- Proposed brief: add a correlated trace identity/outcome check for each shot,
  preserving the separate streaming-engine probe and disabled-ID assertions.
- Live confirmation: run the command below after repair; each shot must show
  a trace whose backend/model matches the selected target, and an injected or
  observed alternate route must fail.

### H-3 — Swap UAT records request IDs but does not validate step traces

- File: scripts/uat_swap.py:423-490, :495-584, :962-989.
- Claim: the test checks route header, body, and approved guard receipts, but
  does not query the step's trace for terminal outcome and served workspace.
- Concrete failure scenario: a step returns an answer and the expected route
  header while the trace says tool_error, harness_error, or records a
  different workspace/model. The sequence's own checks can report it as
  successful without a trace receipt.
- Severity/confidence: missing-feature; medium confidence. The absence of
  trace validation is confirmed; whether a current production response can
  exhibit this exact combination is unverified.
- Proposed brief: add per-step trace receipt checks while retaining the
  load-guard exception, concurrency order, memory snapshots, and host-quiet
  gate.
- Live confirmation: run the full suite when the host-quiet gate permits, then
  compare each returned correlation ID with /v1/trace/{cid}; mismatched
  workspace, identity, or non-success outcome must not be reported as a
  successful step.

### H-4 — QAT trace fallback can associate a turn with the wrong trace when its ID is absent

- File: tests/qat/owui_client.py:778-815.
- Claim: the resolver correctly prefers exact correlation IDs, but its
  fallback chooses the newest workspace/time trace if the OWUI response has
  no correlation ID. runner._bind_trace at tests/qat/runner.py:1657-1663
  rejects a wrong fallback when the response did carry an ID.
- Concrete failure scenario: two QAT turns in the same workspace overlap;
  one response omits X-Correlation-ID; the time fallback chooses the other
  turn's trace and _bind_trace cannot detect the mismatch because the
  expected ID is absent. Served model, tools, or outcome can then be
  attributed to the wrong scenario.
- Severity/confidence: stability; medium confidence. The unguarded
  no-ID fallback path is present; the overlapping live event has not been
  reproduced.
- Proposed brief: share exact-ID selection behavior with prodpath while
  preserving OWUI task/chat IDs and the existing task-poll lifecycle.
  Harden the no-ID fallback to require one unambiguous candidate or record
  an instrument gap rather than a model outcome.
- Live confirmation: run two same-workspace turns with deliberately
  overlapping completion windows and verify each QAT result's saved
  correlation ID and trace agree.

### H-5 — WFE live shortcut has a fixed one-second trace wait

- File: tests/wfe/e2e/live.py:80-105.
- Claim: trace read occurs after a fixed sleep rather than polling to a bounded
  deadline.
- Concrete failure scenario: Pipeline returns a successful answer but trace
  persistence takes more than one second; the live rig reports missing
  evidence even though the request completed.
- Severity/confidence: stability; high confidence in the fixed-delay code,
  runtime likelihood unverified.
- Proposed brief: poll the exact correlation trace to a bounded deadline and
  apply workspace/outcome/served-model checks via prodpath, preserving the
  live rig's build, MCP-scope, and same-connection assertions.
- Live confirmation: run the live rig and compare every successful chat
  correlation ID to its trace; a trace persisted inside the bounded deadline
  should pass, while absent or mismatched identity should fail.

### H-6 — WFE Pipeline mode duplicates shared transport behavior

- File: tests/wfe/runner.py:836-929, :1049-1170.
- Claim: Pipeline mode already has workspace/arm identity, streaming, trace,
  and economic checks, but duplicates request and trace handling that
  prodpath centralizes.
- Concrete failure scenario: a new trace alias or supported outcome is added
  to prodpath but not the WFE Pipeline branch; the same production request
  passes one harness and is marked missing or misrouted by the other.
- Severity/confidence: missing-feature; medium confidence as a drift risk,
  not a proven current false result.
- Proposed brief: migrate only the Pipeline branch after matching the
  existing custom stall watchdog, evaluation scope, tools, attachments,
  sampling/thinking settings, native-engine support, and expanded WFE
  economics. Do not replace WFE's model-quality outcome enum.
- Live confirmation: run equivalent Pipeline-mode canary rows through the
  existing and migrated paths on one frozen arm; compare correlation,
  trace identity/outcome, tool spans, attachment receipt, token economics,
  stall classification, and final WFE disposition.

## Retired or distinct tools

- tests/qat/README.md states legacy tests/uat and tests/acceptance are retired
  with zero imports. They are not active harness entrypoints; consider them
  deletion candidates only after normal repository ownership review.
- coding_task/artifacts/bench_security_qat.agy.py is the direct-engine
  predecessor archived by scripts/bench_security_qat.py. It is intentionally
  retained as historical evidence and is not a second current harness.
- bench_compliance_thinking.py and wfe_garble_probe.py test direct-engine
  capabilities/replays, not production routing.
- bench_supervisor.py, wfe_campaign.sh, wfe_sweep_unattended.sh,
  wfe_supervise.py, and wfe_disposition_backfill.py respectively supervise,
  launch, recover, monitor, or reconcile other work; they are not duplicates
  of their underlying turn generators.
- tests/wfe judges grade persisted output after candidate runs. Their direct
  local/cloud judge calls are a separate responsibility from candidate
  routing evidence.

No files in these retired/distinct groups were deleted.

## Orchestrator live checks

These are commands for the orchestrator, not for this worker. Run only when
the host gate and current campaign schedule allow.

1. Confirm the fixed security UAT identity check:

   uv run python scripts/uat_security.py --only auto-security

   A passing enabled shot must include a trace tied to its request, configured
   backend/model, and accepted outcome. A missing trace or a different served
   identity must fail; host-quiet refusal means no seat verdict was produced.

2. Confirm the engine UAT's present behavior and, after H-2 repair, its
   expected identity enforcement:

   uv run python scripts/uat_engines.py --only auto-security

   The row must identify the selected backend/model. A distinct served model
   must fail even if it returned a non-empty HTTP 200. The separate stream
   probe should still require event chunks and [DONE].

3. For H-3, use the full default swap sequence when host-quiet permits:

   uv run python scripts/uat_swap.py

   Every completed step's saved correlation ID must resolve to its trace and
   agree on workspace, outcome, and served identity. The documented load
   guard exception still requires its captured host log.

4. Exercise QAT's production OWUI flow using its documented selector:

   uv run --extra dev python -m tests.qat --stage 2 --phase media_heavy

   Review the saved per-turn correlation/trace association, served-model
   decision, streamed completion, and scenario outcome. For H-4, include two
   same-workspace turns whose requests overlap; require exact ID association.

5. Confirm production smoke route/trace behavior:

   uv run python scripts/wfe_production_smoke.py

   Each selected workspace should produce a streamed answer, matched trace,
   expected served identity/outcome, required tool evidence, and recorded
   prompt-token/TTFT/wall measures.

6. Confirm WFE live shortcut trace behavior:

   uv run python -m tests.wfe.e2e.rig --live

   Each completed request should have a trace for its exact correlation ID,
   correct workspace and served identity, and an accepted execution outcome.
   Also review the rig's build/MCP preconditions and tool-scope assertions.

7. To compare WFE campaign pipeline mode after H-6 is implemented, use the
   real plan/arm/campaign ID selected by the operator with
   scripts/wfe_campaign.sh and --engine pipeline. Compare one frozen-arm
   canary row as detailed under H-6 before a long campaign. The unattended
   sweep wrapper is not a substitute for this bounded canary.

## Repository evidence and limitations

- The audit is source-based. No live requests, launch commands, engine
  controls, MCP calls, or campaign runs were performed, as required by
  coding_task/WORKER_CONTRACT.md.
- The repo exposes no wiki fact-unit query tool in this worker session. The
  available CLI has no wiki query command either, so line-level source and
  governing repository docs were used; the wiki-specific subsystem lookup
  could not be performed here.
- The worker changed only the security UAT transport receipt and its existing
  unit assertion before writing this inventory. Lane commits:
  1e3e3d335 fix(harness): accept the OWUI persona alias as a seat's trace workspace
  d4cbd3673 fix(harness): verify the served seat in security UAT
- Before the inventory document, the required code gates produced:
  uv run pytest tests/unit/ -q: 2269 passed, 13 skipped, 1 warning in 109.33s
  uv run ruff check .: All checks passed!
  uv run ruff format --check .: 1406 files already formatted
  uv run mypy portal/: Success, no issues found in 666 source files
  python3 scripts/complexity_report.py --gate: GATE OK
- The current worktree also contains an untracked logs/ directory inherited
  or produced outside the committed changes. It was not inspected, staged,
  changed, or removed.
