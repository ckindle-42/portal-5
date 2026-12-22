Open findings at HEAD: F2, F3, F4, F5, F6, F7, F8; F1 fixed by this lane.

# Deep trace review — Compliance module (2026-11-25)

Lane: `lane/BRIEF_TRACE_COMPLIANCE` (off `origin/main` @ `688fdb86b`). Offline trace only:
code, config, git history, receipts. No live run was made; every live check below is the
orchestrator's. Item list derived from `config/portal.yaml`, `config/personas/` and the
`mcp_fleet` — no doc counts were trusted.

## Scope as derived

- **Workspaces (7):** `auto-compliance` (+ variant `reading`), `compliance-mapping`,
  `compliance-council-qwen38`, `compliance-council-granite41`,
  `compliance-council-deepseek-r1`, `compliance-reading-overflow`.
- **Alias (1):** `compliance-reading` → `auto-compliance::reading` (`remove_after 2026-12-31`).
- **Personas (7, all `delivery: role`, all `workspace_model: auto-compliance`):**
  complianceanalyst, cippolicywriter, nerccipcomplianceanalyst, gdprdpoadvisor,
  hipaaprivacyofficer, pcidssassessor, soc2auditor.
- **MCP:** compliance `:8937` (35 registered tools = 35 manifest entries = the union of both
  workspace tool lists), eval store `:8948` (20 `VERIFIED_TOOLS`).
- **Dependencies:** RAG `:8921` (`kb_search`/`kb_list` on auto-compliance only), embedder
  EmbeddingGemma 2 `:8946` (`compliance_retrieval`, 768d), documents `:8913`, research
  web_search, vulnintel `:8934` (6 tools).

## Item table

