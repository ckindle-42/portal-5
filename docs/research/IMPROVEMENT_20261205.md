# Continuous-improvement research — 2026-12-05

**Method.** This lane starts from the code, not from a model list. Section 1 is a code walk
of the Pipeline and every enabled module at HEAD (`f91228531`), written first. Sections 2–5
tie every outside finding to a file or function in that map, or say plainly that it changes
nothing. The model/engine/seat dimension was covered the same day by
`docs/research/LANDSCAPE_20261205.md`; that survey is cited where it already holds dated
evidence and is not repeated. Every outside claim carries a dated link; publisher numbers are
labelled as theirs. Nothing here was run against the live stack — each candidate names the
live check that would prove it.

Companion survey (seats, engines, harnesses): `docs/research/LANDSCAPE_20261205.md`.

---

## 1. Code-walk map (HEAD `f91228531`, read 2026-12-05)

### 1.1 Pipeline — `portal/platform/inference/` (~28.7k lines)

The Pipeline is the product: an OpenAI-compatible FastAPI service that Open WebUI (and the
Anthropic SDK via `/v1/messages`) talk to; it resolves a workspace, admits it against host
memory, and drives a tool loop against local engines.

| Concern | Files (lines) | What it does |
| --- | --- | --- |
| Entry | `router_pipe.py` (189) → `router/app.py` (77) → `router/handlers.py` (1,868) | Back-compat shim; FastAPI app; `chat_completions`, health, models, metrics endpoints |
| Intent routing | `router/routing.py` (1,225) | Layer 1 LLM classifier `_route_with_llm` (grammar-enforced JSON via the router seat, ~1 s timeout, temperature 0); Layer 2 weighted-keyword `_detect_workspace`; specialist-intent, router-handoff, pre-layer-claim detectors; variant inference. Config: `config/routing_descriptions.json`, `config/routing_examples.json` (44 examples) |
| Pre-dispatch injection | `router/preinject.py` (832) | System-prompt append, temporal context, attached files, persona resolution, vision fallback, text-seat image reroute |
| Context injection | `router/context_inject.py` (287) | Read-only memory recall + retrieved-context injection; fire-and-forget high-precision memory write-back (`memory_writeback_all` per workspace for aggressive mode) |
| Concurrency | `router/concurrency.py` (299) | `RequestSlot`, per-workspace semaphores, per-API-key semaphores; no per-user fairness (KNOWN_LIMITATIONS `P5-ROAD-031`) |
| Admission / memory guard | `load_guard.py` (3,568) | oMLX ceiling as host oracle, unload-to-measure, `LOAD_GUARD_CEILING_GB` fixed budget, refusal counters by raise site |
| Placement | `router/placement.py` (310), `router/parallel_seat.py` (216), `router/seat_fit.py` | Hot-seat protection (`hot_seat_protect_s`), parallel-seat batching semantics, seat-fit report |
| Streaming | `router/streaming.py` (3,663) | `_stream_from_backend_guarded_impl` (351 L, 67 br), `_tool_loop_frames_impl` (837 L, 144 br — the largest function in the repo); reasoning passthrough/promotion; text tool-call salvage (`router/text_tool_calls.py`, 375); in-band error closing; `[DONE]` discipline; exec-audit frames |
| Non-streaming | `router/non_streaming.py` (1,957) | `_try_non_streaming` (754 L, 102 br); chains (`resolve_hop_target`, per-hop backend resolution and settings reapply); empty-answer retries; client-tool settlement; council |
| Council | `router/council.py` (1,600) | Isolated reviewers, code-computed quorum, synthesis only after the deterministic result; speed flags (`early_quorum`, `single_model`, `decompose`, `progress`) all default off |
| Context budget | `router/context_budget.py` (291), `router/truncation.py` (96) | Byte-estimated prompt fit (no tokenizer); oldest-tool-results-first cut with head + marker; system prompt, tool schemas and latest user turn never cut; refusal in band when it still cannot fit |
| Tools | `router/tools.py` (699), `router/tool_repeat.py` (497), `tool_registry.py`, `mcp_http.py` | Dispatch, explicit-required selection (model may only force a tool the user named), tool-result carry (excerpt + identifiers + code), per-turn repeat guard, MCP fleet client |
| Tool preselect | `tool_preselect/` (config, preselector, parser, prompts, metrics, cli_probe) | Opt-in small-model tool ranking (default `MiniCPM5-1B`); two-level opt-in (global env flag AND per-workspace block), default OFF; metrics + CLI probe exist |
| Fallbacks | `router/capacity_fallback.py` (202), `router/no_answer.py` (175), `ollama_native.py` (737) | oMLX capacity recovery (free idle residents, retry), chat-UI dead-end answers, native `/api/chat` transport answering `/v1` shape |
| Safety | `router/safety_guard.py` (721) | Output-side guard; **no input-side prompt-injection filter exists** (ROADMAP `P5-FUT-PROMPT-GUARD-INLINE`, unimplemented) |
| Compat / misc | `router/anthropic_compat.py` (365), `router/embeddings.py` (328), `router/download_links.py` (529), `router/compliance_quotes.py` (129), `router/eval_gate.py` (202), `router/power.py` (431), `router/trace.py` (1,280), `router/metrics.py` (549), notifications (`notifications/*`) | `/v1/messages`, embeddings surface, published links, quote filter, WFE scopes, power/energy metering, `portal trace`, Prometheus, alert channels |

### 1.2 Platform services the Pipeline leans on

- **Agent loop core** `portal/platform/agent/` — discipline-agnostic bounded loop (goal →
  decide → execute → fold; budgets; honest blocked outcomes; wiki write-back proposals).
  Module-independent by the AO inversion guard (`docs/AGENT_LOOP.md`).
- **Memory** `portal/platform/memory/memory_mcp.py` (:8920) + `graph_memory.py` — temporal
  knowledge graph over LanceDB: `remember` extracts entities/relations on write; `recall` is
  vector-seeded then relation-expanded; graph tools (`graph_recall`, `neighbors`,
  `entity_timeline`). Recall cosine floor 0.60 (measured by the memory recall-floor probe).
  No fact invalidation/supersession exists (grep at HEAD: no `invalid_at`/`supersed*` logic).
- **Retrieval substrate** `portal/platform/retrieval/` — chunking, page rendering, VL client,
  LanceDB store, fusion; consumed by RAG and compliance as separate compositions.
- **RAG MCP** `portal/modules/research/tools/rag_mcp.py` (:8921) + `rag_multimodal.py` —
  multimodal `kb_search` (RRF fusion of text-chunk and page-image retrieval; EG2 :8946
  embeddings, Qwen3-VL rerank :8942), KB lifecycle tools. `kb_search` is single-shot and
  stateless — no query rewriting or follow-up resolution (KNOWN_LIMITATIONS `P5-VL-RETR-002`
  names this "an absent capability, not a tuning gap"). Confirmed at HEAD: no
  rewrite/follow-up/history handling in `rag_multimodal.py`.
