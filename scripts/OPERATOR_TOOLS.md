# Operator Tools — scripts/ invoked directly by a human

The scripts in this manifest are run by a human (or an operator agent), not wired
into `validate_system.py` or a Makefile target. They read live state and print
results; they are the deliberate, documented operator surface of the repo. Listing
them here is what makes each one "referenced", so the complexity census does not
report them as unwired.

## Image / video / speech generation

```bash
./launch.sh install-mflux          # MLX-native image generation MCP (:8933)
./launch.sh install-video-mlx      # install the MLX-native video MCP (LTX-2.3, :8935); start-video-mlx runs it
python3 scripts/register_trainer_voice.py --audio <clip> --name <name> --text "<transcript>" --test
                                    # clean a recording + register it as a voice-clone trainer profile (host :8918)
python3 scripts/fetch_mlx_asr_models.py [--check]  # fetch/verify MLX ASR weights (:8924 Parakeet + Sortformer, :8918 Qwen3-ASR); idempotent, ./launch.sh pull-asr-models is the same step
```

## Blind threat hunt — hunt bed and Milestone P1 (docs/HUNT_P1_RESULTS_20261109.md)

```bash
python3 scripts/hunt_bed/ingest_native.py --root <dir> --index hb_<env> --default-year <y> --out <dir>
                                    # native, label-free ingest of one environment (keys stay out of band)
python3 scripts/hunt_bed/ingest_canonical.py --root <dir|.tar|.zip> --index hb_<env> --dry-run
                                    # census: kept/dropped by reason, canonical TA sourcetypes, zero-label check (SPLUNK_REALISM 5.1)
python3 scripts/hunt_bed/ingest_canonical.py --root <dir|.tar|.zip> --index hb_<env> --ship --manifest-out <dir> --default-year <y>
                                    # canonical-sourcetype ship: drops noise/dups/labels, flattens CloudTrail Records, HEC + digest manifest
python3 scripts/hunt_bed/keys_flaws.py --manifest <dir>   # flaws.cloud scorer key joined to the canonical manifest (scorer plane only)
python3 scripts/hunt_bed/keys_nextwave.py --root <dir|.zip|.tar> --dataset UWF-ZeekData24|LMD-2023|ICS-pcap --out /Volumes/data01/hunt_keys/<dataset>_key.json [--summary]
                                    # next-wave out-of-band scorer key (UWF-ZeekData24, LMD-2023, ICS-pcap); never read by portal/
python3 scripts/hunt_bed/keys_flaws.py --splunk hb_flaws_aws [--extra cited.json]  # flaws.cloud locator SPL / cited extras
python3 scripts/hunt_bed/keys_kyoushi.py --labels <labels/> --ingest <out>     # AIT/Kyoushi per-line key
python3 scripts/hunt_bed/keys_cloudobs.py --ingest <out>                       # cloud_obs y/n-run key
python3 scripts/hunt_bed/keys_bots.py --source <cited.json> --out <key.jsonl>  # BOTS cited key, live-audited
python3 scripts/hunt_bed/keys_botsv2.py --source <cited.json> [--prior-audit <bots_key.jsonl>] --out-dir <dir> # R2 botsv2 entity key + locator-audit SPL
python3 scripts/hunt_bed/observe.py --index <idx> --out <dir> [--baseline current|seasonal|peer|stream|left] [--from-grids <dir>]
python3 scripts/hunt_bed/graph_hunt.py --index <idx> --out <dir> [--from-grids <dir>]
                                    # observations -> bounded cells -> retention history -> graph -> leads.json
python3 scripts/hunt_run.py --index <idx> --out <leads.json>                   # blind hunt, leads only
python3 scripts/hunt_investigate.py --leads <leads.json> --out <cases.json>    # dig leads into cases
python3 scripts/hunt_bed/owui_proof.py --index <idx> --out <dir>               # hunt through Open WebUI like an analyst
uv run python3 scripts/proofs/owui_hunt_chat.py [--index <idx>] [--job-id hunt-r2-<12hex>] [--require-sources]   # OWUI progress turn, native-MCP wait, later results turn; --job-id resumes at the wait; turn 2 passes on leads + first case + cited lead/case ids, sources only with --require-sources
python3 scripts/hunt_bed/score_leads.py --leads <job.json> --keys ... --manifest ...   # lead recall / false leads
python3 scripts/hunt_bed/score_cases.py --cases <job.json> --keys ...          # stage coverage per case
python3 scripts/hunt_bed/score_bots.py --index botsv1 --key ... --leads ... --cases ... # BOTS scenario recall
python3 scripts/hunt_sealed/score.py <code> <report.md>
                                    # score one sealed 20261203 window; does not print the key
python3 scripts/hunt_sealed/score.py --check-index
                                    # sha256 plus the hunt_v2 load statement against INDEX_20261203.md
```