| Item | Entry | Seat/model | Fallback | Tools | Trace correctness | Coverage | Status |
|---|---|---|---|---|---|---|---|
| `auto-compliance` (⚖️ Analyst) | OWUI preset id `auto-compliance`; persona roles via server-side slash strip → persona prompt prepended, workspace append appended (`preinject.py:559-608`) | `Qwen3.8-27B-GGUF:Q4_K_M-ctx96k`, ctx 65536, predict 24576, think:false, temp 0.7 = qwen3.8 instruct card | oMLX `omlx-reasoning` alias → `Qwen3.8-27B-oQ4e-mtp` (priority 10), then Ollama tag; hint enforced except last candidate; silent substitution guarded | 46 (35 compliance-MCP + documents×2, rag×2, research×1, vulnintel×6); hops 5 / calls 8 (QAT s4 fix) | `options_applied` stamped from the wire body (`validation.py:114`); tool-loop spans + `tool.completed` count; `x-portal-route` names workspace/backend/model | QAT: smoke only (`s2-p8-auto-compliance`, `in_service_false`); persona-matrix assertions grade a retired contract (F2); WFE candidate lanes exist (`candidate_queue.yaml`) but no suite drives its real tool set | DEFECT (F2) + GAP (F5) |
| `auto-compliance::reading` (⚖️ Reading) | OWUI preset id `auto-compliance::reading`; no persona targets it (by design, machine-seat isolation) | `gemma4:26b-a4b-it-q4_K_M-ctx128k`, ctx 131072, predict 24576, think:false, temp 1.0 = gemma4 card; cite-by-quote contract v2.9 | oMLX `omlx-general` alias → `gemma-4-26b-a4b-it-4bit`, then Ollama ctx128k tag; variant routes via base groups `[reasoning, general]` (`cluster_backends.py:502`) | 19, all compliance-MCP; `compliance_ask`/kb/web removed §P8.3 with live evidence | Reading prompt artifact `config/compliance/workspace_reading_prompt.md` and inline copy verified in sync (formatting-only deltas) | WFE `realuse_sec_v1` rs-read-001..006, `reading_production`, `reading_long_production` drive it with real tools; QAT smoke only | DEFECT (F3) |
| `compliance-mapping` (machine seat) | Addressed by tag via `model_addressing`; the bare lane CATCHES the reading tag (top-level first-pass beats variant second-pass) — asserted by `test_compliance_machine_seat_isolation.py` | same gemma4 ctx128k tag; repeat_penalty 1.1 measured; no persona, no tools | same as reading | none (callers bring schemas or `portal_no_tools`) | transport receipt stamps workspace/served_model from `/v1/trace/{cid}` (`transport_dialects.py:445-452`) | unit: seat isolation, transport dialect; no live scenario targets it directly (exercised via sweep/reader) | OK |
| `compliance-council-qwen38` | addressed by id from `config/compliance/council.yaml` (`workspace:`) | Qwen3.8 ctx32k, think:false, temp 0.7 = card, predict 8192 | group `[reasoning, general]` ladder | none | same receipt path | unit (`council` tests); no live WFE/QAT scenario (F6) | OK (GAP F6) |
| `compliance-council-granite41` | same | `granite4.1:30b-ctx16k`, temp 0.0 = card, repeat 1.1 carried | oMLX `granite-4.1-30b-4bit` alias, then Ollama tag | none | same | same | OK (GAP F6) |
| `compliance-council-deepseek-r1` | same | DeepSeek-R1-0528-Qwen3-8B ctx64k, think:true (template has no thinking conditional — verified claim in config), temp 0.6 = card | oMLX deepseek parser (reinstall after brew upgrade — noted in backends.yaml, no automated check) | none | same; `emits_reasoning: true` | same; seat itself is PROMOTE_POLICY: confirm (council.yaml records failed holdout gates) | OK (GAP F6) |
| `compliance-reading-overflow` | sweep `map_read` overflow_model | `gemma4:26b-a4b-it-qat-ctx64k`, temp 1.0 card, repeat 1.1 | oMLX alias → same conversion | none | same | census-backed (4 nodes price >32k) | OK |
| alias `compliance-reading` | `_resolve_persona_workspace` (`preinject.py:60-73`): warn-once, `_alias_hits_total` counter | resolves to `auto-compliance::reading` | — | — | alias use is counted and logged | alias census script exists | OK |
| compliance MCP `:8937` | pipeline tool discovery via native MCP tools/list (`align_native_tools`); eval-scope guard + REST/Native VERIFIED_TOOLS guard; executor dispatch with 0.5 s disconnect poll → cancel token (W3.4) | — | — | 35/35 manifest↔registered parity (unit-tested); schema↔signature parity unit-tested; per-tool timeout now declared for the 2 reader-bound tools (F1) | `/debug/compliance-counters` runtime snapshot | `test_compliance_mcp.py`, `compliance_classify` instrument | DEFECT F1 — **fixed this run** |
| eval store `:8948` | `eval_instance serve`; every state path under one root; `verify()` refuses to start if any path escapes; read-only 20-tool allowlist on BOTH REST and native dispatch; pipeline routes scoped calls here fail-closed (`tool_registry.py:70-79,637-651`) | — | — | 20 tools measured read-only/model-free/history-independent | `/health` carries `eval_tool_calls` counter | `compliance_classify` re-measures; WFE compliance rows use it | GAP (F4: `compliance_context` not served) |
| RAG dep (`kb_search`/`kb_list`) | auto-compliance only (never in reading, §P8.3) | — | — | reads `kb_*` tables only (`store.py:49`); the compliance corpus lives in `compliance_*` tables, invisible to these tools; live rag dir holds one general KB (`kb1`) | dispatch errors hit the breaker with 30s→1h backoff | none | GAP (F8) |
| Embedder dep (`:8946`) | `compliance_retrieval` chunks/`project_sections` embed via `VL_RETRIEVAL_URL` (768d); eval instance caches under its own root | — | — | `VLUnavailableError` → 503 named error on ingest | embed model+dim recorded in stamps | unit + eval instance | OK |
| 7 personas (role) | OWUI prompt library (`/slug `), model preset actively deleted; pipeline strips `/slug ` and prepends the persona system_prompt server-side (`preinject.py:537-564`) — the prompts' text IS served | inherits `auto-compliance` | inherits | inherit workspace's 46 (no allow/deny) | persona prompt + append hashable in receipts | persona-matrix assertion library (format-only, SHOULD severity — F2) | DEFECT (F2) |

## Findings

### F1 — `compliance_ask`/`compliance_standing_questions` dispatched at the 60 s default — FIXED in this lane
- **Where:** `config/inference/tools_manifest_compliance_mcp.json` (no `timeout_s` on any of
  the 35 tools); `portal/platform/inference/tool_registry.py:59` (`TOOL_DISPATCH_TIMEOUT_S`
  = 60), `:255-260` (`_effective_timeout_s`); `portal/modules/compliance/tools/compliance_mcp.py:2000`
  (`compliance_ask` → synchronous `reader.read`); `portal/modules/compliance/core/reader.py:693`
  (`timeout=900` per turn) and `:903` (`max_steps = 12`).