- **Embedder** (:8946, EmbeddingGemma 2, host) — the single embedder for memory, RAG and
  compliance retrieval.

### 1.3 Modules (`config/portal.yaml` `modules:` — 19 toggles, `eval` off)

Recent activity (commits touching each module tree since 2026-10-15, from `git log`): security
865, orchestration 247, media 62, compliance 50, cad 22, coding 19, research 12, documents 10,
binary_research 8, others ≤6. Security and orchestration are where the last two months of
engineering went; media/compliance had recent overhauls that are still current.

| Module | Purpose | Main entry points | Users do | Weak / missing (in-repo evidence) |
| --- | --- | --- | --- | --- |
| security | Defensive investigation: review service, investigator, hunt, bully red-vs-blue eval, exec_chain scenarios | `core/investigator/loop.py` (2,046; bounded reads, evidence render, case/finding/step verdicts, `_fit` drop-only compaction), `core/hunt/*` (notables: scoreboard/behaviours/relate/inventory/sample/spine), `core/exec_chain.py` (4,194), `tools/review_mcp.py` (:8943 host), detections/mitre/proxmox MCPs | Ask for a hunt in chat, get an investigated case with a three-challenger review | Citation provenance: a challenger vote does not require cited event ids to exist in tool output (LANDSCAPE §4.2 borrows this rule; not yet enforced). Redteam probe → control-framework evidence mapping does not exist |
| orchestration | Jarvis: personal task runner with planner/worker/queue | `planner.py` (JSON task plans, bites ≤64, deterministic acceptance checks), `worker.py`, `queue.py`, `jobs.py`, `escalate.py`, `personal_runner.py`, git MCP (:8950, confirm-gated) | Delegate multi-bite tasks from chat/Telegram | Plan repair loops and per-bite model choice exist; independent-bite parallelism limited by single-engine memory (by design, `parallel_seat.py`) |
| media | MLX-native generation on the host layer | `mflux_mcp.py` (:8933; FLUX.2/3 klein, Qwen-2.1, Z-Image roster), `video_mlx_mcp.py` (:8935; LTX-2.5 + Wan2.2 fallback), `tts_mcp.py` (:8916→host :8918), `whisper_mcp.py` (:8915), `music_mcp.py` (:8912; ACE-Step 1.5 + MiniMax-Music3 fallback), `_jobs.py`/`_admission.py` shared async-job + Tier-1 admission pattern | Generate images/video/music/speech; transcribe | Roster is current (overhaul shipped recently); memory admission through the Pipeline exists. Nothing weak found in the module itself; engine-side items live in LANDSCAPE |
| compliance | NERC CIP compliance reasoning (V6 architecture: typed policy graph, org graph, vocabulary bridge, sealed listwise council, docling+BM25 substrate) | `tools/compliance_mcp.py` (2,346; also OLIR-style crosswalk + OSCAL catalog **import**), `core/reader.py` (1,617; bilateral-corpus reading), `core/mapping_store.py` (SME-approved requirement→document mappings; labelled examples as a by-product), `core/repository.py` (1,649) | Ask whether a procedure satisfies a CIP requirement; get cited readings | V6 measurement gates pending live run (KNOWN_LIMITATIONS `V6-COMPLIANCE-MEASUREMENT-PENDING`). No OSCAL **export** of assessment results (import only, `compliance_mcp.py:83-89,535-542`) |
| research | Web research, RAG, browser | `tools/web_search_mcp.py` (:8922; Brave/SearXNG, `web_search`/`web_fetch`/`news_search`), `tools/browser_mcp.py` (:8923; Obscura wrapper with allowlist/audit), `rag_*` above | Search, fetch, browse, ask the KB | No iterative research loop (all tools are one-shot; the model can chain them via the tool loop, but there is no bounded search→reflect→refine harness); `kb_search` single-shot (above) |
| cad | Parametric CAD | `tools/b123d_bridge.py`, `scad_emitter.py`, `mesh_validator.py`, `cad_render_mcp.py` (:8926) | Generate/validate/render parts | Niche; recent commits active; no gap named in-repo |
| coding | Code execution sandbox | `tools/code_sandbox_mcp.py` (1,539; DinD :8914, privileged — KNOWN_LIMITATIONS `P5-ROAD-SEC-001`) | Run Python/bash, tests | Privileged DinD is a documented, accepted tradeoff on macOS; hardened Linux deployments are the named risk |
| documents | Office document creation | `tools/document_mcp.py` (1,262; docx/pptx/xlsx via python-docx/pptx/openpyxl) | Create reports/slide decks/spreadsheets into the workspace | Creation only; reading/analysis of user documents flows through RAG/compliance docling paths, not this module |
| data | Data MCP (:8939) | `tools/data_mcp.py` | Query/tabular work | Small; no gap named in-repo |
| detection | Sigma detections | `tools/detection_mcp.py` (:8932; convert/validate Sigma) | Author/convert detections | Small |
| icsot | ICS/OT (:8936) | `tools/icsot_mcp.py` | OT protocol/reference work | Small |
| netforensics | Network forensics (:8941) | `tools/netforensics_mcp.py` | PCAP/flow analysis | Small |
| vulnintel | Vulnerability intelligence (:8934) | `tools/vulnintel_mcp.py` | CVE lookups | Small |
| binary_research | Binary analysis harness | `harness/` (verifiers, tools, policy, llm), `tools/binresearch_mcp.py` (:8930) | Scaffolded binary RE with verifiers | Small, harness-shaped |
| general | Shared MCPs | filesystem/fetch/docker (IDE-only) | File/URL/Docker access | `expose_to_pipeline: false` by design |
| eval / music / security_redteam | Bench lanes (off or campaign-scoped) | `eval/persona_matrix/`, `music_mcp.py` default tool off | Eval sweeps, music, red generation | N/A |

### 1.4 Hot spots (complexity census, run 2026-12-05)

`python3 scripts/complexity_report.py`: 573 god functions; the Pipeline owns the top two —
`_tool_loop_frames_impl` (837 L, 144 branches) and `_try_non_streaming` (754 L, 102 branches),
plus `_stream_from_backend_guarded_impl` (351 L, 67 br) and `_run_request` (412 L, 60 br).
Any enhancement inside these must go in new helpers (complexity gate is a ceiling), and the
loop guards (`tool_repeat.py`, `text_tool_calls.py`, `context_budget.py`) already exist as
exactly that pattern. Security's `exec_chain.py` (1,954-line SCENARIOS data literal) and
`cli.py`'s 583-line parser are module-side hot spots.

---

## 2. Findings by area

Each candidate: what it is, the Portal files it changes, user value, cost/complexity, risks,
the live check that proves it, and whether it adds or removes code. Files named exist at HEAD.

### 2.1 Pipeline — intent routing