## Lab and corpus operations

```bash
python3 scripts/caldera_emulate.py                 # live Caldera/ART emulation lane → Splunk
python3 scripts/lab_discover.py                    # read-only lab host discovery (Phase 0)
python3 scripts/lab_splunkbase_install.py          # install Splunkbase apps BOTS needs
python3 scripts/execute_preflight.py               # ground-truth preflight before bench/sec/acceptance sessions
python3 scripts/security_capture_recipes.py        # capture replayable lab data by recipe
python3 scripts/security_corpus_report.py          # combined red-corpus readiness report
python3 scripts/security_replay_verify.py          # verify live captures replay into Splunk
python3 scripts/corpus_truth_key.py                # labelled_corpus answer key from attack_data labels
python3 scripts/detection_harness_mixed.py         # held-out mixed-corpus review score (read-only)
uv run python scripts/investigator_splunk_check.py [--days N] [--insecure]   # live read-only checks for the investigator's Splunk source (one PASS/FAIL line each; TLS follows LAB_SPLUNK_VERIFY, --insecure overrides)
uv run python -m scripts.lab.splunk_setup preflight # lab Splunk tuning: read-only stage-0 inventory
uv run python -m scripts.lab.splunk_setup plan --index santos   # stage-2 reindex routing table (dry run)
uv run python -m scripts.lab.splunk_setup apply    # stage 1+3: app, TAs, _v2 indexes, acceleration (docs/hunt/SPLUNK_SETUP_RUNBOOK.md)
```

## Dashboards and results

```bash
python3 scripts/update_grafana_acceptance.py       # portal5_acceptance.json from docs/ACCEPTANCE_RESULTS.md
python3 scripts/update_grafana_benchmarks.py       # portal5_benchmarks.json from bench results
python3 scripts/update_grafana_uat.py              # portal5_uat.json from UAT_RESULTS.md
python3 scripts/blend_acceptance_results.py        # blend docs/ACCEPTANCE_RESULTS.md from git history + live file
```

## Verification and measurement