- **Scenario:** a user explicitly asks auto-compliance for "a formal stored batch reading" —
  exactly what its OWUI prompt tells it to reserve `compliance_ask` for. The tool loop POSTs
  to `:8937`; the reader runs 2-12 model turns (one live turn measured 1,522 s; a nested
  reading measured stuck >40 min in the §P8.3 record). The dispatch times out at 60 s, the
  disconnect poll cancels the reading MCP-side, and the model receives
  `{"error": "Tool 'compliance_ask' timed out after 60s"}` — the operation the prompt
  steers toward cannot complete through chat. The breaker then penalizes the tool.
- **Severity:** breaks-results. **Confidence:** high (all numbers code-verified; the
  runtime figures are the module's own measured records).
- **Fix (this lane):** `"timeout_s": 1800` declared on the two reader-bound manifest
  entries — the mechanism the CAD manifest already uses (`align_native_tools` →
  `portal5/timeout_s` meta → `_tool_timeout`), capped by
  `TOOL_DISPATCH_MAX_TIMEOUT_S` (1800). Tests:
  `tests/unit/test_compliance_tool_dispatch_timeouts.py` (declaration + the exact-set AST
  guard + the registry honor chain).
- **Live check:** on the live stack, ask auto-compliance: "Use compliance_ask to run a
  stored reading for CIP-007-6 R2 Part 2.2: does our procedure meet the 35-day
  patch-evaluation interval?" Before the fix: a tool error at ~60 s and
  `Tool-loop` breaker log lines. After: the reading completes (minutes) and the answer
  carries the reading receipt; `portal5/timeout_s: 1800` visible in the pipeline's
  discovered tool metadata for `compliance_ask`.

### F2 — the seven personas mandate the exact taxonomy the workspace prompt forbids — PROPOSED BRIEF
- **Where:** `config/personas/complianceanalyst.yaml:58`, `nerccipcomplianceanalyst.yaml:29`,
  and the shared "OUTPUT CONTRACT" block in all 7 compliance personas (cippolicywriter,
  gdprdpoadvisor, hipaaprivacyofficer, pcidssassessor, soc2auditor) vs
  `config/portal.yaml:2938` (append: "Do not use Full, Partial, None, or Ambiguous as a
  fixed output taxonomy; answer in prose with citations and uncertainty") and
  `config/portal.yaml:3055` (OWUI prompt: "do not force Full, Partial, None, or Ambiguous
  labels or a fixed gap table").
- **Scenario:** a user types `/complianceanalyst <gap question>`. The served system message
  is persona prompt **then** workspace append (`preinject.py:559-564` then `:585-608`), so
  the model holds both "the response MUST include a markdown table … Requirement | Part |
  Coverage | Finding | Evidence Needed | Priority" and "do not force … a fixed gap table".
  The fixed taxonomy is what WINDOW_AND_SEAT_V1 §P8.5 measured producing UNRESOLVED
  failures — the workspace was re-grounded on 2026-09-16 (`92a07e13d`) but the personas
  still carry the 2026-05-04 assertion-library contract (`a252c161a`). Persona-driven gap
  analyses can regress to the retired table/tokens.
- **Severity:** breaks-results. **Confidence:** high on the composition (code-verified),
  medium on the live effect (model-side reconciliation unmeasured).
- **Why not fixed here:** this is not a one-line edit — the assertion library
  (`tests/lib/compliance_assertions.py`: `classification.exact_token`,
  `structural.table_columns`) and `tests/fixtures/compliance_scenarios.yaml` grade the
  retired contract, and `docs/COMPLIANCE_FALLBACK_POLICY.md` requires a matrix re-baseline
  on any compliance persona edit. Personas + graders + fixtures must move together, then be
  re-measured live (MODEL_SEAT_PROCESS discipline).
- **Proposed brief:** re-align the 7 personas' OUTPUT CONTRACT to the prose-with-citations
  policy; retire/replace the token-and-table assertions in the library and fixtures; run
  the persona matrix and re-baseline.
- **Live check:** OWUI chat on the persona preset: `/complianceanalyst Compare our
  patch-evaluation procedure to CIP-007-6 R2 Part 2.2` — read the served system message
  hash in the turn trace (`trace store`, `spans[].meta`) and inspect the answer: prose with
  citations (workspace-conformant) or a Full/Partial/None table (persona-conformant). The
  overlap is the defect.

### F3 — the material payload is priced in tokens against the full window, but the pipeline clamps tool results in bytes at half the window — PROPOSED BRIEF
- **Where:** `portal/modules/compliance/core/dual_document.py:178`
  (`budget_tokens = context_limit - predict_limit - 2000` = 104,496 on reading) and `:39`
  (BYTES_PER_TOKEN 3.17) vs `portal/platform/mcp_host/tool_support.py:13-19`
  (`tool_result_byte_budget` = 0.5 × window × 2 B/token = **131,072 bytes** on reading) and
  `portal/platform/inference/router/tool_repeat.py:392-414` (`apply_tool_byte_budget` →
  `_truncate_tool_content` hard cut + marker).
- **Scenario:** mode=`material` deliberately assembles a payload up to its token budget
  ("never clipped, the engine is never allowed to truncate" — DD3/DD4). A payload priced at
  ~104k tokens measures ~330 KB at the tool's own 3.17 B/token floor; the pipeline clamps
  the `role:tool` message at 131,072 bytes — roughly a third of the payload — mid-JSON,
  with only `[Tool result truncated: byte budget reached; remaining output omitted.]` as
  notice. The reading prompt's premise ("the material tool … Nothing is missing from it";
  rule 1: answer from what it returns) breaks, and the cite-by-quote contract inherits a
  mid-quote truncation risk. The module cannot import the pipeline's budget (Rule 3:
  MCP servers are independent), so the two formulas have drifted apart silently.
- **Severity:** breaks-results (on large requirements; the corpus census puts 4 register
  nodes over 32k tokens and measured document sets at 6k-86k tokens). **Confidence:**
  medium — both budget computations are code-verified; whether a real dual-document turn
  exceeds 131,072 bytes is unproven offline.
- **Proposed brief:** price the material walk against a locally-replicated byte ceiling
  (half the declared window at 2 B/token, with a comment binding it to
  `tool_support.tool_result_byte_budget`), or add a workspace-declared byte ceiling the
  MCP reads from `runtime_config`. Then re-run the reading suites.
- **Live check:** run a reading turn on a requirement whose document set prices near the
  budget (CIP-003-8 R1 or the measured 86k-token set) in mode=`material` through the
  pipeline, then grep the pipeline log for
  `Tool-loop result truncated: workspace=auto-compliance::reading`. Presence = confirmed;
  absence with `fits: true` and a payload well under 131,072 bytes = the margin holds.

### F4 — the eval instance does not serve `compliance_context` — GAP
- **Where:** `portal/modules/compliance/core/eval_instance.py:27-50` (`VERIFIED_TOOLS`, 20
  names, no `compliance_context`); refusal at `compliance_mcp.py:2236-2242` (REST) and the
  native guard `:2290-2298`.
- **Scenario:** a WFE row scoped to `auto-compliance::reading` with a `portal_eval` allowlist
  that includes the reading seat's THE MATERIAL TOOL gets a 403
  ("not served by the evaluation instance") on its primary tool; the prompt's rule 1
  ("call it once … answer from what it returns") degrades to search+read hops. The
  classifier (`tests/wfe/e2e/compliance_classify.py`) excludes tools that errored on its
  single VAL ref — so absence may be a classification artifact, not a measured unsafe tool.
- **Severity:** missing-feature. **Confidence:** high on the absence (verified list),
  medium on impact (no current WFE suite row names `compliance_context`; the model can
  elect it because the workspace offers it).
- **Live check:** with `MCP_COMPLIANCE_EVAL_URL` set and a scoped reading request whose
  allowlist includes `compliance_context`: `curl -s :8948/tools/compliance_context -d
  '{"arguments":{"ref":"CIP-007-6 R2 Part 2.1"}}'` → 403 confirms; then re-run
  `python -m tests.wfe.e2e.compliance_classify --workers 4` and read why
  `compliance_context` failed the four criteria (error? state change? non-independence?).

### F5 — no scenario drives auto-compliance's real 46-tool loop — GAP
- **Where:** `tests/qat/scenarios.py:768-784` (two smoke scenarios, tag `in_service_false`,
  rubric "smoke turn completes"); `tests/wfe/dimensions.yaml` dimension 17 note (WFE runs
  with the live MCP fleet down — "can it use A tool", never its real tools).
- **Scenario:** the only automated coverage of the CVE-triage lane's real tool surface
  (vulnintel, documents, rag, research + 35 compliance tools together) is the QAT smoke
  prompt ("Summarise the control objective of AC-2"), which calls no tool at all. Every
  real-surface defect this class produced before (§P8.3 dispatch-error loops, the QAT s4
  427k-char loop) was found live, not by a suite.
- **Severity:** missing coverage. **Confidence:** high (coverage matrices read directly).
- **Live check (orchestrator-owned):** a QAT stage-2 run with the compliance module up,
  asserting ≥1 `tool.completed` span with a compliance tool on `s2-p8-auto-compliance`.

### F6 — the three-seat council has no live scenario coverage — GAP
- **Where:** `portal/modules/compliance/core/council.py` (quorum, sealed packets,
  exception override) + `config/compliance/council.yaml`; no WFE suite or QAT scenario
  exercises the council workspaces (`grep council tests/wfe/suites/` → judge-side only).
- **Severity:** missing coverage. **Confidence:** high. The seat roster itself is already
  marked PROMOTE_POLICY: confirm in council.yaml (R1 holdout gates failed) — consistent.
- **Live check:** drive one assessment run through the live stack with `seats=` from
  council.yaml and read the run receipt's per-seat opinions + quorum line.

### F7 — `docs/COMPLIANCE_FALLBACK_POLICY.md` describes a superseded seat and a renamed mechanism — NIT
- **Where:** `docs/COMPLIANCE_FALLBACK_POLICY.md:3` and `:13` name
  `model_hint: granite4.1:8b-ctx16k` as auto-compliance's declared hint; the live hint is
  `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` (`config/portal.yaml:2955`). `:13` also
  names `_prioritize_hinted_backend`, which no longer exists (candidate ordering lives in
  `_order_candidates`/`_prefer_warm_ollama_if_omlx_busy`).
- **Severity:** nit (doc drift; no code path reads this doc). **Confidence:** high (both
  greps shown). 
- **Live check:** none needed; `portal config show` displays the current hint.

### F8 — `kb_search`/`kb_list` on auto-compliance cannot see the compliance corpus — NIT / missing-feature
- **Where:** `config/portal.yaml:987-988` (auto-compliance tools) vs
  `portal/platform/retrieval/store.py:49` (`DEFAULT_PREFIX = "kb_"`) — the compliance
  composition's tables are `compliance_*` (`compliance_retrieval.py:29`), invisible to the
  RAG MCP's kb tools. Live rag dir (read-only listing): one general KB (`kb1`) plus the
  compliance tables. §P8.3 removed exactly these tools from reading for "an empty KB for
  this lane".
- **Scenario:** the model hunting the operator's policies reaches for `kb_search`, gets
  `kb1`-only results (or empty), and may answer "nothing is ingested" beside a
  `compliance_sources()` that lists the real store. No workspace prompt tells it these two
  surfaces differ.
- **Severity:** nit (a wrong-corpus answer is recoverable and the primary tools are
  prompt-pinned), leaning missing-feature. **Confidence:** high on the mechanics, medium
  on live frequency.
- **Fix path:** the §P8.3 precedent — remove the two tools from auto-compliance's list with
  the live evidence recorded, or point them at the compliance composition. Either is a
  measured, operator-owned change; not done in this lane.
- **Live check:** on auto-compliance, ask "search our knowledge base for patch-management
  policy text" and compare the tool results' kb ids against `compliance_sources()`.

## Verified-correct along the way (the OK rows' evidence)

- Machine seats never land in a conversational lane: `workspace_id_for_model(reading tag) ==
  compliance-mapping` is asserted by a unit test and re-derived here from
  `model_addressing._load`'s two-pass first-match order.
- Sampling is card-conformant on every seat (qwen3.8 instruct 0.7/0.8/20/1.5, gemma4
  1.0/0.95/64, granite 0.0, deepseek-r1 0.6/0.95); temperatures above the compliance lane's
  0.3 ceiling are exactly the vendor cards, recorded as INFO by the settled seat-vendor-fit
  decision (`settings_audit.py:869-886`).
- think flags match measured template behavior (Qwen3.8 false — default-opens `<think>`;
  deepseek true — no conditional; gemma4 n/a); `warn_unset_thinking_mode` covers the rest.
- The eval-instance guard is fail-closed on both dispatch surfaces; a scoped compliance
  call with no eval URL errors rather than reaching the operator store.
- Manifest↔registrations↔workspace tool lists are 35/35/46-and-19 consistent
  (`test_compliance_tool_manifest_parity.py`).
- The reading prompt artifact and its inline serving copy are in sync (v2.9; the md's extra
  bytes are markdown structure and provenance references only).
- `compliance_ingest` enforces the Rule-11 ingest roots (N-33, 403 outside roots).
- The oMLX→Ollama ladder for every compliance seat exists with priority-10 aliases and
  registered `supports_tools: true`; substitution is guarded; the transport refuses
  unaddressable tags loudly.
- `/v1/trace` records the applied options from the wire body, route/backend/model spans,
  tool-call counts, and the transport lifts `workspace`/`served_model` onto reading
  receipts — trace matches what ran at every point checked.
