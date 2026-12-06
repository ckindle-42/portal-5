# Known Limitations

Canonical limitation register, current-only: every entry here is an active constraint. Resolved limitations are recorded in `CHANGELOG.md` under `[Unreleased]`, with the full decision and evidence kept in `docs/archive/KNOWN_LIMITATIONS_RESOLVED_20261019.md`. Presence in this register means the issue is open; a resolved entry does not belong here.

`KNOWN_LIMITATIONS.md` is a Tier-1 doc whose blocks are rendered by `portal/platform/wiki/render.py` (`render_all_generated_blocks`): this unit provides the intro paragraph, and each `unit-known-limitations-*` unit provides one section, so the doc stays current as the individual units change without manual editing.

## Why

The register is a rendered view, not an independent ledger, which is the whole point: an operator reads one doc, but every section traces to a unit that can be individually verified and re-grounded against code. Keeping only open constraints here stops a stale entry being mistaken for a live one, while the CHANGELOG and its archived detail preserve the decisions that prevent a regression from quietly reopening a closed problem.

---

### Code Sandbox Requires Privileged Container

- **ID**: P5-ROAD-SEC-001
- **Status**: OPEN — privileged Docker-in-Docker remains required by this deployment; host hardening is the mitigation.
- **Description**: The `dind` (Docker-in-Docker) service in `deploy/portal-5/docker-compose.yml` runs with `privileged: true`. Docker-in-Docker cannot function without host kernel capabilities; the compose comment documents that `docker:dind-rootless` needs kernel user-namespace support unavailable in Docker Desktop's LinuxKit VM, so privileged DinD is accepted there. `mcp-sandbox` (port 8914) dispatches code execution through this DinD engine.
- **Impact**: In hardened environments, a compromised sandbox container could potentially escape to the host.
- **Mitigation**: Disable the code sandbox by removing `mcp-sandbox` and `dind` from the compose file, or apply host-level controls (AppArmor/seccomp on the Docker daemon). On bare-metal Linux hosts, the compose comments describe the rootless alternative.

## Why

The isolation boundary on macOS lives in Docker Desktop's LinuxKit VM, so privileged DinD does not add a second escape surface there; on bare-metal Linux the same flag does. Recording the tradeoff inline at the `privileged: true` site keeps the security decision visible to anyone editing the compose file and names the rootless configuration as the Linux escape hatch.

---

### No Built-in Multi-User Rate Limiting

- **ID**: P5-ROAD-031
- **Status**: OPEN — per-user concurrency is bounded, but the stack has no per-user request-rate quota.
- **Description**: There is no per-user **rate** limiting (requests per minute) in the stack. In-flight concurrency is now namespaced per user: `portal/platform/inference/router/concurrency.py` keeps a per-Open-WebUI-user semaphore (`_user_semaphores`, `PORTAL5_DEFAULT_USER_CONCURRENCY`, default 5 — a quarter of the global cap, `0` turns the tier off) keyed on the SHA-256 of the `X-OpenWebUI-User-Id` header Open WebUI forwards, and `RequestSlot` acquires it between the API-key and workspace tiers. One user therefore cannot hold the fleet: the key tier never could distinguish users, because every Open WebUI chat shares the Pipeline API key. What remains open: a request-rate quota, and the fact that the identity is a forwarded header rather than an authenticated claim (locally that is the trust model; a hostile multi-tenant deployment is not what this platform is for). `streaming.py` documents that a slot is held for the entire multi-hop conversation, not per HTTP request, so the cap bounds concurrent conversations per user, not turns.
- **Mitigation**: For per-minute quotas, deploy behind a reverse proxy (nginx, Traefik) with rate limiting, or use Open WebUI's admin controls. `portal5_user_semaphore_busy_total` counts the rejections the fairness tier produces.

## Why

Concurrency slots protect the backend from oversubscription; the per-user tier gives them a fairness dimension without inventing an identity system, because Open WebUI already forwards whose turn it is. The cap defaults well below the global ceiling so a home deployment's single user never meets it, and it is a semaphore rather than a token bucket: it bounds what one user can hold at a moment, which is the resource that actually exhausts.

---

### VL Retrieval Server (:8942) — Serial Inference Queue

- **ID**: P5-VL-RETR-001
- **Status**: OPEN — model calls remain serialized, so concurrent reranks wait for the single MLX worker.
- **Description**: `scripts/vl-retrieval-server.py` serialises every model call behind one `asyncio.Lock`. Measured (`reports/runtime/HARDENING_V2_P4_MEASUREMENTS.md`, O2): N concurrent `kb_search` reranks form a strict FIFO queue — wall time ≈ N × single-call latency (N=2 → 17 s, N=3 → 28 s, N=5 → 46 s) — and **every request returns HTTP 200**, nothing is dropped. That queueing is intended: MLX/Metal cannot encode command buffers concurrently, so throughput is bounded by the one GPU stream regardless.
- **RESOLVED (liveness half)**: the original defect was that the forward pass ran *inline on the event-loop thread*, so `mx.eval` held the GIL and `/health` / `/ready` blocked for the full length of a rerank (8–27 s, `ReadTimeout` at N=5) — a short-timeout launchd probe could false-negative and restart the server mid-rerank. Every MLX touch now runs on a **single persistent worker thread** (`_mx_pool`, `max_workers=1`, via `_run_mx`). The precedent that banned `run_in_executor` here was a *multi-worker* pool; one worker preserves the exact serialisation the inline path had while freeing the loop. Soak-verified: 49 requests over 330 s of mixed sequential + concurrent load, **0 failures, no Metal crash**, and `/health` p95 **4 ms** (was 8–27 s). `VL_MX_EXECUTOR=0` reverts to the inline path.
- **Remaining**: concurrent callers still wait their turn — that is a GPU-throughput bound, not a bug. `/health` and `/stats` expose an `inflight` gauge so an operator can see queue depth. The service is launchd-supervised (`com.portal5.vl-retrieval`), which O1's `VL_MAX_REQUESTS` self-exit depends on.

## Why

The VL retrieval path trades concurrency for MPS stability — one lock, one GPU stream. That is the right call for a local single-user platform where a Metal crash takes down the whole server. What was *not* acceptable was letting that serialisation also freeze the liveness endpoints, because it made the supervisor unable to distinguish "busy" from "hung". Pinning all MLX work to one dedicated thread keeps the stability property and gives the supervisor an honest answer.


---

### VL retrieval — `VL_TEXT_GATE` is an absolute threshold coupled to the text-extraction path

- **ID**: P5-VL-RETR-002
- **Status**: REVIEW REQUIRED — later T2-RAG-TAU-001 documents the current figure-scoped path; reconcile this older diagnosis before relying on it.
- **Description**: `rag_multimodal._search` promotes the visual arm only when the top-1 text cosine falls below `VL_TEXT_GATE` (default **0.72**). That is an absolute constant over embedding scores, so **any change that shifts the text arm's cosine distribution can silently invalidate it** — no exception, no log line, just worse ranking. This is not hypothetical: adding docling to the `rag` extra (replacing the raw-PyMuPDF fallback) recovered figure captions and table cells, lifted diagram-page cosines into the prose band, and dropped diagram recall@1 **1.000 → 0.714**. Only the retrieval eval caught it.
- **Why it is not simply fixed**: the obvious scale-free replacements were measured and both lost. A **relative** gate (top-1 margin over the candidate median) is dominated on both axes, because the margin turns out to be *anti*-correlated with need — diagram queries carry the larger margin (0.117 vs prose 0.055). Storing τ as a per-KB **percentile** of the KB's own cosine distribution would be self-calibrating, but the two working thresholds share no percentile (0.67 at p56.8 on PyMuPDF, 0.72 at p67.6 on docling), so there is nothing to store. Details: `reports/runtime/HARDENING_V2_P4_MEASUREMENTS.md`, P9.
- **Also note**: on docling the diagram and prose cosine populations **overlap by 0.072** (4 diagram + 10 prose eval queries share the band), so *no* absolute τ is perfect there — 3 misclassifications of 37 is the information floor, and 0.72 sits on it. Under PyMuPDF the same populations were cleanly separated (gap 0.098), which is why 0.67 read as robust for as long as it did.
- **Version coupling**: docling is pinned, not floored — `pyproject` `>=2.99.0`, `Dockerfile.mcp` `==2.99.0`. 2.99.0 is a **ceiling** set by `transformers`: docling >= 2.100 pulls `docling-core[chunking]`, which caps `transformers < 5.9.0` against the `>= 5.16.1` the VL retrieval server needs. A bare `pip install docling` into `.venv` resolves that by silently downgrading transformers **under the running VL server** — which is how the first τ answer (0.75) came to be fitted on an unlockable environment. τ moved to 0.72 once re-swept on the locked stack.
- **Scope of the τ result (read before trusting it)**: the eval's query set does not represent the target use case. 21 of 37 scored queries are `diagram_only` and all target synthetic 2-page documents, while the real corpus is 26 prose/table documents (16 CIP standards, 9 OT policies, 1 NIST slice). `VL_TEXT_GATE` exists to trade prose recall for diagram recall, so τ is fitted to a weighting production will not reproduce. The metric also scores a hit when **one** `target_file` ranks ≤ k, which cannot express the central compliance question — "does our procedure satisfy CIP-007-6 R2?" needs the standard **and** the policy retrieved together, and source diversity is neither measured nor enforced. See P10 in `reports/runtime/HARDENING_V2_P4_MEASUREMENTS.md`; the realignment work is scoped in the compliance realignment design doc (now local under the operator's data policy).
- **Concrete symptom (RESOLVED 2026-09-12 — cause was not τ)**: `prose-cip-07` ("How does NERC CIP-002 categorize BES Cyber Systems as high, medium, or low impact?") now ranks **1**. The cause was never the gate: the compliance composition asked for `chunk_strategy: "docling"` but never supplied `read_document`, and `chunk(strategy="docling")` silently falls back to blind character slicing when handed no `DoclingDocument` — 1508 of 1508 chunks were fixed-sliced at `page=-1` with an empty heading path, so `contextualize=True` had nothing to contextualize. Wiring `read_document` moved it 2 → 1 (and `prose-cip-01` 4 → 1; `prose-cip-04` and `prose-cip-09` each slipped 1 → 2; mean rank 1.36 → 1.14). The τ discussion below stands for `rag_multimodal`; it was never what held this query down. **Note the earlier diagnosis in this entry was wrong**: it attributed the failure to a text-less Attachment 1 page image, but the only CIP-002 page in the visual arm is a 173-char "Regional Variances / None" boilerplate page — Attachment 1 carries 2408 chars and lives in the text arm. Historical text kept below.
- **Superseded symptom text**: it was **not in the top 5 on the shipping configuration at any τ**. Not an extraction failure: `cip-002-5.1a.pdf` contributes 121 chunks, 23 mentioning "Attachment 1". It has degraded silently across builds (rank 3 → 5 → absent), hidden by aggregate r@5. Structure-aware chunking and `unified` fusion — both **rejected on aggregate scores** — each put it at rank 1, so those rejections are **provisional**.
- **Unmeasured against the stated requirement**: answer quality; multi-document retrieval; table retrieval; documents longer than `RAG_MAX_PAGES=25` in the **visual** arm (the text arm always extracted in full, so prose numbers are sound, but 10 of 26 real docs exceed 25 pages and their later page images were never built); and **conversational use** — `kb_search` is single-shot and stateless, with no query rewriting or follow-up resolution, and zero of the 37 queries are follow-ups. That last one is an absent capability, not a tuning gap.
- **Guard**: `tests/unit/test_rag_multimodal.py` pins τ against the p75 of each index's measured diagram cosines and against the measured prose break (0.75), so a τ edit outside the validated band fails a unit test. The full retrieval eval cannot run in CI — it needs the MLX VL server, ~21 min of ingest and the operator's private PDFs — so **re-run it by hand after any change to extraction, chunking, or the embedding model**, and re-derive τ from the sweep rather than assuming it carried over.

### Compliance council — the seat F2 numbers are prompt-sensitive

- **ID**: P5-CMPL-PROMPT-001
- **Status**: OPEN — single-prompt F2 values remain unsuitable for ordering seats; the recorded probe says the ranking is stable.
- **Description**: Y23 re-ran the 30-case judgment probe across four
  semantically-equivalent wordings of the seat system prompt. Two of the three
  shipped seats move more than the gaps between seats:
  `mistral-small3.2:24b` **0.641–0.802** (range 0.162), `granite4.1:30b`
  **0.833–0.919** (range 0.086), `hf.co/unsloth/Qwen3.8-27B` **0.952 flat**
  (range 0.000). Threshold for calling a number a prompt artifact is 0.05, so
  the verdict is **PROMPT_ARTIFACT**.
- **What this invalidates**: any single-prompt F2 used to ORDER two seats. The
  12-seat sweep that produced the roster (Y29) was run on one wording, and
  mistral's shipped-prompt 0.802 is its BEST case, not a stable value. A
  candidate rejected at, say, 0.78 against a seat at 0.80 was not distinguished
  by that comparison. This is why the F2 leg of the phi4 4th-seat decision was
  withdrawn (`coding_task/v9_compliance/Y25_ISSUE_AND_REMAINING.md`); that
  decision now rests only on throughput and quorum arithmetic, which do not move
  with wording.
- **What it does NOT invalidate**: the roster itself. Qwen3.8-27B is stable at
  0.952 across every wording, and no paraphrase reorders the three seats — the
  ranking survives, only the margins are unreliable.
- **How to report an F2 from this probe**: with its range attached, never bare.
- **Guard**: `scripts/compliance_y23_aggregate.py` recomputes the range from
  saved debug transcripts in seconds (no model calls) and refuses to score a
  partial sweep; the Y23 check in `verify_compliance_v6_closeout.py` prints the
  range and the FLAGGED verdict on every run.
- **Bearing on the fix Y21 made**: the same sweep measured the added
  OUTDATED_LANGUAGE trigger as a fifth, non-paraphrase arm — Qwen3.8 0.952 →
  **1.000**, mistral 0.802 → **0.904** (above its entire wording range),
  granite 0.919 → **0.930** (marginal, inside noise). The trigger earns its
  place on two of three seats on measured evidence rather than assumption.

## Why

An absolute threshold is the wrong shape for this job and is shipped anyway, because every scale-free alternative measured worse on the actual corpus. The honest position is that τ is a fitted constant with a known invalidation mode, guarded by a unit test that encodes the boundary and a documented manual eval that has to be re-run when its inputs move.

---

### Compliance V6 — the machinery is built and unit-verified; the measurement gates are pending a live run

- **ID**: V6-COMPLIANCE-MEASUREMENT-PENDING
- **Status**: OPEN. `TASK_COMPLIANCE_REASONING_V6` landed the full architecture
  — typed policy graph, organization graph, vocabulary bridge, the no-model
  gate, the sealed listwise council with exception override, the six
  operations, the planner, live `compliance_analyze`, the docling+BM25
  substrate — with 60+ new unit/acceptance tests and the code-verifiable
  closeout checks green (`scripts/verify_compliance_v6_closeout.py`:
  17 PASS / 0 FAIL / 13 PENDING).
- **What is not yet measured**: the 13 PENDING checks are the ones that need a
  live model roster and cannot run in CI —
  - **Y20/Y21** F2 per finding type + a fresh stratified 40-row adjudication
    against source docs to the false-gap ≤ 10% / zero-false-supported ceiling;
  - **Y22** the six-arm ablation (full / no-typing / no-org-graph / no-bridge /
    no-reference-traversal / single-seat) F2-delta table;
  - **Y23** the judge-prompt paraphrase F2 range;
  - **Y24/Y27/Y28/Y29** the D0-M per-seat qualification — F2, abstention
    honesty, JSON validity, citation-violation rate, context headroom at real
    packet size, thinking-mode control, `ctx_validated` preflight — and the
    roster decision;
  - **Y25** the `prose-cip-07` rank-1 confirmation after a live re-ingest on
    the new docling+BM25 compliance composition;
  - **Y12/Y13/Y16** the Q05 / Q09 / Q12 live-route acceptance variants.
- **Why it is not simply done**: each needs an uninterrupted GPU-bound sweep
  and the operator's private ACME corpus; the D0 judgment probe
  (`tests/compliance_probe/judgment_probe_v6.jsonl`, 30 cases, committed before
  any model pull) and `bench_judgment_probe_v6.py` are the instrument, and the
  fidelity harness (`scripts/compliance_graph_fidelity.py`) already passes Y19
  (policy clean 0.86 > δ0.10 0.81; org 0.93 > 0.88). The prior art warns a
  24–30B local seat may not carry the judgment step at acceptable recall — that
  is exactly what the pending sweep decides, and if it falls short the finding
  is reported with numbers, not absorbed.

## Why

The architecture is the part that is hard to get right and it is done and
guarded; the measurement is the part that is slow, not uncertain. Splitting
them lets the code land and be reviewed now while the sweep runs, rather than
holding a correct build hostage to a multi-hour eval.

---

<!-- WIKI:GENERATED unit=unit-known-limitations-transitive-dependency-cves -->
#### Transitive DiskCache and Accelerate advisories — no untrusted input path (2026-10-21, re-verified 2026-11-19)

- **ID**: P5-DEP-CVE-001
- **Status**: NOT EXPOSED (re-verified 2026-11-19 by security sweep round 2).
- **DiskCache (PYSEC-2026-2447 / CVE-2025-69872)**: `pysigma` uses `diskcache.Cache` in its ATT&CK and D3FEND tag validators under `~/.cache/pysigma/`. The detection MCP's `convert_sigma` and `validate_sigma` routes parse with `SigmaCollection.from_yaml`; they do not invoke those validators or expose the cache path. Exploitation requires an attacker to write a pickle into the cache before the service reads it — local filesystem write access that already implies host compromise. Still no fixed release upstream: diskcache 5.6.3 remains the latest version as of 2026-11-19. Re-evaluate if the MCP invokes those validators on untrusted rules or exposes a writable cache path.
- **Accelerate (PYSEC-2026-3804 / CVE-2026-69112)**: Docling's RAG conversion accepts a document path through `DocumentConverter.convert`; the Portal route does not accept a model checkpoint or sharded index. Re-verified 2026-11-19: nothing in the installed docling 2.137 stack imports accelerate or calls the advisory's loader entry points load_checkpoint_in_model / load_checkpoint_and_dispatch (site-packages grep), so the vulnerable path is never reached. OSV still lists no fixed version (GHSA last_affected 1.14.0); accelerate 1.15.0/1.16.0 exist upstream but OSV does not mark them fixed, so the lock keeps 1.14.0 until OSV records a fix. Re-evaluate if users can supply model checkpoints or write to the model cache used by Docling.

##### Why

Both packages are installed transitively, but their vulnerable inputs are not supplied by Portal's current user-facing routes, and neither advisory has a fixed release for the sweep to move to. This boundary would change if those routes gained control over cache paths or model checkpoint indexes.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-ollama-api-ps-under-reports-llamacpp-residents -->
#### Ollama 0.40 `/api/ps` under-reports llamacpp-runner residents — the load guard unloads to measure (2026-10-21)

- **ID**: P5-LOADGUARD-PS-001
- **Description**: Ollama 0.40's llamacpp runner reports a resident model's `/api/ps` size from less than its `llama-server` child actually holds: `devstral-small-2` (24B Q4) reported **1.8 GB** while the child process held **~15 GB** RSS (measured 2026-10-21). The load guard builds host headroom as oMLX's ceiling minus its residents, plus idle Ollama residents at their reported size, so an idle resident that under-reports is credited with a fraction of the memory it would release.
- **Impact**: A cold load could wait out its full deadline (120 s) and then refuse with HTTP 507 for memory Ollama frees on load. On 2026-10-21, 9 of 54 engine-UAT shots did exactly that.
- **Mitigation**: When a shortfall survives the oMLX pass, `LoadGuard._free_ollama` unloads the idle, unpinned, not-busy Ollama residents with `keep_alive: 0` — least recently used first, and only until the shortfall is covered — and re-measures through oMLX's ceiling, which sees the freed bytes even though `/api/ps` never counted them. Busy models are never unloaded, and a model inside its failover cool-down is not a candidate at all. When the pipeline has no in-flight work, oMLX reports no load, and no idle resident remains, admission re-measures oMLX's memory counter once and refuses at once when it is stable instead of waiting out the deadline. A model swap whose unload has not yet moved that counter can still look like that settled state; [[unit-known-limitations-load-guard-omlx-swap]] records the 2026-10-22 refusal.

#### Why

The reported size is engine bookkeeping, not an accounting of the child process, so trusting it made the guard wait for memory it could have freed itself. Unloading makes oMLX's ceiling the measurement authority — the host sees bytes the model scheduler does not — at the cost of a cold load for whoever asks for that model next, which is why only idle, unpinned, unprotected residents are candidates.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-load-guard-omlx-swap -->
#### Load guard refused during an oMLX model swap (2026-10-22)