```bash
uv run python scripts/qat_landings.py --since 2026-12-06 [--until 2026-12-06] [--run]
                                    # a day's landings → QAT selection via config/qat_landing_map.yaml;
                                    # --run executes it through tests.qat (real OWUI → Pipeline) plus the map's
                                    # host CLI checks and writes results/qat/landings_<ts>/LANDINGS_QAT.md:
                                    # one row per landed change (case, verdict, chat id, evidence path)
uv run python scripts/orchestration_acceptance.py --dry-run
                                    # arm smoke/wiring harness: offline fake Pipeline by default; live mode refuses while a WFE sweep is active and is not Gate B/C evidence
uv run python scripts/arm_shadow_batch.py --repeat 10 --minimum-compared 20 --output results/arm/shadow_n20.json
                                    # Spark review point: N test_fixing arm tasks from the WFE bite suite, each read/check bite detached to the shadow seat, then the shadow summary (job spec: config/arm_jobs/spark-shadow-n20.yaml)
uv run python scripts/dflash_ab.py [--keep-on]
                                    # unattended DFlash2 on/off A/B on the qwen38coder-dflash seat: quiet host →
                                    # OFF arm (speed_bench x reps + one Pipeline pass) → the plan's two-key settings
                                    # delta through oMLX's admin API → log-proven ON arm → correctness probe →
                                    # ~/.portal5/dflash_ab/<stamp>/receipt.md. Restores OFF on every exit unless
                                    # --keep-on and the pass bar was met
uv run python scripts/gate_c_calculator.py <task-dir-or-receipt>...
                                    # read-only Gate C floor from arm receipts + pre-written pass_criteria; prints the value to set
uv run python scripts/bench_security_qat.py [--seats auto-security,auto-security::uncensored,auto-security::purpleteam-deep] [--out <json>]
                                    # production-path QAT security benchmark: the Inkling security seats through OWUI /api/chat/completions (same auth as wfe_production_smoke), agy-script prompts and graders, every row traced — a row whose served engine/model is not the seat's intended oMLX checkpoint FAILs
python3 scripts/uat_engines.py                     # one shot per enabled engine and variant, plus engines-and-roles checks (JSON under ${PORTAL_DATA_ROOT}/uat/; --dry-run, --only ID)
python3 scripts/uat_swap.py --dry-run              # swap-sequence UAT: engine ping-pong, size ladder, the 2026-10-22 order, a concurrent pair, and a pinned seat under a long request (JSON under ${PORTAL_DATA_ROOT}/uat/; --sequence, --pinned-seat, --wait-for-quiet)
uv run python scripts/memory_canary.py --list       # memory canary for the 2026-11 window upgrades: near-limit back-to-back seat pairs through OWUI → Pipeline, reading load_guard logs, engine RSS/residency, swap; fails on a 507, an unplanned cross-engine eviction, or swap growth (--pairs, --fill, --json)
python3 scripts/check_model_bindings.py             # live gate: every model_pin/model_hint/alias/promptfoo-provider resolves to an installed Ollama tag
python3 scripts/check_updates.py                    # report upstream drift + GitHub security advisories for the Obscura pin, Ollama, oMLX, compose images, python deps, catalog models, and the orchestrator's worker harnesses (opencode/codex/grok) (weekly launchd: com.portal5.update-check); accepts a component subset, e.g. `check_updates.py ollama harnesses`
brew install osv-scanner                          # arm64 scanner used for local Docker image inventory
uv run python scripts/security_sweep.py             # OSV host/uv/npx + Docker inventory (digest-keyed cache, per-image timeout, HIGH/CRITICAL ours-vs-upstream triage, brew security split, npx pin drift, delta vs last state); writes ~/.portal5/security/security_sweep_YYYYMMDD.md and alerts MAL-/CRITICAL (weekly Sunday 03:27 launchd)
python3 scripts/model_pin_backfill.py               # dry-run: pin each hf.co id in config/backends.yaml from the local Ollama blob + HF main; --write records repo/filename/sha256 or unpinned
python3 scripts/model_autoupdate.py                 # replace catalog models whose upstream changed (weekly launchd: com.portal5.model-update); --dry-run reports, --now is the manual opt-in
python3 scripts/verify_proxmox_mcp.py              # quick Proxmox MCP check (no Docker)
python3 scripts/spine_census.py                    # wiki granularity census (mirror/surface/orphan)
python3 scripts/saluki_rule5_reverify.py          # Rule-5 loop re-verify (Ollama, one request in flight; cell tags must exist, rewrites p4_rule5_reverify.json)
python3 scripts/spine_p0_manifest.py               # TASK_BULLY_P0 P0.1 keep/release/archive classification (docs/SPINE_P0_MANIFEST.md)
python3 scripts/spine_p0_strip_pins.py             # TASK_BULLY_P0 A1 one-shot last_generated_commit stripper (already run; kept for reproducibility)
python3 scripts/spine_p0_release_prose.py          # TASK_BULLY_P0 A4 one-shot RELEASE-block un-fencer (already run; kept for reproducibility)
python3 scripts/spine_p0_archive_run.py            # TASK_BULLY_P0 A5 archive bridge-rule batch driver (docs/SPINE_P0_ARCHIVE_RUN.md)
python3 scripts/collapse_snapshot.py               # read-only surface snapshot for BUILD_PROGRAM_COLLAPSE_V1
python3 scripts/model_cleanup_audit.py              # workspace-variants + result-evidence aware model reclaim audit
python3 scripts/pending_verdicts_evidence.py        # mine PENDING_MODEL_VERDICTS.md evidence into a decision sheet
python3 scripts/fetch_pending_model_cards.py        # one-time network prefetch of model cards for pending tags
python3 scripts/pending_verdicts_report.py          # per-model informed-decision analysis (intake/capability/fleet/card-alignment)
python3 scripts/rebench_plan.py                     # category-grouped re-bench run plan from the newest analysis report
python3 scripts/execute_pending_verdicts.py         # two-stage plan/execute reclaim executor for recorded verdicts
python3 scripts/defensive_bully_calibrate.py        # frozen P6.8 cousin-calibration run + curve artifacts
python3 scripts/build_specimen_corpus.py            # frozen three-lane real specimen corpus builder
python3 scripts/defensive_bully_specimen_e2e.py     # P7 live-indexed real-specimen gate/cutover/rollback proof
python3 scripts/defensive_bully_train.py            # operator-gated HARV/TRAIN build, serve, and rollback surface
python3 scripts/defensive_bully_closeout.py         # fail-closed P7 proof-bundle assembler over durable evidence
python3 scripts/corpus_acquire.py                   # SA5.1 acquire/stage external corpus sources + acquisition manifest
python3 scripts/corpus_ingest.py                    # SA5.2/SA5.4 bulk-inject acquired corpora to lab Splunk (live-indexed)
python3 scripts/analyst_corpus_real_ingest.py       # SA5.5 ingest acquired cloud/identity data through analyst-corpus layer
python3 scripts/analyst_corpus_snapshot_v2.py       # SA5.6 freeze ANALYST_CORPUS_SNAPSHOT_V2 + pivot pairs
python3 scripts/defensive_bully_discovery_v3.py     # SA5.7 discovery re-run on multi-class corpus → DISCOVERY_BASELINE_V3
python3 scripts/defensive_bully_p04_adoption.py     # P0.4 embed-arm adoption bake-off (A/B/C on deduplicated set)
python3 scripts/bully_inject_capture.py             # E.5 generate/inject/capture live plural data plane run (fail-closed to the E.3 fixture)
python3 scripts/bully_universal_intake_run.py       # M.6 universal-intake verification run → BULLY_UNIVERSAL_INTAKE_RUN_M6_V1
uv run python scripts/pageindex_tree_ab.py CORPUS QUERIES.yaml --llm-model <tag> [--id-prefix prose-,mixed-cip,mixed-nist] [--reuse]
                                    # TRIAL_T002 A/B: PageIndex local tree RAG (isolated venv, scripts/pageindex_tree_arm.py) vs the incumbent
                                    # rag_multimodal fusion retrieval over the same PDFs/questions → receipt + blind X/Y package + key
```