**State of the art.** The open routing world is in a measurement-crisis phase: a common-
interface evaluation of four open routers across four benchmarks (arXiv, 2026-07-28,
https://arxiv.org/html/2608.14641) found three of four routers emit constant or near-constant
tier assignments and that "observed gains track selected-tier composition more closely than
demonstrated task-specific targeting"; LLMRouterBench (ACL Findings 2026,
https://aclanthology.org/2026.findings-acl.1881/) re-evaluated 10 routing baselines over 400k
instances and found "several recent approaches, including commercial routers, fail to reliably
outperform a simple baseline"; RouterArena (ICLR 2026, https://routeworks.github.io/) exists
to standardize this. The most complete architecture in the space is the vLLM Semantic Router
(paper June 2026, https://arxiv.org/html/2603.04444v4; repo https://github.com/vllm-project/semantic-router):
thirteen heterogeneous signals — sub-millisecond heuristics and small neural classifiers —
composed by boolean decision rules, with safety plugins and an episodic-memory gate.

**Gap: level.** Portal's two-layer design (weighted keywords, then a ~1 s grammar-constrained
LLM classifier, then deterministic fallback) is philosophically the same "compose cheap
signals, degrade safely" pattern, and the 2026 benchmark evidence suggests that is the right
call — content-blind baselines are hard to beat. What Portal lacks is the middle signal class:
an embedding-similarity lane between keywords and the LLM call, although the platform already
runs a resident embedder (:8946) for everything else.

**Candidate R1 — embedding-similarity router lane (Layer 1.5).**
- Files: `portal/platform/inference/router/routing.py` (insert a scored lane before
  `_route_with_llm`), `router/embeddings.py` (client exists), `config/routing_descriptions.json`
  (descriptions become the embedded intents, cached with an mtime key).
- Value: sub-100 ms workspace resolution for clear cases; the LLM classifier stays for the
  band below a confidence floor — or is retired later if the lane wins, which is the
  code-removal upside.
- Cost: small — one cosine search over ~30 workspace descriptions and a config knob; no new
  model (EG2 is resident).
- Risks: description embeddings may not separate the similar workspaces keywords already
  struggle with (that is why Layer 1 exists); adds a third code path to a file with hard
  fallback semantics.
- Live check: the 44 rows in `config/routing_examples.json` replayed through the live router
  with Layer 1.5 on/off; agreement rate and per-lane latency from `_router_layer_total`.
- Adds a little code; enables removing the LLM call later if measurements agree.

**Candidate R2 — no router-replacement project (documented no).**
The same 2026 evaluations that motivate R1 argue against importing a trained router
(RouteLLM/matrix-factorization or a semantic-router deployment): their gains are demonstrated
against cost-tier pools, not workspace/tool routing, and the measurement papers' own
recommendation is to report fixed-tier baselines first. Portal's keyword layer *is* that
baseline. Files changed: none.

### 2.2 Pipeline — tool loop and tool catalog

**State of the art.** Progressive tool discovery is now standard guidance: the MCP client
best practices (modelcontextprotocol.io, 2025-06-18 spec page,
https://modelcontextprotocol.io/docs/2025-06-18/develop/clients/client-best-practices)
recommend a `search_tools` meta-tool with a switch threshold of 1–5% of the context window,
and Anthropic ships server-side tool search (regex/BM25 variants, docs read 2026-12-05,
https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool) with the
stated rule of thumb that selection accuracy degrades past 30–50 tools. The published
measurement (Arcade Tool Recommendation, arXiv 2026-10-16, https://arxiv.org/html/2610.23707)
adds the boundary condition: against 8,200 tools, fused retrieval beats BM25 on completeness
(45.2 vs 28.8 Completeness@10), but "on 14 short lookups against catalogs of 8–37 tools,
recommendation increased input by a median 22.0%" — for small catalogs, search costs more
than the list. Semantic tool discovery (arXiv 2026-03-19, https://arxiv.org/abs/2603.20313)
shows ~99.6% tool-token reduction at K=3–5 on large catalogs; Hi-RAG (Expert Systems,
2026-06-30, https://doi.org/10.1111/exsy.70341) adds hierarchical MCP Type-Service-Tool
retrieval.

**Gap: level, with one unproven surface.** Portal routes tools by workspace allowlist
(`_resolve_persona_tools`), so every seat sees a small catalog — the Arcade evidence says that
is correct and that a tool-search layer would *hurt*. The unproven surface is the existing
`tool_preselect/` subsystem: built, metered, default OFF, with no published live comparison.

**Candidate T1 — turn tool_preselect into a threshold-gated policy, then measure it once.**
- Files: `portal/platform/inference/tool_preselect/config.py` (add a definition-bytes
  threshold alongside the two-level opt-in), `router/workspaces.py` (`_workspace_tools` —
  compute the offered-tool definition size it already assembles), `tool_preselect/metrics.py`
  (counters already exist).
- Value: decides with one instrument whether preselect ever pays; if it does not, the honest
  end state is the subsystem stays off with evidence, or is retired later (code removal).
- Cost: small — a threshold check plus one measured run using the existing `cli_probe.py`.
- Risks: none to production (opt-in stays); the risk is spending a live run on a feature the
  catalog sizes say cannot pay — per the MCP threshold rule, Portal's per-workspace sets are
  almost all below it.
- Live check: WFE tools-specialist suite plus `tool_preselect/cli_probe.py` on the two
  largest-catalog workspaces, on/off, comparing hop counts, selection accuracy and
  definitions-bytes sent.
- Adds a little code now, can remove the subsystem later.

**Candidate T2 — parallel dispatch of independent tool calls within one hop.**
- Files: `portal/platform/inference/router/streaming.py` (`_dispatch_hop_tool_calls`, line
  ~1094; the loop's own docstring: calls are dispatched "one at a time, in emitted order
  (dependent calls must see each other land)").
- Value: hops that fan out (hunt evidence reads, multi-KB searches) stop serializing behind
  the slowest MCP call.
- Cost: moderate — dependency detection (argument-to-previous-result reference check),
  bounded concurrency per request, results re-associated in emitted order.
- Risks: this is inside the #1 god function, so it must land as a helper; MCP servers that
  are themselves serial (the VL reranker's one-lock queue, KNOWN_LIMITATIONS
  `P5-VL-RETR-001`) gain nothing, so the win is workload-dependent; ordering bugs here corrupt
  conversations.
- Live check: `./scripts/smoke_stream.sh` (mandatory), then a two-tool workspace latency A/B
  against the live stack with `portal5_tool_loop_hops` and response-time histograms.
- Adds code (contained).

### 2.3 Pipeline — context management in long loops

**State of the art.** 2026 consolidated two positions. (1) Drop-only eviction is competitive
and faithful: CliffCompaction (arXiv 2026-09-22, https://arxiv.org/abs/2609.26779) keeps
compaction faithful by "only truncating or dropping content, never rephrasing", and the
Claude context-engineering cookbook (2026-03-20,
https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools)
calls tool-result clearing "the safest, lightest-touch" technique. (2) Summarization beats
both full context and pure pruning *when it works*: a 50-task enterprise MCP benchmark
(arXiv 2026-06-08, https://arxiv.org/html/2606.10209) measured full context 71.0%, prune-to-
last-5 79.0%, prune+summarize 91.6% complete itemization at +3.4% tokens; but Source-Judged
Compaction (arXiv 2026-10-14, https://arxiv.org/abs/2610.20927) found 83% of failed runs in a
widely used compressor trace to summary entries no environment output supports, and the EMNLP
2026 survey (https://aclanthology.org/2026.emnlp-main.2396.pdf) organizes the failure modes.
Deep Agents (LangChain blog, 2026-01-28, https://www.langchain.com/blog/context-management-for-deepagents)
adds the middle mechanism: offload oversized tool results to a filesystem with a preview and
re-read on demand.

**Gap: aligned with the safe half, missing the measured half.** Portal's `router/context_budget.py`
is drop-only (oldest tool results cut, head + marker, system prompt and latest user turn
protected) and the security investigator has its own structured eviction
(`portal/modules/security/core/investigator/loop.py` `_fit`, line 687: complete recent turns
kept, oldest exchanges compacted a block at a time, in budget quarters). Both are
CliffCompaction-aligned. What no Portal loop does is *summarization with a source check* —
and the 2026 evidence says that is the only version of summarization worth trying.

**Candidate C1 — source-judged summarization trial in the investigator, not the Pipeline.**
- Files: `portal/modules/security/core/investigator/loop.py` (a summarizing step beside
  `_fit`, replacing evicted tool blocks with a summary whose every line must cite a row the
  tools returned — the same provenance rule the render layer already enforces via
  `shown_in`/`check_values`), optionally `core/investigator/evidence_splunk.py` for row ids.
- Value: long hunts keep working-set awareness past the drop-only floor; LANDSCAPE shortlist
  item 8 (compaction trial, hypothesis from the Inkling BrowseComp-with-compaction result)
  gets its mechanism and its guard in one.
- Cost: moderate; one extra model call per eviction event, on seats already sized for hunts.
- Risks: SJC's finding is the risk — an unsourced summary line becomes an action; the render
  layer's citation checks are the natural judge. If the trial loses to `_fit` as shipped, the
  finding is the answer.
- Live check: `agentic_blue_eval` (`portal/modules/security/core/agentic_blue_eval.py`) same
  cases with summarization off; compare case verdicts, cited-event provenance and turns.
- Adds code (contained in the investigator; Pipeline unchanged).

### 2.4 Memory

**State of the art.** The reference architectures are bi-temporal graphs and additive stores:
Graphiti (Zep paper, arXiv 2025-01-20, https://arxiv.org/abs/2501.13956) gives every fact
edge four timestamps and invalidates contradicted edges on write, keeping history queryable;
Mem0 moved to single-pass additive writes in April 2026 with background supersession ("Dream")
and a documented failure mode — a comparison audit (Maximem, 2026-09-18, updated 2026-10-29,
https://www.maximem.ai/compare/mem0-vs-zep) cites Mem0's own April 2026 issue of stale
employer facts surfacing after a change, and notes the open-source graph/decay features are
Platform-only. Retrieval in both is token-budgeted, not result-counted.

**Gap: behind on one mechanism.** Portal's `graph_memory.py` already has the graph (entities,
relations, timeline), asymmetric SEARCH embedding, a measured recall floor, and graph-aware
recall — ahead of flat-vector stores. What it does not have is invalidation: a corrected fact
leaves both the old and new relations in place, and recall ranks by cosine. That is exactly
the Mem0-shaped staleness failure the 2026 comparisons document.

**Candidate M1 — contradiction-driven supersession on write.**
- Files: `portal/platform/memory/graph_memory.py` (`_ingest_graph` line 350: after
  extraction, embed the new fact, find semantically related relations for the same entities,
  mark the contradicted relation invalidated with a timestamp; `_recall_impl` line 442: filter
  invalidated relations from recall, keep them queryable via `entity_timeline`).
- Value: "I moved to X" stops resurfacing the old address; history stays answerable ("where
  did they live before") — the Zep differentiator, minus the cloud.
- Cost: small-to-moderate: one extra embed + relation lookup per `remember`, a nullable
  `invalidated_at` on relations, a recall filter. No new model.
- Risks: false invalidation from loose cosine matching (gate the contradiction detection on
  same-entity pairs + a floor, and log every invalidation for audit); migration on the
  relations table.
- Live check: store → update → recall cycle against the live memory MCP (write "works on Y",
  then "now works on Z", recall must return only Z; `entity_timeline` must return both), plus
  the existing memory recall-floor probe.
- Adds code (contained).

### 2.5 Pipeline — multi-user fairness

**State of the art.** The LLM-gateway pattern (LiteLLM and peers) treats per-user quota as a
gateway concern; the MCP ecosystem delegates it to the host. Nothing novel to import — this
is a known, registered limitation.

**Gap: registered, not closed.** KNOWN_LIMITATIONS `P5-ROAD-031`: concurrency slots protect
the backend, not fairness between users; mitigation is "deploy behind a proxy". But the
Pipeline already has per-API-key semaphores (`router/concurrency.py`: `_acquire_api_key_sem`,
`_api_key_limit`) — and Open WebUI identifies the user on every request it forwards.

**Candidate F1 — namespace the existing semaphore by Open WebUI user id.**
- Files: `portal/platform/inference/router/concurrency.py` (extend the key-semaphore map to a
  per-user dimension keyed on the `X-OpenWebUI-User-Id` header class the audience detection in
  `no_answer.py` already reads), `router/handlers.py` (pass the id into the slot).
- Value: one user can no longer exhaust the fleet; closes the registered limitation with the
  machinery that exists instead of a proxy deployment.
- Cost: small.
- Risks: double-limiting single-user home deployments (default the per-user limit generous or
  off; it is a home platform first); header spoofing is irrelevant locally.
- Live check: two concurrent clients with different user ids through the live Pipeline;
  `portal5_workspace_semaphore_busy_total` and the new counter show independent admission.
- Adds a little code.

### 2.6 Pipeline — input-side prompt-injection defense

**State of the art.** Classifiers are real but bounded: an MCP tool-result gateway
(toolwall, repo read 2026-12-05, https://github.com/kalpitphogat/toolwall) reports 99.7%
TPR @1% FPR on its leak-free splits (their model, DeBERTa-v3-base), while an independent
evaluation in the same stack (toolwall-judge v0.2 HF card, read 2026-12-05,
https://huggingface.co/bryteai/toolwall-judge-v0.2) shows the class misses most
BIPIA-style content-shaping attacks and false-positives on benign instruction-like text.
Behavioural detection (AgentShield, arXiv 2026-05-10, https://arxiv.org/html/2605.11026)
catches 90.7–100% of attacks the model actually obeys with zero false alarms — using
honeytools and parameter validation, not text. Spotlighting alone is inconsistent (same
paper: no benefit or regression on three of four models). Crucially for Portal, the
injection-classifier family itself documents high false positives on security-domain text
(tuuf MCP firewall HF card, read 2026-12-05: 13.3–20.7% FP on security READMEs; toolwall
blocks ~1 in 8 paragraphs from Wikipedia security articles).

**Gap: deliberate absence.** ROADMAP `P5-FUT-PROMPT-GUARD-INLINE` notes no input-side filter
exists in `router/`. Given that Portal's everyday corpus *is* security text (MITRE, Sigma,
hunts, detections), a text classifier in the request path would false-positive on the
platform's own workload at the rates above, and the structural defenses that matter are
already present: explicit-required tool selection (`router/tools.py` — a model may only force
a tool the user named), tool-result carry bounds (`format_tool_result_carry`), the per-turn
repeat guard, and confirm-gated writes (git MCP, `personal_policy`).

**Candidate I1 — keep the filter out; if anything, monitor-only provenance logging.**
- Files (if pursued): `router/tools.py` (log, never block, on tool results whose carry was
  truncated), `router/trace.py` (a `portal trace` hop). No classifier.
- Value: a dated, in-repo answer to the open roadmap item, so it stops being re-proposed.
- Cost: zero if parked with this note.
- Live check: none needed for a no; the AgentShield result suggests the * behavioural* layer
  (honeytools) as the only future direction worth revisiting, and that is a research project,
  not an enhancement.
- Adds nothing; documents a decision.

### 2.7 RAG

**State of the art.** Multi-turn conversational retrieval got its first head-to-head
benchmark this year (SemEval-2026 Task 8, MTRAGEval): the top-10 systems converge on the same
three stages — rewrite the follow-up into a standalone query (a 1.5B–7B local rewriter
suffices), hybrid BM25+dense with RRF, cross-encoder rerank. Measured: rewriting alone moved
nDCG@5 0.371 → 0.422 (+13.7% relative) in the 8th-of-38 system (ACL, 2026,
https://aclanthology.org/2026.semeval-1.225.pdf), simple rewriting beat multi-query expansion
and domain-aware prompting, and a 1.5B rewriter system landed a working pipeline at <8% of the
top system's parameters (https://aclanthology.org/2026.semeval-1.173.pdf). The documented
failure mode: on underspecified questions a confident rewriter hallucinates plausible queries
and retrieves confident wrong answers — rewrites need guard rails (length sanity, keep-short,
skip when standalone; practical pattern dated 2026-09-20,
https://sameralqaisi.me/rag-systems/retrieval/query-rewriting-and-expansion/).

**Gap: behind on exactly the named capability.** KNOWN_LIMITATIONS `P5-VL-RETR-002`: "recall
is single-shot and stateless, with no query rewriting or follow-up resolution … That last one
is an absent capability, not a tuning gap." Portal already runs hybrid-style fusion (RRF over
text + page images) and a cross-encoder-family reranker (:8942) — stages 2 and 3 of the SOTA
pattern exist. Only the rewrite stage is missing.

**Candidate A1 — conversational `kb_search` rewrite.**
- Files: `portal/modules/research/tools/rag_multimodal.py` (`kb_search` route: accept optional
  conversation turns; rewrite via the resident router seat or a lexical fallback; apply the
  sanity guards; keep `kb_search` contract for callers without history), and the Pipeline
  tool-loop path that serves the tool (`router/tools.py` passes recent user turns it already
  has — no new state, the request body is the source).
- Value: follow-up questions over documents stop retrieving nothing — the difference between
  one-turn and ten-turn document chat (the SemEval evidence quantifies it).
- Cost: small; one bounded rewrite call per `kb_search` when history exists; reuses the
  always-warm router seat.
- Risks: the rewrite-hallucination failure mode (guard rails above); τ coupling — any change
  to the text arm's score distribution can invalidate `VL_TEXT_GATE`, and the registered guard
  requires re-running the retrieval eval and re-deriving τ after extraction-path changes
  (KNOWN_LIMITATIONS `P5-VL-RETR-002`).
- Live check: the hand retrieval eval re-run (21 min ingest, MLX VL server — operator-run),
  plus new follow-up rows: KNOWN_LIMITATIONS records that zero of the 37 scored queries are
  follow-ups, so the check needs those rows added to mean anything for this feature.
- Adds code (contained); nothing removed.

**Candidate A2 — RAG is otherwise level.** Fusion (RRF), reranking, docling chunking with
heading paths, and KB versioning are the current SOTA pattern (SemEval systems above; the
substrate seam `portal/platform/retrieval/` already factorizes stages the 2026 papers treat as
the pipeline). No further candidate this cycle.

### 2.8 Deep research

**State of the art.** The local deep-research pattern is settled enough to have two reference
implementations: LangChain's local-deep-researcher (repo read 2026-12-05,
https://github.com/langchain-ai/local-deep-researcher, ~9.4k stars) runs
generate-query → search → summarize → reflect-on-gaps → repeat within a loop cap, and writes
a cited markdown report; LearningCircuit's local-deep-research (repo read 2026-12-05,
https://github.com/LearningCircuit/local-deep-research) reports ~95% SimpleQA (n=500) and 77%
xbench-DeepSearch (n=100) fully local on one RTX 3090 with a 27B model (their numbers, their
harness). Both are thin orchestration over the same primitives Portal already has.

**Gap: behind, cheaply fixable.** Portal's research tools are one-shot (`web_search`,
`web_fetch`, `news_search`, `browser_*`, `kb_search`). The model can chain them through the
Pipeline tool loop, but nothing bounds or structures the loop into search→reflect→refine, and
nothing accumulates sources into a cited report artifact.

**Candidate D1 — a bounded deep-research harness inside the research module (no new module).**
- Files: `portal/modules/research/tools/` (one new harness module registering a
  `research_deep` route that drives the *existing* MCP tools over `mcp_http.py` from the
  Pipeline's fleet client — or as a workspace-level prompt harness in
  `config/personas/research/` + `config/portal.yaml` workspaces if the operator prefers
  prompt-side), reusing the platform agent loop contracts (`portal/platform/agent/`) for
  budgets and stop conditions.
- Value: the "research a topic, give me a cited brief" job — the most common research-module
  request that today needs the user to drive every hop.
- Cost: moderate. Reuses: search/fetch/browser/KB tools, agent-loop budgets, the workspace
  file plane (`get_generated_dir("documents")`) for the report.
- Risks: loop cost on local seats (bounded by the agent loop's iteration/wall-clock budgets);
  source quality (cap per-query hits, enforce domain diversity — both are options in the
  reference designs).
- New-module bar: passes as *absorption* — it fits the research module's purpose, needs no
  new server or port, and makes an existing module stronger. It does not pass as a new module.
- Live check: a SimpleQA-style probe with a citation check (every claim must name a fetched
  source) through the live stack, run against the same questions with the plain tool loop.

### 2.9 Documents

**State of the art.** The parsing layer's scores have bunched up around small two-stage
models: OmniDocBench v1.6's official top five are all ≤1.3B parameters within 0.69 points
(96.3–97.0; roundup with sources, 2026-09-19, https://dothinking.github.io/2026-09-19-2026%20%E5%BC%80%E6%BA%90%20PDF%20%E8%A7%A3%E6%9E%90%E5%BA%93%E5%85%A8%E6%99%AF%EF%BC%9A%E4%BB%8E%E6%96%87%E6%9C%AC%E6%8A%BD%E5%8F%96%E5%88%B0%E6%96%87%E6%A1%A3%E6%99%BA%E8%83%BD/;
architecture analysis, 2026-08-06, https://quidproquo.cc/posts/ai/2026-08-06-document-parsing-layout-ocr-en/).
Docling is current and active (v2.150–2.151, Nov 2026; MIT; donated to the Linux Foundation
AI & Data in early 2026 — same sources). MinerU 2.5 leads tables on the third-party
comparisons (table TEDS 87.9–93.4; comparison table checked 2026-12-02,
https://readanydoc.com/docs/compare/open-source-parsers/) but carries extra license terms;
olmOCR-bench remains the standard English-PDF yardstick (ACL demo 2026,
https://aclanthology.org/2026.acl-demo.62/).

**Gap: level, pinned for a known reason.** Portal's extraction path is docling, pinned
`==2.99.0` in `Dockerfile.mcp` because docling ≥2.100 caps `transformers < 5.9.0` against the
≥5.16.1 the VL retrieval server needs (KNOWN_LIMITATIONS `P5-VL-RETR-002`, version-coupling
paragraph). That pin is a deliberate, recorded tradeoff, not drift — but it means the
extraction path is ~15 minor versions behind a parser whose table handling improved (MinerU
4.3's notes, 2026-12-01, per the readanydoc page: born-digital fast path, better table cell
text), and Portal's own corpus is table-heavy CIP standards.

**Candidate DOC1 — one-shot extractor A/B on the compliance corpus (evaluation, not a swap).**
- Files: none changed to start — the retrieval substrate (`portal/platform/retrieval/`) takes
  extraction as a stage; the A/B is a per-KB migration question the seam was built for
  (`rag_multimodal.py` docstring, TASK_RAG_COMPOSITION_SEAM_V1). Any adoption would land as a
  composition change + the docling-pin decision.
- Value: decides with Portal's own instrument whether the pin costs anything on tables.
- Cost: one eval run; zero code until the numbers say otherwise.
- Risks: any extraction change invalidates `VL_TEXT_GATE` and requires the τ re-derivation
  the registered guard mandates; MinerU's license terms need reading before any adoption.
- Live check: the hand retrieval eval (already the mandated instrument) run once on the
  current pinned stack as the control, then on a MinerU 2.5 composition if the operator
  wants the second arm.
- Adds nothing unless it wins.

### 2.10 Speech

**State of the art.** Parakeet-TDT-0.6B-v3 (NVIDIA card, read 2026-12-05,
https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) covers 25 European languages with
automatic language detection and word timestamps, CC-BY-4.0; MLX builds exist and quantize
without WER loss (8-bit: WER 1.15% identical to fp32 on their 24-utterance check; HF model
card, https://huggingface.co/moonbox-dev/parakeet-tdt-0.6b-v3-MLX). The practical 2026 lesson
is segmentation: a local STT tool measured whole-file Parakeet decode drifting to 37.05% WER
on a 188 s file vs 4.32% after diarization-based speech-turn segmentation (their corpus,
their WER; repo README read 2026-12-05, https://github.com/nachoal/mlx-stt), and streaming
NeMo checkpoints now run on Apple Silicon via Rust MLX bindings including streaming
diarization and multi-talker ASR (repo README read 2026-12-05,
https://github.com/animaslabs/mlx-voice-rs).

**Gap: level-to-behind, small.** Portal's transcribe server already runs Parakeet-TDT-v3
(`scripts/mlx-transcribe.py` line 90) with Sortformer word-level diarization — the right
models are in place. It decodes whole files (no speech-turn segmentation before decode), and
the docs describe the deployment as American English only (`docs/` + ROADMAP
`P5-FUT-SPEECH-002`), while the loaded v3 card is multilingual.

**Candidate S1 — speech-turn segmentation before decode in the transcribe server.**
- Files: `scripts/mlx-transcribe.py` (`_parakeet_words` path: run the Sortformer pass first,
  cut same-speaker-pure segments, decode per segment, re-merge at word level — the merge code
  already exists for diarized output).
- Value: long recordings stop drifting mid-file; the diarized path gets more accurate speaker
  boundaries for free (frames align per segment).
- Cost: small; models already resident.
- Risks: windowed decode cost English accuracy in the reference measurement (4.3% → 21.4% on
  clean read speech when windows were applied to English) — segment, don't window, for
  English; keep whole-file decode as the default for short clips.
- Live check: one real long recording (a meeting or a stream VOD) through the live server
  before/after, WER against a human-checked slice plus the existing sidecar outputs.
- Adds a little code.

### 2.11 Media

**Gap: ahead; no candidate.** The roster is current by recent overhaul: image is FLUX.2/3
klein + Qwen-2.1 + Z-Image (`portal/modules/media/tools/mflux_mcp.py`), video LTX-2.5 +
Wan2.2 fallback (`video_mlx_mcp.py`), music ACE-Step 1.5 + MiniMax-Music3 (`music_mcp.py`),
speech Chatterbox-clone/Kokoro/Qwen3-TTS on the host (`tts_mcp.py`, `scripts/mlx-speech.py`).
The module already implements the shared async-job + Tier-1 memory-admission pattern, and
engine-side items (LoopCD, KV quant, MTP) are covered in `LANDSCAPE_20261205.md` §§1–4 —
this lane adds nothing to media beyond its watch list.

### 2.12 Compliance

**State of the art.** The open GRC field in 2026 converges on: deterministic mapping with
LLM rationale only, cited crosswalks with typed relationships, and OSCAL as the exchange
format. Examples read 2026-12-05: a local control-harmonization CLI with OSCAL export
(https://github.com/JoshDoesIT/ctrlmap), an MCP GRC platform with an auto-crosswalk engine and
typed framework coverage (https://github.com/sherifconteh-collab/ControlWeave), an MCP server
whose crosswalks carry `equivalent`/`broader`/`narrower`/`related` relationships with
derived-status projection (https://github.com/Zerostate-IO/ComplianceOracle), and a tool that
turns red-team results into control evidence with attack-success rates, Wilson upper bounds,
tolerances and OSCAL output (https://github.com/Mihirajmera/llm-redteam-evidence). The field's
own stated principle — mappings must be cited and curated, never hallucinated — is the same
rule Portal's compliance engine already enforces harder than any of these (quote-level
citations, SME-approved mapping store, sealed council).

**Gap: ahead on reasoning, behind on one exchange format.** Portal imports OSCAL catalogs
(800-53 Rev5, CSF 2.0 — `portal/modules/compliance/tools/compliance_mcp.py` lines 83–89,
535–542) and ships an OLIR-style crosswalk (line 414), but nothing exports Portal's own
assessment results, approved mappings or readings as OSCAL — so the output cannot flow into
an auditor's GRC tooling without manual transcription.

**Candidate CP1 — OSCAL export of assessment results and approved mappings.**
- Files: `portal/modules/compliance/core/assessment_report.py` (results → OSCAL assessment
  results/observations), `core/mapping_store.py` (approved mappings → OSCAL component
  definitions/remarks), a route in `tools/compliance_mcp.py`.
- Value: assessments leave the platform in the format auditors and GRC platforms consume;
  deterministic code, no model.
- Cost: small-to-moderate (OSCAL JSON schemas are stable; the data model — requirement,
  coverage verdict, evidence, SME — maps cleanly).
- Risks: schema-version churn (pin the OSCAL version); over-promising "certification"
  semantics (export what Portal actually judged, nothing more).
- Live check: export a real assessment from the live compliance store and validate the JSON
  against the pinned OSCAL schema; round-trip one export through a GRC import or the
  oscal-content validators.
- Adds code (contained).

**Note:** the V6 measurement gates (KNOWN_LIMITATIONS `V6-COMPLIANCE-MEASUREMENT-PENDING`)
dominate this module's real risk; no research candidate outranks running them.

### 2.13 Security — investigation architecture

**State of the art.** From the same-day survey (`LANDSCAPE_20261205.md` §3, with dated
sources there): the borrowable ideas are (1) Sec-ACE's public defensive-investigation
benchmark family as a seat instrument, (2) the SOC-Sentinel/Mem0-training rule that a
challenger vote must not count unless each cited event id exists in the tool output, (3)
append-only ruling ledgers with recall of prior verdicts (Vigil/AiSOC pattern). This lane
confirms the citation rule is the one with a concrete unimplemented edge: the three-challenger
review in the hunt/investigator validates *values* (`render.py` `check_values`/`shown_in`
already enforce that shown rows contain cited values), but a challenger's own **new** claim —
an event id or host it introduces without a tool read — is not mechanically rejected today.

**Candidate SEC1 — cited-id existence check for challenger findings.**
- Files: `portal/modules/security/core/investigator/render.py` (the `_REF`/`_shown_in`
  machinery is the matcher), `core/hunt/investigate.py` or `core/council_agreement.py`
  (apply the check to challenger findings before they count toward a case verdict), with the
  LANDSCAPE caveat: fix the matcher rather than dropping the check when true cases lose.
- Value: a hallucinated event id can no longer swing a case verdict; hunts become replayable
  against their own evidence.
- Cost: small — the read-record already holds everything shown per session
  (`investigator/loop.py` docstring: "the tools a model may call and the record of what it
  was shown").
- Risks: naming variance (a host cited as a different interface alias) — the matcher must
  normalize, and the failure mode to watch is true cases losing.
- Live check: the existing hunt evals (`HUNT_JUDGE_RESULTS_*` instrument family) plus a
  planted-claim probe: a challenger finding citing an id absent from all reads must be
  rejected.
- Adds a little code; no new service.

### 2.14 Orchestration

**Gap: level.** The planner already does the 2026 plan-and-execute pattern with deterministic
acceptance checks per bite, review stages, and write-path confinement
(`portal/modules/orchestration/planner.py`, `worker.py`). Parallelism of independent bites is
bounded by single-engine memory by design (`router/parallel_seat.py`), and raising it is a
memory question, not a research gap. No candidate; watch list only.

### 2.15 Niche modules (data, detection, icsot, netforensics, vulnintel, binary_research, cad, coding, documents, general)

No candidates this cycle. Each is small, single-purpose, recently maintained, and none shows a
SOTA gap in its own lane that an outside project covers better locally. The sandbox's
privileged DinD remains a registered, mitigated-by-documentation tradeoff
(`P5-ROAD-SEC-001`). The workspace-cleanup roadmap item (`P5-FUT` workspace-clean) remains
open and is a small operational candidate, not research:

**Candidate W1 — generalize the speech janitor into a workspace cleaner** (carried from the
open roadmap item, included so the cycle tracks it): pattern exists in
`scripts/mlx-speech.py` `_cleanup_stale_audio`; target the `generated/` tree resolved by
`portal/platform/mcp_host/workspace.py`. Adds a little code; live check is a dry-run listing
then a real run against `${AI_OUTPUT_DIR}`.

---

## 3. New-module bar

**No new module passes this cycle.** Every candidate above lands inside an existing module or
the Pipeline: deep research (D1) is absorbed into research; compaction (C1) into security;
supersession (M1) into the platform memory service; OSCAL export (CP1) into compliance. The
theme tests (local, private, on your hardware, one interface) are already the platform's
defining constraints, so anything satisfying them is by definition an enhancement of an
existing surface unless it needs a new *port and process* — and no candidate needs one. The
injection-filter analysis (§2.6) is the case that came closest to a new component and the
evidence argues against building it at all.

---

## 4. Ranked roadmap (top 15, pipeline weighted highest)

One-line brief titles, ready for the backlog:

1. **[pipeline/routing] Add an embedding-similarity router lane ahead of the LLM classifier** — R1; EG2 is resident; could later retire the 1 s LLM call.
2. **[pipeline/tools] Threshold-gate tool_preselect and measure it once against the live tool loop** — T1; the catalog-size evidence says small sets should keep the list.
3. **[pipeline/tools] Dispatch independent tool calls of one hop concurrently, results re-associated in order** — T2; biggest code risk, biggest per-hop win; needs smoke_stream.
4. **[pipeline/fairness] Namespace the concurrency semaphore per Open WebUI user id** — F1; closes registered limitation `P5-ROAD-031` with existing machinery.
5. **[research/rag] Conversational `kb_search`: rewrite follow-ups into standalone queries with sanity guards** — A1; the capability KNOWN_LIMITATIONS explicitly registers as absent.
6. **[research] Bounded deep-research harness (search→reflect→refine→cited report) inside the research module** — D1; absorbs the local-deep-researcher pattern; no new module.
7. **[memory] Contradiction-driven supersession on memory write; invalidated relations filtered from recall, queryable via timeline** — M1; the Zep-class differentiator, locally.
8. **[security/investigator] Source-judged summarization trial beside `_fit` drop-only eviction** — C1; run the trial, keep whichever wins on the same hunt cases.
9. **[security/hunt] Reject a challenger finding whose cited ids appear in no tool read** — SEC1; the LANDSCAPE citation rule, enforced at the verdict.
10. **[compliance] OSCAL export of assessment results and SME-approved mappings** — CP1; auditors' exchange format, deterministic.
11. **[speech] Speech-turn segmentation before Parakeet decode in the transcribe server** — S1; measured WER fix class for long recordings.
12. **[pipeline] Split `_tool_loop_frames_impl` and `_try_non_streaming` into per-concern helpers, no behavior change** — the census's own top hot spots; every roadmap item above gets cheaper after it; proven by unit suite + smoke_stream.
13. **[documents/rag] One-shot extractor A/B (pinned docling vs MinerU 2.5) on the compliance corpus** — DOC1; decides whether the transformers-coupled pin costs anything on tables; τ re-derivation mandatory if it wins.
14. **[workspace] Generalize the speech janitor into a workspace cleaner** — W1; open roadmap item, small.
15. **[pipeline/security] Document the injection-filter decision as evidence-backed park** — I1; zero code; stops the roadmap item being re-proposed without new evidence.

---

## 5. Watch list (re-check next cycle)

Projects and people, what to check, and what would change the answer:

- **vllm-project/semantic-router** — signal-composition routing; if they publish workspace/
  tool-routing (not cost-tier) results, re-open R1's shape. (paper June 2026; repo active)
- **getzep/graphiti** and **mem0ai/mem0** releases — invalidation semantics and open-source
  feature parity; M1 should re-check their edge-contradiction prompts before implementing.
- **Anthropic tool search + MCP client best practices** — if the threshold guidance moves
  (1–5% of window) or a local-host reference implementation appears, re-check T1.
- **ToolRet / tool-retrieval line (Arcade paper authors)** — completeness metrics for tool
  chains; useful if Portal's catalogs ever grow past workspace allowlists.
- **LearningCircuit/local-deep-research** and **langchain-ai/local-deep-researcher** —
  benchmark protocol for D1 (SimpleQA-style + citation check); watch for a diarized/cited
  eval set Portal can reuse.
- **docling-project releases** — the `transformers` ceiling that pins 2.99.0 is the single
  dependency to watch; when it unlocks, DOC1's control arm should re-run on current docling
  before any MinerU comparison.
- **OmniDocBench / olmOCR-bench** — corpus-relevant category scores (tables, old scans), not
  overall.
- **mlx-audio, mlx-voice-rs, nvidia Sortformer releases** — streaming diarization and
  multi-talker on Apple Silicon; the transcribe server's next model step.
- **Sec-ACE (Cisco Foundation AI)** — defensive-family question set for the hunt-seat
  instruments (LANDSCAPE §4.1 already shortlists the trial).
- **Context-compaction line (CliffCompaction, CWL, SJC, EMNLP survey)** — the C1 trial should
  cite whichever of these published a replication by then; the field is moving monthly.
- **OWASP LLM / Agentic Top 10 (2026 editions)** — feeds the redteam probe set
  (`P5-FUT-RBP-LLM-SECURITY-EXPAND`) and CP1's control mapping.
- **oMLX, Ollama, llama.cpp, Splash releases** — engine dimension; tracked in
  `LANDSCAPE_20261205.md` and the next seat survey, not here.

---

## Sources (outside claims, all fetched 2026-12-05 unless dated inline)

Routing: https://arxiv.org/html/2608.14641 (2026-07-28) ·
https://aclanthology.org/2026.findings-acl.1881/ (ACL Findings 2026) ·
https://routeworks.github.io/ (RouterArena, ICLR 2026) ·
https://arxiv.org/html/2603.04444v4 (June 2026) · https://github.com/lm-sys/RouteLLM.

Tools: https://modelcontextprotocol.io/docs/2025-06-18/develop/clients/client-best-practices ·
https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool (read 2026-12-05) ·
https://arxiv.org/abs/2603.20313 (2026-03-19) · https://arxiv.org/html/2610.23707 (2026-10-16) ·
https://doi.org/10.1111/exsy.70341 (2026-06-30).

Context: https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools (2026-03-20) ·
https://arxiv.org/html/2606.10209 (2026-06-08) · https://arxiv.org/abs/2609.26779 (2026-09-22) ·
https://arxiv.org/abs/2606.11213 (2026-05-01) · https://arxiv.org/abs/2610.20927 (2026-10-14) ·
https://aclanthology.org/2026.emnlp-main.2396.pdf (EMNLP 2026) ·
https://www.langchain.com/blog/context-management-for-deepagents (2026-01-28).

Memory: https://arxiv.org/abs/2501.13956 (2025-01-20) ·
https://www.maximem.ai/compare/mem0-vs-zep (2026-09-18, updated 2026-10-29) ·
https://jatinbansal.com/ai-engineering/production-memory-frameworks/ (2026-05-19).

Injection: https://github.com/kalpitphogat/toolwall (read 2026-12-05) ·
https://huggingface.co/bryteai/toolwall-judge-v0.2 (read 2026-12-05) ·
https://arxiv.org/html/2605.11026 (2026-05-10) ·
https://huggingface.co/OrhanOztas/tuuf-mcp-firewall (read 2026-12-05) ·
https://huggingface.co/Horizon-Labs/prompt-injection-guard-large (base v2.3 dated December 2026).

RAG: https://aclanthology.org/2026.semeval-1.225.pdf and
https://aclanthology.org/2026.semeval-1.173.pdf (SemEval-2026 Task 8) ·
https://sameralqaisi.me/rag-systems/retrieval/query-rewriting-and-expansion/ (2026-09-20).

Deep research: https://github.com/langchain-ai/local-deep-researcher (read 2026-12-05) ·
https://github.com/LearningCircuit/local-deep-research (read 2026-12-05).

Documents: https://readanydoc.com/docs/compare/open-source-parsers/ (checked 2026-12-02) ·
https://andrew.ooo/answers/best-open-source-pdf-parsers-for-rag-2026/ (2026-11-19) ·
https://dothinking.github.io/2026-09-19-2026%20%E5%BC%80%E6%BA%90%20PDF%20%E8%A7%A3%E6%9E%90%E5%BA%93%E5%85%A8%E6%99%AF%EF%BC%9A%E4%BB%8E%E6%96%87%E6%9C%AC%E6%8A%BD%E5%8F%96%E5%88%B0%E6%96%87%E6%A1%A3%E6%99%BA%E8%83%BD/ (2026-09-19) ·
https://quidproquo.cc/posts/ai/2026-08-06-document-parsing-layout-ocr-en/ (2026-08-06) ·
https://aclanthology.org/2026.acl-demo.62/ (ACL 2026).

Speech: https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3 (card, read 2026-12-05) ·
https://huggingface.co/moonbox-dev/parakeet-tdt-0.6b-v3-MLX (read 2026-12-05) ·
https://github.com/nachoal/mlx-stt (read 2026-12-05) ·
https://github.com/animaslabs/mlx-voice-rs (read 2026-12-05).

Compliance/GRC: https://github.com/JoshDoesIT/ctrlmap ·
https://github.com/sherifconteh-collab/ControlWeave ·
https://github.com/Zerostate-IO/ComplianceOracle ·
https://github.com/Mihirajmera/llm-redteam-evidence (all read 2026-12-05).