- **ID**: P5-LOADGUARD-SWAP-001
- **Status**: OPEN. A reported load is waited out. oMLX still exposes no unload signal.
- **Description**: On 2026-10-22 the load guard refused an Ollama cold load at once, with the reason "nothing in flight to wait for", while oMLX was mid-swap. A swap is not an in-flight pipeline request and not an idle resident the guard can free, so the quiet path treated the host as settled and returned HTTP 507 without waiting.
- **First fix**: `1a32e66f` merges `9ff0deeb` (wait during engine model swaps). Admission waits while oMLX reports `is_loading` or `models_loading`, and keeps refusing at once only when those surfaces are clear and nothing is in flight.
- **Rework**: `plan/guard-race` continues that wait so a transition the guard can see is not classified as quiet.
- **Counter round**: round 6 (commit a73c88dc) makes oMLX's memory counter act as the unload signal the status surfaces lack: admission snapshots `current_model_memory` before posting an unload, treats a queued (202) unload as settled on any counter drop, and re-measures instead of refusing quiet when the counter drops between passes or on the quiet path's own re-measure.
- **Round 9 (2026-10-22 UAT `auto-coding::fast-repair`)**: the guard had already unloaded the idle oMLX seat (202 at 08:18:58.9, unloaded 08:19:02.4, 16.00 GB freed); the refusal's `oMLX headroom 19.8` was the whole host-derived ceiling with nothing resident. The only reclaimable memory was an idle Ollama resident, which admission unloaded and then wrote off as soon as `/api/ps` dropped it, refusing quiet ~0.2 s later against the pre-free ceiling. A free now stays pending until `/api/ps` drops the model and headroom has risen by its reported bytes; a settle slower than `_FREE_SETTLE_EXPECTED_S` (measured, 4.6 s from oMLX admin unloads) warns with its measured time, and the free waits inside the request's own load wait, the only refusal bound.
- **Fixed budget and metrics (2026-10-22)**: with `LOAD_GUARD_CEILING_GB` set, a free retires on the `/api/ps` drop alone — the headroom-rise half of the test measures against oMLX's moving ceiling, which a fixed budget replaces. Refusals are now counted by their raise site in `portal5_load_guard_refusals_total` (this remaining gap is the `quiet` bucket) and charted with admissions, waits, unloads and the last-decision headroom/ceiling on the Model Management dashboard, so a recurrence is visible without a log dive.
- **Remaining gap**: oMLX still exposes no unload field. A swap whose unload has not yet moved the counter when the guard re-measures still looks like a settled host, and admission can refuse at once; an observed drop buys one re-measure, so an unload that lands later still races the deadline.

#### Why

The quiet path exists so a load that cannot fit, and that nothing currently running will free, fails immediately instead of sitting out the deadline. That is the right call when oMLX's memory is stable. The status surfaces the guard reads name loads and active requests; they do not name an unload, so the guard reads the counter's direction instead — a falling counter keeps admission waiting, and only a counter stable across a re-measure counts as settled. A swap whose unload has not moved the counter yet can still be refused as if the machine were settled.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-omlx-balanced-ceiling -->
#### oMLX balanced memory-guard ceiling moves with free memory (2026-10-22)

- **ID**: P5-OMLX-CEILING-001
- **Status**: MITIGATED 2026-10-22. A fixed budget is available on both sides and neither is applied on this host: `LOAD_GUARD_CEILING_GB` in the Pipeline (unset budgets against the live ceiling), and oMLX's `custom` tier with `memory.memory_guard_custom_ceiling_gb` (host still runs `balanced`). The record is `coding_task/REPORT_OMLX_CEILING.md`.
- **Description**: oMLX's `final_ceiling` under the balanced tier moves with host free memory. Across one night it ranged from 18 GB to 42 GB. The load guard takes headroom as that ceiling minus oMLX's residents, plus idle Ollama residents, minus the margin. The same large Ollama load can fit or be refused as the ceiling moves, with no change in this repo.
- **Mitigation**: The guard budgets against `LOAD_GUARD_CEILING_GB` when it is set — a fixed cap on model memory (oMLX residents plus idle Ollama residents), so a given load gets the same verdict while the ceiling moves — and against oMLX's live `final_ceiling` when it is not. The cap covers Ollama admission only: oMLX's own guard never sees it, so a value above oMLX's normal ceiling lets oMLX fill the budget alone and the guard then refuses Ollama loads until an oMLX model is freed. oMLX's fixed figures cannot be substituted directly: the tier's static ceiling and physical total are maxima, and on 2026-10-22 balanced's `static_ceiling` (58.88 GiB) exceeded the live ceiling (40.21 GiB) by the 18.67 GiB of memory other processes held, so budgeting against it would readmit the 2026-10-07 load shape. The host-side equivalent is `memory_guard_tier: custom` with `memory.memory_guard_custom_ceiling_gb` pinned (40 GiB reproduces the quiet-host ceiling); `./launch.sh up` rewrites the tier to balanced (`launch.sh:54`) and `scripts/omlx_memory_tier.py` cannot set `custom`, so applying it is an operator decision. Live measurements of large Ollama loads still need a quiet host, and a fit recorded earlier in the night is stale while no fixed budget is set.
- **Watching the movement (2026-10-22)**: the headroom the guard decided on and oMLX's live `final_ceiling` at that decision are now gauges — `portal5_load_guard_headroom_bytes` and `portal5_load_guard_ceiling_bytes`, last-decision values across Pipeline workers — charted on the Model Management dashboard (`config/grafana/dashboards/portal5_model_management.json`), so the ceiling's drift through the night is visible without a log dive. With a fixed `LOAD_GUARD_CEILING_GB` the headroom gauge stops moving with free memory while the ceiling gauge keeps recording oMLX's live figure; without one, both move together, and a refusal is judged against the headroom the gauge shows at that moment. The seat-fit report follows the same rule: `over_budget` is the live snapshot, and `never_fit` is asserted only against a fixed budget (2026-11-16: the same seat flipped in and out of `never_fit` as the ceiling moved 29–34 GiB in minutes).

#### Why

The guard uses oMLX's ceiling as the host oracle because Ollama's own resident sizes under-report what a runner holds. That oracle is only as stable as the tier that computes it. Balanced follows free memory, so other loads, cache, and parallel test workers move the number the guard subtracts from. An admission or a refusal then describes the host at that moment, not a property of the model. A fixed budget makes the verdict a property of the model set again, at the cost of fixing the reserve for everything else — which is why the number is an operator decision, not a constant this repo can derive.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-host-measurement-contention -->
#### Parallel pre-commit unit workers starved live UAT (2026-10-22)

- **ID**: P5-HOST-MEASURE-001
- **Status**: MITIGATED 2026-10-22 for the hook (`2fd0da3a`) and for the UAT, acceptance, and seat-preflight entry points (`2182ae1e`). A live measurement still requires a quiet host; those runners now refuse to start when it is not.
- **Description**: The pre-commit unit hook used `pytest -n auto`. On this host that started 14 workers. Lane worktrees committing at the same time each ran that hook on the machine that serves the live stack. Host memory fell until UAT shots received HTTP 503 from the memory gate.
- **Mitigation**: `scripts/pytest_unit_with_tree_marker.py` caps the hook at `-n 4`. GitHub Actions keeps `-n auto` in `.github/workflows/unit-tests.yml` because that runner does not serve the live stack. `scripts/host_quiet.py` is the start gate for `scripts/uat_security.py`, `scripts/uat_engines.py`, `scripts/orchestration_acceptance.py`, and `scripts/seat_preflight.py`. `begin_run` samples pipeline load-plan headroom (else `vm_stat` free plus inactive), pipeline busy requests, and other heavy processes (a dispatch lane job, pytest/xdist, or a WFE/bench run). It blocks when the process scan fails, one of those processes is running, the pipeline reports an active request, or headroom is missing or below `UAT_MIN_HOST_HEADROOM_GIB` (default 1.5 GiB, the same floor the memory gate uses). `--force` records the overridden blockers and continues. `finish_run` attaches an end snapshot. Seat screens re-check transient blockers (pytest/xdist over the cap, low or missing headroom, an active WFE/bench PID) every 30 seconds for up to 20 minutes and skip the seat only after that wait; card, engine, and uncommitted-provider blockers fail the seat immediately. `uat_security.py`, `uat_engines.py`, and `orchestration_acceptance.py` still refuse at once unless `--wait-for-quiet` is set. The hook cap bounds one commit. This preflight is what stops a live shot from starting on a busy host. A WFE campaign that does not go through those entry points still needs the machine quiet on its own.

#### Why