## Media variant screen (docs/media/MEDIA_VARIANT_SCREEN_202611.md)

```bash
uv run python scripts/proofs/media_variant_screen.py --medium image [--only iris-q8] [--dry-run] [--timeout-sec N]
                                    # measured screen of the 2026-11 media candidates: per prompt, runs the row's generate
                                    # command and samples 1 Hz (process-tree RSS sum + largest single RSS, memory_pressure
                                    # system-free %, vm.swapusage), then writes a dated table + judge sheet + rows.jsonl
                                    # under ${AI_OUTPUT_DIR:-$HOME/AI_Output}/generated/screens/. Rows live in
                                    # scripts/proofs/media_screen_catalog.yaml. Judging is human/independent-model.
uv run python scripts/proofs/media_variant_screen_install.py --medium music --yes
                                    # arm64 + data01 install helper for candidate venvs/weights (mflux uv-tool pin,
                                    # acestep-0.6B weights into /Volumes/data01); prints HF download sizes first;
                                    # without --yes it is plan-only
uv run python scripts/proofs/media_screen_listen.py --run-dir <screens/music-YYYYmmddTHHMMSSZ> [--listener mimo-v2.6-pro]
                                    # the screen's judge step for audio: blind A/B, every candidate clip against the
                                    # incumbent for the same prompt (order drawn from seed 20261120), five 1-5 scores +
                                    # the words actually heard, written as listen_<listener>_music_<date>.md + jsonl;
                                    # key from $XIAOMIMIMO_API_KEY, else opencode's xiaomi entry; --dry-run prints orders
                                    # (media_variant_screen.py --medium music --listen mimo-v2.6-pro runs it after a screen)
```

