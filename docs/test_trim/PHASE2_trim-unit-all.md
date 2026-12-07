# Test trim 2 — `tests/unit` + nested harness dirs (BRIEF_TEST5_PORTAL_UNIT_20261207)

Operator rule (2026-12-06): tests cap at 5% of tracked lines and a test stays only if it guards that
the base system is operational — boot/import, config + schema validation, service/engine contracts,
the merge gates. Feature and module behaviour is proven live. Nothing was rewritten to satisfy the
rule and no test was added: this lane deletes.

## Headline

| measure | before | after | removed |
|---|---:|---:|---:|
| scope lines (`tests/unit`, `tests/lib`, `tests/scripts`, `tests/routing`, `tests/security`, `tests/toolpreselect`, `portal/**/tests`; `.py` + `.json`) | 50,238 | 7,162 | **43,076 (−85.7%)** |
| scope files | 283 | 40 | 243 |
| scope `.py` lines | 47,865 | 6,218 | 41,647 |
| scope test functions | 1,849 | 154 | 1,695 |
| repo `test_lines` (this repo's own census, `scripts/complexity_report.py`) | 113,837 | 71,964 | 43,873 |

Repo-wide test share is now 71,964 / 434,005 tracked `.py` lines = 16.6% (uncapped baseline in the
brief: 28.6%). Per-area, base → now:

| area | files | lines |
|---|---:|---:|
| `tests/unit` | 215 → 29 | 41,506 → 4,377 |
| `tests/lib` | 7 → 6 | 1,804 → 1,517 |
| `tests/scripts` | 3 → 0 | 687 → 0 |
| `tests/routing` | 5 → 5 | 1,268 → 1,268 (kept: gate data) |
| `tests/security` | 15 → 0 | 1,725 → 0 |
| `tests/toolpreselect` | 5 → 0 | 2,190 → 0 |
| `portal/**/tests` | 33 → 0 | 1,058 → 0 |

## Kept, and why each is base-operational

### Config + schema validation (`tests/unit`)

| file | lines | why it stays |
|---|---:|---|
| `test_config_schema.py` | 433 | `portal.yaml` load-time schema: broken input raises with a precise message instead of shipping invalid state. |
| `test_catalog_schema.py` | 349 | Persona catalog schema (`config/personas/**`), the roster the seed loads. |
| `test_config_validate.py` | 66 | `portal config validate` contract: duplicate ports, empty `model_hint`. |
| `test_config_ollama_url.py` | 48 | `ollama_url` canonicalisation in the loaded config. |
| `test_portal_yaml_consistency.py` | 33 | `portal.yaml` workspaces ↔ models cross-reference. |
| `test_pipeline.py` | 16 | Shipped workspace aliases have not passed their removal date. |
| `test_variant_hints_resolve_in_routing.py` | 88 | Every variant's `model_hint` resolves inside its routed groups (`backends.yaml` ↔ `portal.yaml`). |
| `test_variant_module_gate.py` | 22 | A variant's own `module:` gates that variant. |
| `test_growth_guard.py` | 70 | Engine/persona behavioural declarations carry their one-line reason (C3). |
| `test_generated_artifacts_fresh.py` | 161 | `sync-config` idempotency: derived routing/module/arm manifests and `.mcp.json` match `portal.yaml`. |

### Boot / import and service + engine contracts

| file | lines | why it stays |
|---|---:|---|
| `test_pipeline_image_personas.py` | 124 | The Pipeline image COPYs every prompt file a persona references (derived from the Dockerfile, not hardcoded). |
| `test_embeddings_route.py` | 15 | The Pipeline app imports and `/v1/embeddings` is registered — the one import-level boot guard left. |
| `test_ollama_native.py` | 680 | Ollama engine adapter: OpenAI `/v1` surface served from `/api/chat`, request and response shapes. |
| `test_omlx_backend.py` | 355 | oMLX engine adapter plumbing (base URL, model listing, error surface). |
| `test_backend_registry_health.py` | 14 | `BackendRegistry` boots from the shipped `backends.yaml` and holds no permanent resident. |
| `test_mcp_fleet_single_source.py` | 385 | Fleet roster single-sourced in `portal.yaml`; imports every native MCP module and pins its tool names/schemas. |
| `test_mcp_endpoints.py` | 96 | OpenAI-compatible HTTP endpoints the MCP servers expose to Open WebUI. |
| `test_mcp_http_client.py` | 142 | The Pipeline's native MCP client transport. |
| `test_native_mcp_service.py` | 73 | Host-native MCP launchd wrapper contract. |
| `test_stdio_bridge_mcp.py` | 167 | Stdio MCP bridge (`:8949`) relay + health contract. |
| `test_platform_embedding.py` | 117 | Platform embedder client contract (dimension, normalisation, batch, error mapping). |
| `test_streaming_client.py` | 56 | Stream aggregation keeps answer and reasoning in separate fields across the client boundary. |
| `test_portal_cli.py` | 89 | `portal` CLI boots and its pull registry comes from `portal.yaml`, not a hardcoded table. |

### Merge gates and the guards that keep the gate honest

| file | lines | why it stays |
|---|---:|---|
| `test_dependency_drift.py` | 114 | `uv sync --frozen --check`: the venv matches the committed lock (this is the dispatcher's venv gate). |
| `test_venv_lock_direction.py` | 125 | The same check's direction classifier (`scripts/venv_lock_direction.py`) that `up`/`rebuild` preflight uses. |
| `test_launch_worktree_guard.py` | 182 | `launch.sh` refuses stack commands from a lane worktree (2026-11-20 incident) — the guard that keeps a worker from recreating the live stack. |
| `test_compliance_reading_acceptance.py` | 69 | Not a behaviour test: this module is the case table `scripts/verify_compliance_reading_acceptance.py` imports for its fast mode. Kept so that live verifier still runs. |
| `conftest.py` | 287 | Session hygiene every kept test depends on: multiproc metrics dir, no host-store reads, no live-engine probes, isolated load-guard locks. |

### Kept outside `tests/unit` because non-test code imports them

| path | lines | consumer |
|---|---:|---|
| `tests/lib/compliance_assertions.py`, `compliance_fixtures.py` | 705 | `portal/modules/eval/persona_matrix/_common.py` imports both at runtime; `config/inference/persona_matrix_workspace_registry.json` binds `auto-compliance` to them. |
| `tests/lib/coding_assertions.py`, `coding_fixtures.py` | 491 | Same registry binds `auto-coding` / `auto-coding-bench` to them. |
| `tests/lib/stream_wait.py`, `__init__.py` | 321 | `tests/benchmarks/bench/measure.py` imports `IDLE_GAP_S` (another lane's tree). |
| `tests/routing/{corpus,baseline}.json`, `build_corpus.py`, `measure.py` | 1,268 | `scripts/routing_regression.py --assert-baseline` and `scripts/validation/personas.py` read the corpus/baseline; the two harness modules produce them. |

## Deleted — coverage that is now live-only

Every item below loses its only offline coverage in this lane. The orchestrator owes each a live
proof; nothing here was re-tested in another file first.

- **Pipeline streaming and error surfaces** — `test_stream_pipeline_errors.py` (1,804), `test_stream_inband_error.py`, `test_stream_repetition_guard.py`, `test_stream_fallback.py`, `test_streaming_client_tools_seal.py`, `test_tool_call_keepalive.py`, `test_text_tool_call_salvage.py`, `test_failover_protection_and_empty_hop.py`. The orchestrator's `./scripts/smoke_stream.sh` is the replacement gate.
- **Pipeline hardening** — `test_pipeline_hardening.py` (2,848, 88 tests): the 2026-09-25 hardening pass end to end.
- **Host-memory admission** — `test_load_guard.py` (1,930), `test_load_guard_container_settings.py`, `test_load_guard_omlx_settle.py`, `test_memory_safety_watch.py`, `test_capacity_fallback.py`, `test_parallel_seat.py`, `test_failover_window_floor.py`, `test_fallback_sampling.py`.
- **Safety and refusal** — `test_adversarial_safety_guard.py` (954), `test_jarvis_personal_approvals.py`, `test_uncensored_routing.py`.
- **Routing** — `test_routing.py` (573), `test_router_placement.py` (515), `test_auto_router_handoff.py`, `test_routing_specialist_variants.py`, `test_hint_validator.py`, `test_hint_mismatch_trace.py`, `test_task_router_seat.py`, plus `tests/routing` measurement is now the only routing-quality surface (`scripts/routing_regression.py`).
- **Tool loop** — `test_tool_dispatch_order.py`, `test_tool_dispatch_timeout.py`, `test_tool_repeat_guard.py`, `test_tool_backoff.py`, `test_tool_loop_byte_budget.py`, `test_required_tool_choice_retry.py`, `test_require_tool_before_answer.py`, `test_request_no_tools.py`, `test_context_overflow_guard.py`, `test_prompt_truncation_detect.py`, `test_candidates_probe_max_tokens.py`, `test_reasoning_effort.py`, `test_security_seat_reasoning_effort.py`, `test_no_answer.py`, `test_thinking_channels.py`, `test_channels.py`.
- **Trace / telemetry** — `test_turn_trace.py`, `test_trace_report.py`, `test_trace_task_row_matching.py`, `test_engine_call_metrics.py`, `test_overview_accuracy.py`.
- **Compliance (33 files)** — citation integrity (`test_compliance_citation_integrity.py`, 830), data-truth instruments, reading assembly/transport/acceptance plumbing, applicability, constraints, comparison, tiers, glossary, repository, mapping store, change pipeline, v3 matrices, auth/`review_decide` auth, technical basis, currency, planted. `scripts/verify_compliance_reading_acceptance.py` still runs its case table; everything else is live-only.
- **Security / hunt / review** — the whole of `tests/security/` (15 files: `bully/**`, `review/**`, `review_eval/**`), `test_hunt_*` (bounded, case ranking, event identity, knowledge, sealed score, universal h2/h4/h5/h6/h7), `test_prove_universal_blind.py`, `test_investigator*.py`, `test_detector_precision.py`, `test_spl_guard.py`, `test_spl_time.py`, `test_hec_ship_dns_error.py`, `test_splunk_backend_env_fallback.py`, `test_pending_verdicts_evidence.py`, `test_provenance_ledger.py`, `test_review_event_time.py`, `test_review_mcp_hunt_sources.py`, `test_security_corpus_contract.py`, `test_download_link_safety.py`, `test_documents_read_refusal.py`.
- **CAD / media** — `test_scad_emitter.py`, `test_cad_*` (chained build, continuity, conversion, finned plate, IR bases, QAT fidelity, schema parity), `test_rag_multimodal.py`, `test_retrieval_payload.py`, `test_chunking_5tuple.py`, `test_web_search_fallback.py`.
- **MCP modules beyond transport** — `test_mcp_endpoints.py` keeps the HTTP surface only; the tool behaviour of documents, memory, wiki (`tests/unit/test_wiki_*.py`), sandbox (`test_sandbox_network_isolation.py`, `test_sandbox_images.py`, `test_lance_guard.py`, `test_lancedb_table_listing.py`, `test_git_mcp_tilde.py`, `test_egress_aliyuncs.py`), the per-module smoke tests under `portal/**/tests`, and `test_pipeline_mcp_confine.py` are gone.
- **Orchestration arm** — `test_orchestration_*.py` (8 files) and the `orchestration_fake_pipeline.py` rig, `test_orchestration_arm_digests.py`.
- **QAT / WFE / bench harness inputs** — `test_qat_*.py` (4), `test_bench_seat_ab.py`, `test_seat_fit.py`, `test_seat_primary_matches_production.py`, `test_eval_scope.py`, `test_persona_system_prompt.py`, `test_pipeline_mcp_confine.py`, `test_wfe_*`, `test_lab_*`, `test_uat_security.py`, `tests/toolpreselect/` (bench + generated scenario corpus).
- **Operator probes deleted with their last reference** — `tests/scripts/{capability_probe,cc_challenge_matrix,game_challenge_analyze}.py`. The scripts they exercised stay and are now registered in `scripts/OPERATOR_TOOLS.md`.
- **Config/validation extras** — `test_spine_drift.py` (the BS census reports, it does not gate), `test_live_check_map.py`, `test_validation_{fleet_fallback,mtp_intake,ae_launcher}.py`, `test_self_index_validator_spawn.py`, `test_model_catalog_parity.py`, `test_model_cleanup_audit.py`, `test_model_refresh.py`, `test_update_workspace_tools_dead.py`, `test_weekly_rebuild.py`, `test_fleet_consolidate.py`, `test_launchd_process_type.py`, `test_launch_rebuild_dind.py`, `test_host_launchd_no_env.py`, `test_host_quiet.py`, `test_inkling2_repack.py`.

## Supporting change

`scripts/OPERATOR_TOOLS.md` — eleven scripts (`bench_seat_ab`, `fleet_consolidate`, `uat_security`,
`inkling2_repack`, `wfe_garble_probe`, `wfe_surface_audit`, `bully_investigation_run_i6`,
`hunt_bed/lab_vulhub_fleet_sweep`, `hunt_bed/prove_universal_blind`,
`compliance/truth/evidence_delivery`, `compliance/truth/revoke_ineligible_edges`) were "referenced"
only by deleted tests, so the census `unwired_scripts` total would have risen from 24 to 35 against a
ceiling of 25. The manifest is the census's own registration mechanism, so they are registered there
rather than treated as unwired. No ceiling in `config/complexity_budget.yaml` was touched.

## Evidence

```bash
uv run pytest tests/unit -q                 # 177 passed, 1 skipped
uv run ruff check .                         # All checks passed!
uv run ruff format --check .                # 1167 files already formatted
uv run mypy portal/                         # Success: no issues found in 637 source files
uv run python3 scripts/complexity_report.py --gate          # GATE OK (unwired_scripts 24 <= 25)
uv run python3 scripts/complexity_report.py --test-budget   # 71,964 <= 113,869, net -43,076
uv run pytest tests portal --collect-only -q                # 183 tests collected, no import errors
```

## Residual stale prose references (report-only, not fixed here)

Comments/docstrings and `pyproject.toml` per-file-ignores still name deleted test modules:
`config/live_check_map.yaml:3`, `config/portal.yaml:3172,3328`, `config/compliance/y21_resolutions.yaml`,
`deploy/portal-5/docker-compose.yml:296`, `portal/modules/security/core/review/__init__.py`,
`portal/modules/security/core/review_eval/__init__.py`, `portal/modules/security/core/review/wall.py:52`,
`pyproject.toml:327-333,422`, `tests/unit/cip_pdf_dependent_tests.txt` (inert node ids, as documented
in `docs/test_trim/PHASE1B_trim-unit-a.md`). None is executed; `validate_system` reports them rather
than blocking.