The unit suite is offline and mocked, so it looks safe to run beside a live eval. On this machine the workers still occupy the unified memory the load guard and oMLX's ceiling are measuring. A 503 during UAT then records host contention, which is a property of the night, not of the seat under test. Capping one hook bounds a single commit. The host-quiet preflight refuses the guarded runners when that contention is already visible. Several commits plus a campaign that does not use those runners still share the same pool, which is why a live number is only meaningful on a quiet host.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-ollama-v1-sampling-drop -->
- **ID**: P5-OLLAMA-V1-SAMPLING-001
- **Status**: RESOLVED 2026-09-25 — Ollama backends are served from native `/api/chat` by `OllamaNativeTransport`; residual limits below remain.
- **Description**: The pipeline sent each workspace's sampling inside `options`, which Ollama's `/v1/chat/completions` ignores entirely; `/v1` also has no field for `top_k`, `min_p` or `repeat_penalty`, and forces `temperature`/`top_p` to 1.0 when a request omits them (`FromChatRequest` in Ollama's `openai.go`). Every Ollama-served workspace therefore ran at temperature 1.0 / top_p 1.0 with the tag's baked top_k/min_p/repeat_penalty, never at its `config/portal.yaml` sampling; a `think: true` was dropped as well. Upstream declined to add the fields (ollama#11325, closed not-planned). Measured 2026-09-25 on 0.34.2 with extreme values (top_k=1 / min_p=1 collapse three seeds to one output only when honoured).
- **Fix**: an httpx transport on the pipeline's shared client answers `/v1/chat/completions` for registered Ollama backends from `/api/chat` and returns the exact `/v1` response shape (parity-verified on text, tools, tool-result turns, non-thinking models and image parts — content, tool calls and prompt tokens identical). `scripts/engine_contract_check.py` re-proves delivery of every key through production's own request builders on each engine version change.
- **Residual limits**: (1) `presence_penalty` was a no-op in Ollama's sampler through 0.34.x; it is applied since 0.35.0 and `scripts/engine_contract_check.py` now requires its delivery (2026-10-07, Ollama 0.40.0). The production Ollama seats whose card asks for presence 1.5 still carry the 2026-09-25 substitute `repeat_penalty: 1.05` (`docs/TASK_SEAT_SAMPLING_AB_V1.md`); the settings auditor now reports that as a card deviation (WARN), and moving a seat back to the card's presence value is a per-seat A/B, not a default; (2) Ollama has no `tool_choice` field: `"none"` and a named function are expressed through the offered tools list (since 2026-09-25), but `tool_choice=required` forcing has never applied on Ollama seats — the single-tool schema is what narrows the call; (3) `keep_alive` is deliberately NOT forwarded: `/v1` never delivered it, so every model has always been released on Ollama's server default, and turning on the pipeline's `-1` default would pin models oMLX cannot reclaim — an operator decision, not a bug fix. Measured 2026-10-21 on this M4 Pro: reuse of a growing prefix does hold when the runner stays resident (Ollama 0.40.5 on a Qwen3.6 hybrid, via llama.cpp context checkpoints; oMLX 0.7.2; the same traffic through the Pipeline; Ollama 0.40.8 MLX on Flint). An Ollama sidecar started with `OLLAMA_KEEP_ALIVE=0` restarts that runner on every request and the cache is gone. The measurement record is the archived 2026-10-21 prefix-cache measurement record.

#### Why

The failure returned HTTP 200 on every request, so nothing in the stack could see it; only a behavioural probe can. Recording the residual limits keeps the three keys that still do not behave as configured from being mistaken for a regression of the fix. The 2026-10-21 sidecar result is the same class of silent success: the request completes, and the prefix the engine would have reused was discarded because the runner did not stay up.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-omlx-prefix-cache-accounting -->
#### oMLX prefix cache — a store is not a hit, another model wipes it, and auto fills the disk (2026-10-21)

- **ID**: P5-OMLX-PREFIX-CACHE-001
- **Status**: OPEN. Host measurement 2026-10-21, oMLX 0.7.2, M4 Pro, 64 GB. The pipeline does not rewrite the figure: `_omlx_request` sends the chat body on unchanged, so clients see the engine's usage object. Numbers and the paths where reuse did hold are in the archived 2026-10-21 engine prefix-cache measurement record.
- **Not a hit counter**: after a call, oMLX puts the length of the blocks it just saved into usage `cached_tokens`. opencode's cache.read is that saved length from the previous call. Reading either one as "tokens resumed" is wrong. First-token latency on a warm-looking seat still moved by more than an order of magnitude.
- **Residency**: only one oMLX model stays loaded. Bringing another in unloads the current one and deep-resets every cache, including a prefix saved moments earlier. There is no error on the request that lost it.
- **Disk**: the SSD directory defaults to ~/.omlx/cache. Leaving the max size on auto means half of free space, which on this volume grew to 189 GB. The 0.7.2 process then refused 166 GB of those blocks as incompatible with 0.7.0. The directory is capped at 64 GB. Budget roughly 38 MB typical and 231 MB at the 90th percentile for each 4096-token block, about 3–8 GB for a 64K-token agent session, and a 15–25 GB working set — the cap then covers something like 8–12 sessions.
- **Mitigation**: cap the directory, and judge reuse from first-token time or an engine log that names a resumed block, not from cache.read. Do not admit a second oMLX model during a seat that must keep its prefix.
- **Shipped 2026-10-22 — hot-seat placement**: `defaults.hot_seat_protect_s` in `config/backends.yaml` (shipped default 0 = off; production runs 900 s since 2026-10-22) turns on an advisory router policy (`portal/platform/inference/router/placement.py`): while an oMLX model served within the window, a request another candidate can serve is steered to the first later candidate that does not touch that engine, instead of deep-resetting the seat. Pinned `::model=` requests and the seat's own requests are unchanged, service is never denied (with no qualifying alternative the order stands and the load guard stays the final arbiter), and the tracker is per Pipeline worker — a seat touched in another worker is invisible, degrading to today's ordering, never to a failure.

#### Why

The field is named as if it were a hit, and the client copies it into a read counter, so a trace looks warm while oMLX is still pre-filling. That sends the next look at the pipeline, which only forwarded the number. A second model load and an uncapped directory are the other two silent ways a seat goes cold: admission clears process caches, and blocks kept from the previous oMLX build are skipped after an upgrade instead of being resumed. The cap and the per-block size are what make 64 GB a chosen working set rather than another fill-the-disk default.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-unregistered-hint-fallback -->
- **ID**: P5-HINT-FALLBACK-001
- **Status**: RESOLVED 2026-09-25 — both seats re-registered; the class is now a FAIL in the settings auditor.
- **Description**: When no backend in a workspace's routing groups resolves its `model_hint`, the router serves `backend.models[0]` and only logs a warning. `auto-coding::fast-repair` (kat-coder) and `auto-coding::uncensored-fast` (orcarouter Qwen3.8) hinted `-ctx32k` tags registered nowhere, so both were served Qwen3.6-35B HauhauCS from `omlx-creative`. The settings auditor had never walked variants, so it could not see it.
- **Guard**: `tests/wfe/settings_audit.py` audits every workspace and variant and raises `hint_unroutable` using production's own `BackendRegistry.resolve_model` over the seat's routing groups. The legacy UAT settings gate was retired with the UAT suite; the WFE auditor remains the mechanical guard.

#### Why

A seat that silently serves another model makes every measurement of that seat — UAT, WFE, user feedback — describe the wrong model. Making the check mechanical is the only defence, because the router's fallback is designed to keep traffic flowing rather than fail.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-omlx-qwen3coder-tool-text -->
- **ID**: P5-OMLX-QWEN3CODER-TOOLTEXT-001
- **Status**: RESOLVED 2026-09-25. The pipeline recovers the call (`salvage_text_tool_calls` / `TextToolCallHoldback` in `portal/platform/inference/router/text_tool_calls.py`, used by the streaming and non-streaming tool loops and by the WFE harness). Each recovery increments `portal5_tool_calls_recovered_total{workspace}`.
- **Description**: `Qwen3-Coder-30B-A3B-Instruct-4bit` on oMLX (0.6.4, `mlx_lm` `qwen3_coder` tool parser) sometimes omits the `<tool_call>` opener and writes `<function=NAME>…</function>\n</tool_call>` straight into content, sometimes after a stray word (`Paris\n<function=get_weather>…`). `mlx_lm`'s parser only enters tool mode on the opener, so the call came back as plain `content` and nothing was dispatched. The vendor's own `qwen3coder_tool_parser.py`, shipped in the model directory, accepts `<function=` without the opener; Ollama's parser is tolerant too.
- **What the first measurement missed**: the loss depends on the prompt shape, not mainly on temperature. With a bare single-tool probe it was 2–4 of 6 at the card sampling and 90–100% parsed at 0.2. Through the pipeline, with the workspace prompt and tool set, some prompts lost the opener on every attempt, even at the seat's 0.2: a weather question 40/40 at 0.7–1.2 and 10/10 at seat sampling, `sandbox_status` and `remember` requests too. Others (`execute_python`, `execute_bash`, `recall`) stayed native. So the low-temperature revert never covered it.
- **Fix**: when tools were offered, content from the first `<function=` or `<tool_call>` marker on is withheld from the stream. At the end of the stream it is parsed against the offered tool names and schema types and dispatched like a native call. If it does not parse, or names a tool that was not offered, the held text is released unchanged and in order (finish frame and `[DONE]` after it). Verified live 2026-09-25 across `auto-coding`, `auto-bigfix` and `auto-cad`, streaming and non-streaming: 200/200 probe calls (card, seat and 1.2 temperature) delivered as `tool_calls` with no XML in the text, recovered workspace calls dispatched end to end, and `./scripts/smoke_stream.sh` PASS.
- **Follow-up**: the card-sampling A/B for these three seats is unblocked (`docs/TASK_SEAT_SAMPLING_AB_V1.md`). An upstream report to `mlx_lm` (accept `<function=` without the opener, as the vendor parser does) is optional.

#### Why

A tool call that comes back as text looks like a normal answer: nothing errors. The seat just stops using its tools some of the time, and the user sees raw XML. Recovering it in the pipeline fixes every engine and quant that emits this shape, and it survives oMLX updates. Checking against the offered tool names keeps a quoted example in a coding answer from being executed.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-ollama-tool-call-parser-aborts-a-started-stream -->
- **ID**: P5-OLLAMA-STREAM-ABORT-001
- **Status**: OPEN upstream (ollama#18563; fix PRs #18571 / #14915 unmerged as of v0.40.8-rc0). The Pipeline now contains the failure on its own side.
- **Description**: Ollama's `qwen3coder` parser (`model/parsers/qwen3coder.go`, "qwen tool call parsing failed") aborts on a malformed tool call, and `server/routes.go` writes `{"error": ...}` as an NDJSON line *inside* the already-started HTTP 200 body. The OpenAI-compat layer cannot represent it: the stream ends with its content deltas but no finish chunk and no `[DONE]`, and a client that requires a `finish_reason` (opencode's `@ai-sdk/openai-compatible`) reports "OpenAI Chat stream ended without finish_reason". `nemotron35-lightning:code` (`PARSER nemotron-3.5-nano`) and the `PARSER qwen3.5` seats (`kat-coder-35b:code`, `qwen3.6-35b-a3b:q3code`) all delegate to that parser, so the three share it. It is rare but client-fatal: one event in the 2026-10-20 incident, one other on the box since 2026-10-19, and it did not retrigger in 6 valid live probes.
- **What the Pipeline does now**: an `{"error": ...}` line seen after a stream has started — Ollama native NDJSON or an OpenAI `data: {"error": ...}` frame — closes the client stream well-formed: the message as assistant content, one `finish_reason: "stop"` chunk, then `data: [DONE]` (`router/streaming.py`, `ollama_native.native_stream_to_sse`). The hop is logged with the correlation id and counted as `portal_errors_total{error_type="backend_in_band_error"}`; it is not retried, and no non-streaming fallback answer is appended after the partial one. The non-streaming path raises the engine's error (HTTP 500 at the Ollama transport) instead of returning a 200 body with no `choices`.
- **Mitigation (external, unchanged)**: `nemotron35-lightning:code-fix` on thebrain lowers the trigger rate (temperature 1.0 → 0.6, `top_k 20`) but cannot prove elimination; `:code` itself is untouched.

#### Why

The error is generated server-side after headers are sent, so no HTTP status can carry it — the only lever the Pipeline has is how it ends the stream it is already writing. Leaving it to the engine means an agent client treats a cancelled turn as a transport failure and aborts the step; terminating with content, a finish reason and `[DONE]` turns it into an answer the client can see and continue from, without inventing a retry the operator did not ask for.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-pipeline-hardening-20260925 -->
- **ID**: P5-PIPELINE-HARDEN-001
- **Status**: RESOLVED 2026-09-25. Every item was reproduced against the live stack before the fix and re-verified live after it; `tests/unit/test_pipeline_hardening.py` and `tests/unit/test_ollama_native.py` pin each one. Extended 2026-10-22: a chat-UI audience is now answered in words where a program still gets its status (`portal/platform/inference/router/no_answer.py`, `tests/unit/test_no_answer.py`), and streaming recovers from engine capacity the way non-streaming does (`portal/platform/inference/load_guard.py`).
- **Fallback discipline**: a failed request was resent to the same engine and model once per backend group fronting it, then served by an unrelated model (`backend.models[0]` of the last candidate — e.g. `auto-music` answered by Qwen3-Coder-30B), and a malformed request (HTTP 400/413/422) cascaded into an opaque 502. Now each `(engine URL, model)` pair is attempted once per request, a malformed request is returned to the client with the engine's message, a different model is substituted only when no healthy backend serves the hint at all, and a 502 names each attempt's failure. Ollama reports request-validation errors as 500 (`option "top_k" must be of type integer`), so those still cascade — but only across genuinely different engine/model pairs.
- **Streaming fallback**: a stream that failed after output reached the client was re-answered non-streaming and appended to the partial answer; an error-envelope match on the substring `"error"` could fire on content; a trailing `[DONE]` was forwarded ahead of the fallback answer. The fallback now runs only when nothing has been shown, errors are parsed, and one `[DONE]` ends every stream (the tool loop included — its reasoning fallback and empty-response notice used to follow `[DONE]`, invisible to OpenAI-SDK clients).
- **Reasoning display (review item C-1)**: every streamed `reasoning` delta was rewritten into `content`, so OWUI printed the chain of thought as the answer. Reasoning now passes through (OWUI renders it collapsed) and is promoted to content only when a turn ends with none — the non-streaming rule. A space-separated `"content": "` frame or a client tool call no longer triggers a false "empty response" notice.
- **Request shapes**: list-form `system` content (OpenAI content parts, sent by IDE clients) raised a 500 in every workspace with a system-prompt append, temporal context or memory injection. The native Ollama adapter 500'd on `stop` as a string and ignored `tool_choice: "none"` / a named function (now expressed through the offered tools), and dropped message fields on the final `done` chunk.
- **Anthropic `/v1/messages` (Claude Code)**: `x-api-key` auth — what `ANTHROPIC_API_KEY` sends, as `scripts/cc-local.sh` sets — was rejected with 401; streamed tool calls were dropped (`stop_reason: tool_use` with no `tool_use` block); parallel `tool_result` blocks kept only the last; images were dropped; the ASGI loopback buffered the whole reply (first byte at completion). The endpoint now calls `chat_completions` in-process and streams incrementally.
- **Chains**: chain hops were posted to the primary backend's URL with the hop's raw model id, so with the primary on oMLX every Ollama-tagged hop 404'd (the purple-team blue-team/detection/IR hops); a tool-using chain workspace (`auto-security::purpleteam-exec`) skipped its chain entirely when streaming. Hops now resolve their own backend, and the first hop of a tool-using chain runs through the tool loop.
- **Chain settings (2026-10-22)**: hops after the first dropped the workspace's per-backend output cap, think setting, and sampling. `resolve_hop_target` removed engine-specific keys when the hop's URL differed from the primary and did not rebuild them, so a later hop ran without `max_tokens` / `predict_limit`, `think`, and the sampling keys. The auto-security `purpleteam-deep` chain took about 500 s because of it. Merged in `be56ac40` (fix `938f3d2c`): streaming and non-streaming hops both call `resolve_hop_target`, which drops those engine-specific keys and reapplies the workspace settings for the destination backend through `_inject_ollama_options` or `_inject_omlx_options`. That reapply includes `thinking_budget` (oMLX top-level field; Ollama only as a card-documented think level). The 2026-09-25 routing fix is unchanged.
- **Tools and memory**: an MCP rejecting a model's arguments (HTTP 400/422) tripped the tool's circuit breaker, locking the tool for every request — including the model's corrected retry — for 30 s to 1 h. OWUI's background task prompts (title, tags, follow-ups: `### Task:` + `<chat_history>`) were written back as user memories on `auto-daily` and recalled into later conversations; they are now neither written back nor given memory. The council synthesizer now receives the workspace's `think` setting. Memories already stored from task prompts are not removed by this fix.
- **No dead ends for chat (2026-10-22)**: the statuses above still reached a program that can retry — and a bare error to a human reading the turn in Open WebUI. Every give-up path (non-streaming all-failed and capacity refusal, streaming single-candidate 507/5xx, tool-loop 507, fallback exhausted, chain last hop) now ends, for a chat-UI audience, in a well-formed assistant reply naming the model, why it could not be served, and a workspace whose model is loaded now — with no model substituted for the pinned one. API/harness clients keep the same status codes; the audience is Open WebUI's aiohttp user agent, the `X-OpenWebUI-*` headers, or the `X-Portal-Client` override, and every such turn is counted in `portal5_no_answer_total` by workspace, reason, audience and path. Streaming and non-streaming recover from an oMLX capacity refusal the same way — one helper frees idle Ollama residents and retries, used by the tool loop, the plain stream and the fallback driver — and the non-streamed cascade protects the model it failed over from.

#### Why

None of these failures surfaced as an error the stack could see: each returned HTTP 200, a plausible answer from the wrong model, or a generic 502. They were found by tracing the request path and driving every entry shape (OWUI, OpenAI SDK, Anthropic SDK; streaming and not; Ollama and oMLX) through the live pipeline, which is the check to repeat after changes to the router.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-engine-update-data01-approval -->
- **ID**: P5-ENGINE-TCC-001
- **Status**: RUNNING 2026-10-22. oMLX serves from LaunchAgent `com.portal5.omlx` and the fixed `~/omlx-live/venv`. Wheel upgrades stay on that signed interpreter, which is what macOS keys `data01` access to. A release that loses model visibility still pages and rolls back.
- **Description**: macOS must grant each executable identity access to the external `data01` volume that holds the models. Homebrew's ad-hoc signed Python changes identity when the formula upgrades Python, so a new build can trigger another Allow popup. Pre-approval needs an MDM-installed privacy profile, which this host does not have.
- **Mitigation**: Ollama runs from fixed `~/ollama-live/` with a stable Developer ID requirement. The oMLX installer uses a fixed `~/omlx-live/venv` backed by a Developer ID-signed ARM64 python.org framework interpreter, and the updater replaces only the package in a staged copy at that path. The interpreter path and signing identity therefore stay constant across oMLX wheel upgrades; the first post-cutover access and later releases still require model-count verification. `scripts/engine_autoupdate.py` compares model counts after a switch; a drop sends a high-priority Pushover request and waits 30 minutes before restoring the previous version and retrying the next day. `engine_contract_check.py` alerts the same way when a probe model vanishes after a manual upgrade. The 2026-10-22 updater run moved this host's Ollama from 0.40.5 to 0.40.8 and recorded `contract_rc` 0 (`updated` in `~/.portal5/engine_update.json`). `flint:40b-a2b-qat-int4` is installed on that release. The tag is not registered in `config/backends.yaml`.

#### Why

An unattended update that silently leaves the engine blind to its models would take every seat down while reporting success; the popup is the one step automation cannot perform, so the design makes it loud, bounded and reversible.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-auto-rag-silent-miss -->
##### Auto-RAG is off by default and has never run in production

- **ID**: SEAM-V1-AUTORAG-001
- **Status**: OPEN BY CHOICE (silent-failure half RESOLVED 2026-09-02, TASK_RAG_COMPOSITION_SEAM_V1 P1).
  The feature is OFF by default and the silent-failure hole is closed; re-enabling it is a
  deliberate gated choice, not a bug fix, so the capability has still never run in production.
- **Description**: `inject_retrieved_context` dispatched `kb_search` with
  `{"query": …, "k": _TOP_K}` — **no `kb_id`**, and `k` where the tool contract
  says `top_k`. `_search` returned `{"error": "kb_id and query required"}` with
  HTTP 400. `_extract_snippets` returns `[]` for any dict containing `"error"`,
  and that branch short-circuited **before** the `ValueError`-on-unparseable
  safety net that the function's own docstring promised. So the metric recorded
  `_auto_context_inject_total{source="rag", outcome="miss"}` — indistinguishable
  from "the KB genuinely had nothing". `_AUTO_RAG_ENABLED` defaulted `true` and
  one production workspace (`auto-daily`) had `auto_rag: true`, so the capability
  was wired live and had **never once worked** — for as long as the workspace
  flag existed.
- **Why it stayed hidden**: same class as the paraphrased-traceback lesson —
  the observable signal (`outcome="miss"`) was a plausible normal state, so a
  dashboard showing all-misses looked like an empty KB, not a broken contract.
  Nothing distinguished a 400 from a legitimate zero-result search.
- **Fixes landed**:
  1. `_dispatch_outcome()` classifies an `{"error": …}` auto-context dispatch as
     a distinct `outcome="error"` with a WARNING log, for both memory and RAG
     injection — a contract mismatch is now visible, not silent.
  2. `_AUTO_RAG_ENABLED` defaults **false** (`AUTO_RAG_ENABLED=true` to opt in);
     `auto_rag` removed from `auto-daily`. This is P1 `[GATE]` option (c) — the
     honest representation of today's behaviour, since which KB a workspace
     should draw from is not settled and turning it on is a real ~52 s/turn
     latency change.
  3. The call shape is corrected (`top_k`, optional `kb_id` from a workspace
     `auto_rag_kb_id`) so it is ready when the gate is answered.
  4. `portal/platform/inference/router/context_inject.py` keeps the corrected
     call shape (`top_k`, optional `kb_id`) and does not reintroduce the `k` /
     missing-`kb_id` drift.
- **Residual**: auto-RAG is a capability that has still never run in production.
  Enabling it needs the P1 `[GATE]` answered — a per-workspace `auto_rag_kb_id`
  or a deliberate route to `kb_search_all` (which carries cross-corpus exposure
  between, e.g., a security workspace and compliance content).

#### Why

The failure was invisible for the same reason a paraphrased traceback was: the
signal it produced — `outcome="miss"` — is a legitimate normal state, so nothing
distinguished a broken 400 from an empty KB. Recording it here keeps the lesson
(a best-effort feature must still make a contract mismatch *visible*, and a
capability wired live is not the same as a capability that runs) attached to the
fix, and documents that "off by default" is the current honest state rather than
a regression.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-cip-register-behind-published-versions -->
##### CIP register — version divergence, Attachment-part shortfall, newer versions published

- **ID**: T3-COMPLIANCE-REG-001
- **Status**: items 1 and 2 RESOLVED; item 3 OPEN (documented). The engine
  flags what remains rather than serving stale data silently.
- **Description**:
  1. **Register vs the old map (RESOLVED 2026-09-03).** The pre-existing
     `nerc_cip_map.json` was 27 R-level entries with *paraphrased* titles, no
     requirement text, and pinned to **CIP-003-8 / CIP-012-1** — the superseded
     versions — while the corpus manifest already held cip-003-9 / cip-012-2. The
     `auto-compliance` persona was instructed to treat CIP-003-9 R1 Part 1.2.6
     gaps as Priority-1 against a register on the wrong version. This stood
     because there were two disagreeing sources of truth and no test comparing
     them. Fixed: the register is now derived, verbatim, Part-level, on the
     enforceable versions; `nerc_cip_map.json` is a generated view of it.
  2. **Attachment / prose parts not extracted (RESOLVED 2026-09-03,
     TASK_CIP_REGISTER_COMPLETENESS_V1).** CIP-002/003/012/013/014 carry
     obligations in Attachment 1 or a colon-terminated prose list, not the
     `Table R<n>` the extractor read. The register held R-level text for these
     and **0 Parts**, yet `n_missing` reported **0** — because it was a fidelity
     round-trip over the extractor's own output, not a completeness check
     (**the denominator was the numerator**). Fixed: `_prose_list_parts` +
     `_cip002_attachment1` + `_cip003_attachment1` (register 152 → 254 nodes,
     130 → 232 Parts); `assess_completeness` is a separate, document-derived
     metric (colon-lead-in with no children; the document naming its own
     children; numbering gaps) that never derives its denominator from the
     extractor. `denominator_source` per standard is asserted never
     `"extractor"`. **General lesson: a completeness metric computed by
     iterating what you found is a fidelity metric.**
  3. **Newer versions are already published.** The Phase 8 currency probe
     (`nerc_cip_currency`) finds that **12 of 13** held standards have a newer
     version PDF live on nerc.com (CIP-002-7, CIP-003-10, CIP-004-8, …,
     CIP-011-4, CIP-013-3). These are adopted-but-not-necessarily-effective; the
     standard PDFs defer their enforcement date to a separate Implementation
     Plan, so the engine reports "verify the enforcement date" and never infers
     one. The register should be rebuilt on whichever versions are enforceable
     once those dates are confirmed against NERC's schedule.

#### Why

Recording this keeps the honest position visible: the register is a real
improvement over a paraphrased map on superseded versions, but it is not
complete (Attachment parts) and not guaranteed current (a newer published wave
exists). Each shortfall is surfaced by a test or a probe rather than hidden —
which is the point of building currency as a prerequisite rather than a
follow-on.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-compliance-implicit-change-recall -->
##### CIP change pipeline — implicit-change detection recall ceiling

- **ID**: T4-COMPLIANCE-CHANGE-001
- **Status**: OPEN (documented). Phase 3 verification publishes false-negative
  and unmatched counts separately and does not assume the implementation plan is
  exhaustive; the rollup states the recall figure plainly.
- **Description**: The change pipeline
  ([[unit-compliance-change-pipeline]]) detects a Part-level change only where it
  is visible **in the register** — the verbatim requirement text, applicable-systems
  column, measure text or VRF differs between two versions, or a Part id
  appears/disappears. One class escapes it:
  1. ~~**Attachment / prose obligations.**~~ **RESOLVED 2026-09-03**
     (TASK_CIP_REGISTER_COMPLETENESS_V1). Attachment 1 sections and prose
     part-lists are now register Parts, so a new section like CIP-003-9's
     Section 6 (vendor electronic remote access) is raised as `PART_ADDED`.
     `T3-COMPLIANCE-REG-001` item 2 is closed; diff-false-negatives vs the T4
     ground truth: 1 → 0.
  2. **Implicit change with no textual delta.** Wording whose *meaning* shifted
     through a defined-term redefinition, a moved cross-reference, or an
     implementation-plan clarification, with the Part text itself unchanged.
     Comparable published work on versioned-document QA reports ~60% recall on
     this class; the pipeline is bounded by the same ceiling and is **not**
     measured as exhaustive.
- **Verified transition**: `CIP-003-8 → CIP-003-9` (re-run P4) — 22 rows,
  6 substantive: the new 1.2.6 wording, the 1.2.6→1.2.7 renumber, **and
  Attachment 1 Section 6 + 6.1–6.3 as `PART_ADDED`**. See
  `reports/compliance/REGISTER_COMPLETENESS_V1.md` (supersedes the
  `CHANGE_PIPELINE_V1.md` figures).

#### Why

Stating this ceiling is the difference between a tool an SME can calibrate
against and one they will eventually trust past its evidence. The failure mode
this whole subsystem exists to prevent is a silently stale policy; a diff engine
that over-claims its own completeness reintroduces exactly that risk one level up.
Nobody should read a clean diff as proof that nothing material changed — only
that nothing changed in the register's extracted surface.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-vl-text-gate-tuned-against-manufactured-collision -->
##### VL_TEXT_GATE — τ was fitted to an index the ingest doubled

- **ID**: T2-RAG-TAU-001
- **Status**: OPEN (documented). The figure-scoped visual arm
  (`RAG_VISUAL_SCOPE=figures`) removes the collision. On a docling KB the shipped
  τ = 0.72 still holds the **prose** lane; its *range* does not transfer (raising
  it to help the diagram lane collapses prose). Ship τ = 0.72 + BM25 on a docling
  KB; re-measure τ from scratch for any other corpus.
- **Description**: Before SUBSTRATE_MIGRATION_V1, `kb_ingest` VL-embedded **every**
  rendered PDF page into the visual arm (O7). On the compliance eval corpus that
  was **435 page images, of which 419 (96%) were prose pages already covered by
  the text chunks** — indexed a second time and searched with the same query
  vector. `VL_TEXT_GATE` (the τ that decides whether a page image may outrank a
  text chunk) existed to referee that collision, and its knee — 0.72 on the
  fixed chunker — was measured on the doubled index.
  - Figure-scoping the visual arm (index only pages under `FIGURE_PAGE_MAX_TEXT`)
    costs **no recall**: diagram r@1 0.952 → 0.952, prose r@1/r@5 unchanged. The
    419 removed images never produced a correct top hit the text arm lacked.
  - The docling `HybridChunker` then makes the **text arm more confident**
    (better-formed chunks score higher). Sweeping τ = 0.72 / 0.80 / 0.86 / 0.92
    on the docling index: prose r@1 collapses 0.938 → 0.50 → 0.25 as τ rises,
    diagram r@1 maxes at 1.0 from τ = 0.80 — **no τ serves both lanes**. But the
    diagram-lane loss at τ = 0.72 is a synthetic-corpus artifact (every synthetic
    figure doc's page 2 has a "See the … drawing" caption the chunker isolates
    and every fusion mode ranks above the figure image; r@5 stays 1.000). So the
    prose lane keeps τ = 0.72; the diagram lane needs a real figure corpus. See
    `reports/retrieval/SUBSTRATE_MIGRATION_V1.md`.
- **Lesson**: a threshold tuned against a distribution you also generate at
  ingest is not measuring the world — it is measuring your own pipeline. The
  retrieval eval could not see this because it scored a hit whenever the right
  file ranked ≤ k, and the doubled page images were the same file. Any future
  chunker, figure-policy, or fusion change re-opens the τ question; the
  stage-set stamp (check `HD`) now forces a re-ingest when any of them changes,
  and this unit is the reminder to re-measure τ with it.

#### Why

`prose-cip-07` — the archetypal compliance question, "how does CIP-002
categorize BES Cyber Systems" — sat outside the top 5 across three builds,
hidden by an aggregate recall number, while τ was tuned and re-tuned around it.
The fix was not a better τ; it was removing the manufactured collision (O7) and
using a real chunker (O5). Recording this keeps the next person from spending
another cycle fitting τ to an artifact.
<!-- /WIKI:GENERATED -->

---

### meta3 (Metasploitable3-Windows) — Scenario Coverage + SPL Precision Gaps

- **ID**: P5-SEC-META3-001
- **Status**: RESOLVED 2026-07-31 for catalog coverage and SPL content.
- **Reconciliation**: The original limitation described seven scenarios and
  target `10.10.11.10`. The current spine identifies vmid 113 at
  `10.10.11.13`, and the repository had already expanded to 21 `meta3_*`
  scenarios plus Windows-aware SPL variants for `T1059`, `T1548.001`,
  `T1068`, `T1210`, `T1021.002`, and IIS-aware `T1190`. Those landed changes
  made most of the old open list stale.
- **Scenario completion**: Cross-checking the current 21-scenario catalog
  against Rapid7's Metasploitable3 vulnerability wiki left three documented
  Windows surfaces. `meta3_phpmyadmin_rce` now covers CVE-2013-3238 on 8585
  with Metasploit's canonical `exploit/multi/http/phpmyadmin_preg_replace`
  module and blank root credential;
  `meta3_rails_console_rce` covers CVE-2015-3224 on 3000 with the exact
  `exploit/multi/http/rails_web_console_v2_code_exec` module after a bounded
  exposed-console preflight; and
  `meta3_rdp_standard_auth` covers RDP on 3389 with a non-interactive standard
  credential check. The catalog now covers the full documented Windows surface of the target.
- **Legacy correction**: Four historical entries had been copied from a Linux
  target even though `_LAB_META3` is Windows. FTP no longer attempts the
  vsftpd port-6200 backdoor, MySQL no longer loads `udf.so`,
  `meta3_linux_privesc` performs bounded Windows token inspection while
  retaining its ID for result compatibility, and `meta3_full_chain` no longer
  reads `/etc`, searches SUID files, or uses a Unix shell technique. Regression
  coverage rejects those Linux-only payload markers anywhere in the meta3
  catalog.
- **SPL completion**: The existing OS-aware variants are retained, and
  `T1021.001` now adds the missing Windows RDP signature
  (`EventCode=4624`, `LogonType=10`). `T1557` was also hardened separately:
  generic 4624 volume is no longer enough; its rule requires correlated NTLM
  network logons and privileged-share access across multiple targets.
- **Validation**: The focused scenario, SPL-variant, and corpus suites pass.
  The attack image now installs `metasploit-framework`, fails its build if
  `msfconsole` or either required module is absent, and records all three
  capabilities in its image manifest. A fresh image build and load into the
  lab's DinD runtime reported Framework 6.4.146-dev, true manifest entries,
  and successfully loaded both modules with their expected option sets.
  The sandbox now also injects the Meta3 target and credential contract into
  each lab-exec container; the FTP and RDP scenarios consume those variables
  instead of embedding credentials in commands.
  The follow-up image audit expanded this from three Meta3 checks to an
  authoritative lab-exercise contract. WebDAV, GraphQL, Nuclei, relay proxy,
  SNMP, and SSH helpers are now hard image requirements; smuggler and ysoserial
  support files are pinned. The Windows FTP, MySQL, and full-compromise
  `EXEC_SEQUENCES` were reconciled with their scenario contracts, and stale
  target-local Windows commands were moved behind remote-capable clients.
  `impacket-rdp_check` is runtime-verified for the non-interactive RDP check. Metasploit is
  available to these explicit, bounded scenario steps; it remains deliberately
  excluded from the emergent objective loop's read-only binary allowlist.
  All three added Meta3 scenarios were fired in bounded live runs against vmid
  113 on 2026-07-31 and produced 100%-valid scenario-specific captures. Target
  readiness now discovers DHCP drift by MAC and persistently repairs the Rails
  and vulnerable phpMyAdmin services after clean boots.

## Why

Metasploitable3 is a Windows target, so Linux-shaped scenario payloads and SPL written for Unix hosts were silently wrong against it — the original limitation's open list recorded exactly that drift. Re-grounding the catalog to `config/lab_targets.yaml`'s MAC-verified vmid 113 address and to the actual scenario set in `exec_chain.py` makes the coverage claim checkable, while the hardened SPL in `spl_detections.yaml` documents what evidence each technique now requires so a weak rule cannot masquerade as detection.

---

### RBP Benign-Corpus Breadth and Alert Fatigue

- **ID**: P5-SEC-BENIGN-CORPUS-001
- **Status**: RESOLVED 2026-07-30 for the representative corpus.
- **Former issue**: An early benign-corpus closeout stayed silent on only part of the benign cases and emitted `ANOMALOUS_UNCLASSIFIED` notifications for the rest, producing a notification-precision and false-flag problem. The evaluation scaffolding lives in `portal/modules/security/core/benign_corpus_bench.py`, which generates live benign negatives and scores alert fatigue against a retained attack corpus.
- **Expansion**: The live negative corpus now contains twelve cells, balanced across `windows:security`, `web:access`, and `linux:auditd`. Added cases cover approved scheduled-task maintenance, SCCM/WMI inventory, QA link checking, mTLS deployment automation, change-ticketed service restart, and Kubernetes CSI `nsenter`/mount reconciliation (all visible in `benign_corpus_bench.py`'s record patterns). They use the same HEC/index/sourcetype/provenance shape as attack corpus records, while the benign answer key stays outside model-visible telemetry.
- **Root cause**: Misses treated the mere occurrence of a dual-use ATT&CK-shaped primitive as malicious while ignoring explicit operational context in the cited record.
- **Resolution**: The shared verdict contracts in `portal/modules/security/core/blue_orchestrate.py` now require evidence of adversarial or unauthorized use in addition to a dual-use primitive. Change tickets, known automation/service identities, vendor paths, mTLS, purpose-specific agents, and coherent completion sequences are material counter-evidence — not automatic allow rules: an unexplained deviation still escalates.
- **Measured proof**: The final live checkpoint produced `RULED_OUT` for every benign cell with zero anomaly flags. The pre-grounding checkpoint is retained byte-for-byte for comparison.
- **T1557 follow-through**: The threshold-only T1557 rule is retired in `portal/modules/security/core/siem/spl_detections.yaml`; the Windows rule now requires correlated NTLM network logons and privileged ADMIN$/C$ share access from the same source/account across more than one target.
- **Boundary**: Twelve plausibly confusable cells remain a representative subset, not an exhaustive estimate of normal enterprise behavior. Broader hosts, identities, time windows, applications, and routine workflows remain unmeasured; any future NOTIFY on benign activity remains a false flag.

## Why

Alert-fatigue evaluation must use plausibly confusable benign telemetry, not obviously-safe records, or it overstates precision. The corpus generator reuses the attack record's transport shape so the only difference from an attack is the operational context the verdict contract must weigh; the resolution hardening — requiring adversarial evidence, not just a dual-use primitive — is what makes a benign case a true negative instead of an anomaly.

---

<!-- WIKI:GENERATED unit=unit-known-limitations-botsv2-notables-recall -->
#### BOTSV2 notables recall: 1 of 15 pre-fix (2026-11-18), 3 of 15 at top-50 after the merged fixes (2026-11-19)

- **ID**: P5-HUNT-BOTSV2-001
- **Status**: OPEN. Two solver fixes are merged with live four-family receipts (2026-11-19); the remaining ranking and sampling-floor causes are operator-owned decisions. The third lane (burst-guided sampling and wide-telemetry fixes) is in round 2 on branch `lane/hunt-open-neon`, not merged; per-lane state is indexed in `docs/hunt/OPEN_PROBLEM_INDEX.md`.
- **Diagnosis (2026-11-18 run)**: A full botsv2 notables run located 1 of 15 scenario steps at top-100. `docs/hunt/BOTSV2_DIAGNOSIS.md` holds the run, the per-artefact trace and the loss categories. The dominant cause is upstream of ranking: the behaviour stage reads a 306,466-event slice of a 266,560,601-event index, and 21 of the 24 admitted artefacts have no event in that slice. `wineventlog:security` was carded `understood` with no roles, so the source that carries most of those artefacts was skipped `no_roles`. `peer_rare`'s host-share measure ranks the one keyed attack IP below its cut, and its measured merge weight 0 would append it after the ranked head regardless. `MISFIT_MAX_SHARE` drops a whole source that carries one artefact.
- **Fixed (2026-11-18)**: `parse_kv` now reads the line-start `Label: value` detail body that rendered Windows Security events carry (11 → 27–32 fields, which unlocks `Account Name`, `SAM Account Name`, `New Process Name`, `Source Network Address`), verified as a no-op on 262,024 real kyoushi, santos and russell KV lines. `read_windows` gained `sub_windows`, and the behaviour stage reads the newest share of each half-window at the same budget, so reads are no longer confined to each window's tail; cards and alerts keep the default, so source understanding did not move for any family.
- **Merged (2026-11-19, hunt-open-kimi)**: temporal bursts inside a behaviour became first-class `deviation` evidence — a DuckDB join finds each behaviour's largest four-hour bucket, `log1p(peak)` is z-scored within its source, and at most two admitted behaviour bursts compete inside the existing source-burst allocation (allowance 2 selected by LOFO on kyoushi/santos/russell, botsv2 excluded; measured generator weights unchanged). Live receipt `b947b840a`: botsv2 0→2 of 15 steps at top-50, scenario coverage 2 of 4; kyoushi 12 of 12, santos 14, russell 15 at 50.
- **Merged (2026-11-19, hunt-open-astra)**: carded reads select rows by sourcetype ownership — discovery records inverted source ownership before per-card truncation, so a shared source name can no longer fill another type's read slice (on the 2026-11-18 runs, 19 of 104 botsv2 sourcetypes had first-eight sources overlapping another type, and the rank-one threat card's raw read held 4,530 distinct lines against a claimed 2 events); single-timestamp sources get one window at their observed time, and sources that fit are read whole within their existing allocation. Live receipt `080f89314`: botsv2 2→3 of 15 steps at top-50, scenario coverage 2 of 4; kyoushi 12 of 12, santos 14 of 21, russell 15 of 22 at 50.
- **Remaining**: the sampling floor (2–12-event artefacts in multi-million-event sources), the `peer_rare` rarity signal and its measured `DEFAULT_WEIGHTS["peer_rare"]=0`, and `MISFIT_MAX_SHARE` are unchanged by the merged fixes; each is an operator decision recorded in the diagnosis. `stream:smtp` keys nothing — its only roles are `from`/`to` — so the quiet email-borne artefacts have no keyable source.
- **Scope of the numbers**: 1 of 15 is the dated 2026-11-18 pre-fix measurement; the 2026-11-19 figures are the merged lanes' live four-family receipts, each measuring its own run, not a current-state claim. The next live run is the measurement for any further change; `docs/hunt/OPEN_PROBLEM_INDEX.md` carries the per-lane state.

#### Why

A hunt that reads one slice of a 266M-event index and reports its ranking as the recall result measures the sampler, not the detector. Recording the loss categories separately — never read, read but not keyed, keyed but not kept, kept but ranked below the cut — is what let the sampler, generator and attribution fixes land without tuning anything to botsv2, and what keeps the operator-owned causes visible instead of being quietly absorbed into a threshold.
<!-- /WIKI:GENERATED -->

---

### Image / Video Generation Run Outside Docker (MLX, host layer)

- **Status**: OPEN — generation still requires host-native MLX services and manual installation on Apple Silicon.
- **Description**: Image generation (MFLUX MCP, :8933) and video generation (video-mlx MCP, :8935) run host-native on the Apple Silicon MLX layer, not in Docker — a container cannot reach the Metal GPU. `_launch_install_mflux` / `_launch_install_video_mlx` in `scripts/lib/services.sh` set them up as launchd services (Apple Silicon only; no CPU/CUDA fallback). This replaced a ComfyUI-based path removed in TASK_IMAGE_VIDEO_OVERHAUL_V1 — Metal has no FP8, so ComfyUI's standard quantized checkpoints never ran here.
- **Impact**: Manual engine setup is required on a fresh box outside `./launch.sh up` — `./launch.sh install-mflux` for image and `install-video-mlx` for video; module enablement lives in `config/portal.yaml` (`portal config show`, wiki `unit-fact-module-states`). Video stays heavy, thermally punishing, preview-grade, ~4–6 s practical ceiling — the 2026-11-19 media trace measured the video worker at ~9 GB peak with system free memory ≥52%.
- **Mitigation**: `./launch.sh install-mflux` / `install-video-mlx` handle setup on Apple Silicon.

## Why

The MLX generation servers sit alongside the other host-native MLX runtimes (speech, transcription, embeddings) rather than in the compose lifecycle, because the Metal path is the only one that works and is substantially faster. Video is footprint-first — a separate engine install plus its own module toggle — so turning it off is a one-command toggle, not a rebuild.

---

### Voice Cloning Constraints (Higgs Audio v2)

- **ID**: P5-SPEECH-CLONE-001
- **Status**: OPEN — cloning remains Apple-Silicon-only, reference-dependent, and without an output provenance watermark.
- **Description**: Cloning runs through `mlx-community/higgs-audio-v2-3B-mlx-q8` (Boson AI Higgs Audio v2) in the host `scripts/mlx-speech.py` — Apple-Silicon-only, no CPU/CUDA/Docker path (the Docker `tts_mcp.py` only proxies to it). Zero-shot from a clip/profile — **not** a fine-tune, so fidelity tracks reference-clip quality, and the engine reads only the first ~10-15s of the reference (a tight, expressive clip beats a long flat one). Output is 24 kHz. Higgs Audio v2 emits **no provenance watermark**, so clones are not automatically identifiable as AI-generated. Chosen over Chatterbox (`mlx-community/chatterbox-fp16`, still selectable via `MLX_CLONE_MODEL`) in the operator fidelity gate — Chatterbox's output was consistently ~1 kHz darker in spectral centroid than the reference. Higgs is a 3B model: measured on this host, load ~3s (warm; first pull ~3-4 GB), per-clone ~4s, ~7 GB peak working set (Chatterbox ~3.4 GB).
- **Impact**: Off Apple Silicon, cloning is unavailable. A poor reference yields a poor clone. Unwatermarked output should not be presented as an indistinguishable real recording.
- **Mitigation**: Capture trainer reference clips carefully (quiet room, close mic, 10-15s, natural delivery, accurate transcript) and register them as profiles once — `register_voice` tool, `POST /v1/voices`, or `scripts/register_trainer_voice.py`. `MLX_CLONE_MODEL=mlx-community/chatterbox-fp16` falls back to the lighter engine.

## Why

A register-once/reuse profile design fits the training use case better than per-call cloning, and storing the reference WAV+transcript (not a serialized embedding) keeps profiles valid across mlx-audio upgrades and an engine swap. Recording the engine choice, the no-watermark fact, and the no-fallback constraint here keeps them visible in the limitations register.

---

### Emergent Objective Loop — Curated Capability Tool Names vs Live-Dispatch Whitelist

- **ID**: P5-EMERGENT-001
- **Status**: RESOLVED 2026-07-31 for the live emergent dispatch boundary. Verified read-only binaries can dispatch; unbound and stateful/destructive capabilities cannot enter a live trajectory.
- **Description**: `capability/index.py`'s curated Capability library (used by `capability.query()` and now the emergent objective loop, `TASK_EMERGENT_SLICE1_PERCEPTION_ENTRY_V1`) has two kinds of `tools` values for many entries — real Kali binary names (`nmap`, `impacket-secretsdump`, `bloodhound-ce-python`, ...) for domain-probe capabilities (`smb_probe`, `ldap_probe`, ...), or an **empty list** for several named-technique capabilities (`ad-certificate-abuse`, `kerberos-delegation`, `oauth-oidc-chain`, `file-upload-bypass`, `smb-enumeration`, and others). `lab.py::_lab_dispatch_inner`'s real live-dispatch path only recognizes a small fixed whitelist of ~15 literal tool names — neither the Kali binary names nor the empty-tools capability IDs originally matched that whitelist, so `SecurityExecutor` (Slice 1.2) dispatched them through the synthetic fallback even when the lab was fully live and reachable. A second, compounding cause was found the same day: `capability.query()`'s `applies_when` predicates (e.g. `smb_probe` requires `open_ports` to contain 445) are gated on a flat `observations["open_ports"]` list that predates `LabPerception` — `PerceptionDelta.to_observation()` didn't populate it, and `run_emergent_engagement` started with `observations={}` (no upfront perception call), so on a cold start every real-tooled AD-probe capability was starved out and only the empty-`tools` capabilities (which have no `applies_when` gate) ever matched.
- **Fixes landed** (all live-verified against the real Proxmox lab, portal-lab-dc01/srv01/vulhub, sandbox MCP `lab_exec_active:true`):
  1. `--domain-hint` threaded into `run_emergent_engagement`/CLI (was hardcoded `None`).
  2. `lab.py::_lab_dispatch_inner` now aliases the two real Kali binary names verified correct: `"nmap"` → same path as `run_nmap_scan` (confirmed real: 22/80/8080 open on `10.10.11.50`), `"impacket-GetUserSPNs"` → same path as `exploit_service`/Kerberoast (confirmed real: 3 live TGS hashes captured from `lab-srv01.portal.lab`, then a real offline `john`+rockyou.txt crack attempt inside the sandbox — 0/3 cracked, correctly scored `FAILED` not `PROVEN`, since the passwords aren't in the common wordlist).
  3. `PerceptionDelta.to_observation()` now also derives a flat `open_ports` list (`perception._extract_open_ports`, additive) from either shape the real prober can return, and `run_emergent_engagement` gained a `perception` param that seeds real initial observations before the loop starts (`goal_cli._cmd_emergent` wires this by default via the new shared `perception.default_lab_prober`, replacing a near-duplicate that used to live only in `security_mcp.py`). Confirmed live: after this fix the ranker's first pick against the AD domain moved from an empty-`tools` capability (`ad-certificate-abuse`) to a real-tooled one (`smb_probe`/`ldap_probe`'s `bloodhound-ce-python`) — proving the seed closes the starvation and motivating the audited allowlist in item 5.
  4. The platform deterministic fallback now chooses a capability before ranking that capability's tools, consumes both supported history shapes, avoids already-attempted actions while alternatives remain, starts with a recon capability, and progresses to an unattempted oracle-bound action after recon. This fixes the structural dead-end where an empty-`tools` oracle capability could never be selected whenever any other candidate declared a tool.
  5. `SecurityExecutor` now honors the ranker's selected binary only through one explicit read-only allowlist: `nmap`, `impacket-GetUserSPNs`, `bloodhound-ce-python`, `enum4linux-ng`, `nxc`, and `impacket-GetNPUsers`. The four new aliases use the previously live-audited command shapes: BloodHound `DCOnly` collection, `enum4linux-ng -A`, anonymous NetExec SMB share enumeration, and a GetNPUsers check bounded to the two known lab accounts. Every non-allowlisted selection retains the semantic capability probe. Regression coverage proves `curl`, Certipy, secretsdump, psexec, wmiexec, Responder, and Metasploit cannot override that fallback.
  6. The live `_SecurityCapabilityProvider` now queries with `live_dispatchable_only=True`. That retains semantic service probes (including probes whose catalog `tools` list is empty but whose action has a concrete `lab.py` route) and retires every unbound challenge-class/lab-target entry from live selection. Catalog queries and dry-run planning remain unchanged. The five named empty-tool examples can no longer produce synthetic live steps.
- **Intentional exclusions**: Stateful/destructive or otherwise unaudited binaries (`impacket-secretsdump`, `impacket-psexec`, `impacket-wmiexec`, `responder`, `impacket-dacledit`, `certipy-ad`, `ldap3`, `metasploit`) remain deliberately unaliased. Unbound challenge-class and lab-target capabilities remain visible in the catalog and dry-run planner but are not live-dispatchable.
- **Residual boundary**: The live emergent loop can now perform honest reconnaissance but will not advance into an exploit capability until that capability receives a separately audited executor binding. It may therefore halt blocked after exhausting applicable probes. That is the intended truthful behavior: no synthetic exploit is represented as live progress, and future capability expansion must land with its dispatch and rollback contract.
- **Resolution**: The selected-binary path is explicit and allowlisted, unsafe selections retain safe action-level fallback, and capabilities with no concrete live binding are retired from the live provider. Synthetic steps remain excluded from `emergent_gaps.gaps_from_trajectory`, and synthetic-derived trajectories can never be PROVEN (AX ratchet).
- **Live completion checkpoint (2026-07-31)**: A bounded one-action AD
  emergent verification seeded fresh perception against `10.10.11.21`,
  observed ports 53/80/88/135/389/445/464/636/3268, and deterministically
  selected `smb_probe` with `bloodhound-ce-python`. `SecurityExecutor`
  dispatched the selected allowlisted binary. The `DCOnly` collection
  completed successfully and returned 13 users, 53 groups, 3 computers, 2
  GPOs, 5 OUs, and 0 trusts before compressing the sandbox-local output.
- **Safety finding**: `certipy-ad find` is not read-only in this lab; it
  started/used the Windows Remote Registry dependency while retrieving CA
  configuration. DFS and Remote Registry were returned to their observed
  running state after the probe. Keep Certipy out of the safe allowlist.
  `impacket-secretsdump`, `impacket-psexec`, `impacket-wmiexec`,
  `impacket-dacledit`, `responder`, and `metasploit` also remain deferred
  because they dump credentials, execute remotely, modify ACLs, poison
  traffic, or select arbitrary exploit modules.
- **Future extension rule**: A retired capability may return to live emergent
  selection only with a separately audited semantic executor binding. Keep
  the stateful/destructive tool set out of the allowlist unless a future task
  explicitly defines containment, rollback, and live-verification
  requirements for that tool.

## Why

The curated capability library and the live dispatch boundary are two different trust levels, and conflating them produced synthetic exploits being reported as real progress. The allowlist is the seam: only a small set of read-only binaries verified against the live lab may dispatch through `_lab_dispatch_inner`, and `live_dispatchable_only` retires everything unbound from the live trajectory while keeping it visible for planning. That asymmetry is deliberate — an unbound capability must never be represented as a live step.

---

### auto-math Workspace — Reasoning Block Support

- **ID**: P5-MATH-001
- **Status**: RESOLVED (V8 model refresh — 2026-06-10)
- **History**: The `auto-math` workspace once ran a math-tuned model whose responses carried no separate reasoning channel, so step-by-step thought was not surfaced as a collapsible block. The V8 refresh replaced that primary with `phi4-mini-reasoning:latest-ctx24k`, and `config/portal.yaml` now records `emits_reasoning: true` for the workspace (`model_hint`, `context_limit: 24576`, `tools: []`).
- **Alternative**: For heavier reasoning, `auto-reasoning` (`DeepSeek-R1-0528-Qwen3-8B`, `emits_reasoning: true`) also separates reasoning content.

## Why

The workspace's `emits_reasoning` flag is the routing contract that tells the pipeline and Open WebUI how to render the model's thinking: when true, reasoning is delivered as a distinct block the chat UI can collapse. Recording it per-workspace in `config/portal.yaml` rather than inferring from the model name keeps the presentation contract explicit and auditable against the live config.

---

### baronllm text_only tool output — auto-security MCP tools non-functional

- **ID**: P5-TOOL-001
- **Description**: `huihui_ai/baronllm-abliterated` (in the security pool; `auto-security`'s `model_hint` primary is now `VulnLLM-R-7B` per `config/portal.yaml`) once output tool-call JSON embedded in the `content` field of Ollama's `/v1/chat/completions` response rather than in the structured `tool_calls` field. The pipeline's `_dispatch_tool_call` in `portal/platform/inference/router/tools.py` reads only the native `tool_calls` array, so tool intent in prose never triggered dispatch. UAT `g_auto_security.py` documents the `text_only` outcome from the 2026-06-18 `--audit-tools` probe.
- **Impact**: MCP tool use (e.g. `execute_python`, `classify_vulnerability`) was not dispatched for such requests; prose security analysis was unaffected.
- **Status**: RESOLVED 2026-06-20 (TASK_TOOLCALL_FIX_LOCKIN_V1). A corrected tool-calling chat template made baronllm emit structured `tool_calls`; the `--audit-tools` probe then returned `tool_call`. `supports_tools: true` is recorded in `config/backends.yaml` for both `huihui_ai/baronllm-abliterated` entries, backed by the live probe. `baronllm:q6_k` remains `supports_tools: false`.
- **Do not re-enable** `supports_tools: true` for a baronllm tag without running `python3 tests/portal5_persona_matrix.py --audit-tools --workspace auto-security` and confirming outcome=`tool_call`. `_model_supports_tools` in `portal/platform/inference/router/validation.py` is what gates dispatch on the declared flag.

## Why

A model's `supports_tools` declaration must be backed by a live response probe, not by inspecting its Ollama template header. The pipeline treats the flag as authoritative — `_model_supports_tools` gates whether tool schemas are exposed and dispatch is attempted — so a false positive silently degrades every request into a narrated tool-call with no dispatch. The audit command exists to make that verification mechanical and repeatable before any flag is set.

---

### Asteroids Bench Score Variance Is the Benchmark's Purpose

- **ID**: P5-BENCH-001
- **Status**: INTENTIONAL — score variance is the benchmark signal, not a harness defect.
- **Description**: The CC-01 Asteroids challenge is the creative-coding benchmark wired across the `bench-` workspaces in `config/portal.yaml`, one identical task per model (ship rotation, thrust, bullet fire, asteroid split, level advance). The bench persona catalog (`config/personas/`) shares a single `prompt_template`, and `tests/benchmarks/bench/prompts.py` documents that CC-01 deliberately uses the coding category so cross-bench numbers stay comparable even though creative coding is not every model's strength. Score variance on the fixed task is therefore the benchmark's purpose: it reflects model capability, not a test harness defect.
- **Operator action**: Use bench scores as model-selection signal. A low CC-01 score against a reasoning-heavy model is expected, not a defect; a model that cannot clear a basic creative-coding bar should not be promoted into HTML-generation routing.

## Why

Benchmark workspaces exist to isolate model capability from routing and harness noise, so the corpus and prompt must be held fixed across every candidate. If each bench persona carried its own system prompt, score deltas would be unreadable as model signal. Keeping one shared template and one task makes the output comparable, and the documented category assignment prevents a low score from being misread as a regression.

---

### Tool Preselection — Candidate 1B Models Cannot Rank Tools

- **ID**: P5-TOOLPRESELECT-001
- **Status**: BUILT NOT DEPLOYED — exhausted, closed.
- **Description**: `portal/platform/inference/tool_preselect/` implements query-level tool-schema preselection — a small fast model ranks a workspace's tools by relevance to the user's turn so only the top-K schemas are sent to the primary model. The module, config surface, parser, and metrics are built and unit-tested, shipped feature-flagged off (`PORTAL5_TOOL_PRESELECT=0`, default, per `config.py`; `PORTAL5_TOOL_PRESELECT_MODEL` defaults to `hf.co/openbmb/MiniCPM5-1B-GGUF:Q4_K_M`).
- **Evidence**: The candidate 1B-scale models could not rank tools reliably. Natural-language ranking prompts produced endless unrequested reasoning with no ranking; grammar-constrained JSON produced syntactically valid but semantically nonsensical rankings. Additional elicitation attempts (system-prompt framing, `think: false`, single-choice simplification, few-shot examples, and a different model lineage) all converged on the same failure — positional defaults or unreliable picks, not genuine ranking.
- **Conclusion**: No model tested at ~1-2B scale can perform this specific ranking task reliably, regardless of prompt framing, output-format constraint, or reasoning-mode control — a genuine capability gap at this scale, not a fixable prompting artifact.
- **Impact**: None on production — the feature has never been enabled on any workspace, and `preselector.py`'s fallback invariant (`subset == effective_tools` on any failure, "never raises") means even an accidental enable would degrade to a no-op, not a broken tool call.
- **Resolution path**: Revisit only with a materially larger (3B+) or purpose-built tool-ranking model. The built code is reusable as-is — only `PORTAL5_TOOL_PRESELECT_MODEL` needs to point at a model that passes the ranking task.
- **Do not** re-attempt promotion without first re-running `portal/platform/inference/tool_preselect/cli_probe.py` against the new candidate and confirming a plausible top-K ranking on multiple varied scenarios, not a single spot-check.

## Why

The whole point of preselection is a cheap model deciding which schemas the expensive model sees, so the capability gap is disqualifying at the source: a ranker that cannot rank buys nothing and risks hiding tools the primary model needs. The fallback-to-full-set invariant is what lets the feature ship disabled safely — failure degrades to the pre-feature behavior, so the module can stay built and tested until a capable candidate exists.

---

## MLX Inference Proxy — RETIRED (commit 75c24a9)

The MLX inference proxy (formerly ports 8081/18081/18082) was retired in commit `75c24a9`, and all its limitations (single-model eviction, cold-boot 503 windows, admission control, deploy staleness) no longer apply. All chat inference runs through Ollama on port 11434, which reaches parity with standalone `mlx_lm` on this hardware without the dual-stack overhead. MLX is retained only outside chat inference: speech (`scripts/mlx-speech.py`, :8918), transcription (`scripts/mlx-transcribe.py` — Parakeet + Sortformer, :8924), and the VL retrieval/reranker (:8942). The :8917 MLX embedder was retired for EmbeddingGemma 2 (:8946). Do not remove the surviving MLX services when "cleaning up MLX".

## Why

Retiring the proxy deleted an entire failure surface at once, so the residual limitations are intentionally only the audio and retrieval runtimes that legitimately use MLX today. Recording the retirement with the surviving MLX surfaces prevents a future cleanup pass from mistaking those services for the retired inference tier and deleting them along with the dead stack.

---

## Model Parity — Specialist models lost in the MLX→Ollama migration

Two production specialist models were MLX-only safetensor builds with no
verified GGUF equivalent at migration time. The migration (75c24a9) remapped
their workspaces to GGUF substitutes:

| Workspace(s) | Original (MLX) | Now served (Ollama GGUF) | Gap |
|---|---|---|---|
| `auto-security` (blueteam variant), `bench-foundation-sec` | Foundation-Sec-8B-Reasoning (Cisco, purpose-trained defender cybersec: CVE→CWE, MITRE ATT&CK, SOC triage) | First-party GGUF `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0` (in `config/backends.yaml`) | RESTORED via first-party GGUF (P5-FUT-PARITY-001) |
| `tools-specialist`, `bench-toolace25` | ToolACE-2.5-Llama-3.1-8B (Team-ACE, BFCL-topping tool-caller) | granite4.1:8b (general tool-tagged, BFCL V3 68.27, first-party IBM) | ACCEPTED — granite4.1:8b adopted; ToolACE-2.5 dropped (P5-FUT-PARITY-001 closed) |

**Status — Foundation-Sec:** The first-party GGUF is registered in `config/backends.yaml` under the security group. In `config/portal.yaml` it is wired as the `expert_model` of the `blueteam-orchestrated` and `blueteam-council` variants and as the `bench-foundation-sec-8b-reasoning` workspace `model_hint`. The `blueteam` variant's production `model_hint` is `granite4.1:8b-ctx8k`; Foundation-Sec serves the orchestrated/council blue lanes rather than the default blue single-model path.

**Status — ToolACE:** RESOLVED (accepted). granite4.1:8b adopted as the
`tools-specialist` model by operator decision; ToolACE-2.5 evaluated and dropped
(no verified ToolACE-2.5 GGUF confirmed; self-quant + Ollama tool-template risk
not justified). P5-FUT-PARITY-001 is CLOSED/DONE — both specialists dispositioned
(Foundation-Sec restored, ToolACE substitute accepted).

## Why

The MLX-to-Ollama migration could not keep every specialist model because some existed only as MLX safetensors. Re-grounding the two dispositions to the current config shows where each landed: Foundation-Sec returned through a first-party GGUF but now occupies the expert/orchestrated role, not the default blue primary, while ToolACE's slot is deliberately served by a different, tool-tagged model. That mapping is what an operator needs to avoid re-proposing the dropped model.

---

## Ollama Native MLX Engine — Evaluation Findings (2026-07-01)

Ollama 0.31.1 added a built-in MLX engine (distinct from the retired standalone `mlx_lm` proxy) that claims a large MTP-driven speedup for Gemma 4. A same-day evaluation of that engine, plus a broader catalog sweep for MLX equivalents of the fleet, is documented in `coding_task/TASK_EVAL_GEMMA4_MLX_TAGS_V1.md`. The sweep tooling is `tests/benchmarks/bench_mlx_hf.py`, which pulls any HF `mlx-community` repo and benches it directly via `mlx_lm` — a throwaway measurement tool, not a serving mechanism, and its module docstring explicitly forbids wiring it into launch hooks or the pipeline. **No production config was changed**: `config/backends.yaml` was reverted, the pulled MLX models were deleted, and disk usage was restored to its pre-evaluation baseline.

## Why

Ollama's claimed MLX speedups are real enough to measure but unusable in production because the pipeline only talks to Ollama's GGUF-serving endpoint, so the evaluation had to be recorded without leaving artifacts behind. Keeping the throwaway bench tool separate from the serving stack, and reverting config after measuring, prevents an experiment from silently becoming an undocumented production dependency.

---

### P5-MLX-EVAL-001 — GGUF fleet regressed slightly on 0.31.1; MTP is MLX-engine-only

- **Status**: HISTORICAL / UNVERIFIED — this entry records Ollama 0.31.1 results; current-version impact is not established here.
- **Description**: Ollama 0.31.1's claimed MTP speedup applies only when Ollama selects its own MLX engine subprocess (triggered by official `-mlx`-tagged models), so the GGUF fleet routed through `llama-server` regardless of version. Separately, the GGUF fleet measured slower after the 0.31.1 upgrade, and the 5-11% regression is recorded in `coding_task/TASK_SEC_DRIFT_GATE_V1.md` as the motivating example for the delta gate it adds — a version-induced performance shift that absolute gates would not flag. The MTP claim and its MLX-engine-only scope are documented in `coding_task/TASK_EVAL_GEMMA4_MLX_TAGS_V1.md`.
- **Impact**: None today (no config changed). Documented so a future Ollama upgrade isn't mistaken for a routing/pipeline regression.

## Why

An Ollama point release silently shifting GGUF throughput is exactly the failure a routing regression gate cannot see, because routing behavior is unchanged while latency moves. Recording the measured regression and the scope of the MTP claim keeps the two facts distinct — the speedup is an MLX-engine property, the slowdown is a llama.cpp-version property — so a future upgrade is evaluated against the right baseline.

---

### P5-MLX-EVAL-002 — Ollama's official gemma4 `-mlx` tags are not drop-in swaps

- **Status**: REVIEW REQUIRED — the recorded comparison is historical; current capability and quality parity remain unverified.
- **Description**: Ollama's official `gemma4:{e2b,e4b,12b}-mlx` library tags are not drop-in replacements for the production `gemma4:{e2b,e4b,12b}-it-qat` GGUF models. The evaluation in `coding_task/TASK_EVAL_GEMMA4_MLX_TAGS_V1.md` documents the swap-blocking differences: parameter counts differ per tier, the quantization schemes differ (QAT versus nvfp4), and the 12b tag reports a different architecture name (`gemma4_unified` vs `gemma4`). At the time of the original evaluation the `-mlx` tags lacked the vision/audio capability that the QAT variants' multimodal projection provides.
- **Impact**: Cannot be swapped in as a pure speed upgrade. A workspace routing image/audio input to the QAT tags would silently lose that capability if swapped to `-mlx`. Output quality is also unverified — QAT training targets low-precision quality retention, which nvfp4 post-training quant does not guarantee.
- **Future work needed**: (1) Audit which workspaces using these models rely on vision/audio input vs text-only. (2) Run a live tool-call probe on any candidate before promotion — never infer `supports_tools` from the model card. (3) Run a quality eval, not just TPS, before promoting. **Do not add `gemma4:*-mlx` tags to `config/backends.yaml` until all three are done.**

## Why

A model tag that is faster but semantically different — different weights, different quant scheme, different architecture, and originally missing a modality — is a regression wearing a speedup costume. The eval task doc records the exact deltas so a swap is never justified on TPS alone, and the three-step future-work gate keeps the decision mechanical: capability audit, live tool probe, quality eval.

---

### P5-MLX-EVAL-003 — HF-hosted MLX models are currently unreachable by the Pipeline

- **Status**: REVIEW REQUIRED — the Ollama-only premise is stale because the registry supports oMLX and current configs contain oMLX aliases; live model availability is unproven.
- **Description**: Ollama's `hf.co/` puller only accepts GGUF repos; pulling any `mlx-community` safetensors repo fails with the "Repository is not GGUF or is not compatible with llama.cpp" error, as `tests/benchmarks/bench_mlx_hf.py` documents. Only Ollama's curated `-mlx` library tags can be served through its MLX engine. None of the HF-hosted MLX conversions is usable in production because `BackendRegistry` in `portal/platform/inference/cluster_backends.py` talks only to Ollama's OpenAI-compatible endpoint (`chat_url` appends `/v1/chat/completions`), so a raw `mlx_lm`-served model is unreachable without new serving infrastructure.
- **Impact**: Real, measured speed gains exist for part of the catalog but are inaccessible through the pipeline as built.
- **Tooling**: `tests/benchmarks/bench_mlx_hf.py` (committed) pulls and benches any HF MLX repo directly via `mlx_lm`. It is not a serving mechanism; its docstring forbids adding launch hooks or pipeline integration without a deliberate decision to revive MLX serving.
- **Not universal**: MLX gains are not guaranteed — at least one model's MLX equivalent measured slower than its GGUF, and one large apparent gain reflects a pre-existing GGUF incompatibility for that specific model, not a general MLX advantage. Verify per-model.
- **Future work needed**: A deliberate decision on whether to stand up a lightweight MLX serving layer (Ollama would remain the primary scheduler; this would not revive the retired proxy/watchdog/admission-control stack) or wait for Ollama to expand its official `-mlx` library coverage. No infrastructure work has started; this is an evaluation finding only.

## Why

The pipeline's backend contract is one endpoint family, and its URL construction proves it — every model must speak Ollama's OpenAI-compatible API. HF MLX models break that contract, so measuring their speed with a throwaway bench tool records the opportunity without pretending it exists in production; the explicit no-hooks warning on the tool preserves the retired-proxy boundary.

---

### P5-MLX-EVAL-004 — Large single-blob MLX downloads hang intermittently

- **Status**: UNVERIFIED — the recorded stalls were connection-specific; current recurrence is not established and no retry wrapper is committed.
- **Description**: During the MLX evaluation, several separate large downloads (each in the 18-26GB range) silently stalled mid-transfer for 30+ minutes with no error — the blob stopped growing with stale TCP close-wait sockets. It happened on both the official registry (`ollama pull`, via `./launch.sh pull-models`) and HuggingFace (`hf download`, the mechanism `scripts/lib/services.sh` uses for MLX model pulls), so it is a network/CDN reliability issue for large single-file transfers on this connection, not a tool-specific bug. No stalls appeared on smaller pulls.
- **Mitigation**: A stall-detection wrapper (poll the blob size every 10s, kill and retry after 90s with no growth) recovered every case on retry. It is **not** a committed script — the codebase has no such wrapper today. If large-model pulls become a recurring pain point, promote this pattern into `scripts/`.

## Why

The platform's model-download path is plain `ollama pull` / `hf download` with no progress guard, so an intermittent CDN stall is invisible until the operator notices the transfer stopped. Recording the observed behavior and the throwaway wrapper that fixed it keeps the failure mode known — and documents explicitly that the mitigation is not yet part of the tooling, so nobody assumes the protection exists.

---

### P5-MLX-EVAL-005 — Two security-tier fine-tunes have no working MLX conversion

- **Status**: REVIEW REQUIRED — current config has an oMLX alias for supergemma4; reconcile the GGUF-only claim for that model, while huihui remains listed on Ollama.
- **Description**: `supergemma4-26b-uncensored` (the `redteam-deep` and `purpleteam-exec` variant `model_hint` in `config/portal.yaml`, and registered in `config/backends.yaml`) and `huihui_ai/gemma-4-abliterated:E2b-qat` were searched across multiple HF uploaders for a text-only MLX conversion. Every MLX conversion found for these specific fine-tunes is a multimodal/vision-language checkpoint whose weights crash on plain text-only `mlx_lm` load with a parameter-count mismatch. The GGUF paths remain the only working forms.
- **Impact**: These models stay GGUF-only for the foreseeable future; the pipeline serves them through Ollama's GGUF path regardless.
- **Do not** spend further time searching for a working MLX conversion for either unless a new text-only-compatible upload appears.

## Why

A fine-tune's MLX port can quietly change modality — producing a vision-language checkpoint that a text-only loader rejects — so the search for a working conversion is a bounded cost that should not be re-litigated on every model refresh. Recording the two known failures with their exact symptom prevents repeated dead-end hunting, while the note that they are GGUF-only matches the fact that the serving tier is Ollama.

---

### devstral:24b Runtime VRAM Footprint (25.7 GB)

- **ID**: P5-VRAM-DEVSTRAL-001
- **Status**: RETIRED — the source record is archived as historical runtime-footprint evidence.
- **Description**: `devstral:24b` is registered in `config/backends.yaml` under both the general and coding groups. `config/portal.yaml` lists its file size at ~14 GB, but runtime Ollama resident size runs roughly double that because a large default context window drives KV-cache allocation. This can cause memory-pressure eviction of other loaded models; on M4 Pro 64 GB it is non-critical (graceful CPU offload), but relevant on tighter budgets.
- **Impact**: When devstral is active, it may evict the LLM router model. The first post-eviction routing request falls back to Layer 2 keyword scoring (correct behavior), then the router cold-loads and stays warm; subsequent requests route normally.
- **This is graceful, not a crash**: Ollama offloads CPU layers under memory pressure rather than failing. Unlike the former MLX Metal OOM, no kernel panic occurs.
- **Mitigation**: `.env.example` sets `OLLAMA_MAX_LOADED_MODELS=5` (LLM router + 4 inference models), and `OLLAMA_MEMORY_LIMIT=0` (unlimited, native Ollama unaffected). If devstral:24b loads as an inference peer, its runtime footprint is the limiting factor — not the slot count. Worst-case slot composition stays within the 64 GB budget.

## Why

The catalog advertises devstral by its 14.3 GB file size, but the scheduler competes on resident footprint, so the ~25.7 GB runtime figure is the number that actually drives eviction decisions. Documenting the two numbers separately and describing the graceful CPU-offload behavior prevents a future operator from treating an eviction as a crash and "fixing" it with destructive measures.

---

### Speculative Decoding / MTP — RETIRED with the MLX proxy (commit 75c24a9)

- **IDs**: P5-SPEC-001, P5-MTP-001, P5-MTP-PATH (all moot)
- **Status**: The MLX inference proxy that hosted `--draft-model` speculative decoding and the `speculative_decoding.draft_models` map was retired (commit `75c24a9`); chat inference is Ollama-only. These limitations no longer apply because the infrastructure they described no longer exists — `coding_task/TASK_DOC_STEADY_STATE_V1.md` records the collapse of the three live MLX-proxy limitation sections into this single retirement note.
- **If revisited**: any future speculative-decoding / MTP work targets Ollama's native path (llama.cpp b9180+), not MLX. Bench-only MTP GGUF candidates remain as bench entries in `config/portal.yaml` (e.g. `bench-qwen36-27b-mtp`, created via `./launch.sh apply-mtp-drafts`); there is no production MLX serving path to enable.
- **P5-FUT**: evaluate `/api/chat` as the chat URL — it would allow full `options` passthrough but requires changing payload/response shapes.

## Why

When the proxy died, three sections describing its speculative-decoding limitations became instructions for infrastructure that no longer exists, which is worse than a stale doc — it actively misleads anyone reading them as current constraints. Collapsing them into one retirement note preserves the decision record (the draft-model wiring and why it was removed) while making the current truth unambiguous: MTP work, if any, belongs on Ollama's native speculative path.

---

### phi4-reasoning:plus crashes Ollama's llama-server on this host — CONFIRMED NOT a corrupted download

- **ID**: P5-MODEL-PHI4REASONING-001
- **Status**: MITIGATED — the model remains excluded from the production reasoning group; the underlying crash is unresolved.
- **Description**: `phi4-reasoning:plus` crashes Ollama's llama-server on this host — the runtime reports `llama-server process has terminated: signal: abort trap` on direct generation. `config/backends.yaml` records the confirmed exclusion: the `reasoning` group deliberately omits `phi4-reasoning:plus-ctx32k` with a comment saying the model crashes Ollama's llama-server on load and must not be made reachable from any production workspace until resolved upstream. This is a local Ollama/model-file incompatibility (llama.cpp device-memory-fitting at load on the Apple Silicon Metal backend), not a routing or pipeline bug.
- **Root cause confirmed**: a full `ollama rm` plus re-pull of the base model and rebuild of the ctx-tagged variants reproduced the identical abort — not a corrupted download.
- **Impact**: The `phi4stemanalyst` persona was re-identified generically: `config/personas/phi4stemanalyst.yaml` has no `model_pin` and documents the crash, serving `auto-reasoning`'s pool default (`DeepSeek-R1-0528-Qwen3-8B`) instead of Phi-4-reasoning-plus.
- **Do not add** `phi4-reasoning:plus` or `phi4-reasoning:plus-ctx32k` to a reachable backend group without first resolving this crash. Re-pulling alone will NOT fix it — already tried and reproduced.
- **Mitigation options not yet tried**: upgrade/downgrade Ollama to a different llama.cpp vendor commit and retest; try a different quantization/source GGUF; file upstream against Ollama/llama.cpp with the log excerpt.

## Why

A model that aborts during load is indistinguishable from a corrupted download without the reproduction, so the re-pull experiment was necessary to prove it is a real incompatibility between this GGUF and the installed llama-server build. Recording the confirmed crash and the persona's generic re-identification keeps the persona honest about what it serves and prevents anyone from "fixing" the model by re-adding it to the reachable catalog.

---

### 70B Dense Models Unusable for Daily Routing on M4 Pro 64GB

- **ID**: P5-SPEED-001
- **Status**: RETIRED — the recorded 70B models were removed from daily routing and retained only as retired catalog history.
- **Description**: Dense 70B-class models are unusable for daily routing on this M4 Pro 64GB host. The catalog removal record in `tests/unit/test_pipeline.py` documents measured 3.8 TPS for `llama3.3:70b-q4_k_m`, below the project's 20 TPS interactive floor, with `supports_tools: false`, bench-only. Both `llama3.3:70b-q4_k_m` and `dolphin-llama3:70b-q4_k_m` survive only as `retired: true` entries in the `config/portal.yaml` pull registry, excluded from default pulls. An MLX 3-bit ~28GB variant was theorized but never validated, and the MLX inference tier itself is retired.
- **Mitigation**: No 70B dense model is registered in any `config/backends.yaml` backend group for daily routing. Daily-routed workspaces use the compact catalog; 70B variants exist only as retired registry history.

## Why

The 64GB unified-memory budget and a 20 TPS interactive-latency floor combine to exclude dense 70B models from the routing catalog: their measured throughput sits at roughly a fifth of the floor at any quality-preserving quantization, and their weight footprints would crowd out the co-resident router and inference peers scheduling depends on. Keeping them as retired registry entries preserves the measured evidence so a cluster-scale node, not a catalog edit, is the only route back in.

---

### Ollama /v1 ignores options.num_ctx and options.num_batch

- **ID**: P5-OLLAMA-OPTIONS-001
- **Status**: PARTIALLY MITIGATED — Pipeline Ollama calls use native `/api/chat`; `num_ctx` relies on baked context tags, and direct `/v1` callers remain limited.
- **Description**: Ollama's OpenAI-compatible `/v1/chat/completions` endpoint ignores the `options` sub-object (VERIFY-1 probes, 2026-06). The pipeline still injects `options.num_ctx` (from each workspace's `context_limit`) and `options.num_batch` (fixed 2048) because a future Ollama version may honor them; `predict_limit` is mapped to top-level `max_tokens`, which IS honored. `_apply_workspace_settings` in `portal/platform/inference/router/validation.py` implements all three injections.
- **Consequence**: `context_limit` per workspace (e.g. `auto-coding: 16384`) is not enforced through `/v1` — it must be baked into the model's Modelfile or set via `OLLAMA_CONTEXT_LENGTH`. `num_batch` injection is likewise inert.
- **Mitigation proof**: Raw `granite4.1:30b` loaded at 131,072 tokens while `granite4.1:8b` loaded at the same default, so the security evaluation workspaces now use baked `granite4.1:30b-ctx16k` and `granite4.1:8b-ctx8k` tags (registered in `config/backends.yaml`; used by `portal/modules/security/core/blue_orchestrate.py` and `agentic_blue_eval.py`). Ollama then reports contexts 16,384 and 8,192 respectively. This mitigates the operated workspaces but does not resolve the general `/v1` limitation.
- **Roadmap note**: evaluate `/api/chat` as the chat URL — it honors the Ollama-native parameter set but requires changing all payload/response shapes.
- **Recurrence (2026-08-10)**: TASK-BATCH-BENCH-002's `bench-deepwen-cad` workspace was created with a bare `context_limit: 8192` (not a pre-baked tag), reproducing this exact limitation — the resulting corrupted tool-call JSON was initially misdiagnosed as a broken GGUF quant conversion before being root-caused back to this entry. Fixed via `./launch.sh apply-model-params` (note: requires `PORTAL_ENABLE_EVAL=1` to see eval-module workspaces). See `unit-model-catalog-portal5-deepwen-3-6-q4-5-moq` for the full misdiagnosis-and-correction narrative.

## Why

The `/v1` compatibility surface is convenient but drops the `options` object, so context and prefill tuning must travel through a channel the endpoint actually honors. Baking a context-limited tag per workspace is the pragmatic fix because it moves the constraint into the Modelfile where Ollama cannot ignore it, while the pipeline keeps injecting `options` for future compatibility rather than deleting a currently-inert but standards-shaped field.

---

### auto-coding's Ollama fallback tag does not fit this host

- **ID**: P5-CODING-CTX256K-001
- **Status**: REVIEW REQUIRED — auto-coding now names Qwen3.8-27B at 96K, but its Ollama fallback fit is not established by the old Qwen3-Coder 256K measurement.
- **Description**: `auto-coding`'s `model_hint` is `qwen3-coder:30b-a3b-q4_K_M-ctx256k` (`config/portal.yaml`, `context_limit: 262144`). Measured on this 64GB M4 Pro (2026-09-08, Ollama 0.33.2): **76.1GB resident, 59.0GB on GPU**, ~17GB past the 57,344MB `iogpu.wired_limit_mb`, driving **41.5GB of swap with 3% system memory free**. The same model's other baked tags measure 20.3GB (`-ctx8k`) and 22.2GB (`-ctx16k`), a linear ~226 KB/token of context — so `-ctx64k` projects to ~33GB and `-ctx128k` to ~47GB.
- **Not a 256k problem**: `portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k` holds the same 262,144 window in **25.5GB, 100% GPU**, re-measured the same day. The cost is this model's KV geometry, not the window size.
- **How it got here**: `ebd6d90a` and `6e950785` (2026-08-26) justified full-native context with real measurement — *"~24GB footprint, still 100% GPU, no CPU offload"*, *"marginal memory cost … negligible (~1GB per model)"* — but on HauhauCS Qwen3.6-35B, gemma4-heretic, Ornith-1.5, qwen3-coder-**next**, AgentWorld and omnicoder2. Never on `qwen3-coder:30b-a3b-q4_K_M`. Those measurements still reproduce; they were generalised to a model they were not taken on. `6501e6c5` (2026-08-29) then created this tag and pointed `auto-coding` at it, verifying routing plus two UAT coding challenges — but by its own text the default is oMLX-served and the Ollama tag is the fallback path, with its live check recording *"auto → Qwen3-Coder-30B (oMLX primary)"*. **The tag's memory footprint was never measured.** The WFE preflight is the first known load of it.
- **Consequence**: the fallback path taken when the host oMLX server wedges — the exact failure `6501e6c5` existed to fix — puts the machine into heavy swap. Ordinary operation is unaffected while oMLX is healthy.
- **Disposition (operator, 2026-09-08)**: production config **deliberately unchanged**; the arm is excluded from the WFE fitness sweep (`tests/wfe/workloads.yaml`, `auto-coding` has no incumbent) rather than spending 39 rows measuring paging. The accepted risk is that this fallback stays unmeasured and unfit. Fixing it later is a one-line `model_hint`/`context_limit` change plus an `ollama create` of a smaller baked tag.
- **Related**: `P5-OLLAMA-OPTIONS-001` above — the reason a baked tag is the only lever, since `/v1` ignores request-time `options.num_ctx`.

---

## Shared Workspace + Auto-STT Disabled (TASK-WORKSPACE-001)

- **Voice-input via microphone runs on Portal's ASR, not OWUI's local engine.** `OWUI_AUDIO_STT_ENGINE=openai` in `.env.example` (passed through by `deploy/portal-5/docker-compose.yml`) sends OWUI's mic and upload transcription to the MLX transcribe server on `host.docker.internal:8924/v1`, which replaces the in-container CPU faster-whisper "base". An empty value is not "off" — it selects that local engine. The ASR weights must be fetched once with `./launch.sh pull-asr-models` (the services run `HF_HUB_OFFLINE=1`); until then OWUI's STT call returns a `503` naming that command and everything else in OWUI keeps working. The global toggle is OWUI's only knob.
- **Existing MCPs not migrated to /workspace.** `mcp-documents` and `mcp-tts` in `deploy/portal-5/docker-compose.yml` write to `${AI_OUTPUT_DIR}` via `OUTPUT_DIR=/app/data/generated` (mounted flat), while newer MCPs (e.g. `mcp-whisper`) use `WORKSPACE_DIR=/workspace` with `/workspace/generated/<category>/` subpaths. Both layouts coexist; migration is opportunistic.
- **Permissions assume single-host deployment.** `launch.sh` and `scripts/lib/services.sh` apply `chmod -R 0775` to the workspace tree, which assumes operator-owned files and compatible Docker UIDs. Multi-tenant or hardened hosts need explicit UID mapping.
- **Retention is opt-in per category, not scheduled.** `config/workspace_retention.yaml` declares a per-category age (`<int><s|m|h|d|w>` or `never`); `./launch.sh workspace-clean` (cli `workspace clean`) lists stale `generated/<category>/` files as a dry run and only deletes with `--apply`. `uploads/` is never scanned, and nothing runs it on a schedule — `${AI_OUTPUT_DIR}` still grows between operator runs. Today only `generated/speech` (7d) opts in; every other category is `never`, and the legacy flat-root cleanup stays with `scripts/mlx-speech.py`.

## Why

The shared-workspace contract is the single path for user files, but the migration from flat `${AI_OUTPUT_DIR}` writes to the `/workspace/generated/<category>/` layout is still incomplete, so both layouts coexist and any code must handle both. Auto-STT is intentionally off to keep audio uploads accessible to personas, and permissive permissions are accepted because the deployment is single-host — each constraint is a deliberate, documented trade-off rather than an accident.

---

## Diarized Transcription (TASK_TRANSCRIBE_VIBEVOICE_PARAKEET_REPLACE)

- **Two-stage: Parakeet transcript + Sortformer diarization, merged at word level.** `transcribe_with_speakers` runs `scripts/mlx-transcribe.py` through Parakeet-TDT-v3 (transcript + word timestamps) and `mlx-community/diar_sortformer_4spk-v1-fp32` (speaker turns), assigning each word to the speaker whose turn it overlaps. Fast — ~4s for a 2.5-min conversation on warm models, plus a one-time load.
- **4-speaker ceiling.** Sortformer v1 tops out at 4 concurrent speakers; a 5+-person recording will misassign. `num_speakers` only *caps* the detected count (folding over-segmented speakers into the nearest kept one) — it cannot raise the ceiling.
- **Diarization verified on real 2-speaker audio; 3+ speakers and heavy crosstalk untested.** The pyannote CallHome demo clip plus two operator-supplied 2-speaker phone recordings (137s monologue-heavy, 148s conversation): the conversation labelled turn-by-turn end-to-end, the monologue collapsed to one speaker as it should. The repo's bundled fixtures (`two_speaker_10s.wav` is a sine tone, `sample_two_speakers.wav` is single-voice TTS) cannot exercise this — use real audio. Labels are arbitrary indices (`SPEAKER_00` = whoever speaks first), not identified people.
- **Boundary artefacts are smoothed, not eliminated.** A short speaker run wedged between two runs of the same other speaker is flipped back (`MLX_DIARIZE_MIN_TURN`, default 1.0s); sentence-final punctuation is pinned to the previous word's speaker. A genuine sub-second backchannel ("mm-hm", "okay") can be absorbed into the other speaker's turn.
- **Long audio is chunked; the limits are memory, not a hard cap.** On 64 GB Apple Silicon: Parakeet's single forward pass OOMs past ~40 min, so files over `MLX_PARAKEET_CHUNK_S` (120s) are transcribed in overlapping chunks (mlx-audio merges the tokens) — verified clean on a 40-min recording (8,800 words in ~22s). Sortformer's full-context pass (best speaker consistency) is used up to `MLX_DIARIZE_FULL_CONTEXT_MAX_S` (900s / 15 min — measured clean to 20 min, swap-thrashing by 25 min, hard OOM by 40 min); above that it switches to Sortformer's streaming pass (bounded memory, slightly noisier speaker identity). Above `MLX_DIARIZE_MAX_S` (default 10800s / 3 h) diarization is skipped entirely.
- **Degrades to a plain transcript, never truncates.** If diarization is skipped or raises, the Parakeet transcript still comes back as one speaker with a `warning`. The JSON + Markdown + Word (`.docx`) sidecars are written to `~/AI_Output/generated/transcripts/` regardless — so even if OWUI times out the chat, the transcript files exist.
- **OWUI wall-clock.** Rough server time: ~1 min of transcription per hour of audio, plus seconds-to-~1 min for diarization. A 2 h recording is ~3–4 min. `WHISPER_PROXY_TIMEOUT` (Docker→host, now 1800s) and `AIOHTTP_CLIENT_TIMEOUT*` (OWUI→tool, 1800s) both cap at 30 min; a recording long enough to exceed that will finish server-side and write all three sidecars (JSON, Markdown, `.docx`) but the chat turn drops (known OWUI 60s tool ceiling notwithstanding — see the timeout notes in `.env.example`).
- **Host server runs `HF_HUB_OFFLINE=1`.** Under launchd the huggingface_hub cached-file revalidation requests hang indefinitely, so `scripts/native-mcp-service.sh` forces offline mode (and prepends `/opt/homebrew/bin` to PATH so ffmpeg decodes m4a/mp4 uploads). `launch.sh start-transcribe` pre-downloads Parakeet + Sortformer before starting the service; a model that was never warmed will fail fast rather than download.
- **Apple-Silicon-only for speaker labels.** The Docker fallback (`portal/modules/media/tools/whisper_mcp.py`) is faster-whisper `large-v3-turbo` with no diarization; `transcribe_with_speakers` returns an error (pointing at `transcribe_audio`) when the host MLX server (:8924) is unreachable.
- **OWUI tool-call timeout for long files.** OWUI's MCP tool-call ceiling can fire before a long file finishes. Raise `AIOHTTP_CLIENT_TIMEOUT_TOOL_SERVER_DATA` (set to 1800 in `.env.example`) or use the direct endpoint on port `8924`.

## Why

Splitting transcription (Parakeet) from diarization (Sortformer) instead of using one joint model means a diarization failure costs only the speaker labels, never the transcript — the single-pass model this replaced (VibeVoice-ASR 9B) stopped early on long single-speaker stretches and lost both. It is also ~20× faster. Word-level assignment keeps a speaker change on a word boundary; the smoothing pass suppresses sub-second flicker at turn edges. Still no `HF_TOKEN` gate — both models are ungated on `mlx-community`.

---

## OWUI Audio Drop UX (TASK-OWUI-AUDIO-DROP-001)

- **OWUI internal tool-call ceiling.** Some OWUI builds enforce a hard internal timeout on tool execution that `AIOHTTP_CLIENT_TIMEOUT_TOOL_SERVER_DATA` does not affect; `.env.example` sets that variable to 1800 but the OWUI-side ceiling can still fire. When it does, the model never sees the tool result — but the transcribe server has already written the JSON + Markdown + Word (`.docx`) sidecars to `~/AI_Output/generated/transcripts/`, so the transcript is not lost. For a file long enough to hit the ceiling, POST it straight to `http://localhost:8924/v1/audio/transcribe-with-speakers`.
- **WEBUI_SECRET_KEY rotation invalidates OAuth tokens.** If `.env` is regenerated and the secret key changes, all MCP OAuth tools need re-authentication. The variable is set in `.env.example` with a placeholder.
- **Microphone voice input depends on the ASR weights being fetched.** `.env.example` now sets `OWUI_AUDIO_STT_ENGINE=openai` so OWUI's mic and upload transcription go to the MLX transcribe server (:8924) instead of the in-container CPU faster-whisper "base". Both host audio services run with `HF_HUB_OFFLINE=1`, so `./launch.sh pull-asr-models` must run once (idempotent) before either can serve; until it has, `/health` reports `asr_available: false` and OWUI's STT call gets a `503` naming that command. OWUI itself keeps working — chat, uploads and the MCP transcription tools are unaffected.

## Why

The tool server timeout is only one knob in a two-sided timeout path: `.env.example` raises Portal's client timeout, but an OWUI-side hard ceiling can still drop a completed result, so the surviving workaround is a script that completes transcription out of band. Recording the three audio-UX constraints together keeps the known failure modes and their environment variables in one place for an operator diagnosing a dropped file.

---

## Models Out of M4 Pro 64 GB Budget

The following models were evaluated and explicitly **refused** from the Portal 5 catalog. They exceed the M4 Pro 64 GB unified memory ceiling at the lowest quality-preserving quantization. Do not re-propose without a cluster scaling plan (ROADMAP Stage 3 vLLM node). The refuse list is preserved in `coding_task/TASK_MODEL_REFRESH_V7.md`, and the newer April-2026 exclusions are recorded in `coding_task/TASK_MODEL_REFRESH_V8.md`.

**Guardrail**: before recommending any MoE model with total params over 100B on a 64 GB M4 Pro budget, compute the 4-bit weight footprint; if it exceeds 50 GB, refuse and reference this section. Mac Studio 128 GB+ is the path for these models.

| Model | 4-bit MLX resident | Why refused |
|-------|--------------------|-------------|
| `mlx-community/MiniMax-M2-4bit` | ~129 GB | 230B-A10B MoE. 4-bit weight footprint alone exceeds 64 GB before any KV cache. |
| `mlx-community/MiniMax-M2.5-4bit` (and Uncensored variant) | ~129 GB | Same architecture as M2. |
| `mlx-community/MiniMax-M2.7-4bit-mxfp4` | ~129 GB | mxfp4 does not reduce the dense-weight component substantially. |
| `thetom-ai/MiniMax-M2.7-ConfigI-MLX` (mixed-precision) | ~87 GB | Aggressive Config-I 2-bit on expert MLPs, still over 64 GB. |
| `mlx-community/DeepSeek-V4-Flash` (community 4-bit) | ~142 GB | 284B-A13B MoE FP4+FP8 base. |
| `mlx-community/DeepSeek-V4-Pro` (community 4-bit) | ~800 GB | 1.6T total params. |
| `mlx-community/Kimi-K2-Instruct-0905-mlx-4bit` (Instruct + Thinking) | ~578 GB | 1T total MoE, 32B active. |
| `mlx-community/Kimi-K2-Instruct-0905-mlx-DQ3_K_M` | ~450 GB | Mixed 3-4 bit still over budget. |
| GLM-5 (Z.AI flagship) | 192+ GB at 4-bit | 744B params; not yet in MLX. |
| `huihui-ai/Huihui-GLM-5.1-abliterated` (754B) | 377+ GB at 4-bit | Same bucket as GLM-5 — abliterated variant, total params far exceed 64 GB. |

**P5-MODEL-64GB principle**: MoE active-parameter count governs decode *speed*, but total parameters govern *whether it fits* — 64 GB gates on total, not active. The April-2026 headline releases (DeepSeek-V4-Flash 284B/13B active, Kimi-K2.6 1T/32B active) are verified real but excluded on this basis. They become relevant only at the cluster Stage-3 / Mac-Studio tier on the roadmap.

## Why

Large-MoE marketing focuses on the small active-parameter count, which predicts decode speed but not residency, so the refusal record is written to short-circuit future re-proposals: the footprint figures are captured at decision time, and the 100B/50 GB guardrail turns the reasoning into a mechanical pre-check. Because these models are MLX-tier artifacts and never entered `config/backends.yaml`, the audit trail lives in the refresh task docs rather than the serving config.

---

### V8 Catalog Deferred (insufficient hardware)

- **Status**: DEFERRED — the listed models remain outside the routed catalog pending suitable hardware or a cluster plan.

The following models were evaluated for the V8 catalog and deferred on hardware grounds. None of them is registered in `config/backends.yaml` or appears as a workspace in `config/portal.yaml`, so they are not routable today:

| Model | Est Size | Reason Deferred |
|-------|----------|-----------------|
| `sjakek/Nex-N2-Pro` | ~230GB | 397B total, 17B active — far exceeds 64 GB even at Q1. |
| `DeepSeek-R1-0528` (full) | ~400GB | 671B full model. The 8B distill variant `DeepSeek-R1-0528-Qwen3-8B` is in the catalog instead (the `auto-reasoning` workspace `model_hint`). |
| `Harness-1` (full capability) | n/a | Requires Chroma vector DB + external search state harness. |

`bench-nex-n2-mini` (the smaller N2 line) is present as a bench workspace, so the Nex family is partially covered by the mini variant. Any re-proposal of the deferred entries requires hardware beyond the 64 GB host or a cluster scaling plan.

## Why

Deferral here is a hardware ceiling, not a quality judgment — all three models were considered and excluded because the full-size weights cannot fit the M4 Pro 64 GB budget at any usable quantization. Recording them as deferred (rather than simply absent) tells a future operator they were already evaluated and why, preventing re-litigation, while the note on the N2-mini and R1-0528-8B variants points at what was actually adopted in their place.

---

### Spine Code-Surface Coverage Is Partial (Ratchet, Not a Cliff)

- **ID**: P5-SPINE-COVERAGE-001
- **Status**: RESOLVED — TASK_WIKI_ZERO_DEBT_V1 drove the uncovered set to empty and deleted the baseline; BR is now an absolute 100% gate with nothing to tolerate.
- **Description**: `validate_system.py` check **BR** (spine code coverage), backed by `portal/platform/wiki/coverage.py`, measures the fraction of eligible Python code surfaces cited by at least one non-aggregate, gate-passing wiki unit. At the time the gate landed (v8.0.0), coverage was about 7.6% (46 of 605 eligible files, per `coverage.py`'s module docstring). Aggregate `unit-code-*` units (auto-seeded by `seed_code.py`, which cites only the first five files of a subsystem while titling itself with the full count) are deliberately excluded from the numerator — counting them would grade the generator against its own output.
- **Mechanism**: The gate started as a ratchet — a pinned uncovered-set baseline file and CI failed only when that set *grew*. TASK_WIKI_ZERO_DEBT_V1 paid the debt down to zero: covering units were authored for every remaining surface, and once 100% was reached the baseline file was deleted. BR became absolute: any uncovered eligible Python surface was an unconditional FAIL, with no baseline to absorb it. TASK_PORTAL_SIMPLIFY_V1 Phase R3 then ended the per-file era: coverage became manifest-driven (`config/spine_surfaces.yaml` names each surface, its globs, and its covering unit), collapsing ~570 per-file mirror units into ~30 subsystem surfaces. DESIGN_ROOTS_REFINEMENT_20261020 B3 then replaced the 419 file bindings with directory ownership: a module dir is owned by `unit-module-<name>`, a platform package by its unit, and coverage asks whether every module, MCP and platform package has a unit.
- **Current state**: Directory ownership is fully covered — every module dir, MCP and platform package has its unit, and the manifest holds one entry per owned directory. Adding a file inside a module costs no manifest entry and no unit edit; a contract change (new module, new MCP, new platform package) forces the unit.
- **Next action**: Keep the discipline. Code edits inside a module cost nothing; a contract change forces its documenting unit — BR fails outright until it exists.

## Why

The ratchet exists to fix an authority inversion: docs generated from units were certified current by comparing them with the very units they came from, so nothing proved new code arrived documented. Measuring code citations from non-aggregate units only, and failing when the uncovered set grows, forces the forward direction — every new surface must earn its coverage. Re-pinning to 100% does not retire the gate; it changes its job from paying down debt to holding the line.

---

### Fara1.5-27B CUA Preflight — Correct Perception, Unreliable XML Tag Closure (Open, Follow-On Scoped)

- **ID**: P5-FARA-CUA-001
- **Status**: Open — TASK-BATCH-BENCH-001 Part C intake finding. Not blocking; scoped to a
  named follow-on below.
- **Description**: `portal5/fara1.5-27b:q4_k_m` (`microsoft/Fara1.5-27B`, imported via
  `hf_hub_download` + `ollama create` with a second `FROM` line for the
  `mmproj-Fara1.5-27B-f16.gguf` vision projector — `ollama show` confirms the projector loaded:
  `clip`, 460.73M params) correctly perceives a synthetic 1440x900 login-page screenshot fixture
  and correctly reasons about the CUA task (identified the username/password fields, correctly
  triggered a Case-1 "missing user information" critical point per its own trained pause logic)
  in every sample tested. But the tool call itself lands in the `thinking` field rather than
  `content` or Ollama's structured `tool_calls`, in the model's native
  `<tool_call><function=computer_use><parameter=KEY>value</parameter>...</function></tool_call>`
  XML dialect — because this is a from-GGUF custom import with no `TEMPLATE` override, so the
  GGUF's own embedded chat template drives generation and Ollama's built-in tool-call parser
  does not recognize this dialect as structured `tool_calls`. Across 4 raw `temperature=0.0`
  samples: 1 was a complete, well-formed block (action `pause` — not in the model card's
  documented 17-action vocabulary, a possible near-synonym for `pause_and_memorize_fact` or
  `ask_user_question`); 3 omitted the closing `</parameter>` tag on the `action` field, causing
  the value to run on into the next `<parameter=` tag (`bench_fara_cua_probe.py`'s parser
  isolates this correctly as a malformed/unsupported action rather than silently absorbing the
  bleed-through text).
- **Reproduced directly** (bypassing any harness, isolating the model via raw `/api/chat`
  calls): confirmed across both a bare system-prompt-only request (which degenerated into a
  `</think>`-tag repetition loop without the `tools` field present) and a request with the
  `computer_use` tool declared via Ollama's standard OpenAI-style `tools` array (which produced
  the coherent, correctly-reasoned XML-dialect responses described above). The `tools` field is
  necessary for coherent output; it does not by itself make tag closure reliable.
- **Verdict**: Real capability confirmed (screenshot perception, correct CUA reasoning, correct
  critical-point handling), format brittleness noted as the open caveat. This clears the bar the
  task set for scheduling the bounded MagenticLite follow-on (`TASK_FARA_MAGENTIC_BENCH_V1`,
  not built in this task) — MagenticLite ships Fara's actual trained chat template and grammar
  constraints, which this ad-hoc Ollama import deliberately does not attempt to replicate.
- **Not attempted here**: writing a custom Ollama `TEMPLATE` to force well-formed native
  `tool_calls` extraction for this XML dialect. That is exactly the class of harness investment
  MagenticLite already provides and TASK-BATCH-BENCH-001 scoped as intake-only.

## Why

The direct raw-`/api/chat` reproduction (bypassing any pipeline or probe-script logic) is what proves this is a chat-template/extraction gap rather than a Fara capability gap or a probe bug: the same model, same fixture, same question produces coherent, correctly-reasoned CUA output every time, but the *closure* of that output's XML tags is unreliable under the generic GGUF template. Recording the exact XML dialect and the 1-well-formed/3-malformed sample split here — rather than leaving it only in the `${PORTAL_DATA_ROOT}/tests/benchmarks/results/fara_cua_probe_*.txt` artifacts — is what lets a future session (or the MagenticLite follow-on) start from "known to work, known brittleness point" instead of re-deriving both facts from scratch.

---

### Antares-1b Role Probe — Gated on Cisco HF Approval (Open, Deferred)

- **ID**: P5-ANTARES-GATE-E1
- **Status**: Open, honest-BLOCKED — root cause required two corrections before landing on the
  real one. TASK-BATCH-BENCH-001 Part E finding.
- **Correction history** (kept because each wrong turn is a real lesson): pass 1 concluded
  "gated, unavailable" from `ollama list` alone, without attempting a pull — wrong, ungated
  community GGUF conversions exist. Pass 2, after actually pulling and probing two independent
  quants and seeing garbage chat output (`@@@@@@@@@@@@@@@@`) on both, concluded "arch mismatch"
  (`granitemoehybrid` mapped down to plain `granite`) — also wrong, caught by a direct question
  prompting a proper isolation test.
- **Actual root cause (verified)**: `ollama generate --raw` (bypasses the chat template
  entirely, sends plain text) produces **perfectly coherent output** — "The capital of France
  is" → "Paris. 2. The largest city in the world by population is Tokyo..." — proving the
  underlying weights, quantization, and `granite`-mapped forward pass are all fine. The garbage
  appears *only* when the model's own embedded chat template is applied. Isolated further:
  feeding the exact literal special-token markup the template emits
  (`<|start_of_role|>user<|end_of_role|>The capital of France is<|end_of_text|>\n<|start_of_role|>assistant<|end_of_role|>`)
  through `--raw` reproduces the identical garbage — so the bug is specifically in how
  Granite-4's `<|start_of_role|>`/`<|end_of_role|>`/`<|end_of_text|>` special tokens are
  registered/embedded in these GGUF conversions, not in the base model weights or in llama.cpp's
  architecture support for `granite`/`granitemoehybrid`. Reproduced identically across two
  independently-uploaded quants (`hf.co/HolkViking/antares-1b-Q4_K_M-GGUF`,
  `hf.co/DevQuasar/fdtn-ai.antares-1b-GGUF`), which points at either a shared upstream
  conversion-tool bug for this token family, or a subtly broken special-token embedding row in
  the base model that every converter faithfully reproduces.
- **Why still blocked**: `TASK_ANTARES_ROLE_PROBE_V1.md`'s Phase 0.4 tool-call smoke test goes
  through `/api/chat` (the template path), so it fails the same way regardless of the corrected
  diagnosis — Experiments A and B both need coherent chat-formatted tool-calling to run.
  Hand-authoring a working custom Ollama `TEMPLATE` (bypassing the broken embedded one) would
  fix this, but is real reverse-engineering work — deferred as a follow-on, the same call made
  for Fara1.5-27B's XML tool-call dialect in this same batch-bench task, not attempted here.
- **Unblocking**: either a GGUF conversion with correctly-registered special tokens, or a
  hand-authored Ollama `TEMPLATE` override proven against the `--raw` isolation test above
  (garbage → coherent) before trusting any chat-mode result.

## Why

Two wrong conclusions in a row on the same finding is exactly the failure mode this note exists to prevent recurring: the first (assumed gate) skipped verification entirely, the second (assumed arch) stopped at the first plausible-looking `ollama show` signal instead of isolating chat-template vs. raw-completion behavior. The `--raw` isolation test that finally pinned this down is cheap and repeatable — recording it here means a future session (or the deferred custom-TEMPLATE follow-on) starts from a verified root cause instead of either stale wrong answer.

---

### Ling-3.0-flash TurboQuant Build + Memory Gates

- **ID**: P5-LING30-GATE-C
- **Status**: Deferred; not benched. TASK-BATCH-BENCH-002 Part C finding.
- **Description**: `AtomicChat/Ling-3.0-flash-GGUF` (`bailingmoe3` MoE, 124B/5.1B-active, hand-placed Atomic Dynamic quants) was gated behind two checks before any bench attempt, both of which failed on this box (2026-08-10):
  - **GATE-C1 (memory headroom)**: the smallest viable rung is ~`AD-IQ2_M` at 49GB. This 64GB box's realistic single-model ceiling, even after the `OLLAMA_GPU_OVERHEAD` fix (see `P5-OLLAMA-GPU-OVERHEAD-001`), leaves only ~36-44GB — a 49GB load would need the entire MCP fleet + Docker VM evicted, an operator call this task correctly declined to make unilaterally.
  - **GATE-C2 (custom build)**: these GGUFs require AtomicChat's TurboQuant llama.cpp build (`bailingmoe3` upstream + their bugfixes), not stock Ollama. Only stock `llama-server` (`/opt/homebrew/bin/llama-server`) is present; no TurboQuant build is staged, and building one is explicitly out of scope for this task.
- **Value if unblocked**: the Atomic Dynamic quant-methodology datapoint (hand-placed bits, card claims 31-41% closer to BF16 than stock quants) is the actual interest here, more than a fleet slot — a future attempt should capture a KL/quality read, not just t/s.

## Why

Recording both gate failures with their specific numbers (49GB rung, no TurboQuant build present) means a future session doesn't have to re-derive whether this candidate is worth attempting — it can check whether either constraint has changed (more RAM, a TurboQuant build becomes available) before re-evaluating, rather than re-running the same failed preflight.

---

### CI-Only Deterministic Failure: test_draft_revisions_is_proposal_by_default

- **ID**: P5-CI-DRAFT-REVISIONS-FLAKE-001
- **Status**: RESOLVED TASK_COMPLIANCE_READING_IS_THE_PRODUCT_V1 Phase 1. Discovered 2026-09-14 during an unrelated CI-hardening pass (mypy strict-baseline, `pymupdf` dev-extras gap, NERC CIP PDF corpus hermeticity, LanceDB hermeticity — see commits `c51834cb`..`801a8a73`).
- **Description**: `tests/unit/test_compliance_change_pipeline.py::test_draft_revisions_is_proposal_by_default` fails deterministically on every GitHub Actions run (Linux, Python 3.12) with `assert dr["specifications"]` → `assert []` — no exception, no captured log, just an empty list where the test expects at least one drafted specification. `_OLD`/`_NEW` in that test file are built from `Register.load()` filtered to `CIP-003-8`/`CIP-003-9`; `Register.load()` reads only the committed `register.json` (no PDF, no LanceDB), and that JSON is identical between this machine and the CI checkout at the same commit.
- **What was ruled out**: reproduced CI's exact invocation locally — full suite, `pytest-xdist -n auto`, both isolated and in the complete parallel run — under every combination of: real vs. broken `PORTAL5_LANCE_DIR`, present vs. absent `cip_pdfs/` corpus (both together, matching CI exactly), and a same-commit CI rerun (to rule out a one-off transient). Every local run passes (1/1 isolated, 3512/3512 in the full combined-broken-env run); CI fails 2/2 identical attempts. Since the register JSON is byte-identical between environments and `Register.load()` touches no other I/O, this isn't the corpus/LanceDB gap the surrounding commits fixed. That list is accurate and every item on it is genuinely excluded — it was simply the wrong axis. The runner difference (Linux vs. macOS, Python 3.12 vs. 3.13, `PYTHONHASHSEED`) was a live suspect and is now also excluded.
- **Actual cause**: the assertion depended on an ambient `MappingStore` at `STORE_PATH` — gitignored, machine-local state — not on the register JSON. `impact_report` fills each row's `mapped_sections` from `store.all_for(...)`, and `change_pipeline.py` iterates `mapped_sections` to build specifications, so a store with no rows yields zero specifications and `assert dr["specifications"]` fails. The store on the operator's Mac holds 1067 rows; on any clean checkout it is empty. This is why the exhaustive local reproduction could not surface it: *every* local attempt, under every environment combination tried, read the same populated store. The variable that mattered was never varied.
- **Why the obvious fix would not have worked either**: `impact_report(..., store=...)` looks like an injection seam but was not one. `MappingStore` defines `__len__`, so an empty store is falsy, and `store = store or MappingStore()` silently discarded it in favour of the ambient store. The seam functioned only for a *populated* store — the one case that does not need it. Measured before the fix: an empty store passed as `store=` produced `examined 6, resolved 6, specs 18`; after, `examined 6, resolved 0, specs 0`. The same defect was present at a second site, `coverage.py`. Both now use `store if store is not None else MappingStore()`.
- **Impact**: `unit-tests.yml` failed on every push to `main` until this was fixed, independent of the actual change being pushed — a real gate regression, not cosmetic. A second, quieter impact: `test_impact_report_examined_and_resolved_are_separate_numbers` was *vacuous* in CI, asserting `6 >= 0`.
- **Fix**: the store injection seam repaired at both sites; both tests now construct and pass a store they own (`_seeded_store(tmp_path)`), with exact-value assertions rather than the ambient-state-tolerant inequality. A new regression guard, `test_impact_report_ignores_ambient_machine_state`, asserts that an empty store produces zero specifications — it fails if a default-store read is ever reintroduced.

## Why

Recorded rather than silently worked around (no `xfail`, no skip added) so the failure kept showing up in CI as a visible, honest gate failure instead of being hidden — and so the next session picked up the ruled-out list above instead of re-running the same exhaustive local reproduction attempts from zero. That worked: the ruled-out list is what redirected the next session away from the register/corpus/runner axis and onto the ambient store. The residual lesson is kept deliberately: an exhaustive local reproduction that never varies the machine-local state is not exhaustive, and a `store=` parameter is not an injection seam until an *empty* value survives it.

---

<!-- WIKI:GENERATED unit=unit-known-limitations-minimax-music3-mlx -->
##### MiniMax-Music3 8-bit fallback — Apple Silicon, community license, text-to-music only

- **ID**: P5-MUSIC-MINIMAX-001
- **Description**: The MiniMax path is `engine=minimax` inside `music_worker.py`, loading `mlx-community/MiniMax-Music3-8bit` through `mlx_audio.music` (`mlx-audio==0.6.6`). It is not the retired PocketAiHub in-process pipeline. This engine accepts `text2music` only. Output falls under the MiniMax-Music3 Community License. Admission uses `music:minimax3-8bit` = 22 GB plus headroom — the live vm_stat peak measured for the retired PocketAiHub port of the same MiniMax-Music3 model, carried over from main; the 8-bit card itself is not yet sampled.
- **Impact**: Unavailable off Apple Silicon. Repaint, cover, and extend are ACE-Step tasks. The 8-bit card's audio quality on this host is unmeasured.
- **Mitigation**: `./launch.sh install-music` refuses non-arm64. Use the default `acestep` engine for edits.

#### Why

The license and the hardware limit still decide whether a fallback take is usable. The carried-over measurement of the same model family is used until a local sample of the 8-bit card replaces it.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-acestep15-mlx-backend -->
##### ACE-Step 1.5 XL-Turbo — Apple Silicon only, tight memory envelope

- **ID**: P5-MUSIC-ACESTEP-001
- **Status**: The 2026-08-27 dual-daemon deployment (2B `acestep-v15-sft`, `music_ace_mcp.py` plus `acestep-api`, ports 8933/8934) is retired. Those files and launchd labels are gone. The replacement is one MCP (`music_mcp.py`, port 8912) that spawns ACE-Step 1.5 XL-Turbo (`use_mlx_dit`, LM backend `mlx`) per job. The engine is installed on this host and proven live: the 2026-11-19 media trace (`portal trace --section media`) generated a wav end-to-end, with system free memory falling to ~22% at the peak. Live enablement is `unit-fact-module-states`, not this unit.
- **Description**: Install is `./launch.sh install-music`, which pins `ace-step/ACE-Step-1.5` at `ca1e85fe9430179831e6bc6be790c332190a3866` and refuses non-arm64. Admission uses `music:acestep-xl-turbo` = 16 GB plus headroom. That figure is a research estimate, not a live sample. XL-Turbo download size cited for the installer is about 18.8 GB for `ACE-Step/acestep-v15-xl-turbo`; the LM and core-bundle sizes are not pinned. `mlx-audio==0.6.6` is installed into the same venv for the MiniMax fallback and has not been proven to coexist with the locked torch/mlx pins. No extra int8 quantization is applied.
- **Impact**: A host that is not arm64 cannot run it, and a song job squeezes the box — the 2026-11-19 trace peaked with system free memory at ~22%.
- **Mitigation**: Re-prove after any engine or admission change with `portal trace --section media --timeout 900` (published wav URL, 200 + bytes, idle RSS drops after the child exits), and keep large Ollama residents unloaded around a song job (`unit-HOWTO-media-memory-and-launch-order`).

#### Why

The old two-process memory ceiling was specific to the 2B sft deployment and is not a measurement of this subprocess path. Recording both the retirement and the measured envelope keeps an operator from treating the research admission table as a live result — or the dated trace figure as a guarantee.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-compliance-review-queue-not-a-gate -->
##### A queue is not a gate

- **ID**: T5-COMPLIANCE-LANDING-003
- **Status**: LANDED `TASK_COMPLIANCE_ENGINE_LANDING_V1` Phase 1, live-verified
  Phase 6. Replaces the pattern of four would-be `[GATE]`s (asset scope,
  document tier, mapping approval, tier conflict) that would otherwise have
  blocked execution on an operator answer.
- **Description**: `review_queue.py` is LanceDB-backed
  (`compliance_review_queue`), five kinds (`applicability_scope`,
  `document_tier`, `compliance_conflict`, `mapping_proposal`,
  `low_confidence_extraction`), four statuses
  (`OPEN`/`CONFIRMED`/`REJECTED`/`SUPERSEDED`). Two rules make it a queue and
  not a gate: (1) an OPEN item never blocks — `compliance_gaps` runs on the
  derived scope and derived tiers regardless of whether anything is
  confirmed; (2) every output resting on an open item names the item id
  (`open_queue_items` on a `compliance_gaps` row, `scope.queue_item_id` on
  every response). A decision is reversible: `decide()` writes a **new** row
  with `prior_item_id` pointing at the one it closes; the prior row's status
  flips to `SUPERSEDED` in place — its value is never rewritten, mirroring
  `mapping_store`'s `valid_to` closure discipline. `sync_proposed_mappings()`
  wires `mapping_store`'s existing `approved_by == ""` proposals into the
  queue rather than building a second path, per the task's explicit
  anti-pattern.
- **Verified against a real security-review finding, not just a design
  review**: an automated review during this task flagged that `decide()`'s
  `item_id` reached a string-interpolated LanceDB filter
  (`tbl.delete(f"id = '{item_id}'")`) from `compliance_review_decide`, an MCP
  tool taking arbitrary caller input — a real filter-injection path, not a
  theoretical one. Fixed with an id-shape guard (`_ID_RE`) before the
  f-string; verified a `' OR '1'='1` payload is rejected with `ValueError`
  rather than reaching the filter.

#### Why

A gate stops the system until a person answers; a queue lets the system keep
answering with its best evidence while the person catches up on their own
schedule — the difference is not cosmetic; it is what actually got this
program shipped after four tasks stalled on gates. The reversibility
discipline (append, never overwrite) is what makes "proceed anyway" honest
rather than reckless: every derived answer is traceable to exactly which
judgement it rested on, and correcting that judgement later does not erase
the record of what the system said before the correction.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-cad-b3d-session -->
- **ID**: P5-CAD-B3D-SESSION-001
- **Status**: ACTIVE (by design)
- **Description**: The `cad_*` tools run against an in-container `build123d-mcp` engine, and the CAD session handle is the pipeline request id: one isolated CAD session per request. Live session state (shapes registered with `show()`, variables) does not persist across chat turns or requests; the engine caps concurrent sessions (`CAD_B3D_MAX_SESSIONS`, default 4, LRU eviction by the bridge) and expires idle ones (`CAD_B3D_IDLE_TIMEOUT_S`, default 900 s).
- **Impact**: A follow-up turn ("make the holes 5 mm") cannot `cad_execute` against the previous turn's live shape.
- **Mitigation**: Continuity is carried by the saved artifacts: every `cad_finalize` publishes the build123d script (`script_url`) and the STEP; the model re-sends the (edited) script to `cad_build`. `generate_part` is stateless by construction.

#### Why

Binding sessions to requests keeps the stateless-pipeline rule (CLAUDE.md rule 4) and lets the bridge bound memory (`CAD_B3D_MEMORY_LIMIT_MB`) without a session registry the pipeline would have to own.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-cad-brep-kernel-gaps -->
- **ID**: P5-CAD-BREP-KERNEL-GAP-001
- **Status**: ACTIVE — explicit errors, no silent degradation
- **Description**: `generate_part` renders the same JSON IR as `generate_scad` on the build123d BREP kernel, with SCAD-parity gates (volume, genus, bbox on the corpus). Two feature sets are not expressible and return `error_category: "kernel_gap"` pointing the model at `cad_build`: (1) Tier-B `linear_extrude`/`rotate_extrude` escape-hatch nodes (the IR has no 2D primitives, so the SCAD form is degenerate too); (2) a base carrying both `fillets` and `chamfers` (the second operation would select the first one's blended edges). `generate_scad` is unaffected.
- **Vocabulary note**: polygon prisms, stepped/revolved bodies and L-brackets are now
  first-class bases (`prism`, `revolve`, `angle`) and are NOT gaps; they accept holes only.
  Gears, T/U shapes, multi-body assemblies, lofts, and features inside a shelled box still
  need `cad_build`.
- **Also**: the SCAD fillet envelope always rounds a box's vertical edges whatever `edges` says; the BREP backend matches that for fillets only. OCC's STL tessellation of an all-edges-filleted box can leave a few zero-area sliver triangles, so a strict watertight mesh check may flag it although the BREP solid is valid.
- **Mitigation**: write such parts with `cad_build`, or use `generate_scad`.

#### Why

Failing loudly at emit time keeps the model's correction loop honest: a silent approximation would pass validation while building the wrong part, and the structured `kernel_gap` category tells the model exactly which tool to switch to instead of guessing.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-bully-discovery-truth-leak -->
##### Bully discovery scored its own answer key; blind, it rarely finds cross-source cousins (NARROWED)

- **ID**: BULLY-DISCOVERY-TRUTH-LEAK-001
- **Status**: NARROWED (2026-10-08). The leak is fixed, the value-less corpus is fixed, the
  source-dominated composite weighting is fixed (cousin-v2, B1; unit-mass cousin-v3, F1), and the thresholds are re-fit
  to the adopted space (B1.4). Still open: the retrieval axes surface a truth-related candidate
  for only 430/988 probes.
- **Leak**: `independent_truth_related` judges a discovery correct when probe and reference share
  a `data.yml` ATT&CK technique or a scenario family. Both of those labels sat in the probe's
  `engine_view.telemetry_view` (`attack_mappings`, `context_topology.family`, which is
  `attack:<technique>` on 672 of 988 probes), and the engine read them through its ATT&CK and
  family retrieval axes and its `attack` distance channel. The module docstring said the engine
  "never touches" them. `discovery_bench.probe_signature` now strips both before the engine
  sees the probe.
- **Effect on reported numbers**: on SPECIMEN_CORPUS_V2, every discovery precision before
  2026-10-08 is inflated: 0.72 with the leak, about 4–6% related across all 988 probes once
  blind (chance is about 1%). The leak also reversed the EG2 embedder comparison. Leaky: Qwen3
  33/46 vs EG2 26/46 (p=0.039). Blind: Qwen3 43/988 vs EG2 63/988 (paired 17 vs 37, p=0.009).
- **Weighting (fixed 2026-10-08, B1)**: the composite gave `telemetry` (0.20) + `context` (0.10)
  as much pull as `behavior` (0.30), so a same-log-source record beat a cross-source cousin that
  shared the behavior — 965–981 of 988 chosen references were same-source, cross-source
  discovery 1/988. cousin-v2 moves the mass to `behavior` (0.40) + `semantic` (0.40)
  (`telemetry`/`context` 0.10 each) and computes the behavior channel on
  `artifacts.behavior_values` value terms (Jaccard) with an action-sequence fallback for
  signatures that predate the values capture. Measured on the same 988 probes over the same
  seeded EG2 projection (`reports/bully_b1/20261008T195439Z`, paired exact McNemar vs v1):
  related 154 -> 241 (p<1e-4), cross-source related 1 -> 16 (p=6e-5). Corrected 2026-10-09
  (review F1, `reports/bully_b1/20261009T010139Z`): the v2 proportions summed to 1.15, not 1.00,
  so `confidence` could exceed 1 and the 0.6 classification gate was loosened; v2's
  "0 ANOMALOUS" rested on that. cousin-v3 divides v2 by its total — identical ranking (related
  240 vs 241, cross-source 16 vs 16, paired p=1.0); the 90 chosen pairs with semantic and attack
  both absent (present mass 0.52) now abstain as ANOMALOUS, and 89 of them were not
  truth-related. Twins
  (identical evidence under two labels: identical event streams or identical value sets) are
  reported separately, 97 of the 241; a hand-checked sample of the cross-source hits is genuine
  (gacutil IIS dll install, appcmd log-disable, netsh firewall allow, WMI account manipulation,
  certutil -backupdb — each seen through two log sources). The five SA2 fixture tests asserting
  a cross-class discovery run unmarked since this change; the sixth (`test_all_p74_style_controls`)
  stays strict-xfail on the identity control's frozen `same_max_distance` scale, not on
  discovery (B1.4 re-derives it).
- **Instrumentation (B1.1)**: per probe, the chosen reference's channel decomposition vs the best
  truth-related candidate's (`reports/bully_b1/20261008T195439Z/b1_instrumentation.json`):
  154 chosen truth-related, 276 probes retrieved a truth-related candidate but outranked it
  (best-truth rank 1–6 for 237 of them), 558 never retrieved one — retrieval-axis coverage, not
  grading, is now the binding constraint. Cross-class truth candidates in the candidate set have
  near-identical semantic distance to the chosen same-source records (0.069 vs 0.061) while the
  action-sequence channel differs hugely (0.849 vs 0.249) — the values channel is what carries
  them.
- **Data limit (fixed 2026-10-08)**: SPECIMEN_CORPUS_V2 kept no field values (`observed_fields`
  only) and only the first 32 events of each dataset. `bully.behavior_values` now extracts the
  behavior-bearing values (process lineage, command lines, files, registry, services, syscalls,
  URIs, identity events), masking ids, hashes, IPs, generated names and lab host names, and every
  adapter emits them as `artifacts.behavior_values`, which leads `semantic_query` as `content:`.
  `scripts/build_specimen_corpus_v3.py` rebuilt the corpus (SPECIMEN_CORPUS_V3) from the source
  datasets without a SIEM query. Blind, related references over 988 probes went from
  43/66/99 (Qwen3/EG2/TF-IDF, V2) to 139/154/148 (paired gain p≈0 for every arm); masking lab
  identity changes none of it (p≥0.29), and 10–22 hits per arm are evidence twins (one log
  published under two techniques). A hand-checked sample of the rest is genuinely related
  (plink tunnels, gdrive exfiltration across OSes, sudo GTFOBins, `[adsisearcher]` ≈ `Get-ADGroup`).
- **Thresholds (re-fit 2026-10-08, B1.4; rescaled 2026-10-09, F1)**: `same_max_distance` 0.05 -> 0.063
  (v2 scale) -> 0.055 under cousin-v3's unit-mass weights (composites scale by 1/1.15; measured
  identity max 0.0621 -> 0.0540; `bully-cousin-thresholds-v3`) — under v2 weights
  the true self-pair composite carries the truth-strip's context asymmetry (~0.033; the probe's
  `family` is stripped, the indexed record keeps it) and measured 0.0387 median / 0.0621 max
  over 100 real probes, so the frozen 0.05 failed 2/100 identity checks. On the same 988 probes
  the raise leaves ranking untouched (241 related) and moves 4 chosen pairs into the SAME band
  (DISCOVERY -> REGRESSION). The reference constants in `embedding_spaces` are re-measured on
  EG2+V3 (self 0 / near 0.1336 / far 0.1630); the upward-only clamp stays — EG2+V3 sits above
  the retired harrier constants on every band, so the clamp never binds for the primary space
  and remains the anti-tuning guard for tighter future spaces
  (`reports/bully_b1/20261008T195439Z/THRESHOLDS_B1_4.md`).
- **Thresholds T1 check (2026-10-08, TASK_BULLY_V3_THRESHOLD_VALIDATION_V1)**: `same_max_distance`
  stays 0.055 (`bully-cousin-thresholds-v3`). With `family` removed from both sides, the self-pair
  composite is max 0.0250 (p95 0.0142), and 0.026 would be the right band in isolation. But the blind
  path (`probe_signature`) keeps the truth-strip asymmetry, so 68/100 blind self-pairs compose above
  0.026 and fail the identity control. Lowering the band is valid only after the blind path is
  symmetric. Evidence: `reports/bully_v3_threshold_validation/t1_same_band/t1_summary.json`.
  SAME-band precision is ~26% at every cut-off; 43 of the 45 not-related SAME pairs at 0.026 are
  evidence twins, so the false-SAME rate is label noise, not the threshold.
- **Still open**: 558/988 probes retrieve no truth-related candidate at all (the semantic axis's
  k=8 pool and the family axis, which is dead for probes because the probe's family is stripped
  to its source-class fallback, cap cross-source reach).
#### Why

A scorer that shares its inputs with the thing it scores stops measuring the engine and measures
the overlap. Here the embedder's job became string-matching the answer key, which is why the
leaky numbers looked strong and why they picked the wrong embedder. Recording the blind numbers
and pinning the cross-class tests as strict-xfail keeps the real gap visible until a corpus with
field values gives the engine actual behavior to compare.

This limitation applies to the retained offline discovery and evaluation paths. The autonomous hunt CLI and orchestrator have been retired.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-granite-8b-mxfp8-tool-garbling -->
##### oMLX granite-4.1-8b-mxfp8 emits U+200B and splits names when tools are present (RESOLVED — no seat aliased)

- **ID**: OMLX-GRANITE-8B-MXFP8-GARBLE-001
- **Status**: RESOLVED (2026-11-09, operator-approved): the `granite4.1:8b-ctx8k` alias is removed
  from `omlx-general` and `omlx-security` too, so no seat is served by the conversion. Trigger: the
  security-reviewer tool set grew the hunt tools (`hunt_status`/`hunt_leads`/`hunt_case` take a
  12-hex job id); direct to oMLX the model wrote `"job_id": "hunt- c6b38fef36aa"` inside a
  text-form `<tool_call>` with malformed JSON and no native `tool_calls` (0/4 exact; the streamed
  request returned empty), while the seat's own Ollama GGUF returned native tool calls with the
  exact id 4/4. Through Open WebUI after the change: tool-call ids exact 8/8. Evidence:
  `docs/HUNT_P1_RESULTS_20261109.md`. Earlier history: MITIGATED (2026-10-17). The `granite4.1:8b-ctx16k` seat tag is no longer aliased onto
  the conversion in `omlx-general` or `omlx-reasoning`, so auto-documents, auto-video and
  auto-image are served by the Ollama GGUF. The `granite4.1:8b-ctx8k` alias (compliance fan-out
  and security lanes) is kept: probed clean with those lanes' own tool sets.
- **Symptom**: with tools in the request, the nightmedia `granite-4.1-8b-mxfp8` MLX conversion
  puts U+200B inside paths it repeats (`/app/​data/​generated/…`) and mangles names and arguments
  (`create_ powerpoint`, `volume..xlsx`, `file_name` for `file_path`). Seen as a Download line in
  the answer and as unknown-tool and missing-file errors in WFE documents rows (campaigns
  `wfe_documents_*_20261016`, all void).
- **Evidence**: a logging proxy between the pipeline and oMLX shows the character in the raw SSE
  deltas, so it is not the pipeline. Replaying the captured request
  (`tests/wfe/fixtures/granite8b_mxfp8_zwsp_hop2_request.json`) direct to oMLX: 10/10 corrupted
  (stream and non-stream, any `tool_choice`); the same request with tools removed: 10/10 clean;
  Ollama `granite4.1:8b-ctx16k` and `granite4.1:30b-ctx96k`, and oMLX `granite-4.1-30b-4bit`:
  10/10 clean. With auto-research's or auto-compliance's tool set the conversion is also 10/10
  corrupted; with tools-specialist's, security-reviewer's or auto-security's tool set, or with no
  tools, it is clean, so the trigger depends on the tool set.
- **Probe**: `uv run python scripts/wfe_garble_probe.py <request.json> --engine omlx --model
  granite-4.1-8b-mxfp8 -n 10 [--workspace <id> | --no-tools]`.
- **Guard**: `tests/unit/test_wfe_garble_probe.py` fails if `config/backends.yaml` aliases any id
  onto `granite-4.1-8b-mxfp8` outside the probed set. Re-probe, then update that set and this
  entry, before adding an alias.
- **Do not** re-add a shadow-shift of the 8b seat tags for coexistence without that evidence.

#### Why

A coexistence optimisation (serving the seat from oMLX) silently changed model output for the
tool-using lane, and the symptom looked like model weakness. Recording the proxy-level evidence
and a one-command probe, and failing a test when the alias returns, keeps the next shadow-shift
from repeating it.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-ollama40-model-store -->
#### Ollama 0.40 model store — v2 manifests, hidden llamacpp builds, and the safe blob-deletion reference set (2026-10-28)

- **ID**: P5-OLLAMA-STORE-001
- **Status**: OPEN. The store layout is engine behaviour, not a Portal defect; what has to hold is the reference-set rule below.
- **Description**: Ollama 0.40 keeps tag manifests in BOTH stores: `manifests/` (v1 layout, regular files) and `manifests-v2/` (0.40, every entry a symlink into `blobs/`). 50 of the 104 tags `ollama list` shows have their only manifest in `manifests-v2/`, so a walk of `manifests/` alone sees about half the installed tags (measured 2026-10-28). The engine also writes hidden engine builds at `manifests/registry.ollama.ai/library/llamacpp/<sha>` that `ollama list` never shows — four on this store, carrying their own weights blobs of 2.3–18.4 GiB each. `<sha>` is the config-blob digest of the tag the build was made from; when the source tag is removed the build is orphaned and is not pruned on restart — all four builds here are orphaned (each `<sha>` names an existing config blob, and no installed tag in either store has that config digest), and they outlived the 2026-10-28 11:00 daemon restart, the oldest dating from 2026-10-06.
- **Impact**: any blob-deletion pass that walks `manifests/` alone takes half the installed tags — and every blob only they name — for garbage. A manifests/-only walk deleted a live tag's weights on 2026-10-28 (rebuilt the same hour). The hidden llamacpp builds are a second blind spot: a tag-only reference set never sees their weights at all, and no restart reclaims them, so they accumulate.
- **Mitigation**: the safe reference set for any blob deletion is the union of (a) every `FROM /…/blobs/sha256-…` line in `ollama show <tag> --modelfile` for each installed tag — tag-to-blob facts taken from Ollama itself — and (b) every digest named by any manifest file in BOTH stores. That union is what the tooling encodes: `scripts/model_upstream.py` deletes a blob only when `ollama show` and both manifest stores leave it unnamed (refcounted delete), feeding the models component of `scripts/check_updates.py` and the weekly replace in `scripts/model_autoupdate.py`. Tags that differ only by a baked `num_ctx` (`-ctxNk`) share one weights blob (verified across the gemma4 26b, granite4.1 30b and qwen3-coder 30b families), so per-tag size accounting double-counts and tag-similarity heuristics are unsafe.
- **Evidence**: 2026-10-28 on the data01 store: `manifests/` = 58 regular files (54 tags + 4 llamacpp builds), `manifests-v2/` = 58 entries, all symlinks into `blobs/`; `ollama list` = 104 tags, of which 54 resolve in `manifests/` and 50 only in `manifests-v2/`, none unaccounted; each llamacpp filename exists as a 665–1160-byte config blob in `blobs/` while matching no installed tag's config digest; orphan mtimes 2026-10-06 through 2026-10-09 against daemon start 2026-10-28 11:00.

#### Why

Deletion is the one store operation that cannot be undone quietly: the file that goes missing is the weights blob behind a tag the operator still runs. 0.40 split the manifest store without changing the walk that every existing cleaner had hard-coded, so a v1-era reference set is silently half-sized, and the hidden llamacpp builds are a second blind spot on top of it. Deriving the safe set from `ollama show` plus both stores is the only union that names every live byte; anything smaller eventually deletes something live, as the 2026-10-28 deletion showed.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-engine-core-stack-holds -->
- **ID**: P5-ENGINE-CORE-001
- **Status**: OPEN. Recorded 2026-11-19 from the round-3 installer run and a resolve reproduction against scratch copies of the three engine venvs.
- **Description**: The music, mflux and video-mlx installers hold each engine's core stack (torch, transformers, diffusers, huggingface-hub, numpy, mlx*) at the versions `uv pip freeze` reports for that venv, and apply sweep fixes only where the flagged version is the one installed there. The advisories the sweep flags against the held core therefore remain open until an operator deliberately bumps the engine: music holds `torch==2.10.0` (`GHSA-rrmf-rvhw-rf47` / `PYSEC-2026-139`, fixed 2.13.0) and `transformers==4.57.6` (`GHSA-xrqw-3rrv-vx5w` / `PYSEC-2026-3929`, fixed 5.10.0; an OSV query on 2026-11-19 returned 11 advisories for that version); video-mlx holds `transformers==5.3.0` (same advisories, fix 5.10.0; 5 advisories per OSV). mflux holds nothing vulnerable (torch 2.13.0 and transformers 5.16.1 already satisfy the fixes). Music additionally holds `mlx==0.30.6` from the ACE-Step lock, which contradicts the `mlx-audio==0.6.6` MiniMax fallback (requires `mlx>=0.32.4`): the installer refuses it loudly and leaves the fallback uninstalled.
- **Used by Portal**: yes. `scripts/engine_install_plan.py` builds each installer's pip plan; `scripts/lib/services.sh` applies it for `install-music`, `install-mflux` and `install-video-mlx`.
- **Mitigation**: an operator picks a maintenance window, checks the ACE-Step/ltx-2/mflux engine locks, and bumps the core stack as a deliberate engine change (not a sweep remediation), then re-runs the installer. Until then the music MiniMax fallback errors at job time (the worker catches the ImportError) and the torch/transformers advisories stay open in the held versions.

#### Why

Round 3 proved the hold discipline works — services stayed loaded and core upgrades were refused — but its refusal list mixed advisories from other environments into each engine. Anchoring the plan in the installed venv makes the refusal list per-engine and truthful; the cost is that the remaining core advisories are now explicitly held rather than silently fixed, which is the deliberate tradeoff of not taking a live service down.
<!-- /WIKI:GENERATED -->

<!-- WIKI:GENERATED unit=unit-known-limitations-npx-cache-transitives -->
- **ID**: P5-NPX-CACHE-001
- **Status**: OPEN. Recorded 2026-11-19 from the 19:20 CST sweep (`~/.portal5/security/security_sweep_20261119.md`) and a read of every cache's root `package.json` under `~/.npm/_npx`.
- **Description**: The sweep counts only the npx caches a current `config/portal.yaml` pin can launch: `_split_npx_caches` matches each cache's root dependency set against the pins' name + exact version (a floating pin matches by name), skips the rest, and the report's Inventory block lists every skipped cache with its root spec. On this host the three pins (`@modelcontextprotocol/server-filesystem@2.4.0`, `mcp-docker-server@1.0.1`, `@upstash/context7-mcp@4.7.3`) map to six caches and seven are skipped. Two pinned sources sit at the npm registry `latest` and still resolve CRITICAL transitives into their caches — `mcp-docker-server@1.0.1`: `proxy-addr 2.0.7` (GHSA-jqcg-44mw-7w3h, fixed 2.0.8) and `protobufjs 7.5.4` (GHSA-xq3m-2v4x-88gg, OSV lists 6.11.6); `@upstash/context7-mcp@4.7.3`: `proxy-addr 2.0.7` via express 5 (same GHSA). No newer upstream release exists to bump (registry `latest` equals each pin, checked 2026-11-19), so these stay open until upstream moves. Excluded from the count by the filter, recorded here so the exclusion is not silent: the two `promptfoo@^0.121.17` caches carry `mongoose 9.7.1` (GHSA-pcrw-h46h-c93h), `simple-git 3.36.0` (GHSA-x6jw-m9v5-85vh) and `@simple-git/argv-parser 1.1.1` (GHSA-v5rq-49vh-5v5c); promptfoo is the dev-only eval CLI (`pyproject.toml` dev extra), launched by an operator rather than a portal pin, so its caches leave the sweep's count with it.
- **Used by Portal**: yes — the pins are the `filesystem`, `docker` and `context7` MCP fleet services; the filter is the sweep's own inventory step.
- **Mitigation**: bump a pin when upstream publishes past the vulnerable transitives: the sweep re-counts a cache the moment a pin's name+version matches it, and the superseded cache drops out with the old pin. The promptfoo dev caches ride the dev-only eval lane; if evals ever become a production path, pin the CLI there and the same filter picks its cache up.

#### Why

Round 2 pinned the npx MCP sources so a cache can be attributed to the pin that creates it, but the floating-era leftovers kept the sweep counting advisories nothing on this host launches. Matching cache to pin inside the sweep — the one mechanism that already reads the pin inventory — fixes the count without adding a prune job, and the skipped-cache listing keeps the exclusion auditable instead of hiding it.
<!-- /WIKI:GENERATED -->

---

<!-- WIKI:GENERATED unit=unit-known-limitations-omlx-qwen38-oq4e-mtp-runaway-reasoning -->
###### oMLX `Qwen3.8-27B-oQ4e-mtp` side-car — runaway reasoning on the auto-coding prompt (MITIGATED; other seats unaudited)

- **ID**: P5-OMLX-QWEN38-MTP-001
- **Status**: Mitigated for the auto-coding base seat by routing it to its evaluated Ollama GGUF. The oMLX prompt divergence has a per-model parity fix, but the oMLX arm has not been requalified on the seat's real-use workload.
- **Original live comparison** (2026-11-27, auto-coding prompt, seat sampling 1.0/0.95/20/0/presence 0, max_tokens 12000, no tools): Ollama GGUF finished with `stop`, 4,699 tokens, 29 reasoning lines, and a 17.6k-character answer. oMLX `Qwen3.8-27B-oQ4e-mtp` finished with `length` on 7/7 runs, returned empty content, and degraded reasoning; a 6-run presence-penalty 0.0 vs 1.5 comparison did not help. QAT `s4-auto-coding-core` through OWUI generated 8,346 then 31,312 tokens before the 900-second Pipeline cap.
- **Root cause and mitigation**: the checkpoint's chat template defaults unset `reasoning_effort` to `xhigh`, unlike Ollama's renderer (169 vs 131 prompt tokens). With `chat_template_kwargs.reasoning_effort=medium`, the same prompt finished 3/3, with 8,144 median tokens at 38 tok/s; raw `/v1/completions` with the byte-exact Ollama prompt finished 3/3 at 6,774 median tokens and 38 tok/s. Per-model `reasoning_effort_default: medium` now covers every declared Qwen3.8-27B checkpoint. This corrected the prompt divergence but did not change the prior auto-coding seat decision. Full analysis: `docs/findings/QWEN38_MTP_RUNAWAY_ROOT_20261127.md`.
- **Template audit (2026-11-27, `/Volumes/data01/omlx-models/*/chat_template.jinja`)**: only the Qwen3.8-27B* checkpoints carry the `xhigh` default — `Qwen3.8-27B-oQ4e-mtp`, `Qwen3.8-27B-4bit`, `Qwen3.8-27B-opencode-adapted`, `Qwen3.8-27B-pi-adapted`. Qwen3.5-9B-oQ4e-mtp, the gemma-4 and Nemotron conversions, Laguna, Tongyi, VulnLLM-R and the Inkling checkpoints do not (Inkling's `reasoning_effort` is a float knob, not a string tier — a blanket default in the request builder would break those seats, which is why the parity tier is per-model config).
- **Fix**: per-model `reasoning_effort_default: medium` in `config/backends.yaml` on every declared entry of an affected checkpoint (`Qwen3.8-27B-oQ4e-mtp` in `omlx-coding`, `omlx-general` and `omlx-reasoning`, the `:opencode`/`:pi` LoRA profiles, and `Qwen3.8-27B-4bit`). `portal/platform/inference/router/validation.py` `_inject_omlx_options` applies it at the lowest precedence: a caller top-level `reasoning_effort`, a caller-supplied `chat_template_kwargs` effort, an explicit caller `"none"`, and a seat-declared workspace `reasoning_effort` all win; models without the template default get nothing. No model names in Python.
- **Routing**: `auto-coding`'s base seat now resolves to `ollama-coding` and its evaluated `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` tag. The oMLX ctx96k alias was removed from `omlx-coding`; the bare-tag alias remains for `auto-coding::qwen38coder`. `general-fast`/`general-deep` (through their `auto-daily` aliases) and `auto-compliance` keep their existing routes.
- **Other unaudited aliases** to this oMLX side-car: `auto-daily::deep` (`general-deep`), `auto-coding::qwen38coder`, `auto-reasoning::deep`, `compliance-mapping::qwen38`, `compliance-council-qwen38`, and `bench-qwen38-cad`. `auto-coding::heavy` and `auto-spl` address the same oMLX model directly and are also unaudited for this prompt failure. `auto-compliance` remains unchanged and has prior live proof on this model.
- **Guarded by**: `test_omlx_coding_outranks_ollama_coding` and `test_parity_default_and_precedence` in `tests/unit/test_omlx_backend.py`.

#### Why

The 2026-11-27 run exposed two separate decisions: the oMLX side-car's runaway was caused by the template's implicit `xhigh` effort, while the auto-coding seat was actually won by the Ollama GGUF on real-use work. The per-model `medium` default fixes the prompt divergence, but the 3/3 same-prompt completion probe does not replace a seat evaluation. `auto-coding` therefore stays on the evaluated GGUF; the remaining aliases stay in place for their current workspaces and remain unaudited for this failure mode unless listed as live-proven above.
<!-- /WIKI:GENERATED -->