## Memory

```bash
python3 scripts/cleanup_junk_memories.py            # dry-run: list memory rows with unfilled template placeholders ({line_count}, <output_of_previous_step>)
python3 scripts/cleanup_junk_memories.py --apply    # delete those junk rows (memory + relations) across all user ids
```

## Convention

New operator tools live in `scripts/` and should be added here so the complexity
census's `unwired_scripts` stays at zero. A tool that a machine should invoke
automatically belongs in `validate_system.py` or a Makefile target instead.

## Compliance product operations

```bash
python3 scripts/materialize_internal_corpus.py --corpus coding_task/v9_compliance/ACME-CIP
                                    # P4: sourced control-block metadata + section functions onto
                                    # the canonical store, quarantines folder-derived proposals
python3 scripts/rebuild_compliance_projections.py --corpus coding_task/v9_compliance/ACME-CIP
                                    # P5/P6: rebuild retrieval+graph projections from one canonical
                                    # fingerprint, prove materialization, record index manifests
python3 scripts/verify_foundation_routed.py --service-pid <pid> --served-commit <sha>
                                    # P7: the eight foundation observations over HTTP (:8937)
python3 scripts/probe_single_part_live.py --part "CIP-007-6 R2 Part 2.2"
                                    # smallest live case with per-stage timing before expensive runs

python3 scripts/measure_substrate_properties.py
                                    # SUBSTRATE_PROPERTIES_V1 P6.2: re-run the superseded-competition,
                                    # recall@k and scorer-validation measurements against the live store
                                    # and index; appends nothing — overwrites the measurements JSON
python3 scripts/capture_register_standards.py --verify-sha --all
                                    # ONE_REGULATORY_EXTRACTION_V1 P3: give each of the Register's 14
                                    # standards a docling whole-document capture, sha-verified against
                                    # the Register's recorded digest — a mismatch STOPs that document
python3 scripts/anchor_requirements.py --all --report [--verify-bundle-equivalence]
                                    # ONE_REGULATORY_EXTRACTION_V1 P3/P5: anchor every requirement into
                                    # its captured revision by exact match and persist the join; every
                                    # miss lands in requirement_anchor_misses by name. Run it after any
                                    # re-capture — a moved section boundary invalidates the join.
```

## Compliance program scripts (`scripts/compliance/`)

Run by hand for the compliance program phases named in each; one line from each docstring.

| Script | Purpose |
|---|---|
| `scripts/compliance/calibrate_cip007.py` | CLOSEOUT_V1 P5 - CIP-007-6 calibration against the pre-sweep baseline. |
| `scripts/compliance/capture_technical_basis.py` | Every register requirement carries what it says AND how it is meant to be met. |
| `scripts/compliance/cite_and_scope_measure.py` | CITE_AND_SCOPE_V1 §P3 — assemble ``p3/measured.json`` from the receipts. |
| `scripts/compliance/correction_loop_demo.py` | MODULE_COMPLETE_V1 §P3 — the correction loop, demonstrated end to end. |
| `scripts/compliance/derive_document_scope.py` | CITE_AND_SCOPE_V1 §P2 — read every operator document ONCE and store what it |
| `scripts/compliance/lane_alteration_diff.py` | The lane-alteration diff (TASK_COMPLIANCE_PIPELINE_ALIGNMENT_V1 §P1). |
| `scripts/compliance/measure_payload_turn.py` | DATA_TRUTH DD4 — one real turn through the deployed pipeline with the DD3 |
| `scripts/compliance/pipeline_alignment_verify.py` | Live verification of the P1/P2/P3 pipeline work (PIPELINE_ALIGNMENT_V1). |
| `scripts/compliance/pipeline_call_site_ledger.py` | The live call-site ledger (TASK_COMPLIANCE_PIPELINE_ALIGNMENT_V1 §P0). |
| `scripts/compliance/reading_loop_triage.py` | Reading-seat triage: the same compliance-reading turn, direct to each engine |
| `scripts/compliance/retype_relations.py` | MODULE_COMPLETE_V1 §P1 — act on adjudicated wrong relations; supersede, never delete. |
| `scripts/compliance/self_agreement_pipeline.py` | Self-agreement on the serving engine (TASK_COMPLIANCE_PIPELINE_ALIGNMENT_V1 §P4). |
| `scripts/compliance/session_proof.py` | MODULE_COMPLETE_V1 §P2 — hold a conversation: multi-turn sessions on one thread. |
| `scripts/compliance/sweep_acceptance_ab.py` | Sweep acceptance A/B: map-read a standard's requirements with ``write=False`` |
| `scripts/compliance/verify_conjunction_adoption.py` | CLOSEOUT_V1 P1.3 - the no-regression guard on the conjunction adoption. |
| `scripts/compliance/verify_technical_basis_coverage.py` | MODULE_COMPLETE_V1 §P0.5 — technical-basis coverage verified per requirement. |
| `scripts/compliance/window_census.py` | The window census (TASK_COMPLIANCE_PIPELINE_ALIGNMENT_V1 §P2). |
| `scripts/compliance/write_closeout_report.py` | CLOSEOUT_V1 P9.1 - the closing report generator. |
| `scripts/compliance/write_splash_report.py` | Historical receipt renderer for saved Splash sweep runs. |

## Registered after the 2026-11-18 test trim (their only references were deleted tests)

| Script | Purpose |
|---|---|
| `scripts/rotate_logs.py` | Log rotation; run by launchd `com.portal5.log-rotate`. |
| `scripts/hunt_bed/judged_hunt.py` | Hunt judge runs over a labelled bed (TASK_HUNT_JUDGE2). |
| `scripts/review_eval_truth.py` | Review-eval truth builder (BULLY_TRUTH_REDESIGN_V1). |
| `scripts/cam_lds_extract.py` | AIT/CAM LDS corpus extraction for the hunt bed. |
| `scripts/intent_eval.py` | Router intent-classifier evaluation harness. |
| `scripts/speed_bench.py` | Seat decode/prefill speed bench. |
| `scripts/speed_gate.py` | oMLX speed gate: B1/B2/B3 baseline `run <tag>` with per-cell resident proof, `--phases C1` cold-start receipts (evict → first Pipeline request, median load/TTFT/decode vs `cold_start_screen.incumbent`), `compare <tag> --against …`. |
| `scripts/sync_cad_geometry_schema.py` | CAD geometry schema sync for the CAD MCP. |
| `scripts/compliance/truth/truth_corpus.py` | Compliance reading truth corpus builder. |
| `scripts/compliance/truth/substrate_vs_key.py` | Compliance truth: substrate vs key comparison. |
| `scripts/verify_attack_image.py` | Lab setup readiness gate: verifies the attack image against `config/attack_image_contract.json` (docs/LAB_SETUP.md). |
| `scripts/compliance/truth/copy_probe.py` | Compliance truth: copy probe measurement (unit-compliance-reading-truth). |
| `scripts/wfe_disposition_backfill.py` | WFE closeout disposition verify/backfill (docs/WFE_ROOT_CAUSES_20261013.md). |
| `scripts/live_checks_for_diff.py` | Map git diff paths via `config/live_check_map.yaml` to the minimal post-merge live checks (`smoke_stream.sh`, `portal trace`, targeted `live.qat` scenarios/phases). |
| `scripts/bench_seat_ab.py` | Trace-verified seat A/B through the production Pipeline. |
| `scripts/fleet_consolidate.py` | Dry-run keep/remove table for the fleet fallback rule; writes nothing. |
| `scripts/uat_security.py` | Security lane's one-shot speed + design UAT, one request in flight. |
| `scripts/inkling2_repack.py` | Stream BF16 Inkling 2 experts into the base NVFP4/MXFP8 safetensors layout. |
| `scripts/wfe_garble_probe.py` | Direct-engine diagnostic: replay one captured request N times, count zero-width spaces, unknown tool names, `..` in arguments. |
| `scripts/wfe_surface_audit.py` | Fleet surface audit over every workspace and MCP tool: five defect classes, no model in the loop. |
| `scripts/bully_investigation_run_i6.py` | TASK_BULLY_INVESTIGATION_V1 I.6 live investigation run over BOTS. |
| `scripts/hunt_bed/lab_vulhub_fleet_sweep.py` | Discover and sweep Vulhub environments on lab LXC 112. |
| `scripts/hunt_bed/prove_universal_blind.py` | Run and score the held-out Universal Hunt proof corpora. |
| `scripts/compliance/truth/evidence_delivery.py` | DATA_TRUTH D1a/DD1: did the fact-bearing evidence reach the reader (offline recall, in-run delivery). |
| `scripts/compliance/truth/revoke_ineligible_edges.py` | DATA_TRUTH DD2: revoke live edges whose endpoints are never eligible (dry run by default). |

## Trial challenge harnesses (`scripts/trials/`)

```bash
uv run python scripts/trials/vigil_head_to_head.py bootstrap --vigil-dir data/trials/vigil
                                    # T001: clone/start Vigil-SOC side-by-side on arm64 with offset ports
uv run python scripts/trials/vigil_head_to_head.py configure --vigil-url http://127.0.0.1:6987
                                    # T001: wire Portal lab Splunk + Pipeline (:9099/v1) into Vigil
uv run python scripts/trials/vigil_head_to_head.py run-botsv2 --vigil-url http://127.0.0.1:6987 --out-dir results/trials/vigil_botsv2
                                    # T001: run botsv2 btun/klagerf/hunt24/hunt21 leads and compare against casefile
uv run python scripts/trials/vigil_head_to_head.py down --vigil-dir data/trials/vigil
                                    # T001: stop vigil-trial containers without touching Portal 5
uv run python scripts/trials/zircolite_head_to_head.py bootstrap --zircolite-dir data/trials/Zircolite
                                    # T036: clone Zircolite v4.10.2, verify LGPL-3.0, and uv sync arm64 venv
uv run python scripts/trials/zircolite_head_to_head.py run-window --indexes botsv2 --start 2017-08-24T00:00:00Z --end 2017-08-25T00:00:00Z
                                    # T036: export Splunk window and diff Zircolite vs risk_hunt Sigma hits
uv run python scripts/trials/zircolite_head_to_head.py run-evtx --evtx <path> --compare-risk-hunt
                                    # T036: run Zircolite on raw .evtx and optionally diff vs DuckDB risk_hunt
```
